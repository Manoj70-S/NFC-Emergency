"""
Management command: seed_dev_data

Creates a complete set of development fixtures covering all 12 phases:
  - Admin (superuser)
  - Patient Alice (full profile, medical records, policy, emergency contacts)
  - Patient Bob (secondary patient for cross-user isolation tests)
  - Doctor Emily (verified physician)
  - Doctor James (unverified physician)
  - Receptionist Riya (hospital desk intake)
  - Claims Officer Karan (Star Health adjudicator)
  - Insurance Companies (Star Health, ICICI Lombard) & Plans
  - Episode Admission, Itemized Bill charges, and Pre-Auth Claim

Usage:
    python manage.py seed_dev_data [--force]
"""

from decimal import Decimal
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from api.models import (
    Admission,
    Bill,
    BillItem,
    Claim,
    ClaimsOfficer,
    Doctor,
    DoctorDevice,
    DoctorFaceTemplate,
    EmergencyContact,
    InsuranceCompany,
    InsurancePlan,
    InsurerReviewer,
    MedicalRecord,
    Patient,
    PatientPolicy,
    Receptionist,
    ScanAlert,
    PatientDocument,
    ClinicalVisit,
    Allergy,
    PendingChange,
)


class Command(BaseCommand):
    help = "Seed development database with comprehensive hospital and insurance test fixtures."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force seeding even when DEBUG=False",
        )

    def handle(self, *args, **options):
        if not self._is_dev() and not options.get("force"):
            self.stderr.write(
                "[WARN] seed_dev_data requires --force when DEBUG=False."
            )
            return

        self.stdout.write("[SEED] Initializing NFC Medical ID + Insurance Claims test fixtures...\n")

        # ── 1. Admin Superuser ────────────────────────────────────────────────
        admin = self._create_user(
            username="admin",
            password="Admin123!",
            first_name="Super",
            last_name="Admin",
            email="admin@nfcmedical.local",
            is_staff=True,
            is_superuser=True,
        )
        self.stdout.write("  [OK] Admin superuser created.")

        # ── 2. Verified & Pending Doctors ─────────────────────────────────────
        vdoc_user = self._create_user(
            username="doctor_verified",
            password="Doctor123!",
            first_name="Emily",
            last_name="Chen",
            email="emily.chen@hospital.local",
        )
        vdoc, _ = Doctor.objects.get_or_create(
            user=vdoc_user,
            defaults={"license_no": "MD-123456", "is_verified": True, "licence_verified": True},
        )
        if not vdoc.is_verified or not vdoc.licence_verified:
            vdoc.is_verified = True
            vdoc.licence_verified = True
            vdoc.save(update_fields=["is_verified", "licence_verified"])

        # Registered test device for Doctor
        DoctorDevice.objects.get_or_create(
            doctor=vdoc,
            device_id="demo-ipad-station-01",
            defaults={"device_name": "ER Trauma Bay Tablet #1", "is_revoked": False},
        )

        # Ensure legacy mock templates are cleared so Dr. Emily enrolls a live ArcFace 512-d template
        vdoc.face_locked = False
        vdoc.face_failed_attempts = 0
        vdoc.save(update_fields=["is_verified", "licence_verified", "face_locked", "face_failed_attempts"])
        self.stdout.write("  [OK] Verified Doctor (Dr. Emily Chen) & Device seeded (ready for live ArcFace enrollment).")

        pdoc_user = self._create_user(
            username="doctor_pending",
            password="Doctor123!",
            first_name="James",
            last_name="Walker",
            email="james.walker@hospital.local",
        )
        Doctor.objects.get_or_create(
            user=pdoc_user,
            defaults={"license_no": "MD-654321", "is_verified": False, "licence_verified": False},
        )
        self.stdout.write("  [OK] Pending Doctor (Dr. James Walker) created.")

        # ── 3. Hospital Receptionist Desk Staff ───────────────────────────────
        rec_user = self._create_user(
            username="receptionist_riya",
            password="Reception123!",
            first_name="Riya",
            last_name="Sharma",
            email="riya.sharma@hospital.local",
        )
        receptionist, _ = Receptionist.objects.get_or_create(
            user=rec_user,
            defaults={"employee_id": "REC-001", "is_verified": True},
        )
        if not receptionist.is_verified:
            receptionist.is_verified = True
            receptionist.save(update_fields=["is_verified"])
        self.stdout.write("  [OK] Verified Hospital Receptionist (Riya Sharma) created.")

        # ── 4. Insurance Carriers & Plans ─────────────────────────────────────
        star_company, _ = InsuranceCompany.objects.get_or_create(
            code="STAR_HEALTH",
            defaults={
                "name": "Star Health & Allied Insurance",
                "email": "claims@starhealth.in",
                "phone": "+91-44-2828-8800",
            },
        )

        icici_company, _ = InsuranceCompany.objects.get_or_create(
            code="ICICI_LOMBARD",
            defaults={
                "name": "ICICI Lombard General Insurance",
                "email": "claims@icicilombard.com",
                "phone": "+91-22-6166-0000",
            },
        )

        star_plan, _ = InsurancePlan.objects.get_or_create(
            company=star_company,
            name="Star Comprehensive Health Shield",
            defaults={
                "max_coverage_limit": Decimal("500000.00"),
                "room_rent_sublimit": Decimal("3000.00"),
                "icu_sublimit": Decimal("7000.00"),
                "co_pay_percentage": Decimal("10.00"),
            },
        )

        InsurancePlan.objects.get_or_create(
            company=icici_company,
            name="ICICI Health Shield Plus",
            defaults={
                "max_coverage_limit": Decimal("1000000.00"),
                "room_rent_sublimit": Decimal("5000.00"),
                "icu_sublimit": Decimal("10000.00"),
                "co_pay_percentage": Decimal("5.00"),
            },
        )
        self.stdout.write("  [OK] Insurance Carriers & Coverage Plans created.")

        # ── 5. Insurance Claims Officer ───────────────────────────────────────
        officer_user = self._create_user(
            username="officer_karan",
            password="Claims123!",
            first_name="Karan",
            last_name="Mehta",
            email="karan.mehta@starhealth.in",
        )
        officer, _ = ClaimsOfficer.objects.get_or_create(
            user=officer_user,
            defaults={"company": star_company, "employee_id": "CO-STAR-01", "is_verified": True},
        )
        if not officer.is_verified:
            officer.is_verified = True
            officer.save(update_fields=["is_verified"])
        self.stdout.write("  [OK] Verified Insurance Claims Officer (Karan Mehta - Star Health) created.")

        insurer_demo_user = self._create_user(
            username="insurer_demo",
            password="InsurerDemo123!",
            first_name="Demo",
            last_name="Insurer Reviewer",
            email="insurer_demo@healthtag.local",
        )
        insurer_rev, _ = InsurerReviewer.objects.get_or_create(
            user=insurer_demo_user,
            defaults={"reviewer_code": "DEMO-REV-01", "is_verified": True},
        )
        if not insurer_rev.is_verified:
            insurer_rev.is_verified = True
            insurer_rev.save(update_fields=["is_verified"])
        self.stdout.write("  [OK] Simulated Insurer Reviewer (insurer_demo) created.")

        # ── 6. Patient Alice Johnson ──────────────────────────────────────────
        alice_user = self._create_user(
            username="patient_alice",
            password="Patient123!",
            first_name="Alice",
            last_name="Johnson",
            email="alice@example.com",
        )
        alice, created = Patient.objects.get_or_create(
            user=alice_user,
            defaults={
                "tag_token": "anWsFn0II6K6Xrnpko6baw",
                "dob": "1990-05-14",
                "gender": "Female",
                "blood_group": "A+",
                "height_cm": Decimal("165.0"),
                "weight_kg": Decimal("62.5"),
                "height_verification_status": "self-reported",
                "weight_verification_status": "self-reported",
                "phone": "+1-555-0101",
                "address": "742 Evergreen Terrace, Apt 3B",
                "city": "Springfield",
                "abha_id": "91-0000-0000-0001",
                "emergency_name_1": "Bob Johnson",
                "emergency_relation_1": "Spouse",
                "emergency_phone_1": "+1-555-0102",
                "emergency_name_2": "Springfield General ER",
                "emergency_relation_2": "Emergency Hospital",
                "emergency_phone_2": "+1-555-9111",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )

        if not alice.emergency_contacts.exists():
            EmergencyContact.objects.create(
                patient=alice,
                name="Bob Johnson",
                phone="+1-555-0102",
                relation="Husband",
            )
            EmergencyContact.objects.create(
                patient=alice,
                name="Springfield General ER",
                phone="+1-555-9111",
                relation="Emergency Hospital",
            )

        if not alice.clinical_visits.exists():
            ClinicalVisit.objects.create(
                patient=alice,
                doctor=vdoc,
                visit_date=timezone.now() - timezone.timedelta(days=12),
                diagnosis="Type 2 Diabetes Follow-up & Mild Hypertension",
                treatment="Continue Metformin 500mg BD; low-sodium DASH diet and daily BP log.",
            )
            ClinicalVisit.objects.create(
                patient=alice,
                doctor=vdoc,
                visit_date=timezone.now() - timezone.timedelta(days=95),
                diagnosis="Post-Appendectomy Wound Check",
                treatment="Incision healed cleanly; discontinue oral antibiotics.",
            )

        if not alice.structured_allergies.exists():
            Allergy.objects.create(
                patient=alice,
                name="Penicillin",
                source=Allergy.SOURCE_DOCTOR,
                added_by=vdoc,
                status=Allergy.STATUS_CONFIRMED,
            )

        if alice.medical_records.count() < 3:
            if not alice.medical_records.exists():
                MedicalRecord.objects.create(
                    patient=alice,
                    conditions="Type 2 Diabetes, Hypertension",
                    allergies="Penicillin, Sulfonamides",
                    medications="Metformin 500mg twice daily, Lisinopril 10mg once daily",
                    past_surgeries="Cholecystectomy (2019)",
                    notes="Patient is stable. Last HbA1c reading: 6.8%. Strictly avoid beta-lactam antibiotics.",
                )
            MedicalRecord.objects.create(
                patient=alice,
                conditions="Hypertension, Sinus Tachycardia",
                allergies="Penicillin",
                medications="Metformin 500mg daily, Lisinopril 5mg daily",
                past_surgeries="Cholecystectomy (2019)",
                notes="Cardiology review: Resting BP 138/88 mmHg. Advised 30 min brisk walk, low-salt diet. Follow-up in 6 months.",
            )
            MedicalRecord.objects.create(
                patient=alice,
                conditions="Essential Hypertension, Pre-Diabetes",
                allergies="Penicillin",
                medications="Dietary control, Metformin 250mg once daily",
                past_surgeries="Cholecystectomy (2019)",
                notes="Routine annual health screen. Fasting glucose: 112 mg/dL. Renal and liver function tests within normal limits.",
            )

        # Seed an AI-analyzed uploaded medical report for Alice
        from django.core.files.base import ContentFile
        from api.ai_docs import analyze_medical_document_text
        if not alice.uploaded_documents.exists():
            report_text = (
                "METROPOLITAN GENERAL HOSPITAL - CLINICAL LAB & CARDIOLOGY REPORT\n"
                "Patient: Alice Johnson | Age: 36 | Gender: Female\n"
                "Attending Physician: Dr. Emily Chen, MD (Cardiology)\n\n"
                "CLINICAL FINDINGS & DIAGNOSES:\n"
                "- Type 2 Diabetes Mellitus (HbA1c: 7.8% - Suboptimal glycemic control)\n"
                "- Essential Hypertension (Stage 1 - Resting BP 138/88 mmHg)\n"
                "- Bronchial Asthma (Intermittent mild bronchospasm)\n\n"
                "CURRENT MEDICATIONS & DOSAGES:\n"
                "- Metformin 500mg orally twice daily with meals\n"
                "- Lisinopril 10mg orally once daily in the morning\n"
                "- Salbutamol inhaler 100mcg 2 puffs as needed for wheezing\n\n"
                "DOCUMENTED ALLERGIES & CONTRAINDICATIONS:\n"
                "- Severe Penicillin anaphylaxis (Avoid beta-lactams & cephalosporins)\n\n"
                "CARDIAC ECHOCARDIOGRAM IMPRESSION:\n"
                "Normal left ventricular ejection fraction (LVEF 60%). No regional wall motion abnormalities. "
                "Mild concentric LV remodeling consistent with chronic essential hypertension.\n"
            )
            doc_file = ContentFile(report_text.encode("utf-8"), name="alice_cardiology_discharge_report.txt")
            analysis = analyze_medical_document_text(report_text, title="Cardiology & Lab Discharge Summary 2026")
            PatientDocument.objects.create(
                patient=alice,
                title="Cardiology & Lab Discharge Summary 2026",
                file=doc_file,
                file_type="text/plain",
                file_size=len(report_text),
                extracted_text=analysis["extracted_text"],
                ai_summary=analysis["ai_summary"],
                highlighted_diseases=analysis["highlighted_diseases"],
                detected_medications=analysis["detected_medications"],
                detected_allergies=analysis["detected_allergies"],
                triage_level=analysis["triage_level"],
            )

        # Alice's Insurance Policy
        alice_policy, _ = PatientPolicy.objects.get_or_create(
            patient=alice,
            policy_number="STAR-POL-88219",
            defaults={
                "plan": star_plan,
                "valid_from": "2026-01-01",
                "valid_to": "2027-01-01",
                "is_active": True,
            },
        )

        # Alice's Hospital Admission & Claim Episode
        admission, adm_created = Admission.objects.get_or_create(
            patient=alice,
            doctor=vdoc,
            diagnosis="Acute Appendicitis & Peritoneal Inflammation",
            defaults={"status": "ADMITTED"},
        )

        bill, _ = Bill.objects.get_or_create(
            admission=admission,
            defaults={"status": "FINALIZED"},
        )

        if not bill.items.exists():
            BillItem.objects.create(
                bill=bill,
                description="Semi-Private Room (3 Days)",
                category="ROOM",
                amount=Decimal("9000.00"),
                is_covered=True,
            )
            BillItem.objects.create(
                bill=bill,
                description="Laparoscopic Appendectomy Procedure",
                category="PROCEDURE",
                amount=Decimal("45000.00"),
                is_covered=True,
            )
            BillItem.objects.create(
                bill=bill,
                description="Post-Op Antibiotics & IV Fluids",
                category="PHARMACY",
                amount=Decimal("6500.00"),
                is_covered=True,
            )
            BillItem.objects.create(
                bill=bill,
                description="Admission Administrative Kit & PPE",
                category="NON_PAYABLE",
                amount=Decimal("2500.00"),
                is_covered=False,
            )
            bill.recalculate_totals()

        # Submit Pre-Auth Claim
        claim, _ = Claim.objects.get_or_create(
            bill=bill,
            defaults={
                "insurance_company": star_company,
                "policy": alice_policy,
                "claimed_amount": bill.total_amount,
                "status": "SUBMITTED",
                "claim_reference_number": "CLM-STAR-2026-9041",
            },
        )

        # Seed initial ScanAlert for demo
        if not alice.scan_alerts.exists():
            ScanAlert.objects.create(
                patient=alice,
                ip_address="192.168.1.45",
                recipient_name="Bob Johnson",
                recipient_phone="+1-555-0102",
                alert_message="EMERGENCY ALERT: Your HealthTag emergency card was scanned from IP 192.168.1.45.",
                is_delivered=True,
            )

        self.stdout.write(f"  [OK] Patient Alice (Tag Token: {alice.tag_token}) & Admission Claim seeded.")

        # ── 7. Patient Bob Smith (Isolation Test) ─────────────────────────────
        bob_user = self._create_user(
            username="patient_bob",
            password="Patient123!",
            first_name="Bob",
            last_name="Smith",
            email="bob@example.com",
        )
        bob, _ = Patient.objects.get_or_create(
            user=bob_user,
            defaults={
                "dob": "1985-11-23",
                "gender": "Male",
                "blood_group": "O-",
                "phone": "+1-555-0201",
                "address": "1 Infinite Loop",
                "city": "Cupertino",
                "tag_linked_at": timezone.now(),
            },
        )
        self.stdout.write(f"  [OK] Patient Bob (Tag Token: {bob.tag_token}) seeded.")

        # ── 8. Patient Ramesh Kumar ───────────────────────────────────────────
        ramesh_user = self._create_user(
            username="patient_ramesh",
            password="Patient123!",
            first_name="Ramesh",
            last_name="Kumar",
            email="ramesh@example.com",
        )
        ramesh, _ = Patient.objects.get_or_create(
            user=ramesh_user,
            defaults={
                "tag_token": "k9XmP2vQ8nL4wR7tY1zA3c",
                "dob": "1988-04-12",
                "gender": "Male",
                "blood_group": "B+",
                "phone": "+91-98765-43210",
                "address": "42 MG Road, Indiranagar",
                "city": "Bengaluru",
                "abha_id": "91-0000-0000-0002",
                "emergency_name_1": "Priya Kumar",
                "emergency_relation_1": "Spouse",
                "emergency_phone_1": "+91 7022073579",
                "emergency_name_2": "Anand Kumar",
                "emergency_relation_2": "Brother",
                "emergency_phone_2": "+91-98765-43212",
                "identification_marks": "Mole below right eye, 2-inch surgical scar on left forearm",
                "appearance_notes": "Height 5'9\", medium athletic build, dark hair, spectacles",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        if ramesh.tag_token == "ramesh-token-424dna":
            ramesh.tag_token = "k9XmP2vQ8nL4wR7tY1zA3c"
            ramesh.save(update_fields=["tag_token"])
        self._attach_photo(ramesh, "Ramesh.jpg")

        if not ramesh.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=ramesh, name="Priya Kumar", phone="+91 7022073579", relation="Spouse")
            EmergencyContact.objects.create(patient=ramesh, name="Anand Kumar", phone="+91-98765-43212", relation="Brother")

        if not ramesh.medical_records.exists():
            MedicalRecord.objects.create(
                patient=ramesh,
                conditions="Hypertension",
                allergies="Penicillin",
                medications="Amlodipine 5mg once daily",
                past_surgeries="Appendectomy (2018)",
                notes="Blood pressure well controlled on Amlodipine. Avoid beta-lactam antibiotics.",
            )
        self.stdout.write(f"  [OK] Patient Ramesh Kumar (Tag Token: {ramesh.tag_token}) seeded with photo.")

        # ── 9. Patient Suresh Rao ─────────────────────────────────────────────
        suresh_user = self._create_user(
            username="patient_suresh",
            password="Patient123!",
            first_name="Suresh",
            last_name="Rao",
            email="suresh@example.com",
        )
        suresh, _ = Patient.objects.get_or_create(
            user=suresh_user,
            defaults={
                "tag_token": "m4NpT7xK2wV9qL6rY8zB5d",
                "dob": "1992-08-20",
                "gender": "Male",
                "blood_group": "O+",
                "phone": "+91-98123-45678",
                "address": "15 Shivaji Nagar, Pune",
                "city": "Pune",
                "abha_id": "91-0000-0000-0003",
                "emergency_name_1": "Sunita Rao",
                "emergency_relation_1": "Mother",
                "emergency_phone_1": "+91-98123-45679",
                "emergency_name_2": "",
                "emergency_relation_2": "",
                "emergency_phone_2": "",
                "identification_marks": "Tribal eagle tattoo on right shoulder",
                "appearance_notes": "Height 6'0\", lean build, wavy black hair, no glasses",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        if suresh.tag_token == "suresh-token-424dna":
            suresh.tag_token = "m4NpT7xK2wV9qL6rY8zB5d"
            suresh.save(update_fields=["tag_token"])
        self._attach_photo(suresh, "Suresh.jpg")

        if not suresh.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=suresh, name="Sunita Rao", phone="+91-98123-45679", relation="Mother")

        if not suresh.medical_records.exists():
            MedicalRecord.objects.create(
                patient=suresh,
                conditions="Asthma",
                allergies="Aspirin, NSAIDs",
                medications="Salbutamol inhaler 100mcg PRN",
                past_surgeries="None",
                notes="Mild asthma triggered by dust and cold. Carries rescue inhaler.",
            )
        self.stdout.write(f"  [OK] Patient Suresh Rao (Tag Token: {suresh.tag_token}) seeded with photo.")

        # ── 10. Patient Yashwanth Reddy ────────────────────────────────────────
        yashwanth_user = self._create_user(
            username="patient_yashwanth",
            password="Patient123!",
            first_name="Yashwanth",
            last_name="Reddy",
            email="yashwanth@example.com",
        )
        yashwanth, _ = Patient.objects.get_or_create(
            user=yashwanth_user,
            defaults={
                "tag_token": "p7QrW3nJ9vM2xK5tZ8aC6f",
                "dob": "1995-12-05",
                "gender": "Male",
                "blood_group": "AB+",
                "phone": "+91-99887-65432",
                "address": "88 Jubilee Hills, Road No 36",
                "city": "Hyderabad",
                "abha_id": "91-0000-0000-0004",
                "emergency_name_1": "Lakshmi Reddy",
                "emergency_relation_1": "Spouse",
                "emergency_phone_1": "+91-99887-65433",
                "emergency_name_2": "Vikram Reddy",
                "emergency_relation_2": "Father",
                "emergency_phone_2": "+91-99887-65434",
                "identification_marks": "Birthmark on left side of neck, faint scar over right eyebrow",
                "appearance_notes": "Height 5'11\", stout build, thick black beard, short hair",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        if yashwanth.tag_token == "yashwanth-token-424dna":
            yashwanth.tag_token = "p7QrW3nJ9vM2xK5tZ8aC6f"
            yashwanth.save(update_fields=["tag_token"])
        self._attach_photo(yashwanth, "Yashwanth.jpg")

        if not yashwanth.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=yashwanth, name="Lakshmi Reddy", phone="+91-99887-65433", relation="Spouse")
            EmergencyContact.objects.create(patient=yashwanth, name="Vikram Reddy", phone="+91-99887-65434", relation="Father")

        if not yashwanth.medical_records.exists():
            MedicalRecord.objects.create(
                patient=yashwanth,
                conditions="Type 1 Diabetes Mellitus",
                allergies="Sulfa drugs, Bactrim",
                medications="Insulin Glargine 20u nightly, Insulin Lispro with meals",
                past_surgeries="Right knee ACL reconstruction (2021)",
                notes="CGM sensor on left arm. In case of hypoglycemia, administer oral glucose or IV D50.",
            )
        self.stdout.write(f"  [OK] Patient Yashwanth Reddy (Tag Token: {yashwanth.tag_token}) seeded with photo.")

        # ── 11. Patient Bhagyamma ──────────────────────────────────────────────
        bhagyamma_user = self._create_user(
            username="patient_bhagyamma",
            password="Patient123!",
            first_name="Bhagyamma",
            last_name="Devi",
            email="bhagyamma@example.com",
        )
        bhagyamma, _ = Patient.objects.get_or_create(
            user=bhagyamma_user,
            defaults={
                "tag_token": "bH8yM4kQ2vR9nL6xW1zP7c",
                "dob": "1964-06-15",
                "gender": "Female",
                "blood_group": "A+",
                "phone": "+91-94481-22334",
                "address": "19 Basavanagudi Bull Temple Road",
                "city": "Bengaluru",
                "abha_id": "91-0000-0000-0005",
                "emergency_name_1": "Naveen Kumar",
                "emergency_relation_1": "Son",
                "emergency_phone_1": "+91-94481-22335",
                "emergency_name_2": "Latha Devi",
                "emergency_relation_2": "Daughter",
                "emergency_phone_2": "+91-94481-22336",
                "identification_marks": "Surgical scar on left knee, small mole on chin",
                "appearance_notes": "Height 5'2\", medium build, greying hair tied in bun, wears reading glasses",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        self._attach_photo(bhagyamma, "Bhagyamma.webp")

        if not bhagyamma.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=bhagyamma, name="Naveen Kumar", phone="+91-94481-22335", relation="Son")
            EmergencyContact.objects.create(patient=bhagyamma, name="Latha Devi", phone="+91-94481-22336", relation="Daughter")

        if not bhagyamma.medical_records.exists():
            MedicalRecord.objects.create(
                patient=bhagyamma,
                conditions="Type 2 Diabetes Mellitus, Osteoarthritis",
                allergies="Sulfonamides, Codeine",
                medications="Metformin 500mg BD, Glimepiride 1mg OD, Calcium + Vitamin D3",
                past_surgeries="Total Knee Replacement Left (2022)",
                notes="Check capillary blood glucose on arrival. Avoid opioid analgesics containing codeine.",
            )
        self.stdout.write(f"  [OK] Patient Bhagyamma (Tag Token: {bhagyamma.tag_token}) seeded with photo.")

        # ── 12. Patient Prabhakar ──────────────────────────────────────────────
        prabhakar_user = self._create_user(
            username="patient_prabhakar",
            password="Patient123!",
            first_name="Prabhakar",
            last_name="Murthy",
            email="prabhakar@example.com",
        )
        prabhakar, _ = Patient.objects.get_or_create(
            user=prabhakar_user,
            defaults={
                "tag_token": "pR5bK9mV3nQ8xL2tY6wZ4d",
                "dob": "1971-09-22",
                "gender": "Male",
                "blood_group": "O-",
                "phone": "+91-98452-11223",
                "address": "71 Malleswaram 8th Cross",
                "city": "Bengaluru",
                "abha_id": "91-0000-0000-0006",
                "emergency_name_1": "Kavitha Murthy",
                "emergency_relation_1": "Spouse",
                "emergency_phone_1": "+91-98452-11224",
                "emergency_name_2": "Raghav Murthy",
                "emergency_relation_2": "Son",
                "emergency_phone_2": "+91-98452-11225",
                "identification_marks": "Median sternotomy scar (CABG), pacemaker pocket left chest",
                "appearance_notes": "Height 5'8\", salt-and-pepper hair and moustache, wears silver wristwatch",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        self._attach_photo(prabhakar, "Prabhakar.jpg")

        if not prabhakar.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=prabhakar, name="Kavitha Murthy", phone="+91-98452-11224", relation="Spouse")
            EmergencyContact.objects.create(patient=prabhakar, name="Raghav Murthy", phone="+91-98452-11225", relation="Son")

        if not prabhakar.medical_records.exists():
            MedicalRecord.objects.create(
                patient=prabhakar,
                conditions="Coronary Artery Disease, Dual-Chamber Pacemaker",
                allergies="Iodinated Contrast Media",
                medications="Clopidogrel 75mg OD, Atorvastatin 40mg HS, Metoprolol Succinate 50mg OD",
                past_surgeries="Coronary Artery Bypass Graft x3 (2019), Pacemaker Implant (2023)",
                notes="MRI CONDITIONAL PACEMAKER IN SITU. On antiplatelet therapy (Clopidogrel); assess bleed risk before invasive procedures.",
            )
        self.stdout.write(f"  [OK] Patient Prabhakar (Tag Token: {prabhakar.tag_token}) seeded with photo.")

        # ── 13. Patient Shankar ────────────────────────────────────────────────
        shankar_user = self._create_user(
            username="patient_shankar",
            password="Patient123!",
            first_name="Shankar",
            last_name="Gowda",
            email="shankar@example.com",
        )
        shankar, _ = Patient.objects.get_or_create(
            user=shankar_user,
            defaults={
                "tag_token": "sH7nK3vP9xM4qR8tL2wB6f",
                "dob": "1983-01-18",
                "gender": "Male",
                "blood_group": "B-",
                "phone": "+91-97400-55667",
                "address": "34 Vijayanagar 2nd Stage",
                "city": "Mysuru",
                "abha_id": "91-0000-0000-0007",
                "emergency_name_1": "Deepa Gowda",
                "emergency_relation_1": "Spouse",
                "emergency_phone_1": "+91-97400-55668",
                "emergency_name_2": "Mahesh Gowda",
                "emergency_relation_2": "Brother",
                "emergency_phone_2": "+91-97400-55669",
                "identification_marks": "2-inch healed scar over right eyebrow, tattoo on right forearm",
                "appearance_notes": "Height 5'10\", athletic build, short black hair, trimmed beard",
                "tag_linked_at": timezone.now(),
                "show_blood_group": True,
                "show_allergies": False,
                "show_conditions": False,
            },
        )
        self._attach_photo(shankar, "Shankar.jpg")

        if not shankar.emergency_contacts.exists():
            EmergencyContact.objects.create(patient=shankar, name="Deepa Gowda", phone="+91-97400-55668", relation="Spouse")
            EmergencyContact.objects.create(patient=shankar, name="Mahesh Gowda", phone="+91-97400-55669", relation="Brother")

        if not shankar.medical_records.exists():
            MedicalRecord.objects.create(
                patient=shankar,
                conditions="Epilepsy (Generalized Tonic-Clonic), Mild Asthma",
                allergies="Carbamazepine (Severe Rash), Penicillin",
                medications="Levetiracetam 500mg BD, Budesonide Inhaler PRN",
                past_surgeries="Right Clavicle Fracture ORIF (2020)",
                notes="Seizure precautions on admission. Verify Levetiracetam adherence; strictly avoid Carbamazepine and beta-lactams.",
            )
        self.stdout.write(f"  [OK] Patient Shankar (Tag Token: {shankar.tag_token}) seeded with photo.")

        for verified_pat in (alice, ramesh, suresh, yashwanth, bhagyamma, prabhakar, shankar):
            self._attach_blood_group_proof(verified_pat)

        # ── Summary Credentials Table ─────────────────────────────────────────
        self.stdout.write("\n" + "=" * 70)
        self.stdout.write("  DATABASE SEED COMPLETE - DEMO ACCOUNT CREDENTIALS")
        self.stdout.write("=" * 70)
        self.stdout.write("  ROLE             USERNAME             PASSWORD         EXTRA / CONTEXT")
        self.stdout.write("  Admin            admin                Admin123!        Django Superuser")
        self.stdout.write("  Doctor (Valid)   doctor_verified      Doctor123!       MD-123456 (Verified)")
        self.stdout.write("  Doctor (Pending) doctor_pending       Doctor123!       MD-654321 (Unverified)")
        self.stdout.write("  Receptionist     receptionist_riya    Reception123!    Hospital Intake Desk")
        self.stdout.write("  Claims Officer   officer_karan        Claims123!       Star Health Adjudicator")
        self.stdout.write("  Insurer Reviewer insurer_demo         InsurerDemo123!  Simulated Insurer Portal")
        self.stdout.write("  Patient (Alice)  patient_alice        Patient123!      Tag Token: " + alice.tag_token)
        self.stdout.write("  Patient (Bob)    patient_bob          Patient123!      Tag Token: " + bob.tag_token)
        self.stdout.write("  Patient (Ramesh) patient_ramesh       Patient123!      Tag Token: " + ramesh.tag_token)
        self.stdout.write("  Patient (Suresh) patient_suresh       Patient123!      Tag Token: " + suresh.tag_token)
        self.stdout.write("  Patient (Yashw.) patient_yashwanth    Patient123!      Tag Token: " + yashwanth.tag_token)
        self.stdout.write("  Patient (Bhagy.) patient_bhagyamma    Patient123!      Tag Token: " + bhagyamma.tag_token)
        self.stdout.write("  Patient (Prabh.) patient_prabhakar    Patient123!      Tag Token: " + prabhakar.tag_token)
        self.stdout.write("  Patient (Shank.) patient_shankar      Patient123!      Tag Token: " + shankar.tag_token)
        self.stdout.write("-" * 70)
        self.stdout.write(f"  Demo HealthTag #1: http://localhost:5173/t/{alice.tag_token}")
        self.stdout.write(f"  Demo HealthTag #2: http://localhost:5173/t/{ramesh.tag_token}")
        self.stdout.write(f"  Demo HealthTag #3: http://localhost:5173/t/{suresh.tag_token}")
        self.stdout.write(f"  Demo HealthTag #4: http://localhost:5173/t/{yashwanth.tag_token}")
        self.stdout.write(f"  Demo HealthTag #5: http://localhost:5173/t/{bhagyamma.tag_token}")
        self.stdout.write(f"  Demo HealthTag #6: http://localhost:5173/t/{prabhakar.tag_token}")
        self.stdout.write(f"  Demo HealthTag #7: http://localhost:5173/t/{shankar.tag_token}")
        self.stdout.write("=" * 70 + "\n")

    def _attach_photo(self, patient, photo_filename):
        import os, shutil
        from django.conf import settings
        possible_sources = [
            os.path.join(settings.BASE_DIR, "media", "photos", photo_filename),
            os.path.join(settings.BASE_DIR.parent, "media", "photos", photo_filename),
            os.path.join("d:\\medical", "media", "photos", photo_filename),
            os.path.join(settings.MEDIA_ROOT, "photos", photo_filename),
        ]
        dest_dir = os.path.join(settings.MEDIA_ROOT, "photos")
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, photo_filename)

        for src in possible_sources:
            if os.path.exists(src):
                try:
                    if os.path.abspath(src) != os.path.abspath(dest_path):
                        shutil.copyfile(src, dest_path)
                    patient.photo = f"photos/{photo_filename}"
                    patient.save(update_fields=["photo"])
                    return True
                except Exception as e:
                    self.stdout.write(f"  [WARN] Could not copy photo {photo_filename}: {e}")
        return False

    def _attach_blood_group_proof(self, patient):
        from django.core.files.base import ContentFile
        if not patient.blood_group or patient.blood_group == "UNKNOWN":
            return False
        if not patient.blood_group_proof:
            report_text = (
                "CENTRAL DIAGNOSTIC LABORATORY - ABO & Rh TYPING REPORT\n"
                f"Patient Name: {patient.full_name}\n"
                f"Blood Group: {patient.blood_group}\n"
                "Status: Confirmed by Forward & Reverse Grouping\n"
            )
            filename = f"{patient.user.username}_blood_group_proof.txt"
            patient.blood_group_proof.save(filename, ContentFile(report_text.encode("utf-8")), save=False)
        patient.blood_group_verified = True
        patient.blood_group_verification_status = "document-verified"
        patient.blood_group_verified_at = patient.blood_group_verified_at or timezone.now()
        patient.blood_group_proof_detected = patient.blood_group
        patient.blood_group_proof_note = (
            f"Verified: Proof report confirms {patient.blood_group}, matching your selected blood group."
        )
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
        return True

    def _create_user(
        self,
        username,
        password,
        first_name="",
        last_name="",
        email="",
        is_staff=False,
        is_superuser=False,
    ) -> User:
        if User.objects.filter(username=username).exists():
            return User.objects.get(username=username)
        return User.objects.create_user(
            username=username,
            password=password,
            first_name=first_name,
            last_name=last_name,
            email=email,
            is_staff=is_staff,
            is_superuser=is_superuser,
        )

    def _is_dev(self) -> bool:
        from django.conf import settings
        return settings.DEBUG
