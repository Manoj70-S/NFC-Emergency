"""
Free open-source Email OTP verification & Forgot Password endpoints for Patient & Doctor.

Uses Django HMAC-hashed single-use OTPs (`EmailOTPChallenge`) paired with an
HTTPS Google Apps Script Gmail webhook (`EMAIL_OTP_WEBHOOK_URL`) to bypass
Render Free's outbound SMTP port restrictions at zero cost.
"""

from __future__ import annotations

import logging
import sys

import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email as django_validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import EmailOTPChallenge, UserVerifiedEmail
from .token import _cached_related

logger = logging.getLogger("api")


def normalize_and_validate_email(raw: str) -> str | None:
    """Return lowercased validated email string, or None when invalid."""
    email = (raw or "").strip().lower()
    if not email or len(email) > 254:
        return None
    try:
        django_validate_email(email)
    except DjangoValidationError:
        return None
    return email


def is_demo_exempt_email(email: str) -> bool:
    """Seeded demo accounts (.local / @example.com) cannot receive live emails and stay exempt."""
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return False
    domain = e.rsplit("@", 1)[1]
    return domain.endswith(".local") or domain in {"example.com", "example.org", "example.net"}


def mask_email(email: str) -> str:
    """Mask local part while preserving domain so users recognize their verified inbox."""
    e = (email or "").strip()
    if "@" not in e:
        return e
    local, domain = e.split("@", 1)
    if len(local) <= 2:
        masked_local = f"{local[:1]}***"
    else:
        masked_local = f"{local[:2]}***{local[-1:]}"
    return f"{masked_local}@{domain}"


def _user_role(user: User | None) -> str | None:
    """Return 'patient' or 'doctor' for eligible portal roles; None for staff/other roles."""
    if not user or user.is_staff or user.is_superuser:
        return None
    if _cached_related(user, "patient_profile") is not None:
        return "patient"
    if _cached_related(user, "doctor_profile") is not None:
        return "doctor"
    return None


def is_patient_or_doctor(user: User | None) -> bool:
    """Email OTP verification & self-reset applies only to Patient and Doctor accounts."""
    return _user_role(user) is not None


def _email_taken_by_other(email: str, *, exclude_user: User | None = None) -> bool:
    """Prevent claiming or hijacking an email already registered or verified on another user."""
    user_qs = User.objects.filter(email__iexact=email)
    verified_qs = UserVerifiedEmail.objects.filter(email__iexact=email, is_verified=True)
    if exclude_user is not None:
        user_qs = user_qs.exclude(pk=exclude_user.pk)
        verified_qs = verified_qs.exclude(user=exclude_user)
    return user_qs.exists() or verified_qs.exists()


def send_email_otp(to_email: str, otp_code: str, purpose: str) -> tuple[bool, str, str]:
    """
    Send 6-digit Email OTP over HTTPS via Google Apps Script Gmail webhook.
    Returns (ok, channel, error_or_dev_code).
    """
    webhook_url = (getattr(settings, "EMAIL_OTP_WEBHOOK_URL", "") or "").strip()
    webhook_secret = (getattr(settings, "EMAIL_OTP_WEBHOOK_SECRET", "") or "").strip()

    if not webhook_url:
        if getattr(settings, "DEBUG", False) and "test" not in sys.argv:
            logger.info("[LOCAL DEV EMAIL OTP] Email=%s Purpose=%s OTP=%s (valid 5m)", to_email, purpose, otp_code)
            print(
                f"\n>>> [HealthTag Email OTP (Local Dev)] To: {to_email} | Code: {otp_code} (expires in 5 min)\n",
                flush=True,
            )
            return True, "local_dev", otp_code
        if "test" in sys.argv:
            return True, "test_stub", ""
        return False, "unconfigured", "Email OTP relay is not configured on the server yet."

    action_label = "Password Reset" if purpose == EmailOTPChallenge.PURPOSE_RESET_PASSWORD else "Email Verification"
    subject = f"HealthTag {action_label} Code: {otp_code}"
    text_body = (
        f"Your HealthTag {action_label.lower()} code is: {otp_code}\n\n"
        "This code expires in 5 minutes and can only be used once.\n"
        "If you did not request this, you can safely ignore this email."
    )
    html_body = (
        "<div style=\"font-family:Segoe UI,Arial,sans-serif;max-width:480px;padding:20px;"
        "border:1px solid #e2e8f0;border-radius:10px;\">"
        f"<h2 style=\"margin:0 0 8px;color:#0f172a;\">HealthTag {action_label}</h2>"
        "<p style=\"margin:0 0 14px;color:#334155;\">Use this 6-digit verification code within 5 minutes:</p>"
        f"<div style=\"font-size:28px;font-weight:700;letter-spacing:6px;padding:12px 16px;"
        f"background:#f8fafc;border-radius:8px;text-align:center;color:#0369a1;\">{otp_code}</div>"
        "<p style=\"margin:14px 0 0;font-size:12px;color:#64748b;\">"
        "Do not share this code. If you did not request it, ignore this email.</p></div>"
    )

    payload = {
        "secret": webhook_secret,
        "to": to_email,
        "otp": otp_code,
        "purpose": purpose,
        "subject": subject,
        "body": text_body,
        "html": html_body,
    }
    try:
        res = requests.post(webhook_url, json=payload, timeout=12)
        if 200 <= res.status_code < 300:
            try:
                data = res.json()
            except ValueError:
                logger.warning("Email webhook returned non-JSON response (check Apps Script 'Anyone' deploy access).")
                return False, "email_webhook", "Email relay returned an unexpected response."
            if data.get("ok") is True:
                return True, "email_webhook", ""
            err = data.get("error") or "Email relay rejected the request."
            logger.warning("Email webhook error payload: %s", err)
            return False, "email_webhook", str(err)
        logger.warning("Email webhook HTTP %s", res.status_code)
        return False, "email_webhook", "Failed to send OTP email via relay."
    except Exception as exc:
        logger.warning("Email webhook network error: %s", exc)
        return False, "email_webhook", "Network error reaching email OTP relay."


