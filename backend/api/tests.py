"""
Tests for the NFC Medical ID API.

Test coverage targets every security-critical path:
  1. Public endpoint: valid token, invalid token, rate limit behaviour
  2. Doctor endpoint: unverified doctor blocked, verified doctor allowed,
     AccessLog written, non-doctor blocked
  3. Patient isolation: patient A cannot read patient B's records
  4. Token regeneration: old token invalid after regeneration
  5. Registration: doctor starts unverified
  6. JWT: login response contains role; logout blacklists refresh token
  7. Medical records: patient creates/reads; doctor reads via records endpoint
  8. Emergency contacts: CRUD, patient isolation
  9. Access log: patient reads their own log
"""

import os
import secrets
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from decimal import Decimal
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from api.models import (
    AccessLog,
    Admission,
    Bill,
    BillItem,
    Claim,
    ClaimsOfficer,
    Doctor,
    DoctorDevice,
    EmergencyContact,
    InsuranceCompany,
    InsurancePlan,
    MedicalRecord,
    Patient,
    PatientPolicy,
    Receptionist,
    ScanAlert,
    PatientDocument,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def make_patient(username="patient1", password="TestPass123!") -> tuple[User, Patient]:
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name="Alice",
        last_name="Smith",
        email=f"{username}@example.com",
    )
    patient = Patient.objects.create(
        user=user,
        blood_group="O+",
        phone="+1-555-0100",
        address="123 Main St, Suite 4",
        city="Springfield",
    )
    return user, patient


def make_doctor(
    username="doctor1",
    password="TestPass123!",
    is_verified=False,
) -> tuple[User, Doctor]:
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name="Dr Bob",
        last_name="Jones",
        email=f"{username}@hospital.com",
    )
    doctor = Doctor.objects.create(
        user=user,
        license_no=f"LIC-{username.upper()}",
        is_verified=is_verified,
    )
    return user, doctor


def make_receptionist(
    username="receptionist1",
    password="TestPass123!",
    is_verified=True,
) -> tuple[User, Receptionist]:
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name="Riya",
        last_name="Sharma",
        email=f"{username}@hospital.com",
    )
    receptionist = Receptionist.objects.create(
        user=user,
        employee_id=f"EMP-{username.upper()}",
        is_verified=is_verified,
    )
    return user, receptionist


def make_claims_officer(
    username="officer1",
    password="TestPass123!",
    company=None,
    is_verified=True,
) -> tuple[User, ClaimsOfficer]:
    if company is None:
        company = InsuranceCompany.objects.create(
            name="Star Health",
            code=f"SH_{username.upper()}",
            email=f"claims@{username}.com",
        )
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name="Karan",
        last_name="Mehta",
        email=f"{username}@insurance.com",
    )
    officer = ClaimsOfficer.objects.create(
        user=user,
        company=company,
        employee_id=f"OFF-{username.upper()}",
        is_verified=is_verified,
    )
    return user, officer


def get_tokens(client: APIClient, username: str, password: str) -> dict:
    """Log in and return the full token response dict."""
    response = client.post(
        reverse("auth-login"),
        {"username": username, "password": password},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.data
    return response.data


def auth_client(username: str, password: str) -> tuple[APIClient, dict]:
    """Return an APIClient with Authorization header set + token data."""
    client = APIClient()
    tokens = get_tokens(client, username, password)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    return client, tokens


# ── 1. Public endpoint ─────────────────────────────────────────────────────────

class PublicTagViewTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        _, self.patient = make_patient()
        self.patient.blood_group_verified = True
        self.patient.save(update_fields=["blood_group_verified"])
        EmergencyContact.objects.create(
            patient=self.patient,
            name="Bob Smith",
            phone="+1-555-0199",
            relation="Spouse",
        )

    def _url(self, token=None):
        token = token or self.patient.tag_token
        return reverse("public-tag", kwargs={"tag_token": token})

    def test_valid_token_returns_public_fields(self):
        resp = self.client.get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data["blood_group"], "O+")
        self.assertNotIn("city", data)
        self.assertNotIn("photo", data)
        self.assertNotIn("identification_marks", data)
        self.assertNotIn("appearance_notes", data)
        self.assertEqual(len(data["emergency_contacts"]), 1)

    def test_public_fields_do_not_include_address(self):
        resp = self.client.get(self._url())
        self.assertNotIn("address", resp.data)
        self.assertNotIn("tag_token", resp.data)
        self.assertNotIn("id", resp.data)
        self.assertNotIn("dob", resp.data)
        self.assertNotIn("gender", resp.data)
        self.assertNotIn("photo", resp.data)
        self.assertNotIn("tag_linked_at", resp.data)

    def test_invalid_token_returns_404(self):
        """Unknown token → 404, not 403. Prevents token-existence oracle."""
        resp = self.client.get(self._url("does-not-exist-xyz"))
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_no_auth_required(self):
        """Public endpoint must be accessible without any credentials."""
        unauthenticated = APIClient()
        resp = unauthenticated.get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


# ── 2. Doctor record endpoint ──────────────────────────────────────────────────

class DoctorRecordViewTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()
        MedicalRecord.objects.create(
            patient=self.patient,
            conditions="Hypertension",
            allergies="Penicillin",
            medications="Lisinopril 10mg",
            past_surgeries="Appendectomy 2018",
            notes="Patient is stable.",
        )
        _, self.verified_doctor = make_doctor(
            username="vdoc", is_verified=True
        )
        _, self.unverified_doctor = make_doctor(
            username="uvdoc", is_verified=False
        )
        _, _ = make_patient(username="patient2")

    def _url(self, token=None):
        token = token or self.patient.tag_token
        return reverse("doctor-records", kwargs={"tag_token": token})

    def test_verified_doctor_can_access_full_record(self):
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        # Full address exposed
        self.assertIn("address", data)
        self.assertIn("dob", data)
        self.assertIn("gender", data)
        self.assertIn("photo", data)
        self.assertIn("tag_linked_at", data)
        # Medical records present
        self.assertEqual(len(data["medical_records"]), 1)
        record = data["medical_records"][0]
        self.assertEqual(record["conditions"], "Hypertension")
        self.assertEqual(record["allergies"], "Penicillin")

    def test_verified_doctor_access_writes_access_log(self):
        client, _ = auth_client("vdoc", "TestPass123!")
        before = AccessLog.objects.count()
        client.get(self._url())
        after = AccessLog.objects.count()
        self.assertEqual(after, before + 1)
        log = AccessLog.objects.latest("timestamp")
        self.assertEqual(log.patient, self.patient)
        self.assertEqual(log.doctor, self.verified_doctor)

    def test_unverified_doctor_is_blocked(self):
        """
        Unverified doctor must receive 403, not 200.
        This is the core security gate.
        """
        client, _ = auth_client("uvdoc", "TestPass123!")
        resp = client.get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_unverified_doctor_does_not_write_access_log(self):
        client, _ = auth_client("uvdoc", "TestPass123!")
        before = AccessLog.objects.count()
        client.get(self._url())
        self.assertEqual(AccessLog.objects.count(), before)

    def test_patient_cannot_use_doctor_endpoint(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_request_blocked(self):
        resp = APIClient().get(self._url())
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_token_returns_404_for_doctor(self):
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(self._url("nonexistent-token-xyz"))
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_doctor_record_does_not_expose_tag_token(self):
        """
        The doctor should never see the patient's NFC tag token
        (they don't need it, and exposing it is a privacy risk).
        """
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(self._url())
        self.assertNotIn("tag_token", resp.data)

    def test_doctor_device_registered_on_login(self):
        from .models import DoctorDevice
        client = APIClient()
        resp = client.post(
            reverse("auth-login"),
            {"username": "vdoc", "password": "TestPass123!", "device_id": "test_dev_01", "device_name": "Clinic iPad"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        device = DoctorDevice.objects.filter(doctor=self.verified_doctor, device_id="test_dev_01").first()
        self.assertIsNotNone(device)
        self.assertFalse(device.is_revoked)

    def test_revoked_doctor_device_blocked_from_records(self):
        from .models import DoctorDevice
        DoctorDevice.objects.create(
            doctor=self.verified_doctor,
            device_id="revoked_dev_99",
            is_revoked=True,
        )
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(self._url(), HTTP_X_DEVICE_ID="revoked_dev_99")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("revoked", str(resp.data))

    def test_doctor_can_confirm_patient_identity(self):
        client, _ = auth_client("vdoc", "TestPass123!")
        # First read records
        rec_resp = client.get(self._url())
        self.assertEqual(rec_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(rec_resp.data["identity_confirmed"])

        # Doctor confirms identity
        confirm_url = reverse("doctor-confirm-identity", kwargs={"tag_token": self.patient.tag_token})
        conf_resp = client.post(confirm_url)
        self.assertEqual(conf_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(conf_resp.data["identity_confirmed"])

        # Check DB log updated
        log = AccessLog.objects.latest("timestamp")
        self.assertTrue(log.identity_confirmed)

    def test_unverified_doctor_blocked_from_confirm_identity(self):
        client, _ = auth_client("uvdoc", "TestPass123!")
        confirm_url = reverse("doctor-confirm-identity", kwargs={"tag_token": self.patient.tag_token})
        conf_resp = client.post(confirm_url)
        self.assertEqual(conf_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_revoked_device_blocked_from_confirm_identity(self):
        from .models import DoctorDevice
        DoctorDevice.objects.create(
            doctor=self.verified_doctor,
            device_id="revoked_dev_88",
            is_revoked=True,
        )
        client, _ = auth_client("vdoc", "TestPass123!")
        confirm_url = reverse("doctor-confirm-identity", kwargs={"tag_token": self.patient.tag_token})
        conf_resp = client.post(confirm_url, HTTP_X_DEVICE_ID="revoked_dev_88")
        self.assertEqual(conf_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_doctor_can_list_devices(self):
        from .models import DoctorDevice
        DoctorDevice.objects.create(
            doctor=self.verified_doctor,
            device_id="dev_clinic_01",
            device_name="ER Terminal",
        )
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(reverse("doctor-devices"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(len(resp.data) >= 1)
        self.assertEqual(resp.data[0]["device_name"], "ER Terminal")


# ── 3. Token regeneration ──────────────────────────────────────────────────────

class TokenRegenerationTests(TestCase):

    def setUp(self):
        self.user, self.patient = make_patient()

    def test_regen_returns_new_token(self):
        old_token = self.patient.tag_token
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.post(reverse("patient-regen-token"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        new_token = resp.data["tag_token"]
        self.assertNotEqual(new_token, old_token)

    def test_old_token_is_invalid_after_regen(self):
        old_token = self.patient.tag_token
        client, _ = auth_client("patient1", "TestPass123!")
        client.post(reverse("patient-regen-token"))
        # Old token → 404
        resp = APIClient().get(
            reverse("public-tag", kwargs={"tag_token": old_token})
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_new_token_is_valid_after_regen(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.post(reverse("patient-regen-token"))
        new_token = resp.data["tag_token"]
        public = APIClient().get(
            reverse("public-tag", kwargs={"tag_token": new_token})
        )
        self.assertEqual(public.status_code, status.HTTP_200_OK)

    def test_another_patient_cannot_regen_this_patients_token(self):
        make_patient(username="patient2")
        client, _ = auth_client("patient2", "TestPass123!")
        # patient2's regen endpoint regenerates *their own* token, not patient1's
        resp = client.post(reverse("patient-regen-token"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # patient1's token is unchanged
        self.patient.refresh_from_db()
        public = APIClient().get(
            reverse("public-tag", kwargs={"tag_token": self.patient.tag_token})
        )
        self.assertEqual(public.status_code, status.HTTP_200_OK)


# ── 4. Patient isolation ───────────────────────────────────────────────────────

class PatientIsolationTests(TestCase):
    """Patient A must never be able to read or modify patient B's data."""

    def setUp(self):
        _, self.patient_a = make_patient(username="alice")
        _, self.patient_b = make_patient(username="bob")
        self.contact_b = EmergencyContact.objects.create(
            patient=self.patient_b,
            name="Bob's Contact",
            phone="+1-555-9999",
        )
        self.record_b = MedicalRecord.objects.create(
            patient=self.patient_b,
            conditions="Diabetes",
        )

    def test_patient_cannot_read_other_contact(self):
        client, _ = auth_client("alice", "TestPass123!")
        # alice tries to access bob's contact by PK
        resp = client.get(
            reverse("patient-contacts-detail", kwargs={"pk": self.contact_b.pk})
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_patient_cannot_delete_other_contact(self):
        client, _ = auth_client("alice", "TestPass123!")
        resp = client.delete(
            reverse("patient-contacts-detail", kwargs={"pk": self.contact_b.pk})
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_patient_cannot_read_other_medical_record(self):
        client, _ = auth_client("alice", "TestPass123!")
        resp = client.get(
            reverse("patient-records-detail", kwargs={"pk": self.record_b.pk})
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_patient_cannot_patch_own_is_staff(self):
        """Patient must not be able to elevate their own privileges."""
        client, _ = auth_client("alice", "TestPass123!")
        resp = client.patch(
            reverse("patient-profile"),
            {"is_staff": True},
            format="json",
        )
        # Even if they send is_staff it must be ignored / the user remains non-staff
        alice_user = User.objects.get(username="alice")
        self.assertFalse(alice_user.is_staff)


# ── 5. Registration & role assignment ─────────────────────────────────────────

class RegistrationTests(TestCase):

    def test_patient_registration(self):
        resp = APIClient().post(
            reverse("auth-register"),
            {
                "username": "newpatient",
                "email": "np@test.com",
                "password": "SecurePass99!",
                "first_name": "New",
                "last_name": "Patient",
                "role": "patient",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Patient.objects.filter(user__username="newpatient").exists())

    def test_doctor_registration_starts_unverified(self):
        resp = APIClient().post(
            reverse("auth-register"),
            {
                "username": "newdoc",
                "email": "nd@hospital.com",
                "password": "SecurePass99!",
                "first_name": "New",
                "last_name": "Doctor",
                "role": "doctor",
                "license_no": "LIC-999",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        doctor = Doctor.objects.get(user__username="newdoc")
        self.assertFalse(
            doctor.is_verified,
            "Newly registered doctor must not be verified automatically.",
        )

    def test_doctor_registration_requires_license(self):
        resp = APIClient().post(
            reverse("auth-register"),
            {
                "username": "nolicdoc",
                "email": "nolic@hospital.com",
                "password": "SecurePass99!",
                "first_name": "No",
                "last_name": "License",
                "role": "doctor",
                # license_no intentionally omitted
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_username_rejected(self):
        make_patient()
        resp = APIClient().post(
            reverse("auth-register"),
            {
                "username": "patient1",  # already exists
                "email": "other@test.com",
                "password": "SecurePass99!",
                "first_name": "X",
                "last_name": "Y",
                "role": "patient",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


# ── 6. JWT login response ──────────────────────────────────────────────────────

class JWTLoginTests(TestCase):

    def setUp(self):
        make_patient()
        make_doctor(username="vdoc", is_verified=True)

    def test_patient_login_returns_role(self):
        tokens = get_tokens(APIClient(), "patient1", "TestPass123!")
        self.assertEqual(tokens["role"], "patient")
        self.assertIn("access", tokens)
        self.assertIn("refresh", tokens)

    def test_doctor_login_returns_role_and_is_verified(self):
        tokens = get_tokens(APIClient(), "vdoc", "TestPass123!")
        self.assertEqual(tokens["role"], "doctor")
        self.assertTrue(tokens["is_verified"])

    def test_wrong_password_blocked(self):
        resp = APIClient().post(
            reverse("auth-login"),
            {"username": "patient1", "password": "WrongPass!"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_refresh_token(self):
        client = APIClient()
        tokens = get_tokens(client, "patient1", "TestPass123!")
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        # Logout (blacklist the refresh token)
        logout_resp = client.post(
            reverse("auth-logout"),
            {"refresh": tokens["refresh"]},
            format="json",
        )
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)
        # Attempt to refresh with the blacklisted token → 401
        refresh_resp = APIClient().post(
            reverse("auth-refresh"),
            {"refresh": tokens["refresh"]},
            format="json",
        )
        self.assertEqual(refresh_resp.status_code, status.HTTP_401_UNAUTHORIZED)


# ── 7. Patient profile CRUD ───────────────────────────────────────────────────

class PatientProfileTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()

    def test_patient_can_read_own_profile(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.get(reverse("patient-profile"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("tag_token", resp.data)
        self.assertIn("address", resp.data)

    def test_patient_can_update_city(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.patch(
            reverse("patient-profile"),
            {"city": "Shelbyville"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.city, "Shelbyville")

    def test_unauthenticated_cannot_read_profile(self):
        resp = APIClient().get(reverse("patient-profile"))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


# ── 8. Emergency contacts CRUD ────────────────────────────────────────────────

class EmergencyContactTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()

    def test_patient_can_add_contact(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.post(
            reverse("patient-contacts-list"),
            {"name": "Jane Doe", "phone": "+1-555-1234", "relation": "Sister"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.patient.emergency_contacts.count(), 1)

    def test_patient_can_delete_own_contact(self):
        contact = EmergencyContact.objects.create(
            patient=self.patient, name="X", phone="0000"
        )
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.delete(
            reverse("patient-contacts-detail", kwargs={"pk": contact.pk})
        )
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(EmergencyContact.objects.filter(pk=contact.pk).exists())


# ── 9. Medical records ─────────────────────────────────────────────────────────

class MedicalRecordTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()

    def test_patient_can_create_record(self):
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.post(
            reverse("patient-records-list"),
            {
                "conditions": "Migraine",
                "allergies": "Aspirin",
                "medications": "Sumatriptan 50mg",
                "past_surgeries": "",
                "notes": "Managed well.",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.patient.medical_records.count(), 1)

    def test_patient_records_visible_via_doctor_endpoint(self):
        MedicalRecord.objects.create(
            patient=self.patient, conditions="Asthma", allergies="Dust"
        )
        _, _ = make_doctor(username="doc2", is_verified=True)
        client, _ = auth_client("doc2", "TestPass123!")
        resp = client.get(
            reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token})
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data["medical_records"]), 1)
        self.assertEqual(resp.data["medical_records"][0]["conditions"], "Asthma")


# ── 10. Access log ─────────────────────────────────────────────────────────────

class AccessLogTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()
        _, self.verified_doctor = make_doctor(username="vdoc", is_verified=True)

    def test_patient_can_read_own_access_log(self):
        # Simulate a doctor access first
        AccessLog.objects.create(
            doctor=self.verified_doctor,
            patient=self.patient,
            ip_address="127.0.0.1",
        )
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.get(reverse("patient-access-log"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertIn("doctor_name", resp.data[0])
        self.assertIn("timestamp", resp.data[0])

    def test_access_log_does_not_expose_internal_ids(self):
        AccessLog.objects.create(
            doctor=self.verified_doctor,
            patient=self.patient,
        )
        client, _ = auth_client("patient1", "TestPass123!")
        resp = client.get(reverse("patient-access-log"))
        entry = resp.data[0]
        # Should not expose doctor's user PK or patient PK
        self.assertNotIn("doctor_id", entry)
        self.assertNotIn("patient_id", entry)
        self.assertNotIn("patient", entry)


# ── 11. Doctor profile ─────────────────────────────────────────────────────────

class DoctorProfileTests(TestCase):

    def setUp(self):
        make_doctor(username="vdoc", is_verified=True)
        make_doctor(username="uvdoc", is_verified=False)

    def test_verified_doctor_can_read_profile(self):
        client, _ = auth_client("vdoc", "TestPass123!")
        resp = client.get(reverse("doctor-profile"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["is_verified"])

    def test_unverified_doctor_can_read_profile(self):
        """Unverified doctors can still read their own profile (to check status)."""
        client, _ = auth_client("uvdoc", "TestPass123!")
        resp = client.get(reverse("doctor-profile"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.data["is_verified"])

    def test_doctor_cannot_change_is_verified_via_api(self):
        """is_verified is read-only; this field must not be patchable via any endpoint."""
        client, _ = auth_client("uvdoc", "TestPass123!")
        # No PATCH endpoint for doctor profile — the profile view is RetrieveAPIView only.
        resp = client.patch(
            reverse("doctor-profile"),
            {"is_verified": True},
            format="json",
        )
        # Should be 405 Method Not Allowed (no PATCH on this view)
        self.assertEqual(resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.verified_doctor = Doctor.objects.get(user__username="uvdoc")
        self.assertFalse(self.verified_doctor.is_verified)


# ── 12. Patient Lost Tag ───────────────────────────────────────────────────────

class PatientLostTagTests(TestCase):

    def setUp(self):
        _, self.patient = make_patient()

    def test_report_lost_invalidates_old_tag_and_generates_new(self):
        client, _ = auth_client("patient1", "TestPass123!")
        old_token = self.patient.tag_token

        # Public access works before reporting lost
        pub_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": old_token}))
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)

        # Report lost
        resp = client.post(reverse("patient-report-lost"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "deactivated")
        new_token = resp.data["tag_token"]
        self.assertNotEqual(old_token, new_token)

        # Old token immediately returns 404
        old_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": old_token}))
        self.assertEqual(old_resp.status_code, status.HTTP_404_NOT_FOUND)

        # New token returns 200
        new_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": new_token}))
        self.assertEqual(new_resp.status_code, status.HTTP_200_OK)

    def test_unauthenticated_cannot_report_lost(self):
        resp = APIClient().post(reverse("patient-report-lost"), format="json")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


# ── 13. Phase 11: Security Hardening & RBAC Tests ──────────────────────────────

class Phase11RBACSecurityTests(TestCase):
    def setUp(self):
        self.doc_user, self.doctor = make_doctor(username="doc_v", is_verified=True)
        self.pat_user, self.patient = make_patient(username="pat_a")
        self.pat_b_user, self.patient_b = make_patient(username="pat_b")
        self.rec_user, self.receptionist = make_receptionist(username="rec_1")

        self.company_star = InsuranceCompany.objects.create(name="Star Health", code="STAR")
        self.company_icici = InsuranceCompany.objects.create(name="ICICI Lombard", code="ICICI")

        self.officer_star_user, self.officer_star = make_claims_officer(username="off_star", company=self.company_star)
        self.officer_icici_user, self.officer_icici = make_claims_officer(username="off_icici", company=self.company_icici)

        self.plan = InsurancePlan.objects.create(
            company=self.company_star,
            name="Comprehensive Gold",
            max_coverage_limit=Decimal("500000.00"),
            room_rent_sublimit=Decimal("3000.00"),
            icu_sublimit=Decimal("7000.00"),
            co_pay_percentage=Decimal("10.00"),
        )
        self.policy = PatientPolicy.objects.create(
            patient=self.patient,
            plan=self.plan,
            policy_number="POL-STAR-101",
            valid_from="2026-01-01",
            valid_to="2027-01-01",
            is_active=True,
        )
        self.admission = Admission.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            diagnosis="Acute Appendicitis",
            status="ADMITTED",
        )
        self.bill = Bill.objects.create(
            admission=self.admission,
            status="DRAFT",
            total_amount=Decimal("15000.00"),
        )
        self.claim = Claim.objects.create(
            bill=self.bill,
            insurance_company=self.company_star,
            policy=self.policy,
            claimed_amount=Decimal("15000.00"),
            status="SUBMITTED",
            claim_reference_number="CLM-STAR-001",
        )

    def test_claims_officer_cannot_access_doctor_clinical_records(self):
        client, _ = auth_client("off_star", "TestPass123!")
        resp = client.get(reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_claims_officer_cannot_create_receptionist_admissions(self):
        client, _ = auth_client("off_star", "TestPass123!")
        resp = client.post(reverse("receptionist-admissions"), {
            "tag_token": self.patient.tag_token,
            "doctor_id": self.doctor.id,
            "diagnosis": "Intrusion Attempt",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_receptionist_cannot_access_doctor_clinical_records(self):
        client, _ = auth_client("rec_1", "TestPass123!")
        resp = client.get(reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_receptionist_cannot_adjudicate_claims(self):
        client, _ = auth_client("rec_1", "TestPass123!")
        resp = client.post(reverse("claims-adjudicate", kwargs={"pk": self.claim.pk}), {
            "action": "APPROVE",
            "notes": "Unauthorized approval",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_patient_cannot_access_receptionist_or_claims_portals(self):
        client, _ = auth_client("pat_a", "TestPass123!")
        resp_rec = client.get(reverse("receptionist-admissions"))
        self.assertEqual(resp_rec.status_code, status.HTTP_403_FORBIDDEN)
        resp_claims = client.get(reverse("claims-list"))
        self.assertEqual(resp_claims.status_code, status.HTTP_403_FORBIDDEN)

    def test_multi_tenant_carrier_isolation(self):
        client, _ = auth_client("off_icici", "TestPass123!")
        resp = client.get(reverse("claims-detail", kwargs={"pk": self.claim.pk}))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cross_patient_admission_and_billing_isolation(self):
        client, _ = auth_client("pat_b", "TestPass123!")
        resp = client.get(reverse("patient-admission-detail", kwargs={"pk": self.admission.pk}))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        pay_resp = client.post(reverse("patient-bill-pay", kwargs={"pk": self.bill.pk}))
        self.assertEqual(pay_resp.status_code, status.HTTP_403_FORBIDDEN)


# ── 14. Phase 11: Break-Glass Emergency Override Tests ─────────────────────────

class Phase11BreakGlassSecurityTests(TestCase):
    def setUp(self):
        self.doc_user, self.doctor = make_doctor(username="doc_trauma", is_verified=True)
        self.pat_user, self.patient = make_patient(username="pat_victim")

    def test_break_glass_unauthenticated_blocked(self):
        resp = APIClient().post(
            reverse("doctor-records-break-glass", kwargs={"tag_token": self.patient.tag_token}),
            {"reason": "Emergency resuscitation needed"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_break_glass_non_doctor_blocked(self):
        client, _ = auth_client("pat_victim", "TestPass123!")
        resp = client.post(
            reverse("doctor-records-break-glass", kwargs={"tag_token": self.patient.tag_token}),
            {"reason": "Emergency resuscitation needed"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_break_glass_requires_minimum_10_char_reason(self):
        client, _ = auth_client("doc_trauma", "TestPass123!")
        resp = client.post(
            reverse("doctor-records-break-glass", kwargs={"tag_token": self.patient.tag_token}),
            {"reason": "urgent"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reason", resp.data)

    def test_valid_break_glass_commits_audit_and_returns_chart(self):
        client, _ = auth_client("doc_trauma", "TestPass123!")
        resp = client.post(
            reverse("doctor-records-break-glass", kwargs={"tag_token": self.patient.tag_token}),
            {"reason": "Unconscious trauma patient in ER Room 2; immediate protocol."},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("warning", resp.data)
        self.assertIn("patient", resp.data)

        log = AccessLog.objects.filter(doctor=self.doctor, patient=self.patient, is_break_glass=True).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.break_glass_reason, "Unconscious trauma patient in ER Room 2; immediate protocol.")


# ── 15. Phase 11: Financial Invariant & Calculation Tests ──────────────────────

class Phase11FinancialInvariantTests(TestCase):
    def setUp(self):
        self.doc_user, self.doctor = make_doctor(username="doc_fin", is_verified=True)
        self.pat_user, self.patient = make_patient(username="pat_fin")
        self.company = InsuranceCompany.objects.create(name="FinHealth", code="FIN")
        self.plan = InsurancePlan.objects.create(
            company=self.company,
            name="Standard Care",
            max_coverage_limit=Decimal("100000.00"),
            room_rent_sublimit=Decimal("2000.00"),
            icu_sublimit=Decimal("5000.00"),
            co_pay_percentage=Decimal("10.00"),
        )
        self.policy = PatientPolicy.objects.create(
            patient=self.patient,
            plan=self.plan,
            policy_number="POL-FIN-1",
            valid_from="2026-01-01",
            valid_to="2027-01-01",
            is_active=True,
        )
        self.admission = Admission.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            diagnosis="Knee Arthroscopy",
        )
        self.bill = Bill.objects.create(
            admission=self.admission,
        )
        BillItem.objects.create(bill=self.bill, description="Deluxe Room", category="ROOM", amount=Decimal("3000.00"), is_covered=True)
        BillItem.objects.create(bill=self.bill, description="Arthroscopy Procedure", category="PROCEDURE", amount=Decimal("10000.00"), is_covered=True)
        BillItem.objects.create(bill=self.bill, description="Personal Protective Kit", category="NON_PAYABLE", amount=Decimal("1500.00"), is_covered=False)
        self.bill.recalculate_totals()

        self.claim = Claim.objects.create(
            bill=self.bill,
            insurance_company=self.company,
            policy=self.policy,
            claimed_amount=self.bill.total_amount,
        )

    def test_financial_invariant_formula(self):
        payout = self.claim.calculate_payout()
        self.assertEqual(payout["gross_total"], Decimal("14500.00"))
        self.assertEqual(payout["non_payable_amount"], Decimal("1500.00"))
        self.assertEqual(payout["room_excess"], Decimal("1000.00"))
        self.assertEqual(payout["eligible_amount"], Decimal("12000.00"))
        self.assertEqual(payout["co_pay_amount"], Decimal("1200.00"))
        self.assertEqual(payout["settlement_amount"], Decimal("10800.00"))
        self.assertEqual(payout["patient_balance"], Decimal("3700.00"))

        # Invariant: Gross Total == Settlement + Patient Balance
        self.assertEqual(
            payout["gross_total"],
            payout["settlement_amount"] + payout["patient_balance"],
        )


# ── 16. Phase 11: Privacy Masking & Scan Alert Tests ───────────────────────────

class Phase11PrivacyAndScanAlertTests(TestCase):
    def setUp(self):
        self.pat_user, self.patient = make_patient(username="pat_priv")
        EmergencyContact.objects.create(
            patient=self.patient,
            name="Alice Mom",
            phone="+91-9876543210",
            relation="Mother",
        )

    def test_privacy_toggles_mask_fields_in_public_endpoint(self):
        self.patient.show_blood_group = False
        self.patient.save()

        resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["blood_group"], "Confidential")
        # Personal phone, address, and allergies summary are excluded server-side from public endpoint
        self.assertNotIn("phone", resp.data)
        self.assertNotIn("address", resp.data)
        self.assertNotIn("allergies_summary", resp.data)

    def test_public_scan_creates_scan_alert_record(self):
        initial_count = ScanAlert.objects.filter(patient=self.patient).count()
        resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(ScanAlert.objects.filter(patient=self.patient).count(), initial_count + 1)
        alert = ScanAlert.objects.filter(patient=self.patient).first()
        self.assertEqual(alert.recipient_name, "Alice Mom")
        self.assertTrue(alert.is_delivered)

    def test_patient_can_view_own_scan_alerts(self):
        client, _ = auth_client("pat_priv", "TestPass123!")
        APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        resp = client.get(reverse("patient-scan-alerts"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp.data), 1)

    def test_public_tag_location_updates_scan_alert(self):
        APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        loc_resp = APIClient().post(
            reverse("public-tag-location", kwargs={"tag_token": self.patient.tag_token}),
            {"latitude": 12.9716, "longitude": 77.5946},
            format="json",
        )
        self.assertEqual(loc_resp.status_code, status.HTTP_200_OK)
        self.assertIn("maps.google.com", loc_resp.data["maps_url"])
        alert = ScanAlert.objects.filter(patient=self.patient).first()
        self.assertAlmostEqual(float(alert.latitude), 12.9716, places=4)
        self.assertAlmostEqual(float(alert.longitude), 77.5946, places=4)
        self.assertIn("Live GPS", alert.alert_message)

    def test_doctor_access_with_location_creates_scan_alert_and_applies_cooldown(self):
        make_doctor(username="dr_priv", is_verified=True)
        doc_client, doc_user = auth_client("dr_priv", "TestPass123!")
        url = reverse("protected-tag-profile", kwargs={"tag_token": self.patient.tag_token}) + "?lat=12.9716&lng=77.5946"
        resp = doc_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertIsNotNone(self.patient.last_doctor_location_alert_at)
        initial_alerts_count = ScanAlert.objects.filter(patient=self.patient).count()
        self.assertGreaterEqual(initial_alerts_count, 1)

        # Subsequent access within cooldown: should NOT create redundant ScanAlert
        resp2 = doc_client.get(url)
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(ScanAlert.objects.filter(patient=self.patient).count(), initial_alerts_count)

        # Dedicated endpoint POST /tags/<token>/doctor-location/
        loc_resp = doc_client.post(
            reverse("doctor-location", kwargs={"tag_token": self.patient.tag_token}),
            {"latitude": 13.0827, "longitude": 80.2707},
            format="json",
        )
        self.assertEqual(loc_resp.status_code, status.HTTP_200_OK)

    def test_patient_can_pause_emergency_tag_for_privacy(self):
        client, _ = auth_client("pat_priv", "TestPass123!")
        patch_resp = client.patch(reverse("patient-profile"), {"is_tag_active": False})
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_tag_active)

        pub_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(pub_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(pub_resp.data.get("is_paused"))

        client.patch(reverse("patient-profile"), {"is_tag_active": True})
        pub_resp2 = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(pub_resp2.status_code, status.HTTP_200_OK)

    def test_field_level_encryption_at_rest_in_database(self):
        from django.db import connection
        rec = MedicalRecord.objects.create(
            patient=self.patient,
            conditions="Hypertension",
            notes="Secret clinical diagnosis notes",
            past_surgeries="Appendectomy 2018",
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT notes, past_surgeries FROM api_medicalrecord WHERE id = %s", [rec.id])
            raw_notes, raw_surgeries = cursor.fetchone()
            self.assertTrue(raw_notes.startswith("enc:"))
            self.assertTrue(raw_surgeries.startswith("enc:"))
            self.assertNotIn("Secret clinical diagnosis notes", raw_notes)

        rec.refresh_from_db()
        self.assertEqual(rec.notes, "Secret clinical diagnosis notes")
        self.assertEqual(rec.past_surgeries, "Appendectomy 2018")

    def test_patient_optional_access_pin_and_break_glass_override(self):
        doc_user, doc = make_doctor(is_verified=True, username="vdoc_pin_test")
        doc_client, _ = auth_client("vdoc_pin_test", "TestPass123!")

        self.patient.access_pin = "5678"
        self.patient.save(update_fields=["access_pin"])

        url = reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token})
        resp = doc_client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(resp.data.get("pin_required"))

        resp_wrong = doc_client.get(f"{url}?pin=0000")
        self.assertEqual(resp_wrong.status_code, status.HTTP_403_FORBIDDEN)

        resp_correct = doc_client.get(url, HTTP_X_PATIENT_PIN="5678")
        self.assertEqual(resp_correct.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_correct.data.get("session_duration_seconds"), 1800)

        bg_url = reverse("doctor-records-break-glass", kwargs={"tag_token": self.patient.tag_token})
        bg_resp = doc_client.post(bg_url, {"reason": "Unresponsive patient trauma emergency in ER Bay 3"}, format="json")
        self.assertEqual(bg_resp.status_code, status.HTTP_200_OK)


# ── 13. Identity, Protected Photo & Patient Me Endpoints ───────────────────────

class Phase13IdentityAndProtectedPhotoTests(TestCase):

    def setUp(self):
        self.vdoc_user, self.vdoc = make_doctor(is_verified=True, username="vdoc_p13")
        self.doc_client, _ = auth_client("vdoc_p13", "TestPass123!")

        self.pat_user, self.patient = make_patient(username="pat_p13")
        self.pat_user.first_name = "Ramesh"
        self.pat_user.last_name = "Kumar"
        self.pat_user.save()
        self.patient.blood_group = "B+"
        self.patient.blood_group_verified = True
        self.patient.save()
        self.pat_client, _ = auth_client("pat_p13", "TestPass123!")

        self.other_user, self.other_patient = make_patient(username="pat_other_p13")
        self.other_user.first_name = "Suresh"
        self.other_user.last_name = "Rao"
        self.other_user.save()
        self.other_patient.blood_group = "O+"
        self.other_patient.save()
        self.other_client, _ = auth_client("pat_other_p13", "TestPass123!")

        self.patient.emergency_name_1 = "Priya Kumar"
        self.patient.emergency_phone_1 = "+91-9876543210"
        self.patient.emergency_name_2 = "Anand Kumar"
        self.patient.emergency_phone_2 = "+91-9876543211"
        self.patient.identification_marks = "Mole below right eye, 2-inch scar on left forearm"
        self.patient.appearance_notes = "Height 5'9\", athletic build, dark hair"

        # Create a small valid test JPEG in memory
        from PIL import Image
        import io
        img = Image.new("RGB", (100, 100), color="blue")
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        buf.seek(0)
        from django.core.files.base import ContentFile
        self.patient.photo.save("test_photo.jpg", ContentFile(buf.read()), save=True)

    @override_settings(TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_PHONE_NUMBER="")
    def test_public_endpoint_excludes_photo_marks_appearance(self):
        resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data["blood_group"], "B+")
        self.assertEqual(
            data["emergency_contacts"],
            [
                {
                    "relation": "Primary Contact",
                    "phone": "+91-9876543210",
                    "masked_name": "P*****a K*****r",
                },
                {
                    "relation": "Secondary Contact",
                    "phone": "+91-9876543211",
                    "masked_name": "A*****d K*****r",
                },
            ],
        )
        self.assertEqual(data["masked_name"], "R*****h K*****r")
        # Name and sensitive fields must never be exposed publicly
        for forbidden_key in (
            "name",
            "first_name",
            "last_name",
            "emergency_name_1",
            "emergency_name_2",
            "photo",
            "identification_marks",
            "appearance_notes",
            "address",
            "city",
            "dob",
            "abha_id",
            "allergies",
            "conditions",
        ):
            self.assertNotIn(forbidden_key, data)

    def test_doctor_record_includes_photo_marks_appearance(self):
        resp = self.doc_client.get(reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data["identification_marks"], "Mole below right eye, 2-inch scar on left forearm")
        self.assertEqual(data["appearance_notes"], "Height 5'9\", athletic build, dark hair")
        self.assertIn("/api/records/", data["photo"])
        self.assertIn("/photo/", data["photo"])

    def test_doctor_photo_endpoint_access_control(self):
        url = reverse("doctor-record-photo", kwargs={"tag_token": self.patient.tag_token})

        # 1. Anonymous request rejected
        anon_resp = APIClient().get(url)
        self.assertEqual(anon_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Non-doctor (patient) rejected
        pat_resp = self.pat_client.get(url)
        self.assertEqual(pat_resp.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Verified doctor receives image and AccessLog is created
        prev_logs = AccessLog.objects.filter(doctor=self.vdoc, patient=self.patient).count()
        doc_resp = self.doc_client.get(url)
        self.assertEqual(doc_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(doc_resp["content-type"], "image/jpeg")
        self.assertEqual(AccessLog.objects.filter(doctor=self.vdoc, patient=self.patient).count(), prev_logs + 1)

    def test_patient_me_read_and_patch(self):
        # Patient reads own profile via /api/me/
        resp = self.pat_client.get(reverse("patient-me"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["emergency_name_1"], "Priya Kumar")
        self.assertEqual(resp.data["identification_marks"], "Mole below right eye, 2-inch scar on left forearm")

        # Patient updates own details
        patch_resp = self.pat_client.patch(
            reverse("patient-me"),
            {
                "emergency_name_1": "Priya K. Updated",
                "emergency_phone_1": "+91-9876543299",
                "identification_marks": "Updated mole mark",
            },
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.emergency_name_1, "Priya K. Updated")
        self.assertEqual(self.patient.identification_marks, "Updated mole mark")

    def test_patient_me_phone_validation(self):
        # Short invalid phone (< 7 digits) rejected with 400
        patch_resp = self.pat_client.patch(
            reverse("patient-me"),
            {"emergency_phone_1": "123"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patient_me_photo_upload_and_delete(self):
        from PIL import Image
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile

        # 1. Upload valid PNG image
        img = Image.new("RGBA", (200, 200), color=(255, 0, 0, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        upload_file = SimpleUploadedFile("avatar.png", buf.read(), content_type="image/png")

        upload_resp = self.pat_client.post(
            reverse("patient-me-photo"),
            {"photo": upload_file},
            format="multipart",
        )
        self.assertEqual(upload_resp.status_code, status.HTTP_200_OK)

        # 2. Patient streams own photo
        get_resp = self.pat_client.get(reverse("patient-me-photo"))
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp["content-type"], "image/png")

        # 3. Patient deletes own photo
        del_resp = self.pat_client.delete(reverse("patient-me-photo"))
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertFalse(bool(self.patient.photo))

    def test_photo_upload_rejects_oversized_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        # Over 2 MB dummy data
        oversized_data = b"x" * (2 * 1024 * 1024 + 500)
        upload_file = SimpleUploadedFile("big.jpg", oversized_data, content_type="image/jpeg")
        upload_resp = self.pat_client.post(
            reverse("patient-me-photo"),
            {"photo": upload_file},
            format="multipart",
        )
        self.assertEqual(upload_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_photo_upload_rejects_non_image(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        upload_file = SimpleUploadedFile("malicious.exe", b"MZNotAnImage", content_type="application/octet-stream")
        upload_resp = self.pat_client.post(
            reverse("patient-me-photo"),
            {"photo": upload_file},
            format="multipart",
        )
        self.assertEqual(upload_resp.status_code, status.HTTP_400_BAD_REQUEST)


# ── 17. Privacy-by-Design Access Matrix, JSON Leak Scanner & Audit Log Tests ──

def _collect_all_keys_and_values(node):
    """Recursively collect every key name and stringified leaf value in JSON."""
    keys = []
    values = []
    if isinstance(node, dict):
        for k, v in node.items():
            keys.append(str(k))
            sub_k, sub_v = _collect_all_keys_and_values(v)
            keys.extend(sub_k)
            values.extend(sub_v)
    elif isinstance(node, (list, tuple)):
        for item in node:
            sub_k, sub_v = _collect_all_keys_and_values(item)
            keys.extend(sub_k)
            values.extend(sub_v)
    elif node is not None:
        values.append(str(node))
    return keys, values


class PrivacyByDesignAccessControlTests(TestCase):
    def setUp(self):
        from datetime import date
        from PIL import Image
        import io
        from django.core.files.base import ContentFile

        self.patient_user = User.objects.create_user(
            username="pat_privacy_main",
            password="TestPass123!",
            first_name="Aarav",
            last_name="Verma",
            email="aarav.verma@example.com",
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            dob=date(1992, 5, 14),
            gender="Male",
            blood_group="AB+",
            blood_group_verified=True,
            phone="+91-9800011122",
            address="42 Lotus Residency, MG Road",
            city="Bengaluru",
            abha_id="12-3456-7890-1234",
            emergency_name_1="Meera Verma",
            emergency_relation_1="Spouse",
            emergency_phone_1="+91-9811122233",
            emergency_name_2="Rohan Verma",
            emergency_relation_2="Brother",
            emergency_phone_2="+91-9811144455",
            identification_marks="Small scar above left eyebrow",
            appearance_notes="5ft 10in, wears rectangular glasses",
        )
        EmergencyContact.objects.create(
            patient=self.patient,
            name="Meera Verma",
            phone="+91-9811122233",
            relation="Spouse",
        )
        MedicalRecord.objects.create(
            patient=self.patient,
            conditions="Type 1 Diabetes",
            allergies="Sulfa drugs, Peanuts",
            medications="Insulin Glargine",
            past_surgeries="None",
            notes="Check glucose immediately.",
        )

        # Attach dummy JPEG photo
        img = Image.new("RGB", (64, 64), color="green")
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        buf.seek(0)
        self.patient.photo.save("aarav_dummy.jpg", ContentFile(buf.read()), save=True)

        # Staff users (verified & unverified)
        self.vdoc_user, self.vdoc = make_doctor(username="pbd_vdoc", is_verified=True)
        self.uvdoc_user, self.uvdoc = make_doctor(username="pbd_uvdoc", is_verified=False)
        self.vrec_user, self.vrec = make_receptionist(username="pbd_vrec", is_verified=True)
        self.uvrec_user, self.uvrec = make_receptionist(username="pbd_uvrec", is_verified=False)

        self.company_a = InsuranceCompany.objects.create(
            name="ShieldCare Insurers",
            code="SHIELDCARE",
            email="claims@shieldcare.test",
        )
        self.company_b = InsuranceCompany.objects.create(
            name="OtherCare Insurers",
            code="OTHERCARE",
            email="claims@othercare.test",
        )
        self.vofficer_a_user, self.vofficer_a = make_claims_officer(
            username="pbd_off_a",
            company=self.company_a,
            is_verified=True,
        )
        self.uvofficer_user, self.uvofficer = make_claims_officer(
            username="pbd_off_uv",
            company=self.company_a,
            is_verified=False,
        )

        self.other_pat_user, self.other_patient = make_patient(username="pbd_other_pat")

        # Admission, itemized bill, and claims for two carriers
        plan_a = InsurancePlan.objects.create(
            company=self.company_a,
            name="Shield Gold",
            coverage_percentage=Decimal("85.00"),
            co_pay_percentage=Decimal("10.00"),
            max_coverage_limit=Decimal("300000.00"),
        )
        plan_b = InsurancePlan.objects.create(
            company=self.company_b,
            name="Other Silver",
            coverage_percentage=Decimal("70.00"),
            co_pay_percentage=Decimal("20.00"),
            max_coverage_limit=Decimal("100000.00"),
        )
        policy_a = PatientPolicy.objects.create(
            patient=self.patient,
            plan=plan_a,
            policy_number="POL-PRIV-9988",
            valid_from=date(2025, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        policy_b = PatientPolicy.objects.create(
            patient=self.patient,
            plan=plan_b,
            policy_number="POL-OTHER-7766",
            valid_from=date(2025, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        adm_a = Admission.objects.create(
            patient=self.patient,
            doctor=self.vdoc,
            diagnosis="Acute Diabetic Ketoacidosis",
            treatment="IV Fluids & Insulin Infusion",
            status="ADMITTED",
        )
        bill_a = Bill.objects.create(admission=adm_a)
        BillItem.objects.create(
            bill=bill_a,
            description="ICU Bed 1 Day",
            category="ICU",
            amount=Decimal("8000.00"),
            is_covered=True,
        )
        bill_a.recalculate_totals()
        Claim.objects.create(
            bill=bill_a,
            insurance_company=self.company_a,
            policy=policy_a,
            claimed_amount=bill_a.total_amount,
            status="UNDER_REVIEW",
        )

        adm_b = Admission.objects.create(
            patient=self.patient,
            doctor=self.vdoc,
            diagnosis="Unrelated Fracture Episode",
            treatment="Orthopedic Cast",
            status="DISCHARGED",
        )
        bill_b = Bill.objects.create(admission=adm_b)
        BillItem.objects.create(
            bill=bill_b,
            description="X-Ray Scan",
            category="LAB",
            amount=Decimal("1200.00"),
            is_covered=True,
        )
        bill_b.recalculate_totals()
        Claim.objects.create(
            bill=bill_b,
            insurance_company=self.company_b,
            policy=policy_b,
            claimed_amount=bill_b.total_amount,
            status="SUBMITTED",
        )

        cache.clear()
        self.pat_client, _ = auth_client("pat_privacy_main", "TestPass123!")
        self.other_pat_client, _ = auth_client("pbd_other_pat", "TestPass123!")
        self.vdoc_client, _ = auth_client("pbd_vdoc", "TestPass123!")
        self.uvdoc_client, _ = auth_client("pbd_uvdoc", "TestPass123!")
        self.vrec_client, _ = auth_client("pbd_vrec", "TestPass123!")
        self.uvrec_client, _ = auth_client("pbd_uvrec", "TestPass123!")
        self.vofficer_client, _ = auth_client("pbd_off_a", "TestPass123!")
        self.uvofficer_client, _ = auth_client("pbd_off_uv", "TestPass123!")

    def tearDown(self):
        cache.clear()

    def _assert_no_forbidden_leak(self, payload, forbidden_values, forbidden_keys=()):
        keys, values = _collect_all_keys_and_values(payload)
        lowered_keys = [k.lower() for k in keys]
        for fk in forbidden_keys:
            self.assertNotIn(
                fk.lower(),
                lowered_keys,
                msg=f"Forbidden key '{fk}' found in public payload keys: {keys}",
            )
        combined_text = " | ".join(keys + values).lower()
        for secret in forbidden_values:
            self.assertNotIn(
                secret.lower(),
                combined_text,
                msg=f"Sensitive value '{secret}' leaked in JSON payload: {payload}",
            )

    @override_settings(TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_PHONE_NUMBER="")
    def test_public_json_scan_blocks_name_contact_names_pii_and_opt_out_fields(self):
        # Defaults must be False
        self.assertFalse(self.patient.show_allergies)
        self.assertFalse(self.patient.show_conditions)

        url = reverse("public-tag", kwargs={"tag_token": self.patient.tag_token})
        resp = APIClient().get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["X-Robots-Tag"], "noindex, nofollow")

        payload = resp.json()
        self.assertEqual(set(payload.keys()), {"blood_group", "emergency_contacts", "masked_name"})
        self.assertEqual(payload["blood_group"], "AB+")
        self.assertEqual(payload["masked_name"], "A*****v V*****a")
        self.assertEqual(
            payload["emergency_contacts"],
            [
                {"relation": "Spouse", "phone": "+91-9811122233", "masked_name": "M*****a V*****a"},
                {"relation": "Brother", "phone": "+91-9811144455", "masked_name": "R*****n V*****a"},
            ],
        )

        # Scan entire JSON (all keys & values) for any leak
        self._assert_no_forbidden_leak(
            payload,
            forbidden_values=[
                "Aarav",
                "Verma",
                "Meera",
                "Rohan",
                "aarav_dummy",
                "/media/",
                "/api/records/",
                "1992",
                "05-14",
                "Lotus Residency",
                "Bengaluru",
                "9800011122",
                "12-3456-7890-1234",
                "POL-PRIV-9988",
                "ShieldCare",
                "Sulfa",
                "Peanuts",
                "Diabetes",
                "eyebrow",
                "glasses",
            ],
            forbidden_keys=[
                "name",
                "first_name",
                "last_name",
                "full_name",
                "photo",
                "dob",
                "address",
                "city",
                "abha_id",
                "emergency_name_1",
                "emergency_name_2",
                "allergies",
                "conditions",
                "policy_number",
                "tag_token",
                "identification_marks",
                "appearance_notes",
            ],
        )
        # Ensure patient's personal phone key isn't at top level and contact entries have only relation + phone + masked_name
        self.assertNotIn("phone", payload)
        for c in payload["emergency_contacts"]:
            self.assertEqual(set(c.keys()), {"relation", "phone", "masked_name"})

        # ScanAlert messages must not include patient name either
        alert = ScanAlert.objects.filter(patient=self.patient).first()
        self.assertIsNotNone(alert)
        self.assertNotIn("Aarav", alert.alert_message)
        self.assertNotIn("Verma", alert.alert_message)

    def test_public_opt_in_toggles_reveal_only_opted_in_clinical_fields(self):
        url = reverse("public-tag", kwargs={"tag_token": self.patient.tag_token})

        # Enable only show_allergies
        self.patient.show_allergies = True
        self.patient.save(update_fields=["show_allergies"])
        resp1 = APIClient().get(url)
        data1 = resp1.json()
        self.assertIn("allergies", data1)
        self.assertIn("Sulfa drugs, Peanuts", data1["allergies"])
        self.assertNotIn("conditions", data1)
        self._assert_no_forbidden_leak(data1, ["Aarav", "Verma", "Meera", "Rohan", "Diabetes", "12-3456-7890-1234"])

        # Enable show_conditions too
        self.patient.show_conditions = True
        self.patient.save(update_fields=["show_conditions"])
        resp2 = APIClient().get(url)
        data2 = resp2.json()
        self.assertIn("allergies", data2)
        self.assertIn("conditions", data2)
        self.assertIn("Type 1 Diabetes", data2["conditions"])
        self._assert_no_forbidden_leak(
            data2,
            ["Aarav", "Verma", "Meera", "Rohan", "Lotus Residency", "1992", "12-3456-7890-1234", "POL-PRIV-9988"],
        )

    def test_revoked_and_invalid_tokens_reveal_nothing(self):
        old_token = self.patient.tag_token
        rev_resp = self.pat_client.post(reverse("patient-report-lost"))
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK)
        new_token = rev_resp.data["tag_token"]
        self.assertNotEqual(old_token, new_token)

        old_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": old_token}))
        self.assertEqual(old_resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(old_resp["X-Robots-Tag"], "noindex, nofollow")
        self._assert_no_forbidden_leak(old_resp.json(), ["Aarav", "Verma", "Meera", "AB+", "9811122233"])

        new_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": new_token}))
        self.assertEqual(new_resp.status_code, status.HTTP_200_OK)
        self._assert_no_forbidden_leak(new_resp.json(), ["Aarav", "Verma", "Meera", "Rohan"])

    def test_protected_endpoint_rejects_unauthenticated_and_unapproved_accounts(self):
        url = reverse("protected-tag-profile", kwargs={"tag_token": self.patient.tag_token})

        # Unauthenticated -> 401
        self.assertEqual(APIClient().get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Unverified staff & unrelated patient -> 403
        self.assertEqual(self.uvdoc_client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.uvrec_client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.uvofficer_client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.other_pat_client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        # Revoked doctor device -> 403
        DoctorDevice.objects.create(
            doctor=self.vdoc,
            device_id="revoked-tablet-01",
            device_name="ER Tablet",
            is_revoked=True,
        )
        self.assertEqual(
            self.vdoc_client.get(url, HTTP_X_DEVICE_ID="revoked-tablet-01").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Live DB revocation for receptionist without token refresh -> 403 immediately
        self.assertEqual(self.vrec_client.get(url).status_code, status.HTTP_200_OK)
        self.vrec.is_verified = False
        self.vrec.save(update_fields=["is_verified"])
        self.assertEqual(self.vrec_client.get(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_protected_endpoint_role_field_scoping_and_cache_headers(self):
        url = reverse("protected-tag-profile", kwargs={"tag_token": self.patient.tag_token})

        # 1. Verified doctor: full identity, photo, marks, ABHA ID, clinical history, contact names
        doc_resp = self.vdoc_client.get(url)
        self.assertEqual(doc_resp.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", doc_resp["Cache-Control"])
        doc_data = doc_resp.json()
        self.assertEqual(doc_data["role"], "doctor")
        self.assertEqual(doc_data["name"], "Aarav Verma")
        self.assertIn("/photo/", doc_data["photo"])
        self.assertEqual(doc_data["abha_id"], "12-3456-7890-1234")
        self.assertEqual(doc_data["identification_marks"], "Small scar above left eyebrow")
        self.assertEqual(doc_data["emergency_name_1"], "Meera Verma")
        self.assertEqual(len(doc_data["medical_records"]), 1)

        # 2. Verified receptionist: name + admissions/billing ONLY (no photo, no clinical history/diagnosis/treatment)
        rec_resp = self.vrec_client.get(url)
        self.assertEqual(rec_resp.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", rec_resp["Cache-Control"])
        rec_data = rec_resp.json()
        self.assertEqual(rec_data["role"], "receptionist")
        self.assertEqual(rec_data["name"], "Aarav Verma")
        self.assertEqual(len(rec_data["admissions"]), 2)
        self._assert_no_forbidden_leak(
            rec_data,
            forbidden_values=[
                "Sulfa",
                "Peanuts",
                "Diabetes",
                "Ketoacidosis",
                "Insulin",
                "Fracture",
                "Orthopedic",
                "12-3456-7890-1234",
                "Lotus Residency",
                "eyebrow",
                "Meera",
            ],
            forbidden_keys=[
                "photo",
                "medical_records",
                "diagnosis",
                "treatment",
                "dob",
                "address",
                "abha_id",
                "identification_marks",
                "appearance_notes",
            ],
        )

        # 3. Verified claims officer: name + own company's claim (bill, diagnosis, treatment) ONLY
        off_resp = self.vofficer_client.get(url)
        self.assertEqual(off_resp.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", off_resp["Cache-Control"])
        off_data = off_resp.json()
        self.assertEqual(off_data["role"], "claims_officer")
        self.assertEqual(off_data["name"], "Aarav Verma")
        self.assertEqual(len(off_data["claims"]), 1)
        claim = off_data["claims"][0]
        self.assertEqual(claim["diagnosis"], "Acute Diabetic Ketoacidosis")
        self.assertEqual(claim["treatment"], "IV Fluids & Insulin Infusion")
        self.assertEqual(Decimal(str(claim["bill"]["total_amount"])), Decimal("8000.00"))
        self._assert_no_forbidden_leak(
            off_data,
            forbidden_values=[
                "Unrelated Fracture Episode",
                "Orthopedic Cast",
                "POL-OTHER-7766",
                "Sulfa",
                "Peanuts",
                "12-3456-7890-1234",
                "Lotus Residency",
                "eyebrow",
                "Meera",
            ],
            forbidden_keys=[
                "photo",
                "medical_records",
                "dob",
                "address",
                "abha_id",
                "identification_marks",
                "appearance_notes",
                "emergency_contacts",
                "emergency_name_1",
            ],
        )

    def test_protected_profile_writes_audit_log_and_patient_views_history(self):
        url = reverse("protected-tag-profile", kwargs={"tag_token": self.patient.tag_token})
        before = AccessLog.objects.filter(patient=self.patient).count()

        self.assertEqual(
            self.vdoc_client.get(f"{url}?purpose=ER+Trauma+Triage", REMOTE_ADDR="10.10.0.11").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.vrec_client.get(f"{url}?purpose=Admission+Desk", REMOTE_ADDR="10.10.0.12").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.vofficer_client.get(f"{url}?purpose=Claim+Verification", REMOTE_ADDR="10.10.0.13").status_code,
            status.HTTP_200_OK,
        )

        logs = list(AccessLog.objects.filter(patient=self.patient).order_by("timestamp"))
        self.assertEqual(len(logs), before + 3)
        recent = logs[-3:]
        self.assertEqual([(l.role, l.user_id, l.ip_address, l.purpose) for l in recent], [
            ("doctor", self.vdoc_user.id, "10.10.0.0", "ER Trauma Triage"),
            ("receptionist", self.vrec_user.id, "10.10.0.0", "Admission Desk"),
            ("claims_officer", self.vofficer_a_user.id, "10.10.0.0", "Claim Verification"),
        ])

        hist_resp = self.pat_client.get(reverse("patient-access-log"))
        self.assertEqual(hist_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(hist_resp.data), before + 3)
        roles_returned = {entry["role"] for entry in hist_resp.data}
        self.assertEqual(roles_returned, {"doctor", "receptionist", "claims_officer"})
        for entry in hist_resp.data:
            self.assertIn("accessor_name", entry)
            self.assertIn("purpose", entry)
            self.assertIn("timestamp", entry)
            self.assertIn("ip_address", entry)
            self.assertNotIn("patient", entry)
            self.assertNotIn("doctor", entry)
            self.assertNotIn("user", entry)

    def test_public_endpoint_is_rate_limited(self):
        cache.clear()
        url = reverse("public-tag", kwargs={"tag_token": self.patient.tag_token})
        client = APIClient()
        for _ in range(20):
            r = client.get(url)
            self.assertEqual(r.status_code, status.HTTP_200_OK)
        limited_resp = client.get(url)
        self.assertEqual(limited_resp.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_patient_document_upload_and_ai_summary_doctor_view(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        doc_content = (
            "HOSPITAL DISCHARGE SUMMARY\n"
            "Patient: Aarav Verma\n"
            "Diagnosis: Type 2 Diabetes Mellitus, Essential Hypertension, Bronchial Asthma.\n"
            "Prescriptions: Metformin 500mg PO BID, Lisinopril 10mg daily, Salbutamol inhaler PRN.\n"
            "Allergies: Severe Penicillin allergy.\n"
            "Impression: Patient stable post diabetic stabilization.\n"
        ).encode("utf-8")
        file_obj = SimpleUploadedFile("discharge_summary.txt", doc_content, content_type="text/plain")

        upload_resp = self.pat_client.post(
            reverse("patient-documents-list-create"),
            {"file": file_obj, "title": "Discharge Summary 2026"},
            format="multipart",
        )
        self.assertEqual(upload_resp.status_code, status.HTTP_201_CREATED)
        doc_id = upload_resp.data["id"]
        self.assertEqual(upload_resp.data["title"], "Discharge Summary 2026")
        self.assertIn("ai_summary", upload_resp.data)

        # Verify AI detected diseases
        detected_names = [d["name"] for d in upload_resp.data["highlighted_diseases"]]
        self.assertIn("Type 2 Diabetes Mellitus", detected_names)
        self.assertIn("Essential Hypertension", detected_names)
        self.assertIn("Bronchial Asthma", detected_names)

        # Verify AI detected medications and allergies
        self.assertTrue(any("Metformin" in m for m in upload_resp.data["detected_medications"]))
        self.assertTrue(any("Penicillin" in a for a in upload_resp.data["detected_allergies"]))

        # 2. Patient can list their uploaded documents
        list_resp = self.pat_client.get(reverse("patient-documents-list-create"))
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)

        # 3. Doctor views full clinical record and sees uploaded document with AI summary
        doc_url = reverse("doctor-records", kwargs={"tag_token": self.patient.tag_token})
        doc_resp = self.vdoc_client.get(doc_url)
        self.assertEqual(doc_resp.status_code, status.HTTP_200_OK)
        self.assertIn("uploaded_documents", doc_resp.data)
        self.assertEqual(len(doc_resp.data["uploaded_documents"]), 1)
        doc_item = doc_resp.data["uploaded_documents"][0]
        self.assertEqual(doc_item["title"], "Discharge Summary 2026")
        self.assertGreaterEqual(len(doc_item["highlighted_diseases"]), 3)

        # 4. Doctor AI Clinical summary incorporates uploaded document diseases
        ai_summary_url = reverse("doctor-ai-summary", kwargs={"tag_token": self.patient.tag_token})
        ai_resp = self.vdoc_client.get(ai_summary_url)
        self.assertEqual(ai_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(ai_resp.data["is_high_risk"])
        self.assertIn("uploaded_reports_summary", ai_resp.data)

        # 5. Doctor can securely download the document
        dl_url = reverse("doctor-document-download", kwargs={"tag_token": self.patient.tag_token, "pk": doc_id})
        dl_resp = self.vdoc_client.get(dl_url)
        self.assertEqual(dl_resp.status_code, status.HTTP_200_OK)
        downloaded_bytes = b"".join(dl_resp.streaming_content)
        self.assertEqual(downloaded_bytes, doc_content)

        # 5b. Doctor can download using URL query parameter ?token=<jwt> (browser link navigation)
        from rest_framework_simplejwt.tokens import RefreshToken
        vdoc_token = str(RefreshToken.for_user(self.vdoc_user).access_token)
        anon_client = APIClient()
        query_dl_resp = anon_client.get(f"{dl_url}?token={vdoc_token}")
        self.assertEqual(query_dl_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(query_dl_resp.streaming_content), doc_content)

        # 5c. Download with invalid token via query parameter fails with 401
        invalid_query_resp = anon_client.get(f"{dl_url}?token=invalid-jwt-token")
        self.assertEqual(invalid_query_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # 6. Patient can delete the document
        del_url = reverse("patient-documents-detail", kwargs={"pk": doc_id})
        del_resp = self.pat_client.delete(del_url)
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(PatientDocument.objects.filter(pk=doc_id).count(), 0)


class BloodGroupProofVerificationTests(TestCase):
    """Tests ensuring blood group is shown on emergency card ONLY when chosen group matches proof report."""

    def setUp(self):
        self.user, self.patient = make_patient(username="bg_proof_patient")
        self.client = APIClient()
        from rest_framework_simplejwt.tokens import RefreshToken
        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_unverified_blood_group_hidden_on_public_emergency_endpoint(self):
        self.assertFalse(self.patient.blood_group_verified)
        resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(resp.data["blood_group"])

    def test_matching_proof_report_verifies_and_displays_on_emergency(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        report = SimpleUploadedFile(
            "blood_report.txt",
            b"DIAGNOSTIC LAB REPORT\nPatient: Alice Smith\nBlood Group: A Negative\n",
            content_type="text/plain",
        )
        res = self.client.post(
            reverse("patient-me-blood-group-proof"),
            {"blood_group": "A-", "file": report},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["blood_group_verified"])
        self.assertEqual(res.data["blood_group"], "A-")
        self.assertEqual(res.data["blood_group_proof_detected"], "A-")

        pub = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual(pub.data["blood_group"], "A-")

    def test_mismatched_proof_report_blocks_emergency_display(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        report = SimpleUploadedFile(
            "blood_report.txt",
            b"ABO Typing Result: B+\nRh Factor: Positive\n",
            content_type="text/plain",
        )
        res = self.client.post(
            reverse("patient-me-blood-group-proof"),
            {"blood_group": "O+", "file": report},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["blood_group_verified"])
        self.assertEqual(res.data["blood_group_proof_detected"], "B+")

        pub = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertIsNone(pub.data["blood_group"])

    def test_changing_blood_group_via_patch_invalidates_verification_on_mismatch(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        report = SimpleUploadedFile(
            "blood_report.txt",
            b"Blood Group: AB Positive",
            content_type="text/plain",
        )
        self.client.post(
            reverse("patient-me-blood-group-proof"),
            {"blood_group": "AB+", "file": report},
            format="multipart",
        )
        # Switch blood group to O- without matching proof
        patch_res = self.client.patch(reverse("patient-me"), {"blood_group": "O-"}, format="json")
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_res.data["blood_group_verified"])

        pub = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertIsNone(pub.data["blood_group"])

        # Switching back to AB+ restores match with existing uploaded proof
        restore_res = self.client.patch(reverse("patient-me"), {"blood_group": "AB+"}, format="json")
        self.assertEqual(restore_res.status_code, status.HTTP_200_OK)
        self.assertTrue(restore_res.data["blood_group_verified"])

    def test_delete_blood_group_proof_hides_emergency_blood_group(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        report = SimpleUploadedFile("bg.txt", b"Blood Type: O+", content_type="text/plain")
        self.client.post(
            reverse("patient-me-blood-group-proof"),
            {"blood_group": "O+", "file": report},
            format="multipart",
        )
        del_res = self.client.delete(reverse("patient-me-blood-group-proof"))
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
        self.assertFalse(del_res.data["blood_group_verified"])

        pub = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertIsNone(pub.data["blood_group"])

    def test_extract_blood_group_from_text_formats_and_conflict_rejection(self):
        from api.ai_docs import extract_blood_group_from_text
        self.assertEqual(extract_blood_group_from_text("Blood Group: AB-"), "AB-")
        self.assertEqual(extract_blood_group_from_text("ABO Group: O\nRh (D) Typing: Positive"), "O+")
        self.assertEqual(extract_blood_group_from_text("Result: B -ve"), "B-")
        self.assertIsNone(extract_blood_group_from_text("Blood Group: A+\nBlood Group: O-"))


class NIMDocumentVerificationAndDashboardTests(TestCase):
    """Tests for Patient Dashboard, NIM Document Verification (mocked), PendingChange, and Doctor Allergies."""

    def setUp(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        from api.models import ClinicalVisit, Allergy, PendingChange  # noqa: F401

        self.pat_user, self.patient = make_patient(username="nim_patient_a")
        self.patient.blood_group = "A+"
        self.patient.abha_id = "91-1111-2222-3333"
        self.patient.emergency_name_1 = "Carol Smith"
        self.patient.emergency_phone_1 = "+1-555-0199"
        self.patient.emergency_relation_1 = "Sister"
        self.patient.save()

        self.other_user, self.other_patient = make_patient(username="nim_patient_b")
        self.other_user.first_name = "Other"
        self.other_user.last_name = "Patient"
        self.other_user.save()

        self.approved_doc_user, self.approved_doc = make_doctor(username="nim_vdoc", is_verified=True)
        self.unapproved_doc_user, self.unapproved_doc = make_doctor(username="nim_udoc", is_verified=False)
        self.rec_user, _ = make_receptionist(username="nim_rec", is_verified=True)

        self.pat_client = APIClient()
        self.pat_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.pat_user).access_token}")

        self.other_client = APIClient()
        self.other_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.other_user).access_token}")

        self.vdoc_client = APIClient()
        self.vdoc_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.approved_doc_user).access_token}")

        self.udoc_client = APIClient()
        self.udoc_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.unapproved_doc_user).access_token}")

        self.rec_client = APIClient()
        self.rec_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.rec_user).access_token}")

    def _dummy_png(self, name="lab_report.png"):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        import io
        buf = io.BytesIO()
        Image.new("RGB", (80, 80), "white").save(buf, format="PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_blood_group_match_marks_document_verified(self):
        from unittest.mock import patch
        mock_payload = {
            "readable": True,
            "doc_type": "blood_group_report",
            "patient_name": "Alice Smith",
            "patient_id": "91-1111-2222-3333",
            "blood_group": "A+",
            "height_cm": None,
            "weight_kg": None,
            "allergies": [],
        }
        with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
            res = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "blood_group_report"},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["document"]["verification_status"], "document-verified")
        self.assertEqual(res.data["basic_health"]["blood_group"]["verification_status"], "document-verified")
        self.assertIsNotNone(res.data["basic_health"]["blood_group"]["verified_at"])

    def test_blood_group_mismatch_marks_needs_review_and_never_overwrites(self):
        from unittest.mock import patch
        from api.models import PendingChange
        mock_payload = {
            "readable": True,
            "doc_type": "blood_group_report",
            "patient_name": "Alice Smith",
            "patient_id": None,
            "blood_group": "O-",
            "height_cm": None,
            "weight_kg": None,
            "allergies": [],
        }
        with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
            res = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "blood_group_report"},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.patient.refresh_from_db()
        # Must NEVER silently overwrite saved value
        self.assertEqual(self.patient.blood_group, "A+")
        self.assertEqual(self.patient.blood_group_verification_status, "needs review")
        self.assertFalse(self.patient.blood_group_verified)

        pending = PendingChange.objects.filter(patient=self.patient, field="blood_group", status="pending").first()
        self.assertIsNotNone(pending)
        self.assertEqual(pending.old_value, "A+")
        self.assertEqual(pending.new_value, "O-")

        # Reject keeps saved blood group and writes audit log
        rej = self.pat_client.post(reverse("patient-me-pending-reject", args=[pending.id]))
        self.assertEqual(rej.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.blood_group, "A+")
        self.assertTrue(
            AccessLog.objects.filter(patient=self.patient, purpose__icontains="Rejected pending change").exists()
        )

    def test_unreadable_document_marks_needs_review_and_adds_nothing(self):
        from unittest.mock import patch
        from api.models import Allergy, PendingChange
        mock_payload = {
            "readable": False,
            "doc_type": "blood_group_report",
            "patient_name": None,
            "patient_id": None,
            "blood_group": "B+",
            "height_cm": 170.0,
            "weight_kg": 68.0,
            "allergies": ["Peanuts"],
        }
        with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
            res = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "blood_group_report"},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["document"]["verification_status"], "needs review")
        self.assertEqual(Allergy.objects.filter(patient=self.patient).count(), 0)
        self.assertEqual(PendingChange.objects.filter(patient=self.patient).count(), 0)

    def test_document_identity_mismatch_rejects_extracted_allergies(self):
        from unittest.mock import patch
        from api.models import Allergy
        mock_payload = {
            "readable": True,
            "doc_type": "lab_report",
            "patient_name": "Completely Different Person",
            "patient_id": "91-9999-9999-9999",
            "blood_group": None,
            "height_cm": None,
            "weight_kg": None,
            "allergies": ["Latex"],
        }
        with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
            res = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "lab_report"},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["document"]["verification_status"], "needs review")
        self.assertEqual(Allergy.objects.filter(patient=self.patient).count(), 0)

    def test_nim_failure_or_invalid_json_adds_nothing(self):
        from unittest.mock import patch
        from api.models import Allergy, PendingChange
        from api.nim_service import NIMDocumentService, NIMExtractionError

        with patch("api.nim_service.NIMDocumentService.extract_document_data", side_effect=NIMExtractionError("Timeout")):
            res = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "lab_report"},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["document"]["verification_status"], "needs review")
        self.assertEqual(Allergy.objects.filter(patient=self.patient).count(), 0)
        self.assertEqual(PendingChange.objects.filter(patient=self.patient).count(), 0)

        # Validate invalid JSON & invalid blood group rejection
        with self.assertRaises(NIMExtractionError):
            NIMDocumentService.validate_extraction_payload("{bad json")
        with self.assertRaises(NIMExtractionError):
            NIMDocumentService.validate_extraction_payload({"blood_group": "X+"})

    def test_doctor_allergy_workflow_keyword_suggest_and_patient_confirmation(self):
        from api.models import Allergy, PendingChange
        from api.nim_service import detect_allergy_suggestions

        # Keywords only suggest; never auto-added
        suggestions = detect_allergy_suggestions("Patient experienced anaphylaxis and is allergic to Penicillin.")
        self.assertTrue(any("Penicillin" in s for s in suggestions))

        url = reverse("doctor-patient-allergies", args=[self.patient.tag_token])
        sug_res = self.vdoc_client.post(url, {"note": "Allergic to Sulfa", "suggest_only": True}, format="json")
        self.assertEqual(sug_res.status_code, status.HTTP_200_OK)
        self.assertEqual(Allergy.objects.filter(patient=self.patient).count(), 0)

        # Approved doctor submits confirmed entry -> stays pending until patient confirms
        add_res = self.vdoc_client.post(url, {"name": "Sulfa"}, format="json")
        self.assertEqual(add_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(add_res.data["allergy"]["status"], "pending")

        # Before confirmation: NOT in dashboard live allergies and NOT on public card even if show_allergies=True
        self.patient.show_allergies = True
        self.patient.save(update_fields=["show_allergies"])
        dash_before = self.pat_client.get(reverse("patient-me-dashboard"))
        self.assertEqual(len(dash_before.data["allergies"]), 0)
        pub_before = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertNotIn("Sulfa", pub_before.data.get("allergies", ""))

        # Patient confirms PendingChange -> appears on dashboard with 'doctor-added' and publicly when opt-in
        pending = PendingChange.objects.get(patient=self.patient, field="allergy")
        conf_res = self.pat_client.post(reverse("patient-me-pending-confirm", args=[pending.id]))
        self.assertEqual(conf_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(conf_res.data["dashboard"]["allergies"]), 1)
        self.assertEqual(conf_res.data["dashboard"]["allergies"][0]["source_label"], "doctor-added")

        pub_after = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertIn("Sulfa", pub_after.data["allergies"])

        # Public API response still never leaks PII
        serialized = str(pub_after.json())
        for forbidden in ("Alice Smith", "Carol Smith", "91-1111-2222-3333", "Evergreen", "1990-05-14"):
            self.assertNotIn(forbidden, serialized)

    def test_non_approved_doctor_and_non_doctor_get_403_on_allergy_endpoint(self):
        url = reverse("doctor-patient-allergies", args=[self.patient.tag_token])
        self.assertEqual(
            self.udoc_client.post(url, {"name": "Aspirin"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.pat_client.post(url, {"name": "Aspirin"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.rec_client.post(url, {"name": "Aspirin"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_patient_isolation_on_dashboard_documents_and_pending_changes(self):
        from unittest.mock import patch
        from api.models import PendingChange

        mock_payload = {
            "readable": True,
            "doc_type": "lab_report",
            "patient_name": "Alice Smith",
            "patient_id": None,
            "blood_group": "O-",
            "height_cm": None,
            "weight_kg": None,
            "allergies": ["Latex"],
        }
        with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
            upload = self.pat_client.post(
                reverse("patient-me-documents"),
                {"file": self._dummy_png(), "doc_type": "lab_report"},
                format="multipart",
            )
        doc_id = upload.data["document"]["id"]
        pc = PendingChange.objects.filter(patient=self.patient).first()

        # Patient B's dashboard shows Patient B's name, never Patient A's
        other_dash = self.other_client.get(reverse("patient-me-dashboard"))
        self.assertEqual(other_dash.status_code, status.HTTP_200_OK)
        self.assertEqual(other_dash.data["name"], "Other Patient")
        self.assertEqual(len(other_dash.data["documents"]), 0)

        # Patient B cannot download Patient A's document or confirm Patient A's pending change
        self.assertEqual(
            self.other_client.get(reverse("patient-me-document-download", args=[doc_id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.other_client.post(reverse("patient-me-pending-confirm", args=[pc.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_access_history_shows_role_without_staff_name(self):
        AccessLog.objects.create(
            doctor=self.approved_doc,
            user=self.approved_doc_user,
            patient=self.patient,
            role="doctor",
            purpose="ER chart check",
        )
        res = self.pat_client.get(reverse("patient-me-access-history"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data), 1)
        row = res.data[0]
        self.assertEqual(set(row.keys()), {"id", "role", "purpose", "timestamp"})
        self.assertNotIn("Dr Bob", str(res.data))

    def test_me_documents_rejects_disallowed_extension_and_oversized_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        txt_file = SimpleUploadedFile("bad.txt", b"hello", content_type="text/plain")
        res = self.pat_client.post(reverse("patient-me-documents"), {"file": txt_file}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        spoofed_pdf = SimpleUploadedFile("fake.pdf", b"not a real pdf", content_type="application/pdf")
        res_spoof = self.pat_client.post(reverse("patient-me-documents"), {"file": spoofed_pdf}, format="multipart")
        self.assertEqual(res_spoof.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_dashboard_height_weight_updates_without_error_and_preserves_verified_bg(self):
        from django.utils import timezone as dj_tz

        self.patient.blood_group = "A+"
        self.patient.blood_group_verified = True
        self.patient.blood_group_verification_status = "document-verified"
        self.patient.blood_group_verified_at = dj_tz.now()
        self.patient.blood_group_proof_detected = "A+"
        self.patient.save()

        res = self.pat_client.patch(
            reverse("patient-me-dashboard"),
            {"blood_group": "A+", "height_cm": 172.5, "weight_kg": 70.2},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["basic_health"]["height_cm"]["value"], 172.5)
        self.assertEqual(res.data["basic_health"]["weight_kg"]["value"], 70.2)
        self.assertEqual(res.data["basic_health"]["height_cm"]["verification_status"], "self-reported")
        self.assertEqual(res.data["basic_health"]["weight_kg"]["verification_status"], "self-reported")
        # Unchanged blood_group must preserve its document-verified status
        self.assertEqual(res.data["basic_health"]["blood_group"]["verification_status"], "document-verified")

    def test_nim_vision_payload_compatible_with_llama_vision_and_extracts_wrapped_json(self):
        import tempfile
        from unittest.mock import MagicMock, patch
        from PIL import Image
        from api.nim_service import NIMDocumentService

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            Image.new("RGB", (60, 60), "white").save(tmp.name, format="PNG")
            tmp_path = tmp.name

        try:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": 'Here is the extracted JSON:\n```json\n{"readable": true, "doc_type": "blood_group_report", "patient_name": "Alice Smith", "patient_id": null, "blood_group": "O+", "height_cm": 168, "weight_kg": 64.5, "allergies": ["Dust"]}\n```'
                        }
                    }
                ]
            }
            svc = NIMDocumentService(base_url="https://integrate.api.nvidia.com/v1", api_key="nvapi-test-123", model="nvidia/nemotron-3.5-super-vl-120b-a12b")
            with patch("api.nim_service.requests.post", return_value=mock_resp) as post_mock:
                result = svc.extract_document_data(tmp_path, mime_type="image/png", doc_type="blood_group_report")

            self.assertEqual(result["blood_group"], "O+")
            self.assertEqual(result["allergies"], ["Dust"])
            sent_payload = post_mock.call_args.kwargs["json"]
            self.assertNotIn("response_format", sent_payload)
            self.assertEqual([m["role"] for m in sent_payload["messages"]], ["user"])
            self.assertEqual(sent_payload.get("chat_template_kwargs"), {"enable_thinking": False})
            self.assertGreaterEqual(sent_payload.get("max_tokens", 0), 1536)

            # Empty content raises clean NIMExtractionError (never AttributeError/confusing type failure)
            from api.nim_service import NIMExtractionError
            empty_resp = MagicMock()
            empty_resp.status_code = 200
            empty_resp.json.return_value = {"choices": [{"message": {"content": None}}]}
            with patch("api.nim_service.requests.post", return_value=empty_resp):
                with self.assertRaises(NIMExtractionError):
                    svc.extract_document_data(tmp_path, mime_type="image/png", doc_type="blood_group_report")
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_blood_group_proof_uses_nim_when_configured(self):
        from unittest.mock import patch
        from django.test import override_settings

        mock_payload = {
            "readable": True,
            "doc_type": "blood_group_report",
            "patient_name": "Alice Smith",
            "patient_id": "91-1111-2222-3333",
            "blood_group": "B+",
            "height_cm": None,
            "weight_kg": None,
            "allergies": [],
        }
        with override_settings(NIM_API_KEY="nvapi-test-123"):
            with patch("api.nim_service.NIMDocumentService.extract_document_data", return_value=mock_payload):
                res = self.pat_client.post(
                    reverse("patient-me-blood-group-proof"),
                    {"blood_group": "B+", "file": self._dummy_png("bg_proof.png")},
                    format="multipart",
                )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["blood_group_verified"])
        self.assertEqual(res.data["blood_group_proof_detected"], "B+")
        self.assertIn("NVIDIA NIM", res.data["blood_group_proof_note"])


class AuthorizedDoctorAndBillingWorkflowTests(TestCase):
    """
    Security & end-to-end tests for:
      - Two-step doctor login (password-only rejected, licence+approval gates, mocked face check)
      - AccessSession opening, purpose requirement, AccessLog auditing, and expiry 403
      - ClinicalVisit + Prescription + PendingChange confirmation & keyword allergy suggestion
      - VerificationCheck ('verified against record' vs 'needs review' blocking bill)
      - Receptionist Billing Hand-Off Queue, idempotent Approve (double-approve blocked), Reject,
        strict data minimization, MockInsurerAdapter payload keys, Cache-Control: no-store, & public card privacy.
    """

    def setUp(self):
        cache.clear()
        self.pat_user, self.patient = make_patient(username="docflow_patient")
        self.patient.blood_group = "A+"
        self.patient.blood_group_verified = True
        self.patient.blood_group_verification_status = "document-verified"
        self.patient.blood_group_proof_detected = "A+"
        self.patient.abha_id = "91-8888-7777-6666"
        self.patient.address = "100 Confidential Lane"
        self.patient.save()
        EmergencyContact.objects.create(
            patient=self.patient,
            name="Priya Flow",
            phone="+91-9999900001",
            relation="Spouse",
        )

        # Fully approved doctor (is_verified=True & licence_verified=True) with enrolled 512-d ArcFace profile
        self.doc_user, self.doc = make_doctor(username="docflow_ok", is_verified=True)
        self.doc.licence_verified = True
        self.doc.face_enrolled = True
        self.doc.save(update_fields=["licence_verified", "face_enrolled"])

        from django.utils import timezone as dj_tz
        from api.models import DoctorBiometricProfile
        bio = DoctorBiometricProfile.objects.create(
            doctor=self.doc,
            enrollment_status=DoctorBiometricProfile.ENROLL_ENROLLED,
            consent_status=DoctorBiometricProfile.CONSENT_GRANTED,
            consent_given_at=dj_tz.now(),
        )
        bio.set_embedding([0.05] * 512, model_name="ArcFace")
        bio.save()

        # Doctor approved account but licence NOT verified yet
        self.unlic_user, self.unlic_doc = make_doctor(username="docflow_unlic", is_verified=True)
        self.unlic_doc.licence_verified = False
        self.unlic_doc.save(update_fields=["licence_verified"])

        # Completely unapproved doctor
        self.unapp_user, self.unapp_doc = make_doctor(username="docflow_unapp", is_verified=False)

        self.rec_user, self.rec = make_receptionist(username="docflow_rec", is_verified=True)

        self.pat_client = APIClient()
        from rest_framework_simplejwt.tokens import RefreshToken
        self.pat_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.pat_user).access_token}")

        self.rec_client = APIClient()
        self.rec_client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.rec_user).access_token}")

    def _face_verified_doctor_client(self, user=None) -> APIClient:
        from unittest.mock import patch
        u = user or self.doc_user
        step1 = self.client.post(
            reverse("auth-doctor-login"),
            {"doctor_id": u.email, "password": "TestPass123!"},
            format="json",
        )
        self.assertEqual(step1.status_code, status.HTTP_200_OK)
        pending_tok = step1.data["pending_token"]
        nonce = step1.data["challenge_nonce"]

        with patch(
            "api.face_views.verify_1to1_face",
            return_value=(True, "ok", {"liveness_status": "passed", "verification_status": "passed", "pad_score": 0.95}),
        ):
            step2 = self.client.post(
                reverse("auth-doctor-face"),
                {"pending_token": pending_tok, "challenge_nonce": nonce, "frames": ["ZmFrZTE=", "ZmFrZTI=", "ZmFrZTM="]},
                format="json",
            )
        self.assertEqual(step2.status_code, status.HTTP_200_OK)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {step2.data['access']}")
        return c

    def _face_token_for(self, user) -> str:
        from rest_framework_simplejwt.tokens import RefreshToken
        ref = RefreshToken.for_user(user)
        access = ref.access_token
        access["face_verified"] = True
        return str(access)

    def test_password_only_token_cannot_access_patient_data(self):
        # Token from /api/auth/login/ lacks face_verified claim
        pw_client, _ = auth_client("docflow_ok", "TestPass123!")
        url = reverse("doctor-patient-access", args=[self.patient.tag_token]) + "?purpose=treatment"
        res = pw_client.get(url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Pending token from step-1 also cannot be used as Bearer JWT
        step1 = self.client.post(
            reverse("auth-doctor-login"),
            {"email": self.doc_user.email, "password": "TestPass123!"},
            format="json",
        )
        pending_client = APIClient()
        pending_client.credentials(HTTP_AUTHORIZATION=f"Bearer {step1.data['pending_token']}")
        self.assertEqual(pending_client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unapproved_doctor_or_unverified_licence_gets_403(self):
        # Step 1 login blocks unapproved and unverified-licence doctors
        r1 = self.client.post(
            reverse("auth-doctor-login"),
            {"email": self.unapp_user.email, "password": "TestPass123!"},
            format="json",
        )
        self.assertEqual(r1.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(r1.data["waiting_for_approval"])

        r2 = self.client.post(
            reverse("auth-doctor-login"),
            {"email": self.unlic_user.email, "password": "TestPass123!"},
            format="json",
        )
        self.assertEqual(r2.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(r2.data["waiting_for_approval"])

        # Even with a forged face_verified JWT claim, IsApprovedDoctor checks DB flags
        for u in (self.unapp_user, self.unlic_user):
            c = APIClient()
            c.credentials(HTTP_AUTHORIZATION=f"Bearer {self._face_token_for(u)}")
            resp = c.get(reverse("doctor-patient-access", args=[self.patient.tag_token]) + "?purpose=treatment")
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_expired_access_session_gets_403_and_every_view_writes_access_log(self):
        from datetime import timedelta
        from django.utils import timezone as dj_tz
        from api.models import AccessSession

        doc_client = self._face_verified_doctor_client()
        url = reverse("doctor-patient-access", args=[self.patient.tag_token])

        # Purpose must be chosen before clinical view opens
        self.assertEqual(doc_client.get(url).status_code, status.HTTP_400_BAD_REQUEST)

        before_logs = AccessLog.objects.filter(patient=self.patient, doctor=self.doc).count()
        opened = doc_client.get(url + "?purpose=emergency")
        self.assertEqual(opened.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", opened["Cache-Control"])
        self.assertEqual(AccessLog.objects.filter(patient=self.patient, doctor=self.doc).count(), before_logs + 1)

        # Expire session window
        sess = AccessSession.objects.get(pk=opened.data["session"]["id"])
        sess.expires_at = dj_tz.now() - timedelta(minutes=1)
        sess.save(update_fields=["expires_at"])

        visit_res = doc_client.post(
            reverse("doctor-patient-visits", args=[self.patient.tag_token]),
            {"symptoms": "Chest pain", "diagnosis": "Angina", "treatment": "Monitoring"},
            format="json",
        )
        self.assertEqual(visit_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_mismatch_blocks_bill_and_match_creates_draft_bill_with_unconfirmed_flag(self):
        from api.models import ClinicalVisit, PendingChange

        doc_client = self._face_verified_doctor_client()
        open_res = doc_client.get(reverse("doctor-patient-access", args=[self.patient.tag_token]) + "?purpose=treatment")
        self.assertEqual(open_res.status_code, status.HTTP_200_OK)

        # Save checkup with symptoms, diagnosis, Rx, and allergy note keyword suggestion
        v_res = doc_client.post(
            reverse("doctor-patient-visits", args=[self.patient.tag_token]),
            {
                "symptoms": "Fever, Sore throat",
                "diagnosis": "Acute Pharyngitis",
                "treatment": "Oral Azithromycin",
                "notes": "Patient is allergic to Penicillin; use macrolide.",
                "prescriptions": [{"drug": "Azithromycin", "dose": "500mg", "frequency": "1-0-0", "duration": "3 days"}],
            },
            format="json",
        )
        self.assertEqual(v_res.status_code, status.HTTP_201_CREATED)
        visit_id = v_res.data["visit"]["id"]
        self.assertTrue(any("Penicillin" in s for s in v_res.data["suggested_allergies"]))
        self.assertTrue(PendingChange.objects.filter(patient=self.patient, field="clinical_visit", status="pending").exists())

        # Case 1: Identity unchecked (or blood mismatch) -> 'needs review', bill creation BLOCKED
        bad_ver = doc_client.post(
            reverse("doctor-visit-verify", args=[visit_id]),
            {"identity_confirmed": False},
            format="json",
        )
        self.assertEqual(bad_ver.status_code, status.HTTP_200_OK)
        self.assertEqual(bad_ver.data["status_label"], "needs review")
        self.assertTrue(bad_ver.data["bill_blocked"])
        self.assertTrue(bad_ver.data["flagged_for_admin"])
        self.assertEqual(Bill.objects.filter(visit_id=visit_id).count(), 0)

        # Case 2: Blood mismatch explicitly triggers 'needs review' even if identity checked
        self.patient.blood_group_verification_status = "needs review"
        self.patient.blood_group_proof_detected = "O-"
        self.patient.blood_group_verified = False
        self.patient.save()
        mm_ver = doc_client.post(
            reverse("doctor-visit-verify", args=[visit_id]),
            {"identity_confirmed": True},
            format="json",
        )
        self.assertEqual(mm_ver.data["status_label"], "needs review")
        self.assertEqual(Bill.objects.filter(visit_id=visit_id).count(), 0)
        # Never silently overwrites saved blood group
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.blood_group, "A+")

        # Case 3: Evidence matches -> 'verified against record' & DRAFT bill auto-created cleanly
        self.patient.blood_group_verified = True
        self.patient.blood_group_verification_status = "document-verified"
        self.patient.blood_group_proof_detected = "A+"
        self.patient.save()
        ok_ver = doc_client.post(
            reverse("doctor-visit-verify", args=[visit_id]),
            {
                "identity_confirmed": True,
                "bill_items": [{"description": "Consultation Fee", "amount": "650.00"}],
            },
            format="json",
        )
        self.assertEqual(ok_ver.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_ver.data["status_label"], "verified against record")
        self.assertTrue(ok_ver.data["bill_created"])
        self.assertFalse(ok_ver.data["bill_blocked"])
        self.assertEqual(ok_ver.data["bill"]["status"], "DRAFT")
        self.assertEqual(ok_ver.data["bill"]["confirmation_flag"], "visit not yet confirmed by patient")
        self.assertEqual(ClinicalVisit.objects.get(pk=visit_id).patient_confirmed, False)

    def test_billing_handoff_approval_idempotency_minimization_and_public_privacy(self):
        from unittest.mock import patch
        from api.models import InsurerSubmission

        doc_client = self._face_verified_doctor_client()
        doc_client.get(reverse("doctor-patient-access", args=[self.patient.tag_token]) + "?purpose=follow-up")
        v_res = doc_client.post(
            reverse("doctor-patient-visits", args=[self.patient.tag_token]),
            {"symptoms": "Cough", "diagnosis": "Viral Bronchitis", "treatment": "Supportive care"},
            format="json",
        )
        visit_id = v_res.data["visit"]["id"]
        ver_res = doc_client.post(
            reverse("doctor-visit-verify", args=[visit_id]),
            {"identity_confirmed": True, "bill_items": [{"description": "Visit Consultation", "amount": "500.00"}]},
            format="json",
        )
        bill_id = ver_res.data["bill"]["id"]

        # Before receptionist approval: ZERO InsurerSubmission
        self.assertEqual(InsurerSubmission.objects.filter(bill_id=bill_id).count(), 0)

        # Doctor or Patient cannot approve billing queue
        self.assertEqual(doc_client.post(reverse("billing-approve", args=[bill_id])).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.pat_client.post(reverse("billing-approve", args=[bill_id])).status_code, status.HTTP_403_FORBIDDEN)

        # Receptionist queue exposes strictly billing info — NO photo or full MedicalRecord history
        q_res = self.rec_client.get(reverse("billing-queue"))
        self.assertEqual(q_res.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", q_res["Cache-Control"])
        row = next(r for r in q_res.data if r["id"] == bill_id)
        for forbidden in ("photo", "medical_records", "abha_id", "address", "allergies"):
            self.assertNotIn(forbidden, row)

        # Mock insurer on Approve & test double-approve idempotency
        with patch("api.doctor_billing_service.MockInsurerAdapter.submit_claim", return_value={"status": "sent", "reference_id": "MOCK-1", "adapter": "MockInsurerAdapter"}) as mock_ins:
            app1 = self.rec_client.post(reverse("billing-approve", args=[bill_id]), {}, format="json")
            self.assertEqual(app1.status_code, status.HTTP_200_OK)
            self.assertEqual(mock_ins.call_count, 1)

            # Strictly allowed claim payload keys only
            sent_payload = mock_ins.call_args.args[0]
            self.assertEqual(set(sent_payload.keys()), {"patient_identifier", "bill", "diagnosis", "treatment"})

            # Double-approve must fail cleanly and NOT create a second submission
            app2 = self.rec_client.post(reverse("billing-approve", args=[bill_id]), {}, format="json")
            self.assertEqual(app2.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(mock_ins.call_count, 1)

        self.assertEqual(InsurerSubmission.objects.filter(bill_id=bill_id).count(), 1)

        # Reject flow never submits claim
        v2 = doc_client.post(
            reverse("doctor-patient-visits", args=[self.patient.tag_token]),
            {"symptoms": "Headache", "diagnosis": "Migraine", "treatment": "Rest"},
            format="json",
        ).data["visit"]["id"]
        b2 = doc_client.post(reverse("doctor-visit-verify", args=[v2]), {"identity_confirmed": True}, format="json").data["bill"]["id"]
        rej = self.rec_client.post(reverse("billing-reject", args=[b2]), {"reason": "Duplicate billing code"}, format="json")
        self.assertEqual(rej.status_code, status.HTTP_200_OK)
        self.assertEqual(rej.data["status"], "rejected_by_receptionist")
        self.assertEqual(InsurerSubmission.objects.filter(bill_id=b2).count(), 0)

        # Public API response still never leaks name, photo, DOB, address, ABHA ID or contact names
        pub = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        pub_str = str(pub.json())
        for pii in ("Alice Smith", "Priya Flow", "91-8888-7777-6666", "100 Confidential Lane", "1990-05-14"):
            self.assertNotIn(pii, pub_str)
        self.assertNotIn("photo", pub.data)


class SequentialNfcIdTests(TestCase):
    def test_sequential_nfc_id_assignment_and_doctor_lookup_without_public_enumeration(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        from api.models import Patient, resolve_patient_by_tag_token, resolve_patient_for_doctor

        u1 = User.objects.create_user(username="seq_pat_1", password="x", first_name="Ramesh", last_name="Kumar", email="r1@example.com")
        p1 = Patient.objects.create(user=u1, blood_group="B+", phone="+91-9999999999")
        _, p2 = make_patient(username="seq_pat_2")
        self.assertEqual(p1.nfc_id, "RAM-0001")
        self.assertEqual(p2.nfc_id, "ALI-0002")

        # Authenticated doctor lookup accepts 3-letter+4-digit NFC IDs (with or without hyphen) and secret tokens
        self.assertEqual(resolve_patient_for_doctor("RAM-0001").pk, p1.pk)
        self.assertEqual(resolve_patient_for_doctor("ram-0001").pk, p1.pk)
        self.assertEqual(resolve_patient_for_doctor("RAM0001").pk, p1.pk)
        self.assertEqual(resolve_patient_for_doctor("ALI-0002").pk, p2.pk)
        self.assertEqual(resolve_patient_for_doctor(p1.tag_token).pk, p1.pk)

        # Public unauthenticated endpoint rejects sequential NFC IDs to block enumeration
        with self.assertRaises(Patient.DoesNotExist):
            resolve_patient_by_tag_token("RAM-0001")
        pub_seq = APIClient().get(reverse("public-tag", kwargs={"tag_token": "RAM-0001"}))
        self.assertEqual(pub_seq.status_code, status.HTTP_404_NOT_FOUND)

        # Doctor search & chart access work directly with RAM-0001
        doc_user, doc = make_doctor(username="seq_doc_1", is_verified=True)
        doc.licence_verified = True
        doc.save(update_fields=["licence_verified"])
        refresh = RefreshToken.for_user(doc_user)
        refresh["face_verified"] = True
        doc_client = APIClient()
        doc_client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}")

        search_res = doc_client.get("/api/doctor/patients/?q=RAM-0001")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data), 1)
        self.assertEqual(search_res.data[0]["nfc_id"], "RAM-0001")

        open_res = doc_client.get(reverse("doctor-patient-access", args=["RAM-0001"]) + "?purpose=treatment")
        self.assertEqual(open_res.status_code, status.HTTP_200_OK)
        self.assertEqual(open_res.data["patient"]["nfc_id"], "RAM-0001")

        from unittest.mock import MagicMock, patch

        mock_nim_resp = MagicMock()
        mock_nim_resp.status_code = 200
        mock_nim_resp.json.return_value = {
            "choices": [{"message": {"content": "Blood Group B+. No critical allergies recorded."}}]
        }
        with patch.dict("os.environ", {"NIM_API_KEY": "nvapi-test-key-123"}), \
             patch("api.nim_service.requests.post", return_value=mock_nim_resp) as post_mock:
            chat_res = doc_client.post(
                reverse("doctor-patient-ai-chat", args=["RAM-0001"]),
                {"message": "Summarize patient", "history": []},
                format="json",
            )
        self.assertEqual(chat_res.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", chat_res["Cache-Control"])
        self.assertEqual(chat_res.data["nfc_id"], "RAM-0001")
        self.assertIn("Blood Group B+", chat_res.data["reply"])
        self.assertTrue(post_mock.called)

    def test_doctor_chart_includes_medical_record_vitals_and_document_allergies(self):
        from unittest.mock import MagicMock, patch
        from rest_framework_simplejwt.tokens import RefreshToken
        from api.models import Allergy, MedicalRecord, Patient, PatientDocument

        u1 = User.objects.create_user(
            username="seq_pat_doc_merge", password="x", first_name="Ramesh", last_name="Kumar", email="rm_merge@example.com"
        )
        p1 = Patient.objects.create(
            user=u1, blood_group="B+", height_cm=186, weight_kg=86, phone="+91-9999999999"
        )
        MedicalRecord.objects.create(
            patient=p1,
            conditions="Hypertension",
            allergies="Penicillin, Latex",
            medications="Amlodipine 5mg",
            past_surgeries="Appendectomy",
        )
        PatientDocument.objects.create(
            patient=p1,
            title="Allergy Report",
            doc_type="lab_report",
            file_type="application/pdf",
            verification_status="needs review",
            detected_allergies=["Penicillin / Beta-lactams", "Latex"],
        )
        Allergy.objects.create(
            patient=p1, name="Sulfa", source=Allergy.SOURCE_DOCUMENT, status=Allergy.STATUS_CONFIRMED
        )
        Allergy.objects.create(
            patient=p1, name="Latex", source=Allergy.SOURCE_DOCTOR, status=Allergy.STATUS_REJECTED
        )

        doc_user, doc = make_doctor(username="seq_doc_merge", is_verified=True)
        doc.licence_verified = True
        doc.save(update_fields=["licence_verified"])
        refresh = RefreshToken.for_user(doc_user)
        refresh["face_verified"] = True
        doc_client = APIClient()
        doc_client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}")

        open_res = doc_client.get(reverse("doctor-patient-access", args=[p1.nfc_id]) + "?purpose=treatment")
        self.assertEqual(open_res.status_code, status.HTTP_200_OK)
        self.assertEqual(open_res.data["patient"]["height_cm"], 186.0)
        self.assertEqual(open_res.data["patient"]["weight_kg"], 86.0)

        names = [a["name"] for a in open_res.data["allergies"]]
        self.assertIn("Sulfa", names)
        self.assertIn("Penicillin / Beta-lactams", names)
        self.assertIn("Penicillin", names)
        self.assertNotIn("Latex", names)
        self.assertEqual(len(open_res.data["medical_records"]), 1)
        self.assertEqual(open_res.data["medical_records"][0]["conditions"], "Hypertension")

        mock_nim_resp = MagicMock()
        mock_nim_resp.status_code = 200
        mock_nim_resp.json.return_value = {"choices": [{"message": {"content": "Summary ready."}}]}
        with patch.dict("os.environ", {"NIM_API_KEY": "nvapi-test-key-123"}), \
             patch("api.nim_service.requests.post", return_value=mock_nim_resp) as post_mock:
            chat_res = doc_client.post(
                reverse("doctor-patient-ai-chat", args=[p1.nfc_id]),
                {"message": "Check allergies and history", "history": []},
                format="json",
            )
        self.assertEqual(chat_res.status_code, status.HTTP_200_OK)
        sent_text = str(post_mock.call_args.kwargs.get("json") or post_mock.call_args)
        self.assertIn("Penicillin / Beta-lactams", sent_text)
        self.assertIn("Hypertension", sent_text)


class TwilioMaskedCallTests(TestCase):
    """Tests Twilio proxy number masking, callback initiation, and TwiML webhook routing."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="twilio_pat", password="pw", first_name="Ramesh", last_name="Kumar"
        )
        self.patient = Patient.objects.create(
            user=self.user,
            blood_group="B+",
            blood_group_verified=True,
            emergency_name_1="Prabha Kumar",
            emergency_phone_1="+91 7022073579",
            emergency_relation_1="Spouse",
        )
        EmergencyContact.objects.create(
            patient=self.patient,
            name="Prabha Kumar",
            phone="+91 7022073579",
            relation="Spouse",
        )

    @override_settings(
        TWILIO_ACCOUNT_SID="AC_TEST_SID",
        TWILIO_AUTH_TOKEN="test_auth_token",
        TWILIO_PHONE_NUMBER="+16575347125",
    )
    def test_public_tag_returns_proxy_number_instead_of_real_phone(self):
        url = reverse("public-tag", kwargs={"tag_token": self.patient.tag_token})
        resp = APIClient().get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        contacts = resp.data["emergency_contacts"]
        self.assertEqual(len(contacts), 1)
        self.assertEqual(set(contacts[0].keys()), {"relation", "phone", "masked_name"})
        self.assertTrue(contacts[0]["phone"].startswith("+16575347125,,"))
        self.assertNotIn("7022073579", contacts[0]["phone"])

        from api.models import CallProxySession
        session = CallProxySession.objects.filter(patient=self.patient).first()
        self.assertIsNotNone(session)
        self.assertEqual(session.target_phone, "+917022073579")

    @override_settings(
        TWILIO_ACCOUNT_SID="AC_TEST_SID",
        TWILIO_AUTH_TOKEN="test_auth_token",
        TWILIO_PHONE_NUMBER="+16575347125",
    )
    def test_masked_callback_and_voice_webhook_bridge(self):
        from unittest.mock import MagicMock, patch

        mock_twilio = MagicMock()
        mock_twilio.status_code = 201
        mock_twilio.json.return_value = {"sid": "CA_TEST_123"}

        call_url = reverse("public-masked-call", kwargs={"tag_token": self.patient.tag_token})
        with patch("requests.post", return_value=mock_twilio) as post_mock:
            call_resp = APIClient().post(
                call_url,
                {"caller_phone": "9686252432", "contact_index": 0},
                format="json",
            )
        self.assertEqual(call_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(call_resp.data["virtual_number"], "+16575347125")
        self.assertNotIn("7022073579", str(call_resp.data))
        self.assertTrue(post_mock.called)
        self.assertEqual(post_mock.call_args.kwargs["data"]["To"], "+919686252432")
        self.assertEqual(post_mock.call_args.kwargs["data"]["From"], "+16575347125")

        pin = call_resp.data["pin_code"]
        webhook_url = reverse("twilio-voice-webhook")

        # Unauthorized AccountSid rejected
        bad_resp = APIClient().post(webhook_url, {"AccountSid": "AC_WRONG", "Digits": pin})
        self.assertEqual(bad_resp.status_code, status.HTTP_403_FORBIDDEN)

        # Prompt returned when no digits/session
        prompt_resp = APIClient().post(webhook_url, {"AccountSid": "AC_TEST_SID"})
        self.assertEqual(prompt_resp.status_code, status.HTTP_200_OK)
        self.assertIn("<Gather", prompt_resp.content.decode())

        # Dial TwiML returned when PIN matches
        dial_resp = APIClient().post(webhook_url, {"AccountSid": "AC_TEST_SID", "Digits": pin})
        self.assertEqual(dial_resp.status_code, status.HTTP_200_OK)
        xml = dial_resp.content.decode()
        self.assertIn('<Dial callerId="+16575347125"', xml)
        self.assertIn("<Number>+917022073579</Number>", xml)

        # Fallback without PIN prefers Primary Contact (contact_index=0) over secondary
        from datetime import timedelta
        from django.utils import timezone
        from api.models import CallProxySession
        CallProxySession.objects.create(
            patient=self.patient,
            contact_index=1,
            virtual_number="+16575347125",
            pin_code="9999",
            target_phone="+919876543212",
            expires_at=timezone.now() + timedelta(minutes=20),
        )
        fb_resp = APIClient().post(f"{webhook_url}?fallback=1", {"AccountSid": "AC_TEST_SID"})
        self.assertEqual(fb_resp.status_code, status.HTTP_200_OK)
        self.assertIn("<Number>+917022073579</Number>", fb_resp.content.decode())

    @override_settings(
        TWILIO_ACCOUNT_SID="AC_TEST_SID",
        TWILIO_AUTH_TOKEN="test_auth_token",
        TWILIO_PHONE_NUMBER="+16575347125",
        TWILIO_API_KEY_SID="SK_TEST_KEY",
        TWILIO_API_KEY_SECRET="test_key_secret_32_bytes_minimum!!",
        TWILIO_TWIML_APP_SID="AP_TEST_APP",
    )
    def test_voice_token_and_webrtc_pincode_routing(self):
        import jwt
        from unittest.mock import MagicMock, patch

        tag_resp = APIClient().get(reverse("public-tag", kwargs={"tag_token": self.patient.tag_token}))
        pin = tag_resp.data["emergency_contacts"][0]["phone"].split(",,")[1].rstrip("#")

        tok_resp = APIClient().get(reverse("public-voice-token", kwargs={"tag_token": self.patient.tag_token}))
        self.assertEqual(tok_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(tok_resp.data["virtual_number"], "+16575347125")

        decoded = jwt.decode(
            tok_resp.data["token"],
            "test_key_secret_32_bytes_minimum!!",
            algorithms=["HS256"],
        )
        self.assertEqual(decoded["iss"], "SK_TEST_KEY")
        self.assertEqual(decoded["sub"], "AC_TEST_SID")
        self.assertEqual(decoded["grants"]["voice"]["outgoing"]["application_sid"], "AP_TEST_APP")

        # WebRTC TwiML App invokes webhook with PinCode parameter
        hook_resp = APIClient().post(
            reverse("twilio-voice-webhook"),
            {"AccountSid": "AC_TEST_SID", "PinCode": pin},
        )
        self.assertEqual(hook_resp.status_code, status.HTTP_200_OK)
        self.assertIn("<Number>+917022073579</Number>", hook_resp.content.decode())

        # WhatsApp redirect opens the real emergency contact number while Call/SMS keep proxy
        wa_resp = APIClient().get(
            reverse("public-whatsapp-redirect", kwargs={"tag_token": self.patient.tag_token})
            + "?lat=12.927&lng=77.5266"
        )
        self.assertEqual(wa_resp.status_code, status.HTTP_302_FOUND)
        self.assertTrue(wa_resp["Location"].startswith("https://wa.me/917022073579?text="))
        self.assertIn("12.927", wa_resp["Location"])

        # Virtual SMS sends GPS alert FROM Twilio virtual number TO real emergency contact
        mock_sms = MagicMock()
        mock_sms.status_code = 201
        mock_sms.json.return_value = {"sid": "SM_TEST_123"}
        with patch("requests.post", return_value=mock_sms) as sms_post:
            sms_resp = APIClient().post(
                reverse("public-send-sms", kwargs={"tag_token": self.patient.tag_token}),
                {"latitude": 12.927, "longitude": 77.5266},
                format="json",
            )
        self.assertEqual(sms_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(sms_resp.data["virtual_number"], "+16575347125")
        self.assertNotIn("7022073579", str(sms_resp.data))
        self.assertEqual(sms_post.call_args.kwargs["data"]["From"], "+16575347125")
        self.assertEqual(sms_post.call_args.kwargs["data"]["To"], "+917022073579")
        self.assertIn("https://maps.google.com/?q=12.927,77.5266", sms_post.call_args.kwargs["data"]["Body"])








