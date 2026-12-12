"""
Models for the NFC Medical ID application.

Design notes:
- tag_token uses secrets.token_urlsafe(16) → 128-bit entropy, URL-safe base64.
  This makes brute-force enumeration computationally infeasible.
- Doctor.is_verified defaults to False; only admins can flip it to True.
- AccessLog is append-only; no update/delete permissions in any view.
- MedicalRecord stores a point-in-time snapshot; history is the full queryset
  ordered by created_at descending.
"""

import hashlib
import hmac
import secrets
from decimal import Decimal
from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.db import IntegrityError, models, transaction
from django.utils import timezone


VERIFICATION_STATUS_CHOICES = [
    ("self-reported", "Self-Reported"),
    ("document-verified", "Document-Verified"),
    ("needs review", "Needs Review"),
]


def _get_fernet() -> Fernet:
    """Return a Fernet cipher keyed from settings.FACE_ENCRYPTION_KEY or SECRET_KEY hash."""
    from django.conf import settings
    key = getattr(settings, "FACE_ENCRYPTION_KEY", None)
    if not key:
        import base64
        import hashlib
        raw = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
        key = base64.urlsafe_b64encode(raw)
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_field(plaintext: str) -> str:
    """Zero-knowledge AES storage: encrypt plaintext string if not already encrypted."""
    if not plaintext or plaintext.startswith("enc:"):
        return plaintext
    f = _get_fernet()
    token = f.encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"enc:{token}"


def decrypt_field(ciphertext: str) -> str:
    """Decrypt field if prefixed with enc:; gracefully fallback to plaintext for legacy rows."""
    if not ciphertext or not ciphertext.startswith("enc:"):
        return ciphertext
    try:
        f = _get_fernet()
        token = ciphertext[4:]
        return f.decrypt(token.encode("ascii")).decode("utf-8")
    except Exception:
        return ciphertext


class EncryptedTextField(models.TextField):
    """Zero-knowledge AES storage field. Encrypts on db write, decrypts on db read."""

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        return decrypt_field(value)

    def to_python(self, value):
        if value is None:
            return value
        return decrypt_field(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return value
        return encrypt_field(value)


def _generate_tag_token() -> str:
    """
    Generate a cryptographically random, URL-safe token.
    22 characters of base64url ≈ 128 bits of entropy.
    Never sequential, never predictable.
    """
    return secrets.token_urlsafe(16)


class Patient(models.Model):
    """One-to-one extension of Django's User model for patient-role accounts."""

    BLOOD_GROUP_CHOICES = [
        ("A+", "A+"),
        ("A-", "A-"),
        ("B+", "B+"),
        ("B-", "B-"),
        ("AB+", "AB+"),
        ("AB-", "AB-"),
        ("O+", "O+"),
        ("O-", "O-"),
        ("UNKNOWN", "Unknown"),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="patient_profile",
        null=True,
        blank=True,
    )
    photo = models.ImageField(
        upload_to="patient_photos/",
        blank=True,
        null=True,
        help_text="Patient identification photo for doctor identity confirmation.",
    )
    # Direct Emergency Contacts (names stay private; relation + phone may appear publicly)
    emergency_name_1 = models.CharField(
        max_length=150,
        blank=True,
        default="",
        help_text="Primary emergency contact full name (private; never public).",
    )
    emergency_relation_1 = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Primary emergency contact relationship (shown publicly).",
    )
    emergency_phone_1 = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Primary emergency contact phone number.",
    )
    emergency_name_2 = models.CharField(
        max_length=150,
        blank=True,
        default="",
        help_text="Secondary emergency contact full name (optional, private; never public).",
    )
    emergency_relation_2 = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Secondary emergency contact relationship (optional, shown publicly).",
    )
    emergency_phone_2 = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Secondary emergency contact phone number (optional).",
    )
    # Sensitive Physical Identification (Doctors & Patient Only - Encrypted at rest)
    identification_marks = EncryptedTextField(
        blank=True,
        default="",
        help_text="Visible identification marks: moles, scars, tattoos, birthmarks.",
    )
    appearance_notes = EncryptedTextField(
        blank=True,
        default="",
        help_text="Appearance description: height, build, hair, spectacles, etc.",
    )
    dob = models.DateField(
        null=True,
        blank=True,
        help_text="Date of birth (YYYY-MM-DD).",
    )
    GENDER_CHOICES = [
        ("Male", "Male"),
        ("Female", "Female"),
        ("Other", "Other"),
        ("Prefer not to say", "Prefer not to say"),
    ]
    gender = models.CharField(
        max_length=20,
        choices=GENDER_CHOICES,
        blank=True,
    )
    blood_group = models.CharField(
        max_length=10,
        choices=BLOOD_GROUP_CHOICES,
        default="UNKNOWN",
    )
    blood_group_proof = models.FileField(
        upload_to="blood_group_proofs/",
        null=True,
        blank=True,
        help_text="Uploaded lab report proving patient blood group.",
    )
    blood_group_verified = models.BooleanField(
        default=False,
        help_text="True only when blood_group matches the uploaded proof report.",
    )
    blood_group_proof_detected = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Blood group extracted from the proof report.",
    )
    blood_group_proof_note = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Verification status comparing chosen blood group against proof report.",
    )
    height_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    blood_group_verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_STATUS_CHOICES,
        default="self-reported",
    )
    blood_group_verified_at = models.DateTimeField(null=True, blank=True)
    height_verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_STATUS_CHOICES,
        default="self-reported",
    )
    height_verified_at = models.DateTimeField(null=True, blank=True)
    weight_verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_STATUS_CHOICES,
        default="self-reported",
    )
    weight_verified_at = models.DateTimeField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)

    # Full address and city are never shown publicly.
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    abha_id = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="ABHA Health ID (private; never public).",
    )

    # NFC tag identifier — unique and random, never sequential.
    tag_token = models.CharField(
        max_length=64,
        unique=True,
        default=_generate_tag_token,
        editable=False,  # changed only via the regen/lost endpoint
    )
    # Human-readable sequential patient NFC ID assigned in registration order (e.g. pt-0001).
    nfc_id = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        editable=False,
        db_index=True,
        help_text="Human-readable sequential patient NFC ID (e.g. pt-0001).",
    )
    tag_linked_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the NFC tag was written and linked to this patient.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Phase 10: Patient-Controlled Field Visibility Preferences
    show_phone = models.BooleanField(
        default=True,
        help_text="Display phone number on public emergency NFC page.",
    )
    show_blood_group = models.BooleanField(
        default=True,
        help_text="Display blood group on public emergency NFC page.",
    )
    show_city = models.BooleanField(
        default=True,
        help_text="Display residential city on public emergency NFC page.",
    )
    show_allergies_summary = models.BooleanField(
        default=True,
        help_text="Legacy visibility flag retained for schema compatibility.",
    )
    show_allergies = models.BooleanField(
        default=False,
        help_text="Opt-in: display known allergies on public emergency NFC page.",
    )
    show_conditions = models.BooleanField(
        default=False,
        help_text="Opt-in: display critical conditions on public emergency NFC page.",
    )
    is_tag_active = models.BooleanField(
        default=True,
        help_text="Patient privacy toggle: True = public emergency card active, False = temporarily paused.",
    )
    access_pin = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Optional patient 4-digit PIN for non-emergency chart access.",
    )
    last_doctor_location_alert_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when doctor location alert was last dispatched to next-of-kin.",
    )

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    @property
    def full_name(self) -> str:
        if self.user:
            name = self.user.get_full_name().strip()
            return name if name else self.user.username
        return "Unknown Patient"

    def __str__(self) -> str:
        name = self.full_name
        return f"Patient: {name}"

    @staticmethod
    def _nfc_prefix(first_name: str = "", username: str = "") -> str:
        import re

        letters = re.sub(r"[^A-Za-z]", "", first_name or "")
        if len(letters) < 3:
            letters += re.sub(r"[^A-Za-z]", "", username or "")
        return (letters[:3] or "PAT").upper().ljust(3, "X")

    @classmethod
    def _next_nfc_id(cls, first_name: str = "", username: str = "") -> str:
        max_seq = 0
        for raw in cls.objects.exclude(nfc_id="").values_list("nfc_id", flat=True):
            if isinstance(raw, str):
                tail = raw.rsplit("-", 1)[-1] if "-" in raw else raw[3:]
                if tail.isdigit():
                    max_seq = max(max_seq, int(tail))
        prefix = cls._nfc_prefix(first_name, username)
        return f"{prefix}-{max_seq + 1:04d}"

    def save(self, *args, **kwargs):
        if not self.nfc_id:
            first_name = getattr(self.user, "first_name", "") if getattr(self, "user_id", None) else ""
            username = getattr(self.user, "username", "") if getattr(self, "user_id", None) else ""
            for _ in range(5):
                self.nfc_id = self._next_nfc_id(first_name=first_name, username=username)
                try:
                    with transaction.atomic():
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.nfc_id = ""
            raise IntegrityError("Could not assign unique sequential patient nfc_id.")
        return super().save(*args, **kwargs)

    def regenerate_token(self) -> str:
        """
        Replace tag_token with a new random value and clears tag_linked_at.
        The old token is immediately invalid — any tag programmed with it
        will show a 404. Called when a patient reports a lost/stolen tag.
        """
        self.tag_token = _generate_tag_token()
        self.tag_linked_at = None
        self.save(update_fields=["tag_token", "tag_linked_at", "updated_at"])
        return self.tag_token


