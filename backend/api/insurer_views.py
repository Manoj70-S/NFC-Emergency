"""
Simulated Insurer Demo Review Views (demo-only role: insurer_reviewer).

Enforces:
- IsInsurerReviewer permission on every endpoint.
- Cache-Control: no-store on all responses.
- No PHI (names, diagnoses, bill details) in server logs.
- Strict ClaimReview state machine; AI never sets accepted/rejected.
- Atomic, idempotent human decisions with dual notifications (receptionist + patient).
"""

import logging
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .bill_state_machine import transition_bill_status
from .insurer_claim_service import (
    execute_ai_claim_check,
    log_insurer_audit,
    transition_claim_status,
)
from .models import (
    ClaimReview,
    InsurerSubmission,
    Notification,
    Receptionist,
    ReviewDecision,
)
from .permissions import IsInsurerReviewer
from .serializers import ClaimReviewDetailSerializer, ClaimReviewQueueSerializer

logger = logging.getLogger("api")

VALID_REJECTION_REASONS = {
    ReviewDecision.REASON_NOT_COVERED,
    ReviewDecision.REASON_ITEMS_MISMATCH,
    ReviewDecision.REASON_DUPLICATE,
    ReviewDecision.REASON_MISSING_INFO,
    ReviewDecision.REASON_OTHER,
}


def _no_store(response: Response) -> Response:
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response["Pragma"] = "no-cache"
    return response


def _get_client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


def _bill_patient(bill):
    if bill.visit_id:
        return bill.visit.patient
    if bill.admission_id:
        return bill.admission.patient
    return None


def _receptionist_recipients(bill):
    if bill.approved_by_id:
        return [bill.approved_by]
    return [r.user for r in Receptionist.objects.filter(is_verified=True).select_related("user")]


class InsurerClaimListView(APIView):
    """
    GET /api/insurer/claims/?status=new|ai_checked|in_review|decided
    Simulated insurer incoming claims queue.
    """

    permission_classes = [IsInsurerReviewer]

    def get(self, request):
        filter_key = (request.query_params.get("status") or "").strip().lower()
        qs = ClaimReview.objects.select_related("submission", "submission__bill", "ai_check", "decision")

        if filter_key == "new":
            qs = qs.filter(status=ClaimReview.STATUS_RECEIVED)
        elif filter_key == "ai_checked":
            qs = qs.filter(status__in=[ClaimReview.STATUS_AI_CHECKED, ClaimReview.STATUS_AI_UNAVAILABLE])
        elif filter_key == "in_review":
            qs = qs.filter(status__in=[ClaimReview.STATUS_IN_MANUAL_REVIEW, ClaimReview.STATUS_MORE_INFO])
        elif filter_key == "decided":
            qs = qs.filter(status__in=[ClaimReview.STATUS_ACCEPTED, ClaimReview.STATUS_REJECTED])

        serializer = ClaimReviewQueueSerializer(qs, many=True)
        return _no_store(Response(serializer.data, status=status.HTTP_200_OK))


class InsurerClaimDetailView(APIView):
    """
    GET /api/insurer/claims/<id>/
    Returns strictly the claim payload + AI suggestion (no photo, history, allergies, or contacts).
    Opening a received/ai_checked/ai_unavailable claim moves it to in_manual_review.
    """

    permission_classes = [IsInsurerReviewer]

    def get(self, request, pk: int):
        with transaction.atomic():
            review = get_object_or_404(
                ClaimReview.objects.select_for_update(of=("self",)).select_related(
                    "submission",
                    "submission__bill",
                    "submission__bill__visit__patient",
                    "submission__bill__admission__patient",
                    "ai_check",
                    "decision",
                ),
                pk=pk,
            )
            if review.status in {
                ClaimReview.STATUS_RECEIVED,
                ClaimReview.STATUS_AI_CHECKED,
                ClaimReview.STATUS_AI_UNAVAILABLE,
            }:
                transition_claim_status(review, ClaimReview.STATUS_IN_MANUAL_REVIEW)
                if not review.assigned_reviewer_id:
                    review.assigned_reviewer = request.user
                review.save(update_fields=["status", "assigned_reviewer", "updated_at"])

                submission = review.submission
                if submission.status == InsurerSubmission.STATUS_SENT:
                    submission.status = InsurerSubmission.STATUS_IN_REVIEW
                    submission.save(update_fields=["status"])

            patient = _bill_patient(review.submission.bill)
            log_insurer_audit(
                patient=patient,
                user=request.user,
                purpose=f"Reviewer opened claim {review.submission.claim_reference}",
                ip_address=_get_client_ip(request),
            )

        return _no_store(Response(ClaimReviewDetailSerializer(review).data, status=status.HTTP_200_OK))


