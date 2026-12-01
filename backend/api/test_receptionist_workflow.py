"""
Automated tests for Receptionist Dashboard, Bed Management, Combined Discharge Billing,
Patient Confirmation, ClaimConsent, Mock Insurer Accept/Reject Notifications, and Privacy/RBAC.
"""

from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.bill_state_machine import transition_bill_status
from api.models import (
    AccessLog,
    Admission,
    Bed,
    Bill,
    BillItem,
    ClaimConsent,
    ClinicalVisit,
    EmergencyContact,
    InsurerSubmission,
    Notification,
    Ward,
)
from api.tests import auth_client, make_doctor, make_patient, make_receptionist


class ReceptionistWorkflowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.pat_user, self.pat = make_patient(username="recflow_pat1")
        self.pat.blood_group = "O+"
        self.pat.abha_id = "91-1111-2222-3333"
        self.pat.address = "99 Private Street"
        self.pat.save()
        EmergencyContact.objects.create(patient=self.pat, name="Sunita Devi", phone="+91-9000011111", relation="Mother")

        self.other_pat_user, self.other_pat = make_patient(username="recflow_pat2")

        self.doc_user, self.doc = make_doctor(username="recflow_doc", is_verified=True)
        self.doc.licence_verified = True
        self.doc.save(update_fields=["licence_verified"])

        self.rec_user, self.rec = make_receptionist(username="recflow_rec", is_verified=True)

        self.ward = Ward.objects.create(name="General Ward A")
        self.bed1 = Bed.objects.create(ward=self.ward, label="A-101", status=Bed.STATUS_FREE)
        self.bed2 = Bed.objects.create(ward=self.ward, label="A-102", status=Bed.STATUS_FREE)

        self.visit = ClinicalVisit.objects.create(
            patient=self.pat,
            doctor=self.doc,
            doctor_name="Dr. Flow",
            symptoms="Fever",
            diagnosis="Viral Fever",
            treatment="Paracetamol + fluids",
        )
        self.bill = Bill.objects.create(visit=self.visit, status="draft")
        BillItem.objects.create(
            bill=self.bill,
            description="Outpatient Consultation",
            category="OTHER",
            origin=BillItem.ORIGIN_VISIT,
            amount=Decimal("500.00"),
        )
        self.bill.recalculate_totals()

        self.rec_client = self._auth(self.rec_user)
        self.pat_client = self._auth(self.pat_user)
        self.other_pat_client = self._auth(self.other_pat_user)

    def _auth(self, user, *, face_verified: bool = False) -> APIClient:
        c = APIClient()
        ref = RefreshToken.for_user(user)
        acc = ref.access_token
        if face_verified:
            acc["face_verified"] = True
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {acc}")
        return c

    def test_illegal_bill_state_transitions_rejected(self):
        from rest_framework.exceptions import ValidationError

        # Direct transition draft -> sent or draft -> confirmed must raise ValidationError
        with self.assertRaises(ValidationError):
            transition_bill_status(self.bill, "sent")
        with self.assertRaises(ValidationError):
            transition_bill_status(self.bill, "confirmed")

        # API send-claim before confirmation + consent=Yes must fail
        res = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_full_workflow_merge_confirm_consent_yes_accept_and_idempotency(self):
        # 1. Verify draft bill -> verified
        v_res = self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(v_res.status_code, status.HTTP_200_OK)
        self.assertEqual(v_res.data["status"], "verified")

        # 2. Merge discharge items into SAME bill -> awaiting_patient
        d_res = self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {
                "days_stayed": 2,
                "items": [{"description": "Discharge Medication Kit", "category": "MEDICINE", "amount": "450.00"}],
            },
            format="json",
        )
        self.assertEqual(d_res.status_code, status.HTTP_200_OK)
        self.assertEqual(d_res.data["status"], "awaiting_patient")
        # Original (500) + 2*1500 (3000) + 450 = 3950.00
        self.assertEqual(Decimal(d_res.data["total_amount"]), Decimal("3950.00"))
        origins = {it["origin"] for it in d_res.data["items"]}
        self.assertEqual(origins, {"visit", "discharge"})

        # 3. Cannot send claim before patient confirms & consents
        premature = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(premature.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Patient confirms combined bill
        c_res = self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(c_res.status_code, status.HTTP_200_OK)
        self.assertEqual(c_res.data["status"], "confirmed")
        self.assertIsNotNone(c_res.data["confirmed_at"])

        # Cannot send claim before ClaimConsent=Yes
        no_consent = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(no_consent.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Patient answers Yes to insurance question
        con_res = self.pat_client.post(
            reverse("patient-me-bill-consent", args=[self.bill.pk]),
            {"agreed": True},
            format="json",
        )
        self.assertEqual(con_res.status_code, status.HTTP_200_OK)
        self.assertEqual(con_res.data["status"], "claim_pending")
        self.assertTrue(ClaimConsent.objects.get(bill=self.bill).agreed)

        # 6. Mock insurer queues ClaimReview; payload strictly minimal; idempotent
        mock_reply = {
            "status": "sent",
            "review_status": "received",
            "adapter": "MockInsurerAdapter",
            "reference_id": "MOCK-INS-ACC1",
            "received_fields": ["bill", "diagnosis", "patient_identifier", "treatment"],
        }
        with patch("api.receptionist_views.MockInsurerAdapter.submit_claim", return_value=mock_reply) as mock_ins:
            s1 = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
            self.assertEqual(s1.status_code, status.HTTP_200_OK)
            self.assertEqual(s1.data["status"], "sent")
            self.assertEqual(mock_ins.call_count, 1)

            sent_payload = mock_ins.call_args.args[0]
            self.assertEqual(set(sent_payload.keys()), {"patient_identifier", "bill", "diagnosis", "treatment"})

            # Double send must fail with 409 and NOT create a second submission
            s2 = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
            self.assertEqual(s2.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(mock_ins.call_count, 1)

        self.assertEqual(InsurerSubmission.objects.filter(bill=self.bill).count(), 1)
        from api.models import ClaimReview, InsurerReviewer
        from django.contrib.auth.models import User

        rev_user = User.objects.create_user(username="recflow_insrev", password="Password123!")
        InsurerReviewer.objects.create(user=rev_user, is_verified=True)
        rev_client, _ = auth_client("recflow_insrev", "Password123!")
        review = ClaimReview.objects.get(submission__bill=self.bill)
        rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))
        app_res = rev_client.post(reverse("insurer-claim-approve", args=[review.pk]), {}, format="json")
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)
        self.assertEqual(app_res.data["status"], "accepted")
        self.assertTrue(Notification.objects.filter(user=self.rec_user, bill=self.bill, type="claim_accepted").exists())
        self.assertTrue(Notification.objects.filter(user=self.pat_user, bill=self.bill, type="claim_accepted").exists())

    def test_consent_no_stays_self_pay_and_sends_nothing(self):
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Dressing", "category": "OTHER", "amount": "150.00"}]},
            format="json",
        )
        self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")
        con_no = self.pat_client.post(
            reverse("patient-me-bill-consent", args=[self.bill.pk]),
            {"agreed": False},
            format="json",
        )
        self.assertEqual(con_no.status_code, status.HTTP_200_OK)
        self.assertEqual(con_no.data["status"], "self_pay")

        send_res = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(send_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(InsurerSubmission.objects.filter(bill=self.bill).count(), 0)

    def test_insurer_reject_notifies_both_and_dispute_blocks_claim(self):
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Lab Test", "category": "LAB", "amount": "800.00"}]},
            format="json",
        )
        # Patient disputes -> blocks claim
        disp = self.pat_client.post(
            reverse("patient-me-bill-dispute", args=[self.bill.pk]),
            {"note": "Lab was not performed"},
            format="json",
        )
        self.assertEqual(disp.status_code, status.HTTP_200_OK)
        self.assertEqual(disp.data["status"], "disputed")
        self.assertEqual(self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json").status_code, status.HTTP_400_BAD_REQUEST)

        # Resolve -> re-merge -> confirm -> consent Yes -> insurer rejects -> both notified
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Adjusted Fee", "category": "OTHER", "amount": "100.00"}]},
            format="json",
        )
        self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")
        self.pat_client.post(reverse("patient-me-bill-consent", args=[self.bill.pk]), {"agreed": True}, format="json")

        send_res = self.rec_client.post(reverse("billing-send-claim", args=[self.bill.pk]), {}, format="json")
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertEqual(send_res.data["status"], "sent")

        from api.models import ClaimReview, InsurerReviewer
        from django.contrib.auth.models import User

        rev_user = User.objects.create_user(username="recflow_insrev_rej", password="Password123!")
        InsurerReviewer.objects.create(user=rev_user, is_verified=True)
        rev_client, _ = auth_client("recflow_insrev_rej", "Password123!")
        review = ClaimReview.objects.get(submission__bill=self.bill)
        rev_client.get(reverse("insurer-claim-detail", args=[review.pk]))
        rej_res = rev_client.post(
            reverse("insurer-claim-reject", args=[review.pk]),
            {"reason_code": "not_covered", "note": "Policy exclusion"},
            format="json",
        )
        self.assertEqual(rej_res.status_code, status.HTTP_200_OK)
        self.assertEqual(rej_res.data["status"], "rejected")
        self.assertTrue(Notification.objects.filter(user=self.rec_user, bill=self.bill, type="claim_rejected").exists())
        self.assertTrue(Notification.objects.filter(user=self.pat_user, bill=self.bill, type="claim_rejected").exists())

    def test_editing_after_confirmation_forces_reconfirmation(self):
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.rec_client.post(
            reverse("billing-add-discharge", args=[self.bill.pk]),
            {"items": [{"description": "Bed", "category": "ROOM", "amount": "1000.00"}]},
            format="json",
        )
        self.pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json")

        # Edit line items after confirmation -> changed_after_confirmation=True & back to awaiting_patient
        edit_res = self.rec_client.patch(
            reverse("billing-items-edit", args=[self.bill.pk]),
            {"items": [{"description": "Updated Bed Charge", "category": "ROOM", "origin": "discharge", "amount": "1200.00"}]},
            format="json",
        )
        self.assertEqual(edit_res.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_res.data["status"], "awaiting_patient")
        self.assertTrue(edit_res.data["changed_after_confirmation"])
        self.assertIsNone(edit_res.data["confirmed_at"])

    def test_bed_management_occupied_rejected_transfer_discharge_clean(self):
        # Assign pat to bed1
        a1 = self.rec_client.post(
            reverse("admission-list-create"),
            {"bed_id": self.bed1.pk, "tag_token": self.pat.tag_token, "diagnosis": "Observation"},
            format="json",
        )
        self.assertEqual(a1.status_code, status.HTTP_201_CREATED)
        adm_id = a1.data["id"]

        # Assigning second patient to occupied bed1 MUST fail 409
        a2 = self.rec_client.post(
            reverse("admission-list-create"),
            {"bed_id": self.bed1.pk, "patient_id": self.other_pat.pk},
            format="json",
        )
        self.assertEqual(a2.status_code, status.HTTP_409_CONFLICT)

        # Transfer adm_id to bed2 -> bed1 becomes cleaning, bed2 occupied
        tr = self.rec_client.post(reverse("admission-transfer", args=[adm_id]), {"bed_id": self.bed2.pk}, format="json")
        self.assertEqual(tr.status_code, status.HTTP_200_OK)
        self.bed1.refresh_from_db()
        self.bed2.refresh_from_db()
        self.assertEqual(self.bed1.status, Bed.STATUS_CLEANING)
        self.assertEqual(self.bed2.status, Bed.STATUS_OCCUPIED)

        # Discharge -> bed2 becomes cleaning -> mark cleaned -> free
        dc = self.rec_client.post(reverse("admission-discharge", args=[adm_id]), {}, format="json")
        self.assertEqual(dc.status_code, status.HTTP_200_OK)
        self.bed2.refresh_from_db()
        self.assertEqual(self.bed2.status, Bed.STATUS_CLEANING)

        cl = self.rec_client.post(reverse("bed-mark-cleaned", args=[self.bed2.pk]), {}, format="json")
        self.assertEqual(cl.status_code, status.HTTP_200_OK)
        self.bed2.refresh_from_db()
        self.assertEqual(self.bed2.status, Bed.STATUS_FREE)

    def test_privacy_rbac_isolation_and_public_card_invariants(self):
        # Receptionist cannot access doctor clinical records or patient photo
        self.assertEqual(self.rec_client.get(reverse("doctor-records", args=[self.pat.tag_token])).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.rec_client.get(reverse("doctor-record-photo", args=[self.pat.tag_token])).status_code, status.HTTP_403_FORBIDDEN)

        # Receptionist billing queue excludes photo, medical_records, abha_id, address, allergies
        q_res = self.rec_client.get(reverse("billing-queue"))
        self.assertEqual(q_res.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", q_res["Cache-Control"])
        row = next(r for r in q_res.data if r["id"] == self.bill.pk)
        for forbidden in ("photo", "medical_records", "abha_id", "address", "allergies"):
            self.assertNotIn(forbidden, row)

        # Patient B cannot read or confirm Patient A's bill or notifications
        Notification.objects.create(user=self.pat_user, type="bill_ready", bill=self.bill, message="Secret bill notice")
        other_bills = self.other_pat_client.get(reverse("patient-me-bills"))
        self.assertEqual(other_bills.status_code, status.HTTP_200_OK)
        self.assertEqual(len(other_bills.data), 0)
        self.assertEqual(
            self.other_pat_client.post(reverse("patient-me-bill-confirm", args=[self.bill.pk]), {}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        other_notifs = self.other_pat_client.get(reverse("notifications-list"))
        self.assertEqual(len(other_notifs.data), 0)

        # Public API response still hides name, photo, DOB, address, ABHA ID, and contact name
        pub = APIClient().get(reverse("public-tag", args=[self.pat.tag_token]))
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        pub_str = str(pub.json())
        for secret in ("Alice", "Smith", "Sunita Devi", "91-1111-2222-3333", "99 Private Street"):
            self.assertNotIn(secret, pub_str)
        for forbidden in ("photo", "dob", "address", "abha_id"):
            self.assertNotIn(forbidden, pub.json())

        # Audit log records actions
        self.rec_client.post(reverse("billing-verify", args=[self.bill.pk]), {}, format="json")
        self.assertTrue(AccessLog.objects.filter(patient=self.pat, role="receptionist").exists())