class EmergencyContact(models.Model):
    """Emergency contacts associated with a patient. Shown on the public page."""

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="emergency_contacts",
    )
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    relation = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.relation}) → {self.patient}"


class Doctor(models.Model):
    """
    One-to-one extension of User for doctor-role accounts.

    is_verified MUST default to False.
    Only a Django admin (superuser) may set it to True.
    No API endpoint allows a doctor to self-approve.
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="doctor_profile",
    )
    license_no = models.CharField(max_length=100, unique=True)
    is_verified = models.BooleanField(
        default=False,
        help_text=(
            "Set to True only after admin verifies the doctor's license. "
            "Never expose this flag to the doctor themselves via the API."
        ),
    )
    licence_verified = models.BooleanField(
        default=False,
        help_text="Admin-only confirmation that the medical licence has been verified.",
    )
    licence_document = models.FileField(
        upload_to="doctor_licences/",
        null=True,
        blank=True,
        help_text="Optional uploaded medical licence document for admin review.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    face_enrolled = models.BooleanField(
        default=False,
        help_text='True once the doctor has completed face template enrollment.',
    )
    face_locked = models.BooleanField(
        default=False,
        help_text='Locked after 3 consecutive failed face attempts. Admin reset required.',
    )
    face_failed_attempts = models.IntegerField(
        default=0,
        help_text='Consecutive failed face verification attempts since last success.',
    )

    @property
    def is_approved(self) -> bool:
        """Alias matching approved-doctor domain terminology."""
        return bool(self.is_verified)

    @property
    def is_fully_approved(self) -> bool:
        """True only when BOTH admin approval and licence verification are granted."""
        return bool(self.is_verified and self.licence_verified)

    @property
    def locked(self) -> bool:
        """Alias for face_locked."""
        return self.face_locked

    @locked.setter
    def locked(self, value: bool) -> None:
        self.face_locked = value

    @property
    def failed_attempts(self) -> int:
        """Alias for face_failed_attempts."""
        return self.face_failed_attempts

    @failed_attempts.setter
    def failed_attempts(self, value: int) -> None:
        self.face_failed_attempts = value

    @property
    def face_embedding(self):
        """Convenience property returning decrypted face embedding vector or None."""
        try:
            profile = getattr(self, "biometric_profile", None)
            if profile and profile.enrollment_status == "enrolled" and profile.encrypted_embedding:
                return profile.get_embedding()
            return self.face_template.get_embedding()
        except Exception:
            return None

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    def __str__(self) -> str:
        status = "✓" if self.is_verified else "✗ unverified"
        return f"Dr. {self.user.get_full_name() or self.user.username} [{status}]"


class MedicalRecord(models.Model):
    """
    Append-only medical records for a patient.

    Each save creates a new record (snapshot in time).
    The full history is the queryset ordered by created_at descending.
    Doctor-only: never returned by the public endpoint.
    """

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="medical_records",
    )
    conditions = models.TextField(
        blank=True,
        help_text="Active medical conditions, e.g. diabetes, hypertension.",
    )
    allergies = models.TextField(
        blank=True,
        help_text="Known allergies, e.g. penicillin, peanuts.",
    )
    medications = models.TextField(
        blank=True,
        help_text="Current medications with dosage.",
    )
    past_surgeries = EncryptedTextField(blank=True, help_text="Past surgical history (encrypted at rest).")
    notes = EncryptedTextField(
        blank=True,
        help_text="Free-form clinical notes (encrypted at rest). Doctor-only.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Record for {self.patient} at {self.created_at:%Y-%m-%d %H:%M}"


class PatientDocument(models.Model):
    """
    Patient-uploaded medical reports (PDF, images, scans, lab results).
    Automatically parsed and synthesized by AI to extract clinical text,
    identify chronic and acute diseases, allergies, and medications,
    and highlight them to attending doctors.
    """

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="uploaded_documents",
    )
    title = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optional document title or description (e.g. 'Chest X-Ray Report', 'Discharge Summary 2026').",
    )
    file = models.FileField(
        upload_to="patient_documents/",
        help_text="Uploaded medical document (PDF, PNG, JPG, WebP, etc.).",
    )
    file_type = models.CharField(max_length=50, blank=True, default="application/pdf")
    file_size = models.IntegerField(default=0, help_text="File size in bytes.")
    extracted_text = models.TextField(blank=True, help_text="Text extracted from document/scan.")
    ai_summary = models.TextField(blank=True, help_text="AI clinical summary synthesizing the report findings.")
    highlighted_diseases = models.JSONField(
        default=list,
        blank=True,
        help_text="List of critical and chronic diseases identified by AI.",
    )
    detected_medications = models.JSONField(
        default=list,
        blank=True,
        help_text="List of active medications detected by AI.",
    )
    detected_allergies = models.JSONField(
        default=list,
        blank=True,
        help_text="List of detected drug or food allergies.",
    )
    triage_level = models.CharField(
        max_length=50,
        blank=True,
        default="ROUTINE REVIEW",
        help_text="AI-assigned emergency triage priority.",
    )
    doc_type = models.CharField(max_length=64, blank=True, default="lab_report")
    extraction_json = models.JSONField(default=dict, blank=True)
    verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_STATUS_CHOICES,
        default="needs review",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return f"Document: {self.title or self.file.name} ({self.patient})"


class DoctorDevice(models.Model):
    """
    Registered hardware/browser device for a doctor.

    Doctors register their device upon login.
    Administrators can revoke devices in Django Admin if lost, stolen,
    or decommissioned. Revocation immediately denies access to records.
    """

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="devices",
    )
    device_id = models.CharField(
        max_length=128,
        db_index=True,
        help_text="Unique hardware/browser device fingerprint or UUID.",
    )
    device_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Human-readable device identifier, e.g. 'Dr. Chen iPad', 'Emergency Room Terminal'.",
    )
    user_agent = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    is_revoked = models.BooleanField(
        default=False,
        help_text="If True, this device is blocked from accessing clinical records.",
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("doctor", "device_id")
        ordering = ["-last_used_at"]

    def __str__(self) -> str:
        status = "REVOKED" if self.is_revoked else "ACTIVE"
        return f"[{status}] {self.device_name or self.device_id[:12]} ({self.doctor})"


class AccessLog(models.Model):
    """
    Append-only audit log written every time a verified user views a
    patient's name or protected profile.

    No update or delete is allowed on this model via any API view.
    Patients can read their own access history.
    """

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="access_logs",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patient_access_logs",
    )
    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="access_logs",
    )
    device = models.ForeignKey(
        DoctorDevice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="access_logs",
    )
    role = models.CharField(
        max_length=32,
        blank=True,
        default="doctor",
        help_text="Verified user role (doctor, receptionist, claims_officer, patient, admin).",
    )
    purpose = models.CharField(
        max_length=120,
        blank=True,
        default="Clinical record review",
        help_text="Purpose recorded when protected identity/profile details are accessed.",
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    identity_confirmed = models.BooleanField(
        default=False,
        help_text="Set to True when the attending doctor confirms patient identity against photo/ID.",
    )
    # Phase 10: Emergency Break-Glass Loud Audit Fields
    is_break_glass = models.BooleanField(
        default=False,
        help_text="True if this access bypassed normal NFC physical tap under emergency resuscitation.",
    )
    break_glass_reason = models.TextField(
        blank=True,
        help_text="Loud audit log entry: Mandatory physician clinical justification for emergency break-glass override.",
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        confirmed = " [ID CONFIRMED]" if self.identity_confirmed else ""
        bg = " [BREAK-GLASS OVERRIDE]" if self.is_break_glass else ""
        actor = self.doctor or (self.user.get_full_name() or self.user.username if self.user else "Verified Staff")
        return f"Access by {actor} ({self.role}) to {self.patient} at {self.timestamp:%Y-%m-%d %H:%M}{confirmed}{bg}"


class ScanAlert(models.Model):
    """
    Emergency notification dispatched to emergency contacts whenever a patient's
    NFC tag or public emergency page is tapped/scanned.
    """
    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="scan_alerts",
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    recipient_name = models.CharField(max_length=150)
    recipient_phone = models.CharField(max_length=20)
    alert_message = models.TextField()
    is_delivered = models.BooleanField(default=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        return f"Scan alert for {self.patient} → {self.recipient_name} ({self.recipient_phone}) at {self.timestamp:%Y-%m-%d %H:%M}"



def resolve_patient_by_tag_token(tag_token: str) -> Patient:
    """
    Central lookup function to resolve a Patient instance from a tag_token.

    Design extension point for NTAG 424 DNA Secure Dynamic Messaging:
    In future upgrades, this single function will evaluate dynamic SUN/CMAC
    signatures (e.g. /t/<uid>?e=<enc>&m=<cmac>) to verify the physical tap
    cryptographically against the NTAG 424 master key before returning the patient.
    """
    return Patient.objects.select_related("user").prefetch_related("emergency_contacts").get(tag_token=tag_token)


def resolve_patient_for_doctor(identifier: str) -> Patient:
    """Resolve a Patient for authenticated clinicians by nfc_id (e.g. RAM-0001 / RAM0001) or tag_token."""
    import re
    from django.db.models import Q

    ident = (identifier or "").strip()
    if not ident:
        raise Patient.DoesNotExist("Patient lookup identifier is empty.")
    query = Q(tag_token=ident) | Q(nfc_id__iexact=ident)
    if re.fullmatch(r"[A-Za-z]{3}\d{4,}", ident):
        query |= Q(nfc_id__iexact=f"{ident[:3]}-{ident[3:]}")
    return Patient.objects.get(query)


# ── Phase 6: Hospital Insurance Claims & Adjudication Models ──────────────────

class InsuranceCompany(models.Model):
    """Registered medical insurance provider / payer."""
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True, help_text="Payer identifier, e.g. STAR_HEALTH, BLUE_CROSS.")
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Insurance Companies"

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class InsurancePlan(models.Model):
    """Specific health coverage plan offered by an insurance company."""
    company = models.ForeignKey(InsuranceCompany, on_delete=models.CASCADE, related_name="plans")
    name = models.CharField(max_length=200)
    coverage_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=80.00,
        help_text="Percentage of eligible amount covered by insurer (e.g. 80.00 for 80%).",
    )
    co_pay_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=20.00,
        help_text="Mandatory patient co-pay percentage (e.g. 20.00 for 20%).",
    )
    max_coverage_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=500000.00,
        help_text="Overall annual / per-admission coverage ceiling.",
    )
    room_rent_sublimit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=5000.00,
        help_text="Daily room rent cap; excess is payable by patient.",
    )
    icu_sublimit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=15000.00,
        help_text="Daily ICU charge cap.",
    )

    class Meta:
        ordering = ["company", "name"]

    def __str__(self) -> str:
        return f"{self.name} [{self.company.code}]"


class PatientPolicy(models.Model):
    """Active policy binding a patient to an insurance plan."""
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="policies")
    plan = models.ForeignKey(InsurancePlan, on_delete=models.CASCADE, related_name="patient_policies")
    policy_number = models.CharField(max_length=100, unique=True)
    valid_from = models.DateField()
    valid_to = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-valid_to"]
        verbose_name_plural = "Patient Policies"

    def __str__(self) -> str:
        status = "ACTIVE" if self.is_active else "EXPIRED"
        return f"{self.patient} - {self.policy_number} ({self.plan.name}) [{status}]"


class Receptionist(models.Model):
    """Hospital desk staff creating patient admissions and initiating pre-auths."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="receptionist_profile")
    employee_id = models.CharField(max_length=50, unique=True)
    is_verified = models.BooleanField(
        default=False,
        help_text="Set to True only after admin verifies this receptionist account.",
    )

    def __str__(self) -> str:
        status = "verified" if self.is_verified else "unverified"
        return f"Receptionist: {self.user.get_full_name() or self.user.username} ({self.employee_id}) [{status}]"


