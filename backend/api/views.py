"""
API views for the NFC Medical ID application.

View organisation:
  PublicTagView         – GET /api/public/<tag_token>/         (no auth, rate-limited)
  DoctorRecordView      – GET /api/records/<tag_token>/        (IsVerifiedDoctor)
  RegisterView          – POST /api/auth/register/             (no auth)
  PatientProfileView    – GET/PATCH /api/patient/profile/      (IsPatientOwner)
  RegenTokenView        – POST /api/patient/regen-token/       (IsPatientOwner)
  EmergencyContactViews – CRUD /api/patient/contacts/          (IsPatientOwner)
  MedicalRecordViews    – CRUD /api/patient/records/           (IsPatientOwner)
  AccessLogView         – GET /api/patient/access-log/         (IsPatientOwner)
  DoctorProfileView     – GET /api/doctor/profile/             (IsVerifiedDoctor)
"""

import io
import logging
import mimetypes
import os
import uuid
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AccessLog,
    AccessSession,
    Admission,
    Bill,
    BillItem,
    Claim,
    CallProxySession,
    Doctor,
    DoctorDevice,
    EmergencyContact,
    InsuranceCompany,
    InsurancePlan,
    InsurerSubmission,
    MedicalRecord,
    Patient,
    PatientPolicy,
    Prescription,
    Receptionist,
    ScanAlert,
    PatientDocument,
    ClinicalVisit,
    Allergy,
    PendingChange,
    VerificationCheck,
    ClaimConsent,
    Notification,
    resolve_patient_by_tag_token,
    resolve_patient_for_doctor,
)
from .bill_state_machine import normalize_bill_status, transition_bill_status
from .doctor_billing_service import (
    MockInsurerAdapter,
    create_draft_bill_for_visit,
    evaluate_visit_verification,
    get_hospital_fixed_tariff,
)
from .ai_docs import extract_text_from_file, analyze_medical_document_text, verify_blood_group_proof
from .nim_service import (
    NIMDocumentService,
    NIMExtractionError,
    detect_allergy_suggestions,
    summarize_patient_for_doctor,
    verify_document_identity,
)
from .permissions import (
    IsApprovedDoctor,
    IsApprovedProtectedProfileViewer,
    IsClaimsOfficer,
    IsPatientOwner,
    IsReceptionist,
    IsRegisteredDevice,
    IsVerifiedDoctor,
)
from .serializers import (
    AccessLogSerializer,
    AdmissionSerializer,
    BillItemSerializer,
    BillSerializer,
    BillingQueueSerializer,
    ClaimSerializer,
    ClaimsOfficerProtectedProfileSerializer,
    DoctorDeviceSerializer,
    DoctorPatientSerializer,
    DoctorSerializer,
    DoctorVisitSerializer,
    EmergencyContactSerializer,
    InsurerSubmissionSerializer,
    MedicalRecordSerializer,
    MedicalRecordWriteSerializer,
    PatientPolicySerializer,
    PatientProtectedProfileSerializer,
    PatientSelfSerializer,
    PatientMeSerializer,
    PublicPatientSerializer,
    _resolve_contacts_list,
    ReceptionistProtectedProfileSerializer,
    ScanAlertSerializer,
    UserRegistrationSerializer,
    ClaimsOfficerClaimSerializer,
    PatientAdmissionSerializer,
    PatientDocumentSerializer,
    ClinicalVisitSerializer,
    AllergySerializer,
    collect_patient_allergies,
    PendingChangeSerializer,
    PatientAccessHistorySerializer,
    VerificationCheckSerializer,
)

logger = logging.getLogger("api")


def _anonymize_ip(ip: str | None) -> str | None:
    """Truncate IPv4 to /24 (e.g. 192.168.1.0) or IPv6 to /48 for GDPR/DPDP PII compliance."""
    if not ip:
        return ip
    if "." in ip:
        parts = ip.split(".")
        if len(parts) == 4:
            return f"{parts[0]}.{parts[1]}.{parts[2]}.0"
    if ":" in ip:
        parts = ip.split(":")
        if len(parts) >= 3:
            return ":".join(parts[:3]) + "::"
    return ip


def _get_client_ip(request) -> str | None:
    """
    Extract the real client IP, respecting X-Forwarded-For when behind a
    trusted reverse proxy. Anonymizes the last octet (GDPR / DPDP compliance).
    """
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    raw = xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR")
    return _anonymize_ip(raw)


# ── Public tag endpoint ───────────────────────────────────────────────────────

