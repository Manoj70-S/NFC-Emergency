"""
Secure Doctor Face Authentication Views for HealthTag.

Endpoints:
  POST   /api/doctor/login/              - Step 1: Doctor credentials -> pending_token + single-use nonce challenge
  POST   /api/doctor/face/liveness       - Issue fresh challenge or run real pre-flight PAD/liveness check
  POST   /api/doctor/face/enroll         - Enroll 512-d ArcFace template (AES-256-GCM, explicit consent, nonce required)
  POST   /api/doctor/face/re-enroll      - Authorized re-enrollment (full JWT or admin-cleared reset + nonce)
  POST   /api/doctor/face/verify         - Step 2: 1:1 ArcFace + PAD verification -> full face_verified JWT
  GET    /api/doctor/face/status         - Own doctor biometric status & sanitized verification history
  DELETE /api/doctor/face/template       - Securely delete biometric template (with optional consent withdrawal)
  POST   /api/doctor/face/consent        - Manage explicit biometric consent (withdraw / record)
  POST   /api/doctor/face-reset/<id>/    - Admin-only audited unlock / re-enroll / revoke control

Security Guarantees:
  - Backend independently verifies PAD + liveness + ArcFace 1:1 similarity.
  - Never accepts client-supplied similarity scores or liveness pass flags.
  - Never returns embeddings, raw images, or similarity scores in any API response.
  - Enforces single-use SHA-256-hashed nonces, rate limiting, progressive backoff, and lockout.
"""

from __future__ import annotations

import ipaddress
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .token import (
    ROLE_PROFILE_RELATIONS,
    _cached_related,
    attach_email_verification_flags,
    build_role_token_payload,
)

from .biometric_service import (
    get_active_model_name,
    get_expected_embedding_dim,
    process_enrollment_frames,
    trigger_background_warmup,
    verify_1to1_face,
    verify_live_frames_only,
)
from .models import (
    AuthAuditLog,
    Doctor,
    DoctorBiometricProfile,
    DoctorFaceChallenge,
    DoctorFaceTemplate,
    DoctorFaceVerificationLog,
)
from .pending_token import generate_pending_token, validate_pending_token

logger = logging.getLogger("api")


# ── Serializers ──────────────────────────────────────────────────────────────

class DoctorLoginSerializer(serializers.Serializer):
    doctor_id = serializers.CharField(required=False, allow_blank=True)
    email = serializers.CharField(required=False, allow_blank=True)
    username = serializers.CharField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=True)

    def validate(self, attrs):
        identifier = (attrs.get("doctor_id") or attrs.get("email") or attrs.get("username") or "").strip()
        if not identifier:
            raise serializers.ValidationError({"doctor_id": "Doctor ID (email or medical license number) is required."})
        attrs["identifier"] = identifier
        return attrs


class DoctorFaceEnrollSerializer(serializers.Serializer):
    pending_token = serializers.CharField(required=False, allow_blank=True)
    challenge_nonce = serializers.CharField(required=True)
    consent = serializers.BooleanField(required=True)
    frames = serializers.ListField(
        child=serializers.CharField(),
        min_length=3,
        max_length=12,
        required=True,
    )
    device_telemetry = serializers.DictField(required=False, default=dict)

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Explicit biometric consent is required before enrollment.")
        return value


class DoctorFaceVerifySerializer(serializers.Serializer):
    pending_token = serializers.CharField(required=False, allow_blank=True)
    challenge_nonce = serializers.CharField(required=True)
    frames = serializers.ListField(
        child=serializers.CharField(),
        min_length=3,
        max_length=12,
        required=True,
    )
    device_telemetry = serializers.DictField(required=False, default=dict)


class DoctorFaceLivenessSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["challenge", "check"], required=False, default="check")
    purpose = serializers.ChoiceField(choices=["enroll", "re_enroll", "verify", "liveness"], required=False, default="verify")
    pending_token = serializers.CharField(required=False, allow_blank=True)
    challenge_type = serializers.CharField(required=False, default="blink")
    frames = serializers.ListField(child=serializers.CharField(), required=False, max_length=12)
    device_telemetry = serializers.DictField(required=False, default=dict)


# ── Security & Audit Helpers ─────────────────────────────────────────────────

def _get_client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    raw_ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "").strip()
    if not raw_ip:
        return None
    try:
        ipaddress.ip_address(raw_ip)
        return raw_ip
    except ValueError:
        return None


def _sanitized_device_info(request, telemetry: dict | None = None) -> dict:
    """Capture non-biometric metadata only; never store frames, images, or embeddings."""
    info = {
        "ip_address": _get_client_ip(request) or "",
        "user_agent": (request.META.get("HTTP_USER_AGENT", "") or "")[:256],
        "device_id": (request.META.get("HTTP_X_DEVICE_ID", "") or "")[:128],
        "device_name": (request.META.get("HTTP_X_DEVICE_NAME", "") or "")[:128],
    }
    if isinstance(telemetry, dict) and telemetry.get("camera_label"):
        info["camera_label"] = str(telemetry.get("camera_label"))[:128]
    return info


def _log_auth_audit(user, step: str, success: bool, request, detail: str = "") -> None:
    try:
        AuthAuditLog.objects.create(
            user=user,
            step=step,
            success=success,
            ip_address=_get_client_ip(request),
            user_agent=(request.META.get("HTTP_USER_AGENT", "") or "")[:512],
            detail=detail[:512],
        )
    except Exception as exc:
        logger.warning("AuthAuditLog write failed: %s", exc)


