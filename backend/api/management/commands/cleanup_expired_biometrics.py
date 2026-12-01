"""
Management command to enforce HealthTag biometric retention and challenge expiry policy.
Usage: python manage.py cleanup_expired_biometrics
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from api.models import DoctorBiometricProfile, DoctorFaceChallenge, DoctorFaceVerificationLog


class Command(BaseCommand):
    help = "Scrub expired doctor biometric templates past retention policy and prune old challenges."

    def handle(self, *args, **options):
        now = timezone.now()
        expired_profiles = DoctorBiometricProfile.objects.filter(
            retention_expires_at__isnull=False,
            retention_expires_at__lte=now,
            enrollment_status=DoctorBiometricProfile.ENROLL_ENROLLED,
        ).select_related("doctor")

        scrubbed = 0
        for profile in expired_profiles:
            doc = profile.doctor
            profile.secure_delete(withdraw_consent=False)
            profile.enrollment_status = DoctorBiometricProfile.ENROLL_RE_ENROLL_REQUIRED
            profile.save(update_fields=["enrollment_status", "updated_at"])
            doc.face_enrolled = False
            doc.save(update_fields=["face_enrolled"])
            DoctorFaceVerificationLog.objects.create(
                doctor=doc,
                actor=None,
                event_type="RETENTION_EXPIRED",
                verification_status="revoked",
                liveness_status="not_checked",
                failure_reason="retention_policy_expired",
                device_information={"source": "management_command"},
            )
            scrubbed += 1

        challenges_deleted, _ = DoctorFaceChallenge.objects.filter(expires_at__lt=now).delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"Retention enforcement complete: scrubbed={scrubbed} profiles, pruned={challenges_deleted} expired challenges."
            )
        )
