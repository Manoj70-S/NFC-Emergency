"""
Custom JWT serializer.

Adds `role` and basic profile data to the token response so the React
frontend can determine which dashboard to render without a second API call.

The role is derived from the database at login time, not stored inside the
token — this keeps the token minimal and means role changes take effect on
the next login.
"""

from django.contrib.auth.models import User
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

ROLE_PROFILE_RELATIONS = (
    "doctor_profile",
    "receptionist_profile",
    "claims_officer_profile__company",
    "insurer_reviewer_profile",
    "patient_profile",
    "verified_email",
)


def is_demo_exempt_email(email: str) -> bool:
    """Seeded demo accounts (.local / @example.com) cannot receive live emails and stay exempt."""
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return False
    domain = e.rsplit("@", 1)[1]
    return domain.endswith(".local") or domain in {"example.com", "example.org", "example.net"}


def attach_email_verification_flags(user: User, role: str, payload: dict, *, fallback_query: bool = False) -> dict:
    """Include email verification gate state in login / JWT session payloads."""
    rec = _cached_related(user, "verified_email")
    if rec is None and fallback_query:
        from .models import UserVerifiedEmail
        rec = UserVerifiedEmail.objects.filter(user=user).first()
    email_verified = bool(rec and rec.is_verified)
    payload["email_verified"] = email_verified
    payload["email_verification_required"] = (
        role in ("patient", "doctor")
        and not email_verified
        and not is_demo_exempt_email(user.email)
    )
    return payload


def _cached_related(obj, attr: str):
    """Read a select_related OneToOne attribute without raising RelatedObjectDoesNotExist."""
    try:
        return getattr(obj, attr)
    except Exception:
        return None


def build_role_token_payload(user: User, data: dict | None = None, request=None) -> dict:
    """Attach role metadata (and register doctor device if applicable) from preloaded profiles."""
    payload = dict(data or {})

    doctor = _cached_related(user, "doctor_profile")
    receptionist = _cached_related(user, "receptionist_profile")
    officer = _cached_related(user, "claims_officer_profile")
    insurer_reviewer = _cached_related(user, "insurer_reviewer_profile")
    patient = _cached_related(user, "patient_profile")

    if user.is_staff or user.is_superuser:
        role = "admin"
    elif doctor is not None:
        role = "doctor"
    elif receptionist is not None:
        role = "receptionist"
        payload["is_verified"] = receptionist.is_verified
    elif officer is not None:
        role = "claims_officer"
        payload["is_verified"] = officer.is_verified
        payload["insurance_company_id"] = officer.company.id
        payload["insurance_company_code"] = officer.company.code
        payload["insurance_company_name"] = officer.company.name
    elif insurer_reviewer is not None:
        role = "insurer_reviewer"
        payload["is_verified"] = insurer_reviewer.is_verified
    elif patient is not None:
        role = "patient"
    else:
        role = "unknown"

    payload["role"] = role
    payload["user_id"] = user.pk
    payload["username"] = user.username
    payload["first_name"] = user.first_name
    payload["last_name"] = user.last_name
    if role == "admin":
        payload["is_verified"] = True

    if role == "doctor" and doctor is not None:
        payload["is_verified"] = doctor.is_verified

        if request:
            from .models import DoctorDevice
            device_id = (
                request.data.get("device_id")
                or request.META.get("HTTP_X_DEVICE_ID")
            )
            device_name = (
                request.data.get("device_name")
                or request.META.get("HTTP_X_DEVICE_NAME", "")
            )
            user_agent = request.META.get("HTTP_USER_AGENT", "")
            ip = (
                request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
                or request.META.get("REMOTE_ADDR")
            )

            if device_id:
                device, created = DoctorDevice.objects.get_or_create(
                    doctor=doctor,
                    device_id=device_id,
                    defaults={
                        "device_name": device_name or "Doctor Device",
                        "user_agent": user_agent,
                        "ip_address": ip,
                    },
                )
                if device.is_revoked:
                    from rest_framework.exceptions import AuthenticationFailed
                    raise AuthenticationFailed(
                        "This doctor device has been revoked by an administrator."
                    )
                if not created:
                    if device_name and not device.device_name:
                        device.device_name = device_name
                    device.ip_address = ip
                    device.user_agent = user_agent
                    device.save(update_fields=["last_used_at", "ip_address", "user_agent", "device_name"])

                payload["device_id"] = device_id
                payload["device_registered"] = True

    return attach_email_verification_flags(user, role, payload)


class RoleTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Extends the default SimpleJWT serializer to return:
      {
        "access":  "<jwt>",
        "refresh": "<jwt>",
        "role":    "patient" | "doctor" | "admin",
        "user_id": 42,
        "username": "john",
        "first_name": "John",
        "last_name":  "Doe",
        "is_verified": true   # only present when role == "doctor"
      }

    Security note: the `role` field in the *response body* is informational
    for the UI only. Every protected endpoint re-checks the DB independently
    (IsVerifiedDoctor, IsPatientOwner) — it does not trust this value.
    """

    def validate(self, attrs):
        data = super().validate(attrs)
        # Fetch all 5 optional role profiles in one JOIN query instead of 5 sequential queries.
        user = User.objects.select_related(*ROLE_PROFILE_RELATIONS).get(pk=self.user.pk)
        return build_role_token_payload(user, data=data, request=self.context.get("request"))


class RoleTokenObtainPairView(TokenObtainPairView):
    serializer_class = RoleTokenObtainPairSerializer
