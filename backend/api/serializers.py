"""
Serializers for the NFC Medical ID API.

Field exposure is enforced here (defence-in-depth on top of permissions):
- PublicPatientSerializer  : safe fields only, no address/token.
- DoctorPatientSerializer  : full fields for verified doctor view.
- PatientSelfSerializer     : patient editing their own profile.
- MedicalRecordSerializer   : full record fields for patient/doctor.
- EmergencyContactSerializer: contact CRUD for patient.
- AccessLogSerializer       : read-only log for patient.
- DoctorSerializer          : doctor profile (read-only for the doctor).
- UserRegistrationSerializer: used during patient/doctor account creation.
"""

from decimal import Decimal
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from .whatsapp_otp import normalize_e164
from .models import (
    Patient,
    EmergencyContact,
    Doctor,
    DoctorDevice,
    UserRecoveryPhone,
    WhatsAppOTPChallenge,
    MedicalRecord,
    AccessLog,
    InsuranceCompany,
    InsurancePlan,
    PatientPolicy,
    Receptionist,
    ClaimsOfficer,
    Admission,
    Bill,
    BillItem,
    Claim,
    ScanAlert,
    PatientDocument,
    ClinicalVisit,
    Allergy,
    PendingChange,
    AccessSession,
    Prescription,
    VerificationCheck,
    InsurerSubmission,
    Ward,
    Bed,
    ClaimConsent,
    ClaimReview,
    AIClaimCheck,
    ReviewDecision,
    Notification,
)


# ── Emergency Contact ─────────────────────────────────────────────────────────

class EmergencyContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmergencyContact
        fields = ["id", "name", "phone", "relation"]


# ── Shared Privacy Helpers ───────────────────────────────────────────────────

def _collect_record_field(patient: Patient, field_name: str) -> str:
    """Collect deduplicated non-empty comma-separated entries from medical records."""
    items = []
    seen = set()
    for rec in patient.medical_records.all():
        raw = getattr(rec, field_name, "") or ""
        for part in raw.split(","):
            val = part.strip()
            if val and val.lower() not in seen:
                seen.add(val.lower())
                items.append(val)
    return ", ".join(items)


def mask_name(name: str) -> str:
    """
    Masks a person's name to start letter ***** last letter per word.
    Example:
        'Alice' -> 'A*****e'
        'Alice Johnson' -> 'A*****e J*****n'
        'Bob' -> 'B*****b'
    """
    if not name or not str(name).strip():
        return ""
    words = str(name).strip().split()
    masked = []
    for w in words:
        clean = w.strip(".,;:?!")
        if not clean:
            continue
        if len(clean) <= 1:
            masked.append(f"{clean}*****")
        else:
            masked.append(f"{clean[0]}*****{clean[-1]}")
    return " ".join(masked)


def _resolve_contacts_list(instance: Patient, include_names: bool) -> list[dict]:
    """
    Build up to 2 emergency contact dicts.
    When include_names=False (public view), return relation + phone + masked_name (never plain name).
    """
    db_contacts = list(instance.emergency_contacts.all())[:2]
    by_phone = {c.phone: c for c in db_contacts if c.phone}
    contacts = []

    if instance.emergency_phone_1:
        matched = by_phone.get(instance.emergency_phone_1)
        rel_1 = (
            (instance.emergency_relation_1 or "").strip()
            or ((matched.relation or "").strip() if matched else "")
            or "Primary Contact"
        )
        name_1 = instance.emergency_name_1 or (matched.name if matched else "")
        entry = {
            "relation": rel_1,
            "phone": instance.emergency_phone_1,
            "masked_name": mask_name(name_1),
        }
        if include_names:
            entry["id"] = 1
            entry["name"] = name_1
        contacts.append(entry)

    if instance.emergency_phone_2:
        matched = by_phone.get(instance.emergency_phone_2)
        rel_2 = (
            (instance.emergency_relation_2 or "").strip()
            or ((matched.relation or "").strip() if matched else "")
            or "Secondary Contact"
        )
        name_2 = instance.emergency_name_2 or (matched.name if matched else "")
        entry = {
            "relation": rel_2,
            "phone": instance.emergency_phone_2,
            "masked_name": mask_name(name_2),
        }
        if include_names:
            entry["id"] = 2
            entry["name"] = name_2
        contacts.append(entry)

    if not contacts and db_contacts:
        for idx, c in enumerate(db_contacts, start=1):
            rel = (c.relation or "").strip() or (
                "Primary Contact" if idx == 1 else "Secondary Contact"
            )
            entry = {
                "relation": rel,
                "phone": c.phone,
                "masked_name": mask_name(c.name),
            }
            if include_names:
                entry["id"] = idx
                entry["name"] = c.name
            contacts.append(entry)

    return contacts


# ── Public (no-auth) patient view ─────────────────────────────────────────────

class PublicPatientSerializer(serializers.ModelSerializer):
    """
    Returned by GET /api/public/<tag_token>/.
    Explicit WHITELIST only (never exclude) so new model fields cannot leak by default.

    Public access matrix:
    - blood_group (or "Confidential" if patient toggled off)
    - up to 2 emergency_contacts with relation + phone + masked_name
    - masked_name: patient's start letter ***** last letter (e.g. A*****e J*****n)
    - allergies ONLY if patient opted in (show_allergies == True)
    - conditions ONLY if patient opted in (show_conditions == True)
    Patient full name, photo, DOB, address, ABHA ID, insurance, and plain contact names
    MUST NEVER appear in this response.
    """

    blood_group = serializers.SerializerMethodField()
    emergency_contacts = serializers.SerializerMethodField()
    allergies = serializers.SerializerMethodField()
    conditions = serializers.SerializerMethodField()
    masked_name = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "blood_group",
            "emergency_contacts",
            "allergies",
            "conditions",
            "masked_name",
        ]

    def get_masked_name(self, obj) -> str:
        return mask_name(obj.full_name)

    def get_blood_group(self, obj):
        if hasattr(obj, "show_blood_group") and not obj.show_blood_group:
            return "Confidential"
        # Display blood group on emergency card only when chosen blood group matches proof report
        if not getattr(obj, "blood_group_verified", False) or obj.blood_group == "UNKNOWN":
            return None
        return obj.blood_group

    def get_emergency_contacts(self, obj):
        contacts = _resolve_contacts_list(obj, include_names=False)
        proxy_phones = self.context.get("proxy_phones")
        if proxy_phones:
            for idx, entry in enumerate(contacts):
                if idx in proxy_phones:
                    entry["phone"] = proxy_phones[idx]
        return contacts

    def get_allergies(self, obj):
        if not getattr(obj, "show_allergies", False):
            return None
        confirmed = [a.name for a in obj.structured_allergies.filter(status=Allergy.STATUS_CONFIRMED)]
        record_allergies = _collect_record_field(obj, "allergies")
        merged = []
        seen = set()
        for item in confirmed + [p.strip() for p in record_allergies.split(",") if p.strip()]:
            if item.lower() not in seen:
                seen.add(item.lower())
                merged.append(item)
        return ", ".join(merged) if merged else "None reported"

    def get_conditions(self, obj):
        if not getattr(obj, "show_conditions", False):
            return None
        return _collect_record_field(obj, "conditions") or "None reported"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Omit opt-in clinical fields entirely on the server when disabled
        if not getattr(instance, "show_allergies", False):
            data.pop("allergies", None)
        if not getattr(instance, "show_conditions", False):
            data.pop("conditions", None)
        return data