class ClaimsOfficer(models.Model):
    """
    Insurance company claims adjuster.
    Strict multi-tenant security: May adjudicate claims ONLY for their own employer (company).
    Must NEVER have access to patient's full medical history.
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="claims_officer_profile")
    company = models.ForeignKey(InsuranceCompany, on_delete=models.CASCADE, related_name="officers")
    employee_id = models.CharField(max_length=50)
    is_verified = models.BooleanField(
        default=False,
        help_text="Set to True only after admin verifies this claims officer account.",
    )

    class Meta:
        unique_together = ("company", "employee_id")

    def __str__(self) -> str:
        status = "verified" if self.is_verified else "unverified"
        return f"Claims Officer: {self.user.get_full_name() or self.user.username} [{self.company.code}, {status}]"


class Ward(models.Model):
    """Hospital ward grouping beds for receptionist bed management."""

    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Bed(models.Model):
    """Individual hospital bed tracked as free, occupied, or cleaning."""

    STATUS_FREE = "free"
    STATUS_OCCUPIED = "occupied"
    STATUS_CLEANING = "cleaning"
    STATUS_CHOICES = [
        (STATUS_FREE, "Free"),
        (STATUS_OCCUPIED, "Occupied"),
        (STATUS_CLEANING, "Cleaning"),
    ]

    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="beds")
    label = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_FREE, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("ward", "label")
        ordering = ["ward__name", "label"]

    def __str__(self) -> str:
        return f"{self.ward.name} - {self.label} [{self.status}]"


class Admission(models.Model):
    """Hospital in-patient admission episode."""
    STATUS_CHOICES = [
        ("ADMITTED", "Admitted"),
        ("DISCHARGED", "Discharged"),
        ("CANCELLED", "Cancelled"),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="admissions")
    doctor = models.ForeignKey(Doctor, on_delete=models.SET_NULL, null=True, related_name="admissions")
    bed = models.ForeignKey(Bed, on_delete=models.SET_NULL, null=True, blank=True, related_name="admissions")
    admission_date = models.DateTimeField(auto_now_add=True)
    discharge_date = models.DateTimeField(null=True, blank=True)
    diagnosis = models.TextField(help_text="Primary admission diagnosis (shared with insurer for claim validation).")
    treatment = models.TextField(help_text="Planned clinical procedures & treatment protocol.")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="ADMITTED")

    class Meta:
        ordering = ["-admission_date"]

    def __str__(self) -> str:
        return f"Admission #{self.pk} - {self.patient} ({self.status})"


class Bill(models.Model):
    """Financial ledger for an admission or verified outpatient ClinicalVisit."""
    STATUS_CHOICES = [
        ("DRAFT", "Draft"),
        ("draft", "Draft"),
        ("verified", "Verified"),
        ("awaiting_patient", "Awaiting Patient Confirmation"),
        ("confirmed", "Confirmed by Patient"),
        ("disputed", "Disputed by Patient"),
        ("claim_pending", "Claim Pending"),
        ("sent", "Sent to Insurer"),
        ("accepted", "Accepted by Insurer"),
        ("rejected", "Rejected by Insurer"),
        ("rejected_by_receptionist", "Rejected by Receptionist"),
        ("self_pay", "Self-Pay"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
        ("FINALIZED", "Finalized"),
        ("PAID", "Paid"),
    ]

    admission = models.OneToOneField(
        Admission,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bill",
    )
    visit = models.OneToOneField(
        "ClinicalVisit",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="visit_bill",
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    non_payable_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        help_text="Non-medical items (e.g. luxury room amenities, admission kits) excluded from policy.",
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="DRAFT", db_index=True)
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_bills",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_bills",
    )
    changed_after_confirmation = models.BooleanField(default=False)
    dispute_note = models.TextField(blank=True, default="")
    rejection_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def recalculate_totals(self):
        """Sum itemized charges from bill items."""
        total = sum(item.amount for item in self.items.all())
        non_payable = sum(item.amount for item in self.items.filter(is_covered=False))
        self.total_amount = total
        self.non_payable_amount = non_payable
        self.save(update_fields=["total_amount", "non_payable_amount"])

    def __str__(self) -> str:
        target = f"Admission #{self.admission_id}" if self.admission_id else f"Visit #{self.visit_id}"
        return f"Bill #{self.pk} ({target}) [{self.status}] - Total: ₹{self.total_amount}"


class BillItem(models.Model):
    """Line-item breakdown within a hospital bill."""
    CATEGORY_CHOICES = [
        ("CONSULTATION", "Doctor Consultation"),
        ("ROOM", "Room Rent"),
        ("ICU", "ICU Charges"),
        ("SURGERY", "Surgery / OT"),
        ("MEDICINE", "Pharmacy / Medications"),
        ("XRAY", "X-Ray / Imaging"),
        ("LAB", "Diagnostics / Lab"),
        ("OTHER", "Other / Administrative"),
    ]

    ORIGIN_VISIT = "visit"
    ORIGIN_DISCHARGE = "discharge"
    ORIGIN_CHOICES = [
        (ORIGIN_VISIT, "Visit"),
        (ORIGIN_DISCHARGE, "Discharge"),
    ]

    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="items")
    description = models.CharField(max_length=255)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default="OTHER")
    origin = models.CharField(max_length=20, choices=ORIGIN_CHOICES, default=ORIGIN_VISIT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    is_covered = models.BooleanField(
        default=True,
        help_text="If False, this charge is an excluded non-payable borne 100% by patient.",
    )

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        covered = "COVERED" if self.is_covered else "NON-PAYABLE"
        return f"{self.description} ({self.category}) - ₹{self.amount} [{covered}]"


class Claim(models.Model):
    """Insurance pre-auth and reimbursement claim adjudication."""
    STATUS_CHOICES = [
        ("SUBMITTED", "Pre-Auth Submitted"),
        ("UNDER_REVIEW", "Under Review"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
        ("SETTLED", "Settled"),
    ]

    bill = models.OneToOneField(Bill, on_delete=models.CASCADE, related_name="claim")
    insurance_company = models.ForeignKey(InsuranceCompany, on_delete=models.CASCADE, related_name="claims")
    policy = models.ForeignKey(PatientPolicy, on_delete=models.CASCADE, related_name="claims")
    claimed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    eligible_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    co_pay_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    settlement_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="SUBMITTED")
    claim_reference_number = models.CharField(max_length=64, unique=True, null=True, blank=True)
    officer_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        ref = self.claim_reference_number or "UNSETTLED"
        return f"Claim #{self.pk} [{self.insurance_company.code}] - Status: {self.status} (Ref: {ref})"

    def calculate_payout(self):
        """
        Calculates eligible amount, sub-limit deductions, co-pay, settlement payout,
        and patient liability based on the policy plan rules and itemized bill charges.
        
        Returns a dictionary with full financial breakdown.
        """
        plan = self.policy.plan
        bill = self.bill

        gross_total = Decimal(str(bill.total_amount))
        non_payable = Decimal(str(bill.non_payable_amount))

        room_sublimit_cap = Decimal(str(plan.room_rent_sublimit))
        icu_sublimit_cap = Decimal(str(plan.icu_sublimit))

        room_charges = sum(
            Decimal(str(item.amount))
            for item in bill.items.filter(is_covered=True, category="ROOM")
        )
        icu_charges = sum(
            Decimal(str(item.amount))
            for item in bill.items.filter(is_covered=True, category="ICU")
        )
        other_covered_charges = sum(
            Decimal(str(item.amount))
            for item in bill.items.filter(is_covered=True).exclude(category__in=["ROOM", "ICU"])
        )

        room_excess = max(Decimal("0.00"), room_charges - room_sublimit_cap) if room_sublimit_cap > Decimal("0.00") and room_charges > room_sublimit_cap else Decimal("0.00")
        icu_excess = max(Decimal("0.00"), icu_charges - icu_sublimit_cap) if icu_sublimit_cap > Decimal("0.00") and icu_charges > icu_sublimit_cap else Decimal("0.00")
        total_sublimit_excess = room_excess + icu_excess

        covered_total = room_charges + icu_charges + other_covered_charges
        eligible_raw = max(Decimal("0.00"), covered_total - total_sublimit_excess)
        max_limit = Decimal(str(plan.max_coverage_limit))
        eligible_amount = min(eligible_raw, max_limit)

        co_pay_pct = Decimal(str(plan.co_pay_percentage)) / Decimal("100.00")
        co_pay_amount = (eligible_amount * co_pay_pct).quantize(Decimal("0.01"))

        settlement_amount = (eligible_amount - co_pay_amount).quantize(Decimal("0.01"))
        patient_balance = (gross_total - settlement_amount).quantize(Decimal("0.01"))

        return {
            "gross_total": gross_total,
            "non_payable_amount": non_payable,
            "room_charges": room_charges,
            "room_sublimit": room_sublimit_cap,
            "room_excess": room_excess,
            "icu_charges": icu_charges,
            "icu_sublimit": icu_sublimit_cap,
            "icu_excess": icu_excess,
            "total_sublimit_excess": total_sublimit_excess,
            "max_coverage_limit": max_limit,
            "eligible_amount": eligible_amount,
            "co_pay_percentage": plan.co_pay_percentage,
            "co_pay_amount": co_pay_amount,
            "settlement_amount": settlement_amount,
            "patient_balance": patient_balance,
        }



# ── Phase 14: Face Biometric Authentication ─────────────────────────────────

from cryptography.fernet import Fernet


def _get_fernet() -> Fernet:
    """
    Return a Fernet cipher keyed from settings.FACE_ENCRYPTION_KEY.
    The key must be a 32-byte URL-safe base64 string produced by Fernet.generate_key().
    """
    from django.conf import settings
    key = getattr(settings, 'FACE_ENCRYPTION_KEY', None)
    if not key:
        raise RuntimeError('FACE_ENCRYPTION_KEY not set in Django settings.')
    return Fernet(key.encode() if isinstance(key, str) else key)


class DoctorFaceTemplate(models.Model):
    """
    Encrypted face embedding template for a verified doctor.

    Security design:
    - Raw images are NEVER stored; only the numeric embedding vector.
    - The embedding is AES-256 (Fernet) encrypted at rest.
    - Only one active template per doctor (update in-place on re-enroll).
    - Consent is recorded at enrollment time and cannot be unset via API.
    """
    doctor = models.OneToOneField(
        Doctor,
        on_delete=models.CASCADE,
        related_name='face_template',
    )
    # encrypted JSON of the numpy float64 embedding list
    embedding_encrypted = models.BinaryField(
        help_text='AES-256 Fernet-encrypted JSON array of the face embedding vector.',
    )
    model_name = models.CharField(
        max_length=64,
        default='Facenet',
        help_text='DeepFace model used to generate this embedding.',
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    consent_given = models.BooleanField(
        default=False,
        help_text='Doctor explicitly consented to biometric storage before enrollment.',
    )
    enrolled_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        verbose_name = 'Doctor Face Template'

    def set_embedding(self, embedding_list: list) -> None:
        """Encrypt and store a face embedding vector."""
        import json
        fernet = _get_fernet()
        plaintext = json.dumps(embedding_list).encode()
        self.embedding_encrypted = fernet.encrypt(plaintext)

    def get_embedding(self) -> list:
        """Decrypt and return the face embedding vector."""
        import json
        if not self.embedding_encrypted:
            raise ValueError('Empty face template embedding.')
        raw_bytes = bytes(self.embedding_encrypted)
        try:
            fernet = _get_fernet()
            plaintext = fernet.decrypt(raw_bytes)
            return json.loads(plaintext)
        except Exception as e:
            try:
                return json.loads(raw_bytes.decode('utf-8'))
            except Exception:
                raise ValueError(f'Template decryption error: {e}')

    def __str__(self) -> str:
        return f'FaceTemplate for {self.doctor} (enrolled {self.enrolled_at:%Y-%m-%d})'


class AuthAuditLog(models.Model):
    """
    Append-only audit log for every authentication attempt.

    STEP choices:
      PASSWORD  – Step 1 password verification
      FACE      – Step 2 face verification
      ENROLL    – Face template enrollment

    Never delete; append-only.
    """
    STEP_PASSWORD = 'PASSWORD'
    STEP_FACE = 'FACE'
    STEP_ENROLL = 'ENROLL'
    STEP_CHOICES = [
        (STEP_PASSWORD, 'Password'),
        (STEP_FACE, 'Face Verification'),
        (STEP_ENROLL, 'Face Enrollment'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='auth_audit_logs',
    )
    step = models.CharField(max_length=16, choices=STEP_CHOICES)
    success = models.BooleanField()
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    detail = models.TextField(
        blank=True,
        help_text='Non-sensitive detail: e.g. "cosine_dist=0.23" or "liveness_failed".',
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Auth Audit Log'

    def __str__(self) -> str:
        ok = '✓' if self.success else '✗'
        return f'[{ok}] {self.step} | {self.user} | {self.timestamp:%Y-%m-%d %H:%M}'


# ── Model Aliases ─────────────────────────────────────────────────────────────
DoctorProfile = Doctor
AuditLog = AuthAuditLog


class AccessSession(models.Model):
    """Time-limited authorized doctor access window opened with an explicit purpose."""

    PURPOSE_TREATMENT = "treatment"
    PURPOSE_EMERGENCY = "emergency"
    PURPOSE_FOLLOW_UP = "follow-up"
    PURPOSE_CHOICES = [
        (PURPOSE_TREATMENT, "Treatment"),
        (PURPOSE_EMERGENCY, "Emergency"),
        (PURPOSE_FOLLOW_UP, "Follow-Up"),
    ]

    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="access_sessions")
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="access_sessions")
    purpose = models.CharField(max_length=32, choices=PURPOSE_CHOICES)
    started_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    @property
    def is_expired(self) -> bool:
        return (not self.is_active) or timezone.now() >= self.expires_at

    def __str__(self) -> str:
        return f"AccessSession<{self.doctor_id}->{self.patient_id} [{self.purpose}]>"


class ClinicalVisit(models.Model):
    """Patient clinical visit timeline entry (newest first)."""

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="clinical_visits")
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="clinical_visits",
    )
    doctor_name = models.CharField(max_length=150, blank=True, default="")
    visit_date = models.DateTimeField(default=timezone.now)
    symptoms = models.TextField(blank=True, default="")
    diagnosis = models.TextField()
    treatment = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    consultation_type = models.CharField(max_length=40, blank=True, default="CONSULTATION")
    ordered_xrays = models.JSONField(default=list, blank=True)
    checkup_completed = models.BooleanField(default=True)
    patient_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-visit_date", "-id"]

    def __str__(self) -> str:
        return f"Visit<{self.id}> {self.patient} @ {self.visit_date:%Y-%m-%d}"


class Prescription(models.Model):
    """Prescribed medication entry attached to a ClinicalVisit."""

    visit = models.ForeignKey(ClinicalVisit, on_delete=models.CASCADE, related_name="prescriptions")
    drug = models.CharField(max_length=200)
    dose = models.CharField(max_length=100, blank=True, default="")
    frequency = models.CharField(max_length=100, blank=True, default="")
    duration = models.CharField(max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.drug} ({self.dose}, {self.frequency}, {self.duration})"


class VerificationCheck(models.Model):
    """Feature 4 patient record vs evidence verification check gating bill creation."""

    STATUS_VERIFIED = "verified"
    STATUS_NEEDS_REVIEW = "needs review"
    STATUS_CHOICES = [
        (STATUS_VERIFIED, "verified against record"),
        (STATUS_NEEDS_REVIEW, "needs review"),
    ]

    visit = models.OneToOneField(ClinicalVisit, on_delete=models.CASCADE, related_name="verification_check")
    checked_by = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verification_checks",
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_NEEDS_REVIEW)
    details_json = models.JSONField(default=dict, blank=True)
    identity_confirmed = models.BooleanField(default=False)
    flagged_for_admin = models.BooleanField(default=False)
    checked_at = models.DateTimeField(auto_now_add=True)

    @property
    def status_label(self) -> str:
        return "verified against record" if self.status == self.STATUS_VERIFIED else "needs review"

    def __str__(self) -> str:
        return f"VerificationCheck<Visit {self.visit_id}: {self.status_label}>"


class InsurerSubmission(models.Model):
    """Stub claim dispatch record created ONLY upon explicit receptionist approval."""

    STATUS_QUEUED = "queued"
    STATUS_SENT = "sent"
    STATUS_IN_REVIEW = "in_review"
    STATUS_MORE_INFO = "more_info_requested"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_QUEUED, "Queued"),
        (STATUS_SENT, "Sent"),
        (STATUS_IN_REVIEW, "In Review"),
        (STATUS_MORE_INFO, "More Info Requested"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_REJECTED, "Rejected"),
    ]

    bill = models.OneToOneField(Bill, on_delete=models.CASCADE, related_name="insurer_submission")
    claim_reference = models.CharField(max_length=48, blank=True, db_index=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    more_info_message = models.TextField(blank=True, default="")
    payload_json = models.JSONField(default=dict, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    response_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"InsurerSubmission<Bill {self.bill_id}: {self.status}>"


class Allergy(models.Model):
    """Structured verified/pending patient allergy with explicit source tracking."""

    SOURCE_DOCTOR = "doctor"
    SOURCE_DOCUMENT = "document"
    SOURCE_CHOICES = [
        (SOURCE_DOCTOR, "doctor-added"),
        (SOURCE_DOCUMENT, "document-verified"),
    ]

    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_REJECTED, "Rejected"),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="structured_allergies")
    name = models.CharField(max_length=200)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    added_by = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="added_allergies",
    )
    document = models.ForeignKey(
        PatientDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracted_allergies",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-added_at", "-id"]

    @property
    def source_label(self) -> str:
        return "doctor-added" if self.source == self.SOURCE_DOCTOR else "document-verified"

    def __str__(self) -> str:
        return f"Allergy<{self.name}> [{self.source_label}, {self.status}]"


class PendingChange(models.Model):
    """Rule 2 staging queue: new data awaits explicit patient Confirm or Reject."""

    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_REJECTED, "Rejected"),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="pending_changes")
    field = models.CharField(max_length=64)
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField()
    source = models.CharField(max_length=32, default="document")
    document = models.ForeignKey(
        PatientDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pending_changes",
    )
    allergy = models.ForeignKey(
        Allergy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pending_changes",
    )
    clinical_visit = models.ForeignKey(
        ClinicalVisit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pending_changes",
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_pending_changes",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"PendingChange<{self.field}: {self.old_value} -> {self.new_value}> [{self.status}]"


class DoctorBiometricProfile(models.Model):
    """
    Protected biometric template record for a verified doctor (`doctor_biometric_profiles`).

    Stores ONLY an AES-256-GCM encrypted 512-d ArcFace embedding bound to doctor_id and key_version.
    Raw images and plaintext embeddings are never persisted in the database.
    """

    ENROLL_NOT_ENROLLED = "not_enrolled"
    ENROLL_ENROLLED = "enrolled"
    ENROLL_RE_ENROLL_REQUIRED = "re_enroll_required"
    ENROLL_REVOKED = "revoked"
    ENROLL_DELETED = "deleted"
    ENROLLMENT_STATUS_CHOICES = [
        (ENROLL_NOT_ENROLLED, "Not Enrolled"),
        (ENROLL_ENROLLED, "Enrolled"),
        (ENROLL_RE_ENROLL_REQUIRED, "Re-Enrollment Required"),
        (ENROLL_REVOKED, "Revoked"),
        (ENROLL_DELETED, "Deleted"),
    ]

    CONSENT_PENDING = "pending"
    CONSENT_GRANTED = "granted"
    CONSENT_WITHDRAWN = "withdrawn"
    CONSENT_STATUS_CHOICES = [
        (CONSENT_PENDING, "Pending"),
        (CONSENT_GRANTED, "Granted"),
        (CONSENT_WITHDRAWN, "Withdrawn"),
    ]

    doctor = models.OneToOneField(
        Doctor,
        on_delete=models.CASCADE,
        related_name="biometric_profile",
    )
    encrypted_embedding = models.BinaryField(default=b"", blank=True)
    encryption_key_version = models.CharField(max_length=32, default="v1")
    embedding_dim = models.IntegerField(default=512)
    model_name = models.CharField(max_length=64, default="ArcFace")
    enrollment_status = models.CharField(
        max_length=32,
        choices=ENROLLMENT_STATUS_CHOICES,
        default=ENROLL_NOT_ENROLLED,
        db_index=True,
    )
    consent_status = models.CharField(
        max_length=32,
        choices=CONSENT_STATUS_CHOICES,
        default=CONSENT_PENDING,
        db_index=True,
    )
    consent_given_at = models.DateTimeField(null=True, blank=True)
    consent_withdrawn_at = models.DateTimeField(null=True, blank=True)
    retention_expires_at = models.DateTimeField(null=True, blank=True)
    failed_attempts = models.IntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    is_locked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "doctor_biometric_profiles"
        indexes = [
            models.Index(fields=["enrollment_status", "consent_status"], name="idx_doc_bio_status"),
        ]

    def set_embedding(self, vector: list[float], model_name: str = "ArcFace") -> None:
        from datetime import timedelta
        from django.conf import settings
        from .biometric_crypto import encrypt_embedding

        ciphertext, ver = encrypt_embedding(
            vector,
            doctor_id=self.doctor_id,
            model_name=model_name,
        )
        self.encrypted_embedding = ciphertext
        self.encryption_key_version = ver
        self.embedding_dim = len(vector)
        self.model_name = model_name
        retention_days = getattr(settings, "BIOMETRIC_RETENTION_DAYS", 365)
        self.retention_expires_at = timezone.now() + timedelta(days=retention_days)

    def get_embedding(self) -> list[float]:
        from .biometric_crypto import decrypt_embedding

        if not self.encrypted_embedding:
            raise ValueError("No encrypted biometric template stored.")
        return decrypt_embedding(
            self.encrypted_embedding,
            doctor_id=self.doctor_id,
            key_version=self.encryption_key_version,
            model_name=self.model_name,
        )

    def secure_delete(self, withdraw_consent: bool = False) -> None:
        """Securely scrub ciphertext template from storage and optionally mark consent withdrawn."""
        now = timezone.now()
        self.encrypted_embedding = b""
        self.enrollment_status = self.ENROLL_DELETED
        self.failed_attempts = 0
        self.locked_until = None
        if withdraw_consent:
            self.consent_status = self.CONSENT_WITHDRAWN
            self.consent_withdrawn_at = now
        self.save()

    def __str__(self) -> str:
        return f"BiometricProfile<doctor={self.doctor_id} status={self.enrollment_status}>"


class _AppendOnlyAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Doctor face verification audit logs are immutable and cannot be updated.")

    def delete(self):
        raise PermissionError("Doctor face verification audit logs are append-only and cannot be deleted.")


class DoctorFaceVerificationLog(models.Model):
    """
    Tamper-evident append-only audit ledger (`doctor_face_verification_logs`).

    Maintains a SHA-256 hash chain over consecutive events without ever storing
    biometric embeddings, facial photos, or nonces.
    """

    objects = _AppendOnlyAuditQuerySet.as_manager()

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="face_verification_logs",
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="doctor_face_audit_events",
    )
    event_type = models.CharField(max_length=32, default="VERIFY", db_index=True)
    verification_status = models.CharField(max_length=32, db_index=True)
    liveness_status = models.CharField(max_length=32, default="not_checked")
    pad_score = models.FloatField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True, default="")
    device_information = models.JSONField(default=dict, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True, default="")
    event_hash = models.CharField(max_length=64, blank=True, default="")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "doctor_face_verification_logs"
        ordering = ["-timestamp", "-id"]
        indexes = [
            models.Index(fields=["doctor", "timestamp"], name="idx_doc_facelog_doc_ts"),
            models.Index(fields=["event_type", "verification_status"], name="idx_doc_facelog_evt"),
        ]

    def save(self, *args, **kwargs):
        import hashlib
        import json as _json

        if self.pk and DoctorFaceVerificationLog.objects.filter(pk=self.pk).exists():
            raise PermissionError("Doctor face verification audit logs are immutable and cannot be modified.")

        if not self.event_hash:
            last = DoctorFaceVerificationLog.objects.order_by("-id").values_list("event_hash", flat=True).first() or ("0" * 64)
            self.prev_hash = last
            payload = _json.dumps(
                {
                    "prev_hash": self.prev_hash,
                    "doctor_id": self.doctor_id,
                    "actor_id": self.actor_id,
                    "event_type": self.event_type,
                    "verification_status": self.verification_status,
                    "liveness_status": self.liveness_status,
                    "failure_reason": self.failure_reason,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            self.event_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Doctor face verification audit logs are append-only and cannot be deleted.")

    def __str__(self) -> str:
        return f"FaceLog<{self.event_type}:{self.verification_status} doctor={self.doctor_id}>"


class DoctorFaceChallenge(models.Model):
    """
    Single-use, short-lived cryptographic challenge (`doctor_face_challenges`)
    preventing replay attacks against enrollment, liveness, and verification endpoints.
    """

    CHALLENGE_BLINK = "blink"
    CHALLENGE_TURN_LEFT = "turn_left"
    CHALLENGE_TURN_RIGHT = "turn_right"

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="face_challenges",
    )
    challenge_nonce_hash = models.CharField(max_length=64, unique=True, db_index=True)
    challenge_type = models.CharField(max_length=32)
    purpose = models.CharField(max_length=24, default="verify")
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "doctor_face_challenges"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["doctor", "expires_at"], name="idx_doc_challenge_doc_exp"),
        ]

    @staticmethod
    def hash_nonce(raw_nonce: str) -> str:
        import hashlib
        return hashlib.sha256(str(raw_nonce).encode("utf-8")).hexdigest()

    @classmethod
    def issue_for_doctor(cls, doctor: Doctor, purpose: str = "verify", ttl_seconds: int | None = None) -> tuple["DoctorFaceChallenge", str, str]:
        from datetime import timedelta
        from django.conf import settings

        challenge_type = cls.CHALLENGE_BLINK
        prompt = "Look straight at the camera and blink once."
        raw_nonce = secrets.token_urlsafe(32)
        ttl = ttl_seconds or getattr(settings, "FACE_CHALLENGE_TTL_SECONDS", 180)
        obj = cls.objects.create(
            doctor=doctor,
            challenge_nonce_hash=cls.hash_nonce(raw_nonce),
            challenge_type=challenge_type,
            purpose=purpose,
            expires_at=timezone.now() + timedelta(seconds=ttl),
        )
        return obj, raw_nonce, prompt

    @classmethod
    def consume_nonce(cls, doctor: Doctor, raw_nonce: str) -> tuple[bool, "DoctorFaceChallenge | None", str]:
        """Atomically consume a single-use challenge nonce for this doctor."""
        if not raw_nonce or not str(raw_nonce).strip():
            return False, None, "Challenge nonce is required to prevent replay attacks."
        nonce_hash = cls.hash_nonce(str(raw_nonce).strip())
        now = timezone.now()
        updated = cls.objects.filter(
            doctor=doctor,
            challenge_nonce_hash=nonce_hash,
            used_at__isnull=True,
            expires_at__gt=now,
        ).update(used_at=now)
        obj = cls.objects.filter(challenge_nonce_hash=nonce_hash).first()
        if updated == 1:
            return True, obj, ""
        if obj is None:
            return False, None, "Invalid challenge nonce or doctor ownership mismatch."
        if obj.doctor_id != doctor.id:
            return False, obj, "Challenge nonce does not belong to this doctor."
        if obj.used_at is not None:
            return False, obj, "Challenge nonce has already been used (replay rejected)."
        return False, obj, "Challenge nonce has expired. Please request a fresh liveness challenge."

    def __str__(self) -> str:
        return f"FaceChallenge<doctor={self.doctor_id} type={self.challenge_type} used={bool(self.used_at)}>"


class ClaimConsent(models.Model):
    """Explicit patient Yes/No decision to submit a confirmed bill to an insurer."""

    bill = models.OneToOneField(Bill, on_delete=models.CASCADE, related_name="claim_consent")
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="claim_consents")
    agreed = models.BooleanField()
    decided_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-decided_at"]

    def __str__(self) -> str:
        return f"ClaimConsent<Bill {self.bill_id}: agreed={self.agreed}>"


class Notification(models.Model):
    """In-app notification for receptionist, patient, and doctor billing/claim events."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=48, db_index=True)
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications")
    message = models.TextField()
    read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Notification<{self.type} user={self.user_id} read={self.read}>"


