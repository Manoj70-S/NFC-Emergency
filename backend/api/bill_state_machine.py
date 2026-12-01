"""
Single-source-of-truth Bill state machine for HealthTag Receptionist & Patient workflow.

Canonical states:
  draft -> verified -> awaiting_patient -> confirmed -> claim_pending -> sent -> accepted | rejected
Side states:
  rejected_by_receptionist, disputed, self_pay, PAID
"""

from rest_framework.exceptions import ValidationError


ALLOWED_BILL_TRANSITIONS = {
    "draft": {"verified", "rejected_by_receptionist", "APPROVED", "REJECTED"},
    "verified": {"awaiting_patient", "rejected_by_receptionist"},
    "awaiting_patient": {"confirmed", "disputed"},
    "disputed": {"verified", "awaiting_patient", "rejected_by_receptionist"},
    "confirmed": {"claim_pending", "self_pay", "awaiting_patient"},
    "claim_pending": {"sent", "awaiting_patient"},
    "sent": {"accepted", "rejected"},
    "accepted": {"PAID"},
    "rejected": {"self_pay", "PAID"},
    "self_pay": {"PAID"},
    "rejected_by_receptionist": set(),
    "APPROVED": {"PAID"},
    "REJECTED": set(),
    "FINALIZED": {"PAID"},
    "PAID": set(),
}


def normalize_bill_status(raw_status: str) -> str:
    """Normalize legacy uppercase DRAFT to canonical 'draft' while preserving others."""
    return "draft" if raw_status == "DRAFT" else raw_status


def transition_bill_status(bill, target_status: str) -> str:
    """Validate and apply a bill state transition, raising ValidationError on illegal moves."""
    current = normalize_bill_status(bill.status)
    allowed = ALLOWED_BILL_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise ValidationError(
            {"detail": f"Illegal bill state transition from '{current}' to '{target_status}'."}
        )
    bill.status = target_status
    return target_status