def _log_biometric_event(
    *,
    doctor: Doctor | None,
    actor: User | None,
    event_type: str,
    verification_status: str,
    liveness_status: str,
    request,
    failure_reason: str = "",
    pad_score: float | None = None,
    telemetry: dict | None = None,
) -> None:
    """Write tamper-evident SHA-256 hash-chained row into `doctor_face_verification_logs`."""
    try:
        with transaction.atomic():
            DoctorFaceVerificationLog.objects.create(
                doctor=doctor,
                actor=actor,
                event_type=event_type[:32],
                verification_status=verification_status[:32],
                liveness_status=liveness_status[:32],
                pad_score=pad_score,
                failure_reason=failure_reason[:255],
                device_information=_sanitized_device_info(request, telemetry),
            )
    except Exception as exc:
        logger.warning("DoctorFaceVerificationLog write failed: %s", exc)


def _failure_code_and_message(raw_msg: str) -> tuple[str, str, bool]:
    """Map internal service failure reason prefix to safe client error code & UX message."""
    code = raw_msg.split(":", 1)[0].strip() if ":" in raw_msg else "verification_failed"
    is_spoof = code in {"spoof_suspected", "virtual_camera_suspected"}
    friendly_map = {
        "spoof_suspected": "Spoofing suspected: presentation attack detected.",
        "virtual_camera_suspected": "Spoofing suspected: virtual webcam source is blocked.",
        "face_mismatch": "Face mismatch: biometric verification did not match the registered doctor.",
        "multiple_faces_detected": "Multiple faces detected in frame. Ensure only you are in view.",
        "no_face_detected": "No clear face detected in camera frame.",
        "blurry_image": "Image quality too blurry. Hold still and refocus camera.",
        "poor_lighting": "Poor lighting detected. Adjust lighting on your face.",
        "low_contrast": "Low image contrast detected. Improve lighting conditions.",
        "incomplete_face": "Incomplete facial capture. Center your full face inside the guide.",
        "incomplete_enrollment": "Please look straight at the camera and blink once during capture.",
        "inconsistent_frames": "Captured frames did not consistently depict the same face.",
        "liveness_failed": "Liveness verification failed. Complete the displayed challenge naturally.",
        "insufficient_frames": "Insufficient valid frames captured for verification.",
        "template_upgrade_required": "Biometric template upgrade required. Please re-enroll with ArcFace 512-d.",
    }
    return code, friendly_map.get(code, raw_msg.split(":", 1)[-1].strip() or "Verification failed."), is_spoof


def _get_or_init_profile(doctor: Doctor) -> DoctorBiometricProfile:
    profile, _ = DoctorBiometricProfile.objects.get_or_create(doctor=doctor)
    # Lazily enforce retention policy expiry
    if (
        profile.retention_expires_at
        and profile.retention_expires_at <= timezone.now()
        and profile.enrollment_status == DoctorBiometricProfile.ENROLL_ENROLLED
    ):
        profile.secure_delete(withdraw_consent=False)
        profile.enrollment_status = DoctorBiometricProfile.ENROLL_RE_ENROLL_REQUIRED
        profile.save(update_fields=["enrollment_status", "updated_at"])
        doctor.face_enrolled = False
        doctor.save(update_fields=["face_enrolled"])
    return profile


def _check_is_active_arcface_enrolled(doctor: Doctor, profile: DoctorBiometricProfile) -> bool:
    return bool(
        profile.enrollment_status == DoctorBiometricProfile.ENROLL_ENROLLED
        and profile.consent_status == DoctorBiometricProfile.CONSENT_GRANTED
        and profile.embedding_dim == get_expected_embedding_dim()
        and bytes(profile.encrypted_embedding)
    )


def _resolve_doctor_owner(
    request,
    pending_token: str = "",
    *,
    require_jwt_for_authenticated: bool = False,
    require_face_verified_jwt: bool = True,
) -> tuple[User | None, Doctor | None, Response | None, str]:
    """
    Strictly enforce RBAC and doctor ownership.
    Rejects patients, receptionists, claims officers, unverified doctors, password-only JWTs, and cross-doctor claims.
    Returns (user, doctor, error_response, auth_mode['jwt' | 'pending']).
    """
    if request.user and request.user.is_authenticated:
        user = request.user
        doctor = getattr(user, "doctor_profile", None)
        if not doctor:
            _log_biometric_event(
                doctor=None,
                actor=user,
                event_type="UNAUTHORIZED_ACCESS",
                verification_status="blocked",
                liveness_status="not_checked",
                request=request,
                failure_reason="non_doctor_role_attempted_biometric_api",
            )
            return None, None, Response(
                {"detail": "Access denied: biometric APIs are restricted to doctor accounts."},
                status=status.HTTP_403_FORBIDDEN,
            ), ""
        if not (doctor.is_verified and doctor.licence_verified):
            return None, None, Response(
                {
                    "detail": "Waiting for admin approval. Medical licence verification is required.",
                    "waiting_for_approval": True,
                },
                status=status.HTTP_403_FORBIDDEN,
            ), ""
        if require_face_verified_jwt and not (user.is_staff or user.is_superuser):
            auth_token = getattr(request, "auth", None)
            face_ok = False
            if auth_token is not None:
                try:
                    face_ok = bool(auth_token.get("face_verified"))
                except Exception:
                    face_ok = bool(getattr(auth_token, "payload", {}).get("face_verified"))
            if not face_ok:
                return None, None, Response(
                    {"detail": "Two-step face verification required for authenticated biometric management."},
                    status=status.HTTP_403_FORBIDDEN,
                ), ""
        # Ensure submitted target doctor_id cannot target another doctor
        claimed_id = request.data.get("target_doctor_id") if isinstance(request.data, dict) else None
        if claimed_id is not None and str(claimed_id) != str(doctor.pk):
            return None, None, Response(
                {"detail": "Forbidden: you may only access or modify your own biometric profile."},
                status=status.HTTP_403_FORBIDDEN,
            ), ""
        return user, doctor, None, "jwt"

    if require_jwt_for_authenticated or not pending_token:
        return None, None, Response(
            {"detail": "Authentication credentials required."},
            status=status.HTTP_401_UNAUTHORIZED,
        ), ""

    try:
        user_id = validate_pending_token(pending_token)
    except ValueError as exc:
        return None, None, Response({"detail": str(exc)}, status=status.HTTP_401_UNAUTHORIZED), ""

    user = User.objects.select_related("doctor_profile").filter(pk=user_id).first()
    if not user:
        return None, None, Response({"detail": "Doctor account not found."}, status=status.HTTP_404_NOT_FOUND), ""
    doctor = getattr(user, "doctor_profile", None)
    if not doctor:
        return None, None, Response(
            {"detail": "Access denied: non-doctor account cannot access doctor biometrics."},
            status=status.HTTP_403_FORBIDDEN,
        ), ""
    if not (doctor.is_verified and doctor.licence_verified):
        return None, None, Response(
            {
                "detail": "Waiting for admin approval. Medical licence verification is required.",
                "waiting_for_approval": True,
            },
            status=status.HTTP_403_FORBIDDEN,
        ), ""
    return user, doctor, None, "pending"


