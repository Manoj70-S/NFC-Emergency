# 🏥 NFC Medical ID + Hospital Insurance Claims & Adjudication Platform

A production-ready, security-hardened healthcare platform combining **NFC Emergency Medical IDs**, **Hospital Reception Intake**, **Doctor Clinical Charting & Fail-Secure Break-Glass Overrides**, **Insurance Pre-Authorization Adjudication**, and **Patient Financial Settlement Reconciliation**.

---

## 🏗️ System Architecture & Workflow

```mermaid
flowchart TD
    subgraph EmergencyScene["1. Emergency Scene & Public Access"]
        NFC["NFC Tag Tap"] --> PublicCard["/t/<tag_token> (Public Card)"]
        PublicCard --> MaskedData["Masked Demographics & Blood Group"]
        PublicCard --> ScanAlert["ScanAlert Dispatched to Relatives"]
    end

    subgraph ERHospital["2. Hospital Emergency Department"]
        DocLogin["Verified Doctor JWT Login"] --> DocChart["/records/<tag_token>/"]
        DocChart --> AuditLog["Immutable AccessLog (Pre-Commit)"]
        DocChart --> BreakGlass["Break-Glass Emergency Override"]
        DocChart --> AIConsult["AI Clinical Triage & Contraindications"]
    end

    subgraph Reception["3. Hospital Reception Intake"]
        Desk["Receptionist Desk"] --> Lookup["NFC Tag / Token Lookup"]
        Lookup --> Admission["Create Admission Episode"]
        Admission --> Ledger["Itemized Charges (Room, Surgery, Pharmacy, Non-Payable)"]
        Ledger --> PreAuth["Submit Pre-Auth Claim (CLM-...)"]
    end

    subgraph Adjudication["4. Insurance Claims Desk"]
        Officer["Claims Officer Portal"] --> CarrierIsolation["Multi-Tenant Carrier Filter"]
        CarrierIsolation --> PayoutEngine["Sub-Limit Deduction & Co-Pay Engine"]
        PayoutEngine --> Adjudicate["Approve / Settle / Reject Claim"]
    end

    subgraph PatientReconciliation["5. Patient Settlement"]
        PatientPortal["Patient Dashboard"] --> PolicyView["Policy & Active Insurance Details"]
        PatientPortal --> LedgerBreakdown["Hospital Bill & Insurer Settlement"]
        PatientPortal --> Balance["Settle Out-of-Pocket Balance"]
    end

    ScanAlert -.-> PatientPortal
    Adjudicate --> LedgerBreakdown
```

---

## 🛡️ Core Security Architecture & Guarantees

1. **Fail-Secure Audit Ledger:**
   Clinical medical records are serialized only **after** an immutable `AccessLog` entry is written to disk. If the audit database write fails, the entire request aborts with HTTP 500, preventing silent data leakage.
2. **Break-Glass Emergency Override:**
   During trauma resuscitation or hardware token failure, authenticated doctors can invoke `/api/records/<tag_token>/break-glass/` by submitting a mandatory clinical justification ($\ge 10$ characters). The override is permanently recorded in the hospital compliance ledger and flagged for audit.
3. **Multi-Tenant Role-Based Access Control (RBAC):**
   - **Doctors:** Access clinical records, write visit logs, verify patient identity.
   - **Receptionists:** Look up patients, admit episodes, enter itemized charges, submit pre-auths. Strictly blocked from clinical diagnoses.
   - **Claims Officers:** Adjudicate claims strictly for their assigned insurance carrier (`company_id`). Strictly blocked from full medical histories.
   - **Patients:** View their own profile, emergency contacts, admissions, itemized bills, and scan alerts.
4. **Strict Financial Invariant:**
   $$\text{Gross Total} = \text{Insurer Settlement} + \text{Patient Balance}$$
   All financial operations utilize Python `Decimal` quantized to 2 decimal places (`.quantize(Decimal("0.01"))`) to prevent IEEE-754 floating point rounding drift.
5. **Data Minimization & Patient Field Masking:**
   Patients have granular control over public emergency card visibility (`show_phone`, `show_blood_group`, `show_city`, `show_allergies_summary`). Non-displayed fields are masked on the server.

