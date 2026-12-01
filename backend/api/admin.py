"""
Django admin configuration for NFC Medical ID.

Sensitive fields (tag_token) are visible in admin but marked read-only
for the patient's own views to prevent accidental changes.
is_verified for Doctor is explicitly included so admins can approve accounts.
AccessLog is read-only in admin — no editing or deleting audit records.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import (
    AccessLog,
    Doctor,
    DoctorDevice,
    EmergencyContact,
    MedicalRecord,
    Patient,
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
    DoctorBiometricProfile,
    DoctorFaceVerificationLog,
    DoctorFaceChallenge,
)


# ── Inline admins ──────────────────────────────────────────────────────────────

class PatientInline(admin.StackedInline):
    model = Patient
    can_delete = False
    verbose_name_plural = "Patient Profile"
    readonly_fields = ("tag_token", "created_at", "updated_at")
    fields = (
        "photo",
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
        "show_blood_group",
        "show_allergies",
        "show_conditions",
        "is_tag_active",
        "access_pin",
        "tag_token",
        "tag_linked_at",
        "created_at",
        "updated_at",
    )


class DoctorInline(admin.StackedInline):
    model = Doctor
    can_delete = False
    verbose_name_plural = "Doctor Profile"
    fields = ("license_no", "is_verified", "created_at")
    readonly_fields = ("created_at",)


# ── Extended User admin ────────────────────────────────────────────────────────

class UserAdmin(BaseUserAdmin):
    inlines = (PatientInline, DoctorInline)


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


# ── Patient admin ──────────────────────────────────────────────────────────────

@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("user", "blood_group", "city", "dob", "gender", "tag_linked_at", "created_at")
    search_fields = ("user__username", "user__first_name", "user__last_name", "city")
    readonly_fields = ("tag_token", "created_at", "updated_at")
    fields = (
        "user",
        "photo",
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
        "show_blood_group",
        "show_allergies",
        "show_conditions",
        "is_tag_active",
        "access_pin",
        "tag_token",
        "tag_linked_at",
        "created_at",
        "updated_at",
    )


# ── Emergency contact admin ────────────────────────────────────────────────────

@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = ("patient", "name", "phone", "relation")
    search_fields = ("patient__user__username", "name")


# ── Doctor admin (is_verified editable here only) ─────────────────────────────

@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ("user", "license_no", "is_verified", "licence_verified", "created_at")
    list_filter = ("is_verified", "licence_verified")
    search_fields = ("user__username", "user__first_name", "user__last_name", "license_no")
    readonly_fields = ("created_at",)
    fields = ("user", "license_no", "is_verified", "licence_verified", "licence_document", "created_at")


# ── Medical record admin ───────────────────────────────────────────────────────

@admin.register(MedicalRecord)
class MedicalRecordAdmin(admin.ModelAdmin):
    list_display = ("patient", "created_at", "updated_at")
    search_fields = ("patient__user__username",)
    readonly_fields = ("created_at", "updated_at")


# ── Doctor devices admin (revocation by admin) ───────────────────────────────

@admin.register(DoctorDevice)
class DoctorDeviceAdmin(admin.ModelAdmin):
    list_display = (
        "doctor",
        "device_name",
        "device_id",
        "is_revoked",
        "ip_address",
        "last_used_at",
        "registered_at",
    )
    list_filter = ("is_revoked", "doctor")
    search_fields = (
        "doctor__user__username",
        "doctor__user__last_name",
        "device_id",
        "device_name",
    )
    readonly_fields = ("registered_at", "last_used_at")
    actions = ["revoke_devices", "activate_devices"]

    @admin.action(description="Revoke selected doctor devices")
    def revoke_devices(self, request, queryset):
        count = queryset.update(is_revoked=True)
        self.message_user(request, f"{count} device(s) successfully revoked.")

    @admin.action(description="Activate selected doctor devices")
    def activate_devices(self, request, queryset):
        count = queryset.update(is_revoked=False)
        self.message_user(request, f"{count} device(s) successfully activated.")


# ── Access log admin (read-only) ───────────────────────────────────────────────

@admin.register(AccessLog)
class AccessLogAdmin(admin.ModelAdmin):
    list_display = (
        "doctor",
        "user",
        "role",
        "patient",
        "purpose",
        "device",
        "identity_confirmed",
        "is_break_glass",
        "timestamp",
        "ip_address",
    )
    readonly_fields = (
        "doctor",
        "user",
        "role",
        "patient",
        "purpose",
        "device",
        "identity_confirmed",
        "is_break_glass",
        "break_glass_reason",
        "timestamp",
        "ip_address",
    )
    list_filter = ("role", "is_break_glass", "identity_confirmed", "timestamp")
    search_fields = ("doctor__user__username", "user__username", "patient__user__username", "purpose", "device__device_name", "break_glass_reason")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ── Scan Alert admin ──────────────────────────────────────────────────────────

@admin.register(ScanAlert)
class ScanAlertAdmin(admin.ModelAdmin):
    list_display = ("patient", "recipient_name", "recipient_phone", "timestamp", "is_delivered")
    list_filter = ("is_delivered", "timestamp")
    search_fields = ("patient__user__username", "recipient_name", "recipient_phone")
    readonly_fields = ("patient", "timestamp", "ip_address", "user_agent", "recipient_name", "recipient_phone", "alert_message", "is_delivered")

    def has_add_permission(self, request):
        return False



# ── Insurance & Hospital Claims Admin ─────────────────────────────────────────

@admin.register(InsuranceCompany)
class InsuranceCompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "email", "phone", "is_active")
    search_fields = ("name", "code")
    list_filter = ("is_active",)


@admin.register(InsurancePlan)
class InsurancePlanAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "coverage_percentage", "co_pay_percentage", "max_coverage_limit")
    list_filter = ("company",)
    search_fields = ("name", "company__name")


@admin.register(PatientPolicy)
class PatientPolicyAdmin(admin.ModelAdmin):
    list_display = ("patient", "plan", "policy_number", "valid_from", "valid_to", "is_active")
    list_filter = ("is_active", "plan__company")
    search_fields = ("patient__user__username", "policy_number", "plan__name")


@admin.register(Receptionist)
class ReceptionistAdmin(admin.ModelAdmin):
    list_display = ("user", "employee_id", "is_verified")
    list_filter = ("is_verified",)
    search_fields = ("user__username", "employee_id")


@admin.register(ClaimsOfficer)
class ClaimsOfficerAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "employee_id", "is_verified")
    list_filter = ("company", "is_verified")
    search_fields = ("user__username", "company__name", "employee_id")


@admin.register(Admission)
class AdmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "doctor", "admission_date", "discharge_date", "status")
    list_filter = ("status", "admission_date")
    search_fields = ("patient__user__username", "diagnosis", "treatment")


class BillItemInline(admin.TabularInline):
    model = BillItem
    extra = 1


@admin.register(Bill)
class BillAdmin(admin.ModelAdmin):
    list_display = ("id", "admission", "total_amount", "non_payable_amount", "status", "created_at")
    list_filter = ("status", "created_at")
    inlines = [BillItemInline]


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "insurance_company",
        "policy",
        "claimed_amount",
        "eligible_amount",
        "settlement_amount",
        "status",
        "claim_reference_number",
        "created_at",
    )
    list_filter = ("status", "insurance_company")
    search_fields = ("claim_reference_number", "policy__policy_number", "insurance_company__name")


# ── Phase 14: Face Biometric Authentication Admin ────────────────────────────

from .models import (
    DoctorFaceTemplate,
    AuthAuditLog,
    AccessSession,
    ClinicalVisit,
    Prescription,
    VerificationCheck,
    InsurerSubmission,
    Allergy,
    PendingChange,
)


@admin.register(AccessSession)
class AccessSessionAdmin(admin.ModelAdmin):
    list_display = ["doctor", "patient", "purpose", "started_at", "expires_at", "is_active"]
    list_filter = ["purpose", "is_active"]


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ["visit", "drug", "dose", "frequency", "duration"]


@admin.register(VerificationCheck)
class VerificationCheckAdmin(admin.ModelAdmin):
    list_display = ["visit", "checked_by", "status", "identity_confirmed", "flagged_for_admin", "checked_at"]
    list_filter = ["status", "flagged_for_admin"]


@admin.register(InsurerSubmission)
class InsurerSubmissionAdmin(admin.ModelAdmin):
    list_display = ["bill", "status", "sent_at", "created_at"]
    list_filter = ["status"]


@admin.register(ClinicalVisit)
class ClinicalVisitAdmin(admin.ModelAdmin):
    list_display = ["patient", "doctor", "visit_date", "diagnosis"]
    ordering = ["-visit_date"]


@admin.register(Allergy)
class AllergyAdmin(admin.ModelAdmin):
    list_display = ["patient", "name", "source", "status", "added_at"]
    list_filter = ["source", "status"]


@admin.register(PendingChange)
class PendingChangeAdmin(admin.ModelAdmin):
    list_display = ["patient", "field", "old_value", "new_value", "source", "status", "created_at"]
    list_filter = ["status", "source", "field"]


@admin.register(DoctorFaceTemplate)
class DoctorFaceTemplateAdmin(admin.ModelAdmin):
    list_display = ['doctor', 'model_name', 'consent_given', 'enrolled_at', 'updated_at']
    readonly_fields = ['enrolled_at', 'updated_at', 'enrolled_ip', 'embedding_encrypted']


@admin.register(AuthAuditLog)
class AuthAuditLogAdmin(admin.ModelAdmin):
    list_display = ['timestamp', 'user', 'step', 'success', 'ip_address', 'detail']
    readonly_fields = ['timestamp', 'user', 'step', 'success', 'ip_address', 'user_agent', 'detail']
    ordering = ['-timestamp']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DoctorBiometricProfile)
class DoctorBiometricProfileAdmin(admin.ModelAdmin):
    list_display = [
        'doctor',
        'model_name',
        'embedding_dim',
        'encryption_key_version',
        'enrollment_status',
        'consent_status',
        'is_locked',
        'last_verified_at',
    ]
    list_filter = ['enrollment_status', 'consent_status', 'is_locked', 'model_name']
    readonly_fields = [
        'encrypted_embedding',
        'encryption_key_version',
        'embedding_dim',
        'model_name',
        'consent_given_at',
        'consent_withdrawn_at',
        'created_at',
        'updated_at',
        'last_verified_at',
    ]


@admin.register(DoctorFaceVerificationLog)
class DoctorFaceVerificationLogAdmin(admin.ModelAdmin):
    list_display = [
        'timestamp',
        'doctor',
        'actor',
        'event_type',
        'verification_status',
        'liveness_status',
        'failure_reason',
    ]
    list_filter = ['event_type', 'verification_status', 'liveness_status']
    readonly_fields = [
        'timestamp',
        'doctor',
        'actor',
        'event_type',
        'verification_status',
        'liveness_status',
        'pad_score',
        'failure_reason',
        'device_information',
        'prev_hash',
        'event_hash',
    ]
    ordering = ['-timestamp']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DoctorFaceChallenge)
class DoctorFaceChallengeAdmin(admin.ModelAdmin):
    list_display = ['doctor', 'challenge_type', 'purpose', 'expires_at', 'used_at', 'created_at']
    readonly_fields = ['challenge_nonce_hash', 'created_at', 'used_at']