# ── Patient Uploaded Documents Serializer ────────────────────────────────────

class PatientDocumentSerializer(serializers.ModelSerializer):
    """
    Serializer for patient-uploaded medical reports, scans, and AI summaries.
    """
    file_name = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    extraction_summary = serializers.SerializerMethodField()

    class Meta:
        model = PatientDocument
        fields = [
            "id",
            "title",
            "doc_type",
            "file_type",
            "file_size",
            "file_name",
            "verification_status",
            "verified_at",
            "extraction_summary",
            "ai_summary",
            "highlighted_diseases",
            "detected_medications",
            "detected_allergies",
            "triage_level",
            "uploaded_at",
            "download_url",
        ]
        read_only_fields = [
            "id",
            "file_type",
            "file_size",
            "file_name",
            "verification_status",
            "verified_at",
            "extraction_summary",
            "ai_summary",
            "highlighted_diseases",
            "detected_medications",
            "detected_allergies",
            "triage_level",
            "uploaded_at",
            "download_url",
        ]

    def get_file_name(self, obj):
        import os
        return os.path.basename(obj.file.name) if obj.file else ""

    def get_extraction_summary(self, obj):
        raw = getattr(obj, "extraction_json", None) or {}
        if not isinstance(raw, dict) or not raw:
            return None
        return {
            "readable": raw.get("readable"),
            "blood_group": raw.get("blood_group"),
            "height_cm": raw.get("height_cm"),
            "weight_kg": raw.get("weight_kg"),
            "allergies": raw.get("allergies") or [],
        }

    def get_download_url(self, obj):
        tag_token = self.context.get("tag_token")
        if tag_token:
            return f"/api/records/{tag_token}/documents/{obj.pk}/download/"
        if self.context.get("me_download"):
            return f"/api/me/documents/{obj.pk}/download/"
        return f"/api/patient/documents/{obj.pk}/download/"


# ── Doctor-only full patient view ─────────────────────────────────────────────

class DoctorPatientSerializer(serializers.ModelSerializer):
    """
    Returned by GET /api/records/<tag_token>/.
    Verified doctor view:
    Shows everything in public view PLUS:
    patient photo (protected endpoint URL), identification marks, appearance description,
    complete medical history, admissions, and AI-analyzed uploaded documents.
    Never exposes internal tag_token.
    """

    name = serializers.CharField(source="full_name", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True, default="")
    last_name = serializers.CharField(source="user.last_name", read_only=True, default="")
    email = serializers.CharField(source="user.email", read_only=True, default="")
    photo = serializers.SerializerMethodField()
    medical_records = serializers.SerializerMethodField()
    admissions = serializers.SerializerMethodField()
    uploaded_documents = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "name",
            "first_name",
            "last_name",
            "email",
            "dob",
            "gender",
            "blood_group",
            "phone",
            "address",
            "city",
            "abha_id",
            "emergency_name_1",
            "emergency_relation_1",
            "emergency_phone_1",
            "emergency_name_2",
            "emergency_relation_2",
            "emergency_phone_2",
            "photo",
            "identification_marks",
            "appearance_notes",
            "medical_records",
            "admissions",
            "uploaded_documents",
            "tag_linked_at",
        ]

    def get_photo(self, obj):
        if not obj.photo:
            return None
        return f"/api/records/{obj.tag_token}/photo/"

    def get_medical_records(self, obj):
        records = obj.medical_records.all()
        return MedicalRecordSerializer(records, many=True).data

    def get_admissions(self, obj):
        admissions = obj.admissions.all()
        return PatientAdmissionSerializer(admissions, many=True).data

    def get_uploaded_documents(self, obj):
        docs = obj.uploaded_documents.all()
        return PatientDocumentSerializer(
            docs,
            many=True,
            context={"request": self.context.get("request"), "tag_token": obj.tag_token},
        ).data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        contacts = _resolve_contacts_list(instance, include_names=True)
        if len(contacts) > 0:
            data["emergency_name_1"] = contacts[0].get("name", "")
            data["emergency_relation_1"] = contacts[0].get("relation", "")
            data["emergency_phone_1"] = contacts[0].get("phone", "")
        if len(contacts) > 1:
            data["emergency_name_2"] = contacts[1].get("name", "")
            data["emergency_relation_2"] = contacts[1].get("relation", "")
            data["emergency_phone_2"] = contacts[1].get("phone", "")
        data["emergency_contacts"] = contacts
        from .models import decrypt_field
        if "identification_marks" in data:
            data["identification_marks"] = decrypt_field(data["identification_marks"])
        if "appearance_notes" in data:
            data["appearance_notes"] = decrypt_field(data["appearance_notes"])
        return data


# ── Medical Record ────────────────────────────────────────────────────────────

class MedicalRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicalRecord
        fields = [
            "id",
            "conditions",
            "allergies",
            "medications",
            "past_surgeries",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        from .models import decrypt_field
        if "notes" in data:
            data["notes"] = decrypt_field(data["notes"])
        if "past_surgeries" in data:
            data["past_surgeries"] = decrypt_field(data["past_surgeries"])
        return data


class MedicalRecordWriteSerializer(serializers.ModelSerializer):
    """Used by patients to create/update their own medical records."""

    class Meta:
        model = MedicalRecord
        fields = [
            "id",
            "conditions",
            "allergies",
            "medications",
            "past_surgeries",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def create(self, validated_data):
        # Patient is injected from the view; never from client payload.
        patient = self.context["patient"]
        return MedicalRecord.objects.create(patient=patient, **validated_data)


# ── Patient self-edit ─────────────────────────────────────────────────────────

class PatientSelfSerializer(serializers.ModelSerializer):
    """
    Used by a patient to read/update their own profile via /api/me/ and /api/patient/profile/.
    Allows managing emergency contacts, physical identification marks, appearance notes, and privacy settings.
    tag_token is read-only here; regeneration has its own dedicated security endpoint.
    """

    first_name = serializers.CharField(source="user.first_name", required=False)
    last_name = serializers.CharField(source="user.last_name", required=False)
    email = serializers.EmailField(source="user.email", required=False)
    photo = serializers.SerializerMethodField(read_only=True)
    blood_group_proof_url = serializers.SerializerMethodField(read_only=True)
    tag_token = serializers.CharField(read_only=True)
    nfc_id = serializers.CharField(read_only=True)
    tag_linked_at = serializers.DateTimeField(read_only=True)
    access_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)
    has_pin = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Patient
        fields = [
            "photo",
            "first_name",
            "last_name",
            "email",
            "dob",
            "gender",
            "blood_group",
            "blood_group_verified",
            "blood_group_verification_status",
            "blood_group_verified_at",
            "blood_group_proof_detected",
            "blood_group_proof_note",
            "blood_group_proof_url",
            "height_cm",
            "height_verification_status",
            "height_verified_at",
            "weight_kg",
            "weight_verification_status",
            "weight_verified_at",
            "phone",
            "address",
            "city",
            "abha_id",
            "emergency_name_1",
            "emergency_relation_1",
            "emergency_phone_1",
            "emergency_name_2",
            "emergency_relation_2",
            "emergency_phone_2",
            "identification_marks",
            "appearance_notes",
            "tag_token",
            "nfc_id",
            "tag_linked_at",
            "show_phone",
            "show_blood_group",
            "show_city",
            "show_allergies_summary",
            "show_allergies",
            "show_conditions",
            "is_tag_active",
            "access_pin",
            "has_pin",
        ]
        read_only_fields = [
            "photo",
            "blood_group_verified",
            "blood_group_verification_status",
            "blood_group_verified_at",
            "blood_group_proof_detected",
            "blood_group_proof_note",
            "blood_group_proof_url",
            "height_verification_status",
            "height_verified_at",
            "weight_verification_status",
            "weight_verified_at",
            "tag_token",
            "nfc_id",
            "tag_linked_at",
            "has_pin",
        ]

    def get_blood_group_proof_url(self, obj):
        if not obj.blood_group_proof:
            return None
        return "/api/me/blood-group-proof/"

    def get_has_pin(self, obj):
        return bool(obj.access_pin)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        from .models import decrypt_field
        if "identification_marks" in data:
            data["identification_marks"] = decrypt_field(data["identification_marks"])
        if "appearance_notes" in data:
            data["appearance_notes"] = decrypt_field(data["appearance_notes"])
        return data

    def get_photo(self, obj):
        if not obj.photo:
            return None
        return "/api/me/photo/"

    def validate_emergency_phone_1(self, value):
        if value:
            import re
            digits = re.sub(r"\D", "", str(value))
            if len(digits) < 7:
                raise serializers.ValidationError("Please provide a valid phone number (at least 7 digits).")
        return value

    def validate_emergency_phone_2(self, value):
        if value:
            import re
            digits = re.sub(r"\D", "", str(value))
            if len(digits) < 7:
                raise serializers.ValidationError("Please provide a valid phone number (at least 7 digits).")
        return value

    def update(self, instance, validated_data):
        user_data = validated_data.pop("user", {})
        if instance.user and user_data:
            user = instance.user
            for attr, value in user_data.items():
                setattr(user, attr, value)
            user.save(update_fields=list(user_data.keys()))

        blood_group_changed = (
            "blood_group" in validated_data
            and (validated_data["blood_group"] or "").strip().upper() != (instance.blood_group or "").strip().upper()
        )
        height_changed = "height_cm" in validated_data and validated_data["height_cm"] != instance.height_cm
        weight_changed = "weight_kg" in validated_data and validated_data["weight_kg"] != instance.weight_kg
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if height_changed:
            instance.height_verification_status = "self-reported"
            instance.height_verified_at = None
        if weight_changed:
            instance.weight_verification_status = "self-reported"
            instance.weight_verified_at = None

        if blood_group_changed:
            from django.utils import timezone as dj_tz
            new_bg = (instance.blood_group or "").strip().upper()
            detected = (instance.blood_group_proof_detected or "").strip().upper()
            if instance.blood_group_proof and detected:
                if new_bg != "UNKNOWN" and new_bg == detected:
                    instance.blood_group_verified = True
                    instance.blood_group_verification_status = "document-verified"
                    instance.blood_group_verified_at = instance.blood_group_verified_at or dj_tz.now()
                    instance.blood_group_proof_note = (
                        f"Verified: Proof report confirms {detected}, matching your selected blood group."
                    )
                else:
                    instance.blood_group_verified = False
                    instance.blood_group_verification_status = "needs review"
                    instance.blood_group_verified_at = None
                    instance.blood_group_proof_note = (
                        f"Mismatch: Proof report indicates {detected}, which does not match selected {new_bg}. Hidden from emergency card."
                    )
            else:
                instance.blood_group_verified = False
                instance.blood_group_verification_status = "self-reported"
                instance.blood_group_verified_at = None
                instance.blood_group_proof_note = (
                    "Upload a matching blood group lab report to display blood group on emergency card."
                )

        instance.save()

        # Keep emergency_contacts relation synced for backwards compatibility
        if instance.emergency_name_1 and instance.emergency_phone_1:
            rel_1 = (instance.emergency_relation_1 or "").strip() or "Primary Contact"
            c1 = instance.emergency_contacts.first()
            if c1:
                c1.name = instance.emergency_name_1
                c1.phone = instance.emergency_phone_1
                c1.relation = rel_1
                c1.save()
            else:
                instance.emergency_contacts.create(
                    name=instance.emergency_name_1,
                    phone=instance.emergency_phone_1,
                    relation=rel_1,
                )
        return instance


# Canonical alias as requested in specs
PatientMeSerializer = PatientSelfSerializer


# ── Access Log ────────────────────────────────────────────────────────────────

class AccessLogSerializer(serializers.ModelSerializer):
    accessor_name = serializers.SerializerMethodField()
    doctor_name = serializers.SerializerMethodField()
    device_name = serializers.SerializerMethodField()

    class Meta:
        model = AccessLog
        fields = [
            "id",
            "accessor_name",
            "doctor_name",
            "role",
            "purpose",
            "device_name",
            "timestamp",
            "ip_address",
            "identity_confirmed",
            "is_break_glass",
            "break_glass_reason",
            "latitude",
            "longitude",
        ]
        read_only_fields = fields

    def get_accessor_name(self, obj) -> str:
        if obj.doctor:
            name = obj.doctor.user.get_full_name() or obj.doctor.user.username
            return f"Dr. {name}"
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        return "Verified Staff"

    def get_doctor_name(self, obj) -> str:
        if obj.doctor:
            return obj.doctor.user.get_full_name() or obj.doctor.user.username
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        return "Verified Staff"

    def get_device_name(self, obj) -> str:
        if obj.device:
            return obj.device.device_name or obj.device.device_id[:16]
        if obj.role in ("receptionist", "claims_officer", "patient", "admin"):
            return f"{obj.role.replace('_', ' ').title()} Portal"
        return "Emergency Station"


# ── Scan Alert ────────────────────────────────────────────────────────────────

class ScanAlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScanAlert
        fields = [
            "id",
            "timestamp",
            "ip_address",
            "recipient_name",
            "recipient_phone",
            "alert_message",
            "is_delivered",
            "latitude",
            "longitude",
        ]
        read_only_fields = fields


# ── Doctor profile ────────────────────────────────────────────────────────────

class DoctorSerializer(serializers.ModelSerializer):
    """
    Doctor reads their own profile.
    is_verified is read-only from the doctor's perspective — only admin can
    change it via Django admin.
    """

    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)

    class Meta:
        model = Doctor
        fields = [
            "first_name",
            "last_name",
            "email",
            "license_no",
            "is_verified",
            "is_approved",
            "licence_verified",
        ]
        read_only_fields = fields