---

## 👥 Demo Account Credentials

| Role | Username | Password | Purpose / Context |
| :--- | :--- | :--- | :--- |
| **System Admin** | `admin` | `Admin123!` | Django Superuser / Admin Console |
| **Verified Doctor** | `doctor_verified` | `Doctor123!` | MD-123456 (Verified ER Physician) |
| **Pending Doctor** | `doctor_pending` | `Doctor123!` | MD-654321 (Unverified Doctor) |
| **Hospital Receptionist** | `receptionist_riya` | `Reception123!` | Hospital Intake & Ledger Desk |
| **Claims Officer** | `officer_karan` | `Claims123!` | Star Health & Allied Insurance Payer |
| **Patient (Alice)** | `patient_alice` | `Patient123!` | Policyholder & In-Patient Episode |
| **Patient (Bob)** | `patient_bob` | `Patient123!` | Secondary Patient (Isolation Tests) |

- **Production Frontend (Vercel):** `https://medical-two-theta.vercel.app`
- **Production Backend API (Render):** `https://nfc-medical-backend.onrender.com/api/`
- **Alice's NFC Emergency Card (Production):** `https://medical-two-theta.vercel.app/t/anWsFn0II6K6Xrnpko6baw`
- **Bob's NFC Emergency Card (Production):** `https://medical-two-theta.vercel.app/t/cxg_fo81_IVp7op9vhL1wQ`

---

## 🚀 Local Quickstart Guide

### 1. Prerequisites
- Python 3.11+
- Node.js 18+ & npm

### 2. Backend Setup
```powershell
cd d:\medical\backend

# 1. Activate virtual environment
venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Seed development fixtures covering all phases
python manage.py seed_dev_data --force

# 5. Run automated test suite (66 security tests)
python manage.py test api

# 6. Start Django backend server (port 8000)
python manage.py runserver
```

### 3. Frontend Setup
```powershell
cd d:\medical\frontend

# 1. Install frontend dependencies
npm install

# 2. Run Vite build verification
npm run build

# 3. Start development server (port 5173)
npm run dev
```

---

## ⚡ 3-Minute Demo Script

| Timestamp | Screen / Persona | Action & Talking Points |
| :---: | :--- | :--- |
| **0:00 – 0:35** | **Emergency Scene**<br>`/t/anWsFn0II6K6Xrnpko6baw` | 1. Tap or navigate to Alice's public emergency card.<br>2. Show how first responders see immediate vitals (Blood Group: A+, Emergency Call button) while address & clinical records remain hidden.<br>3. Copy the live emergency URL or view the NFC chip token badge.<br>4. Note that an emergency `ScanAlert` has been dispatched to her husband. |
| **0:35 – 1:15** | **ER Doctor Login & Break-Glass**<br>`/t/<token>` & `/records/<token>` | 1. Log in as `doctor_verified` / `Doctor123!`.<br>2. Full clinical chart unlocks; audit badge appears.<br>3. Click **AI Clinical Assistant** to display automated contraindication warnings (*Penicillin allergy, Type-2 Diabetes intake protocol*).<br>4. Demonstrate the **Break-Glass Emergency Override** modal: submit clinical trauma reason and show immutable compliance audit logging. |
| **1:15 – 1:55** | **Hospital Reception Desk**<br>`/receptionist` | 1. Log in as `receptionist_riya` / `Reception123!`.<br>2. Search Alice's tag token or name.<br>3. View her admission episode (`Acute Appendicitis`).<br>4. Review itemized billing ledger: Room charges, Surgery, Pharmacy, and Non-Payable PPE.<br>5. Show pre-auth claim submission (`CLM-STAR-2026-9041`). |
| **1:55 – 2:35** | **Insurance Adjudication Desk**<br>`/claims` | 1. Log in as `officer_karan` / `Claims123!` (Star Health).<br>2. Note carrier tenant isolation: only Star Health claims are accessible.<br>3. Click Alice's claim: observe real-time calculation breakdown.<br>4. Room excess capped at ₹3,000 sublimit; 10% co-pay applied; non-payable excluded.<br>5. Click **Adjudicate Claim** &rarr; **Approve & Settle**. |
| **2:35 – 3:00** | **Patient Settlement Portal**<br>`/patient` | 1. Log in as `patient_alice` / `Patient123!`.<br>2. Open **In-Patient Hospital Admissions & Insurance Claims**.<br>3. Review financial breakdown: Gross Total = Insurer Settlement + Patient Balance.<br>4. Click **Simulate Patient Balance Payment** &rarr; bill status transitions to `PAID`.<br>5. Show **Public Card Privacy Controls** and **Emergency NFC Scan Alerts Log**. |

