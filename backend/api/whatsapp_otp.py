"""
Meta WhatsApp Cloud API OTP delivery & recovery-phone views (Patient & Doctor only).

Uses Meta Graph API (`graph.facebook.com`) directly — no Twilio Free/Trial API.
When `META_WHATSAPP_TOKEN` and `META_WHATSAPP_PHONE_NUMBER_ID` are unset while
`DEBUG=True` on localhost, logs the 6-digit OTP to the Django console for local testing.
"""

from __future__ import annotations

import logging
import sys

import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .models import Patient, UserRecoveryPhone, WhatsAppOTPChallenge

logger = logging.getLogger("api")


def normalize_e164(raw_phone: str) -> str:
    """Normalize local 10-digit Indian or E.164 phone strings to +<digits>; '' if invalid."""
    if not raw_phone:
        return ""
    cleaned = "".join(ch for ch in str(raw_phone).strip() if ch.isdigit() or ch == "+")
    if not cleaned:
        return ""
    if cleaned.startswith("+"):
        digits = cleaned[1:]
    else:
        digits = cleaned
        if len(digits) == 10:
            digits = f"91{digits}"
    if not digits.isdigit() or not (8 <= len(digits) <= 15):
        return ""
    return f"+{digits}"


def is_patient_or_doctor(user: User | None) -> bool:
    """Password recovery via WhatsApp OTP is scoped strictly to Patient and Doctor accounts."""
    if not user or not user.is_active:
        return False
    return hasattr(user, "patient_profile") or hasattr(user, "doctor_profile")


def mask_phone(phone: str) -> str:
    if not phone or len(phone) <= 4:
        return phone or ""
    return f"{phone[:3]}******{phone[-4:]}"


def send_whatsapp_otp_via_meta(to_phone_e164: str, otp_code: str) -> tuple[bool, str, str]:
    """
    Send 6-digit OTP via Meta WhatsApp Cloud API (`graph.facebook.com`).
    Returns (ok, channel, error_or_dev_code).
    """
    token = (getattr(settings, "META_WHATSAPP_TOKEN", "") or "").strip()
    phone_number_id = (getattr(settings, "META_WHATSAPP_PHONE_NUMBER_ID", "") or "").strip()
    api_version = (getattr(settings, "META_WHATSAPP_API_VERSION", "v21.0") or "v21.0").strip()
    template_name = (getattr(settings, "META_WHATSAPP_OTP_TEMPLATE", "") or "").strip()
    lang_code = (getattr(settings, "META_WHATSAPP_LANG", "en_US") or "en_US").strip()

    if not (token and phone_number_id):
        if getattr(settings, "DEBUG", False) and "test" not in sys.argv:
            logger.info("[LOCAL DEV WHATSAPP OTP] Phone=%s OTP=%s (valid 5m)", to_phone_e164, otp_code)
            print(f"\n>>> [HealthTag WhatsApp OTP (Local Dev)] To: {to_phone_e164} | Code: {otp_code} (expires in 5 min)\n", flush=True)
            return True, "local_dev", otp_code
        if "test" in sys.argv:
            # In automated tests without a real Meta token, exercise the pipeline unless mocked
            return True, "test_stub", ""
        return False, "unconfigured", "Meta WhatsApp Cloud API credentials are not configured."

    url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    to_digits = to_phone_e164.lstrip("+")

    if template_name:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_digits,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": lang_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                ],
            },
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_digits,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": f"HealthTag security code: {otp_code}. Valid for 5 minutes. Do not share this code.",
            },
        }

    try:
        res = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=10,
        )
        if 200 <= res.status_code < 300:
            return True, "meta_whatsapp", ""
        err_msg = "Failed to send WhatsApp OTP via Meta Cloud API."
        try:
            err_msg = res.json().get("error", {}).get("message") or err_msg
        except Exception:
            pass
        logger.warning("Meta WhatsApp OTP error (%s): %s", res.status_code, err_msg)
        return False, "meta_whatsapp", err_msg
    except Exception as exc:
        logger.warning("Meta WhatsApp Cloud API request failed: %s", exc)
        return False, "meta_whatsapp", "Network error reaching Meta WhatsApp Cloud API."