class InsurerClaimRunAICheckView(APIView):
    """
    POST /api/insurer/claims/<id>/run-ai-check/
    Step 1: Runs deterministic rules + NIM plausibility suggestion (advisory only).
    """

    permission_classes = [IsInsurerReviewer]

    def post(self, request, pk: int):
        with transaction.atomic():
            review = get_object_or_404(
                ClaimReview.objects.select_for_update(of=("self",)).select_related(
                    "submission",
                    "submission__bill",
                    "submission__bill__visit__patient",
                    "submission__bill__admission__patient",
                    "submission__bill__claim_consent",
                ),
                pk=pk,
            )
            if review.status in {ClaimReview.STATUS_ACCEPTED, ClaimReview.STATUS_REJECTED}:
                return _no_store(
                    Response(
                        {"detail": "Cannot run AI check on a claim that already has a final decision."},
                        status=status.HTTP_409_CONFLICT,
                    )
                )
            execute_ai_claim_check(
                review=review,
                actor_user=request.user,
                ip_address=_get_client_ip(request),
            )

        review.refresh_from_db()
        return _no_store(Response(ClaimReviewDetailSerializer(review).data, status=status.HTTP_200_OK))


def _finalize_claim_decision(
    request,
    pk: int,
    decision_value: str,
    reason_code: str = "",
    note: str = "",
) -> Response:
    with transaction.atomic():
        review = get_object_or_404(
            ClaimReview.objects.select_for_update(of=("self",)).select_related(
                "submission",
                "submission__bill",
                "submission__bill__approved_by",
                "submission__bill__visit__patient__user",
                "submission__bill__admission__patient__user",
                "ai_check",
            ),
            pk=pk,
        )

        # Idempotency guard: block double decisions
        if hasattr(review, "decision") or review.status in {
            ClaimReview.STATUS_ACCEPTED,
            ClaimReview.STATUS_REJECTED,
        }:
            return _no_store(
                Response(
                    {"detail": "A final decision has already been recorded for this claim."},
                    status=status.HTTP_409_CONFLICT,
                )
            )

        # If AI check just completed while the claim is open, enter manual review first
        if review.status in {ClaimReview.STATUS_AI_CHECKED, ClaimReview.STATUS_AI_UNAVAILABLE}:
            transition_claim_status(review, ClaimReview.STATUS_IN_MANUAL_REVIEW)

        # Must be in manual review (or more_info_requested) before final decision
        if review.status not in {ClaimReview.STATUS_IN_MANUAL_REVIEW, ClaimReview.STATUS_MORE_INFO}:
            raise ValidationError(
                {
                    "detail": (
                        f"Illegal claim review transition from '{review.status}' to '{decision_value}'. "
                        "Open the claim for manual review first."
                    )
                }
            )

        transition_claim_status(review, decision_value)
        review.assigned_reviewer = request.user
        review.save(update_fields=["status", "assigned_reviewer", "updated_at"])

        ai_check = getattr(review, "ai_check", None)
        ai_overridden = bool(
            ai_check
            and (
                (decision_value == ReviewDecision.DECISION_ACCEPTED and ai_check.recommendation == "reject")
                or (decision_value == ReviewDecision.DECISION_REJECTED and ai_check.recommendation == "approve")
            )
        )

        ReviewDecision.objects.create(
            review=review,
            reviewer=request.user,
            decision=decision_value,
            reason_code=reason_code,
            note=note,
            ai_overridden=ai_overridden,
        )

        submission = review.submission
        submission.status = decision_value
        submission.save(update_fields=["status"])

        bill = submission.bill
        transition_bill_status(bill, decision_value)
        bill.save(update_fields=["status"])

        ref = submission.claim_reference or f"BILL-{bill.pk}"
        patient = _bill_patient(bill)
        reason_label = dict(ReviewDecision.REASON_CHOICES).get(reason_code, reason_code)
        full_reason = f"{reason_label}{f' — {note}' if note else ''}".strip()

        if decision_value == ReviewDecision.DECISION_ACCEPTED:
            rec_msg = f"Claim accepted (simulated insurer): {ref} for Bill #{bill.pk}."
            pat_msg = f"Claim accepted (simulated insurer): {ref} for Bill #{bill.pk}."
        else:
            rec_msg = f"Claim rejected (simulated insurer): {ref} for Bill #{bill.pk}. Reason: {full_reason}."
            pat_msg = (
                f"Claim rejected (simulated insurer): {ref} for Bill #{bill.pk}. "
                f"Reason: {full_reason}. Your bill remains payable as self-pay."
            )

        for rec_user in _receptionist_recipients(bill):
            Notification.objects.create(
                user=rec_user,
                type=f"claim_{decision_value}",
                bill=bill,
                message=rec_msg,
            )
        if patient and patient.user:
            Notification.objects.create(
                user=patient.user,
                type=f"claim_{decision_value}",
                bill=bill,
                message=pat_msg,
            )

        log_insurer_audit(
            patient=patient,
            user=request.user,
            purpose=f"Insurer decision {decision_value} for {ref}",
            ip_address=_get_client_ip(request),
        )
        log_insurer_audit(
            patient=patient,
            user=request.user,
            purpose=f"Notifications sent for {ref} ({decision_value})",
            ip_address=_get_client_ip(request),
        )
        logger.info("Simulated insurer decision=%s recorded for ClaimReview pk=%s", decision_value, review.pk)

    review.refresh_from_db()
    return _no_store(Response(ClaimReviewDetailSerializer(review).data, status=status.HTTP_200_OK))