---

## 📡 API Reference Overview

### Public & Emergency Endpoints
- `GET /api/public/<tag_token>/`: Public emergency card (rate-limited to 20/min). Dispatches `ScanAlert`.

### Doctor & Clinical Endpoints
- `GET /api/records/<tag_token>/`: Full clinical chart (requires verified doctor & registered device).
- `POST /api/records/<tag_token>/break-glass/`: Emergency clinical override (requires doctor login + reason).
- `GET /api/records/<tag_token>/ai-summary/`: AI triage risk assessment & contraindications.
- `POST /api/records/<tag_token>/confirm-identity/`: Doctor visual identity confirmation.

### Hospital Reception Endpoints
- `GET /api/receptionist/patients/?q=<query>`: Fast search by name, token, or phone.
- `POST /api/receptionist/admissions/`: Create in-patient episode.
- `POST /api/receptionist/bills/<bill_id>/items/`: Add itemized charges.
- `POST /api/receptionist/bills/<bill_id>/finalize/`: Lock billing ledger.
- `POST /api/receptionist/admissions/<adm_id>/pre-auth/`: Dispatch claim to insurer.

### Insurance Claims Endpoints
- `GET /api/claims/`: Carrier-filtered claims queue.
- `GET /api/claims/<id>/`: Itemized claims review.
- `POST /api/claims/<id>/calculate/`: Preview sub-limit deductions and co-pay calculation.
- `POST /api/claims/<id>/adjudicate/`: Adjudicate claim (`APPROVE`, `SETTLE`, `REJECT`).

### Patient Self-Management Endpoints
- `GET /api/patient/profile/` & `PATCH /api/patient/profile/`: Profile & field visibility toggles.
- `POST /api/patient/regen-token/`: Cryptographically regenerate NFC tag token.
- `POST /api/patient/report-lost/`: Deactivate lost tag immediately.
- `GET /api/patient/scan-alerts/`: Audit log of NFC scans.
- `GET /api/patient/admissions/`: View in-patient episodes and insurance breakdowns.
- `POST /api/patient/bills/<id>/pay/`: Simulate settlement of remaining balance.

---

## 🌐 Production Deployment Architecture

```text
       [ Clients / Browsers / NFC Taps ]
                     │
                     ▼
           [ Cloudflare CDN / WAF ]
           ├─ Enforces HTTPS & HSTS
           ├─ Blocks DDoS & Malicious Bots
           │
           ├──► [ Frontend: Vercel ]
           │    React 18 + Vite SPA
           │    Client routes: /t/:token, /doctor, /receptionist, /claims, /patient
           │
           └──► [ Backend: Render / DigitalOcean ]
                Django 5.0 + Gunicorn (4 Workers) + WhiteNoise
                PostgreSQL (Managed RDS / Neon)
                Redis (Distributed Throttling & Session Cache)
```

### Environment Variables (.env)
```env
DEBUG=False
SECRET_KEY=generate-strong-64-char-random-key-here
ALLOWED_HOSTS=api.nfcmedical.yourdomain.com
DATABASE_URL=postgresql://user:password@host:5432/medical_db
FRONTEND_URL=https://nfcmedical.yourdomain.com
CORS_ALLOWED_ORIGINS=https://nfcmedical.yourdomain.com
```

---

## 🧪 Security Test Suite