class InsurerReviewer(models.Model):
    """
    DEMO-ONLY ROLE ('insurer_reviewer') for the simulated insurer review dashboard.
    Exists strictly for simulation; there is no real insurer integration.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="insurer_reviewer_profile")
    reviewer_code = models.CharField(max_length=48, blank=True, default="DEMO-REV-01")
    is_verified = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"InsurerReviewer<{self.user.username}>"


class ClaimReview(models.Model):
    """Simulated insurer review queue item linked 1:1 to an InsurerSubmission."""

    STATUS_RECEIVED = "received"
    STATUS_AI_CHECKING = "ai_checking"
    STATUS_AI_CHECKED = "ai_checked"
    STATUS_AI_UNAVAILABLE = "ai_unavailable"
    STATUS_IN_MANUAL_REVIEW = "in_manual_review"
    STATUS_MORE_INFO = "more_info_requested"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_RECEIVED, "Received"),
        (STATUS_AI_CHECKING, "AI Checking"),
        (STATUS_AI_CHECKED, "AI Checked"),
        (STATUS_AI_UNAVAILABLE, "AI Unavailable"),
        (STATUS_IN_MANUAL_REVIEW, "In Manual Review"),
        (STATUS_MORE_INFO, "More Info Requested"),
        (STATUS_ACCEPTED, "Accepted"),
        (STATUS_REJECTED, "Rejected"),
    ]

    submission = models.OneToOneField(InsurerSubmission, on_delete=models.CASCADE, related_name="claim_review")
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_RECEIVED, db_index=True)
    assigned_reviewer = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_claim_reviews"
    )
    more_info_message = models.TextField(blank=True, default="")
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-received_at", "-id"]

    def __str__(self) -> str:
        return f"ClaimReview<Submission {self.submission_id}: {self.status}>"


class AIClaimCheck(models.Model):
    """
    Advisory Step-1 automated check (deterministic rules + optional NVIDIA NIM).
    Stores suggestions only — never makes the final accepted/rejected decision.
    """

    REC_APPROVE = "approve"
    REC_REJECT = "reject"
    REC_REVIEW = "review"
    RECOMMENDATION_CHOICES = [
        (REC_APPROVE, "Approve"),
        (REC_REJECT, "Reject"),
        (REC_REVIEW, "Needs Closer Look"),
    ]

    AI_STATUS_COMPLETED = "completed"
    AI_STATUS_UNAVAILABLE = "ai_unavailable"
    AI_STATUS_CHOICES = [
        (AI_STATUS_COMPLETED, "Completed"),
        (AI_STATUS_UNAVAILABLE, "AI Unavailable"),
    ]

    review = models.OneToOneField(ClaimReview, on_delete=models.CASCADE, related_name="ai_check")
    flags_json = models.JSONField(default=list, blank=True)
    recommendation = models.CharField(max_length=16, choices=RECOMMENDATION_CHOICES, default=REC_REVIEW)
    confidence = models.FloatField(default=0.0)
    model_name = models.CharField(max_length=128, blank=True, default="")
    ai_status = models.CharField(max_length=24, choices=AI_STATUS_CHOICES, default=AI_STATUS_COMPLETED)
    checked_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"AIClaimCheck<Review {self.review_id}: {self.recommendation} ({self.ai_status})>"


class ReviewDecision(models.Model):
    """Final human insurer reviewer decision (idempotent 1:1 with ClaimReview)."""

    DECISION_ACCEPTED = "accepted"
    DECISION_REJECTED = "rejected"
    DECISION_CHOICES = [
        (DECISION_ACCEPTED, "Accepted"),
        (DECISION_REJECTED, "Rejected"),
    ]

    REASON_NOT_COVERED = "not_covered"
    REASON_ITEMS_MISMATCH = "items_mismatch"
    REASON_DUPLICATE = "duplicate_claim"
    REASON_MISSING_INFO = "missing_information"
    REASON_OTHER = "other"
    REASON_CHOICES = [
        (REASON_NOT_COVERED, "Not Covered"),
        (REASON_ITEMS_MISMATCH, "Items Do Not Match Diagnosis"),
        (REASON_DUPLICATE, "Duplicate Claim"),
        (REASON_MISSING_INFO, "Missing Information"),
        (REASON_OTHER, "Other"),
    ]

    review = models.OneToOneField(ClaimReview, on_delete=models.CASCADE, related_name="decision")
    reviewer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="claim_review_decisions")
    decision = models.CharField(max_length=16, choices=DECISION_CHOICES)
    reason_code = models.CharField(max_length=32, choices=REASON_CHOICES, blank=True, default="")
    note = models.TextField(blank=True, default="")
    ai_overridden = models.BooleanField(default=False)
    decided_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"ReviewDecision<Review {self.review_id}: {self.decision}>"


class CallProxySession(models.Model):
    """Temporary Twilio voice bridge mapping a virtual number + PIN to a real emergency phone."""

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="call_proxy_sessions")
    contact_index = models.PositiveSmallIntegerField(default=0)
    virtual_number = models.CharField(max_length=24)
    pin_code = models.CharField(max_length=8, db_index=True)
    target_phone = models.CharField(max_length=24)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["pin_code", "expires_at"], name="idx_call_proxy_pin_exp"),
        ]

    @classmethod
    def get_or_issue(
        cls,
        patient: Patient,
        contact_index: int,
        virtual_number: str,
        target_phone: str,
        ttl_minutes: int = 30,
    ) -> "CallProxySession":
        from datetime import timedelta

        now = timezone.now()
        existing = (
            cls.objects.filter(
                patient=patient,
                contact_index=contact_index,
                virtual_number=virtual_number,
                target_phone=target_phone,
                expires_at__gt=now + timedelta(minutes=5),
            )
            .first()
        )
        if existing:
            return existing

        active_pins = set(
            cls.objects.filter(expires_at__gt=now).values_list("pin_code", flat=True)
        )
        pin_code = None
        for _ in range(20):
            candidate = f"{secrets.randbelow(9000) + 1000}"
            if candidate not in active_pins:
                pin_code = candidate
                break
        if pin_code is None:
            pin_code = f"{secrets.randbelow(900000) + 100000}"

        return cls.objects.create(
            patient=patient,
            contact_index=contact_index,
            virtual_number=virtual_number,
            pin_code=pin_code,
            target_phone=target_phone,
            expires_at=now + timedelta(minutes=ttl_minutes),
        )

    def __str__(self) -> str:
        return f"CallProxySession<patient={self.patient_id} pin={self.pin_code}>"


def _compute_otp_hash(target_value: str, purpose: str, raw_otp: str) -> str:
    """Compute HMAC-SHA256 digest for single-use OTP validation."""
    from django.conf import settings
    msg = f"{target_value}|{purpose}|{raw_otp}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _issue_otp_challenge(
    model_cls,
    *,
    target_field: str,
    target_value: str,
    purpose: str,
    user: User | None = None,
    ttl_minutes: int = 5,
    cooldown_seconds: int = 60,
    max_per_window: int = 5,
):
    """Issue a hashed 6-digit OTP challenge respecting cooldown and 15-min window caps."""
    from datetime import timedelta

    now = timezone.now()
    lookup = {target_field: target_value, "purpose": purpose}
    latest = model_cls.objects.filter(**lookup).order_by("-created_at").first()
    if latest and latest.used_at is None:
        elapsed = (now - latest.created_at).total_seconds()
        if elapsed < cooldown_seconds:
            return None, None, max(1, int(cooldown_seconds - elapsed))

    recent_count = model_cls.objects.filter(
        **lookup,
        created_at__gte=now - timedelta(minutes=15),
    ).count()
    if recent_count >= max_per_window:
        return None, None, 120

    model_cls.objects.filter(**lookup, used_at__isnull=True).update(used_at=now)
    raw_otp = f"{secrets.randbelow(900000) + 100000}"
    obj = model_cls.objects.create(
        user=user,
        **lookup,
        otp_hash=_compute_otp_hash(target_value, purpose, raw_otp),
        expires_at=now + timedelta(minutes=ttl_minutes),
    )
    return obj, raw_otp, None


def _verify_otp_challenge(
    model_cls,
    *,
    target_field: str,
    target_value: str,
    purpose: str,
    raw_otp: str,
    user: User | None = None,
    max_attempts: int = 5,
    wrong_msg: str = "Incorrect OTP. Please double-check the code sent to you.",
) -> tuple[bool, str]:
    """Atomically verify an OTP challenge in constant time, consuming on success or cap."""
    now = timezone.now()
    clean_otp = "".join(ch for ch in str(raw_otp or "").strip() if ch.isdigit())
    if len(clean_otp) != 6:
        return False, "Please enter a valid 6-digit OTP."

    with transaction.atomic():
        qs = model_cls.objects.select_for_update().filter(
            **{target_field: target_value, "purpose": purpose},
            used_at__isnull=True,
            expires_at__gt=now,
        )
        if user is not None:
            qs = qs.filter(user=user)
        challenge = qs.order_by("-created_at").first()
        if not challenge:
            return False, "OTP is invalid or has expired. Please request a new code."

        if challenge.attempts >= max_attempts:
            challenge.used_at = now
            challenge.save(update_fields=["used_at"])
            return False, "Too many incorrect OTP attempts. Please request a new code."

        expected = challenge.otp_hash
        candidate = _compute_otp_hash(target_value, purpose, clean_otp)
        if not hmac.compare_digest(expected, candidate):
            challenge.attempts += 1
            update_fields = ["attempts"]
            if challenge.attempts >= max_attempts:
                challenge.used_at = now
                update_fields.append("used_at")
            challenge.save(update_fields=update_fields)
            return False, wrong_msg

        challenge.used_at = now
        challenge.save(update_fields=["used_at"])
        return True, ""


class UserRecoveryPhone(models.Model):
    """Verified WhatsApp phone number for Patient and Doctor password recovery."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="recovery_phone")
    phone = models.CharField(max_length=24, db_index=True)
    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["phone"],
                condition=models.Q(is_verified=True),
                name="uniq_verified_recovery_phone",
            )
        ]

    def __str__(self) -> str:
        return f"RecoveryPhone<{self.user.username}: {self.phone} verified={self.is_verified}>"


