"""
Automated tests for Patient & Doctor Email OTP verification and Forgot Password
using the free HTTPS Google Apps Script relay (`EMAIL_OTP_WEBHOOK_URL`).
"""

from datetime import timedelta
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from api.models import (
    Doctor,
    EmailOTPChallenge,
    Patient,
    Receptionist,
    UserVerifiedEmail,
)


def _mock_webhook_ok(captured_payloads):
    def _fake_post(url, json=None, timeout=None, **kwargs):
        captured_payloads.append((url, json))
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"ok": True}
        return resp
    return _fake_post


@override_settings(
    EMAIL_OTP_WEBHOOK_URL="https://script.google.com/macros/s/test-script/exec",
    EMAIL_OTP_WEBHOOK_SECRET="hook-secret-123",
)
class EmailOTPRecoveryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.patient_user = User.objects.create_user(
            username="pat_email_u",
            email="old.typo@gmail.com",
            password="OldPassword1!",
            first_name="Srujan",
            last_name="S",
        )
        Patient.objects.create(user=self.patient_user)

        self.doctor_user = User.objects.create_user(
            username="doc_email_u",
            email="doc.real@gmail.com",
            password="DocPassword1!",
            first_name="Dr",
            last_name="Dhanush",
        )
        Doctor.objects.create(
            user=self.doctor_user,
            license_no="LIC-EM-101",
            is_verified=True,
            licence_verified=True,
        )

        self.receptionist_user = User.objects.create_user(
            username="rec_email_u",
            email="rec@hospital.local",
            password="RecPassword1!",
        )
        Receptionist.objects.create(user=self.receptionist_user, is_verified=True)

        self.demo_patient = User.objects.create_user(
            username="demo_pat_u",
            email="ramesh@example.com",
            password="Patient123!",
        )
        Patient.objects.create(user=self.demo_patient)

    @patch("api.email_otp.requests.post")
    def test_existing_patient_updates_and_verifies_original_email_then_resets_password(self, mock_post):
        captured = []
        mock_post.side_effect = _mock_webhook_ok(captured)

        # Simulate cleared old email on existing non-demo patient before portal login
        self.patient_user.email = ""
        self.patient_user.save(update_fields=["email"])

        login_before = self.client.post(
            reverse("auth-portal-login"),
            {"username": "pat_email_u", "password": "OldPassword1!"},
            format="json",
        )
        self.assertEqual(login_before.status_code, status.HTTP_200_OK)
        self.assertFalse(login_before.data["email_verified"])
        self.assertTrue(login_before.data["email_verification_required"])

        demo_login = self.client.post(
            reverse("auth-portal-login"),
            {"username": "demo_pat_u", "password": "Patient123!"},
            format="json",
        )
        self.assertEqual(demo_login.status_code, status.HTTP_200_OK)
        self.assertFalse(demo_login.data["email_verification_required"])

        # 1. Existing unverified patient checks status after login
        self.client.force_authenticate(user=self.patient_user)
        st_res = self.client.get(reverse("auth-email-verification"))
        self.assertEqual(st_res.status_code, status.HTTP_200_OK)
        self.assertTrue(st_res.data["supported"])
        self.assertEqual(st_res.data["current_email"], "")
        self.assertFalse(st_res.data["is_verified"])
        self.assertFalse(st_res.data["exempt"])

        # 2. Enters original real Gmail ID & requests OTP
        send_res = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "Srujan.Real@Gmail.com"},
            format="json",
        )
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(captured), 1)
        url, body = captured[0]
        self.assertEqual(url, "https://script.google.com/macros/s/test-script/exec")
        self.assertEqual(body["secret"], "hook-secret-123")
        self.assertEqual(body["to"], "srujan.real@gmail.com")
        otp1 = body["otp"]
        self.assertEqual(len(otp1), 6)

        # User email has NOT changed before OTP is verified
        self.patient_user.refresh_from_db()
        self.assertEqual(self.patient_user.email, "")

        # 3. Verify OTP authenticates & updates user.email + UserVerifiedEmail
        ver_res = self.client.post(
            reverse("auth-email-verification-verify-otp"),
            {"email": "srujan.real@gmail.com", "otp": otp1},
            format="json",
        )
        self.assertEqual(ver_res.status_code, status.HTTP_200_OK)
        self.assertTrue(ver_res.data["is_verified"])
        self.patient_user.refresh_from_db()
        self.assertEqual(self.patient_user.email, "srujan.real@gmail.com")
        self.assertTrue(UserVerifiedEmail.objects.get(user=self.patient_user).is_verified)

        # Subsequent login has gate cleared
        login_after = self.client.post(
            reverse("auth-portal-login"),
            {"username": "pat_email_u", "password": "OldPassword1!"},
            format="json",
        )
        self.assertEqual(login_after.status_code, status.HTTP_200_OK)
        self.assertTrue(login_after.data["email_verified"])
        self.assertFalse(login_after.data["email_verification_required"])

        # 4. Log out & reset forgotten password via Email OTP
        self.client.force_authenticate(user=None)
        req_res = self.client.post(
            reverse("auth-password-reset-request"),
            {"identifier": "pat_email_u"},
            format="json",
        )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(captured), 2)
        reset_otp = captured[1][1]["otp"]

        conf_res = self.client.post(
            reverse("auth-password-reset-confirm"),
            {
                "identifier": "srujan.real@gmail.com",
                "otp": reset_otp,
                "new_password": "BrandNewStrong99!",
            },
            format="json",
        )
        self.assertEqual(conf_res.status_code, status.HTTP_200_OK)

        # 5. Reusing same OTP fails; new password works
        reuse_res = self.client.post(
            reverse("auth-password-reset-confirm"),
            {"identifier": "pat_email_u", "otp": reset_otp, "new_password": "AnotherPassword99!"},
            format="json",
        )
        self.assertEqual(reuse_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.patient_user.refresh_from_db()
        self.assertTrue(self.patient_user.check_password("BrandNewStrong99!"))

    @patch("api.email_otp.requests.post")
    def test_signup_with_email_otp_and_conflict_prevention(self, mock_post):
        captured = []
        mock_post.side_effect = _mock_webhook_ok(captured)

        # Cannot claim email already used by another account
        dup = self.client.post(
            reverse("auth-register-send-email-otp"),
            {"email": "doc.real@gmail.com"},
            format="json",
        )
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Send signup OTP for fresh patient email
        ok = self.client.post(
            reverse("auth-register-send-email-otp"),
            {"email": "fresh.user@gmail.com"},
            format="json",
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK)
        otp = captured[0][1]["otp"]

        # Complete registration with verified OTP
        reg = self.client.post(
            reverse("auth-register"),
            {
                "role": "patient",
                "username": "fresh_email_pat",
                "email": "fresh.user@gmail.com",
                "email_otp": otp,
                "password": "FreshUserPass1!",
                "first_name": "Fresh",
                "last_name": "Patient",
            },
            format="json",
        )
        self.assertEqual(reg.status_code, status.HTTP_201_CREATED)
        self.assertTrue(reg.data["email_verified"])
        rec = UserVerifiedEmail.objects.get(user__username="fresh_email_pat")
        self.assertTrue(rec.is_verified)
        self.assertEqual(rec.email, "fresh.user@gmail.com")

    @patch("api.email_otp.requests.post")
    def test_role_exclusions_demo_exempt_and_non_json_webhook_error(self, mock_post):
        # Receptionist is excluded
        self.client.force_authenticate(user=self.receptionist_user)
        rec_st = self.client.get(reverse("auth-email-verification"))
        self.assertFalse(rec_st.data["supported"])
        rec_send = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "staff@gmail.com"},
            format="json",
        )
        self.assertEqual(rec_send.status_code, status.HTTP_403_FORBIDDEN)

        # Demo .example.com / .local patient is marked exempt
        self.client.force_authenticate(user=self.demo_patient)
        demo_st = self.client.get(reverse("auth-email-verification"))
        self.assertTrue(demo_st.data["supported"])
        self.assertTrue(demo_st.data["exempt"])
        demo_send = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "ramesh@example.com"},
            format="json",
        )
        self.assertEqual(demo_send.status_code, status.HTTP_400_BAD_REQUEST)

        # Unauthenticated password reset on unverified account returns generic 200 without sending email
        self.client.force_authenticate(user=None)
        unverified_req = self.client.post(
            reverse("auth-password-reset-request"),
            {"identifier": "pat_email_u"},
            format="json",
        )
        self.assertEqual(unverified_req.status_code, status.HTTP_200_OK)
        mock_post.assert_not_called()

        # Non-JSON response from misconfigured Apps Script fails cleanly with 502
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.json.side_effect = json.JSONDecodeError("Expecting value", "<html>Sign in</html>", 0)
        mock_post.return_value = bad_resp

        self.client.force_authenticate(user=self.doctor_user)
        fail_res = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "doc.real@gmail.com"},
            format="json",
        )
        self.assertEqual(fail_res.status_code, status.HTTP_502_BAD_GATEWAY)

    @patch("api.email_otp.requests.post")
    def test_otp_lockout_and_cooldown_limits(self, mock_post):
        captured = []
        mock_post.side_effect = _mock_webhook_ok(captured)
        self.client.force_authenticate(user=self.doctor_user)

        r1 = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "doc.real@gmail.com"},
            format="json",
        )
        self.assertEqual(r1.status_code, status.HTTP_200_OK)

        # Cooldown blocks immediate second OTP
        r2 = self.client.post(
            reverse("auth-email-verification-send-otp"),
            {"email": "doc.real@gmail.com"},
            format="json",
        )
        self.assertEqual(r2.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # 5 wrong attempts invalidate challenge
        for _ in range(5):
            bad = self.client.post(
                reverse("auth-email-verification-verify-otp"),
                {"email": "doc.real@gmail.com", "otp": "000000"},
                format="json",
            )
            self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Even correct OTP fails after 5 attempts
        good_otp = captured[0][1]["otp"]
        after = self.client.post(
            reverse("auth-email-verification-verify-otp"),
            {"email": "doc.real@gmail.com", "otp": good_otp},
            format="json",
        )
        self.assertEqual(after.status_code, status.HTTP_400_BAD_REQUEST)
        # Age challenge past cooldown to confirm TTL invalidation too
        EmailOTPChallenge.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertFalse(
            EmailOTPChallenge.verify_and_consume(
                email="doc.real@gmail.com",
                purpose=EmailOTPChallenge.PURPOSE_VERIFY_EMAIL,
                raw_otp=good_otp,
                user=self.doctor_user,
            )[0]
        )
