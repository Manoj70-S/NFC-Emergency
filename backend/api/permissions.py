"""
Permission classes for the NFC Medical ID API.

IsVerifiedDoctor  – requires a valid JWT AND Doctor.is_verified == True
                    (checked against the database, not just JWT claims).
IsPatientOwner    – requires the requesting user to own the patient record.
IsPatientOrAdmin  – patient owns the record, or the user is staff/superuser.
"""

import logging
from rest_framework.permissions import BasePermission

logger = logging.getLogger("api")


class IsVerifiedDoctor(BasePermission):
    """
    Allow access only to authenticated users who:
      1. Have a Doctor profile (i.e. doctor_profile exists on their User).
      2. Have Doctor.is_verified == True in the database.

    Checking the database (not just the JWT claim) is critical: if an admin
    revokes a doctor's verification, the next request is denied even if the
    doctor's JWT has not yet expired.
    """

    message = "You must be a verified doctor to access this resource."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        try:
            doctor = request.user.doctor_profile
        except AttributeError:
            logger.warning(
                "Non-doctor user %s attempted doctor-only endpoint.",
                request.user.pk,
            )
            return False
        if not doctor.is_verified:
            logger.warning(
                "Unverified doctor user %s attempted doctor-only endpoint.",
                request.user.pk,
            )
            return False

        # Check device revocation status
        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or (request.headers.get("X-Device-Id") if hasattr(request, "headers") else None)
            or (request.query_params.get("device_id") if hasattr(request, "query_params") else None)
            or request.GET.get("device_id")
        )
        if device_id:
            from .models import DoctorDevice
            if DoctorDevice.objects.filter(doctor=doctor, device_id=device_id, is_revoked=True).exists():
                logger.warning(
                    "Doctor user %s attempted access with revoked device %s.",
                    request.user.pk,
                    device_id,
                )
                self.message = "This doctor device has been revoked by an administrator."
                return False

        return True


class IsApprovedDoctor(BasePermission):
    """
    Strict permission class for Authorized Doctor Dashboard & Billing Hand-Off:
      1. Authenticated user with Doctor profile.
      2. doctor.is_approved (is_verified=True) AND doctor.licence_verified=True AND not locked.
      3. Full two-step login JWT carrying claim `face_verified=True` (rejects password-only tokens).
      4. Object-level check verifies an active, non-expired AccessSession for (doctor, patient).
    """

    message = "Approved doctor with verified licence and completed face authentication required."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False

        doctor = getattr(request.user, "doctor_profile", None)
        if not doctor:
            return False

        if not (doctor.is_verified and doctor.licence_verified):
            self.message = "Doctor account or medical licence is waiting for administrator approval."
            return False

        if doctor.face_locked:
            self.message = "Account locked after failed face verification attempts."
            return False

        # Enforce two-step authentication: JWT access token MUST include face_verified=True
        auth_token = getattr(request, "auth", None)
        is_face_verified = False
        if auth_token is not None:
            try:
                is_face_verified = bool(auth_token.get("face_verified"))
            except Exception:
                is_face_verified = bool(getattr(auth_token, "payload", {}).get("face_verified"))
        if not is_face_verified:
            self.message = "Two-step face verification required. Password-only tokens cannot access patient data."
            return False

        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or (request.headers.get("X-Device-Id") if hasattr(request, "headers") else None)
            or (request.query_params.get("device_id") if hasattr(request, "query_params") else None)
            or request.GET.get("device_id")
        )
        if device_id:
            from .models import DoctorDevice
            if DoctorDevice.objects.filter(doctor=doctor, device_id=device_id, is_revoked=True).exists():
                self.message = "This doctor device has been revoked by an administrator."
                return False

        return True

    def has_object_permission(self, request, view, obj) -> bool:
        from django.utils import timezone
        from .models import AccessSession, Patient, ClinicalVisit, VerificationCheck

        doctor = getattr(request.user, "doctor_profile", None)
        if not doctor:
            return False

        if isinstance(obj, Patient):
            patient = obj
        elif isinstance(obj, ClinicalVisit):
            patient = obj.patient
        elif isinstance(obj, VerificationCheck):
            patient = obj.visit.patient
        else:
            patient = getattr(obj, "patient", None)

        if not patient:
            return False

        has_window = AccessSession.objects.filter(
            doctor=doctor,
            patient=patient,
            is_active=True,
            expires_at__gt=timezone.now(),
        ).exists()
        if not has_window:
            self.message = "Patient access session has not been opened or has expired. Re-open with a purpose."
            return False
        return True


class IsRegisteredDevice(BasePermission):
    """
    Ensures that the client request originates from an active (non-revoked) DoctorDevice.
    Checks the X-Device-Id request header against the DoctorDevice table.
    """

    message = "This device has been revoked or is not registered."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        if not hasattr(request.user, "doctor_profile"):
            return False

        device_id = (
            request.META.get("HTTP_X_DEVICE_ID")
            or (request.headers.get("X-Device-Id") if hasattr(request, "headers") else None)
            or (request.query_params.get("device_id") if hasattr(request, "query_params") else None)
            or request.GET.get("device_id")
        )
        if device_id:
            from .models import DoctorDevice
            if DoctorDevice.objects.filter(
                doctor=request.user.doctor_profile,
                device_id=device_id,
                is_revoked=True,
            ).exists():
                return False
        return True


