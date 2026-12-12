"""
URL patterns for the api app.

Auth endpoints (login / refresh / logout) are provided by SimpleJWT.
All patient-facing endpoints are under /api/patient/.
The doctor record endpoint is /api/records/<tag_token>/.
The public (no-auth) endpoint is /api/public/<tag_token>/.
"""

from django.urls import path
from rest_framework_simplejwt.views import (
    TokenRefreshView,
    TokenBlacklistView,
)
from .token import RoleTokenObtainPairView

from .views import (
    AccessLogView,
    ApiRootView,
    BreakGlassRecordView,
    ConfirmIdentityView,
    DoctorAISummaryView,
    DoctorDeviceListView,
    DoctorLocationView,
    DoctorProfileView,
    DoctorRecordPhotoView,
    DoctorRecordView,
    EmergencyContactDetailView,
    EmergencyContactListCreateView,
    HealthCheckView,
    MedicalRecordDetailView,
    MedicalRecordListCreateView,
    PatientAISummaryView,
    PatientMePhotoView,
    PatientBloodGroupProofView,
    PatientMeView,
    PatientProfileView,
    PatientReportLostView,
    PatientScanAlertListView,
    ProtectedPatientProfileView,
    PublicTagView,
    PublicTagLocationView,
    PublicMaskedCallView,
    PublicVoiceTokenView,
    PublicSendSmsView,
    PublicWhatsAppRedirectView,
    TwilioVoiceWebhookView,
    RegenTokenView,
    RegisterView,
    ReceptionistPatientSearchView,
    ReceptionistDoctorListView,
    ReceptionistAdmissionListCreateView,
    ReceptionistAdmissionDetailView,
    ReceptionistAdmissionDischargeView,
    ReceptionistBillItemCreateView,
    ReceptionistBillItemDeleteView,
    ReceptionistBillFinalizeView,
    ReceptionistPreAuthSubmitView,
    ReceptionistInsurancePlanListView,
    ReceptionistPatientPolicyCreateView,
    ClaimsOfficerClaimListView,
    ClaimsOfficerClaimDetailView,
    ClaimsOfficerCalculatePayoutView,
    ClaimsOfficerAdjudicateView,
    PatientAdmissionListView,
    PatientAdmissionDetailView,
    PatientBillPayView,
    PatientDocumentListCreateView,
    PatientDocumentDetailView,
    PatientDocumentDownloadView,
    DoctorPatientDocumentDownloadView,
    PatientDashboardView,
    MeDocumentListCreateView,
    MeDocumentDownloadView,
    MePendingChangeListView,
    MePendingChangeActionView,
    DoctorPatientAllergyView,
    MeAccessHistoryView,
    DoctorPatientSearchView,
    DoctorPatientDocumentUploadView,
    DoctorPatientAccessView,
    DoctorPatientChatView,
    DoctorCreateVisitView,
    DoctorVerifyVisitView,
    BillingQueueView,
    BillingDetailEditView,
    BillingApproveView,
    BillingRejectView,
)
from .receptionist_views import (
    BillingVerifyView,
    BillingSendToPatientView,
    BillingAddDischargeView,
    BillingSendClaimView,
    ReceptionistPendingCheckupsView,
    ReceptionistGenerateBillView,
    BedListView,
    BedMarkCleanedView,
    AdmissionBedAssignView,
    AdmissionTransferBedView,
    AdmissionDischargeBedView,
    MeBillListView,
    MeBillConfirmView,
    MeBillDisputeView,
    MeBillClaimConsentView,
    NotificationListView,
    NotificationMarkReadView,
)
from .insurer_views import (
    InsurerClaimApproveView,
    InsurerClaimDetailView,
    InsurerClaimListView,
    InsurerClaimRejectView,
    InsurerClaimRequestInfoView,
    InsurerClaimRunAICheckView,
)
from .face_views import (
    DoctorPasswordLoginView,
    PortalLoginView,
    DoctorFaceEnrollView,
    DoctorFaceReEnrollView,
    DoctorFaceVerifyView,
    DoctorFaceLivenessView,
    DoctorFaceStatusView,
    DoctorFaceTemplateDeleteView,
    DoctorBiometricConsentView,
    DoctorFaceResetView,
    DoctorFaceDiagnosticView,
)
from .email_otp import (
    SignupEmailSendOtpView,
    EmailVerificationStatusView,
    EmailVerificationSendOtpView,
    EmailVerificationConfirmOtpView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
)