class DoctorDeviceSerializer(serializers.ModelSerializer):
    """Registered devices associated with the doctor."""

    class Meta:
        model = DoctorDevice
        fields = [
            "id",
            "device_id",
            "device_name",
            "is_revoked",
            "registered_at",
            "last_used_at",
        ]
        read_only_fields = fields


# ── User Registration ─────────────────────────────────────────────────────────

class UserRegistrationSerializer(serializers.Serializer):
    """
    Creates a Django User + the appropriate profile (Patient or Doctor).
    Password is write-only and is set via set_password (hashed, never stored
    in plain text).
    """

    ROLE_CHOICES = ["patient", "doctor"]

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    role = serializers.ChoiceField(choices=ROLE_CHOICES)
    phone = serializers.CharField(max_length=24, required=False, allow_blank=True, default="")
    phone_otp = serializers.CharField(max_length=10, required=False, allow_blank=True, write_only=True, default="")

    # Doctor-specific
    license_no = serializers.CharField(max_length=100, required=False, allow_blank=True)
    licence_document = serializers.FileField(required=False, allow_null=True, write_only=True)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return value

    def validate_email(self, value):
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_phone(self, value):
        raw = (value or "").strip()
        if not raw:
            return ""
        norm = normalize_e164(raw)
        if not norm:
            raise serializers.ValidationError("Please enter a valid WhatsApp phone number (10 digits or +country code).")
        if UserRecoveryPhone.objects.filter(phone=norm, is_verified=True).exists():
            raise serializers.ValidationError("This WhatsApp number is already registered and verified with another account.")
        return norm

    def validate(self, data):
        if data.get("role") == "doctor" and not data.get("license_no"):
            raise serializers.ValidationError(
                {"license_no": "License number is required for doctor registration."}
            )
        if (data.get("phone_otp") or "").strip() and not (data.get("phone") or "").strip():
            raise serializers.ValidationError(
                {"phone": "WhatsApp phone number is required when verifying an OTP."}
            )
        return data

    def create(self, validated_data):
        role = validated_data.pop("role")
        license_no = validated_data.pop("license_no", "")
        licence_document = validated_data.pop("licence_document", None)
        phone = (validated_data.pop("phone", "") or "").strip()
        phone_otp = (validated_data.pop("phone_otp", "") or "").strip()
        password = validated_data.pop("password")

        with transaction.atomic():
            verified = False
            if phone and phone_otp:
                ok, err_msg = WhatsAppOTPChallenge.verify_and_consume(
                    phone=phone,
                    purpose=WhatsAppOTPChallenge.PURPOSE_VERIFY_PHONE,
                    raw_otp=phone_otp,
                    user=None,
                )
                if not ok:
                    raise serializers.ValidationError({"phone_otp": err_msg})
                verified = True

            user = User(
                username=validated_data["username"],
                email=validated_data["email"],
                first_name=validated_data.get("first_name", ""),
                last_name=validated_data.get("last_name", ""),
            )
            user.set_password(password)
            user.save()

            if role == "patient":
                Patient.objects.create(user=user, phone=phone)
            elif role == "doctor":
                # is_verified and licence_verified default to False — admin must approve.
                Doctor.objects.create(
                    user=user,
                    license_no=license_no,
                    licence_document=licence_document,
                )

            if phone:
                UserRecoveryPhone.objects.create(
                    user=user,
                    phone=phone,
                    is_verified=verified,
                    verified_at=timezone.now() if verified else None,
                )

        return user


# ── Phase 6: Insurance & Claims Serializers ───────────────────────────────────

class InsuranceCompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = InsuranceCompany
        fields = ["id", "name", "code", "email", "phone", "is_active"]


class InsurancePlanSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_code = serializers.CharField(source="company.code", read_only=True)

    class Meta:
        model = InsurancePlan
        fields = [
            "id",
            "company",
            "company_name",
            "company_code",
            "name",
            "coverage_percentage",
            "co_pay_percentage",
            "max_coverage_limit",
            "room_rent_sublimit",
            "icu_sublimit",
        ]


class PatientPolicySerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    company_name = serializers.CharField(source="plan.company.name", read_only=True)
    company_code = serializers.CharField(source="plan.company.code", read_only=True)
    coverage_percentage = serializers.DecimalField(source="plan.coverage_percentage", max_digits=5, decimal_places=2, read_only=True)
    co_pay_percentage = serializers.DecimalField(source="plan.co_pay_percentage", max_digits=5, decimal_places=2, read_only=True)
    max_coverage_limit = serializers.DecimalField(source="plan.max_coverage_limit", max_digits=12, decimal_places=2, read_only=True)
    room_rent_sublimit = serializers.DecimalField(source="plan.room_rent_sublimit", max_digits=10, decimal_places=2, read_only=True)
    icu_sublimit = serializers.DecimalField(source="plan.icu_sublimit", max_digits=10, decimal_places=2, read_only=True)
    patient_name = serializers.SerializerMethodField()

    class Meta:
        model = PatientPolicy
        fields = [
            "id",
            "patient",
            "patient_name",
            "plan",
            "plan_name",
            "company_name",
            "company_code",
            "policy_number",
            "coverage_percentage",
            "co_pay_percentage",
            "max_coverage_limit",
            "room_rent_sublimit",
            "icu_sublimit",
            "valid_from",
            "valid_to",
            "is_active",
        ]

    def get_patient_name(self, obj):
        return f"{obj.patient.user.first_name} {obj.patient.user.last_name}".strip() or obj.patient.user.username


class BillItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillItem
        fields = ["id", "bill", "description", "category", "origin", "amount", "is_covered"]
        read_only_fields = ["bill"]