def _issue_and_send(email: str, purpose: str, user: User | None) -> tuple[Response | None, str, str]:
    """Issue a hashed OTP and dispatch via email; returns (error_response, channel, extra)."""
    _, raw_otp, retry_after = EmailOTPChallenge.issue(email=email, purpose=purpose, user=user)
    if retry_after is not None:
        return (
            Response(
                {"detail": f"Please wait {retry_after}s before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
            ),
            "",
            "",
        )
    ok, channel, extra = send_email_otp(email, raw_otp, purpose)
    if not ok:
        return Response({"detail": extra}, status=status.HTTP_502_BAD_GATEWAY), channel, extra
    return None, channel, extra


def _require_patient_or_doctor(request) -> Response | None:
    if not is_patient_or_doctor(request.user):
        return Response(
            {"detail": "Email OTP verification is supported for Patient and Doctor accounts only."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


class SignupEmailSendOtpView(APIView):
    """POST /api/auth/register/send-email-otp/ — Verify email before completing signup."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_otp"

    def post(self, request):
        norm_email = normalize_and_validate_email(request.data.get("email", ""))
        if not norm_email or is_demo_exempt_email(norm_email):
            return Response(
                {"detail": "Please enter a valid real email address (not a .local or example domain)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if _email_taken_by_other(norm_email):
            return Response(
                {"detail": "This email address is already registered with another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        err_resp, channel, extra = _issue_and_send(
            norm_email,
            EmailOTPChallenge.PURPOSE_VERIFY_EMAIL,
            user=None,
        )
        if err_resp is not None:
            return err_resp

        payload = {
            "detail": f"Verification OTP sent to {mask_email(norm_email)}.",
            "email": norm_email,
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class EmailVerificationStatusView(APIView):
    """GET /api/auth/email-verification/ — Read current Patient/Doctor email verification state."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        role = _user_role(request.user)
        if not role:
            return Response({"supported": False, "is_verified": False, "exempt": True})

        rec = UserVerifiedEmail.objects.filter(user=request.user).first()
        is_verified = bool(rec and rec.is_verified)
        current_email = (request.user.email or "").strip().lower()
        verified_email = rec.email if is_verified else ""
        exempt = (not is_verified) and is_demo_exempt_email(current_email)
        return Response(
            {
                "supported": True,
                "role": role,
                "current_email": current_email,
                "verified_email": verified_email,
                "masked_email": mask_email(verified_email or current_email),
                "is_verified": is_verified,
                "verified_at": rec.verified_at if is_verified else None,
                "exempt": exempt,
            }
        )


class EmailVerificationSendOtpView(APIView):
    """POST /api/auth/email-verification/send-otp/ — Existing Patient/Doctor sends OTP to original/updated email."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_otp"

    def post(self, request):
        denied = _require_patient_or_doctor(request)
        if denied is not None:
            return denied

        raw_email = request.data.get("email") or request.user.email or ""
        norm_email = normalize_and_validate_email(raw_email)
        if not norm_email or is_demo_exempt_email(norm_email):
            return Response(
                {"detail": "Please enter a valid real email address (e.g. your Gmail ID)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if _email_taken_by_other(norm_email, exclude_user=request.user):
            return Response(
                {"detail": "This email address is already linked to another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        err_resp, channel, extra = _issue_and_send(
            norm_email,
            EmailOTPChallenge.PURPOSE_VERIFY_EMAIL,
            user=request.user,
        )
        if err_resp is not None:
            return err_resp

        payload = {
            "detail": f"6-digit verification OTP sent to {mask_email(norm_email)}.",
            "email": norm_email,
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class EmailVerificationConfirmOtpView(APIView):
    """POST /api/auth/email-verification/verify-otp/ — Authenticate & save user's original email."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_otp"

    def post(self, request):
        denied = _require_patient_or_doctor(request)
        if denied is not None:
            return denied

        raw_email = request.data.get("email") or request.user.email or ""
        norm_email = normalize_and_validate_email(raw_email)
        if not norm_email or is_demo_exempt_email(norm_email):
            return Response({"detail": "Valid email address is required."}, status=status.HTTP_400_BAD_REQUEST)

        if _email_taken_by_other(norm_email, exclude_user=request.user):
            return Response(
                {"detail": "This email address is already linked to another account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok, err_msg = EmailOTPChallenge.verify_and_consume(
            email=norm_email,
            purpose=EmailOTPChallenge.PURPOSE_VERIFY_EMAIL,
            raw_otp=request.data.get("otp", ""),
            user=request.user,
        )
        if not ok:
            return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        with transaction.atomic():
            if (request.user.email or "").strip().lower() != norm_email:
                request.user.email = norm_email
                request.user.save(update_fields=["email"])
            rec, _ = UserVerifiedEmail.objects.update_or_create(
                user=request.user,
                defaults={"email": norm_email, "is_verified": True, "verified_at": now},
            )

        return Response(
            {
                "detail": "Email ID authenticated and saved for password reset.",
                "email": rec.email,
                "masked_email": mask_email(rec.email),
                "is_verified": True,
                "verified_at": rec.verified_at,
            },
            status=status.HTTP_200_OK,
        )


def _resolve_reset_user(identifier: str) -> tuple[User | None, UserVerifiedEmail | None]:
    """Find eligible Patient/Doctor with a verified email by username or verified email."""
    raw = (identifier or "").strip()
    if not raw:
        return None, None

    norm = normalize_and_validate_email(raw)
    if norm:
        rec = (
            UserVerifiedEmail.objects.select_related(
                "user__patient_profile", "user__doctor_profile"
            )
            .filter(email__iexact=norm, is_verified=True)
            .first()
        )
        if rec and is_patient_or_doctor(rec.user):
            return rec.user, rec

    user = (
        User.objects.select_related("verified_email", "patient_profile", "doctor_profile")
        .filter(Q(username=raw) | Q(email__iexact=raw))
        .first()
    )
    if not user or not is_patient_or_doctor(user):
        return None, None

    rec = _cached_related(user, "verified_email")
    if not rec or not rec.is_verified:
        return None, None
    return user, rec


class PasswordResetRequestView(APIView):
    """POST /api/auth/password-reset/request/ — Send reset OTP to verified Patient/Doctor email."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_otp"

    GENERIC_MSG = (
        "If a Patient or Doctor account with a verified email matches, a 6-digit OTP has been sent."
    )

    def post(self, request):
        identifier = (
            request.data.get("identifier")
            or request.data.get("username")
            or request.data.get("email")
            or ""
        ).strip()
        if not identifier:
            return Response(
                {"detail": "Please enter your username or verified email address."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user, rec = _resolve_reset_user(identifier)
        if not user or not rec:
            # Uniform response prevents enumerating registered usernames/emails or roles
            return Response({"detail": self.GENERIC_MSG}, status=status.HTTP_200_OK)

        err_resp, channel, extra = _issue_and_send(
            rec.email,
            EmailOTPChallenge.PURPOSE_RESET_PASSWORD,
            user=user,
        )
        if err_resp is not None:
            return err_resp

        payload = {
            "detail": self.GENERIC_MSG,
            "masked_email": mask_email(rec.email),
            "delivery_channel": channel,
        }
        if channel == "local_dev" and getattr(settings, "DEBUG", False) and extra:
            payload["dev_otp"] = extra
        return Response(payload, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """POST /api/auth/password-reset/confirm/ — Verify Email OTP and set new password."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_otp"

    def post(self, request):
        identifier = (
            request.data.get("identifier")
            or request.data.get("username")
            or request.data.get("email")
            or ""
        ).strip()
        otp_code = request.data.get("otp", "")
        new_password = request.data.get("new_password", "")

        if not identifier:
            return Response(
                {"detail": "Username or verified email address is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not new_password:
            return Response({"detail": "New password is required."}, status=status.HTTP_400_BAD_REQUEST)

        user, rec = _resolve_reset_user(identifier)
        if not user or not rec:
            return Response(
                {"detail": "Invalid or expired reset code, or email is not verified on this account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        ok, err_msg = EmailOTPChallenge.verify_and_consume(
            email=rec.email,
            purpose=EmailOTPChallenge.PURPOSE_RESET_PASSWORD,
            raw_otp=otp_code,
            user=user,
        )
        if not ok:
            return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save(update_fields=["password"])
        logger.info("Email OTP password reset completed for user pk=%s role=%s", user.pk, _user_role(user))
        return Response(
            {"detail": "Password reset successfully. You can now sign in with your new password."},
            status=status.HTTP_200_OK,
        )