urlpatterns = [
    # ── Root API Directory ───────────────────────────────────────────────────
    path("", ApiRootView.as_view(), name="api-root"),

    # ── Public (no auth) ──────────────────────────────────────────────────────
    path(
        "public/<str:tag_token>/",
        PublicTagView.as_view(),
        name="public-tag",
    ),
    path(
        "public/<str:tag_token>/location/",
        PublicTagLocationView.as_view(),
        name="public-tag-location",
    ),
    path(
        "public/<str:tag_token>/masked-call/",
        PublicMaskedCallView.as_view(),
        name="public-masked-call",
    ),
    path(
        "public/<str:tag_token>/voice-token/",
        PublicVoiceTokenView.as_view(),
        name="public-voice-token",
    ),
    path(
        "public/<str:tag_token>/whatsapp/",
        PublicWhatsAppRedirectView.as_view(),
        name="public-whatsapp-redirect",
    ),
    path(
        "public/<str:tag_token>/send-sms/",
        PublicSendSmsView.as_view(),
        name="public-send-sms",
    ),
    path(
        "telephony/twilio/voice/",
        TwilioVoiceWebhookView.as_view(),
        name="twilio-voice-webhook",
    ),

    # ── Protected Verified Identity & Role-Scoped Profile ───────────────────
    path(
        "tags/<str:tag_token>/profile/",
        ProtectedPatientProfileView.as_view(),
        name="protected-tag-profile",
    ),
    path(
        "tags/<str:tag_token>/doctor-location/",
        DoctorLocationView.as_view(),
        name="doctor-location",
    ),

    # ── Auth ──────────────────────────────────────────────────────────────────
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/register/send-email-otp/", SignupEmailSendOtpView.as_view(), name="auth-register-send-email-otp"),
    path("auth/login/", RoleTokenObtainPairView.as_view(), name="auth-login"),
    path("auth/portal-login/", PortalLoginView.as_view(), name="auth-portal-login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="auth-refresh"),
    path("auth/logout/", TokenBlacklistView.as_view(), name="auth-logout"),
    path("auth/email-verification/", EmailVerificationStatusView.as_view(), name="auth-email-verification"),
    path("auth/email-verification/send-otp/", EmailVerificationSendOtpView.as_view(), name="auth-email-verification-send-otp"),
    path("auth/email-verification/verify-otp/", EmailVerificationConfirmOtpView.as_view(), name="auth-email-verification-verify-otp"),
    path("auth/password-reset/request/", PasswordResetRequestView.as_view(), name="auth-password-reset-request"),
    path("auth/password-reset/confirm/", PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),

    # ── Doctor ────────────────────────────────────────────────────────────────
    path(
        "records/<str:tag_token>/",
        DoctorRecordView.as_view(),
        name="doctor-records",
    ),
    path(
        "records/<str:tag_token>/photo/",
        DoctorRecordPhotoView.as_view(),
        name="doctor-record-photo",
    ),
    path(
        "records/<str:tag_token>/break-glass/",
        BreakGlassRecordView.as_view(),
        name="doctor-records-break-glass",
    ),
    path(
        "records/<str:tag_token>/documents/<int:pk>/download/",
        DoctorPatientDocumentDownloadView.as_view(),
        name="doctor-document-download",
    ),
    path(
        "records/<str:tag_token>/ai-summary/",
        DoctorAISummaryView.as_view(),
        name="doctor-ai-summary",
    ),
    path(
        "records/<str:tag_token>/confirm-identity/",
        ConfirmIdentityView.as_view(),
        name="doctor-confirm-identity",
    ),
    path("doctor/profile/", DoctorProfileView.as_view(), name="doctor-profile"),
    path("doctor/devices/", DoctorDeviceListView.as_view(), name="doctor-devices"),

    # ── Phase 14+: Doctor Face Biometric Authentication (ArcFace + PAD + AES-256-GCM) ─
    path('doctor/login/', DoctorPasswordLoginView.as_view(), name='doctor-password-login'),
    path('doctor/face/enroll', DoctorFaceEnrollView.as_view(), name='doctor-face-enroll-v2-noslash'),
    path('doctor/face/enroll/', DoctorFaceEnrollView.as_view(), name='doctor-face-enroll-v2'),
    path('doctor/face/re-enroll', DoctorFaceReEnrollView.as_view(), name='doctor-face-reenroll-noslash'),
    path('doctor/face/re-enroll/', DoctorFaceReEnrollView.as_view(), name='doctor-face-reenroll'),
    path('doctor/face/verify', DoctorFaceVerifyView.as_view(), name='doctor-face-verify-v2-noslash'),
    path('doctor/face/verify/', DoctorFaceVerifyView.as_view(), name='doctor-face-verify-v2'),
    path('doctor/face/liveness', DoctorFaceLivenessView.as_view(), name='doctor-face-liveness-noslash'),
    path('doctor/face/liveness/', DoctorFaceLivenessView.as_view(), name='doctor-face-liveness'),
    path('doctor/face/status', DoctorFaceStatusView.as_view(), name='doctor-face-status-noslash'),
    path('doctor/face/status/', DoctorFaceStatusView.as_view(), name='doctor-face-status'),
    path('doctor/face/template', DoctorFaceTemplateDeleteView.as_view(), name='doctor-face-template-delete-noslash'),
    path('doctor/face/template/', DoctorFaceTemplateDeleteView.as_view(), name='doctor-face-template-delete'),
    path('doctor/face/consent', DoctorBiometricConsentView.as_view(), name='doctor-face-consent-noslash'),
    path('doctor/face/consent/', DoctorBiometricConsentView.as_view(), name='doctor-face-consent'),
    path('doctor/face-enroll/', DoctorFaceEnrollView.as_view(), name='doctor-face-enroll'),
    path('doctor/face-verify/', DoctorFaceVerifyView.as_view(), name='doctor-face-verify'),
    path('auth/doctor/login/', DoctorPasswordLoginView.as_view(), name='auth-doctor-login'),
    path('auth/doctor/face/', DoctorFaceVerifyView.as_view(), name='auth-doctor-face'),
    path('doctor/face-reset/<int:doctor_id>/', DoctorFaceResetView.as_view(), name='doctor-face-reset'),
    path('doctor/face-diagnostic/', DoctorFaceDiagnosticView.as_view(), name='doctor-face-diagnostic'),

    # ── Authorized Doctor Dashboard & Billing Hand-Off ──────────────────────
    path("doctor/patients/", DoctorPatientSearchView.as_view(), name="doctor-patient-search"),
    path("doctor/patients/<str:tag_token>/", DoctorPatientAccessView.as_view(), name="doctor-patient-access"),
    path("doctor/patients/<str:tag_token>/ai-chat/", DoctorPatientChatView.as_view(), name="doctor-patient-ai-chat"),
    path("doctor/patients/<str:tag_token>/documents/", DoctorPatientDocumentUploadView.as_view(), name="doctor-patient-document-upload"),
    path("doctor/patients/<str:tag_token>/visits/", DoctorCreateVisitView.as_view(), name="doctor-patient-visits"),
    path("doctor/visits/<int:pk>/verify/", DoctorVerifyVisitView.as_view(), name="doctor-visit-verify"),
    path("billing/queue/", BillingQueueView.as_view(), name="billing-queue"),
    path("billing/<int:pk>/", BillingDetailEditView.as_view(), name="billing-edit"),
    path("billing/<int:pk>/items/", BillingDetailEditView.as_view(), name="billing-items-edit"),
    path("billing/<int:pk>/verify/", BillingVerifyView.as_view(), name="billing-verify"),
    path("billing/<int:pk>/send-to-patient/", BillingSendToPatientView.as_view(), name="billing-send-to-patient"),
    path("billing/<int:pk>/add-discharge/", BillingAddDischargeView.as_view(), name="billing-add-discharge"),
    path("billing/<int:pk>/send-claim/", BillingSendClaimView.as_view(), name="billing-send-claim"),
    path("receptionist/checkups/pending/", ReceptionistPendingCheckupsView.as_view(), name="receptionist-pending-checkups"),
    path("receptionist/checkups/<int:pk>/generate-bill/", ReceptionistGenerateBillView.as_view(), name="receptionist-generate-bill"),
    path("billing/<int:pk>/approve/", BillingApproveView.as_view(), name="billing-approve"),
    path("billing/<int:pk>/reject/", BillingRejectView.as_view(), name="billing-reject"),

    # ── Bed Management & Admissions ───────────────────────────────────────────
    path("beds/", BedListView.as_view(), name="bed-list"),
    path("beds/<int:pk>/mark-cleaned/", BedMarkCleanedView.as_view(), name="bed-mark-cleaned"),
    path("admissions/", AdmissionBedAssignView.as_view(), name="admission-list-create"),
    path("admissions/<int:pk>/transfer/", AdmissionTransferBedView.as_view(), name="admission-transfer"),
    path("admissions/<int:pk>/discharge/", AdmissionDischargeBedView.as_view(), name="admission-discharge"),

    # ── Patient Bills, Confirmation, Claim Consent & Notifications ────────────
    path("me/bills/", MeBillListView.as_view(), name="patient-me-bills"),
    path("me/bills/<int:pk>/confirm/", MeBillConfirmView.as_view(), name="patient-me-bill-confirm"),
    path("me/bills/<int:pk>/dispute/", MeBillDisputeView.as_view(), name="patient-me-bill-dispute"),
    path("me/bills/<int:pk>/claim-consent/", MeBillClaimConsentView.as_view(), name="patient-me-bill-consent"),
    path("notifications/", NotificationListView.as_view(), name="notifications-list"),
    path("notifications/<int:pk>/read/", NotificationMarkReadView.as_view(), name="notifications-mark-read"),

    # ── Patient profile & token (/api/me/ & legacy /api/patient/profile/) ─────
    path("me/", PatientMeView.as_view(), name="patient-me"),
    path("me/dashboard/", PatientDashboardView.as_view(), name="patient-me-dashboard"),
    path("me/documents/", MeDocumentListCreateView.as_view(), name="patient-me-documents"),
    path("me/documents/<int:pk>/download/", MeDocumentDownloadView.as_view(), name="patient-me-document-download"),
    path("me/pending-changes/", MePendingChangeListView.as_view(), name="patient-me-pending-changes"),
    path("me/pending-changes/<int:pk>/confirm/", MePendingChangeActionView.as_view(), {"action": "confirm"}, name="patient-me-pending-confirm"),
    path("me/pending-changes/<int:pk>/reject/", MePendingChangeActionView.as_view(), {"action": "reject"}, name="patient-me-pending-reject"),
    path("me/access-history/", MeAccessHistoryView.as_view(), name="patient-me-access-history"),
    path("doctor/patients/<str:tag_token>/allergies/", DoctorPatientAllergyView.as_view(), name="doctor-patient-allergies"),
    path("me/photo/", PatientMePhotoView.as_view(), name="patient-me-photo"),
    path("me/blood-group-proof/", PatientBloodGroupProofView.as_view(), name="patient-me-blood-group-proof"),
    path("patient/profile/", PatientProfileView.as_view(), name="patient-profile"),
    path("patient/regen-token/", RegenTokenView.as_view(), name="patient-regen-token"),
    path("patient/report-lost/", PatientReportLostView.as_view(), name="patient-report-lost"),
    path("patient/ai-summary/", PatientAISummaryView.as_view(), name="patient-ai-summary"),
    path("patient/scan-alerts/", PatientScanAlertListView.as_view(), name="patient-scan-alerts"),
    path("patient/documents/", PatientDocumentListCreateView.as_view(), name="patient-documents-list-create"),
    path("patient/documents/<int:pk>/", PatientDocumentDetailView.as_view(), name="patient-documents-detail"),
    path("patient/documents/<int:pk>/download/", PatientDocumentDownloadView.as_view(), name="patient-documents-download"),

    # ── Emergency contacts ────────────────────────────────────────────────────
    path(
        "patient/contacts/",
        EmergencyContactListCreateView.as_view(),
        name="patient-contacts-list",
    ),
    path(
        "patient/contacts/<int:pk>/",
        EmergencyContactDetailView.as_view(),
        name="patient-contacts-detail",
    ),

    # ── Medical records ───────────────────────────────────────────────────────
    path(
        "patient/records/",
        MedicalRecordListCreateView.as_view(),
        name="patient-records-list",
    ),
    path(
        "patient/records/<int:pk>/",
        MedicalRecordDetailView.as_view(),
        name="patient-records-detail",
    ),

    # ── Access log ────────────────────────────────────────────────────────────
    path("patient/access-log/", AccessLogView.as_view(), name="patient-access-log"),

    # ── Phase 7: Receptionist Workflow ─────────────────────────────────────────
    path("receptionist/patients/", ReceptionistPatientSearchView.as_view(), name="receptionist-patients"),
    path("receptionist/doctors/", ReceptionistDoctorListView.as_view(), name="receptionist-doctors"),
    path("receptionist/admissions/", ReceptionistAdmissionListCreateView.as_view(), name="receptionist-admissions"),
    path("receptionist/admissions/<int:pk>/", ReceptionistAdmissionDetailView.as_view(), name="receptionist-admission-detail"),
    path("receptionist/admissions/<int:pk>/discharge/", ReceptionistAdmissionDischargeView.as_view(), name="receptionist-admission-discharge"),
    path("receptionist/admissions/<int:admission_id>/pre-auth/", ReceptionistPreAuthSubmitView.as_view(), name="receptionist-pre-auth"),
    path("receptionist/insurance-plans/", ReceptionistInsurancePlanListView.as_view(), name="receptionist-insurance-plans"),
    path("receptionist/patients/<int:patient_id>/policies/", ReceptionistPatientPolicyCreateView.as_view(), name="receptionist-patient-policy-create"),
    path("receptionist/bills/<int:bill_id>/items/", ReceptionistBillItemCreateView.as_view(), name="receptionist-bill-items"),
    path("receptionist/bills/<int:bill_id>/items/<int:item_id>/", ReceptionistBillItemDeleteView.as_view(), name="receptionist-bill-item-delete"),
    path("receptionist/bills/<int:bill_id>/finalize/", ReceptionistBillFinalizeView.as_view(), name="receptionist-bill-finalize"),

    # ── Phase 8: Insurance Claims Adjudication (Claims Officer) ────────────────
    path("claims/", ClaimsOfficerClaimListView.as_view(), name="claims-list"),
    path("claims/<int:pk>/", ClaimsOfficerClaimDetailView.as_view(), name="claims-detail"),
    path("claims/<int:pk>/calculate/", ClaimsOfficerCalculatePayoutView.as_view(), name="claims-calculate"),
    path("claims/<int:pk>/adjudicate/", ClaimsOfficerAdjudicateView.as_view(), name="claims-adjudicate"),

    # ── Phase 9: Patient In-Patient Bills & Insurance Settlements ─────────────
    path("patient/admissions/", PatientAdmissionListView.as_view(), name="patient-admissions"),
    path("patient/admissions/<int:pk>/", PatientAdmissionDetailView.as_view(), name="patient-admission-detail"),
    path("patient/bills/<int:pk>/pay/", PatientBillPayView.as_view(), name="patient-bill-pay"),

    # ── Simulated Insurer Demo Review (demo-only role: insurer_reviewer) ──────
    path("insurer/claims/", InsurerClaimListView.as_view(), name="insurer-claim-list"),
    path("insurer/claims/<int:pk>/", InsurerClaimDetailView.as_view(), name="insurer-claim-detail"),
    path("insurer/claims/<int:pk>/run-ai-check/", InsurerClaimRunAICheckView.as_view(), name="insurer-claim-run-ai"),
    path("insurer/claims/<int:pk>/approve/", InsurerClaimApproveView.as_view(), name="insurer-claim-approve"),
    path("insurer/claims/<int:pk>/reject/", InsurerClaimRejectView.as_view(), name="insurer-claim-reject"),
    path("insurer/claims/<int:pk>/request-info/", InsurerClaimRequestInfoView.as_view(), name="insurer-claim-request-info"),
    path("health/", HealthCheckView.as_view(), name="health-check"),
]