class BillSerializer(serializers.ModelSerializer):
    items = BillItemSerializer(many=True, read_only=True)

    class Meta:
        model = Bill
        fields = [
            "id",
            "admission",
            "total_amount",
            "non_payable_amount",
            "status",
            "confirmed_at",
            "changed_after_confirmation",
            "dispute_note",
            "rejection_reason",
            "items",
            "created_at",
        ]
        read_only_fields = ["total_amount", "non_payable_amount", "confirmed_at", "created_at"]


class ClaimSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="insurance_company.name", read_only=True)
    company_code = serializers.CharField(source="insurance_company.code", read_only=True)
    policy_number = serializers.CharField(source="policy.policy_number", read_only=True)

    class Meta:
        model = Claim
        fields = [
            "id",
            "bill",
            "insurance_company",
            "company_name",
            "company_code",
            "policy",
            "policy_number",
            "claimed_amount",
            "eligible_amount",
            "co_pay_amount",
            "settlement_amount",
            "status",
            "claim_reference_number",
            "officer_notes",
            "created_at",
            "updated_at",
        ]


class AdmissionSerializer(serializers.ModelSerializer):
    patient_name = serializers.SerializerMethodField()
    doctor_name = serializers.SerializerMethodField()
    bill = BillSerializer(read_only=True)
    claim = serializers.SerializerMethodField()
    patient_policies = serializers.SerializerMethodField()

    class Meta:
        model = Admission
        fields = [
            "id",
            "patient",
            "patient_name",
            "doctor",
            "doctor_name",
            "admission_date",
            "discharge_date",
            "diagnosis",
            "treatment",
            "status",
            "bill",
            "claim",
            "patient_policies",
        ]
        read_only_fields = ["admission_date"]

    def get_patient_name(self, obj):
        return f"{obj.patient.user.first_name} {obj.patient.user.last_name}".strip() or obj.patient.user.username

    def get_doctor_name(self, obj):
        if obj.doctor:
            return f"Dr. {obj.doctor.user.get_full_name() or obj.doctor.user.username}"
        return None

    def get_claim(self, obj):
        if hasattr(obj, "bill") and hasattr(obj.bill, "claim"):
            return ClaimSerializer(obj.bill.claim).data
        return None

    def get_patient_policies(self, obj):
        if not obj.patient_id:
            return []
        policies = obj.patient.policies.filter(is_active=True).select_related("plan__company")
        return PatientPolicySerializer(policies, many=True).data


class ClaimsOfficerClaimSerializer(serializers.ModelSerializer):
    """
    Tailored serializer for insurance claims adjusters.
    Strict Data Minimization:
    - Exposes admission diagnosis, treatment protocol, itemized charges, and plan rules.
    - NEVER exposes full lifetime MedicalRecord history, address, or NFC tag tokens.
    """
    company_name = serializers.CharField(source="insurance_company.name", read_only=True)
    company_code = serializers.CharField(source="insurance_company.code", read_only=True)
    policy_number = serializers.CharField(source="policy.policy_number", read_only=True)
    plan_details = InsurancePlanSerializer(source="policy.plan", read_only=True)

    patient_name = serializers.SerializerMethodField()
    patient_summary = serializers.SerializerMethodField()
    clinical_episode = serializers.SerializerMethodField()
    bill_details = serializers.SerializerMethodField()
    calculated_payout = serializers.SerializerMethodField()

    class Meta:
        model = Claim
        fields = [
            "id",
            "claim_reference_number",
            "status",
            "company_name",
            "company_code",
            "policy_number",
            "plan_details",
            "claimed_amount",
            "eligible_amount",
            "co_pay_amount",
            "settlement_amount",
            "officer_notes",
            "created_at",
            "updated_at",
            "patient_name",
            "patient_summary",
            "clinical_episode",
            "bill_details",
            "calculated_payout",
        ]

    def get_patient_name(self, obj):
        patient = obj.policy.patient
        return f"{patient.user.first_name} {patient.user.last_name}".strip() or patient.user.username

    def get_patient_summary(self, obj):
        patient = obj.policy.patient
        return {
            "name": f"{patient.user.first_name} {patient.user.last_name}".strip() or patient.user.username,
        }

    def get_clinical_episode(self, obj):
        adm = obj.bill.admission
        return {
            "admission_id": adm.id,
            "diagnosis": adm.diagnosis,
            "treatment": adm.treatment,
            "admission_date": adm.admission_date,
            "discharge_date": adm.discharge_date,
            "doctor_name": f"Dr. {adm.doctor.user.get_full_name() or adm.doctor.user.username}" if adm.doctor else "Unassigned",
        }

    def get_bill_details(self, obj):
        bill = obj.bill
        return {
            "bill_id": bill.id,
            "total_amount": bill.total_amount,
            "non_payable_amount": bill.non_payable_amount,
            "status": bill.status,
            "items": BillItemSerializer(bill.items.all(), many=True).data,
        }

    def get_calculated_payout(self, obj):
        return obj.calculate_payout()


class PatientAdmissionSerializer(serializers.ModelSerializer):
    """
    Patient self-service view of their hospital admission, itemized bill,
    insurance claim status, and final amount owed.
    """
    doctor_name = serializers.SerializerMethodField()
    bill = serializers.SerializerMethodField()
    claim = serializers.SerializerMethodField()
    patient_balance = serializers.SerializerMethodField()

    class Meta:
        model = Admission
        fields = [
            "id",
            "admission_date",
            "discharge_date",
            "diagnosis",
            "treatment",
            "status",
            "doctor_name",
            "bill",
            "claim",
            "patient_balance",
        ]

    def get_doctor_name(self, obj):
        if obj.doctor:
            return f"Dr. {obj.doctor.user.get_full_name() or obj.doctor.user.username}"
        return None

    def get_bill(self, obj):
        if hasattr(obj, "bill"):
            return BillSerializer(obj.bill).data
        return None

    def get_claim(self, obj):
        if hasattr(obj, "bill") and hasattr(obj.bill, "claim"):
            c = obj.bill.claim
            return {
                "id": c.id,
                "claim_reference_number": c.claim_reference_number,
                "status": c.status,
                "insurance_company_name": c.insurance_company.name,
                "insurance_company_code": c.insurance_company.code,
                "policy_number": c.policy.policy_number,
                "claimed_amount": c.claimed_amount,
                "eligible_amount": c.eligible_amount,
                "co_pay_amount": c.co_pay_amount,
                "settlement_amount": c.settlement_amount,
                "officer_notes": c.officer_notes,
                "updated_at": c.updated_at,
            }
        return None

    def get_patient_balance(self, obj):
        if hasattr(obj, "bill"):
            total = Decimal(str(obj.bill.total_amount))
            settled = Decimal("0.00")
            if hasattr(obj.bill, "claim"):
                settled = Decimal(str(obj.bill.claim.settlement_amount))
            balance = max(Decimal("0.00"), total - settled)
            return str(balance.quantize(Decimal("0.01")))
        return "0.00"