class WhatsAppOTPChallenge(models.Model):
    """Short-lived HMAC-hashed 6-digit OTP challenge for WhatsApp verification & reset."""

    PURPOSE_VERIFY_PHONE = "verify_phone"
    PURPOSE_RESET_PASSWORD = "reset_password"
    PURPOSE_CHOICES = [
        (PURPOSE_VERIFY_PHONE, "Verify Phone"),
        (PURPOSE_RESET_PASSWORD, "Reset Password"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="whatsapp_otp_challenges",
    )
    phone = models.CharField(max_length=24, db_index=True)
    purpose = models.CharField(max_length=24, choices=PURPOSE_CHOICES)
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(
        cls,
        *,
        phone: str,
        purpose: str,
        user: User | None = None,
        ttl_minutes: int = 5,
        cooldown_seconds: int = 60,
        max_per_window: int = 5,
    ) -> tuple["WhatsAppOTPChallenge | None", str | None, int | None]:
        return _issue_otp_challenge(
            cls,
            target_field="phone",
            target_value=phone,
            purpose=purpose,
            user=user,
            ttl_minutes=ttl_minutes,
            cooldown_seconds=cooldown_seconds,
            max_per_window=max_per_window,
        )

    @classmethod
    def verify_and_consume(
        cls,
        *,
        phone: str,
        purpose: str,
        raw_otp: str,
        user: User | None = None,
        max_attempts: int = 5,
    ) -> tuple[bool, str]:
        return _verify_otp_challenge(
            cls,
            target_field="phone",
            target_value=phone,
            purpose=purpose,
            raw_otp=raw_otp,
            user=user,
            max_attempts=max_attempts,
            wrong_msg="Incorrect OTP. Please double-check your WhatsApp message.",
        )

    def __str__(self) -> str:
        return f"WhatsAppOTP<{self.purpose} {self.phone}>"


class UserVerifiedEmail(models.Model):
    """Verified email address for Patient and Doctor password recovery."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="verified_email")
    email = models.EmailField(db_index=True)
    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email"],
                condition=models.Q(is_verified=True),
                name="uniq_verified_recovery_email",
            )
        ]

    def __str__(self) -> str:
        return f"VerifiedEmail<{self.user.username}: {self.email} verified={self.is_verified}>"


class EmailOTPChallenge(models.Model):
    """Short-lived HMAC-hashed 6-digit OTP challenge for Email verification & password reset."""

    PURPOSE_VERIFY_EMAIL = "verify_email"
    PURPOSE_RESET_PASSWORD = "reset_password"
    PURPOSE_CHOICES = [
        (PURPOSE_VERIFY_EMAIL, "Verify Email"),
        (PURPOSE_RESET_PASSWORD, "Reset Password"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="email_otp_challenges",
    )
    email = models.EmailField(db_index=True)
    purpose = models.CharField(max_length=24, choices=PURPOSE_CHOICES)
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(
        cls,
        *,
        email: str,
        purpose: str,
        user: User | None = None,
        ttl_minutes: int = 5,
        cooldown_seconds: int = 60,
        max_per_window: int = 5,
    ) -> tuple["EmailOTPChallenge | None", str | None, int | None]:
        return _issue_otp_challenge(
            cls,
            target_field="email",
            target_value=email,
            purpose=purpose,
            user=user,
            ttl_minutes=ttl_minutes,
            cooldown_seconds=cooldown_seconds,
            max_per_window=max_per_window,
        )

    @classmethod
    def verify_and_consume(
        cls,
        *,
        email: str,
        purpose: str,
        raw_otp: str,
        user: User | None = None,
        max_attempts: int = 5,
    ) -> tuple[bool, str]:
        return _verify_otp_challenge(
            cls,
            target_field="email",
            target_value=email,
            purpose=purpose,
            raw_otp=raw_otp,
            user=user,
            max_attempts=max_attempts,
            wrong_msg="Incorrect OTP. Please double-check your email inbox.",
        )

    def __str__(self) -> str:
        return f"EmailOTP<{self.purpose} {self.email}>"