class PublicTagView(APIView):
    """
    GET /api/public/<tag_token>/

    Open endpoint — no authentication required.
    Rate limited to 20 requests per minute per IP (via django-ratelimit).
    Returns only the safe public fields (no address, no internal IDs).

    Security:
    - Returns HTTP 404 on unknown tokens (same response as invalid → no oracle).
    - Rate limiter checks REMOTE_ADDR, not a client-supplied header.
    - django-ratelimit is applied via is_ratelimited() helper (CBV-compatible).
    """

    permission_classes = [AllowAny]
    authentication_classes = []  # disable JWT parsing for public endpoint

    def get(self, request, tag_token: str):
        from django_ratelimit.core import is_ratelimited
        from rest_framework.exceptions import Throttled

        limited = is_ratelimited(
            request=request,
            group="public_tag",
            key="ip",
            rate="20/m",
            method="GET",
            increment=True,
        )
        if limited:
            raise Throttled(detail="Rate limit exceeded. Please try again later.")

        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if not patient.is_tag_active:
            ip = _get_client_ip(request)
            ua = request.META.get("HTTP_USER_AGENT", "")[:500]
            alerts = [
                ScanAlert(
                    patient=patient,
                    ip_address=ip,
                    user_agent=ua,
                    recipient_name=contact.name,
                    recipient_phone=contact.phone,
                    alert_message=f"PRIVACY NOTICE: Paused HealthTag was tapped from IP {ip or 'Unknown'}.",
                    is_delivered=True,
                )
                for contact in patient.emergency_contacts.all()
            ]
            if alerts:
                ScanAlert.objects.bulk_create(alerts)
            return Response(
                {
                    "is_paused": True,
                    "detail": "This HealthTag emergency card has been temporarily paused by the patient for privacy.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # Dispatch emergency scan alerts to registered emergency contacts in one query
        ip = _get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")[:500]
        alerts = [
            ScanAlert(
                patient=patient,
                ip_address=ip,
                user_agent=ua,
                recipient_name=contact.name,
                recipient_phone=contact.phone,
                alert_message=f"EMERGENCY ALERT: Your HealthTag emergency card was scanned from IP {ip or 'Unknown'}.",
                is_delivered=True,
            )
            for contact in patient.emergency_contacts.all()
        ]
        if alerts:
            ScanAlert.objects.bulk_create(alerts)

        serializer = PublicPatientSerializer(patient)
        resp = Response(serializer.data)
        resp["X-Robots-Tag"] = "noindex, nofollow"
        return resp


class HealthCheckView(APIView):
    """GET /api/health/ — Lightweight zero-DB health/warmth endpoint."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"ok": True}, status=status.HTTP_200_OK)


class PublicTagLocationView(APIView):
    """
    POST /api/public/<tag_token>/location/

    Open endpoint — no authentication required.
    Receives live GPS coordinates from the scanning smartphone browser and
    updates/creates the emergency ScanAlert telemetry for next-of-kin notification.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        lat = request.data.get("latitude")
        lng = request.data.get("longitude")
        if lat is None or lng is None:
            return Response(
                {"detail": "latitude and longitude are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            lat = float(lat)
            lng = float(lng)
        except (ValueError, TypeError):
            return Response(
                {"detail": "Invalid coordinates format."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return Response(
                {"detail": "Coordinates out of bounds."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        maps_url = f"https://maps.google.com/?q={lat:.6f},{lng:.6f}"

        from django.utils import timezone
        import datetime
        cutoff = timezone.now() - datetime.timedelta(minutes=10)
        recent_alerts = ScanAlert.objects.filter(patient=patient, timestamp__gte=cutoff)

        if recent_alerts.exists():
            for alert in recent_alerts:
                alert.latitude = lat
                alert.longitude = lng
                if "Live GPS:" not in alert.alert_message:
                    alert.alert_message = f"{alert.alert_message} Live GPS: {maps_url}"
                alert.save(update_fields=["latitude", "longitude", "alert_message"])
        else:
            ip = _get_client_ip(request)
            ua = request.META.get("HTTP_USER_AGENT", "")
            for contact in patient.emergency_contacts.all():
                ScanAlert.objects.create(
                    patient=patient,
                    ip_address=ip,
                    user_agent=ua[:500],
                    recipient_name=contact.name,
                    recipient_phone=contact.phone,
                    alert_message=f"EMERGENCY ALERT: HealthTag scanned. Live GPS: {maps_url}",
                    latitude=lat,
                    longitude=lng,
                    is_delivered=True,
                )

        return Response({
            "status": "ok",
            "latitude": lat,
            "longitude": lng,
            "maps_url": maps_url,
        })


def _send_twilio_sms(to_phone: str, message: str) -> tuple[bool, str]:
    """Send SMS via Twilio Messages API using the configured virtual number; returns (ok, err_detail)."""
    import requests
    from django.conf import settings

    sid = (getattr(settings, "TWILIO_ACCOUNT_SID", "") or "").strip()
    token = (getattr(settings, "TWILIO_AUTH_TOKEN", "") or "").strip()
    from_num = (getattr(settings, "TWILIO_PHONE_NUMBER", "") or "").strip()

    if not (sid and token and from_num):
        return False, "Twilio SMS is not configured."

    clean_to = _normalize_e164(to_phone) or to_phone.replace(" ", "").replace("-", "")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    payload = {"From": from_num, "To": clean_to, "Body": message}

    try:
        res = requests.post(url, auth=(sid, token), data=payload, timeout=8)
        if res.status_code in (200, 201):
            return True, ""
        err_msg = "Failed to send SMS via virtual number."
        try:
            err_msg = res.json().get("message") or err_msg
        except Exception:
            pass
        logger.warning("Twilio SMS dispatch failed (%s): %s", res.status_code, err_msg)
        return False, err_msg
    except Exception as exc:
        logger.warning("Twilio SMS dispatch failed: %s", exc)
        return False, "Network error contacting SMS bridge."


def dispatch_twilio_sms(to_phone: str, message: str) -> bool:
    """
    Direct authenticated REST dispatch to Twilio Programmable Messaging API.
    Zero external pip packages needed; uses standard requests session.
    """
    ok, _ = _send_twilio_sms(to_phone=to_phone, message=message)
    return ok


def _twilio_proxy_config() -> tuple[str, str, str]:
    sid = (getattr(settings, "TWILIO_ACCOUNT_SID", "") or "").strip()
    token = (getattr(settings, "TWILIO_AUTH_TOKEN", "") or "").strip()
    from_num = (getattr(settings, "TWILIO_PHONE_NUMBER", "") or "").strip()
    return sid, token, from_num


def _normalize_e164(raw_phone: str) -> str:
    """Normalize local 10-digit Indian or E.164 numbers to +<digits>; return '' if invalid."""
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


def _issue_proxy_phones(patient: Patient) -> dict[int, str]:
    """Return {contact_idx: '<twilio_number>,,<pin>#'} when Twilio voice masking is configured."""
    sid, token, from_num = _twilio_proxy_config()
    if not (sid and token and from_num):
        return {}

    proxy_phones: dict[int, str] = {}
    contacts = _resolve_contacts_list(patient, include_names=False)
    for idx, entry in enumerate(contacts):
        target_e164 = _normalize_e164(entry.get("phone", ""))
        if not target_e164:
            continue
        session = CallProxySession.get_or_issue(
            patient=patient,
            contact_index=idx,
            virtual_number=from_num,
            target_phone=target_e164,
        )
        proxy_phones[idx] = f"{from_num},,{session.pin_code}#"
    return proxy_phones


def _twiml_response(xml_body: str, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        f'<?xml version="1.0" encoding="UTF-8"?>{xml_body}',
        content_type="text/xml",
        status=status_code,
    )


def _verify_twilio_webhook_request(request, expected_sid: str, auth_token: str) -> bool:
    """Validate Twilio webhook using AccountSid and HMAC-SHA1 X-Twilio-Signature when present."""
    import base64
    import hashlib
    import hmac

    posted_sid = (request.data.get("AccountSid") or "").strip()
    if posted_sid != expected_sid:
        return False

    sig = (request.META.get("HTTP_X_TWILIO_SIGNATURE") or "").strip()
    if not sig:
        return True

    host = request.get_host()
    full_path = request.get_full_path()
    candidate_urls = [request.build_absolute_uri(), f"https://{host}{full_path}", f"http://{host}{full_path}"]
    post_items = sorted((k, v) for k, v in request.data.items())

    for url in dict.fromkeys(candidate_urls):
        data_str = url + "".join(f"{k}{v}" for k, v in post_items)
        digest = hmac.new(auth_token.encode("utf-8"), data_str.encode("utf-8"), hashlib.sha1).digest()
        expected_sig = base64.b64encode(digest).decode("utf-8")
        if hmac.compare_digest(sig, expected_sig):
            return True
    return False


def _proxy_ratelimit_key(group, request) -> str:
    """Use forwarded client IP behind Cloudflare/Render rather than shared proxy REMOTE_ADDR."""
    return _get_client_ip(request) or "anon"


class PublicMaskedCallView(APIView):
    """POST /api/public/<tag_token>/masked-call/ — Initiate two-way masked Twilio callback."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, tag_token: str):
        import requests
        from django_ratelimit.core import is_ratelimited
        from rest_framework.exceptions import Throttled

        if is_ratelimited(request=request, group="public_masked_call", key=_proxy_ratelimit_key, rate="15/m", method="POST", increment=True):
            raise Throttled(detail="Too many call requests. Please wait a minute.")

        sid, token, from_num = _twilio_proxy_config()
        if not (sid and token and from_num):
            return Response({"detail": "Masked calling is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if not patient.is_tag_active:
            return Response({"detail": "This HealthTag is paused by the patient."}, status=status.HTTP_403_FORBIDDEN)

        caller_e164 = _normalize_e164(request.data.get("caller_phone", ""))
        if not caller_e164:
            return Response({"detail": "Enter a valid mobile number with country code (e.g. +919876543210)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            contact_idx = int(request.data.get("contact_index", 0))
        except (TypeError, ValueError):
            contact_idx = 0

        contacts = _resolve_contacts_list(patient, include_names=False)
        if not (0 <= contact_idx < len(contacts)):
            return Response({"detail": "Emergency contact not found."}, status=status.HTTP_404_NOT_FOUND)

        target_e164 = _normalize_e164(contacts[contact_idx].get("phone", ""))
        if not target_e164:
            return Response({"detail": "Emergency contact phone is not dialable."}, status=status.HTTP_400_BAD_REQUEST)

        session = CallProxySession.get_or_issue(
            patient=patient,
            contact_index=contact_idx,
            virtual_number=from_num,
            target_phone=target_e164,
        )

        host = request.get_host()
        scheme = "http" if ("localhost" in host or "127.0.0.1" in host or "testserver" in host) else "https"
        voice_url = f"{scheme}://{host}/api/telephony/twilio/voice/?session={session.id}"

        try:
            res = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                auth=(sid, token),
                data={"From": from_num, "To": caller_e164, "Url": voice_url, "Timeout": 25},
                timeout=10,
            )
            if res.status_code not in (200, 201):
                err_msg = "Could not place masked call."
                try:
                    err_msg = res.json().get("message") or err_msg
                except Exception:
                    pass
                return Response({"detail": err_msg}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception as exc:
            logger.warning("Twilio masked call API error: %s", exc)
            return Response({"detail": "Failed to reach telephony bridge."}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({"status": "calling", "virtual_number": from_num, "pin_code": session.pin_code})


class PublicVoiceTokenView(APIView):
    """GET /api/public/<tag_token>/voice-token/ — Short-lived Twilio WebRTC Voice token."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, tag_token: str):
        import secrets
        import time
        import jwt
        from django_ratelimit.core import is_ratelimited
        from rest_framework.exceptions import Throttled

        if is_ratelimited(request=request, group="public_voice_token", key=_proxy_ratelimit_key, rate="30/m", method="GET", increment=True):
            raise Throttled(detail="Too many voice token requests. Please wait a minute.")

        sid, _, from_num = _twilio_proxy_config()
        key_sid = (getattr(settings, "TWILIO_API_KEY_SID", "") or "").strip()
        key_secret = (getattr(settings, "TWILIO_API_KEY_SECRET", "") or "").strip()
        app_sid = (getattr(settings, "TWILIO_TWIML_APP_SID", "") or "").strip()
        if not (sid and from_num and key_sid and key_secret and app_sid):
            return Response({"detail": "Browser voice calling is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if not patient.is_tag_active:
            return Response({"detail": "This HealthTag is paused by the patient."}, status=status.HTTP_403_FORBIDDEN)

        now_ts = int(time.time())
        payload = {
            "jti": f"{key_sid}-{now_ts}-{secrets.token_hex(4)}",
            "iss": key_sid,
            "sub": sid,
            "nbf": now_ts,
            "exp": now_ts + 1800,
            "grants": {
                "identity": f"healthtag_{patient.id}_{secrets.token_hex(3)}",
                "voice": {
                    "outgoing": {
                        "application_sid": app_sid,
                    }
                },
            },
        }
        token_str = jwt.encode(
            payload,
            key_secret,
            algorithm="HS256",
            headers={"typ": "JWT", "cty": "twilio-fpa;v=1"},
        )
        if isinstance(token_str, bytes):
            token_str = token_str.decode("utf-8")

        return Response({"token": token_str, "virtual_number": from_num})


def _build_emergency_location_alert(
    tag_token: str, raw_lat, raw_lng
) -> tuple[str, float | None, float | None]:
    """Build card/Maps URLs and emergency alert SMS/WhatsApp text cleanly."""
    frontend_base = (getattr(settings, "FRONTEND_URL", "https://nfc-emergency.vercel.app") or "").rstrip("/")
    card_url = f"{frontend_base}/t/{tag_token}"
    maps_url = card_url
    lat_num = None
    lng_num = None
    if raw_lat is not None and raw_lng is not None:
        try:
            lat_val = float(raw_lat)
            lng_val = float(raw_lng)
            if -90 <= lat_val <= 90 and -180 <= lng_val <= 180:
                lat_num = lat_val
                lng_num = lng_val
                maps_url = f"https://maps.google.com/?q={lat_val},{lng_val}"
        except (TypeError, ValueError):
            pass

    alert_text = (
        "EMERGENCY ALERT: This HealthTag was scanned. Patient may need immediate assistance.\n\n"
        f"Live GPS Location:\n{maps_url}\n\n"
        f"Emergency Medical Card:\n{card_url}"
    )
    return alert_text, lat_num, lng_num


class PublicWhatsAppRedirectView(APIView):
    """GET /api/public/<tag_token>/whatsapp/ — Redirects to wa.me/<real_primary_contact> with live alert text."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, tag_token: str):
        from urllib.parse import quote
        from django.http import HttpResponseRedirect
        from django_ratelimit.core import is_ratelimited
        from rest_framework.exceptions import Throttled

        if is_ratelimited(request=request, group="public_whatsapp_redirect", key=_proxy_ratelimit_key, rate="30/m", method="GET", increment=True):
            raise Throttled(detail="Too many requests. Please wait a minute.")

        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if not patient.is_tag_active:
            return Response({"detail": "This HealthTag is paused by the patient."}, status=status.HTTP_403_FORBIDDEN)

        contacts = _resolve_contacts_list(patient, include_names=False)
        if not contacts:
            return Response({"detail": "No emergency contact configured."}, status=status.HTTP_404_NOT_FOUND)

        real_e164 = _normalize_e164(contacts[0].get("phone", ""))
        if not real_e164:
            return Response({"detail": "Primary contact phone is not valid for WhatsApp."}, status=status.HTTP_400_BAD_REQUEST)
        wa_digits = real_e164.lstrip("+")

        alert_text, _, _ = _build_emergency_location_alert(
            tag_token, request.GET.get("lat"), request.GET.get("lng")
        )
        return HttpResponseRedirect(f"https://wa.me/{wa_digits}?text={quote(alert_text)}")


class PublicSendSmsView(APIView):
    """POST /api/public/<tag_token>/send-sms/ — Sends GPS alert SMS FROM virtual Twilio number TO primary contact."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, tag_token: str):
        from django_ratelimit.core import is_ratelimited
        from rest_framework.exceptions import Throttled

        if is_ratelimited(request=request, group="public_send_sms", key=_proxy_ratelimit_key, rate="15/m", method="POST", increment=True):
            raise Throttled(detail="Too many SMS alerts requested. Please wait a minute.")

        sid, token, from_num = _twilio_proxy_config()
        if not (sid and token and from_num):
            return Response({"detail": "Virtual SMS dispatch is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            patient = resolve_patient_by_tag_token(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if not patient.is_tag_active:
            return Response({"detail": "This HealthTag is paused by the patient."}, status=status.HTTP_403_FORBIDDEN)

        contacts = _resolve_contacts_list(patient, include_names=False)
        if not contacts:
            return Response({"detail": "No emergency contact configured."}, status=status.HTTP_404_NOT_FOUND)

        target_e164 = _normalize_e164(contacts[0].get("phone", ""))
        if not target_e164:
            return Response({"detail": "Primary contact phone is not valid for SMS."}, status=status.HTTP_400_BAD_REQUEST)

        alert_text, lat_num, lng_num = _build_emergency_location_alert(
            tag_token, request.data.get("latitude"), request.data.get("longitude")
        )
        ok, err_detail = _send_twilio_sms(to_phone=target_e164, message=alert_text)

        ScanAlert.objects.create(
            patient=patient,
            ip_address=_get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
            recipient_name="",
            recipient_phone=target_e164,
            alert_message=alert_text,
            latitude=lat_num,
            longitude=lng_num,
            is_delivered=ok,
        )

        if not ok:
            return Response({"detail": err_detail}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({"status": "sent", "virtual_number": from_num})


class TwilioVoiceWebhookView(APIView):
    """POST /api/telephony/twilio/voice/ — TwiML webhook bridging masked calls to real contact."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from xml.sax.saxutils import escape

        sid, token, from_num = _twilio_proxy_config()
        if not (sid and token and from_num):
            return _twiml_response("<Response><Say>Service unavailable.</Say><Hangup/></Response>", status_code=503)

        if not _verify_twilio_webhook_request(request, sid, token):
            return _twiml_response("<Response><Say>Unauthorized request.</Say><Hangup/></Response>", status_code=403)

        now = timezone.now()
        session = None
        session_id = request.GET.get("session")
        raw_digits = request.data.get("Digits") or request.data.get("PinCode") or ""
        digits = "".join(ch for ch in str(raw_digits) if ch.isdigit())

        if session_id and session_id.isdigit():
            session = CallProxySession.objects.filter(id=int(session_id), expires_at__gt=now).first()
        elif digits:
            session = CallProxySession.objects.filter(pin_code=digits, expires_at__gt=now).first()
        elif request.GET.get("fallback") == "1":
            latest = CallProxySession.objects.filter(expires_at__gt=now).first()
            if latest:
                # Default to Primary Contact (contact_index=0) for the most recently scanned tag
                session = (
                    CallProxySession.objects.filter(patient_id=latest.patient_id, expires_at__gt=now)
                    .order_by("contact_index", "-id")
                    .first()
                )
        else:
            return _twiml_response(
                '<Response>'
                '<Gather numDigits="4" finishOnKey="#" timeout="5" action="/api/telephony/twilio/voice/" method="POST">'
                '<Say>HealthTag emergency bridge. Enter your 4 digit code or stay on the line.</Say>'
                '</Gather>'
                '<Redirect method="POST">/api/telephony/twilio/voice/?fallback=1</Redirect>'
                '</Response>'
            )

        if not session or not session.target_phone:
            return _twiml_response(
                "<Response><Say>Emergency bridge session expired or not found.</Say><Hangup/></Response>"
            )

        return _twiml_response(
            f'<Response>'
            f'<Say>Connecting your HealthTag emergency call now.</Say>'
            f'<Dial callerId="{escape(from_num)}" timeout="25">'
            f'<Number>{escape(session.target_phone)}</Number>'
            f'</Dial>'
            f'</Response>'
        )


def record_doctor_location_and_alert(patient: Patient, doctor_obj: Doctor, lat: float = None, lng: float = None, ip: str = None) -> bool:
    """
    Attaches doctor clinic GPS coordinates to AccessLog and enforces the 180-day (6-month)
    episode cooldown threshold for automatic next-of-kin emergency dispatch.
    ONLY fired on authorized doctor login/chart access.
    """
    from datetime import timedelta
    from django.utils import timezone
    now = timezone.now()

    # Update latest AccessLog with doctor coordinates if available
    recent_log = AccessLog.objects.filter(patient=patient, role="doctor").order_by("-timestamp").first()
    if recent_log and lat is not None and lng is not None:
        recent_log.latitude = lat
        recent_log.longitude = lng
        recent_log.save(update_fields=["latitude", "longitude"])

    # Require valid GPS coordinates before sending SMS notification.
    # Never send an alert with just 'Origin IP'; wait for live location pin.
    if lat is None or lng is None:
        return False

    # Cooldown check: dispatch if first time OR if >= 180 days (6 months) since last notification
    last_alert = patient.last_doctor_location_alert_at
    should_alert = (last_alert is None) or ((now - last_alert) >= timedelta(days=180))

    if should_alert:
        maps_url = f"https://maps.google.com/?q={lat:.6f},{lng:.6f}"
        doc_name = f"Dr. {doctor_obj.user.last_name or doctor_obj.user.username}" if doctor_obj and doctor_obj.user else "Attending Physician"
        gap_desc = "First clinical access" if last_alert is None else f"Episode after {(now - last_alert).days} days"
        msg = f"HOSPITAL ACCESS ({gap_desc}): {doc_name} accessed {patient.full_name}'s medical chart.\n📍 Location: {maps_url}"

        for contact in patient.emergency_contacts.all():
            ScanAlert.objects.create(
                patient=patient,
                ip_address=ip,
                recipient_name=contact.name,
                recipient_phone=contact.phone,
                alert_message=msg,
                latitude=lat,
                longitude=lng,
                is_delivered=True,
            )
            dispatch_twilio_sms(to_phone=contact.phone, message=msg)

        patient.last_doctor_location_alert_at = now
        patient.save(update_fields=["last_doctor_location_alert_at"])
        return True

    return False


class DoctorLocationView(APIView):
    """
    POST /api/tags/<tag_token>/doctor-location/

    Authenticated endpoint for verified doctors to automatically submit their clinic/ER GPS coordinates.
    Updates the access audit trail and dispatches emergency alerts according to cooldown rules.
    """
    permission_classes = [IsApprovedProtectedProfileViewer]

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        lat = request.data.get("latitude")
        lng = request.data.get("longitude")
        if lat is None or lng is None:
            return Response({"detail": "latitude and longitude required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            lat = float(lat)
            lng = float(lng)
        except (ValueError, TypeError):
            return Response({"detail": "Invalid coordinates format."}, status=status.HTTP_400_BAD_REQUEST)

        doctor_obj = getattr(request.user, "doctor_profile", None)
        alert_sent = record_doctor_location_and_alert(
            patient=patient,
            doctor_obj=doctor_obj,
            lat=lat,
            lng=lng,
            ip=_get_client_ip(request),
        )

        return Response({
            "status": "ok",
            "latitude": lat,
            "longitude": lng,
            "alert_dispatched": alert_sent,
            "maps_url": f"https://maps.google.com/?q={lat:.6f},{lng:.6f}",
        })


# ── Doctor record endpoint ────────────────────────────────────────────────────

class DoctorRecordView(APIView):
    """
    GET /api/records/<tag_token>/

    Requires a valid JWT and Doctor.is_verified == True (checked in DB).
    On success, writes an AccessLog entry before returning data.

    Security:
    - IsVerifiedDoctor checks DB, not JWT claims → revocation is instant.
    - AccessLog is written atomically before the response is returned.
    - The doctor's JWT does not contain the patient ID; the tag token is the
      only identifier, preventing ID enumeration.
    """

    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def get(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        if patient.access_pin:
            client_pin = (
                request.META.get("HTTP_X_PATIENT_PIN")
                or request.query_params.get("pin")
                or ""
            ).strip()
            if client_pin != patient.access_pin:
                return Response(
                    {
                        "pin_required": True,
                        "detail": "Patient medical record is protected by an access PIN. Please ask the patient for their PIN or use Break-Glass emergency override.",
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        doctor = request.user.doctor_profile

        # Identify accessing device if provided
        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or request.headers.get("X-Device-Id")
            if hasattr(request, "headers")
            else request.META.get("HTTP_X_DEVICE_ID")
        )
        doctor_device = None
        if device_id:
            from django.utils import timezone
            doctor_device = DoctorDevice.objects.filter(doctor=doctor, device_id=device_id).first()
            if doctor_device:
                doctor_device.last_used_at = timezone.now()
                doctor_device.save(update_fields=["last_used_at"])

        # Write audit log before returning data (fail-secure: if log fails,
        # the whole request fails).
        raw_lat = request.query_params.get("lat") or request.META.get("HTTP_X_LATITUDE")
        raw_lng = request.query_params.get("lng") or request.META.get("HTTP_X_LONGITUDE")
        doc_lat = None
        doc_lng = None
        if raw_lat and raw_lng:
            try:
                doc_lat = float(raw_lat)
                doc_lng = float(raw_lng)
            except (ValueError, TypeError):
                pass

        log = AccessLog.objects.create(
            doctor=doctor,
            user=request.user,
            patient=patient,
            device=doctor_device,
            role="doctor",
            purpose="Emergency clinical record inspection",
            ip_address=_get_client_ip(request),
            latitude=doc_lat,
            longitude=doc_lng,
        )
        logger.info(
            "Doctor pk=%s (device=%s) accessed records for patient pk=%s",
            doctor.pk,
            doctor_device.pk if doctor_device else "unregistered",
            patient.pk,
        )

        record_doctor_location_and_alert(
            patient=patient,
            doctor_obj=doctor,
            lat=doc_lat,
            lng=doc_lng,
            ip=_get_client_ip(request),
        )

        serializer = DoctorPatientSerializer(patient)
        data = dict(serializer.data)
        data["access_log_id"] = log.pk
        data["identity_confirmed"] = log.identity_confirmed
        data["session_duration_seconds"] = 1800
        return Response(data)


# ── Confirm patient identity ──────────────────────────────────────────────────

class ConfirmIdentityView(APIView):
    """
    POST /api/records/<tag_token>/confirm-identity/

    Verified doctor confirms that the physical patient matches the card photo/identity.
    Writes identity_confirmed=True to the AccessLog entry for this visit.
    """

    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        doctor = request.user.doctor_profile

        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or request.headers.get("X-Device-Id")
            if hasattr(request, "headers")
            else request.META.get("HTTP_X_DEVICE_ID")
        )
        doctor_device = None
        if device_id:
            doctor_device = DoctorDevice.objects.filter(doctor=doctor, device_id=device_id).first()

        # Update the latest access log entry, or create if absent
        log = (
            AccessLog.objects.filter(doctor=doctor, patient=patient)
            .order_by("-timestamp")
            .first()
        )
        if log:
            log.identity_confirmed = True
            log.save(update_fields=["identity_confirmed"])
        else:
            log = AccessLog.objects.create(
                doctor=doctor,
                user=request.user,
                patient=patient,
                device=doctor_device,
                role="doctor",
                purpose="Physical identity confirmation",
                ip_address=_get_client_ip(request),
                identity_confirmed=True,
            )

        logger.info(
            "Doctor pk=%s confirmed identity for patient pk=%s (log pk=%s)",
            doctor.pk,
            patient.pk,
            log.pk,
        )

        return Response(
            {
                "detail": "Patient identity confirmed successfully.",
                "identity_confirmed": True,
                "log_id": log.pk,
                "patient": f"{patient.user.first_name} {patient.user.last_name}".strip(),
                "timestamp": log.timestamp,
            },
            status=status.HTTP_200_OK,
        )


def generate_ai_clinical_summary(patient: Patient) -> dict:
    """
    Synthesizes patient's active medical history, allergies, chronic conditions,
    and medications into an emergency triage risk assessment.
    """
    records = patient.medical_records.all()
    all_allergies = []
    all_conditions = []
    all_medications = []
    for r in records:
        if r.allergies:
            for item in r.allergies.split(","):
                if item.strip():
                    all_allergies.append(item.strip())
        if r.conditions:
            for item in r.conditions.split(","):
                if item.strip():
                    all_conditions.append(item.strip())
        if r.medications:
            for item in r.medications.split(","):
                if item.strip():
                    all_medications.append(item.strip())

    # Deduplicate preserving order
    allergies = list(dict.fromkeys(all_allergies))
    conditions = list(dict.fromkeys(all_conditions))
    medications = list(dict.fromkeys(all_medications))

    # Calculate high-risk contraindications and clinical warnings
    warnings = []
    high_risk = False

    # Check drug allergies
    lower_allergies = [a.lower() for a in allergies]
    if any("penicillin" in a or "amoxicillin" in a for a in lower_allergies):
        warnings.append("CRITICAL: Severe Penicillin/Beta-lactam allergy. Avoid amoxicillin, cephalosporins, and piperacillin.")
        high_risk = True
    if any("sulfa" in a or "sulfonamide" in a for a in lower_allergies):
        warnings.append("ALERT: Sulfonamide allergy reported. Contraindication for Bactrim / sulfamethoxazole.")
    if any("nsaid" in a or "aspirin" in a or "ibuprofen" in a for a in lower_allergies):
        warnings.append("ALERT: NSAID / Aspirin hypersensitivity. Use paracetamol/acetaminophen for analgesia.")
    if any("contrast" in a for a in lower_allergies):
        warnings.append("ALERT: Iodine/Radiocontrast allergy reported. Pre-medicate with corticosteroids prior to CT with contrast.")

    # Check chronic conditions
    lower_conds = [c.lower() for c in conditions]
    if any("diabet" in c for c in lower_conds):
        warnings.append("HIGH RISK: Diabetes Mellitus detected. Check capillary blood glucose immediately on intake.")
        high_risk = True
    if any("hypertens" in c or "bp" in c or "cardiac" in c or "heart" in c for c in lower_conds):
        warnings.append("CARDIAC ALERT: Cardiovascular condition noted. Continuously monitor telemetry and BP.")
    if any("asthma" in c or "copd" in c or "respiratory" in c for c in lower_conds):
        warnings.append("RESPIRATORY ALERT: Asthma/COPD history. Monitor SpO2 and avoid non-selective beta-blockers.")
    if any("epilepsy" in c or "seiz" in c for c in lower_conds):
        warnings.append("NEURO ALERT: Seizure disorder reported. Ensure airway patency and have IV diazepam ready.")

    # Incorporate AI findings from patient-uploaded medical reports / scans
    uploaded_docs = patient.uploaded_documents.all()
    doc_summaries = []
    for doc in uploaded_docs:
        if doc.highlighted_diseases:
            for item in doc.highlighted_diseases:
                d_name = item.get("name") if isinstance(item, dict) else str(item)
                if d_name and d_name not in conditions:
                    conditions.append(d_name)
                if isinstance(item, dict) and item.get("severity") in ("CRITICAL", "HIGH"):
                    alert_txt = f"REPORT ALERT [{doc.title or 'Uploaded Scan'}]: {d_name} detected ({item.get('warning', 'High clinical priority')})"
                    if alert_txt not in warnings:
                        warnings.append(alert_txt)
                    high_risk = True
        if doc.detected_allergies:
            for a in doc.detected_allergies:
                if a not in allergies:
                    allergies.append(a)
        if doc.detected_medications:
            for m in doc.detected_medications:
                if m not in medications:
                    medications.append(m)
        doc_summaries.append({
            "id": doc.pk,
            "title": doc.title or os.path.basename(doc.file.name),
            "ai_summary": doc.ai_summary,
            "triage_level": doc.triage_level,
            "highlighted_diseases": doc.highlighted_diseases,
        })

    # Emergency protocol synthesis
    triage_level = "EMERGENCY (HIGH PRIORITY)" if (high_risk or len(allergies) > 0) else "ROUTINE"
    blood_info = f"Blood Group: {patient.blood_group}" if patient.blood_group else "Blood Group: Not on file (Type & Cross-match required)"

    protocol = [
        f"1. Immediate Cross-match / Transfusion safety: Verify {blood_info}.",
        f"2. Drug Administration: Cross-check against {len(allergies)} documented allergy profile(s).",
        f"3. Medication Reconciliation: Assess interaction with active maintenance medications ({', '.join(medications) if medications else 'None on file'}).",
        f"4. Primary Emergency Contacts: {patient.emergency_contacts.count()} verified contact(s) on file.",
    ]

    summary_text = (
        f"Patient {patient.full_name} presenting with {blood_info}. "
        f"Clinical history indicates {len(conditions)} recorded condition(s) and {len(allergies)} active allergy alert(s). "
        f"{'Key Contraindications: ' + ' | '.join(warnings) if warnings else 'No acute contraindications flagged.'}"
    )

    return {
        "patient_name": patient.full_name,
        "blood_group": patient.blood_group or "Unknown",
        "triage_priority": triage_level,
        "is_high_risk": high_risk,
        "chronic_conditions": conditions,
        "active_medications": medications,
        "known_allergies": allergies,
        "clinical_warnings": warnings,
        "recommended_protocol": protocol,
        "summary": summary_text,
        "uploaded_reports_summary": doc_summaries,
        "synthesized_at": timezone.now().isoformat(),
        "model_version": "MedGuard AI Clinical Engine v2.1",
    }


class BreakGlassRecordView(APIView):
    """
    POST /api/records/<tag_token>/break-glass/

    Emergency override endpoint. Allows an authenticated medical practitioner
    to immediately access clinical records during a life-threatening trauma
    or device/verification failure.
    Requires an explicit medical justification string (min 10 chars).
    Fail-secure: Writes an append-only AccessLog entry with is_break_glass=True
    and the justification BEFORE returning full medical records.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, tag_token: str):
        if not hasattr(request.user, "doctor_profile"):
            raise PermissionDenied("Only medical personnel may initiate a break-glass clinical override.")

        doctor = request.user.doctor_profile
        reason = request.data.get("reason", "").strip()
        if not reason or len(reason) < 10:
            raise ValidationError({
                "reason": "A valid emergency clinical justification (minimum 10 characters) is required for break-glass override."
            })

        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        # Identify device if present
        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or request.headers.get("X-Device-Id")
            if hasattr(request, "headers")
            else request.META.get("HTTP_X_DEVICE_ID")
        )
        doctor_device = None
        if device_id:
            doctor_device = DoctorDevice.objects.filter(doctor=doctor, device_id=device_id).first()

        # Fail-secure audit log written BEFORE record serialization
        log = AccessLog.objects.create(
            doctor=doctor,
            user=request.user,
            patient=patient,
            device=doctor_device,
            role="doctor",
            purpose="Break-glass emergency clinical override",
            ip_address=_get_client_ip(request),
            is_break_glass=True,
            break_glass_reason=reason,
        )
        logger.warning(
            "BREAK-GLASS OVERRIDE: Doctor pk=%s accessed Patient pk=%s. Reason: %s",
            doctor.pk, patient.pk, reason
        )

        serializer = DoctorPatientSerializer(patient)
        data = dict(serializer.data)
        data["access_log_id"] = log.pk
        data["identity_confirmed"] = log.identity_confirmed
        data["session_duration_seconds"] = 1800
        data["is_break_glass"] = True
        data["break_glass_reason"] = reason
        return Response({
            "warning": "BREAK-GLASS EMERGENCY OVERRIDE: Full clinical chart unlocked. Audit entry recorded.",
            "patient": data,
        })


class DoctorAISummaryView(APIView):
    """
    GET /api/records/<tag_token>/ai-summary/

    Returns an automated AI clinical synthesis and contraindication risk assessment
    for the emergency care team.
    """
    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def get(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        summary_data = generate_ai_clinical_summary(patient)
        return Response(summary_data)


class DoctorDeviceListView(generics.ListAPIView):
    """
    GET /api/doctor/devices/

    Verified doctor views their registered devices and revocation status.
    """

    serializer_class = DoctorDeviceSerializer
    permission_classes = [IsVerifiedDoctor]

    def get_queryset(self):
        try:
            return self.request.user.doctor_profile.devices.all()
        except Doctor.DoesNotExist:
            return DoctorDevice.objects.none()


# ── Auth / Registration ───────────────────────────────────────────────────────

class RegisterView(generics.CreateAPIView):
    """
    POST /api/auth/register/

    Creates a Patient or Doctor account.
    Doctor accounts are created with is_verified=False; admin must approve.
    """

    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        role = request.data.get("role", "patient")
        resp = {
            "detail": (
                "Account created successfully. "
                + (
                    "Your account is pending admin verification."
                    if role == "doctor"
                    else "You can now log in."
                )
            )
        }
        if role == "patient" and hasattr(user, "patient_profile"):
            resp["nfc_id"] = user.patient_profile.nfc_id
        rec = getattr(user, "recovery_phone", None)
        resp["phone_verified"] = bool(rec and rec.is_verified)
        return Response(resp, status=status.HTTP_201_CREATED)


# ── Patient profile ───────────────────────────────────────────────────────────

class PatientProfileView(generics.RetrieveUpdateAPIView):
    """
    GET  /api/patient/profile/    – read own profile
    PATCH /api/patient/profile/   – update own profile

    PUT is disabled; PATCH is used so clients can send partial updates.
    """

    serializer_class = PatientSelfSerializer
    permission_classes = [IsPatientOwner]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        try:
            patient = self.request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        self.check_object_permissions(self.request, patient)
        return patient


# ── Canonical /api/me/ & /api/me/photo/ views ─────────────────────────────────

class PatientMeView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/me/  – read authenticated patient's profile
    PATCH /api/me/  – update authenticated patient's emergency contacts, marks, appearance
    """

    serializer_class = PatientMeSerializer
    permission_classes = [IsPatientOwner]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        if not self.request.user or not self.request.user.is_authenticated:
            raise PermissionDenied("Authentication credentials required.")
        try:
            patient = self.request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found for this user.")
        self.check_object_permissions(self.request, patient)
        return patient


class PatientMePhotoView(APIView):
    """
    GET    /api/me/photo/  – stream authenticated patient's own photo
    POST   /api/me/photo/  – upload / replace photo (JPEG/PNG only, max 2MB, resize, strip EXIF)
    DELETE /api/me/photo/  – remove photo from disk and database
    """

    permission_classes = [IsPatientOwner]

    def get(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        if not patient.photo:
            raise Http404("No identification photo uploaded.")

        try:
            file_handle = patient.photo.open("rb")
            content_type = mimetypes.guess_type(patient.photo.name)[0] or "image/jpeg"
            return FileResponse(file_handle, content_type=content_type)
        except FileNotFoundError:
            raise Http404("Photo file not found on disk.")

    def post(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        file_obj = request.FILES.get("photo") or request.FILES.get("file")
        if not file_obj:
            return Response(
                {"detail": "No photo file provided. Send as 'photo' in multipart/form-data."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 1. Enforce 2 MB maximum upload limit
        MAX_UPLOAD_SIZE = 2 * 1024 * 1024  # 2MB
        if file_obj.size > MAX_UPLOAD_SIZE:
            return Response(
                {"detail": f"File size exceeds 2 MB limit (received {file_obj.size / (1024*1024):.2f} MB)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Enforce JPEG / PNG content type
        allowed_content_types = ["image/jpeg", "image/png", "image/jpg"]
        if file_obj.content_type.lower() not in allowed_content_types:
            return Response(
                {"detail": "Invalid file format. Only JPEG and PNG images are accepted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 3. Pillow validation, EXIF stripping, and aspect-ratio-safe resizing
        try:
            from PIL import Image
            import io
            from django.core.files.base import ContentFile

            img = Image.open(file_obj)
            img.verify()

            # Re-open after verify()
            file_obj.seek(0)
            img = Image.open(file_obj)

            if img.format not in ["JPEG", "PNG", "MPO"]:
                return Response(
                    {"detail": "Unsupported image format. Must be JPEG or PNG."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            out_format = "PNG" if img.format == "PNG" else "JPEG"
            if out_format == "JPEG" and img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

            # Resize down if larger than 1200x1200 maintaining aspect ratio
            img.thumbnail((1200, 1200), Image.Resampling.LANCZOS)

            # Strip EXIF metadata by re-saving into clean buffer without exif kwarg
            buf = io.BytesIO()
            img.save(buf, format=out_format, quality=88, optimize=True)
            buf.seek(0)

            ext = "png" if out_format == "PNG" else "jpg"
            filename = f"patient_{patient.pk}_{patient.tag_token[:8]}.{ext}"

            # Remove previous photo if existed
            if patient.photo:
                try:
                    patient.photo.delete(save=False)
                except Exception:
                    pass

            patient.photo.save(filename, ContentFile(buf.read()), save=True)

            return Response(
                {
                    "detail": "Photo uploaded, resized, and stripped of EXIF metadata successfully.",
                    "photo": "/api/me/photo/",
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error("Failed to process photo upload: %s", e)
            return Response({"detail": "Invalid or corrupted image file."}, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        if patient.photo:
            try:
                patient.photo.delete(save=False)
            except Exception:
                pass
            patient.photo = None
            patient.save(update_fields=["photo"])

        return Response({"detail": "Photo removed successfully."}, status=status.HTTP_200_OK)


class PatientBloodGroupProofView(APIView):
    """
    GET    /api/me/blood-group-proof/  – download uploaded proof of blood group report
    POST   /api/me/blood-group-proof/  – upload proof report & verify against chosen blood group
    DELETE /api/me/blood-group-proof/  – remove proof report and clear verification
    """

    permission_classes = [IsPatientOwner]

    def _get_patient(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)
        return patient

    def get(self, request):
        patient = self._get_patient(request)
        if not patient.blood_group_proof:
            raise Http404("No blood group proof report uploaded.")
        try:
            file_handle = patient.blood_group_proof.open("rb")
            content_type = mimetypes.guess_type(patient.blood_group_proof.name)[0] or "application/octet-stream"
            return FileResponse(file_handle, content_type=content_type)
        except FileNotFoundError:
            raise Http404("Proof file not found on disk.")

    def post(self, request):
        patient = self._get_patient(request)

        selected_bg = request.data.get("blood_group")
        if selected_bg is not None:
            selected_bg = str(selected_bg).strip().upper()
            valid_choices = {choice[0] for choice in Patient.BLOOD_GROUP_CHOICES}
            if selected_bg not in valid_choices:
                return Response(
                    {"detail": f"Invalid blood group '{selected_bg}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            patient.blood_group = selected_bg

        uploaded_file = request.FILES.get("file") or request.FILES.get("proof")
        if not uploaded_file:
            return Response(
                {"detail": "Please attach a blood group proof report (PDF, JPG, PNG, WEBP, or TXT)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if uploaded_file.size > 10 * 1024 * 1024:
            return Response(
                {"detail": "Proof file exceeds 10 MB maximum size."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        allowed_extensions = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".txt"}
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in allowed_extensions:
            return Response(
                {"detail": f"Unsupported file type '{ext}'. Supported: PDF, JPG, PNG, WEBP, TXT."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if patient.blood_group_proof:
            try:
                patient.blood_group_proof.delete(save=False)
            except Exception:
                pass

        patient.blood_group_proof = uploaded_file
        patient.save()

        nim_svc = NIMDocumentService()
        if nim_svc.is_configured and ext in {".pdf", ".jpg", ".jpeg", ".png"}:
            try:
                extracted = nim_svc.extract_document_data(
                    patient.blood_group_proof.path,
                    mime_type=uploaded_file.content_type or "",
                    doc_type="blood_group_report",
                )
                if not extracted.get("readable") or not verify_document_identity(extracted, patient):
                    result = {
                        "verified": False,
                        "detected_blood_group": "",
                        "note": "Needs review: NVIDIA NIM found document unreadable or patient identity mismatch.",
                    }
                else:
                    detected = extracted.get("blood_group") or ""
                    selected = (patient.blood_group or "").strip().upper()
                    if detected and selected and selected != "UNKNOWN" and detected == selected:
                        result = {
                            "verified": True,
                            "detected_blood_group": detected,
                            "note": f"Verified via NVIDIA NIM: Report confirms {detected}, matching your selected blood group.",
                        }
                    elif detected:
                        result = {
                            "verified": False,
                            "detected_blood_group": detected,
                            "note": f"Mismatch: NVIDIA NIM extracted {detected}, which does not match selected {selected}. Hidden from emergency card.",
                        }
                    else:
                        result = {
                            "verified": False,
                            "detected_blood_group": "",
                            "note": "NVIDIA NIM could not find a clear blood group in the uploaded report.",
                        }
            except NIMExtractionError:
                result = verify_blood_group_proof(
                    patient.blood_group,
                    patient.blood_group_proof.path,
                    mime_type=uploaded_file.content_type or "",
                )
        else:
            result = verify_blood_group_proof(
                patient.blood_group,
                patient.blood_group_proof.path,
                mime_type=uploaded_file.content_type or "",
            )
        patient.blood_group_verified = result["verified"]
        patient.blood_group_verification_status = "document-verified" if result["verified"] else "needs review"
        patient.blood_group_verified_at = timezone.now() if result["verified"] else None
        patient.blood_group_proof_detected = result["detected_blood_group"]
        patient.blood_group_proof_note = result["note"][:255]
        patient.save(
            update_fields=[
                "blood_group",
                "blood_group_verified",
                "blood_group_verification_status",
                "blood_group_verified_at",
                "blood_group_proof_detected",
                "blood_group_proof_note",
            ]
        )

        return Response(
            {
                "blood_group": patient.blood_group,
                "blood_group_verified": patient.blood_group_verified,
                "blood_group_verification_status": patient.blood_group_verification_status,
                "blood_group_verified_at": patient.blood_group_verified_at,
                "blood_group_proof_detected": patient.blood_group_proof_detected,
                "blood_group_proof_note": patient.blood_group_proof_note,
                "blood_group_proof_url": "/api/me/blood-group-proof/",
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        patient = self._get_patient(request)
        if patient.blood_group_proof:
            try:
                patient.blood_group_proof.delete(save=False)
            except Exception:
                pass
            patient.blood_group_proof = None
        patient.blood_group_verified = False
        patient.blood_group_verification_status = "self-reported"
        patient.blood_group_verified_at = None
        patient.blood_group_proof_detected = ""
        patient.blood_group_proof_note = "Blood group proof removed. Upload a matching report to display blood group publicly."
        patient.save(
            update_fields=[
                "blood_group_proof",
                "blood_group_verified",
                "blood_group_verification_status",
                "blood_group_verified_at",
                "blood_group_proof_detected",
                "blood_group_proof_note",
            ]
        )
        return Response(
            {
                "blood_group": patient.blood_group,
                "blood_group_verified": False,
                "blood_group_verification_status": "self-reported",
                "blood_group_verified_at": None,
                "blood_group_proof_detected": "",
                "blood_group_proof_note": patient.blood_group_proof_note,
                "blood_group_proof_url": None,
            },
            status=status.HTTP_200_OK,
        )


class DoctorRecordPhotoView(APIView):
    """
    GET /api/records/<tag_token>/photo/

    Protected photo endpoint:
    Serves patient's identification photo ONLY to verified doctors
    (or owning patient) with active registered devices.
    Logs every view in AccessLog.
    """

    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def get(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        doctor = request.user.doctor_profile

        # Identify device if present
        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or request.headers.get("X-Device-Id")
            if hasattr(request, "headers")
            else request.META.get("HTTP_X_DEVICE_ID")
        )
        doctor_device = None
        if device_id:
            from .models import DoctorDevice
            doctor_device = DoctorDevice.objects.filter(doctor=doctor, device_id=device_id).first()

        # Audit log the doctor accessing patient photo
        AccessLog.objects.create(
            doctor=doctor,
            user=request.user,
            patient=patient,
            device=doctor_device,
            role="doctor",
            purpose="Patient identification photo review",
            ip_address=_get_client_ip(request),
        )
        logger.info("Doctor pk=%s accessed identification photo for patient pk=%s", doctor.pk, patient.pk)

        if not patient.photo:
            raise Http404("Patient has no identification photo.")

        try:
            file_handle = patient.photo.open("rb")
            content_type = mimetypes.guess_type(patient.photo.name)[0] or "image/jpeg"
            return FileResponse(file_handle, content_type=content_type)
        except FileNotFoundError:
            raise Http404("Photo file not found on disk.")


# ── Protected Role-Scoped Patient Identity & Profile View ────────────────────

class ProtectedPatientProfileView(APIView):
    """
    GET /api/tags/<tag_token>/profile/

    Protected endpoint exposing patient's name and strictly role-scoped details
    to DB-approved, authenticated users:
      - doctor         : name, photo URL, identification details, full clinical history
      - receptionist   : name and admission/billing details only
      - claims_officer : name, claim bill, diagnosis, treatment for officer's company only
      - patient (owner): own protected summary
      - admin          : administrative identity verification summary

    Every call writes an AccessLog entry (user, patient, role, timestamp, IP, purpose)
    before returning data, and responds with `Cache-Control: no-store`.
    """

    permission_classes = [IsApprovedProtectedProfileViewer]

    def get(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        self.check_object_permissions(request, patient)

        user = request.user
        doctor_obj = None
        doctor_device = None
        default_purpose = "Protected patient identity review"

        if user.is_staff or user.is_superuser:
            role = "admin"
            default_purpose = "Administrative HealthTag inspection"
        elif hasattr(user, "doctor_profile") and user.doctor_profile.is_verified:
            role = "doctor"
            doctor_obj = user.doctor_profile
            default_purpose = "Emergency clinical assessment"
            device_id = (
                request.META.get("HTTP_X_DEVICE_ID")
                or request.headers.get("X-Device-Id")
                if hasattr(request, "headers")
                else request.META.get("HTTP_X_DEVICE_ID")
            )
            if device_id:
                doctor_device = DoctorDevice.objects.filter(
                    doctor=doctor_obj,
                    device_id=device_id,
                ).first()
                if doctor_device:
                    doctor_device.last_used_at = timezone.now()
                    doctor_device.save(update_fields=["last_used_at"])
        elif hasattr(user, "receptionist_profile") and user.receptionist_profile.is_verified:
            role = "receptionist"
            default_purpose = "Hospital admission & billing verification"
        elif hasattr(user, "claims_officer_profile") and user.claims_officer_profile.is_verified:
            role = "claims_officer"
            default_purpose = "Insurance claim adjudication review"
        elif hasattr(user, "patient_profile") and patient.user == user:
            role = "patient"
            default_purpose = "Patient self-profile verification"
        else:
            raise PermissionDenied("Your account is not verified for this resource.")

        raw_purpose = (request.query_params.get("purpose") or "").strip()
        purpose = raw_purpose[:120] if raw_purpose else default_purpose

        raw_lat = request.query_params.get("lat") or request.META.get("HTTP_X_LATITUDE")
        raw_lng = request.query_params.get("lng") or request.META.get("HTTP_X_LONGITUDE")
        doc_lat = None
        doc_lng = None
        if raw_lat and raw_lng:
            try:
                doc_lat = float(raw_lat)
                doc_lng = float(raw_lng)
            except (ValueError, TypeError):
                pass

        # Record audit entry BEFORE serializing patient name/details
        log = AccessLog.objects.create(
            doctor=doctor_obj,
            user=user,
            patient=patient,
            device=doctor_device,
            role=role,
            purpose=purpose,
            ip_address=_get_client_ip(request),
            latitude=doc_lat,
            longitude=doc_lng,
        )
        logger.info(
            "Protected profile viewed: user pk=%s role=%s patient pk=%s",
            user.pk,
            role,
            patient.pk,
        )

        if role == "doctor":
            if patient.access_pin:
                client_pin = (
                    request.META.get("HTTP_X_PATIENT_PIN")
                    or request.query_params.get("pin")
                    or ""
                ).strip()
                if client_pin != patient.access_pin:
                    return Response(
                        {
                            "pin_required": True,
                            "detail": "Patient medical record is protected by an access PIN. Please ask the patient for their PIN or use Break-Glass emergency override.",
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )

            # Doctor access successfully authorized: record clinic location and check episode alert
            record_doctor_location_and_alert(
                patient=patient,
                doctor_obj=doctor_obj,
                lat=doc_lat,
                lng=doc_lng,
                ip=_get_client_ip(request),
            )

            data = dict(DoctorPatientSerializer(patient).data)
            data["role"] = "doctor"
            data["identity_confirmed"] = log.identity_confirmed
            data["session_duration_seconds"] = 1800
        elif role == "receptionist":
            data = dict(ReceptionistProtectedProfileSerializer(patient).data)
        elif role == "claims_officer":
            data = dict(
                ClaimsOfficerProtectedProfileSerializer(
                    patient,
                    context={"claims_officer": user.claims_officer_profile},
                ).data
            )
        else:
            data = dict(
                PatientProtectedProfileSerializer(
                    patient,
                    context={"viewer_role": role},
                ).data
            )

        data["access_log_id"] = log.pk
        resp = Response(data, status=status.HTTP_200_OK)
        resp["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp["Pragma"] = "no-cache"
        return resp


# ── Token regeneration ────────────────────────────────────────────────────────

class RegenTokenView(APIView):
    """
    POST /api/patient/regen-token/

    Replaces the patient's tag_token with a new cryptographically random one.
    The old token is immediately invalid.
    Returns the new token so the patient can program a new NFC tag.

    Security: POST (not GET) to prevent CSRF via link; IsPatientOwner ensures
    only the owning patient can regenerate.
    """

    permission_classes = [IsPatientOwner]

    def post(self, request):
        try:
            patient = request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        self.check_object_permissions(request, patient)

        new_token = patient.regenerate_token()
        logger.info("Patient pk=%s regenerated NFC tag token.", patient.pk)
        return Response(
            {
                "tag_token": new_token,
                "detail": (
                    "Token regenerated. Programme your new NFC tag with: "
                    f"https://<your-domain>/t/{new_token}"
                ),
            }
        )


class PatientReportLostView(APIView):
    """
    POST /api/patient/report-lost/

    Explicitly reports the physical NFC tag or bracelet as lost or compromised.
    Immediately invalidates the old tag_token and issues a new cryptographically
    secure random token. Anyone tapping the old physical tag will immediately
    receive a 404 Not Found error.

    Returns the new token and new tag URL.
    """

    permission_classes = [IsPatientOwner]

    def post(self, request):
        try:
            patient = request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        self.check_object_permissions(request, patient)

        old_token = patient.tag_token
        new_token = patient.regenerate_token()
        logger.warning(
            "PATIENT LOST TAG REPORTED: Patient pk=%s reported NFC tag lost. "
            "Old token %s invalidated; new token %s issued.",
            patient.pk,
            old_token[:8] + "...",
            new_token[:8] + "...",
        )
        frontend_base = (
            request.headers.get("Origin")
            or getattr(settings, "FRONTEND_URL", "http://localhost:5173")
        )
        new_url = f"{frontend_base.rstrip('/')}/t/{new_token}"
        return Response(
            {
                "status": "deactivated",
                "tag_token": new_token,
                "tag_url": new_url,
                "detail": (
                    "Your lost NFC tag has been immediately deactivated. "
                    "Anyone attempting to scan the old tag will receive an error. "
                    f"Your new secure URL is {new_url}"
                ),
            },
            status=status.HTTP_200_OK,
        )


# ── Emergency contacts ────────────────────────────────────────────────────────

class EmergencyContactListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/patient/contacts/   – list own contacts
    POST /api/patient/contacts/   – add a contact
    """

    serializer_class = EmergencyContactSerializer
    permission_classes = [IsPatientOwner]

    def get_queryset(self):
        try:
            return self.request.user.patient_profile.emergency_contacts.all()
        except Patient.DoesNotExist:
            return EmergencyContact.objects.none()

    def perform_create(self, serializer):
        try:
            patient = self.request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        serializer.save(patient=patient)


class EmergencyContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET/PATCH/DELETE /api/patient/contacts/<pk>/
    """

    serializer_class = EmergencyContactSerializer
    permission_classes = [IsPatientOwner]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        try:
            return self.request.user.patient_profile.emergency_contacts.all()
        except Patient.DoesNotExist:
            return EmergencyContact.objects.none()

    def get_object(self):
        obj = get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
        self.check_object_permissions(self.request, obj)
        return obj


# ── Medical records (patient-owned) ──────────────────────────────────────────

class MedicalRecordListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/patient/records/   – list own records (newest first)
    POST /api/patient/records/   – create a new record snapshot
    """

    permission_classes = [IsPatientOwner]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return MedicalRecordWriteSerializer
        return MedicalRecordSerializer

    def get_queryset(self):
        try:
            return self.request.user.patient_profile.medical_records.all()
        except Patient.DoesNotExist:
            return MedicalRecord.objects.none()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        try:
            ctx["patient"] = self.request.user.patient_profile
        except Patient.DoesNotExist:
            pass
        return ctx

    def perform_create(self, serializer):
        try:
            patient = self.request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        # Patient is passed via context, not from client payload.
        serializer.save()


class MedicalRecordDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET/PATCH/DELETE /api/patient/records/<pk>/
    """

    permission_classes = [IsPatientOwner]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return MedicalRecordWriteSerializer
        return MedicalRecordSerializer

    def get_queryset(self):
        try:
            return self.request.user.patient_profile.medical_records.all()
        except Patient.DoesNotExist:
            return MedicalRecord.objects.none()

    def get_object(self):
        obj = get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
        self.check_object_permissions(self.request, obj)
        return obj


# ── Access log (patient reads who accessed their record) ─────────────────────

class AccessLogView(generics.ListAPIView):
    """
    GET /api/patient/access-log/

    Patient can see who accessed their record and when.
    Doctors cannot see other doctors' access logs.
    """

    serializer_class = AccessLogSerializer
    permission_classes = [IsPatientOwner]

    def get_queryset(self):
        try:
            patient = self.request.user.patient_profile
        except Patient.DoesNotExist:
            return AccessLog.objects.none()
        # check_object_permissions for list view — owner check via patient
        self.check_object_permissions(self.request, patient)
        return patient.access_logs.select_related("doctor__user", "user", "device").all()


class PatientAISummaryView(APIView):
    """
    GET /api/patient/ai-summary/

    Returns an automated AI clinical synthesis and health risk summary for
    the authenticated patient.
    """
    permission_classes = [IsPatientOwner]

    def get(self, request):
        try:
            patient = request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")

        summary_data = generate_ai_clinical_summary(patient)
        return Response(summary_data)


class PatientScanAlertListView(generics.ListAPIView):
    """
    GET /api/patient/scan-alerts/

    Returns the audit list of emergency scan alerts dispatched when the patient's
    NFC tag or public emergency page was accessed.
    """
    serializer_class = ScanAlertSerializer
    permission_classes = [IsPatientOwner]

    def get_queryset(self):
        try:
            patient = self.request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")
        return patient.scan_alerts.all()


# ── Patient Uploaded Medical Documents & AI Scanner ─────────────────────────

class PatientDocumentListCreateView(APIView):
    """
    GET  /api/patient/documents/  - List all uploaded documents for authenticated patient.
    POST /api/patient/documents/  - Upload medical document (PDF, PNG, JPG, etc.),
                                    extract clinical text, run AI disease recognition,
                                    and return synthesized report summary.
    """
    permission_classes = [IsPatientOwner]

    def get(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        docs = patient.uploaded_documents.all()
        serializer = PatientDocumentSerializer(docs, many=True, context={"request": request})
        return Response(serializer.data)

    def post(self, request):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response({"detail": "No file uploaded. Please select a medical report file."}, status=status.HTTP_400_BAD_REQUEST)

        # 10 MB limit
        MAX_SIZE = 10 * 1024 * 1024
        if uploaded_file.size > MAX_SIZE:
            return Response({"detail": f"File exceeds maximum allowed limit of 10 MB (size: {uploaded_file.size / (1024*1024):.2f} MB)."}, status=status.HTTP_400_BAD_REQUEST)

        # Allowed extensions
        allowed_extensions = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".txt", ".doc", ".docx"}
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in allowed_extensions:
            return Response({"detail": f"Unsupported file type '{ext}'. Supported formats: PDF, JPG, PNG, WEBP, TXT."}, status=status.HTTP_400_BAD_REQUEST)

        title = request.data.get("title", "").strip() or os.path.splitext(uploaded_file.name)[0]
        content_type = uploaded_file.content_type or "application/octet-stream"

        doc = PatientDocument.objects.create(
            patient=patient,
            title=title,
            file=uploaded_file,
            file_type=content_type,
            file_size=uploaded_file.size,
        )

        # Run AI Text Extraction & Disease Recognition
        try:
            extracted_text = extract_text_from_file(doc.file.path, content_type)
            analysis = analyze_medical_document_text(extracted_text, title=title)
            doc.extracted_text = analysis["extracted_text"]
            doc.ai_summary = analysis["ai_summary"]
            doc.highlighted_diseases = analysis["highlighted_diseases"]
            doc.detected_medications = analysis["detected_medications"]
            doc.detected_allergies = analysis["detected_allergies"]
            doc.triage_level = analysis["triage_level"]
            doc.save()
        except Exception as e:
            logger.error("AI Document analysis failed: %s", e)
            doc.ai_summary = f"Report uploaded successfully. Manual clinical review recommended. Error parsing text: {e}"
            doc.save()

        serializer = PatientDocumentSerializer(doc, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class PatientDocumentDetailView(APIView):
    """
    DELETE /api/patient/documents/<int:pk>/  - Patient deletes an uploaded document.
    """
    permission_classes = [IsPatientOwner]

    def delete(self, request, pk: int):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        doc = get_object_or_404(PatientDocument, pk=pk, patient=patient)
        if doc.file:
            try:
                doc.file.delete(save=False)
            except Exception:
                pass
        doc.delete()
        return Response({"detail": "Document deleted successfully."}, status=status.HTTP_200_OK)


class PatientDocumentDownloadView(APIView):
    """
    GET /api/patient/documents/<int:pk>/download/ - Secure streaming of document to owning patient.
    """
    permission_classes = [IsPatientOwner]

    def get(self, request, pk: int):
        try:
            patient = request.user.patient_profile
        except (Patient.DoesNotExist, AttributeError):
            raise PermissionDenied("No patient profile found.")
        self.check_object_permissions(request, patient)

        doc = get_object_or_404(PatientDocument, pk=pk, patient=patient)
        if not doc.file:
            raise Http404("Document file not found.")

        try:
            file_handle = doc.file.open("rb")
            response = FileResponse(file_handle, content_type=doc.file_type or "application/octet-stream")
            response["Content-Disposition"] = f'inline; filename="{os.path.basename(doc.file.name)}"'
            return response
        except FileNotFoundError:
            raise Http404("File not found on storage disk.")


class DoctorPatientDocumentDownloadView(APIView):
    """
    GET /api/records/<tag_token>/documents/<int:pk>/download/
    Secure streaming of patient's uploaded medical document to verified doctors.
    """
    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def get(self, request, tag_token: str, pk: int):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        doc = get_object_or_404(PatientDocument, pk=pk, patient=patient)
        if not doc.file:
            raise Http404("Document file not found.")

        try:
            file_handle = doc.file.open("rb")
            response = FileResponse(file_handle, content_type=doc.file_type or "application/octet-stream")
            response["Content-Disposition"] = f'inline; filename="{os.path.basename(doc.file.name)}"'
            return response
        except FileNotFoundError:
            raise Http404("File not found on storage disk.")


# ── Doctor profile ────────────────────────────────────────────────────────────

class DoctorProfileView(generics.RetrieveAPIView):
    """
    GET /api/doctor/profile/

    Doctor reads their own profile (including is_verified status).
    Read-only — doctors cannot change is_verified via the API.
    """

    serializer_class = DoctorSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        try:
            return self.request.user.doctor_profile
        except Doctor.DoesNotExist:
            raise PermissionDenied("No doctor profile found for this user.")


# ── Phase 7: Receptionist Workflow Views ──────────────────────────────────────

class ReceptionistPatientSearchView(APIView):
    """
    GET /api/receptionist/patients/
    Query parameters:
      ?q=<term>       – Search by patient name, phone, or blood group
      ?token=<token>  – Lookup directly by NFC tag token
    """
    permission_classes = [IsReceptionist]

    def get(self, request):
        token = request.query_params.get("token", "").strip()
        q = request.query_params.get("q", "").strip()

        if token:
            patients = Patient.objects.filter(Q(tag_token=token) | Q(nfc_id__iexact=token))
        elif q:
            patients = Patient.objects.filter(
                Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
                | Q(user__username__icontains=q)
                | Q(phone__icontains=q)
                | Q(blood_group__iexact=q)
                | Q(tag_token=q)
                | Q(nfc_id__iexact=q)
            )
        else:
            patients = Patient.objects.all()[:25]

        data = []
        for p in patients:
            active_policies = PatientPolicy.objects.filter(patient=p, is_active=True)
            data.append({
                "id": p.id,
                "first_name": p.user.first_name,
                "last_name": p.user.last_name,
                "username": p.user.username,
                "phone": p.phone,
                "city": p.city,
                "blood_group": p.blood_group,
                "dob": p.dob,
                "gender": p.gender,
                "nfc_id": p.nfc_id,
                "tag_token": p.tag_token,
                "policies": PatientPolicySerializer(active_policies, many=True).data,
            })
        return Response(data)


class ReceptionistDoctorListView(APIView):
    """
    GET /api/receptionist/doctors/
    Lists verified hospital doctors available for admission assignment.
    """
    permission_classes = [IsReceptionist]

    def get(self, request):
        doctors = Doctor.objects.filter(is_verified=True).select_related("user")
        data = [
            {
                "id": d.id,
                "name": f"Dr. {d.user.get_full_name() or d.user.username}",
                "license_no": d.license_no,
            }
            for d in doctors
        ]
        return Response(data)


class ReceptionistAdmissionListCreateView(APIView):
    """
    GET  /api/receptionist/admissions/ – List admissions (filter by ?status=...)
    POST /api/receptionist/admissions/ – Admit patient and auto-create draft bill
    """
    permission_classes = [IsReceptionist]

    def get(self, request):
        status_filter = request.query_params.get("status")
        qs = Admission.objects.select_related("patient", "patient__user", "doctor", "doctor__user", "bill")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        serializer = AdmissionSerializer(qs, many=True)
        return Response(serializer.data)

    def post(self, request):
        patient_id = request.data.get("patient_id")
        doctor_id = request.data.get("doctor_id")
        diagnosis = request.data.get("diagnosis", "").strip()
        treatment = request.data.get("treatment", "").strip()

        if not patient_id:
            raise ValidationError({"patient_id": "Patient ID is required."})
        if not diagnosis:
            raise ValidationError({"diagnosis": "Admission diagnosis is required."})

        patient = get_object_or_404(Patient, pk=patient_id)
        doctor = None
        if doctor_id:
            doctor = get_object_or_404(Doctor, pk=doctor_id)

        with transaction.atomic():
            admission = Admission.objects.create(
                patient=patient,
                doctor=doctor,
                diagnosis=diagnosis,
                treatment=treatment,
                status="ADMITTED",
            )
            Bill.objects.create(admission=admission, status="DRAFT")

        return Response(AdmissionSerializer(admission).data, status=status.HTTP_201_CREATED)


class ReceptionistAdmissionDetailView(APIView):
    """
    GET /api/receptionist/admissions/<int:pk>/
    """
    permission_classes = [IsReceptionist]

    def get(self, request, pk):
        admission = get_object_or_404(
            Admission.objects.select_related("patient", "patient__user", "doctor", "doctor__user", "bill"),
            pk=pk,
        )
        return Response(AdmissionSerializer(admission).data)


class ReceptionistAdmissionDischargeView(APIView):
    """
    POST /api/receptionist/admissions/<int:pk>/discharge/
    Marks admission as DISCHARGED and sets discharge timestamp.
    """
    permission_classes = [IsReceptionist]

    def post(self, request, pk):
        admission = get_object_or_404(Admission, pk=pk)
        if admission.status == "DISCHARGED":
            return Response({"detail": "Admission is already discharged."}, status=status.HTTP_400_BAD_REQUEST)

        admission.status = "DISCHARGED"
        admission.discharge_date = timezone.now()
        admission.save(update_fields=["status", "discharge_date"])
        return Response(AdmissionSerializer(admission).data)


class ReceptionistBillItemCreateView(APIView):
    """
    POST /api/receptionist/bills/<int:bill_id>/items/
    Add itemized charge to admission bill and automatically recalculate ledger totals.
    """
    permission_classes = [IsReceptionist]

    def post(self, request, bill_id):
        bill = get_object_or_404(Bill, pk=bill_id)
        description = request.data.get("description", "").strip()
        category = request.data.get("category", "OTHER").upper()
        amount_raw = request.data.get("amount")
        is_covered = bool(request.data.get("is_covered", True))

        if not description:
            raise ValidationError({"description": "Description is required."})

        valid_categories = dict(BillItem.CATEGORY_CHOICES).keys()
        if category not in valid_categories:
            raise ValidationError({"category": f"Category must be one of {list(valid_categories)}."})

        try:
            amount = Decimal(str(amount_raw))
            if amount <= Decimal("0.00"):
                raise ValueError()
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError({"amount": "Amount must be a valid positive decimal number."})

        with transaction.atomic():
            BillItem.objects.create(
                bill=bill,
                description=description,
                category=category,
                amount=amount,
                is_covered=is_covered,
            )
            bill.recalculate_totals()

        return Response(BillSerializer(bill).data, status=status.HTTP_201_CREATED)


class ReceptionistBillItemDeleteView(APIView):
    """
    DELETE /api/receptionist/bills/<int:bill_id>/items/<int:item_id>/
    Removes itemized charge from bill and recalculates totals.
    """
    permission_classes = [IsReceptionist]

    def delete(self, request, bill_id, item_id):
        bill = get_object_or_404(Bill, pk=bill_id)
        item = get_object_or_404(BillItem, pk=item_id, bill=bill)

        with transaction.atomic():
            item.delete()
            bill.recalculate_totals()

        return Response(BillSerializer(bill).data, status=status.HTTP_200_OK)


class ReceptionistBillFinalizeView(APIView):
    """
    POST /api/receptionist/bills/<int:bill_id>/finalize/
    Locks bill into FINALIZED status.
    """
    permission_classes = [IsReceptionist]

    def post(self, request, bill_id):
        bill = get_object_or_404(Bill, pk=bill_id)
        bill.status = "FINALIZED"
        bill.save(update_fields=["status"])
        return Response(BillSerializer(bill).data)


class ReceptionistPreAuthSubmitView(APIView):
    """
    POST /api/receptionist/admissions/<int:admission_id>/pre-auth/
    Submits an insurance pre-authorization request for an admission.
    """
    permission_classes = [IsReceptionist]

    def post(self, request, admission_id):
        admission = get_object_or_404(Admission, pk=admission_id)
        bill = getattr(admission, "bill", None)
        if not bill:
            raise ValidationError({"detail": "No billing ledger found for this admission."})

        if hasattr(bill, "claim"):
            raise ValidationError({"detail": "A claim or pre-authorization is already linked to this bill."})

        policy_id = request.data.get("policy_id")
        claimed_amount_raw = request.data.get("claimed_amount", bill.total_amount)

        if not policy_id:
            raise ValidationError({"policy_id": "Patient insurance policy must be selected."})

        policy = get_object_or_404(PatientPolicy, pk=policy_id, patient=admission.patient)
        if not policy.is_active:
            raise ValidationError({"policy_id": "The selected insurance policy is expired or inactive."})

        try:
            claimed_amount = Decimal(str(claimed_amount_raw))
            if claimed_amount <= Decimal("0.00"):
                raise ValueError()
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError({"claimed_amount": "Claimed amount must be a valid positive number."})

        ref_number = f"CLM-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        with transaction.atomic():
            claim = Claim.objects.create(
                bill=bill,
                insurance_company=policy.plan.company,
                policy=policy,
                claimed_amount=claimed_amount,
                status="SUBMITTED",
                claim_reference_number=ref_number,
            )

        return Response(ClaimSerializer(claim).data, status=status.HTTP_201_CREATED)


class ReceptionistInsurancePlanListView(APIView):
    """GET /api/receptionist/insurance-plans/ — List available insurance plans to link to a patient."""
    permission_classes = [IsReceptionist]

    def get(self, request):
        plans = InsurancePlan.objects.select_related("company").order_by("company__name", "name")
        data = [
            {
                "id": p.pk,
                "name": p.name,
                "company_name": p.company.name,
                "company_code": p.company.code,
                "max_coverage_limit": str(p.max_coverage_limit),
                "coverage_percentage": str(p.coverage_percentage),
            }
            for p in plans
        ]
        return Response(data, status=status.HTTP_200_OK)


class ReceptionistPatientPolicyCreateView(APIView):
    """POST /api/receptionist/patients/<int:patient_id>/policies/ — Attach an active insurance policy to a patient."""
    permission_classes = [IsReceptionist]

    def post(self, request, patient_id: int):
        patient = get_object_or_404(Patient, pk=patient_id)
        plan_id = request.data.get("plan_id")
        policy_number = (request.data.get("policy_number") or "").strip()[:100]
        if not plan_id:
            raise ValidationError({"plan_id": "Insurance plan is required."})
        if not policy_number:
            policy_number = f"POL-{patient.nfc_id or patient.pk}-{uuid.uuid4().hex[:5].upper()}"
        plan = get_object_or_404(InsurancePlan.objects.select_related("company"), pk=plan_id)

        today = timezone.localdate()
        policy, _ = PatientPolicy.objects.update_or_create(
            policy_number=policy_number,
            defaults={
                "patient": patient,
                "plan": plan,
                "valid_from": today,
                "valid_to": today.replace(year=today.year + 1),
                "is_active": True,
            },
        )
        return Response(PatientPolicySerializer(policy).data, status=status.HTTP_201_CREATED)


# ── Phase 8: Insurance Claims Adjudication Views ──────────────────────────────

class ClaimsOfficerClaimListView(APIView):
    """
    GET /api/claims/
    Lists claims belonging exclusively to the authenticated officer's insurance company.
    Strict Multi-Tenancy: claims from other insurance carriers are completely hidden.
    """
    permission_classes = [IsClaimsOfficer]

    def get(self, request):
        officer = request.user.claims_officer_profile
        qs = Claim.objects.filter(insurance_company=officer.company).select_related(
            "bill", "bill__admission", "bill__admission__patient", "bill__admission__doctor", "policy", "policy__plan"
        )
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())

        serializer = ClaimsOfficerClaimSerializer(qs, many=True)
        return Response(serializer.data)


class ClaimsOfficerClaimDetailView(APIView):
    """
    GET /api/claims/<int:pk>/
    View claim details, clinical diagnosis, treatment protocol, and itemized bill.
    Guarantees Data Minimization: Full MedicalRecord history is never returned.
    """
    permission_classes = [IsClaimsOfficer]

    def get(self, request, pk):
        claim = get_object_or_404(
            Claim.objects.select_related(
                "bill", "bill__admission", "bill__admission__patient", "bill__admission__doctor", "policy", "policy__plan"
            ),
            pk=pk,
        )
        self.check_object_permissions(request, claim)
        serializer = ClaimsOfficerClaimSerializer(claim)
        return Response(serializer.data)


class ClaimsOfficerCalculatePayoutView(APIView):
    """
    POST /api/claims/<int:pk>/calculate/
    Dry-run automated adjudication engine:
    Calculates eligible coverage, applies room/ICU sub-limits, computes co-pay,
    and returns exact settlement amount according to the policy plan.
    """
    permission_classes = [IsClaimsOfficer]

    def post(self, request, pk):
        claim = get_object_or_404(Claim, pk=pk)
        self.check_object_permissions(request, claim)
        breakdown = claim.calculate_payout()
        return Response(breakdown, status=status.HTTP_200_OK)


class ClaimsOfficerAdjudicateView(APIView):
    """
    POST /api/claims/<int:pk>/adjudicate/
    Adjudicate or settle claim:
    Payload:
      {
        "action": "APPROVE" | "REJECT" | "SETTLE",
        "officer_notes": "...",
        "auto_calculate": true
      }
    """
    permission_classes = [IsClaimsOfficer]

    def post(self, request, pk):
        claim = get_object_or_404(Claim, pk=pk)
        self.check_object_permissions(request, claim)

        action = request.data.get("action", "").upper()
        officer_notes = request.data.get("officer_notes", "").strip()
        auto_calculate = bool(request.data.get("auto_calculate", True))

        if action not in ["APPROVE", "REJECT", "SETTLE"]:
            raise ValidationError({"action": "Action must be APPROVE, REJECT, or SETTLE."})

        with transaction.atomic():
            if action == "APPROVE":
                if auto_calculate:
                    payout = claim.calculate_payout()
                    claim.eligible_amount = payout["eligible_amount"]
                    claim.co_pay_amount = payout["co_pay_amount"]
                    claim.settlement_amount = payout["settlement_amount"]
                else:
                    claim.eligible_amount = Decimal(str(request.data.get("eligible_amount", claim.eligible_amount)))
                    claim.co_pay_amount = Decimal(str(request.data.get("co_pay_amount", claim.co_pay_amount)))
                    claim.settlement_amount = Decimal(str(request.data.get("settlement_amount", claim.settlement_amount)))
                claim.status = "APPROVED"

            elif action == "REJECT":
                claim.status = "REJECTED"
                claim.eligible_amount = Decimal("0.00")
                claim.settlement_amount = Decimal("0.00")

            elif action == "SETTLE":
                if claim.status not in ["APPROVED", "SUBMITTED", "UNDER_REVIEW"]:
                    raise ValidationError({"detail": f"Cannot settle claim in status '{claim.status}'."})
                if claim.settlement_amount <= Decimal("0.00") and auto_calculate:
                    payout = claim.calculate_payout()
                    claim.eligible_amount = payout["eligible_amount"]
                    claim.co_pay_amount = payout["co_pay_amount"]
                    claim.settlement_amount = payout["settlement_amount"]
                claim.status = "SETTLED"

            if officer_notes:
                claim.officer_notes = officer_notes

            claim.save()

        return Response(ClaimsOfficerClaimSerializer(claim).data, status=status.HTTP_200_OK)


# ── Phase 9: Patient In-Patient Bills & Insurance Settlement Views ────────────

class PatientAdmissionListView(APIView):
    """
    GET /api/patient/admissions/
    Lists all hospital admissions, itemized bills, and insurance claim settlements
    belonging exclusively to the authenticated patient.
    """
    permission_classes = [IsPatientOwner]

    def get(self, request):
        try:
            patient = request.user.patient_profile
        except Patient.DoesNotExist:
            raise PermissionDenied("No patient profile found for this user.")

        admissions = Admission.objects.filter(patient=patient).select_related(
            "doctor", "doctor__user", "bill", "bill__claim__insurance_company", "bill__claim__policy"
        ).prefetch_related("bill__items")

        serializer = PatientAdmissionSerializer(admissions, many=True)
        return Response(serializer.data)


class PatientAdmissionDetailView(APIView):
    """
    GET /api/patient/admissions/<int:pk>/
    View a specific admission episode, itemized charges, and insurance adjudication.
    """
    permission_classes = [IsPatientOwner]

    def get(self, request, pk):
        admission = get_object_or_404(
            Admission.objects.select_related("doctor", "doctor__user", "bill", "bill__claim__insurance_company", "bill__claim__policy").prefetch_related("bill__items"),
            pk=pk,
        )
        self.check_object_permissions(request, admission)
        return Response(PatientAdmissionSerializer(admission).data)


class PatientBillPayView(APIView):
    """
    POST /api/patient/bills/<int:pk>/pay/
    Simulated payment endpoint allowing the patient to settle their remaining balance
    out-of-pocket after insurance claim payout.
    """
    permission_classes = [IsPatientOwner]

    def post(self, request, pk):
        bill = get_object_or_404(Bill, pk=pk)
        self.check_object_permissions(request, bill)

        if bill.status == "PAID":
            return Response({"detail": "This bill is already marked as paid."}, status=status.HTTP_400_BAD_REQUEST)

        bill.status = "PAID"
        bill.save(update_fields=["status"])
        return Response({
            "status": "PAID",
            "detail": f"Bill #{bill.id} successfully settled. Thank you!",
            "bill": BillSerializer(bill).data,
        }, status=status.HTTP_200_OK)


class ApiRootView(APIView):
    """
    GET /api/
    Root API directory providing metadata and route catalog for the NFC Medical ID system.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({
            "service": "NFC Medical ID + Hospital Insurance Claims & Adjudication API",
            "version": "1.0.0",
            "status": "online",
            "description": "Backend REST API powering the NFC Medical ID and Hospital Insurance workflows.",
            "endpoints": {
                "public_emergency_card": "/api/public/<tag_token>/",
                "protected_tag_profile": "/api/tags/<tag_token>/profile/",
                "authentication": {
                    "login": "/api/auth/login/",
                    "register": "/api/auth/register/",
                    "refresh": "/api/auth/refresh/",
                    "logout": "/api/auth/logout/",
                },
                "doctor_clinical_portal": {
                    "clinical_chart": "/api/records/<tag_token>/",
                    "break_glass_emergency": "/api/records/<tag_token>/break-glass/",
                    "ai_triage_summary": "/api/records/<tag_token>/ai-summary/",
                    "confirm_patient_identity": "/api/records/<tag_token>/confirm-identity/",
                    "doctor_profile": "/api/doctor/profile/",
                    "doctor_devices": "/api/doctor/devices/",
                    "doctor_allergies": "/api/doctor/patients/<tag_token>/allergies/",
                },
                "hospital_reception_desk": {
                    "patient_search": "/api/receptionist/patients/?q=<query>",
                    "doctor_list": "/api/receptionist/doctors/",
                    "admissions": "/api/receptionist/admissions/",
                    "pre_auth_dispatch": "/api/receptionist/admissions/<id>/pre-auth/",
                    "bill_items": "/api/receptionist/bills/<bill_id>/items/",
                    "finalize_bill": "/api/receptionist/bills/<bill_id>/finalize/",
                },
                "insurance_claims_adjudication": {
                    "claims_queue": "/api/claims/",
                    "claim_detail": "/api/claims/<id>/",
                    "preview_deductions_calc": "/api/claims/<id>/calculate/",
                    "adjudicate_decision": "/api/claims/<id>/adjudicate/",
                },
                "patient_self_management": {
                    "dashboard": "/api/me/dashboard/",
                    "documents_nim": "/api/me/documents/",
                    "pending_changes": "/api/me/pending-changes/",
                    "access_history": "/api/me/access-history/",
                    "profile_and_visibility": "/api/patient/profile/",
                    "emergency_contacts": "/api/patient/contacts/",
                    "medical_records": "/api/patient/records/",
                    "access_audit_log": "/api/patient/access-log/",
                    "regenerate_nfc_token": "/api/patient/regen-token/",
                    "report_lost_nfc": "/api/patient/report-lost/",
                    "scan_alerts": "/api/patient/scan-alerts/",
                    "in_patient_admissions": "/api/patient/admissions/",
                    "settle_patient_balance": "/api/patient/bills/<bill_id>/pay/",
                },
            },
        })


# ── Patient Dashboard & NIM Document Verification Views ──────────────────────

def _get_authenticated_patient(request) -> Patient:
    """Resolve Patient strictly from request.user (never from URL ID)."""
    try:
        patient = request.user.patient_profile
    except (Patient.DoesNotExist, AttributeError):
        raise PermissionDenied("Patient account required.")
    return patient


def _build_dashboard_payload(patient: Patient) -> dict:
    confirmed_allergies = patient.structured_allergies.filter(status=Allergy.STATUS_CONFIRMED).select_related("document")
    pending_changes = patient.pending_changes.filter(status=PendingChange.STATUS_PENDING).select_related("document")
    visits = patient.clinical_visits.select_related("doctor__user").prefetch_related("prescriptions").all()
    documents = patient.uploaded_documents.all()
    logs = patient.access_logs.all()[:50]

    return {
        "name": patient.full_name,
        "nim": NIMDocumentService().status_info(),
        "basic_health": {
            "blood_group": {
                "value": patient.blood_group,
                "verification_status": patient.blood_group_verification_status,
                "verified_at": patient.blood_group_verified_at,
                "proof_detected": patient.blood_group_proof_detected,
                "proof_note": patient.blood_group_proof_note,
            },
            "height_cm": {
                "value": float(patient.height_cm) if patient.height_cm is not None else None,
                "verification_status": patient.height_verification_status,
                "verified_at": patient.height_verified_at,
            },
            "weight_kg": {
                "value": float(patient.weight_kg) if patient.weight_kg is not None else None,
                "verification_status": patient.weight_verification_status,
                "verified_at": patient.weight_verified_at,
            },
        },
        "clinical_visits": ClinicalVisitSerializer(visits, many=True).data,
        "healthtag": {
            "nfc_id": patient.nfc_id,
            "tag_token": patient.tag_token,
            "status": "active" if patient.is_tag_active else "revoked",
            "is_tag_active": patient.is_tag_active,
            "tag_linked_at": patient.tag_linked_at,
        },
        "allergies": AllergySerializer(confirmed_allergies, many=True).data,
        "pending_changes": PendingChangeSerializer(pending_changes, many=True).data,
        "documents": PatientDocumentSerializer(documents, many=True, context={"me_download": True}).data,
        "access_history": PatientAccessHistorySerializer(logs, many=True).data,
    }


def _validate_document_upload(uploaded_file) -> tuple[str, str]:
    """Enforce PDF/JPG/PNG only, <= 5 MB, matching content type and magic bytes."""
    max_bytes = 5 * 1024 * 1024
    if uploaded_file.size > max_bytes:
        raise ValidationError({"detail": "File exceeds maximum allowed limit of 5 MB."})

    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    allowed_exts = {".pdf", ".jpg", ".jpeg", ".png"}
    if ext not in allowed_exts:
        raise ValidationError({"detail": "Unsupported file type. Only PDF, JPG, and PNG files are allowed."})

    content_type = (uploaded_file.content_type or "").lower()
    allowed_mimes = {
        ".pdf": {"application/pdf"},
        ".jpg": {"image/jpeg", "image/jpg"},
        ".jpeg": {"image/jpeg", "image/jpg"},
        ".png": {"image/png"},
    }
    if content_type and content_type not in allowed_mimes[ext]:
        raise ValidationError({"detail": f"Content type '{content_type}' does not match '{ext}'."})

    head = uploaded_file.read(16)
    uploaded_file.seek(0)
    if ext == ".pdf" and not head.startswith(b"%PDF"):
        raise ValidationError({"detail": "Invalid PDF file header."})
    if ext in {".jpg", ".jpeg"} and not head.startswith(b"\xff\xd8\xff"):
        raise ValidationError({"detail": "Invalid JPEG file header."})
    if ext == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValidationError({"detail": "Invalid PNG file header."})

    normalized_mime = "application/pdf" if ext == ".pdf" else ("image/png" if ext == ".png" else "image/jpeg")
    return ext, normalized_mime


class PatientDashboardView(APIView):
    """
    GET   /api/me/dashboard/ - Authenticated patient's 5-section dashboard (own data only)
    PATCH /api/me/dashboard/ - Update self-reported blood_group, height_cm, weight_kg
    """

    permission_classes = [IsPatientOwner]

    def get(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)
        AccessLog.objects.create(
            user=request.user,
            patient=patient,
            role="patient",
            purpose="Patient dashboard view",
            ip_address=_get_client_ip(request),
        )
        return Response(_build_dashboard_payload(patient))

    def patch(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)
        serializer = PatientSelfSerializer(
            patient,
            data={
                k: request.data[k]
                for k in ("blood_group", "height_cm", "weight_kg")
                if k in request.data
            },
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        AccessLog.objects.create(
            user=request.user,
            patient=patient,
            role="patient",
            purpose="Updated self-reported health details",
            ip_address=_get_client_ip(request),
        )
        return Response(_build_dashboard_payload(patient))


class MeDocumentListCreateView(APIView):
    """
    GET  /api/me/documents/ - List logged-in patient's uploaded documents
    POST /api/me/documents/ - Upload PDF/JPG/PNG (<=5MB), run NIM extraction & verification rules
    """

    permission_classes = [IsPatientOwner]

    def get(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)
        docs = patient.uploaded_documents.all()
        return Response(PatientDocumentSerializer(docs, many=True, context={"me_download": True}).data)

    def post(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)

        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response({"detail": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)

        _, normalized_mime = _validate_document_upload(uploaded_file)
        title = (request.data.get("title") or "").strip() or os.path.splitext(uploaded_file.name)[0]
        doc_type = (request.data.get("doc_type") or "lab_report").strip()[:64] or "lab_report"

        doc = PatientDocument.objects.create(
            patient=patient,
            title=title[:255],
            doc_type=doc_type,
            file=uploaded_file,
            file_type=normalized_mime,
            file_size=uploaded_file.size,
            verification_status="needs review",
        )

        created_pending: list[PendingChange] = []
        now = timezone.now()
        nim_service = NIMDocumentService()

        try:
            extracted = nim_service.extract_document_data(
                doc.file.path,
                mime_type=normalized_mime,
                doc_type=doc_type,
            )
        except NIMExtractionError as exc:
            doc.verification_status = "needs review"
            doc.save(update_fields=["verification_status"])
            if doc_type == "blood_group_report" and nim_service.is_configured:
                patient.blood_group_verification_status = "needs review"
                patient.blood_group_verified = False
                patient.blood_group_verified_at = None
                patient.blood_group_proof_note = "Needs review: Document extraction failed or unavailable."
                patient.save(
                    update_fields=[
                        "blood_group_verification_status",
                        "blood_group_verified",
                        "blood_group_verified_at",
                        "blood_group_proof_note",
                    ]
                )
            AccessLog.objects.create(
                user=request.user,
                patient=patient,
                role="patient",
                purpose="Document uploaded (NIM extraction needs review)",
                ip_address=_get_client_ip(request),
            )
            nim_msg = (
                "NVIDIA NIM API key is not configured yet (add NIM_API_KEY to backend/.env). Marked as needs review."
                if not nim_service.is_configured
                else f"NVIDIA NIM scan failed ({exc}). Document marked as needs review."
            )
            return Response(
                {
                    "document": PatientDocumentSerializer(doc, context={"me_download": True}).data,
                    "pending_changes": [],
                    "basic_health": _build_dashboard_payload(patient)["basic_health"],
                    "nim_configured": nim_service.is_configured,
                    "nim_status": "not_configured" if not nim_service.is_configured else "error",
                    "nim_message": nim_msg,
                },
                status=status.HTTP_201_CREATED,
            )

        doc.extraction_json = extracted
        readable_ok = bool(extracted.get("readable"))
        identity_ok = readable_ok and verify_document_identity(extracted, patient)
        if not identity_ok:
            if not readable_ok:
                reason_msg = "NVIDIA NIM marked document as needs review (document unreadable)."
                proof_note = "Needs review: Document unreadable."
            else:
                found_bg = extracted.get("blood_group") or "n/a"
                found_name = extracted.get("patient_name") or "n/a"
                reason_msg = (
                    f"NVIDIA NIM scanned document (Blood Group: {found_bg}, Patient Name on doc: {found_name}), "
                    "but name/ID does not match your profile — marked as needs review."
                )
                proof_note = f"Needs review: Document name/ID ({found_name}) does not match profile."
            doc.verification_status = "needs review"
            doc.save(update_fields=["extraction_json", "verification_status"])
            if doc_type == "blood_group_report":
                patient.blood_group_verification_status = "needs review"
                patient.blood_group_verified = False
                patient.blood_group_verified_at = None
                patient.blood_group_proof_note = proof_note[:255]
                patient.save(
                    update_fields=[
                        "blood_group_verification_status",
                        "blood_group_verified",
                        "blood_group_verified_at",
                        "blood_group_proof_note",
                    ]
                )
            AccessLog.objects.create(
                user=request.user,
                patient=patient,
                role="patient",
                purpose="Document uploaded (marked needs review)",
                ip_address=_get_client_ip(request),
            )
            return Response(
                {
                    "document": PatientDocumentSerializer(doc, context={"me_download": True}).data,
                    "pending_changes": [],
                    "basic_health": _build_dashboard_payload(patient)["basic_health"],
                    "nim_configured": nim_service.is_configured,
                    "nim_status": "needs review",
                    "nim_message": reason_msg,
                },
                status=status.HTTP_201_CREATED,
            )

        with transaction.atomic():
            doc.verification_status = "document-verified"
            doc.verified_at = now

            extracted_bg = extracted.get("blood_group")
            if extracted_bg:
                if patient.blood_group == extracted_bg:
                    patient.blood_group_verification_status = "document-verified"
                    patient.blood_group_verified = True
                    patient.blood_group_verified_at = now
                    patient.blood_group_proof = doc.file
                    patient.blood_group_proof_detected = extracted_bg
                    patient.blood_group_proof_note = (
                        f"Document-verified: Report confirms {extracted_bg}, matching your saved blood group."
                    )
                else:
                    patient.blood_group_verification_status = "needs review"
                    patient.blood_group_verified = False
                    patient.blood_group_verified_at = None
                    patient.blood_group_proof_detected = extracted_bg
                    patient.blood_group_proof_note = (
                        f"Needs review: Document extracted {extracted_bg} vs saved {patient.blood_group}."
                    )
                    doc.verification_status = "needs review"
                    created_pending.append(
                        PendingChange.objects.create(
                            patient=patient,
                            field="blood_group",
                            old_value=patient.blood_group,
                            new_value=extracted_bg,
                            source="document",
                            document=doc,
                            created_by=request.user,
                        )
                    )
            elif doc_type == "blood_group_report":
                patient.blood_group_verification_status = "needs review"
                patient.blood_group_verified = False
                patient.blood_group_verified_at = None
                patient.blood_group_proof_note = "Needs review: No blood group found in uploaded report."
                doc.verification_status = "needs review"

            ext_h = extracted.get("height_cm")
            if ext_h is not None:
                if patient.height_cm is not None and round(float(patient.height_cm), 1) == round(float(ext_h), 1):
                    patient.height_verification_status = "document-verified"
                    patient.height_verified_at = now
                else:
                    if patient.height_cm is not None:
                        patient.height_verification_status = "needs review"
                    created_pending.append(
                        PendingChange.objects.create(
                            patient=patient,
                            field="height_cm",
                            old_value=str(patient.height_cm or ""),
                            new_value=str(ext_h),
                            source="document",
                            document=doc,
                            created_by=request.user,
                        )
                    )

            ext_w = extracted.get("weight_kg")
            if ext_w is not None:
                if patient.weight_kg is not None and round(float(patient.weight_kg), 1) == round(float(ext_w), 1):
                    patient.weight_verification_status = "document-verified"
                    patient.weight_verified_at = now
                else:
                    if patient.weight_kg is not None:
                        patient.weight_verification_status = "needs review"
                    created_pending.append(
                        PendingChange.objects.create(
                            patient=patient,
                            field="weight_kg",
                            old_value=str(patient.weight_kg or ""),
                            new_value=str(ext_w),
                            source="document",
                            document=doc,
                            created_by=request.user,
                        )
                    )

            for alg_name in extracted.get("allergies", []):
                allergy = Allergy.objects.create(
                    patient=patient,
                    name=alg_name,
                    source=Allergy.SOURCE_DOCUMENT,
                    document=doc,
                    status=Allergy.STATUS_PENDING,
                )
                created_pending.append(
                    PendingChange.objects.create(
                        patient=patient,
                        field="allergy",
                        old_value="",
                        new_value=alg_name,
                        source="document",
                        document=doc,
                        allergy=allergy,
                        created_by=request.user,
                    )
                )

            patient.save()
            doc.save()
            AccessLog.objects.create(
                user=request.user,
                patient=patient,
                role="patient",
                purpose="Uploaded document and ran verification",
                ip_address=_get_client_ip(request),
            )

        summary_parts = []
        if extracted.get("blood_group"):
            summary_parts.append(f"Blood Group: {extracted['blood_group']}")
        if extracted.get("height_cm") is not None:
            summary_parts.append(f"Height: {extracted['height_cm']} cm")
        if extracted.get("weight_kg") is not None:
            summary_parts.append(f"Weight: {extracted['weight_kg']} kg")
        if extracted.get("allergies"):
            summary_parts.append(f"Allergies: {', '.join(extracted['allergies'])}")
        scan_desc = "; ".join(summary_parts) if summary_parts else "No structured values found"

        return Response(
            {
                "document": PatientDocumentSerializer(doc, context={"me_download": True}).data,
                "pending_changes": PendingChangeSerializer(created_pending, many=True).data,
                "basic_health": _build_dashboard_payload(patient)["basic_health"],
                "nim_configured": nim_service.is_configured,
                "nim_status": doc.verification_status,
                "nim_message": (
                    f"NVIDIA NIM scan complete ({scan_desc}). Please confirm or reject pending changes below."
                    if created_pending
                    else f"NVIDIA NIM scan complete ({scan_desc}). Status: {doc.verification_status}."
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class MeDocumentDownloadView(APIView):
    """GET /api/me/documents/<pk>/download/ - Stream document strictly to owning patient."""

    permission_classes = [IsPatientOwner]

    def get(self, request, pk: int):
        patient = _get_authenticated_patient(request)
        doc = get_object_or_404(PatientDocument, pk=pk, patient=patient)
        self.check_object_permissions(request, doc)
        try:
            fh = doc.file.open("rb")
            resp = FileResponse(fh, content_type=doc.file_type or "application/octet-stream")
            resp["Content-Disposition"] = f'attachment; filename="{os.path.basename(doc.file.name)}"'
            return resp
        except FileNotFoundError:
            raise Http404("Document file not found.")


class MePendingChangeListView(APIView):
    """GET /api/me/pending-changes/ - List pending changes belonging to logged-in patient."""

    permission_classes = [IsPatientOwner]

    def get(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)
        items = patient.pending_changes.filter(status=PendingChange.STATUS_PENDING)
        return Response(PendingChangeSerializer(items, many=True).data)


class MePendingChangeActionView(APIView):
    """
    POST /api/me/pending-changes/<pk>/confirm/
    POST /api/me/pending-changes/<pk>/reject/
    """

    permission_classes = [IsPatientOwner]

    def post(self, request, pk: int, action: str):
        patient = _get_authenticated_patient(request)
        pending = get_object_or_404(PendingChange, pk=pk, patient=patient)
        self.check_object_permissions(request, pending)

        if pending.status != PendingChange.STATUS_PENDING:
            return Response({"detail": "This pending change has already been resolved."}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        with transaction.atomic():
            if action == "confirm":
                if pending.field == "blood_group":
                    patient.blood_group = pending.new_value
                    patient.blood_group_verified = pending.source == "document"
                    patient.blood_group_verification_status = (
                        "document-verified" if pending.source == "document" else "self-reported"
                    )
                    patient.blood_group_verified_at = now if pending.source == "document" else None
                    if pending.document:
                        patient.blood_group_proof = pending.document.file
                        patient.blood_group_proof_detected = pending.new_value
                        pending.document.verification_status = "document-verified"
                        pending.document.verified_at = now
                        pending.document.save(update_fields=["verification_status", "verified_at"])
                    patient.blood_group_proof_note = (
                        f"Document-verified: Patient confirmed {pending.new_value} from proof document."
                    )
                elif pending.field == "height_cm":
                    patient.height_cm = Decimal(pending.new_value)
                    patient.height_verification_status = (
                        "document-verified" if pending.source == "document" else "self-reported"
                    )
                    patient.height_verified_at = now if pending.source == "document" else None
                elif pending.field == "weight_kg":
                    patient.weight_kg = Decimal(pending.new_value)
                    patient.weight_verification_status = (
                        "document-verified" if pending.source == "document" else "self-reported"
                    )
                    patient.weight_verified_at = now if pending.source == "document" else None
                elif pending.field == "allergy" and pending.allergy:
                    pending.allergy.status = Allergy.STATUS_CONFIRMED
                    pending.allergy.save(update_fields=["status"])
                elif pending.field == "clinical_visit" and pending.clinical_visit:
                    pending.clinical_visit.patient_confirmed = True
                    pending.clinical_visit.save(update_fields=["patient_confirmed"])

                patient.save()
                pending.status = PendingChange.STATUS_CONFIRMED
                pending.resolved_at = now
                pending.save(update_fields=["status", "resolved_at"])
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="patient",
                    purpose=f"Confirmed pending change: {pending.field}",
                    ip_address=_get_client_ip(request),
                )
            elif action == "reject":
                if pending.field == "allergy" and pending.allergy:
                    pending.allergy.status = Allergy.STATUS_REJECTED
                    pending.allergy.save(update_fields=["status"])
                pending.status = PendingChange.STATUS_REJECTED
                pending.resolved_at = now
                pending.save(update_fields=["status", "resolved_at"])
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="patient",
                    purpose=f"Rejected pending change: {pending.field}",
                    ip_address=_get_client_ip(request),
                )
            else:
                return Response({"detail": "Unsupported action."}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "pending_change": PendingChangeSerializer(pending).data,
                "dashboard": _build_dashboard_payload(patient),
            },
            status=status.HTTP_200_OK,
        )


class DoctorPatientAllergyView(APIView):
    """
    GET  /api/doctor/patients/<tag_token>/allergies/ - View patient allergies (approved doctor only)
    POST /api/doctor/patients/<tag_token>/allergies/ - Keyword-suggest or add doctor allergy (pending Rule 2)
    """

    permission_classes = [IsVerifiedDoctor, IsRegisteredDevice]

    def get(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")
        allergies = patient.structured_allergies.all()
        return Response(AllergySerializer(allergies, many=True).data)

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")
        doctor = request.user.doctor_profile

        note = (request.data.get("note") or "").strip()
        suggest_only = bool(request.data.get("suggest_only"))
        name = (request.data.get("name") or "").strip()

        if suggest_only or (note and not name):
            suggestions = detect_allergy_suggestions(note)
            return Response(
                {
                    "suggested_allergies": suggestions,
                    "requires_doctor_approval": True,
                },
                status=status.HTTP_200_OK,
            )

        if not name:
            return Response(
                {"detail": "Approved allergy name is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            allergy = Allergy.objects.create(
                patient=patient,
                name=name[:200],
                source=Allergy.SOURCE_DOCTOR,
                added_by=doctor,
                status=Allergy.STATUS_PENDING,
            )
            pending = PendingChange.objects.create(
                patient=patient,
                field="allergy",
                old_value="",
                new_value=name[:200],
                source="doctor",
                allergy=allergy,
                created_by=request.user,
                status=PendingChange.STATUS_PENDING,
            )
            AccessLog.objects.create(
                doctor=doctor,
                user=request.user,
                patient=patient,
                role="doctor",
                purpose="Doctor added allergy (pending patient confirmation)",
                ip_address=_get_client_ip(request),
            )

        return Response(
            {
                "allergy": AllergySerializer(allergy).data,
                "pending_change": PendingChangeSerializer(pending).data,
            },
            status=status.HTTP_201_CREATED,
        )


class MeAccessHistoryView(APIView):
    """GET /api/me/access-history/ - Role & timestamp audit history without staff names."""

    permission_classes = [IsPatientOwner]

    def get(self, request):
        patient = _get_authenticated_patient(request)
        self.check_object_permissions(request, patient)
        logs = patient.access_logs.all()[:100]
        resp = Response(PatientAccessHistorySerializer(logs, many=True).data)
        resp["Cache-Control"] = "no-store"
        return resp


# ── Authorized Doctor Dashboard & Billing Hand-Off Workflow ───────────────────

def _no_store(response: Response) -> Response:
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    return response


class DoctorPatientSearchView(APIView):
    """
    GET /api/doctor/patients/?q=<term>
    Returns patient directory entries with each patient's unique NFC HealthTag token
    for authorized face-verified doctors (no clinical history until AccessSession is opened).
    """

    permission_classes = [IsApprovedDoctor]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        if not q:
            # Never expose a patient name directory without an explicit NFC ID search
            return _no_store(Response([], status=status.HTTP_200_OK))

        qs = Patient.objects.select_related("user").filter(Q(tag_token__iexact=q) | Q(nfc_id__iexact=q))
        results = [
            {
                "id": p.pk,
                "name": p.full_name,
                "nfc_id": p.nfc_id,
                "tag_token": p.tag_token,
                "blood_group": p.blood_group,
                "gender": p.gender,
                "is_tag_active": p.is_tag_active,
            }
            for p in qs.order_by("id")[:10]
        ]
        return _no_store(Response(results, status=status.HTTP_200_OK))


class DoctorPatientDocumentUploadView(APIView):
    """
    POST /api/doctor/patients/<tag_token>/documents/
    Allows an approved face-verified doctor with an active AccessSession to upload
    a scanned report / imaging / prescription scan visible in both doctor and patient portals.
    """

    permission_classes = [IsApprovedDoctor]

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        self.check_object_permissions(request, patient)

        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response({"detail": "No scan file uploaded."}, status=status.HTTP_400_BAD_REQUEST)

        _, normalized_mime = _validate_document_upload(uploaded_file)
        title = (request.data.get("title") or "").strip() or os.path.splitext(uploaded_file.name)[0]
        doc_type = (request.data.get("doc_type") or "clinical_scan").strip()[:64] or "clinical_scan"
        notes = (request.data.get("notes") or "").strip()

        doc = PatientDocument.objects.create(
            patient=patient,
            title=title[:255],
            doc_type=doc_type,
            file=uploaded_file,
            file_type=normalized_mime,
            file_size=uploaded_file.size,
            extracted_text=notes[:2000],
            ai_summary=notes[:1000] if notes else "Uploaded by attending physician.",
            verification_status="document-verified",
            verified_at=timezone.now(),
        )
        AccessLog.objects.create(
            doctor=request.user.doctor_profile,
            user=request.user,
            patient=patient,
            role="doctor",
            purpose=f"Doctor uploaded scan ({doc_type})",
            ip_address=_get_client_ip(request),
        )
        return _no_store(
            Response(
                PatientDocumentSerializer(doc, context={"tag_token": patient.tag_token}).data,
                status=status.HTTP_201_CREATED,
            )
        )


class DoctorPatientAccessView(APIView):
    """
    GET /api/doctor/patients/<tag_token>/?purpose=treatment|emergency|follow-up
    Opens a time-limited AccessSession (default 60 min), logs an AccessLog,
    and returns doctor-only patient identity, last checkup, scanned documents, and allergies.
    """

    permission_classes = [IsApprovedDoctor]

    def get(self, request, tag_token: str):
        purpose = (request.query_params.get("purpose") or "").strip().lower()
        allowed_purposes = {c[0] for c in AccessSession.PURPOSE_CHOICES}
        if purpose not in allowed_purposes:
            return _no_store(
                Response(
                    {"detail": "Please select a valid purpose of access: treatment, emergency, or follow-up."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            )

        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        doctor = request.user.doctor_profile
        ttl_minutes = getattr(settings, "ACCESS_SESSION_DURATION_MINUTES", 60)
        now = timezone.now()
        expires_at = now + timezone.timedelta(minutes=ttl_minutes)

        with transaction.atomic():
            session = AccessSession.objects.create(
                doctor=doctor,
                patient=patient,
                purpose=purpose,
                expires_at=expires_at,
                is_active=True,
            )
            AccessLog.objects.create(
                doctor=doctor,
                user=request.user,
                patient=patient,
                role="doctor",
                purpose=f"Doctor dashboard access ({purpose})",
                ip_address=_get_client_ip(request),
            )

        logger.info(
            "Doctor pk=%s opened AccessSession pk=%s for patient pk=%s purpose=%s",
            doctor.pk,
            session.pk,
            patient.pk,
            purpose,
        )

        visits_qs = patient.clinical_visits.select_related("doctor__user", "verification_check", "visit_bill").prefetch_related("prescriptions", "visit_bill__items").all()
        visits_data = DoctorVisitSerializer(visits_qs[:10], many=True).data
        docs_qs = patient.uploaded_documents.all()
        allergies_data = collect_patient_allergies(patient, include_pending=True)
        records_qs = patient.medical_records.all()

        payload = {
            "session": {
                "id": session.pk,
                "purpose": session.purpose,
                "started_at": session.started_at,
                "expires_at": session.expires_at,
                "duration_seconds": int(ttl_minutes * 60),
            },
            "patient": {
                "id": patient.pk,
                "nfc_id": patient.nfc_id,
                "tag_token": patient.tag_token,
                "name": patient.full_name,
                "photo": f"/api/records/{patient.tag_token}/photo/" if patient.photo else None,
                "blood_group": patient.blood_group,
                "blood_group_verified": patient.blood_group_verified,
                "blood_group_verification_status": patient.blood_group_verification_status,
                "height_cm": float(patient.height_cm) if patient.height_cm is not None else None,
                "height_verification_status": patient.height_verification_status,
                "weight_kg": float(patient.weight_kg) if patient.weight_kg is not None else None,
                "weight_verification_status": patient.weight_verification_status,
                "dob": patient.dob,
                "gender": patient.gender,
                "identification_marks": patient.identification_marks,
                "appearance_notes": patient.appearance_notes,
            },
            "last_checkup": visits_data[0] if visits_data else None,
            "visits": visits_data,
            "scanned_documents": PatientDocumentSerializer(
                docs_qs,
                many=True,
                context={"tag_token": patient.tag_token},
            ).data,
            "allergies": allergies_data,
            "medical_records": MedicalRecordSerializer(records_qs, many=True).data,
            "price_list": getattr(settings, "DOCTOR_BILLING_PRICE_LIST", {}),
            "clinical_options": {
                "consultations": [{"code": it["code"], "label": it["label"]} for it in get_hospital_fixed_tariff().get("doctor", [])],
                "medicines": [it["label"] for it in get_hospital_fixed_tariff().get("medicines", [])],
                "xrays": [it["label"] for it in get_hospital_fixed_tariff().get("xrays", [])],
            },
        }
        return _no_store(Response(payload, status=status.HTTP_200_OK))


class DoctorPatientChatView(APIView):
    """
    POST /api/doctor/patients/<tag_token>/ai-chat/
    Uses NVIDIA NIM (NIM_API_KEY / NIM_MODEL in backend/.env) to summarize
    all clinical, demographic, report, allergy, and admission details for an opened patient.
    Requires approved face-verified doctor + active AccessSession.
    """

    permission_classes = [IsApprovedDoctor]

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        self.check_object_permissions(request, patient)

        visits = [
            {
                "date": v.visit_date.isoformat() if v.visit_date else None,
                "doctor": f"Dr. {v.doctor.user.get_full_name() or v.doctor.user.username}" if v.doctor_id else None,
                "symptoms": v.symptoms,
                "diagnosis": v.diagnosis,
                "treatment": v.treatment,
                "notes": v.notes,
                "prescriptions": [
                    f"{rx.drug} {rx.dose} ({rx.frequency}, {rx.duration})"
                    for rx in v.prescriptions.all()
                ],
            }
            for v in patient.clinical_visits.select_related("doctor__user").prefetch_related("prescriptions").all()[:10]
        ]

        documents = [
            {
                "title": d.title,
                "doc_type": d.doc_type,
                "status": d.verification_status,
                "detected_allergies": d.detected_allergies or [],
                "detected_medications": d.detected_medications or [],
                "highlighted_diseases": d.highlighted_diseases or [],
                "ai_summary": d.ai_summary,
                "extracted_text": (d.extracted_text or "")[:600],
            }
            for d in patient.uploaded_documents.all()[:10]
        ]

        allergies = [
            f"{a['name']} ({a['source_label']}, {a['status']})"
            for a in collect_patient_allergies(patient, include_pending=True)
        ]

        admissions = [
            {
                "status": a.status,
                "admission_date": a.admission_date.isoformat() if a.admission_date else None,
                "discharge_date": a.discharge_date.isoformat() if a.discharge_date else None,
                "diagnosis": a.diagnosis,
                "treatment": a.treatment,
            }
            for a in patient.admissions.all()[:5]
        ]

        patient_context = {
            "nfc_id": patient.nfc_id,
            "name": patient.full_name,
            "dob": str(patient.dob) if patient.dob else None,
            "gender": patient.gender,
            "phone": patient.phone,
            "city": patient.city,
            "abha_id": patient.abha_id,
            "blood_group": patient.blood_group,
            "blood_group_status": patient.blood_group_verification_status,
            "height_cm": float(patient.height_cm) if patient.height_cm is not None else None,
            "weight_kg": float(patient.weight_kg) if patient.weight_kg is not None else None,
            "identification_marks": patient.identification_marks,
            "appearance_notes": patient.appearance_notes,
            "allergies": allergies,
            "medical_records": MedicalRecordSerializer(patient.medical_records.all()[:10], many=True).data,
            "clinical_visits": visits,
            "medical_reports": documents,
            "admissions": admissions,
        }

        message = str(request.data.get("message") or "").strip()
        history = request.data.get("history") if isinstance(request.data.get("history"), list) else []

        try:
            result = summarize_patient_for_doctor(patient_context, message=message, history=history)
        except NIMExtractionError as exc:
            return _no_store(Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE))

        return _no_store(
            Response(
                {
                    "reply": result["reply"],
                    "model": result["model"],
                    "nfc_id": patient.nfc_id,
                },
                status=status.HTTP_200_OK,
            )
        )


class DoctorCreateVisitView(APIView):
    """
    POST /api/doctor/patients/<tag_token>/visits/
    Requires open unexpired AccessSession (enforced at object level).
    Saves ClinicalVisit + Prescriptions, creates PendingChange for patient confirmation,
    and suggests allergy entries from notes keywords (doctor decides separately).
    """

    permission_classes = [IsApprovedDoctor]

    def post(self, request, tag_token: str):
        try:
            patient = resolve_patient_for_doctor(tag_token)
        except Patient.DoesNotExist:
            raise Http404("Invalid or revoked HealthTag.")

        self.check_object_permissions(request, patient)
        doctor = request.user.doctor_profile

        diagnosis = (request.data.get("diagnosis") or "").strip()
        raw_symptoms = request.data.get("symptoms")
        if isinstance(raw_symptoms, list):
            symptoms_list = [str(s).strip() for s in raw_symptoms if str(s).strip()]
            symptoms = ", ".join(symptoms_list)
        else:
            symptoms = str(raw_symptoms or "").strip()

        if not diagnosis:
            raise ValidationError({"diagnosis": "Diagnosis is required."})
        if not symptoms:
            raise ValidationError({"symptoms": "At least one symptom is required."})

        treatment = (request.data.get("treatment") or "").strip()
        notes = (request.data.get("notes") or "").strip()
        consultation_type = str(request.data.get("consultation_type") or "CONSULTATION").strip().upper()
        if consultation_type not in (getattr(settings, "HOSPITAL_FIXED_TARIFF", {}).get("doctor") or {}):
            consultation_type = "CONSULTATION"
        raw_xrays = request.data.get("ordered_xrays") or []
        if not isinstance(raw_xrays, list):
            raise ValidationError({"ordered_xrays": "ordered_xrays must be a list."})
        ordered_xrays = [str(x).strip()[:120] for x in raw_xrays if str(x).strip()]
        prescriptions_raw = request.data.get("prescriptions") or []
        if not isinstance(prescriptions_raw, list):
            raise ValidationError({"prescriptions": "Prescriptions must be a list."})

        with transaction.atomic():
            visit = ClinicalVisit.objects.create(
                patient=patient,
                doctor=doctor,
                doctor_name=f"Dr. {doctor.user.get_full_name() or doctor.user.username}",
                symptoms=symptoms,
                diagnosis=diagnosis,
                treatment=treatment,
                notes=notes,
                consultation_type=consultation_type,
                ordered_xrays=ordered_xrays,
                checkup_completed=True,
                patient_confirmed=False,
            )
            rx_objs = []
            for rx in prescriptions_raw:
                if not isinstance(rx, dict):
                    continue
                drug = str(rx.get("drug") or "").strip()[:200]
                if not drug:
                    continue
                rx_objs.append(
                    Prescription(
                        visit=visit,
                        drug=drug,
                        dose=str(rx.get("dose") or "").strip()[:100],
                        frequency=str(rx.get("frequency") or "").strip()[:100],
                        duration=str(rx.get("duration") or "").strip()[:100],
                    )
                )
            if rx_objs:
                Prescription.objects.bulk_create(rx_objs)

            PendingChange.objects.create(
                patient=patient,
                field="clinical_visit",
                old_value="",
                new_value=f"{diagnosis} ({timezone.localtime(visit.visit_date):%Y-%m-%d})",
                source="doctor",
                clinical_visit=visit,
                created_by=request.user,
                status=PendingChange.STATUS_PENDING,
            )
            AccessLog.objects.create(
                doctor=doctor,
                user=request.user,
                patient=patient,
                role="doctor",
                purpose="Completed clinical checkup (queued for receptionist billing)",
                ip_address=_get_client_ip(request),
            )
            rec_users = [r.user for r in Receptionist.objects.select_related("user").filter(is_verified=True)]
            if rec_users:
                Notification.objects.bulk_create(
                    [
                        Notification(
                            user=u,
                            type="checkup_completed",
                            message=f"Checkup #{visit.pk} completed ({patient.nfc_id or patient.tag_token}); ready for receptionist bill generation.",
                        )
                        for u in rec_users
                    ]
                )

        logger.info("Doctor pk=%s recorded ClinicalVisit pk=%s for patient pk=%s", doctor.pk, visit.pk, patient.pk)
        suggested_allergies = detect_allergy_suggestions(notes)

        return _no_store(
            Response(
                {
                    "visit": DoctorVisitSerializer(visit).data,
                    "suggested_allergies": suggested_allergies,
                    "requires_doctor_approval": True,
                },
                status=status.HTTP_201_CREATED,
            )
        )


class DoctorVerifyVisitView(APIView):
    """
    POST /api/doctor/visits/<int:pk>/verify/
    Runs Feature 4 comparison (record vs document-verified evidence + identity checkbox).
    - If 'verified against record': AUTOMATICALLY creates DRAFT Bill in receptionist queue.
    - If 'needs review': BLOCKS bill creation, returns side-by-side details, flags for admin review.
    """

    permission_classes = [IsApprovedDoctor]

    def post(self, request, pk: int):
        visit = get_object_or_404(ClinicalVisit.objects.select_related("patient", "doctor"), pk=pk)
        self.check_object_permissions(request, visit)

        doctor = request.user.doctor_profile
        identity_confirmed = bool(request.data.get("identity_confirmed", False))
        bill_items = request.data.get("bill_items")
        price_codes = request.data.get("price_codes")

        with transaction.atomic():
            check = evaluate_visit_verification(
                visit,
                identity_confirmed=identity_confirmed,
                checked_by=doctor,
            )
            created_bill = None
            if check.status == VerificationCheck.STATUS_VERIFIED:
                created_bill = create_draft_bill_for_visit(
                    visit,
                    bill_items=bill_items,
                    price_codes=price_codes,
                )
                AccessLog.objects.create(
                    doctor=doctor,
                    user=request.user,
                    patient=visit.patient,
                    role="doctor",
                    purpose="Verified patient against record; created draft bill",
                    ip_address=_get_client_ip(request),
                    identity_confirmed=bool(identity_confirmed),
                )
            else:
                AccessLog.objects.create(
                    doctor=doctor,
                    user=request.user,
                    patient=visit.patient,
                    role="doctor",
                    purpose="Verification marked needs review; bill blocked & flagged for admin",
                    ip_address=_get_client_ip(request),
                    identity_confirmed=bool(identity_confirmed),
                )

        logger.info(
            "Doctor pk=%s verified Visit pk=%s status=%s bill_created=%s",
            doctor.pk,
            visit.pk,
            check.status,
            bool(created_bill),
        )

        return _no_store(
            Response(
                {
                    "verification": VerificationCheckSerializer(check).data,
                    "status": check.status,
                    "status_label": check.status_label,
                    "bill_created": created_bill is not None,
                    "bill_blocked": created_bill is None,
                    "flagged_for_admin": check.flagged_for_admin,
                    "bill": BillingQueueSerializer(created_bill).data if created_bill else None,
                },
                status=status.HTTP_200_OK,
            )
        )


class BillingQueueView(APIView):
    """
    GET /api/billing/queue/
    Receptionist approval queue showing ONLY billing details (never photos or full history).
    """

    permission_classes = [IsReceptionist]

    def get(self, request):
        bills = (
            Bill.objects.filter(Q(visit__isnull=False) | Q(admission__isnull=False))
            .select_related(
                "visit__patient__user",
                "visit__verification_check",
                "admission__patient__user",
                "admission__bed__ward",
                "claim_consent",
                "insurer_submission__claim_review__decision",
            )
            .prefetch_related("items")
            .order_by("-created_at", "-id")
        )
        return _no_store(Response(BillingQueueSerializer(bills, many=True).data))


class BillingDetailEditView(APIView):
    """
    PATCH /api/billing/<int:pk>/
    Lets verified receptionist edit line items on a DRAFT visit bill before approval.
    """

    permission_classes = [IsReceptionist]

    def patch(self, request, pk: int):
        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related(
                    "visit__patient__user",
                    "visit__verification_check",
                    "admission__patient__user",
                ),
                pk=pk,
            )
            current = normalize_bill_status(bill.status)
            if current in ("sent", "accepted", "rejected", "rejected_by_receptionist", "PAID", "APPROVED", "REJECTED"):
                return _no_store(
                    Response({"detail": f"Cannot edit items when bill status is '{current}'."}, status=status.HTTP_400_BAD_REQUEST)
                )

            raw_items = request.data.get("items")
            if not isinstance(raw_items, list) or not raw_items:
                raise ValidationError({"items": "At least one line item is required."})

            valid_cats = dict(BillItem.CATEGORY_CHOICES).keys()
            valid_origins = {BillItem.ORIGIN_VISIT, BillItem.ORIGIN_DISCHARGE}
            new_items = []
            for entry in raw_items:
                if not isinstance(entry, dict):
                    continue
                desc = str(entry.get("description") or "").strip()[:255]
                if not desc:
                    raise ValidationError({"items": "Each bill item requires a description."})
                try:
                    amt = Decimal(str(entry.get("amount")))
                    if amt <= Decimal("0.00"):
                        raise ValueError()
                except (InvalidOperation, ValueError, TypeError):
                    raise ValidationError({"items": f"Invalid positive amount for '{desc}'."})
                cat = str(entry.get("category") or "OTHER").upper()
                if cat not in valid_cats:
                    cat = "OTHER"
                origin = str(entry.get("origin") or BillItem.ORIGIN_VISIT).lower()
                if origin not in valid_origins:
                    origin = BillItem.ORIGIN_VISIT
                new_items.append(
                    BillItem(
                        bill=bill,
                        description=desc,
                        category=cat,
                        origin=origin,
                        amount=amt,
                        is_covered=bool(entry.get("is_covered", True)),
                    )
                )

            was_confirmed = bill.confirmed_at is not None or current in ("confirmed", "claim_pending")
            bill.items.all().delete()
            BillItem.objects.bulk_create(new_items)
            bill.recalculate_totals()

            if was_confirmed:
                bill.changed_after_confirmation = True
                bill.confirmed_at = None
                bill.confirmed_by = None
                transition_bill_status(bill, "awaiting_patient")
                ClaimConsent.objects.filter(bill=bill).delete()
                bill.save(update_fields=["status", "changed_after_confirmation", "confirmed_at", "confirmed_by"])

            patient = bill.visit.patient if bill.visit_id else (bill.admission.patient if bill.admission_id else None)
            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="receptionist",
                    purpose="Updated bill line items",
                    ip_address=_get_client_ip(request),
                )

        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


class BillingApproveView(APIView):
    """
    POST /api/billing/<int:pk>/approve/
    Idempotent atomic approval by verified receptionist.
    Builds strictly minimal claim payload and creates ONE InsurerSubmission via MockInsurerAdapter.
    """

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        now = timezone.now()
        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related("visit__patient__user", "visit__verification_check"),
                pk=pk,
                visit__isnull=False,
            )

            if bill.status != "DRAFT" or InsurerSubmission.objects.filter(bill=bill).exists():
                return _no_store(
                    Response(
                        {"detail": "This bill has already been processed or submitted to an insurer."},
                        status=status.HTTP_409_CONFLICT,
                    )
                )

            vc = getattr(bill.visit, "verification_check", None)
            if not vc or vc.status != VerificationCheck.STATUS_VERIFIED:
                return _no_store(
                    Response(
                        {"detail": "Cannot approve a bill whose verification status is needs review."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                )

            # Optional inline item edits supplied at approval time
            raw_items = request.data.get("items")
            if isinstance(raw_items, list) and raw_items:
                valid_cats = dict(BillItem.CATEGORY_CHOICES).keys()
                edited_items = []
                for entry in raw_items:
                    if not isinstance(entry, dict):
                        continue
                    desc = str(entry.get("description") or "").strip()[:255]
                    if not desc:
                        raise ValidationError({"items": "Each bill item requires a description."})
                    try:
                        amt = Decimal(str(entry.get("amount")))
                        if amt <= Decimal("0.00"):
                            raise ValueError()
                    except (InvalidOperation, ValueError, TypeError):
                        raise ValidationError({"items": f"Invalid positive amount for '{desc}'."})
                    cat = str(entry.get("category") or "OTHER").upper()
                    if cat not in valid_cats:
                        cat = "OTHER"
                    edited_items.append(BillItem(bill=bill, description=desc, category=cat, amount=amt, is_covered=True))
                bill.items.all().delete()
                BillItem.objects.bulk_create(edited_items)
                bill.recalculate_totals()

            visit = bill.visit
            patient = visit.patient
            bill.status = "APPROVED"
            bill.approved_by = request.user
            bill.approved_at = now
            bill.save(update_fields=["status", "approved_by", "approved_at"])

            # Strictly minimal claim payload (Feature 5 #5)
            claim_payload = {
                "patient_identifier": f"PAT-{patient.pk}",
                "bill": {
                    "id": bill.pk,
                    "total_amount": str(bill.total_amount),
                    "items": [
                        {"description": it.description, "amount": str(it.amount)}
                        for it in bill.items.all()
                    ],
                },
                "diagnosis": visit.diagnosis,
                "treatment": visit.treatment,
            }

            adapter_resp = MockInsurerAdapter().submit_claim(claim_payload)
            submission = InsurerSubmission.objects.create(
                bill=bill,
                status=adapter_resp.get("status", InsurerSubmission.STATUS_SENT),
                payload_json=claim_payload,
                sent_at=now,
                response_json=adapter_resp,
            )

            AccessLog.objects.create(
                user=request.user,
                patient=patient,
                role="receptionist",
                purpose="Approved bill and created insurer submission",
                ip_address=_get_client_ip(request),
            )

        logger.info("Receptionist pk=%s approved Bill pk=%s submission pk=%s", request.user.pk, bill.pk, submission.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))


class BillingRejectView(APIView):
    """
    POST /api/billing/<int:pk>/reject/
    Receptionist rejects a DRAFT bill with mandatory reason. Never submits to insurer.
    """

    permission_classes = [IsReceptionist]

    def post(self, request, pk: int):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "A rejection reason is required."})

        with transaction.atomic():
            bill = get_object_or_404(
                Bill.objects.select_for_update(of=("self",)).select_related("visit__patient", "visit__doctor__user", "admission__patient", "admission__doctor__user"),
                pk=pk,
            )
            transition_bill_status(bill, "rejected_by_receptionist")
            bill.rejection_reason = reason[:500]
            bill.save(update_fields=["status", "rejection_reason"])

            doctor = bill.visit.doctor if bill.visit_id else (bill.admission.doctor if bill.admission_id else None)
            if doctor and doctor.user:
                Notification.objects.create(
                    user=doctor.user,
                    type="bill_rejected_by_receptionist",
                    bill=bill,
                    message=f"Bill #{bill.pk} was rejected by receptionist. Reason: {reason[:200]}",
                )

            patient = bill.visit.patient if bill.visit_id else (bill.admission.patient if bill.admission_id else None)
            if patient:
                AccessLog.objects.create(
                    user=request.user,
                    patient=patient,
                    role="receptionist",
                    purpose="Rejected bill with reason",
                    ip_address=_get_client_ip(request),
                )

        logger.info("Receptionist pk=%s rejected Bill pk=%s", request.user.pk, bill.pk)
        return _no_store(Response(BillingQueueSerializer(bill).data, status=status.HTTP_200_OK))