# ── Role-Scoped Protected Tag Profile Serializers ────────────────────────────

class ReceptionistProtectedProfileSerializer(serializers.ModelSerializer):
    """
    Verified receptionist access via GET /api/tags/<tag_token>/profile/:
    Returns ONLY patient name and admission/billing details.
    Excludes photo, full medical history, DOB, address, ABHA ID, and physical marks.
    """
    role = serializers.SerializerMethodField()
    name = serializers.CharField(source="full_name", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True, default="")
    last_name = serializers.CharField(source="user.last_name", read_only=True, default="")
    admissions = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "role",
            "name",
            "first_name",
            "last_name",
            "admissions",
        ]

    def get_role(self, obj) -> str:
        return "receptionist"

    def get_admissions(self, obj):
        result = []
        for adm in obj.admissions.select_related("doctor", "doctor__user", "bill").prefetch_related("bill__items").all():
            bill_data = None
            claim_data = None
            if hasattr(adm, "bill"):
                bill_data = BillSerializer(adm.bill).data
                if hasattr(adm.bill, "claim"):
                    c = adm.bill.claim
                    claim_data = {
                        "id": c.id,
                        "claim_reference_number": c.claim_reference_number,
                        "status": c.status,
                        "insurance_company_code": c.insurance_company.code,
                        "policy_number": c.policy.policy_number,
                        "claimed_amount": c.claimed_amount,
                        "settlement_amount": c.settlement_amount,
                    }
            result.append({
                "id": adm.id,
                "admission_date": adm.admission_date,
                "discharge_date": adm.discharge_date,
                "status": adm.status,
                "doctor_name": (
                    f"Dr. {adm.doctor.user.get_full_name() or adm.doctor.user.username}"
                    if adm.doctor
                    else None
                ),
                "bill": bill_data,
                "claim": claim_data,
            })
        return result


class ClaimsOfficerProtectedProfileSerializer(serializers.ModelSerializer):
    """
    Verified claims officer access via GET /api/tags/<tag_token>/profile/:
    Returns ONLY patient name plus bill, admission diagnosis, and treatment needed
    for claims belonging to the officer's insurance company.
    Strictly NO photo, NO full medical history, NO DOB/address/ABHA ID/contacts.
    """
    role = serializers.SerializerMethodField()
    name = serializers.CharField(source="full_name", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True, default="")
    last_name = serializers.CharField(source="user.last_name", read_only=True, default="")
    claims = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "role",
            "name",
            "first_name",
            "last_name",
            "claims",
        ]

    def get_role(self, obj) -> str:
        return "claims_officer"

    def get_claims(self, obj):
        officer = self.context.get("claims_officer")
        if not officer:
            return []
        qs = Claim.objects.filter(
            policy__patient=obj,
            insurance_company=officer.company,
        ).select_related("bill", "bill__admission", "policy").prefetch_related("bill__items")
        items = []
        for c in qs:
            adm = c.bill.admission
            items.append({
                "id": c.id,
                "claim_reference_number": c.claim_reference_number,
                "status": c.status,
                "policy_number": c.policy.policy_number,
                "diagnosis": adm.diagnosis,
                "treatment": adm.treatment,
                "admission_date": adm.admission_date,
                "discharge_date": adm.discharge_date,
                "claimed_amount": c.claimed_amount,
                "eligible_amount": c.eligible_amount,
                "co_pay_amount": c.co_pay_amount,
                "settlement_amount": c.settlement_amount,
                "bill": BillSerializer(c.bill).data,
            })
        return items


class PatientProtectedProfileSerializer(serializers.ModelSerializer):
    """Protected self/admin identity summary on GET /api/tags/<tag_token>/profile/."""
    role = serializers.SerializerMethodField()
    name = serializers.CharField(source="full_name", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True, default="")
    last_name = serializers.CharField(source="user.last_name", read_only=True, default="")
    emergency_contacts = serializers.SerializerMethodField()
    allergies = serializers.SerializerMethodField()
    conditions = serializers.SerializerMethodField()

    class Meta:
        model = Patient
        fields = [
            "role",
            "name",
            "first_name",
            "last_name",
            "blood_group",
            "emergency_contacts",
            "allergies",
            "conditions",
            "show_blood_group",
            "show_allergies",
            "show_conditions",
            "is_tag_active",
        ]

    def get_role(self, obj) -> str:
        return self.context.get("viewer_role", "patient")

    def get_emergency_contacts(self, obj):
        return _resolve_contacts_list(obj, include_names=True)

    def get_allergies(self, obj):
        return _collect_record_field(obj, "allergies") or "None reported"

    def get_conditions(self, obj):
        return _collect_record_field(obj, "conditions") or "None reported"


# ── Phase 14 Face Biometric Authentication Serializers ──────────────────────
from .face_views import (
    DoctorLoginSerializer,
    DoctorFaceEnrollSerializer,
    DoctorFaceVerifySerializer,
)


class ClinicalVisitSerializer(serializers.ModelSerializer):
    doctor_name = serializers.SerializerMethodField()
    prescriptions = serializers.SerializerMethodField()

    class Meta:
        model = ClinicalVisit
        fields = [
            "id",
            "visit_date",
            "doctor_name",
            "symptoms",
            "diagnosis",
            "treatment",
            "notes",
            "consultation_type",
            "ordered_xrays",
            "checkup_completed",
            "patient_confirmed",
            "prescriptions",
        ]

    def get_doctor_name(self, obj) -> str:
        if obj.doctor and obj.doctor.user:
            name = obj.doctor.user.get_full_name() or obj.doctor.user.username
            return f"Dr. {name}"
        return obj.doctor_name or "Attending Physician"

    def get_prescriptions(self, obj):
        return PrescriptionSerializer(obj.prescriptions.all(), many=True).data


class AllergySerializer(serializers.ModelSerializer):
    source_label = serializers.CharField(read_only=True)
    document_id = serializers.IntegerField(source="document.id", read_only=True, allow_null=True)
    document_title = serializers.SerializerMethodField()

    class Meta:
        model = Allergy
        fields = [
            "id",
            "name",
            "source",
            "source_label",
            "status",
            "document_id",
            "document_title",
            "added_at",
        ]

    def get_document_title(self, obj) -> str | None:
        if obj.document:
            return obj.document.title or obj.document.doc_type
        return None


_EMPTY_ALLERGY_TOKENS = {"", "none", "none reported", "no known allergies", "nka", "n/a", "nil"}


