"""
Automated tests for Patient & Doctor WhatsApp OTP recovery phone & password reset
using Meta WhatsApp Cloud API (no Twilio Free API).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.models import UserRecoveryPhone, WhatsAppOTPChallenge
from api.tests import make_doctor, make_patient, make_receptionist


class WhatsAppOTPRecoveryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        self.patient_user, self.patient = make_patient(username="wa_patient")
        self.patient_user.set_password("OldPass123!")
        self.patient_user.save()

        self.doctor_user, self.doctor = make_doctor(username="wa_doctor", is_verified=True)
        self.doctor.licence_verified = True
        self.doctor.save()
        self.doctor_user.set_password("OldDocPass123!")
        self.doctor_user.save()

        self.recep_user, _ = make_receptionist(username="wa_recep")
        self.recep_user.set_password("RecepPass123!")
        self.recep_user.save()

    @override_settings(
        META_WHATSAPP_TOKEN="meta-test-token",
        META_WHATSAPP_PHONE_NUMBER_ID="1234567890",
        META_WHATSAPP_OTP_TEMPLATE="auth_otp_tpl",
        DEBUG=False,
    )
    @patch("api.whatsapp_otp.requests.post")
    def test_existing_patient_binds_phone_and_resets_password_via_meta_whatsapp(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_post.return_value = mock_resp

        # 1. Existing patient logs in and adds + verifies phone
        auth_client = APIClient()
        auth_client.force_authenticate(user=self.patient_user)

        st = auth_client.get(reverse("auth-recovery-phone"))
        self.assertEqual(st.status_code, status.HTTP_200_OK)
        self.assertFalse(st.data["is_verified"])

        with patch("api.models.secrets.randbelow", return_value=234567):
            send_res = auth_client.post(
                reverse("auth-recovery-phone-send-otp"),
                {"phone": "9876543210"},
                format="json",
            )
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("dev_otp", send_res.data)
        self.assertEqual(send_res.data["phone"], "+919876543210")

        # Verify Meta Graph API payload was used (not Twilio)
        called_url = mock_post.call_args.args[0]
        called_json = mock_post.call_args.kwargs["json"]
        self.assertIn("graph.facebook.com", called_url)
        self.assertEqual(called_json["messaging_product"], "whatsapp")
        self.assertEqual(called_json["to"], "919876543210")
        self.assertEqual(called_json["template"]["name"], "auth_otp_tpl")

        verify_res = auth_client.post(
            reverse("auth-recovery-phone-verify-otp"),
            {"phone": "+919876543210", "otp": "334567"},
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_res.data["is_verified"])

        # Old refresh token should get blacklisted upon password reset
        old_refresh = RefreshToken.for_user(self.patient_user)

        # 2. Request password reset OTP on WhatsApp
        with patch("api.models.secrets.randbelow", return_value=555555):
            req_res = self.client.post(
                reverse("auth-password-reset-request"),
                {"identifier": "+919876543210"},
                format="json",
            )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)

        # Wrong OTP increments attempts; right OTP updates password
        bad_confirm = self.client.post(
            reverse("auth-password-reset-confirm"),
            {"identifier": "wa_patient", "otp": "000000", "new_password": "NewSecurePass99!"},
            format="json",
        )
        self.assertEqual(bad_confirm.status_code, status.HTTP_400_BAD_REQUEST)

        good_confirm = self.client.post(
            reverse("auth-password-reset-confirm"),
            {"identifier": "wa_patient", "otp": "655555", "new_password": "NewSecurePass99!"},
            format="json",
        )
        self.assertEqual(good_confirm.status_code, status.HTTP_200_OK)

        self.patient_user.refresh_from_db()
        self.assertTrue(self.patient_user.check_password("NewSecurePass99!"))
        self.assertFalse(self.patient_user.check_password("OldPass123!"))

        # Blacklisted refresh token must fail
        ref_res = self.client.post(reverse("auth-refresh"), {"refresh": str(old_refresh)}, format="json")
        self.assertEqual(ref_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_doctor_reset_still_enforces_two_step_face_auth_and_non_patient_doctor_blocked(self):
        # Non-(patient|doctor) roles are blocked from recovery phone setup
        r_client = APIClient()
        r_client.force_authenticate(user=self.recep_user)
        r_res = r_client.get(reverse("auth-recovery-phone"))
        self.assertEqual(r_res.status_code, status.HTTP_403_FORBIDDEN)

        # Verified doctor resets password via WhatsApp OTP
        UserRecoveryPhone.objects.create(user=self.doctor_user, phone="+919988776655", is_verified=True)
        with patch("api.models.secrets.randbelow", return_value=111111):
            req_res = self.client.post(
                reverse("auth-password-reset-request"),
                {"identifier": "wa_doctor"},
                format="json",
            )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)

        conf_res = self.client.post(
            reverse("auth-password-reset-confirm"),
            {"identifier": "+919988776655", "otp": "211111", "new_password": "DocNewPass99!"},
            format="json",
        )
        self.assertEqual(conf_res.status_code, status.HTTP_200_OK)
        self.assertEqual(conf_res.data["role"], "doctor")

        # Signing in still requires Step-2 Face Auth (never bypasses biometrics)
        login_res = self.client.post(
            reverse("auth-portal-login"),
            {"username": "wa_doctor", "password": "DocNewPass99!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertEqual(login_res.data["auth_flow"], "doctor_step1")
        self.assertNotIn("access", login_res.data)

    def test_registration_stores_and_optionally_verifies_phone(self):
        with patch("api.models.secrets.randbelow", return_value=444444):
            otp_res = self.client.post(
                reverse("auth-register-send-otp"),
                {"phone": "9123456789"},
                format="json",
            )
        self.assertEqual(otp_res.status_code, status.HTTP_200_OK)

        reg_res = self.client.post(
            reverse("auth-register"),
            {
                "username": "signup_wa_user",
                "email": "signup_wa@example.com",
                "phone": "9123456789",
                "phone_otp": "544444",
                "password": "SignupPass99!",
                "first_name": "Signup",
                "last_name": "Tester",
                "role": "patient",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(reg_res.data["phone_verified"])

        user = User.objects.get(username="signup_wa_user")
        self.assertEqual(user.recovery_phone.phone, "+919123456789")
        self.assertTrue(user.recovery_phone.is_verified)
        self.assertEqual(user.patient_profile.phone, "+919123456789")

    def test_otp_lockout_after_five_wrong_attempts(self):
        WhatsAppOTPChallenge.objects.all().delete()
        _, _, _ = WhatsAppOTPChallenge.issue(
            phone="+919000011111",
            purpose=WhatsAppOTPChallenge.PURPOSE_RESET_PASSWORD,
            user=self.patient_user,
        )
        for _ in range(5):
            ok, _ = WhatsAppOTPChallenge.verify_and_consume(
                phone="+919000011111",
                purpose=WhatsAppOTPChallenge.PURPOSE_RESET_PASSWORD,
                raw_otp="999999",
                user=self.patient_user,
            )
            self.assertFalse(ok)

        # Challenge should now be invalidated/exhausted
        still_unused = WhatsAppOTPChallenge.objects.filter(
            phone="+919000011111",
            used_at__isnull=True,
        ).exists()
        self.assertFalse(still_unused)