The automated test suite runs **66 comprehensive test cases** in **0.54s**:
```bash
python manage.py test api
```
- **Authentication & Tokens:** Token rotation, blacklist on logout, device registration.
- **Role Isolation:** Multi-tenant insurer barriers, doctor vs. receptionist privilege separation.
- **Fail-Secure Break-Glass:** Minimum length validation and immutable audit commit.
- **Financial Invariants:** Sub-limit deduction formula and co-pay reconciliation.
- **Data Privacy:** Field masking and emergency alert logging.

---

## 🛡️ Doctor Face Biometric Authentication (ArcFace + PAD + AES-256-GCM)

Implemented inside the existing Django 5 + DRF + React + design-token CSS stack (preserving all patient, receptionist, claims, and NFC workflows):

- **Biometric Pipeline (`api/biometric_service.py`)**:
  - **OpenCV Face Detection & Quality Gates**: Single-face enforcement (`multiple_faces_detected` rejected), clipped/incomplete capture rejection, Laplacian blur filter, luminance/exposure range check.
  - **512-d ArcFace Recognition**: L2-normalized multi-frame centroid at enrollment and strict 1:1 cosine similarity matching against the claimed doctor's registered template (`FACE_ARC_SIMILARITY_THRESHOLD`, default `0.38`).
  - **Hybrid Active + Passive Liveness & PAD (ISO/IEC 30107-3 referenced)**:
    - Deep learning MiniFASNet ensemble (`2.7_80x80_MiniFASNetV2.h5` + `4_0_0_80x80_MiniFASNetV1SE.h5`).
    - Passive cues: optical frame motion diff, byte-hash duplicate/replay guard, YCrCb skin chrominance check, specular glare detection, virtual camera label heuristic.
    - Active randomized challenge (`doctor_face_challenges`): server-issued single-use SHA-256-hashed nonce (`blink`, `turn_left`, `turn_right`) verified with MediaPipe `FaceLandmarker` (eye blendshapes/EAR, head yaw, and 3D nose-cheek parallax).
- **PAD Limitations**: MiniFASNet + MediaPipe 3D parallax + passive reflection/chrominance checks mitigate printed photos, static screen photos, naive replays, and basic user-space virtual cameras, but **cannot guarantee complete immunity** against high-end real-time generative deepfakes, hyper-realistic 3D silicone masks, or kernel-level virtual camera spoofing.
- **Cryptography & Database Protection (`api/biometric_crypto.py`, `api/models.py`)**:
  - **AES-256-GCM** encryption at rest in `doctor_biometric_profiles` using env-managed versioned keys (`BIOMETRIC_AES_KEY`, `BIOMETRIC_KEY_VERSION`) and AAD binding to `(doctor_id, key_version, model_name)`.
  - Append-only SHA-256 hash-chained `doctor_face_verification_logs` + conditional PostgreSQL RLS & mutation-blocking triggers (`migrations/0021_doctor_face_auth_v2.py`).
  - No embeddings, raw photos, or similarity scores are logged or returned in API responses or JWT payloads.
- **Endpoints**:
  - `POST /api/doctor/login/` (Step 1 password + single-use challenge)
  - `GET/POST /api/doctor/face/liveness`
  - `POST /api/doctor/face/enroll` & `POST /api/doctor/face/re-enroll`
  - `POST /api/doctor/face/verify`
  - `GET /api/doctor/face/status`
  - `DELETE /api/doctor/face/template` & `POST /api/doctor/face/consent`
  - `POST /api/doctor/face-reset/<doctor_id>/` (admin audited unlock/re-enroll/revoke)
- **Additional Environment Variables (`backend/.env.example`)**:
  `BIOMETRIC_KEY_VERSION`, `BIOMETRIC_AES_KEY`, `FACE_RECOGNITION_BACKEND`, `FACE_ARC_SIMILARITY_THRESHOLD`, `FACE_PAD_MIN_SCORE`, `FACE_CHALLENGE_TTL_SECONDS`, `FACE_MAX_ATTEMPTS`, `ENABLE_MEDIAPIPE`, `BIOMETRIC_RETENTION_DAYS`.
- **Retention Cleanup Command**:
  `python manage.py cleanup_expired_biometrics`
