"""
Doctor verification checks, automatic draft bill creation, and replaceable mock insurer adapter.
All PHI stays out of logs; verification uses wording 'verified against record' or 'needs review'.
"""

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    Bill,
    BillItem,
    ClinicalVisit,
    PatientDocument,
    VerificationCheck,
)


class MockInsurerAdapter:
    """
    Clearly marked stub insurer adapter.
    Creates/queues a ClaimReview in the simulated insurer queue and waits for a
    human insurer reviewer decision (never auto-accepts or auto-rejects).
    Replace with a real insurance carrier HTTP client later.
    """

    ALLOWED_PAYLOAD_KEYS = {"patient_identifier", "bill", "diagnosis", "treatment"}

    def submit_claim(self, claim_payload: Dict[str, Any]) -> Dict[str, Any]:
        extra = set(claim_payload.keys()) - self.ALLOWED_PAYLOAD_KEYS
        if extra:
            raise ValueError(f"Claim payload contains disallowed fields: {sorted(extra)}")

        ref = f"MOCK-INS-{uuid.uuid4().hex[:8].upper()}"
        return {
            "status": "sent",
            "review_status": "received",
            "adapter": "MockInsurerAdapter",
            "reference_id": ref,
            "received_fields": sorted(claim_payload.keys()),
        }

    def adjudicate_claim(self, claim_payload: Dict[str, Any], simulate_outcome: str | None = None) -> Dict[str, Any]:
        """
        Backward-compatible adapter entrypoint: queues the claim for simulated
        human review rather than returning an automatic accepted/rejected decision.
        """
        return self.submit_claim(claim_payload)


def _latest_verified_doc_blood_group(patient) -> Optional[str]:
    docs = PatientDocument.objects.filter(
        patient=patient,
        verification_status="document-verified",
    ).order_by("-verified_at", "-uploaded_at")
    for doc in docs:
        ext = doc.extraction_json or {}
        if isinstance(ext, dict) and ext.get("blood_group"):
            return str(ext["blood_group"]).strip().upper()
    if patient.blood_group_verified and patient.blood_group_proof_detected:
        return str(patient.blood_group_proof_detected).strip().upper()
    return None


def evaluate_visit_verification(
    visit: ClinicalVisit,
    identity_confirmed: bool,
    checked_by=None,
) -> VerificationCheck:
    """
    Compare patient record against verified evidence & physical identity check.
    Configurable via settings.PATIENT_VERIFICATION_FIELDS (default: blood_group, identity).
    Outcomes:
      - 'verified' ('verified against record'): all checks match -> bill creation allowed.
      - 'needs review': mismatch or missing evidence -> bill creation BLOCKED + admin flagged.
    Never overwrites saved patient data.
    """
    patient = visit.patient
    fields = [
        f.strip().lower()
        for f in getattr(settings, "PATIENT_VERIFICATION_FIELDS", ["blood_group", "identity"])
        if f and f.strip()
    ]
    comparisons: List[Dict[str, Any]] = []

    for field_name in fields:
        if field_name == "blood_group":
            rec_bg = (patient.blood_group or "").strip().upper() or "UNKNOWN"
            doc_bg = _latest_verified_doc_blood_group(patient)
            detected_raw = (patient.blood_group_proof_detected or "").strip().upper()
            evidence_bg = doc_bg or (detected_raw if patient.blood_group_verification_status == "needs review" else None)

            if patient.blood_group_verification_status == "needs review" and evidence_bg and evidence_bg != rec_bg:
                match = False
                reason = "Mismatch between saved record blood group and proof evidence."
            elif evidence_bg and rec_bg != "UNKNOWN" and evidence_bg != rec_bg:
                match = False
                reason = "Mismatch between saved record blood group and document-verified blood group."
            elif rec_bg == "UNKNOWN" or not evidence_bg:
                match = False
                reason = "Missing document-verified blood group evidence."
            else:
                match = True
                reason = "Blood group verified against record."

            comparisons.append(
                {
                    "field": "blood_group",
                    "record_value": rec_bg,
                    "evidence_value": evidence_bg or "missing",
                    "match": match,
                    "reason": reason,
                }
            )
        elif field_name == "identity":
            has_name = bool((patient.full_name or "").strip())
            confirmed = bool(identity_confirmed) and has_name
            comparisons.append(
                {
                    "field": "identity",
                    "record_value": f"{patient.full_name} (photo: {'on file' if patient.photo else 'none'})",
                    "evidence_value": "confirmed by attending doctor" if confirmed else "unconfirmed",
                    "match": confirmed,
                    "reason": (
                        "Identity verified against record."
                        if confirmed
                        else "Physical identity (name and photo) not confirmed."
                    ),
                }
            )
        else:
            raw_val = getattr(patient, field_name, None)
            present = raw_val is not None and str(raw_val).strip() != ""
            comparisons.append(
                {
                    "field": field_name,
                    "record_value": str(raw_val) if present else "missing",
                    "evidence_value": "present in record" if present else "missing",
                    "match": present,
                    "reason": f"{field_name} {'verified against record.' if present else 'missing from record.'}",
                }
            )

    all_match = all(item["match"] for item in comparisons)
    check_status = VerificationCheck.STATUS_VERIFIED if all_match else VerificationCheck.STATUS_NEEDS_REVIEW
    status_label = "verified against record" if all_match else "needs review"

    check, _ = VerificationCheck.objects.update_or_create(
        visit=visit,
        defaults={
            "checked_by": checked_by or visit.doctor,
            "status": check_status,
            "details_json": {
                "checked_fields": fields,
                "comparisons": comparisons,
                "status_label": status_label,
                "checked_at": timezone.now().isoformat(),
            },
            "identity_confirmed": bool(identity_confirmed),
            "flagged_for_admin": not all_match,
        },
    )
    return check