class InsurerClaimApproveView(APIView):
    """POST /api/insurer/claims/<id>/approve/ — Final human approval."""

    permission_classes = [IsInsurerReviewer]

    def post(self, request, pk: int):
        note = (request.data.get("note") or "").strip()
        return _finalize_claim_decision(
            request=request,
            pk=pk,
            decision_value=ReviewDecision.DECISION_ACCEPTED,
            reason_code="",
            note=note,
        )


class InsurerClaimRejectView(APIView):
    """POST /api/insurer/claims/<id>/reject/ — Final human rejection (reason required)."""

    permission_classes = [IsInsurerReviewer]

    def post(self, request, pk: int):
        reason_code = (request.data.get("reason_code") or "").strip().lower()
        note = (request.data.get("note") or request.data.get("reason") or "").strip()

        if not reason_code and not note:
            return _no_store(
                Response(
                    {"detail": "A rejection reason_code or note is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            )
        if reason_code and reason_code not in VALID_REJECTION_REASONS:
            return _no_store(
                Response(
                    {"detail": f"Invalid reason_code. Choose from: {sorted(VALID_REJECTION_REASONS)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            )
        if not reason_code:
            reason_code = ReviewDecision.REASON_OTHER

        return _finalize_claim_decision(
            request=request,
            pk=pk,
            decision_value=ReviewDecision.DECISION_REJECTED,
            reason_code=reason_code,
            note=note,
        )


class InsurerClaimRequestInfoView(APIView):
    """
    POST /api/insurer/claims/<id>/request-info/
    Keeps claim open and notifies receptionist with a message requesting more information.
    """

    permission_classes = [IsInsurerReviewer]

    def post(self, request, pk: int):
        message = (request.data.get("message") or "").strip()
        if not message:
            return _no_store(
                Response(
                    {"detail": "A message explaining what information is needed is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            )

        with transaction.atomic():
            review = get_object_or_404(
                ClaimReview.objects.select_for_update(of=("self",)).select_related(
                    "submission",
                    "submission__bill",
                    "submission__bill__approved_by",
                    "submission__bill__visit__patient",
                    "submission__bill__admission__patient",
                ),
                pk=pk,
            )
            if review.status in {ClaimReview.STATUS_ACCEPTED, ClaimReview.STATUS_REJECTED}:
                return _no_store(
                    Response(
                        {"detail": "Cannot request more info after a final decision has been made."},
                        status=status.HTTP_409_CONFLICT,
                    )
                )

            if review.status in {ClaimReview.STATUS_AI_CHECKED, ClaimReview.STATUS_AI_UNAVAILABLE}:
                transition_claim_status(review, ClaimReview.STATUS_IN_MANUAL_REVIEW)

            transition_claim_status(review, ClaimReview.STATUS_MORE_INFO)
            review.more_info_message = message
            review.assigned_reviewer = request.user
            review.save(update_fields=["status", "more_info_message", "assigned_reviewer", "updated_at"])

            submission = review.submission
            submission.status = InsurerSubmission.STATUS_MORE_INFO
            submission.more_info_message = message
            submission.save(update_fields=["status", "more_info_message"])

            bill = submission.bill
            ref = submission.claim_reference or f"BILL-{bill.pk}"
            for rec_user in _receptionist_recipients(bill):
                Notification.objects.create(
                    user=rec_user,
                    type="claim_more_info",
                    bill=bill,
                    message=f"Simulated insurer requested more info for {ref} (Bill #{bill.pk}): {message}",
                )

            patient = _bill_patient(bill)
            log_insurer_audit(
                patient=patient,
                user=request.user,
                purpose=f"Insurer requested more info for {ref}",
                ip_address=_get_client_ip(request),
            )

        review.refresh_from_db()
        return _no_store(Response(ClaimReviewDetailSerializer(review).data, status=status.HTTP_200_OK))
