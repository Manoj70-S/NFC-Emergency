"""
Receptionist Workflow, Bed Management, Combined Discharge Billing,
Patient Confirmation, Claim Consent, and Notification Views.

Security & Privacy guarantees:
  - Enforces server-side RBAC (IsReceptionist / IsPatientOwner / IsAuthenticated).
  - Never logs patient names, diagnoses, or bill amounts to server logs.
  - Wraps bill merges, confirmations, claim dispatches, and notifications in DB transactions.
  - Enforces Cache-Control: no-store on all responses.
"""

from decimal import Decimal, InvalidOperation
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .bill_state_machine import normalize_bill_status, transition_bill_status
from .doctor_billing_service import (
    MockInsurerAdapter,
    build_fixed_price_items_for_visit,
    generate_fixed_bill_for_visit_by_receptionist,
    get_hospital_fixed_tariff,
)
from .insurer_claim_service import log_insurer_audit
from .models import (
    AccessLog,
    Admission,
    Bed,
    Bill,
    BillItem,
    ClaimConsent,
    ClaimReview,
    ClinicalVisit,
    InsurerSubmission,
    Notification,
    Patient,
    Receptionist,
    Ward,
)
from .permissions import IsPatientOwner, IsReceptionist
from .serializers import (
    AdmissionSerializer,
    BillingQueueSerializer,
    NotificationSerializer,
    PatientBillSerializer,
    VerificationCheckSerializer,
    WardSerializer,
)

logger = logging.getLogger("api")


def _no_store(response: Response) -> Response:
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response["Pragma"] = "no-cache"
    return response


def _get_client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    raw = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "").strip()
    return raw or None


def _bill_patient(bill: Bill) -> Patient | None:
    if bill.visit_id:
        return bill.visit.patient
    if bill.admission_id:
        return bill.admission.patient
    return None


def _bill_diagnosis_treatment(bill: Bill) -> tuple[str, str]:
    if bill.visit_id:
        return bill.visit.diagnosis, bill.visit.treatment
    if bill.admission_id:
        return bill.admission.diagnosis, bill.admission.treatment
    return "", ""


def _notify_verified_receptionists(bill: Bill, n_type: str, message: str) -> None:
    rec_users = [r.user for r in Receptionist.objects.select_related("user").filter(is_verified=True)]
    if bill.approved_by and bill.approved_by not in rec_users:
        rec_users.append(bill.approved_by)
    Notification.objects.bulk_create(
        [Notification(user=u, type=n_type, bill=bill, message=message) for u in rec_users]
    )