def _require_patient_or_doctor(request) -> Response | None:
    if not is_patient_or_doctor(request.user):
        return Response(
            {"detail": "WhatsApp recovery phone is supported for Patient and Doctor accounts only."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _sync_patient_phone_if_blank(user: User, norm_phone: str) -> None:
    patient = getattr(user, "patient_profile", None)
    if isinstance(patient, Patient) and not patient.phone:
        patient.phone = norm_phone
        patient.save(update_fields=["phone", "updated_at"])


class RecoveryPhoneStatusView(APIView):
    """GET /api/auth/recovery-phone/ — Current Patient/Doctor verified recovery phone status."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        denied = _require_patient_or_doctor(request)
        if denied is not None:
            return denied

        rec = UserRecoveryPhone.objects.filter(user=request.user).first()
        fallback_phone = ""
        if not rec and hasattr(request.user, "patient_profile"):
            fallback_phone = normalize_e164(request.user.patient_profile.phone)

        role = "doctor" if hasattr(request.user, "doctor_profile") else "patient"
        return Response(
            {
                "role": role,
                "phone": rec.phone if rec else fallback_phone,
                "masked_phone": mask_phone(rec.phone if rec else fallback_phone),
                "is_verified": bool(rec and rec.is_verified),
                "verified_at": rec.verified_at if rec else None,
            }
        )


class SignupPhoneSendOtpView(APIView):
    """POST /api/auth/register/send-otp/ — Send WhatsApp OTP to verify phone during signup."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_otp"

    def post(self, request):
        norm_phone = normalize_e164(request.data.get("phone", ""))
        if not norm_phone:
            return Response(
                {"detail": "Please enter a valid WhatsApp mobile number (10 digits or +country code)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if UserRecoveryPhone.objects.filter(phone=norm_phone, is_verified=True).exists():
            return Response(
                {"detail": "This WhatsApp number is already verified with another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        challenge, raw_otp, retry_after = WhatsAppOTPChallenge.issue(
            phone=norm_phone,
            purpose=WhatsAppOTPChallenge.PURPOSE_VERIFY_PHONE,
            user=None,
        )
        if retry_after is not None:
            return Response(
                {"detail": f"Please wait {retry_after}s before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
            )

        ok, channel, extra = send_whatsapp_otp_via_meta(norm_phone, raw_otp)
        if not ok:
            return Response({"detail": extra}, status=status.HTTP_502_BAD_GATEWAY)

        payload = {
            "detail": f"Verification OTP sent via WhatsApp to {mask_phone(norm_phone)}.",
            "phone": norm_phone,
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class RecoveryPhoneSendOtpView(APIView):
    """POST /api/auth/recovery-phone/send-otp/ — Patient/Doctor adds or updates WhatsApp phone."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_otp"

    def post(self, request):
        denied = _require_patient_or_doctor(request)
        if denied is not None:
            return denied

        norm_phone = normalize_e164(request.data.get("phone", ""))
        if not norm_phone:
            return Response(
                {"detail": "Please enter a valid WhatsApp phone number (e.g. 9876543210 or +919876543210)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        other_verified = UserRecoveryPhone.objects.filter(phone=norm_phone, is_verified=True).exclude(user=request.user).exists()
        if other_verified:
            return Response(
                {"detail": "This WhatsApp phone number is already verified on another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        challenge, raw_otp, retry_after = WhatsAppOTPChallenge.issue(
            phone=norm_phone,
            purpose=WhatsAppOTPChallenge.PURPOSE_VERIFY_PHONE,
            user=request.user,
        )
        if retry_after is not None:
            return Response(
                {"detail": f"Please wait {retry_after}s before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
            )

        ok, channel, extra = send_whatsapp_otp_via_meta(norm_phone, raw_otp)
        if not ok:
            return Response({"detail": extra}, status=status.HTTP_502_BAD_GATEWAY)

        UserRecoveryPhone.objects.update_or_create(
            user=request.user,
            defaults={"phone": norm_phone, "is_verified": False, "verified_at": None},
        )
        payload = {
            "detail": f"6-digit WhatsApp OTP sent to {mask_phone(norm_phone)}.",
            "phone": norm_phone,
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class RecoveryPhoneVerifyOtpView(APIView):
    """POST /api/auth/recovery-phone/verify-otp/ — Verify OTP and bind WhatsApp phone to account."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_otp"

    def post(self, request):
        denied = _require_patient_or_doctor(request)
        if denied is not None:
            return denied

        norm_phone = normalize_e164(request.data.get("phone", ""))
        otp_code = request.data.get("otp", "")
        if not norm_phone:
            return Response({"detail": "Valid phone number is required."}, status=status.HTTP_400_BAD_REQUEST)

        other_verified = UserRecoveryPhone.objects.filter(phone=norm_phone, is_verified=True).exclude(user=request.user).exists()
        if other_verified:
            return Response(
                {"detail": "This WhatsApp phone number is already verified on another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok, err_msg = WhatsAppOTPChallenge.verify_and_consume(
            phone=norm_phone,
            purpose=WhatsAppOTPChallenge.PURPOSE_VERIFY_PHONE,
            raw_otp=otp_code,
            user=request.user,
        )
        if not ok:
            return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        rec, _ = UserRecoveryPhone.objects.update_or_create(
            user=request.user,
            defaults={"phone": norm_phone, "is_verified": True, "verified_at": now},
        )
        _sync_patient_phone_if_blank(request.user, norm_phone)
        return Response(
            {
                "detail": "WhatsApp recovery number verified and saved.",
                "phone": rec.phone,
                "masked_phone": mask_phone(rec.phone),
                "is_verified": True,
                "verified_at": rec.verified_at,
            },
            status=status.HTTP_200_OK,
        )


def _resolve_reset_user(identifier: str) -> tuple[User | None, UserRecoveryPhone | None]:
    """Find eligible Patient/Doctor with a verified WhatsApp recovery phone by username or phone."""
    raw = (identifier or "").strip()
    if not raw:
        return None, None

    norm = normalize_e164(raw)
    if norm:
        rec = (
            UserRecoveryPhone.objects.select_related("user__patient_profile", "user__doctor_profile")
            .filter(phone=norm, is_verified=True)
            .first()
        )
        if rec and is_patient_or_doctor(rec.user):
            return rec.user, rec

    user = (
        User.objects.select_related("recovery_phone", "patient_profile", "doctor_profile")
        .filter(Q(username=raw) | Q(email__iexact=raw))
        .first()
    )
    if not user or not is_patient_or_doctor(user):
        return None, None

    rec = getattr(user, "recovery_phone", None)
    if not rec or not rec.is_verified:
        return None, None
    return user, rec


class PasswordResetRequestView(APIView):
    """POST /api/auth/password-reset/request/ — Send WhatsApp OTP to Patient/Doctor verified number."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_otp"

    GENERIC_MSG = "If a Patient or Doctor account with a verified WhatsApp number matches, an OTP has been sent."

    def post(self, request):
        identifier = (request.data.get("identifier") or request.data.get("username") or request.data.get("phone") or "").strip()
        if not identifier:
            return Response(
                {"detail": "Please enter your username or verified WhatsApp phone number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user, rec = _resolve_reset_user(identifier)
        if not user or not rec:
            # Uniform generic response prevents enumerating usernames/phones/roles
            return Response({"detail": self.GENERIC_MSG}, status=status.HTTP_200_OK)

        challenge, raw_otp, retry_after = WhatsAppOTPChallenge.issue(
            phone=rec.phone,
            purpose=WhatsAppOTPChallenge.PURPOSE_RESET_PASSWORD,
            user=user,
        )
        if retry_after is not None:
            return Response(
                {"detail": f"Please wait {retry_after}s before requesting another reset OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
            )

        ok, channel, extra = send_whatsapp_otp_via_meta(rec.phone, raw_otp)
        if not ok:
            return Response({"detail": extra}, status=status.HTTP_502_BAD_GATEWAY)

        payload = {
            "detail": self.GENERIC_MSG,
            "masked_phone": mask_phone(rec.phone),
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """POST /api/auth/password-reset/confirm/ — Verify WhatsApp OTP and set new password."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_otp"

    def post(self, request):
        identifier = (request.data.get("identifier") or request.data.get("username") or request.data.get("phone") or "").strip()
        otp_code = request.data.get("otp", "")
        new_password = request.data.get("new_password") or ""

        if not identifier or not otp_code or not new_password:
            return Response(
                {"detail": "Username/phone, 6-digit OTP, and new password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user, rec = _resolve_reset_user(identifier)
        if not user or not rec:
            return Response(
                {"detail": "OTP is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        ok, err_msg = WhatsAppOTPChallenge.verify_and_consume(
            phone=rec.phone,
            purpose=WhatsAppOTPChallenge.PURPOSE_RESET_PASSWORD,
            raw_otp=otp_code,
            user=user,
        )
        if not ok:
            return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            user.set_password(new_password)
            user.save(update_fields=["password"])
            for tok in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=tok)

        role = "doctor" if hasattr(user, "doctor_profile") else "patient"
        logger.info("WhatsApp OTP password reset completed for user pk=%s role=%s", user.pk, role)
        msg = (
            "Password updated! Please sign in with your new password and complete face verification."
            if role == "doctor"
            else "Password updated successfully! You can now sign in with your new password."
        )
        return Response({"detail": msg, "role": role}, status=status.HTTP_200_OK)