def collect_patient_allergies(patient: Patient, include_pending: bool = True) -> list[dict]:
    """Return deduplicated allergies across structured entries, uploaded reports, and medical records."""
    structured_qs = (
        patient.structured_allergies.select_related("document").exclude(status=Allergy.STATUS_REJECTED)
        if include_pending
        else patient.structured_allergies.select_related("document").filter(status=Allergy.STATUS_CONFIRMED)
    )
    items = list(AllergySerializer(structured_qs, many=True).data)
    seen_lower = {
        str(entry.get("name", "")).strip().lower()
        for entry in items
        if entry.get("name")
    }
    rejected_lower = {
        str(n).strip().lower()
        for n in patient.structured_allergies.filter(status=Allergy.STATUS_REJECTED).values_list("name", flat=True)
        if n
    }

    def _append_unstructured(raw_name, *, entry_id: str, source: str, source_label: str, entry_status: str, doc=None):
        clean_name = str(raw_name or "").strip()
        key = clean_name.lower()
        if key in _EMPTY_ALLERGY_TOKENS or key in seen_lower or key in rejected_lower:
            return
        seen_lower.add(key)
        dt = (doc.verified_at or doc.uploaded_at) if doc else None
        items.append(
            {
                "id": entry_id,
                "name": clean_name,
                "source": source,
                "source_label": source_label,
                "status": entry_status,
                "document_id": doc.id if doc else None,
                "document_title": (doc.title or doc.doc_type) if doc else "Patient Medical Record",
                "added_at": dt.isoformat() if dt else None,
            }
        )

    for doc in patient.uploaded_documents.all():
        candidates = list(doc.detected_allergies or [])
        if isinstance(doc.extraction_json, dict) and isinstance(doc.extraction_json.get("allergies"), list):
            candidates.extend(doc.extraction_json["allergies"])
        doc_status = doc.verification_status or "needs review"
        doc_source_label = "document-verified" if doc_status == "document-verified" else "document-detected"
        for idx, raw_name in enumerate(candidates):
            _append_unstructured(
                raw_name,
                entry_id=f"doc-{doc.id}-{idx}",
                source=Allergy.SOURCE_DOCUMENT,
                source_label=doc_source_label,
                entry_status=doc_status,
                doc=doc,
            )

    for idx, raw_name in enumerate(_collect_record_field(patient, "allergies").split(",")):
        _append_unstructured(
            raw_name,
            entry_id=f"rec-{idx}",
            source="self-reported",
            source_label="self-reported",
            entry_status="self-reported",
        )

    return items


class PendingChangeSerializer(serializers.ModelSerializer):
    document_id = serializers.IntegerField(source="document.id", read_only=True, allow_null=True)
    document_title = serializers.SerializerMethodField()

    class Meta:
        model = PendingChange
        fields = [
            "id",
            "field",
            "old_value",
            "new_value",
            "source",
            "document_id",
            "document_title",
            "status",
            "created_at",
            "resolved_at",
        ]

    def get_document_title(self, obj) -> str | None:
        if obj.document:
            return obj.document.title or obj.document.doc_type
        return None


class PatientAccessHistorySerializer(serializers.ModelSerializer):
    """Feature 1 Section 5: role, purpose, timestamp — never staff member's name."""

    class Meta:
        model = AccessLog
        fields = ["id", "role", "purpose", "timestamp"]
        read_only_fields = fields


class PrescriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prescription
        fields = ["id", "drug", "dose", "frequency", "duration"]


class VerificationCheckSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(read_only=True)

    class Meta:
        model = VerificationCheck
        fields = [
            "id",
            "status",
            "status_label",
            "details_json",
            "identity_confirmed",
            "flagged_for_admin",
            "checked_at",
        ]


class DoctorVisitSerializer(serializers.ModelSerializer):
    doctor_name = serializers.SerializerMethodField()
    prescriptions = PrescriptionSerializer(many=True, read_only=True)
    verification_check = VerificationCheckSerializer(read_only=True)
    bill = serializers.SerializerMethodField()

    class Meta:
        model = ClinicalVisit
        fields = [
            "id",
            "visit_date",
            "doctor_name",
            "symptoms",
            "diagnosis",
            "treatment",
            "notes",
            "consultation_type",
            "ordered_xrays",
            "checkup_completed",
            "patient_confirmed",
            "prescriptions",
            "verification_check",
            "bill",
        ]

    def get_doctor_name(self, obj) -> str:
        if obj.doctor and obj.doctor.user:
            name = obj.doctor.user.get_full_name() or obj.doctor.user.username
            return f"Dr. {name}"
        return obj.doctor_name or "Attending Physician"

    def get_bill(self, obj):
        bill = getattr(obj, "visit_bill", None)
        if not bill:
            return None
        return {
            "id": bill.pk,
            "status": bill.status,
            "total_amount": str(bill.total_amount),
            "confirmation_flag": "confirmed" if obj.patient_confirmed else "visit not yet confirmed by patient",
            "items": BillItemSerializer(bill.items.all(), many=True).data,
            "rejection_reason": bill.rejection_reason,
        }


class InsurerSubmissionSerializer(serializers.ModelSerializer):
    review_status = serializers.SerializerMethodField()
    decision_reason = serializers.SerializerMethodField()

    class Meta:
        model = InsurerSubmission
        fields = [
            "id",
            "claim_reference",
            "status",
            "more_info_message",
            "review_status",
            "decision_reason",
            "sent_at",
            "response_json",
            "created_at",
        ]
        read_only_fields = fields

    def get_review_status(self, obj) -> str:
        review = getattr(obj, "claim_review", None)
        return review.status if review else obj.status

    def get_decision_reason(self, obj) -> str:
        review = getattr(obj, "claim_review", None)
        decision = getattr(review, "decision", None) if review else None
        if not decision:
            return ""
        return decision.note or decision.get_reason_code_display() or decision.reason_code


class ClaimConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClaimConsent
        fields = ["id", "agreed", "decided_at"]
        read_only_fields = fields


class NotificationSerializer(serializers.ModelSerializer):
    bill_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Notification
        fields = ["id", "type", "bill_id", "message", "read", "created_at"]
        read_only_fields = fields


class BedSerializer(serializers.ModelSerializer):
    ward_name = serializers.CharField(source="ward.name", read_only=True)
    active_admission = serializers.SerializerMethodField()

    class Meta:
        model = Bed
        fields = ["id", "ward", "ward_name", "label", "status", "active_admission", "updated_at"]

    def get_active_admission(self, obj):
        adm = next((a for a in obj.admissions.all() if a.status == "ADMITTED"), None)
        if not adm:
            return None
        return {
            "id": adm.pk,
            "patient_name": adm.patient.full_name,
            "admitted_at": adm.admission_date,
            "bill_id": getattr(adm, "bill", None).pk if hasattr(adm, "bill") else None,
        }


