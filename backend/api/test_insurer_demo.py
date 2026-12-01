"""
Tests for the Simulated Insurer Demo Dashboard & Two-Step AI + Manual Review Workflow.
All NVIDIA NIM calls are mocked; never calls external endpoints.
"""

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from api.insurer_claim_service import NIMClaimError, execute_ai_claim_check, transition_claim_status
from api.models import (
    AIClaimCheck,
    Bill,
    BillItem,
    ClaimReview,
    ClinicalVisit,
    InsurerReviewer,
    InsurerSubmission,
    Notification,
    ReviewDecision,
)
from api.tests import auth_client, make_doctor, make_patient, make_receptionist


class InsurerDemoWorkflowTests(APITestCase):
    def setUp(self):
        self.pat_user, self.pat = make_patient(username="insdemo_pat1")
        self.pat_user.first_name = "Priya"
        self.pat_user.last_name = "Nair"
        self.pat_user.save(update_fields=["first_name", "last_name"])
        self.pat.blood_group = "A+"
        self.pat.allergies = "Penicillin"
        self.pat.address = "12 MG Road"
        self.pat.abha_id = "12-3456-7890-1234"
        self.pat.save()

        self.pat2_user, self.pat2 = make_patient(username="insdemo_pat2")
        self.doc_user, self.doc = make_doctor(username="insdemo_doc", is_verified=True)
        self.doc.licence_verified = True
        self.doc.save(update_fields=["licence_verified"])

        self.rec_user, self.rec = make_receptionist(username="insdemo_rec", is_verified=True)

        self.rev_user = User.objects.create_user(username="insdemo_rev", password="TestPass123!")
        self.rev = InsurerReviewer.objects.create(user=self.rev_user, is_verified=True)

        self.pat_client, _ = auth_client("insdemo_pat1", "TestPass123!")
        self.pat2_client, _ = auth_client("insdemo_pat2", "TestPass123!")
        self.rec_client, _ = auth_client("insdemo_rec", "TestPass123!")
        self.rev_client, _ = auth_client("insdemo_rev", "TestPass123!")

        self.visit = ClinicalVisit.objects.create(
            patient=self.pat,
            doctor=self.doc,
            visit_date=timezone.localdate(),
            symptoms=["Fever"],
            diagnosis="Viral Fever",
            treatment="Hydration and antipyretics",
        )
        self.bill = Bill.objects.create(visit=self.visit, status="draft", total_amount=Decimal("500.00"))
        BillItem.objects.create(
            bill=self.bill,
            description="Outpatient Consultation",
            category="CONSULTATION",
            amount=Decimal("500.00"),
            origin=BillItem.ORIGIN_VISIT,
        )

    def _prepare_and_send_claim(self) -> ClaimReview:
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Discharge Kit", "category": "OTHER", "amount": "200.00"}]},
            format="json",
        )
        self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")
        self.pat_client.post(reverse("patient-me-bill-consent", args=[self.bill.pk]), {"agreed": True}, format="json")
        send_res = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        return ClaimReview.objects.get(submission__bill=self.bill)

    def test_claim_blocked_without_patient_confirmation_and_consent_yes(self):
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Kit", "category": "OTHER", "amount": "100.00"}]},
            format="json",
        )
        # No confirmation yet
        r1 = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(r1.status_code, status.HTTP_400_BAD_REQUEST)

        # Confirm, then answer No to consent
        self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")
        self.pat_client.post(reverse("patient-me-bill-consent", args=[self.bill.pk]), {"agreed": False}, format="json")
        r2 = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(InsurerSubmission.objects.filter(bill=self.bill).exists())

    def test_ai_step_never_sets_accepted_or_rejected_and_nim_payload_is_minimal(self):
        review = self._prepare_and_send_claim()
        captured_payloads = []

        def fake_eval(_self, payload):
            captured_payloads.append(payload)
            return {
                "recommendation": "approve",
                "reasons": ["Items match Viral Fever treatment."],
                "confidence": 0.92,
            }

        with patch("api.insurer_claim_service.NIMClaimReviewService.evaluate_claim", new=fake_eval):
            res = self.rev_client.post(reverse("insurer-claim-run-ai", args=[review.pk]), {}, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        review.refresh_from_db()
        self.assertEqual(review.status, ClaimReview.STATUS_AI_CHECKED)
        self.assertNotIn(review.status, ("accepted", "rejected"))
        self.assertEqual(len(captured_payloads), 1)
        self.assertEqual(set(captured_payloads[0].keys()), {"patient_identifier", "bill", "diagnosis", "treatment"})
        self.assertNotIn("Priya Nair", str(captured_payloads[0]))

    def test_nim_failure_or_invalid_json_leaves_claim_in_manual_review(self):
        review = self._prepare_and_send_claim()
        with patch(
            "api.insurer_claim_service.NIMClaimReviewService.evaluate_claim",
            side_effect=NIMClaimError("NIM output is not valid JSON."),
        ):
            res = self.rev_client.post(reverse("insurer-claim-run-ai", args=[review.pk]), {}, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], ClaimReview.STATUS_AI_UNAVAILABLE)
        self.assertEqual(res.data["ai_suggestion"]["ai_status"], "ai_unavailable")
        self.assertEqual(res.data["ai_suggestion"]["recommendation"], "review")
        self.assertTrue(len(res.data["ai_suggestion"]["flags_json"]) >= 5)

        # Manual review still works cleanly after ai_unavailable
        open_res = self.rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))
        self.assertEqual(open_res.data["status"], ClaimReview.STATUS_IN_MANUAL_REVIEW)

    @override_settings(INSURER_MAX_ITEM_AMOUNT="1000.00")
    def test_deterministic_rules_flag_mismatch_duplicate_missing_diag_and_over_limit(self):
        review = self._prepare_and_send_claim()
        # Add duplicate item and over-limit item, tamper payload total & clear diagnosis
        BillItem.objects.create(
            bill=self.bill,
            description="Outpatient Consultation",
            category="CONSULTATION",
            amount=Decimal("500.00"),
            origin=BillItem.ORIGIN_VISIT,
        )
        sub = review.submission
        sub.payload_json = {
            "patient_identifier": f"PAT-{self.pat.pk}",
            "bill": {
                "id": self.bill.pk,
                "total_amount": "9999.00",  # mismatch
                "items": [
                    {"description": "Outpatient Consultation", "amount": "500.00", "origin": "visit"},
                    {"description": "MRI Scan", "amount": "1500.00", "origin": "discharge"},  # over 1000.00
                ],
            },
            "diagnosis": "",  # missing
            "treatment": "Rest",
        }
        sub.save(update_fields=["payload_json"])

        with patch(
            "api.insurer_claim_service.NIMClaimReviewService.evaluate_claim",
            return_value={"recommendation": "approve", "reasons": ["Looks fine"], "confidence": 0.99},
        ):
            ai_check = execute_ai_claim_check(review, actor_user=self.rev_user)

        flags_by_rule = {f["rule"]: f["passed"] for f in ai_check.flags_json}
        self.assertFalse(flags_by_rule["total_matches_items"])
        self.assertFalse(flags_by_rule["no_duplicate_items"])
        self.assertFalse(flags_by_rule["diagnosis_and_treatment_present"])
        self.assertFalse(flags_by_rule["item_amount_within_limit"])
        # Failed deterministic rule must force at least 'review' even if NIM said 'approve'
        self.assertEqual(ai_check.recommendation, AIClaimCheck.REC_REVIEW)

    def test_reject_without_reason_refused_and_illegal_transitions_rejected(self):
        review = self._prepare_and_send_claim()

        # Cannot approve/reject directly from 'received' before manual review
        premature = self.rev_client.post(reverse("insurer-claim-approve", args=[review.pk]), {}, format="json")
        self.assertEqual(premature.status_code, status.HTTP_400_BAD_REQUEST)

        # Open for manual review
        self.rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))

        # Reject without reason -> 400
        no_reason = self.rev_client.post(reverse("insurer-claim-reject", args=[review.pk]), {}, format="json")
        self.assertEqual(no_reason.status_code, status.HTTP_400_BAD_REQUEST)

        # Direct illegal state transition test
        review.refresh_from_db()
        with self.assertRaises(Exception):
            transition_claim_status(review, "received")

    def test_double_decision_blocked_and_accept_reject_notify_both_and_record_ai_override(self):
        review = self._prepare_and_send_claim()
        # AI suggests reject, human approves -> ai_overridden = True
        with patch(
            "api.insurer_claim_service.NIMClaimReviewService.evaluate_claim",
            return_value={"recommendation": "reject", "reasons": ["Unusual item"], "confidence": 0.85},
        ):
            self.rev_client.post(reverse("insurer-claim-run-ai", args=[review.pk]), {}, format="json")

        # Approve directly from 'ai_checked' without needing to re-open detail view
        app1 = self.rev_client.post(reverse("insurer-claim-approve", args=[review.pk]), {"note": "Verified"}, format="json")
        self.assertEqual(app1.status_code, status.HTTP_200_OK)
        self.assertEqual(app1.data["status"], "accepted")
        self.assertTrue(app1.data["decision"]["ai_overridden"])

        # Double decision returns 409 and does not duplicate notifications
        app2 = self.rev_client.post(reverse("insurer-claim-reject", args=[review.pk]), {"reason_code": "other"}, format="json")
        self.assertEqual(app2.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(ReviewDecision.objects.filter(review=review).count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.rec_user, bill=self.bill, type="claim_accepted").count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.pat_user, bill=self.bill, type="claim_accepted").count(), 1)

    def test_request_more_info_and_reject_flow(self):
        review = self._prepare_and_send_claim()
        self.rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))

        info_res = self.rev_client.post(
            reverse("insurer-claim-request-info", args=[review.pk]),
            {"message": "Upload discharge summary"},
            format="json",
        )
        self.assertEqual(info_res.status_code, status.HTTP_200_OK)
        self.assertEqual(info_res.data["status"], "more_info_requested")
        self.assertTrue(Notification.objects.filter(user=self.rec_user, bill=self.bill, type="claim_more_info").exists())

        rej_res = self.rev_client.post(
            reverse("insurer-claim-reject", args=[review.pk]),
            {"reason_code": "not_covered", "note": "Excluded item"},
            format="json",
        )
        self.assertEqual(rej_res.status_code, status.HTTP_200_OK)
        self.assertEqual(rej_res.data["status"], "rejected")
        self.assertTrue(Notification.objects.filter(user=self.rec_user, bill=self.bill, type="claim_rejected").exists())
        self.assertTrue(Notification.objects.filter(user=self.pat_user, bill=self.bill, type="claim_rejected").exists())

    def test_rbac_privacy_isolation_and_public_card_unchanged(self):
        review = self._prepare_and_send_claim()

        # Receptionist & Patient get 403 on insurer endpoints
        self.assertEqual(self.rec_client.get(reverse("insurer-claim-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.pat_client.get(reverse("insurer-claim-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.pat_client.post(reverse("insurer-claim-approve", args=[review.pk]), {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Patient 2 cannot read Patient 1's bill/claim
        pat2_bills = self.pat2_client.get(reverse("patient-me-bills"))
        self.assertEqual(pat2_bills.status_code, status.HTTP_200_OK)
        self.assertEqual(pat2_bills.data, [])
        self.assertEqual(
            self.pat2_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Reviewer detail response must NOT leak photo, history, allergies, access logs, or contact details
        det = self.rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))
        self.assertEqual(det.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", det.headers.get("Cache-Control", ""))
        raw_str = str(det.data)
        self.assertNotIn("Penicillin", raw_str)
        self.assertNotIn("12 MG Road", raw_str)
        self.assertNotIn("Priya Nair", raw_str)

        # Reviewer cannot access doctor clinical records or photo
        self.assertEqual(
            self.rev_client.get(reverse("doctor-records", kwargs={"tag_token": self.pat.tag_token})).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Public card still hides name, photo, DOB, address, ABHA ID, and contact name
        pub = self.client.get(reverse("public-tag", kwargs={"tag_token": self.pat.tag_token}))
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        for forbidden in ("full_name", "photo", "date_of_birth", "address", "abha_id", "contact_name"):
            self.assertNotIn(forbidden, pub.data)
        self.assertNotIn("Priya Nair", str(pub.data))