class BillingVerifyView(APIView):
    """POST /api/billing/<id>/verify/ — Receptionist verifies a draft or disputed bill."""

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related("visit__patient", "admission__patient"),
                pk=pk,
            )
            transition_bill_status(bill, "verified")
            bill.approved_by = request.user
            bill.save(update_fields=["status", "approved_by"])

            patient = _bill_patient(bill)
            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="receptionist",
                    purpose="Verified bill in billing queue",
                    ip_address=_get_client_ip(request),
                )
        logger.info("Receptionist pk=%s verified Bill pk=%s", request.user.pk, bill.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


class BillingSendToPatientView(APIView):
    """POST /api/billing/<id>/send-to-patient/ — Send draft/verified outpatient bill to patient for confirmation."""

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related("visit__patient__user", "admission__patient__user"),
                pk=pk,
            )
            current = normalize_bill_status(bill.status)
            if current == "draft":
                transition_bill_status(bill, "verified")
            transition_bill_status(bill, "awaiting_patient")
            bill.approved_by = request.user
            bill.save(update_fields=["status", "approved_by"])

            patient = _bill_patient(bill)
            if patient:
                if patient.user:
                    Notification.objects.create(
                        user=patient.user,
                        type="bill_ready",
                        bill=bill,
                        message=f"Bill #{bill.pk} (₹{bill.total_amount}) is ready for your review and confirmation.",
                    )
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="receptionist",
                    purpose="Sent bill to patient for confirmation",
                    ip_address=_get_client_ip(request),
                )
        logger.info("Receptionist pk=%s sent Bill pk=%s to patient", request.user.pk, bill.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


class ReceptionistPendingCheckupsView(APIView):
    """
    GET /api/receptionist/checkups/pending/
    Lists doctor-completed checkups awaiting receptionist verification & fixed-price bill generation,
    along with the fixed hospital tariff catalog (doctor, medicines, xrays).
    Never exposes photo, medical_records, abha_id, address, or allergies.
    """

    permission_classes = [IsReceptionist]

    def get(self, request):
        visits = (
            ClinicalVisit.objects.filter(checkup_completed=True, visit_bill__isnull=True)
            .select_related("patient__user", "doctor__user", "verification_check")
            .prefetch_related("prescriptions")
            .order_by("-visit_date", "-id")[:50]
        )
        tariff = get_hospital_fixed_tariff()
        rows = []
        for v in visits:
            preview_items = build_fixed_price_items_for_visit(v)
            preview_total = sum(Decimal(str(it["amount"])) for it in preview_items)
            patient = v.patient
            rec_bg = (patient.blood_group or "").strip().upper() or "UNKNOWN"
            proof_bg = (patient.blood_group_proof_detected or "").strip().upper()
            bg_mismatch = bool(
                patient.blood_group_verification_status == "needs review"
                and proof_bg
                and rec_bg != "UNKNOWN"
                and proof_bg != rec_bg
            )
            rows.append(
                {
                    "visit_id": v.pk,
                    "visit_date": v.visit_date,
                    "patient_name": patient.full_name,
                    "nfc_id": patient.nfc_id,
                    "doctor_name": v.doctor_name or (f"Dr. {v.doctor.user.get_full_name() or v.doctor.user.username}" if v.doctor_id and v.doctor.user else "Attending Physician"),
                    "consultation_type": v.consultation_type or "CONSULTATION",
                    "diagnosis": v.diagnosis,
                    "treatment": v.treatment,
                    "prescriptions": [
                        {"drug": rx.drug, "dose": rx.dose, "frequency": rx.frequency, "duration": rx.duration}
                        for rx in v.prescriptions.all()
                    ],
                    "ordered_xrays": list(v.ordered_xrays or []),
                    "blood_group_mismatch": bg_mismatch,
                    "blood_group_status": patient.blood_group_verification_status or "self-reported",
                    "fixed_items_preview": [
                        {
                            "description": it["description"],
                            "category": it["category"],
                            "amount": str(it["amount"]),
                        }
                        for it in preview_items
                    ],
                    "preview_total": str(Decimal(preview_total).quantize(Decimal("0.01"))),
                }
            )
        return _no_store(Response({"tariff": tariff, "pending_checkups": rows}, status=status.HTTP_200_OK))


class ReceptionistGenerateBillView(APIView):
    """
    POST /api/receptionist/checkups/<int:pk>/generate-bill/
    Shifted verification & fixed-price bill generation handled by Receptionist:
    verifies identity + record consistency, computes fixed doctor/medicine/X-ray charges,
    creates Bill in awaiting_patient state, and notifies patient.
    """

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        visit = get_object_or_404(
            ClinicalVisit.objects.select_related("patient__user", "doctor__user").prefetch_related("prescriptions"),
            pk=pk,
        )
        identity_confirmed = bool(request.data.get("identity_confirmed", False))
        consultation_type = request.data.get("consultation_type") or None
        extra_medicines = request.data.get("extra_medicines") or []
        extra_xrays = request.data.get("extra_xrays") or []
        if not isinstance(extra_medicines, list) or not isinstance(extra_xrays, list):
            raise ValidationError({"detail": "extra_medicines and extra_xrays must be lists."})

        check, bill, blocked = generate_fixed_bill_for_visit_by_receptionist(
            visit,
            receptionist_user=request.user,
            identity_confirmed=identity_confirmed,
            consultation_type=consultation_type,
            extra_medicines=extra_medicines,
            extra_xrays=extra_xrays,
        )

        if blocked or not bill:
            AccessLog.objects.create(
                user=request.user,
                patient=visit.patient,
                role="receptionist",
                purpose="Receptionist bill generation blocked on verification check",
                ip_address=_get_client_ip(request),
                identity_confirmed=identity_confirmed,
            )
            return _no_store(
                Response(
                    {
                        "detail": (
                            "Confirm physical patient identity matches the patient on record before generating the bill."
                            if not identity_confirmed
                            else "Bill generation BLOCKED: blood group mismatch detected and flagged for admin review."
                        ),
                        "verification": VerificationCheckSerializer(check).data,
                        "bill_blocked": True,
                        "flagged_for_admin": check.flagged_for_admin,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            )

        if visit.patient.user:
            Notification.objects.create(
                user=visit.patient.user,
                type="bill_ready",
                bill=bill,
                message=f"Bill #{bill.pk} (₹{bill.total_amount}) generated by Receptionist is ready for your confirmation.",
            )
        AccessLog.objects.create(
            user=request.user,
            patient=visit.patient,
            role="receptionist",
            purpose="Verified patient identity and generated fixed-price bill",
            ip_address=_get_client_ip(request),
            identity_confirmed=True,
        )
        logger.info("Receptionist pk=%s generated Bill pk=%s for Visit pk=%s", request.user.pk, bill.pk, visit.pk)
        return _no_store(
            Response(
                {
                    "verification": VerificationCheckSerializer(check).data,
                    "bill_blocked": False,
                    "bill": BillingQueueSerializer(bill).data,
                },
                status=status.HTTP_201_CREATED,
            )
        )


class BillingAddDischargeView(APIView):
    """
    POST /api/billing/<id>/add-discharge/
    Appends discharge items (origin='discharge') to the SAME Bill (preserving origin='visit' items),
    recalculates total, and transitions to awaiting_patient (requiring re-confirmation if already confirmed).
    """

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        days_stayed = request.data.get("days_stayed")
        raw_items = request.data.get("items") or []
        if not isinstance(raw_items, list):
            raise ValidationError({"items": "Discharge items must be a list."})

        valid_cats = dict(BillItem.CATEGORY_CHOICES).keys()
        to_create: list[BillItem] = []

        if days_stayed is not None and str(days_stayed).strip() != "":
            try:
                days = int(days_stayed)
                if days < 1:
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValidationError({"days_stayed": "days_stayed must be a positive integer."})
            rate = Decimal(str(getattr(settings, "DOCTOR_BILLING_PRICE_LIST", {}).get("BED_DAY_RATE", "1500.00")))
            to_create.append(
                BillItem(
                    description=f"In-Patient Bed Charges ({days} day(s) @ ₹{rate})",
                    category="ROOM",
                    origin=BillItem.ORIGIN_DISCHARGE,
                    amount=(rate * days).quantize(Decimal("0.01")),
                    is_covered=True,
                )
            )

        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            desc = str(entry.get("description") or "").strip()[:255]
            if not desc:
                raise ValidationError({"items": "Each discharge item requires a description."})
            try:
                amt = Decimal(str(entry.get("amount")))
                if amt <= Decimal("0.00"):
                    raise ValueError()
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError({"items": f"Invalid positive amount for '{desc}'."})
            cat = str(entry.get("category") or "OTHER").upper()
            if cat not in valid_cats:
                cat = "OTHER"
            to_create.append(
                BillItem(
                    description=desc,
                    category=cat,
                    origin=BillItem.ORIGIN_DISCHARGE,
                    amount=amt.quantize(Decimal("0.01")),
                    is_covered=bool(entry.get("is_covered", True)),
                )
            )

        if not to_create:
            raise ValidationError({"items": "Provide days_stayed or at least one discharge item."})

        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related("visit__patient__user", "admission__patient__user"),
                pk=pk,
            )
            current = normalize_bill_status(bill.status)
            if current in ("sent", "accepted", "rejected", "rejected_by_receptionist", "PAID"):
                raise ValidationError({"detail": f"Cannot add discharge items when bill is '{current}'."})

            was_confirmed = bill.confirmed_at is not None or current in ("confirmed", "claim_pending")
            if current == "draft":
                transition_bill_status(bill, "verified")
            transition_bill_status(bill, "awaiting_patient")

            for item in to_create:
                item.bill = bill
            BillItem.objects.bulk_create(to_create)
            bill.recalculate_totals()

            if was_confirmed:
                bill.changed_after_confirmation = True
                bill.confirmed_at = None
                bill.confirmed_by = None
                ClaimConsent.objects.filter(bill=bill).delete()

            bill.save(
                update_fields=[
                    "status",
                    "changed_after_confirmation",
                    "confirmed_at",
                    "confirmed_by",
                ]
            )

            patient = _bill_patient(bill)
            if patient:
                if patient.user:
                    Notification.objects.create(
                        user=patient.user,
                        type="bill_ready",
                        bill=bill,
                        message=(
                            f"Combined Bill #{bill.pk} updated after confirmation and requires your re-confirmation."
                            if was_confirmed
                            else f"Combined Bill #{bill.pk} is ready for your review and confirmation."
                        ),
                    )
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="receptionist",
                    purpose="Added discharge items to combined bill",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Receptionist pk=%s added discharge items to Bill pk=%s", request.user.pk, bill.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


class BillingSendClaimView(APIView):
    """
    POST /api/billing/<id>/send-claim/
    Sends minimal claim payload to MockInsurerAdapter ONLY if:
      - bill is confirmed by patient (confirmed_at is set)
      - ClaimConsent.agreed is True
      - bill.status == 'claim_pending'
      - idempotent (never creates two InsurerSubmissions)
    Notifies BOTH receptionist and patient on accepted/rejected.
    """

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        simulate_outcome = (request.data.get("simulate_outcome") or "").strip().lower() or None
        now = timezone.now()

        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related(
                    "visit__patient__user",
                    "admission__patient__user",
                    "claim_consent",
                ),
                pk=pk,
            )

            if InsurerSubmission.objects.filter(bill=bill).exists():
                return _no_store(
                    Response(
                        {"detail": "Claim has already been submitted for this bill."},
                        status=status.HTTP_409_CONFLICT,
                    )
                )

            consent = getattr(bill, "claim_consent", None)
            if bill.confirmed_at is None or not consent or not consent.agreed:
                return _no_store(
                    Response(
                        {"detail": "Claim cannot be sent without patient bill confirmation and explicit ClaimConsent=Yes."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                )

            transition_bill_status(bill, "sent")
            bill.approved_by = request.user
            bill.approved_at = now
            bill.save(update_fields=["status", "approved_by", "approved_at"])

            patient = _bill_patient(bill)
            diagnosis, treatment = _bill_diagnosis_treatment(bill)
            claim_payload = {
                "patient_identifier": f"PAT-{patient.pk}" if patient else f"BILL-{bill.pk}",
                "bill": {
                    "id": bill.pk,
                    "total_amount": str(bill.total_amount),
                    "items": [
                        {"description": it.description, "amount": str(it.amount), "origin": it.origin}
                        for it in bill.items.all()
                    ],
                },
                "diagnosis": diagnosis,
                "treatment": treatment,
            }

            adapter_resp = MockInsurerAdapter().submit_claim(claim_payload)
            ref = adapter_resp.get("reference_id") or f"MOCK-INS-{bill.pk}"

            submission = InsurerSubmission.objects.create(
                bill=bill,
                claim_reference=ref,
                status=InsurerSubmission.STATUS_SENT,
                payload_json=claim_payload,
                sent_at=now,
                response_json=adapter_resp,
            )
            review = ClaimReview.objects.create(
                submission=submission,
                status=ClaimReview.STATUS_RECEIVED,
            )

            if patient:
                log_insurer_audit(
                    patient=patient,
                    user=request.user,
                    purpose=f"Claim {ref} queued for simulated insurer review",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Receptionist pk=%s queued claim for Bill pk=%s review pk=%s", request.user.pk, bill.pk, review.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


# ── Bed Management & Admissions ───────────────────────────────────────────────

class BedListView(APIView):
    """GET /api/beds/ — Wards and beds filtered optionally by ?status=free|occupied|cleaning."""

    permission_classes = [IsReceptionist]

    def get(self, request):
        status_filter = (request.query_params.get("status") or "").strip().lower()
        wards = Ward.objects.prefetch_related("beds__admissions__patient__user", "beds__admissions__bill").all()
        data = WardSerializer(wards, many=True).data
        if status_filter in ("free", "occupied", "cleaning"):
            for ward in data:
                ward["beds"] = [b for b in ward["beds"] if b["status"] == status_filter]
        return _no_store(Response(data, status=status.HTTP_200_OK))


class BedMarkCleanedView(APIView):
    """POST /api/beds/<id>/mark-cleaned/ — Transition bed from cleaning -> free."""

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        with transaction.atomic():
            bed = get_object_or_404(Bed.objects.select_for_update(), pk=pk)
            if bed.status == Bed.STATUS_OCCUPIED:
                return _no_store(
                    Response({"detail": "Cannot mark an occupied bed as cleaned."}, status=status.HTTP_409_CONFLICT)
                )
            bed.status = Bed.STATUS_FREE
            bed.save(update_fields=["status", "updated_at"])
        logger.info("Receptionist pk=%s marked Bed pk=%s free", request.user.pk, bed.pk)
        return _no_store(Response({"id": bed.pk, "label": bed.label, "status": bed.status}, status=status.HTTP_200_OK))


class AdmissionBedAssignView(APIView):
    """
    GET /api/admissions/ — List recent admissions.
    POST /api/admissions/ — Assign patient (by patient_id or tag_token) to a free bed.
    """

    permission_classes = [IsReceptionist]

    def get(self, request):
        adms = Admission.objects.select_related("patient__user", "doctor__user", "bed__ward", "bill").all()[:50]
        return _no_store(Response(AdmissionSerializer(adms, many=True).data, status=status.HTTP_200_OK))

    def post(self, request):
        bed_id = request.data.get("bed_id")
        patient_id = request.data.get("patient_id")
        tag_token = (request.data.get("tag_token") or "").strip()
        diagnosis = (request.data.get("diagnosis") or "In-patient admission").strip()
        treatment = (request.data.get("treatment") or "In-patient monitoring").strip()

        if not bed_id:
            raise ValidationError({"bed_id": "bed_id is required."})
        if not patient_id and not tag_token:
            raise ValidationError({"patient": "patient_id or tag_token is required."})

        if tag_token:
            patient = get_object_or_404(Patient, tag_token=tag_token)
        else:
            patient = get_object_or_404(Patient, pk=patient_id)

        with transaction.atomic():
            bed = get_object_or_404(Bed.objects.select_for_update(), pk=bed_id)
            if bed.status != Bed.STATUS_FREE or Admission.objects.filter(bed=bed, status="ADMITTED").exists():
                return _no_store(
                    Response({"detail": "Selected bed is not free."}, status=status.HTTP_409_CONFLICT)
                )

            admission = Admission.objects.create(
                patient=patient,
                bed=bed,
                diagnosis=diagnosis,
                treatment=treatment,
                status="ADMITTED",
            )
            bed.status = Bed.STATUS_OCCUPIED
            bed.save(update_fields=["status", "updated_at"])

            # Ensure an initial draft Bill exists for the admission
            bill = Bill.objects.create(admission=admission, status="draft")
            BillItem.objects.create(
                bill=bill,
                description="Admission Registration Charge",
                category="OTHER",
                origin=BillItem.ORIGIN_VISIT,
                amount=Decimal("250.00"),
                is_covered=True,
            )
            bill.recalculate_totals()

            AccessLog.objects.create(
                user=request.user,
                patient=patient,
                role="receptionist",
                purpose="Assigned patient to bed on admission",
                ip_address=_get_client_ip(request),
            )

        logger.info("Receptionist pk=%s created Admission pk=%s on Bed pk=%s", request.user.pk, admission.pk, bed.pk)
        return _no_store(Response(AdmissionSerializer(admission).data, status=status.HTTP_201_CREATED))


class AdmissionTransferBedView(APIView):
    """POST /api/admissions/<id>/transfer/ — Move active admission to another free bed."""

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        new_bed_id = request.data.get("bed_id")
        if not new_bed_id:
            raise ValidationError({"bed_id": "Target bed_id is required."})

        with transaction.atomic():
            admission = get_object_or_404(Admission.objects.select_for_update(of=("self",)).select_related("bed", "patient"), pk=pk)
            if admission.status != "ADMITTED":
                return _no_store(Response({"detail": "Only active admissions can transfer beds."}, status=status.HTTP_400_BAD_REQUEST))

            new_bed = get_object_or_404(Bed.objects.select_for_update(), pk=new_bed_id)
            if new_bed.status != Bed.STATUS_FREE or Admission.objects.filter(bed=new_bed, status="ADMITTED").exists():
                return _no_store(Response({"detail": "Target bed is not free."}, status=status.HTTP_409_CONFLICT))

            old_bed = admission.bed
            if old_bed and old_bed.pk != new_bed.pk:
                old_bed.status = Bed.STATUS_CLEANING
                old_bed.save(update_fields=["status", "updated_at"])

            admission.bed = new_bed
            admission.save(update_fields=["bed"])
            new_bed.status = Bed.STATUS_OCCUPIED
            new_bed.save(update_fields=["status", "updated_at"])

            AccessLog.objects.create(
                user=request.user,
                patient=admission.patient,
                role="receptionist",
                purpose="Transferred patient bed",
                ip_address=_get_client_ip(request),
            )

        logger.info("Receptionist pk=%s transferred Admission pk=%s to Bed pk=%s", request.user.pk, admission.pk, new_bed.pk)
        return _no_store(Response(AdmissionSerializer(admission).data, status=status.HTTP_200_OK))


class AdmissionDischargeBedView(APIView):
    """POST /api/admissions/<id>/discharge/ — Discharge admission and set bed to cleaning."""

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        with transaction.atomic():
            admission = get_object_or_404(Admission.objects.select_for_update(of=("self",)).select_related("bed", "patient"), pk=pk)
            if admission.status != "ADMITTED":
                return _no_store(Response({"detail": "Admission is already discharged or cancelled."}, status=status.HTTP_400_BAD_REQUEST))

            admission.status = "DISCHARGED"
            admission.discharge_date = timezone.now()
            admission.save(update_fields=["status", "discharge_date"])

            if admission.bed:
                admission.bed.status = Bed.STATUS_CLEANING
                admission.bed.save(update_fields=["status", "updated_at"])

            AccessLog.objects.create(
                user=request.user,
                patient=admission.patient,
                role="receptionist",
                purpose="Discharged patient and released bed for cleaning",
                ip_address=_get_client_ip(request),
            )

        logger.info("Receptionist pk=%s discharged Admission pk=%s", request.user.pk, admission.pk)
        return _no_store(Response(AdmissionSerializer(admission).data, status=status.HTTP_200_OK))


# ── Patient Bill Confirmation, Claim Consent & Notifications ──────────────────

def _get_patient_bill_for_user(user, bill_id: int) -> Bill:
    bill = get_object_or_404(
        Bill.objects.select_for_update(of=("self",)).select_related("visit__patient__user", "admission__patient__user"),
        Q(visit__patient__user=user) | Q(admission__patient__user=user),
        pk=bill_id,
    )
    return bill


class MeBillListView(APIView):
    """GET /api/me/bills/ — Patient views only their own combined bills."""

    permission_classes = [IsPatientOwner]

    def get(self, request):
        bills = (
            Bill.objects.filter(Q(visit__patient__user=request.user) | Q(admission__patient__user=request.user))
            .select_related("visit__patient__user", "visit__verification_check", "admission__patient__user", "admission__bed__ward", "claim_consent", "insurer_submission__claim_review__decision")
            .prefetch_related("items")
            .order_by("-created_at", "-id")
        )
        return _no_store(Response(PatientBillSerializer(bills, many=True).data, status=status.HTTP_200_OK))


class MeBillConfirmView(APIView):
    """POST /api/me/bills/<id>/confirm/ — Patient confirms combined bill."""

    permission_classes = [IsPatientOwner]

    def post(self, request, pk: int):
        now = timezone.now()
        with transaction.atomic():
            bill = _get_patient_bill_for_user(request.user, pk)
            transition_bill_status(bill, "confirmed")
            bill.confirmed_at = now
            bill.confirmed_by = request.user
            bill.changed_after_confirmation = False
            bill.dispute_note = ""
            bill.save(update_fields=["status", "confirmed_at", "confirmed_by", "changed_after_confirmation", "dispute_note"])

            if bill.visit_id and not bill.visit.patient_confirmed:
                bill.visit.patient_confirmed = True
                bill.visit.save(update_fields=["patient_confirmed"])

            patient = _bill_patient(bill)
            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="patient",
                    purpose="Confirmed combined bill",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Patient user pk=%s confirmed Bill pk=%s", request.user.pk, bill.pk)
        return _no_store(Response(PatientBillSerializer(bill).data, status=status.HTTP_200_OK))


class MeBillDisputeView(APIView):
    """POST /api/me/bills/<id>/dispute/ — Patient disputes combined bill with note, blocking claim."""

    permission_classes = [IsPatientOwner]

    def post(self, request, pk: int):
        note = (request.data.get("note") or "").strip()
        if not note:
            raise ValidationError({"note": "A dispute note is required."})

        with transaction.atomic():
            bill = _get_patient_bill_for_user(request.user, pk)
            transition_bill_status(bill, "disputed")
            bill.dispute_note = note[:500]
            bill.save(update_fields=["status", "dispute_note"])

            _notify_verified_receptionists(
                bill,
                "bill_disputed",
                f"Patient disputed Bill #{bill.pk}: {note[:160]}",
            )
            patient = _bill_patient(bill)
            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="patient",
                    purpose="Disputed bill",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Patient user pk=%s disputed Bill pk=%s", request.user.pk, bill.pk)
        return _no_store(Response(PatientBillSerializer(bill).data, status=status.HTTP_200_OK))


class MeBillClaimConsentView(APIView):
    """
    POST /api/me/bills/<id>/claim-consent/
    After confirmation, patient answers Yes (agreed=True -> claim_pending)
    or No (agreed=False -> self_pay; nothing sent to insurer).
    """

    permission_classes = [IsPatientOwner]

    def post(self, request, pk: int):
        if "agreed" not in request.data or not isinstance(request.data.get("agreed"), bool):
            raise ValidationError({"agreed": "Boolean 'agreed' (true or false) is required."})
        agreed = bool(request.data["agreed"])

        with transaction.atomic():
            bill = _get_patient_bill_for_user(request.user, pk)
            if bill.confirmed_at is None or normalize_bill_status(bill.status) != "confirmed":
                return _no_store(
                    Response(
                        {"detail": "Bill must be confirmed by patient before recording insurance claim consent."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                )

            patient = _bill_patient(bill)
            ClaimConsent.objects.update_or_create(
                bill=bill,
                defaults={"patient": patient, "agreed": agreed},
            )

            target_status = "claim_pending" if agreed else "self_pay"
            transition_bill_status(bill, target_status)
            bill.save(update_fields=["status"])

            if agreed:
                _notify_verified_receptionists(
                    bill,
                    "claim_consent_yes",
                    f"Patient consented to insurance claim for Bill #{bill.pk}; ready to send.",
                )

            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="patient",
                    purpose=f"Recorded claim consent (agreed={agreed})",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Patient user pk=%s recorded claim consent agreed=%s for Bill pk=%s", request.user.pk, agreed, bill.pk)
        return _no_store(Response(PatientBillSerializer(bill).data, status=status.HTTP_200_OK))


class NotificationListView(APIView):
    """GET /api/notifications/ — Logged-in user's own notifications only."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)[:30]
        return _no_store(Response(NotificationSerializer(qs, many=True).data, status=status.HTTP_200_OK))


class NotificationMarkReadView(APIView):
    """POST /api/notifications/<id>/read/ — Mark one own notification as read."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        notif = get_object_or_404(Notification, pk=pk, user=request.user)
        notif.read = True
        notif.save(update_fields=["read"])
        return _no_store(Response(NotificationSerializer(notif).data, status=status.HTTP_200_OK))