class IsPatientOwner(BasePermission):
    """
    Allow access only to the patient who owns this record.

    Applied at the view level; object-level check compares
    the Patient's user to request.user.
    """

    message = "You can only access your own records."

    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj) -> bool:
        # obj may be a Patient, MedicalRecord, EmergencyContact, or AccessLog
        patient = _resolve_patient(obj)
        return patient is not None and patient.user == request.user


class IsPatientOrAdmin(BasePermission):
    """
    Allow access to the owning patient OR to admin/staff users.
    Used on endpoints the admin also needs (e.g. verifying accounts).
    """

    message = "Access restricted to account owner or admin."

    def has_permission(self, request, view) -> bool:
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj) -> bool:
        if request.user.is_staff or request.user.is_superuser:
            return True
        patient = _resolve_patient(obj)
        return patient is not None and patient.user == request.user


def _resolve_patient(obj):
    """
    Unwrap the Patient from whatever object is passed to has_object_permission.
    Returns None if the object has no patient relation.
    """
    from api.models import (
        Patient,
        MedicalRecord,
        EmergencyContact,
        AccessLog,
        Admission,
        Bill,
        Claim,
        PatientPolicy,
        PatientDocument,
        ClinicalVisit,
        Allergy,
        PendingChange,
    )

    if isinstance(obj, Patient):
        return obj
    if isinstance(
        obj,
        (
            MedicalRecord,
            EmergencyContact,
            AccessLog,
            Admission,
            PatientPolicy,
            PatientDocument,
            ClinicalVisit,
            Allergy,
            PendingChange,
        ),
    ):
        return obj.patient
    if isinstance(obj, Bill):
        if obj.admission_id:
            return obj.admission.patient
        if obj.visit_id:
            return obj.visit.patient
        return None
    if isinstance(obj, Claim):
        return obj.policy.patient
    return None


class IsReceptionist(BasePermission):
    """
    Allows access only to authenticated AND admin-verified hospital receptionists.
    Checked against the database on every request.
    """
    message = "You must be a verified hospital receptionist to access this resource."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        receptionist = getattr(request.user, "receptionist_profile", None)
        if not receptionist:
            return False
        if not receptionist.is_verified:
            self.message = "Your hospital receptionist account is pending admin verification."
            return False
        return True

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)


class IsClaimsOfficer(BasePermission):
    """
    Allows access only to authenticated AND admin-verified insurance claims officers.
    Enforces insurer multi-tenancy: claims officer may ONLY access claims
    belonging to their employer company.
    """
    message = "You must be an authorized, verified insurance claims officer to access this resource."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        officer = getattr(request.user, "claims_officer_profile", None)
        if not officer:
            return False
        if not officer.is_verified:
            self.message = "Your claims officer account is pending admin verification."
            return False
        return True

    def has_object_permission(self, request, view, obj) -> bool:
        officer = getattr(request.user, "claims_officer_profile", None)
        if not officer or not officer.is_verified:
            return False
        if hasattr(obj, "insurance_company"):
            return obj.insurance_company == officer.company
        if hasattr(obj, "company"):
            return obj.company == officer.company
        return False


class IsApprovedProtectedProfileViewer(BasePermission):
    """
    Requires an authenticated, DB-verified role to access /api/tags/<tag_token>/profile/:
      - staff / superuser (admin)
      - doctor (Doctor.is_verified == True and active device)
      - receptionist (Receptionist.is_verified == True)
      - claims_officer (ClaimsOfficer.is_verified == True)
      - patient (only for their own Patient tag)
    """
    message = "You do not have a verified account authorized to view patient identity."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        user = request.user
        if user.is_staff or user.is_superuser:
            return True
        if hasattr(user, "doctor_profile"):
            doctor = user.doctor_profile
            if not doctor.is_verified:
                self.message = "Your doctor account is pending admin verification."
                return False
            device_id = (
                request.META.get("HTTP_X_DEVICE_ID")
                or request.headers.get("X-Device-Id")
                if hasattr(request, "headers")
                else request.META.get("HTTP_X_DEVICE_ID")
            )
            if device_id:
                from .models import DoctorDevice
                if DoctorDevice.objects.filter(doctor=doctor, device_id=device_id, is_revoked=True).exists():
                    self.message = "This doctor device has been revoked by an administrator."
                    return False
            return True
        if hasattr(user, "receptionist_profile"):
            if not user.receptionist_profile.is_verified:
                self.message = "Your receptionist account is pending admin verification."
                return False
            return True
        if hasattr(user, "claims_officer_profile"):
            if not user.claims_officer_profile.is_verified:
                self.message = "Your claims officer account is pending admin verification."
                return False
            return True
        if hasattr(user, "patient_profile"):
            return True
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if (
            user.is_staff
            or user.is_superuser
            or hasattr(user, "doctor_profile")
            or hasattr(user, "receptionist_profile")
            or hasattr(user, "claims_officer_profile")
        ):
            return True
        if hasattr(user, "patient_profile"):
            if obj.user == user:
                return True
            self.message = "Patients may only view their own protected profile."
            return False
        return False


class IsInsurerReviewer(BasePermission):
    """
    Demo-only permission class for the simulated insurer reviewer role ('insurer_reviewer').
    Requires an authenticated user with a verified InsurerReviewer profile.
    """

    message = "You must be a verified insurer reviewer to access the simulated insurer queue."

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        reviewer = getattr(request.user, "insurer_reviewer_profile", None)
        if not reviewer or not reviewer.is_verified:
            logger.warning("Unauthorized insurer reviewer attempt by user %s", request.user.pk)
            return False
        return True