def create_draft_bill_for_visit(
    visit: ClinicalVisit,
    bill_items: Optional[List[Dict[str, Any]]] = None,
    price_codes: Optional[List[str]] = None,
) -> Bill:
    """
    Create a DRAFT Bill for a verified visit inside an atomic transaction.
    Raises ValidationError if verification check is missing or 'needs review'.
    """
    check = getattr(visit, "verification_check", None)
    if not check or check.status != VerificationCheck.STATUS_VERIFIED:
        raise ValidationError({"detail": "Patient verification check must pass ('verified against record') before bill creation."})

    with transaction.atomic():
        if hasattr(visit, "visit_bill"):
            return visit.visit_bill

        bill = Bill.objects.create(visit=visit, status="DRAFT")
        normalized_items: List[BillItem] = []

        if isinstance(bill_items, list) and bill_items:
            valid_cats = dict(BillItem.CATEGORY_CHOICES).keys()
            for entry in bill_items:
                if not isinstance(entry, dict):
                    continue
                desc = str(entry.get("description") or "").strip()[:255]
                if not desc:
                    continue
                try:
                    amt = Decimal(str(entry.get("amount")))
                except (InvalidOperation, TypeError, ValueError):
                    raise ValidationError({"bill_items": f"Invalid amount for item '{desc}'."})
                if amt <= Decimal("0.00"):
                    raise ValidationError({"bill_items": f"Amount must be positive for item '{desc}'."})
                cat = str(entry.get("category") or "OTHER").upper()
                if cat not in valid_cats:
                    cat = "OTHER"
                normalized_items.append(BillItem(bill=bill, description=desc, category=cat, amount=amt, is_covered=True))

        price_list = getattr(settings, "DOCTOR_BILLING_PRICE_LIST", {})
        if not normalized_items and isinstance(price_codes, list) and price_codes:
            for code in price_codes:
                key = str(code).strip().upper()
                if key in price_list:
                    normalized_items.append(
                        BillItem(
                            bill=bill,
                            description=key.replace("_", " ").title(),
                            category="OTHER",
                            amount=Decimal(str(price_list[key])),
                            is_covered=True,
                        )
                    )

        if not normalized_items:
            default_amt = Decimal(str(price_list.get("CONSULTATION", "500.00")))
            normalized_items.append(
                BillItem(
                    bill=bill,
                    description="Outpatient Clinical Consultation",
                    category="OTHER",
                    amount=default_amt,
                    is_covered=True,
                )
            )

        BillItem.objects.bulk_create(normalized_items)
        bill.recalculate_totals()
        return bill
