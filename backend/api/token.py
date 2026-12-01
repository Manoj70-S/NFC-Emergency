"""
Custom JWT serializer.

Adds `role` and basic profile data to the token response so the React
frontend can determine which dashboard to render without a second API call.

The role is derived from the database at login time, not stored inside the
token — this keeps the token minimal and means role changes take effect on
the next login.
"""

from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView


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
        user = self.user

        # Determine role
        if user.is_staff or user.is_superuser:
            role = "admin"
        elif hasattr(user, "doctor_profile"):
            role = "doctor"
        elif hasattr(user, "receptionist_profile"):
            role = "receptionist"
            data["is_verified"] = user.receptionist_profile.is_verified
        elif hasattr(user, "claims_officer_profile"):
            role = "claims_officer"
            officer = user.claims_officer_profile
            data["is_verified"] = officer.is_verified
            data["insurance_company_id"] = officer.company.id
            data["insurance_company_code"] = officer.company.code
            data["insurance_company_name"] = officer.company.name
        elif hasattr(user, "insurer_reviewer_profile"):
            # Demo-only role for simulated insurer review
            role = "insurer_reviewer"
            data["is_verified"] = user.insurer_reviewer_profile.is_verified
        elif hasattr(user, "patient_profile"):
            role = "patient"
        else:
            role = "unknown"

        data["role"] = role
        data["user_id"] = user.pk
        data["username"] = user.username
        data["first_name"] = user.first_name
        data["last_name"] = user.last_name
        if role == "admin":
            data["is_verified"] = True

        if role == "doctor":
            doctor = user.doctor_profile
            data["is_verified"] = doctor.is_verified

            # Register / verify doctor device
            request = self.context.get("request")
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
                    # Update metadata on subsequent logins
                    if not created:
                        if device_name and not device.device_name:
                            device.device_name = device_name
                        device.ip_address = ip
                        device.user_agent = user_agent
                        device.save(update_fields=["last_used_at", "ip_address", "user_agent", "device_name"])

                    data["device_id"] = device_id
                    data["device_registered"] = True

        return data


class RoleTokenObtainPairView(TokenObtainPairView):
    serializer_class = RoleTokenObtainPairSerializer