def _issue_full_jwt(user: User, doctor: Doctor) -> dict:
    """Issue full access + refresh JWT carrying `face_verified=True` only after biometric pass."""
    refresh = RefreshToken.for_user(user)
    refresh["face_verified"] = True
    access = refresh.access_token
    access["face_verified"] = True
    payload = {
        "access": str(access),
        "refresh": str(refresh),
        "role": "doctor",
        "user_id": user.pk,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_verified": doctor.is_verified,
        "is_approved": doctor.is_approved,
        "licence_verified": doctor.licence_verified,
        "face_enrolled": doctor.face_enrolled,
        "face_verified": True,
    }
    return attach_email_verification_flags(user, "doctor", payload, fallback_query=True)


def _check_progressive_lockout(profile: DoctorBiometricProfile, doctor: Doctor) -> Response | None:
    if doctor.face_locked or profile.is_locked:
        return Response(
            {
                "detail": "Biometric login is locked after repeated failed attempts. Contact an administrator.",
                "status_code": "account_locked",
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    if profile.locked_until and profile.locked_until > timezone.now():
        retry_after = max(1, int((profile.locked_until - timezone.now()).total_seconds()))
        return Response(
            {
                "detail": f"Too many failed attempts. Wait {retry_after}s before retrying.",
                "status_code": "rate_limited_backoff",
                "retry_after_seconds": retry_after,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
        )
    return None


def _record_failed_attempt(profile: DoctorBiometricProfile, doctor: Doctor) -> tuple[bool, int, int]:
    """Increment failure counter, apply exponential delay, and lock when threshold reached."""
    max_attempts = getattr(settings, "FACE_MAX_ATTEMPTS", 5)
    base_delay = getattr(settings, "FACE_PROGRESSIVE_DELAY_BASE_SECONDS", 2)

    profile.failed_attempts += 1
    doctor.face_failed_attempts = profile.failed_attempts

    if profile.failed_attempts >= max_attempts:
        profile.is_locked = True
        doctor.face_locked = True
        profile.locked_until = None
        profile.save(update_fields=["failed_attempts", "is_locked", "locked_until", "updated_at"])
        doctor.save(update_fields=["face_failed_attempts", "face_locked"])
        return True, 0, 0

    delay_seconds = min(60, base_delay * (2 ** max(0, profile.failed_attempts - 1)))
    profile.locked_until = timezone.now() + timedelta(seconds=delay_seconds)
    profile.save(update_fields=["failed_attempts", "locked_until", "updated_at"])
    doctor.save(update_fields=["face_failed_attempts"])
    remaining = max(0, max_attempts - profile.failed_attempts)
    return False, remaining, delay_seconds


# ── Views ────────────────────────────────────────────────────────────────────

def _authenticate_portal_user(identifier: str, password: str, *, include_all_roles: bool = False) -> User | None:
    """Resolve user by license, username, or email in minimal queries and verify password once."""
    relations = ROLE_PROFILE_RELATIONS if include_all_roles else ("doctor_profile",)
    doc_by_lic = Doctor.objects.select_related(*(f"user__{rel}" for rel in relations)).filter(
        license_no__iexact=identifier
    ).first()
    if doc_by_lic:
        candidate = doc_by_lic.user
    else:
        candidates = list(
            User.objects.select_related(*relations)
            .filter(Q(username=identifier) | Q(email__iexact=identifier))[:2]
        )
        candidate = next((u for u in candidates if u.username == identifier), candidates[0] if candidates else None)

    if candidate and candidate.is_active and candidate.check_password(password):
        return candidate
    if not candidate:
        User().set_password(password)
    return None


def _build_doctor_step1_response(user: User, doctor: Doctor, request) -> Response:
    """Validate doctor approval/lockout and issue Step-1 biometric pending_token + challenge."""
    if not (doctor.is_verified and doctor.licence_verified):
        return Response(
            {
                "detail": "Waiting for admin approval. Your medical license is pending administrator verification.",
                "waiting_for_approval": True,
                "is_approved": bool(doctor.is_verified),
                "licence_verified": bool(doctor.licence_verified),
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    profile = _get_or_init_profile(doctor)
    lock_resp = _check_progressive_lockout(profile, doctor)
    if lock_resp is not None:
        return lock_resp

    is_enrolled = _check_is_active_arcface_enrolled(doctor, profile)
    if doctor.face_enrolled != is_enrolled:
        doctor.face_enrolled = is_enrolled
        doctor.save(update_fields=["face_enrolled"])

    challenge_purpose = "verify" if is_enrolled else "enroll"
    ch_obj, raw_nonce, prompt = DoctorFaceChallenge.issue_for_doctor(doctor, purpose=challenge_purpose)
    pending_token = generate_pending_token(user.pk)
    trigger_background_warmup()

    _log_auth_audit(user, AuthAuditLog.STEP_PASSWORD, True, request, "password_ok")
    return Response(
        {
            "auth_flow": "doctor_step1",
            "pending_token": pending_token,
            "challenge_nonce": raw_nonce,
            "challenge_type": ch_obj.challenge_type,
            "challenge": ch_obj.challenge_type,
            "challenge_prompt": prompt,
            "challenge_expires_at": ch_obj.expires_at.isoformat(),
            "face_enrolled": is_enrolled,
            "enrollment_status": profile.enrollment_status,
            "consent_status": profile.consent_status,
            "user_id": user.pk,
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "license_no": doctor.license_no,
        },
        status=status.HTTP_200_OK,
    )


class DoctorPasswordLoginView(APIView):
    """
    Step 1 of Doctor Auth: Email / medical licence / username + password.
    Issues a short-lived pending_token + single-use cryptographic liveness challenge.
    Never issues a clinical JWT.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "doctor_auth"
    serializer_class = DoctorLoginSerializer

    def post(self, request):
        serializer = DoctorLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = _authenticate_portal_user(
            serializer.validated_data["identifier"],
            serializer.validated_data["password"],
        )
        if user is None:
            _log_auth_audit(None, AuthAuditLog.STEP_PASSWORD, False, request, "bad_credentials")
            return Response(
                {"detail": "Invalid credentials. Please verify your Doctor ID and password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        doctor = _cached_related(user, "doctor_profile")
        if doctor is None:
            _log_biometric_event(
                doctor=None,
                actor=user,
                event_type="UNAUTHORIZED_ACCESS",
                verification_status="blocked",
                liveness_status="not_checked",
                request=request,
                failure_reason="non_doctor_attempted_doctor_login",
            )
            return Response({"detail": "User does not have a doctor profile."}, status=status.HTTP_403_FORBIDDEN)

        return _build_doctor_step1_response(user, doctor, request)


class PortalLoginView(APIView):
    """
    Single-round-trip unified login for /login:
    - Doctors receive the Step-1 biometric pending_token (never a bypass JWT).
    - Non-doctors receive RoleTokenObtainPair JWTs without a wasted /doctor/login/ round-trip.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = DoctorLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = _authenticate_portal_user(
            serializer.validated_data["identifier"],
            serializer.validated_data["password"],
            include_all_roles=True,
        )
        if user is None:
            return Response(
                {"detail": "Invalid credentials. Please check your username and password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        doctor = _cached_related(user, "doctor_profile")
        if doctor is not None:
            return _build_doctor_step1_response(user, doctor, request)

        refresh = RefreshToken.for_user(user)
        payload = build_role_token_payload(
            user,
            data={
                "auth_flow": "direct_jwt",
                "refresh": str(refresh),
                "access": str(refresh.access_token),
            },
            request=request,
        )
        return Response(payload, status=status.HTTP_200_OK)


class DoctorFaceLivenessView(APIView):
    """
    GET / POST /api/doctor/face/liveness
    Issues a fresh single-use randomized liveness challenge or evaluates pre-flight
    quality + PAD/liveness frames. Note: `/verify` still independently checks liveness.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "biometric_liveness"

    def get(self, request):
        trigger_background_warmup()
        pending = request.query_params.get("pending_token", "") or request.META.get("HTTP_X_PENDING_TOKEN", "")
        purpose = request.query_params.get("purpose", "verify")
        if purpose not in ("enroll", "re_enroll", "verify", "liveness"):
            purpose = "verify"

        user, doctor, err, _ = _resolve_doctor_owner(request, pending_token=pending)
        if err is not None:
            return err

        ch_obj, raw_nonce, prompt = DoctorFaceChallenge.issue_for_doctor(doctor, purpose=purpose)
        return Response(
            {
                "challenge_nonce": raw_nonce,
                "challenge_type": ch_obj.challenge_type,
                "challenge": ch_obj.challenge_type,
                "challenge_prompt": prompt,
                "challenge_expires_at": ch_obj.expires_at.isoformat(),
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = DoctorFaceLivenessSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        pending = data.get("pending_token", "")
        user, doctor, err, _ = _resolve_doctor_owner(request, pending_token=pending)
        if err is not None:
            return err

        if data.get("action") == "challenge":
            ch_obj, raw_nonce, prompt = DoctorFaceChallenge.issue_for_doctor(doctor, purpose=data.get("purpose", "verify"))
            return Response(
                {
                    "challenge_nonce": raw_nonce,
                    "challenge_type": ch_obj.challenge_type,
                    "challenge": ch_obj.challenge_type,
                    "challenge_prompt": prompt,
                    "challenge_expires_at": ch_obj.expires_at.isoformat(),
                },
                status=status.HTTP_200_OK,
            )

        frames = data.get("frames") or []
        if len(frames) < 2:
            return Response({"detail": "At least 2 frames are required for liveness inspection."}, status=status.HTTP_400_BAD_REQUEST)

        telemetry = data.get("device_telemetry") or {}
        passed, msg, metrics = verify_live_frames_only(
            frames,
            challenge_type=data.get("challenge_type", "blink"),
            device_info=telemetry,
        )
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type="LIVENESS",
            verification_status="passed" if passed else ("spoof_suspected" if metrics.get("liveness_status") == "spoof_suspected" else "failed"),
            liveness_status=metrics.get("liveness_status", "passed" if passed else "failed"),
            request=request,
            failure_reason="" if passed else msg[:255],
            pad_score=metrics.get("pad_score"),
            telemetry=telemetry,
        )
        if not passed:
            code, friendly, _ = _failure_code_and_message(msg)
            return Response({"liveness_passed": False, "status_code": code, "detail": friendly}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"liveness_passed": True, "status_code": "liveness_passed", "detail": "Live check passed."}, status=status.HTTP_200_OK)


class DoctorFaceEnrollView(APIView):
    """
    POST /api/doctor/face/enroll
    Enrolls a 512-d ArcFace template encrypted with AES-256-GCM after PAD + active liveness + consent.
    Rejects overwriting already-enrolled templates (requires authorized `/re-enroll`).
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "biometric_enroll"

    def post(self, request):
        serializer = DoctorFaceEnrollSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        user, doctor, err, _ = _resolve_doctor_owner(request, pending_token=data.get("pending_token", ""))
        if err is not None:
            return err

        profile = _get_or_init_profile(doctor)
        lock_resp = _check_progressive_lockout(profile, doctor)
        if lock_resp is not None:
            return lock_resp

        # Prevent duplicate/unauthorized re-registration over an active template
        if _check_is_active_arcface_enrolled(doctor, profile):
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="ENROLL",
                verification_status="blocked",
                liveness_status="not_checked",
                request=request,
                failure_reason="duplicate_enrollment_blocked",
            )
            return Response(
                {
                    "detail": "Doctor biometric template is already enrolled. Use the authorized re-enrollment endpoint.",
                    "status_code": "already_enrolled",
                },
                status=status.HTTP_409_CONFLICT,
            )

        ok_nonce, ch_obj, nonce_err = DoctorFaceChallenge.consume_nonce(doctor, data["challenge_nonce"])
        if not ok_nonce or ch_obj is None:
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="ENROLL",
                verification_status="failed",
                liveness_status="not_checked",
                request=request,
                failure_reason="invalid_or_reused_challenge_nonce",
            )
            return Response({"detail": nonce_err, "status_code": "invalid_challenge"}, status=status.HTTP_401_UNAUTHORIZED)

        telemetry = data.get("device_telemetry") or {}
        try:
            embedding, metrics = process_enrollment_frames(
                data["frames"],
                challenge_type=ch_obj.challenge_type,
                device_info=telemetry,
            )
        except Exception as exc:
            code, friendly, is_spoof = _failure_code_and_message(str(exc))
            _log_auth_audit(user, AuthAuditLog.STEP_ENROLL, False, request, code)
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="ENROLL",
                verification_status="spoof_suspected" if is_spoof else "failed",
                liveness_status="spoof_suspected" if is_spoof else "failed",
                request=request,
                failure_reason=code,
                telemetry=telemetry,
            )
            return Response({"detail": friendly, "status_code": code}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        model_name = get_active_model_name()
        with transaction.atomic():
            profile.set_embedding(embedding, model_name=model_name)
            profile.enrollment_status = DoctorBiometricProfile.ENROLL_ENROLLED
            profile.consent_status = DoctorBiometricProfile.CONSENT_GRANTED
            profile.consent_given_at = now
            profile.consent_withdrawn_at = None
            profile.failed_attempts = 0
            profile.locked_until = None
            profile.is_locked = False
            profile.last_verified_at = now
            profile.save()

            doctor.face_enrolled = True
            doctor.face_failed_attempts = 0
            doctor.face_locked = False
            doctor.save(update_fields=["face_enrolled", "face_failed_attempts", "face_locked"])

        _log_auth_audit(user, AuthAuditLog.STEP_ENROLL, True, request, "arcface_512_enrolled")
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type="ENROLL",
            verification_status="passed",
            liveness_status="passed",
            request=request,
            pad_score=metrics.get("pad_score"),
            telemetry=telemetry,
        )

        jwt_data = _issue_full_jwt(user, doctor)
        return Response(
            {
                "detail": "Face biometric template enrolled securely.",
                "status_code": "enrolled",
                "enrollment_status": profile.enrollment_status,
                "consent_status": profile.consent_status,
                **jwt_data,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceReEnrollView(APIView):
    """
    POST /api/doctor/face/re-enroll
    Authorized biometric re-enrollment:
      Requires EITHER an authenticated face-verified JWT OR an active admin reset
      (`re_enroll_required` / `deleted` / `not_enrolled`) with Step-1 credentials.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "biometric_enroll"

    def post(self, request):
        serializer = DoctorFaceEnrollSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        user, doctor, err, auth_mode = _resolve_doctor_owner(request, pending_token=data.get("pending_token", ""))
        if err is not None:
            return err

        profile = _get_or_init_profile(doctor)
        lock_resp = _check_progressive_lockout(profile, doctor)
        if lock_resp is not None:
            return lock_resp

        if auth_mode == "jwt":
            # Ensure password-only JWT cannot silently overwrite an enrolled face
            auth_token = getattr(request, "auth", None)
            face_ok = bool(auth_token and auth_token.get("face_verified")) if auth_token is not None else False
            if not face_ok and _check_is_active_arcface_enrolled(doctor, profile):
                return Response(
                    {"detail": "Active face-verified session or admin reset required to re-enroll an enrolled template."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        elif _check_is_active_arcface_enrolled(doctor, profile):
            return Response(
                {
                    "detail": "Cannot re-enroll via password token while an active biometric template exists. Sign in or request an admin reset.",
                    "status_code": "re_enroll_authorization_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        ok_nonce, ch_obj, nonce_err = DoctorFaceChallenge.consume_nonce(doctor, data["challenge_nonce"])
        if not ok_nonce or ch_obj is None:
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="RE_ENROLL",
                verification_status="failed",
                liveness_status="not_checked",
                request=request,
                failure_reason="invalid_or_reused_challenge_nonce",
            )
            return Response({"detail": nonce_err, "status_code": "invalid_challenge"}, status=status.HTTP_401_UNAUTHORIZED)

        telemetry = data.get("device_telemetry") or {}
        try:
            embedding, metrics = process_enrollment_frames(
                data["frames"],
                challenge_type=ch_obj.challenge_type,
                device_info=telemetry,
            )
        except Exception as exc:
            code, friendly, is_spoof = _failure_code_and_message(str(exc))
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="RE_ENROLL",
                verification_status="spoof_suspected" if is_spoof else "failed",
                liveness_status="spoof_suspected" if is_spoof else "failed",
                request=request,
                failure_reason=code,
                telemetry=telemetry,
            )
            return Response({"detail": friendly, "status_code": code}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        model_name = get_active_model_name()
        with transaction.atomic():
            profile.set_embedding(embedding, model_name=model_name)
            profile.enrollment_status = DoctorBiometricProfile.ENROLL_ENROLLED
            profile.consent_status = DoctorBiometricProfile.CONSENT_GRANTED
            profile.consent_given_at = now
            profile.consent_withdrawn_at = None
            profile.failed_attempts = 0
            profile.locked_until = None
            profile.is_locked = False
            profile.last_verified_at = now
            profile.save()

            doctor.face_enrolled = True
            doctor.face_failed_attempts = 0
            doctor.face_locked = False
            doctor.save(update_fields=["face_enrolled", "face_failed_attempts", "face_locked"])

        _log_auth_audit(user, AuthAuditLog.STEP_ENROLL, True, request, "arcface_512_reenrolled")
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type="RE_ENROLL",
            verification_status="passed",
            liveness_status="passed",
            request=request,
            pad_score=metrics.get("pad_score"),
            telemetry=telemetry,
        )

        jwt_data = _issue_full_jwt(user, doctor)
        return Response(
            {
                "detail": "Face biometric template re-enrolled securely.",
                "status_code": "re_enrolled",
                "enrollment_status": profile.enrollment_status,
                "consent_status": profile.consent_status,
                **jwt_data,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceVerifyView(APIView):
    """
    POST /api/doctor/face/verify
    Step 2: Verifies single-use nonce, active/passive liveness, MiniFASNet PAD,
    and 1:1 ArcFace cosine similarity strictly against the claimed doctor's AES-256-GCM template.
    Never exposes embeddings or numeric similarity scores to callers.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "biometric_verify"

    def post(self, request):
        serializer = DoctorFaceVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        user, doctor, err, _ = _resolve_doctor_owner(request, pending_token=data.get("pending_token", ""))
        if err is not None:
            return err

        profile = _get_or_init_profile(doctor)
        lock_resp = _check_progressive_lockout(profile, doctor)
        if lock_resp is not None:
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="VERIFY",
                verification_status="blocked",
                liveness_status="not_checked",
                request=request,
                failure_reason="lockout_or_backoff_active",
            )
            return lock_resp

        if not _check_is_active_arcface_enrolled(doctor, profile):
            return Response(
                {
                    "detail": "Biometric template not enrolled or consent withdrawn. Complete face enrollment first.",
                    "status_code": "not_enrolled",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok_nonce, ch_obj, nonce_err = DoctorFaceChallenge.consume_nonce(doctor, data["challenge_nonce"])
        if not ok_nonce or ch_obj is None:
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="VERIFY",
                verification_status="failed",
                liveness_status="not_checked",
                request=request,
                failure_reason="invalid_or_reused_challenge_nonce",
            )
            return Response({"detail": nonce_err, "status_code": "invalid_challenge"}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            stored_embedding = profile.get_embedding()
        except Exception:
            profile.enrollment_status = DoctorBiometricProfile.ENROLL_RE_ENROLL_REQUIRED
            profile.save(update_fields=["enrollment_status", "updated_at"])
            doctor.face_enrolled = False
            doctor.save(update_fields=["face_enrolled"])
            return Response(
                {"detail": "Biometric template unavailable or key rotated. Please re-enroll.", "status_code": "re_enroll_required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        telemetry = data.get("device_telemetry") or {}
        passed, raw_msg, metrics = verify_1to1_face(
            stored_embedding,
            data["frames"],
            challenge_type=ch_obj.challenge_type,
            device_info=telemetry,
        )

        if not passed:
            code, friendly, is_spoof = _failure_code_and_message(raw_msg)
            locked, remaining, delay_sec = _record_failed_attempt(profile, doctor)
            _log_auth_audit(user, AuthAuditLog.STEP_FACE, False, request, f"{code}{'_locked' if locked else ''}")
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="VERIFY",
                verification_status="spoof_suspected" if is_spoof else ("blocked" if locked else "failed"),
                liveness_status=metrics.get("liveness_status", "failed"),
                request=request,
                failure_reason=code,
                pad_score=metrics.get("pad_score"),
                telemetry=telemetry,
            )
            if locked:
                return Response(
                    {
                        "detail": "Account biometric access locked after repeated failed attempts. Contact administrator.",
                        "status_code": "account_locked",
                        "attempts_remaining": 0,
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {
                    "detail": friendly,
                    "status_code": code,
                    "attempts_remaining": remaining,
                    "retry_after_seconds": delay_sec,
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        now = timezone.now()
        with transaction.atomic():
            profile.failed_attempts = 0
            profile.locked_until = None
            profile.last_verified_at = now
            profile.save(update_fields=["failed_attempts", "locked_until", "last_verified_at", "updated_at"])

            doctor.face_failed_attempts = 0
            doctor.face_locked = False
            doctor.save(update_fields=["face_failed_attempts", "face_locked"])

        _log_auth_audit(user, AuthAuditLog.STEP_FACE, True, request, "face_verified_ok")
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type="VERIFY",
            verification_status="passed",
            liveness_status="passed",
            request=request,
            pad_score=metrics.get("pad_score"),
            telemetry=telemetry,
        )

        jwt_data = _issue_full_jwt(user, doctor)
        return Response(
            {
                "detail": "Authentication successful.",
                "status_code": "authenticated",
                **jwt_data,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceStatusView(APIView):
    """
    GET /api/doctor/face/status
    Authenticated owning doctor only. Never returns encrypted/plaintext embeddings or PAD/similarity scores.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user, doctor, err, _ = _resolve_doctor_owner(request, require_jwt_for_authenticated=True)
        if err is not None:
            return err

        profile = _get_or_init_profile(doctor)
        recent_logs = [
            {
                "id": log.id,
                "event_type": log.event_type,
                "verification_status": log.verification_status,
                "liveness_status": log.liveness_status,
                "failure_reason": log.failure_reason,
                "timestamp": log.timestamp.isoformat(),
            }
            for log in doctor.face_verification_logs.all()[:15]
        ]
        return Response(
            {
                "doctor_id": doctor.pk,
                "enrollment_status": profile.enrollment_status,
                "consent_status": profile.consent_status,
                "model_name": profile.model_name,
                "embedding_dim": profile.embedding_dim,
                "encryption_key_version": profile.encryption_key_version,
                "is_locked": profile.is_locked or doctor.face_locked,
                "failed_attempts": profile.failed_attempts,
                "locked_until": profile.locked_until.isoformat() if profile.locked_until else None,
                "consent_given_at": profile.consent_given_at.isoformat() if profile.consent_given_at else None,
                "consent_withdrawn_at": profile.consent_withdrawn_at.isoformat() if profile.consent_withdrawn_at else None,
                "retention_expires_at": profile.retention_expires_at.isoformat() if profile.retention_expires_at else None,
                "last_verified_at": profile.last_verified_at.isoformat() if profile.last_verified_at else None,
                "created_at": profile.created_at.isoformat(),
                "updated_at": profile.updated_at.isoformat(),
                "recent_events": recent_logs,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceTemplateDeleteView(APIView):
    """
    DELETE /api/doctor/face/template
    Securely deletes the doctor's encrypted biometric template (and optionally withdraws consent).
    Restricted strictly to owning verified doctor or Django admin.
    """

    permission_classes = [IsAuthenticated]

    def delete(self, request):
        withdraw_param = request.query_params.get("withdraw_consent")
        if withdraw_param is None and isinstance(request.data, dict):
            withdraw_param = request.data.get("withdraw_consent", False)
        withdraw_consent = str(withdraw_param).lower() in ("1", "true", "yes")

        if request.user.is_staff or request.user.is_superuser:
            target_id = request.query_params.get("doctor_id") or (request.data.get("doctor_id") if isinstance(request.data, dict) else None)
            if target_id:
                doctor = Doctor.objects.filter(pk=target_id).first()
                if not doctor:
                    return Response({"detail": "Doctor not found."}, status=status.HTTP_404_NOT_FOUND)
                user = request.user
            else:
                user, doctor, err, _ = _resolve_doctor_owner(request, require_jwt_for_authenticated=True)
                if err is not None:
                    return err
        else:
            user, doctor, err, _ = _resolve_doctor_owner(request, require_jwt_for_authenticated=True)
            if err is not None:
                return err

        profile = _get_or_init_profile(doctor)
        with transaction.atomic():
            profile.secure_delete(withdraw_consent=withdraw_consent)
            DoctorFaceTemplate.objects.filter(doctor=doctor).delete()
            doctor.face_enrolled = False
            doctor.save(update_fields=["face_enrolled"])

        event_type = "CONSENT_WITHDRAWN" if withdraw_consent else "TEMPLATE_DELETED"
        _log_auth_audit(user, AuthAuditLog.STEP_ENROLL, True, request, event_type.lower())
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type=event_type,
            verification_status="deleted",
            liveness_status="not_checked",
            request=request,
        )
        return Response(
            {
                "detail": "Biometric template securely deleted." + (" Consent withdrawn." if withdraw_consent else ""),
                "enrollment_status": profile.enrollment_status,
                "consent_status": profile.consent_status,
            },
            status=status.HTTP_200_OK,
        )


class DoctorBiometricConsentView(APIView):
    """
    POST /api/doctor/face/consent
    Explicit biometric consent management (`action`: `withdraw` | `grant`).
    Withdrawal immediately wipes stored templates and disables face authentication until re-consent.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        user, doctor, err, _ = _resolve_doctor_owner(request, require_jwt_for_authenticated=True)
        if err is not None:
            return err

        action = (request.data.get("action") or "").strip().lower()
        if action not in ("withdraw", "grant"):
            return Response({"detail": "action must be 'withdraw' or 'grant'."}, status=status.HTTP_400_BAD_REQUEST)

        profile = _get_or_init_profile(doctor)
        if action == "withdraw":
            with transaction.atomic():
                profile.secure_delete(withdraw_consent=True)
                DoctorFaceTemplate.objects.filter(doctor=doctor).delete()
                doctor.face_enrolled = False
                doctor.save(update_fields=["face_enrolled"])
            _log_biometric_event(
                doctor=doctor,
                actor=user,
                event_type="CONSENT_WITHDRAWN",
                verification_status="deleted",
                liveness_status="not_checked",
                request=request,
            )
            return Response(
                {
                    "detail": "Biometric consent withdrawn and template permanently deleted.",
                    "consent_status": profile.consent_status,
                    "enrollment_status": profile.enrollment_status,
                },
                status=status.HTTP_200_OK,
            )

        now = timezone.now()
        profile.consent_status = DoctorBiometricProfile.CONSENT_GRANTED
        profile.consent_given_at = now
        profile.consent_withdrawn_at = None
        if profile.enrollment_status == DoctorBiometricProfile.ENROLL_DELETED:
            profile.enrollment_status = DoctorBiometricProfile.ENROLL_NOT_ENROLLED
        profile.save(update_fields=["consent_status", "consent_given_at", "consent_withdrawn_at", "enrollment_status", "updated_at"])
        _log_biometric_event(
            doctor=doctor,
            actor=user,
            event_type="CONSENT_GRANTED",
            verification_status="passed",
            liveness_status="not_checked",
            request=request,
        )
        return Response(
            {
                "detail": "Biometric consent recorded.",
                "consent_status": profile.consent_status,
                "enrollment_status": profile.enrollment_status,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceResetView(APIView):
    """
    POST /api/doctor/face-reset/<int:doctor_id>/
    Admin-only audited procedure to unlock, require re-enrollment, or revoke biometric status.
    """

    permission_classes = [IsAdminUser]

    def post(self, request, doctor_id: int):
        doctor = Doctor.objects.select_related("user").filter(pk=doctor_id).first()
        if not doctor:
            return Response({"detail": "Doctor not found."}, status=status.HTTP_404_NOT_FOUND)

        action = (request.data.get("action") or "unlock").strip().lower()
        reason = (request.data.get("reason") or f"admin_{action}")[:200]
        if action not in ("unlock", "require_re_enroll", "revoke"):
            return Response({"detail": "Invalid action. Choose unlock, require_re_enroll, or revoke."}, status=status.HTTP_400_BAD_REQUEST)

        profile = _get_or_init_profile(doctor)
        with transaction.atomic():
            if action == "unlock":
                doctor.face_locked = False
                doctor.face_failed_attempts = 0
                doctor.save(update_fields=["face_locked", "face_failed_attempts"])
                profile.is_locked = False
                profile.failed_attempts = 0
                profile.locked_until = None
                profile.save(update_fields=["is_locked", "failed_attempts", "locked_until", "updated_at"])
                v_status = "passed"
            elif action == "require_re_enroll":
                doctor.face_locked = False
                doctor.face_failed_attempts = 0
                doctor.face_enrolled = False
                doctor.save(update_fields=["face_locked", "face_failed_attempts", "face_enrolled"])
                profile.is_locked = False
                profile.failed_attempts = 0
                profile.locked_until = None
                profile.encrypted_embedding = b""
                profile.enrollment_status = DoctorBiometricProfile.ENROLL_RE_ENROLL_REQUIRED
                profile.save(update_fields=["is_locked", "failed_attempts", "locked_until", "encrypted_embedding", "enrollment_status", "updated_at"])
                v_status = "revoked"
            else:  # revoke
                doctor.face_locked = True
                doctor.face_enrolled = False
                doctor.save(update_fields=["face_locked", "face_enrolled"])
                profile.is_locked = True
                profile.encrypted_embedding = b""
                profile.enrollment_status = DoctorBiometricProfile.ENROLL_REVOKED
                profile.save(update_fields=["is_locked", "encrypted_embedding", "enrollment_status", "updated_at"])
                v_status = "revoked"

        _log_auth_audit(request.user, AuthAuditLog.STEP_FACE, True, request, f"admin_{action} doctor_pk={doctor.pk}")
        _log_biometric_event(
            doctor=doctor,
            actor=request.user,
            event_type="ADMIN_ACTION",
            verification_status=v_status,
            liveness_status="not_checked",
            request=request,
            failure_reason=reason,
        )
        return Response(
            {
                "detail": f"Administrative biometric action '{action}' applied for Dr. {doctor.user.get_full_name() or doctor.user.username}.",
                "enrollment_status": profile.enrollment_status,
            },
            status=status.HTTP_200_OK,
        )


class DoctorFaceDiagnosticView(APIView):
    """Admin-only diagnostic endpoint confirming OpenCV, ArcFace 512-d, MediaPipe, and MiniFASNet availability."""

    permission_classes = [IsAdminUser]

    def get(self, request):
        from .biometric_service import (
            _ensure_arcface,
            _get_fasnet,
            _get_haar_cascade,
            _get_mediapipe_landmarker,
            _get_sface_recognizer,
            _get_yunet_detector,
            _is_low_memory_mode,
            get_active_backend_mode,
        )

        info = {
            "backend_mode": get_active_backend_mode(),
            "low_memory_mode": _is_low_memory_mode(),
            "opencv_cascade_loaded": _get_haar_cascade() is not None,
            "yunet_loaded": _get_yunet_detector() is not None,
        }
        try:
            _get_sface_recognizer()
            info["sface_128_loaded"] = True
        except Exception as exc:
            info["sface_128_loaded"] = False
            info["sface_error"] = str(exc)

        if not _is_low_memory_mode():
            info["mediapipe_loaded"] = _get_mediapipe_landmarker() is not None
            info["fasnet_pad_loaded"] = _get_fasnet() is not None
            try:
                _ensure_arcface()
                info["arcface_512_loaded"] = True
            except Exception as exc:
                info["arcface_512_loaded"] = False
                info["arcface_error"] = str(exc)
        return Response(info, status=status.HTTP_200_OK)