class WardSerializer(serializers.ModelSerializer):
    beds = BedSerializer(many=True, read_only=True)

    class Meta:
        model = Ward
        fields = ["id", "name", "beds"]


class BillingQueueSerializer(serializers.ModelSerializer):
    """
    Receptionist sees ONLY billing necessities — patient name,
    visit/admission date, bill items & amount, diagnosis, treatment. ZERO photo or full history.
    """

    visit_id = serializers.IntegerField(source="visit.id", read_only=True, allow_null=True)
    admission_id = serializers.IntegerField(source="admission.id", read_only=True, allow_null=True)
    bed_label = serializers.SerializerMethodField()
    patient_name = serializers.SerializerMethodField()
    visit_date = serializers.SerializerMethodField()
    diagnosis = serializers.SerializerMethodField()
    treatment = serializers.SerializerMethodField()
    patient_confirmed = serializers.SerializerMethodField()
    confirmation_flag = serializers.SerializerMethodField()
    verification_status = serializers.SerializerMethodField()
    items = BillItemSerializer(many=True, read_only=True)
    insurer_submission = InsurerSubmissionSerializer(read_only=True)
    claim_consent = ClaimConsentSerializer(read_only=True)

    class Meta:
        model = Bill
        fields = [
            "id",
            "visit_id",
            "admission_id",
            "bed_label",
            "patient_name",
            "visit_date",
            "diagnosis",
            "treatment",
            "patient_confirmed",
            "confirmation_flag",
            "verification_status",
            "status",
            "total_amount",
            "items",
            "confirmed_at",
            "changed_after_confirmation",
            "dispute_note",
            "rejection_reason",
            "approved_at",
            "created_at",
            "claim_consent",
            "insurer_submission",
        ]
        read_only_fields = fields

    def get_bed_label(self, obj) -> str | None:
        if obj.admission_id and obj.admission.bed_id:
            return f"{obj.admission.bed.ward.name} / {obj.admission.bed.label}"
        return None

    def get_patient_name(self, obj) -> str:
        patient = obj.visit.patient if obj.visit_id else (obj.admission.patient if obj.admission_id else None)
        return patient.full_name if patient and patient.user else ""

    def get_visit_date(self, obj):
        if obj.visit_id:
            return obj.visit.visit_date
        if obj.admission_id:
            return obj.admission.admission_date
        return obj.created_at

    def get_diagnosis(self, obj) -> str:
        if obj.visit_id:
            return obj.visit.diagnosis
        if obj.admission_id:
            return obj.admission.diagnosis
        return ""

    def get_treatment(self, obj) -> str:
        if obj.visit_id:
            return obj.visit.treatment
        if obj.admission_id:
            return obj.admission.treatment
        return ""

    def get_patient_confirmed(self, obj) -> bool:
        if obj.confirmed_at is not None:
            return True
        return bool(obj.visit_id and obj.visit.patient_confirmed)

    def get_confirmation_flag(self, obj) -> str:
        if obj.changed_after_confirmation and not obj.confirmed_at:
            return "changed after confirmation"
        if obj.confirmed_at is not None or (obj.visit_id and obj.visit.patient_confirmed):
            return "confirmed"
        return "visit not yet confirmed by patient"

    def get_verification_status(self, obj) -> str:
        if obj.visit_id:
            vc = getattr(obj.visit, "verification_check", None)
            if vc:
                return vc.status_label
        return "verified against record" if obj.admission_id else "needs review"


class PatientBillSerializer(BillingQueueSerializer):
    """Patient-facing combined bill view with item origins, consent, and insurer status."""
    pass


class AIClaimCheckSerializer(serializers.ModelSerializer):
    """Advisory AI suggestion only — never represents a final insurer decision."""

    class Meta:
        model = AIClaimCheck
        fields = [
            "id",
            "flags_json",
            "recommendation",
            "confidence",
            "model_name",
            "ai_status",
            "checked_at",
        ]
        read_only_fields = fields


class ReviewDecisionSerializer(serializers.ModelSerializer):
    reviewer_id = serializers.IntegerField(source="reviewer.id", read_only=True)

    class Meta:
        model = ReviewDecision
        fields = [
            "id",
            "reviewer_id",
            "decision",
            "reason_code",
            "note",
            "ai_overridden",
            "decided_at",
        ]
        read_only_fields = fields


class ClaimReviewQueueSerializer(serializers.ModelSerializer):
    """Incoming claims queue item for the simulated insurer reviewer."""

    claim_reference = serializers.CharField(source="submission.claim_reference", read_only=True)
    bill_total = serializers.SerializerMethodField()
    submitted_date = serializers.DateTimeField(source="submission.sent_at", read_only=True)
    ai_recommendation = serializers.SerializerMethodField()
    ai_status = serializers.SerializerMethodField()

    class Meta:
        model = ClaimReview
        fields = [
            "id",
            "claim_reference",
            "bill_total",
            "submitted_date",
            "ai_recommendation",
            "ai_status",
            "status",
            "received_at",
        ]
        read_only_fields = fields

    def get_bill_total(self, obj) -> str:
        bill_data = (obj.submission.payload_json or {}).get("bill") or {}
        return str(bill_data.get("total_amount") or obj.submission.bill.total_amount)

    def get_ai_recommendation(self, obj) -> str | None:
        ai_check = getattr(obj, "ai_check", None)
        return ai_check.recommendation if ai_check else None

    def get_ai_status(self, obj) -> str | None:
        ai_check = getattr(obj, "ai_check", None)
        return ai_check.ai_status if ai_check else None


class ClaimReviewDetailSerializer(serializers.ModelSerializer):
    """
    Strict claim-payload-only detail view for the simulated insurer reviewer.
    Exposes ONLY: patient_identifier, bill (with items & origin), diagnosis, treatment,
    AI suggestion, and human decision. NEVER exposes photo, history, allergies,
    access history, or patient contact details.
    """

    claim_reference = serializers.CharField(source="submission.claim_reference", read_only=True)
    submitted_date = serializers.DateTimeField(source="submission.sent_at", read_only=True)
    payload = serializers.SerializerMethodField()
    ai_suggestion = AIClaimCheckSerializer(source="ai_check", read_only=True)
    decision = ReviewDecisionSerializer(read_only=True)

    class Meta:
        model = ClaimReview
        fields = [
            "id",
            "claim_reference",
            "status",
            "submitted_date",
            "received_at",
            "more_info_message",
            "payload",
            "ai_suggestion",
            "decision",
        ]
        read_only_fields = fields

    def get_payload(self, obj) -> dict:
        from .insurer_claim_service import sanitize_claim_payload

        return sanitize_claim_payload(obj.submission.payload_json or {})
