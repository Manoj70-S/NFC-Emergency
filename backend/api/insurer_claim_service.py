"""
Simulated Insurer Claim State Machine, Deterministic Checks, and NIM AI Suggestion Service.

Rules enforced here:
- AI is advisory only ("AI suggestion"): it can NEVER set status to 'accepted' or 'rejected'.
- Only sanitized claim payload keys ('patient_identifier', 'bill', 'diagnosis', 'treatment')
  are sent to NVIDIA NIM.
- Never logs patient names, diagnoses, bill details, or raw NIM responses.
"""

import json
import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from urllib import error as urllib_error
from urllib import request as urllib_request

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import AIClaimCheck, AccessLog, ClaimReview
from .nim_service import NIMDocumentService

logger = logging.getLogger("api")

ALLOWED_CLAIM_PAYLOAD_KEYS = {"patient_identifier", "bill", "diagnosis", "treatment"}

ALLOWED_CLAIM_TRANSITIONS = {
    "received": {"ai_checking", "in_manual_review"},
    "ai_checking": {"ai_checked", "ai_unavailable"},
    "ai_checked": {"in_manual_review", "ai_checking"},
    "ai_unavailable": {"in_manual_review", "ai_checking"},
    "in_manual_review": {"accepted", "rejected", "more_info_requested", "ai_checking"},
    "more_info_requested": {"in_manual_review", "ai_checking", "accepted", "rejected"},
    "accepted": set(),
    "rejected": set(),
}


def transition_claim_status(review: ClaimReview, target_status: str) -> str:
    """Validate and apply a ClaimReview state transition."""
    current = review.status
    allowed = ALLOWED_CLAIM_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise ValidationError(
            {"detail": f"Illegal claim review transition from '{current}' to '{target_status}'."}
        )
    review.status = target_status
    return target_status


def sanitize_claim_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Return strictly the allowed claim payload keys, rejecting or stripping anything else."""
    if not isinstance(payload, dict):
        return {}
    bill_data = payload.get("bill") if isinstance(payload.get("bill"), dict) else {}
    items = []
    for it in bill_data.get("items") or []:
        if isinstance(it, dict):
            items.append(
                {
                    "description": str(it.get("description") or ""),
                    "amount": str(it.get("amount") or "0.00"),
                    "origin": str(it.get("origin") or "visit"),
                }
            )
    return {
        "patient_identifier": str(payload.get("patient_identifier") or ""),
        "bill": {
            "id": bill_data.get("id"),
            "total_amount": str(bill_data.get("total_amount") or "0.00"),
            "items": items,
        },
        "diagnosis": str(payload.get("diagnosis") or ""),
        "treatment": str(payload.get("treatment") or ""),
    }


def _to_decimal(val: Any) -> Optional[Decimal]:
    try:
        return Decimal(str(val))
    except (InvalidOperation, TypeError, ValueError):
        return None


def log_insurer_audit(
    patient,
    user,
    purpose: str,
    ip_address: str = "127.0.0.1",
) -> None:
    """Write an audit log entry without PHI (no patient names, diagnoses, or bill details)."""
    if patient is None:
        return
    AccessLog.objects.create(
        patient=patient,
        user=user,
        role="insurer_reviewer",
        purpose=purpose[:255],
        ip_address=ip_address or "127.0.0.1",
    )


def run_deterministic_claim_checks(review: ClaimReview) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Run deterministic, non-AI verification rules against the claim & underlying bill.
    Returns (flags_list, all_passed).
    """
    submission = review.submission
    bill = submission.bill
    payload = sanitize_claim_payload(submission.payload_json or {})
    bill_payload = payload.get("bill") or {}
    items_payload = bill_payload.get("items") or []

    flags: List[Dict[str, Any]] = []

    # Rule 1: Bill total equals sum of items
    declared_total = _to_decimal(bill_payload.get("total_amount"))
    item_sum = Decimal("0.00")
    valid_amounts = True
    for it in items_payload:
        amt = _to_decimal(it.get("amount"))
        if amt is None:
            valid_amounts = False
        else:
            item_sum += amt
    total_ok = valid_amounts and declared_total is not None and declared_total == item_sum and declared_total == bill.total_amount
    flags.append(
        {
            "rule": "total_matches_items",
            "source": "deterministic",
            "passed": total_ok,
            "severity": "ok" if total_ok else "warning",
            "reason": (
                "Bill total matches the sum of line items."
                if total_ok
                else f"Bill total mismatch (declared {declared_total}, sum {item_sum})."
            ),
        }
    )

    # Rule 2: No duplicate line items on the same date
    seen_items = set()
    dup_found = False
    for db_item in bill.items.all():
        dt = getattr(db_item, "added_at", None) or getattr(bill, "created_at", None)
        item_date = dt.date() if dt else timezone.localdate()
        key = (db_item.description.strip().lower(), str(db_item.amount), item_date.isoformat())
        if key in seen_items:
            dup_found = True
            break
        seen_items.add(key)
    flags.append(
        {
            "rule": "no_duplicate_items",
            "source": "deterministic",
            "passed": not dup_found,
            "severity": "ok" if not dup_found else "warning",
            "reason": (
                "No duplicate line items on the same date."
                if not dup_found
                else "Duplicate line item detected on the same date."
            ),
        }
    )

    # Rule 3: Diagnosis and treatment both present
    diag = (payload.get("diagnosis") or "").strip()
    treat = (payload.get("treatment") or "").strip()
    clinical_ok = bool(diag and treat)
    flags.append(
        {
            "rule": "diagnosis_and_treatment_present",
            "source": "deterministic",
            "passed": clinical_ok,
            "severity": "ok" if clinical_ok else "warning",
            "reason": (
                "Diagnosis and treatment are both present."
                if clinical_ok
                else "Missing diagnosis or treatment in claim payload."
            ),
        }
    )

    # Rule 4: Item amount <= configurable limit
    # Assumption: INSURER_MAX_ITEM_AMOUNT is a demo threshold, not a sourced figure.
    max_limit = _to_decimal(getattr(settings, "INSURER_MAX_ITEM_AMOUNT", "25000.00")) or Decimal("25000.00")
    over_limit = any((_to_decimal(it.get("amount")) or Decimal("0.00")) > max_limit for it in items_payload)
    flags.append(
        {
            "rule": "item_amount_within_limit",
            "source": "deterministic",
            "passed": not over_limit,
            "severity": "ok" if not over_limit else "warning",
            "reason": (
                f"All line items are within demo limit ({max_limit})."
                if not over_limit
                else f"One or more line items exceed demo limit ({max_limit})."
            ),
        }
    )

    # Rule 5: Re-check patient confirmation and ClaimConsent == True on server
    consent = getattr(bill, "claim_consent", None)
    consent_ok = bool(bill.confirmed_at is not None and consent is not None and consent.agreed)
    flags.append(
        {
            "rule": "patient_confirmed_and_consented",
            "source": "deterministic",
            "passed": consent_ok,
            "severity": "ok" if consent_ok else "warning",
            "reason": (
                "Patient confirmation and insurance consent verified."
                if consent_ok
                else "Missing patient bill confirmation or insurance consent."
            ),
        }
    )

    all_passed = all(f["passed"] for f in flags)
    return flags, all_passed


class NIMClaimError(Exception):
    """Raised when NVIDIA NIM claim review is unconfigured, unreachable, or invalid."""


class NIMClaimReviewService:
    """
    Wrapper around NVIDIA NIM (reusing NIMDocumentService env config) for advisory
    claim plausibility checks. Swappable/mockable in tests.
    """

    SYSTEM_PROMPT = (
        "You are an insurance claim review assistant. Given ONLY a pseudonymous claim payload "
        "(bill items, diagnosis, treatment), assess whether the billed items are plausible for the "
        "stated diagnosis and treatment. Reply ONLY with a single JSON object with keys: "
        '{"recommendation": "approve"|"reject"|"review", '
        '"reasons": string[], "confidence": number (0 to 1)}.'
    )

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        doc_cfg = NIMDocumentService(base_url=base_url, api_key=api_key, model=model, timeout=timeout)
        self.base_url = doc_cfg.base_url
        self.api_key = doc_cfg.api_key
        self.model = doc_cfg.model
        self.timeout = doc_cfg.timeout

    @property
    def is_configured(self) -> bool:
        return bool(
            self.base_url
            and self.model
            and self.api_key
            and self.api_key.lower() not in NIMDocumentService.PLACEHOLDER_KEYS
        )

    @staticmethod
    def validate_nim_json(raw_data: Any) -> Dict[str, Any]:
        """Strictly validate NIM JSON output: recommendation, reasons[], confidence in [0, 1]."""
        if isinstance(raw_data, str):
            cleaned = raw_data.strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
            try:
                raw_data = json.loads(cleaned)
            except json.JSONDecodeError as exc:
                raise NIMClaimError("NIM output is not valid JSON.") from exc

        if not isinstance(raw_data, dict):
            raise NIMClaimError("NIM output must be a JSON object.")

        rec = str(raw_data.get("recommendation") or "").strip().lower()
        if rec not in ("approve", "reject", "review"):
            raise NIMClaimError("NIM recommendation must be 'approve', 'reject', or 'review'.")

        reasons = raw_data.get("reasons")
        if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
            raise NIMClaimError("NIM reasons must be a list of short strings.")

        try:
            confidence = float(raw_data.get("confidence"))
        except (TypeError, ValueError) as exc:
            raise NIMClaimError("NIM confidence must be a number between 0 and 1.") from exc
        if not (0.0 <= confidence <= 1.0):
            raise NIMClaimError("NIM confidence must be between 0 and 1.")

        return {
            "recommendation": rec,
            "reasons": [r.strip()[:200] for r in reasons if r.strip()][:5],
            "confidence": round(confidence, 4),
        }

    def evaluate_claim(self, claim_payload: Dict[str, Any]) -> Dict[str, Any]:
        """Send ONLY sanitized claim_payload to NIM and return validated suggestion dict."""
        sanitized = sanitize_claim_payload(claim_payload)
        if not self.is_configured:
            raise NIMClaimError("NIM_API_KEY is not configured.")

        endpoint = f"{self.base_url}/chat/completions"
        body_dict: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": f"{self.SYSTEM_PROMPT}\n\nClaim payload:\n{json.dumps(sanitized)}",
                }
            ],
            "temperature": 0.1,
            "max_tokens": 512,
        }
        if "nemotron" in (self.model or "").lower():
            body_dict["chat_template_kwargs"] = {"enable_thinking": False}

        req = urllib_request.Request(
            endpoint,
            data=json.dumps(body_dict).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout) as resp:
                raw_text = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw_text)
            msg = ((parsed.get("choices") or [{}])[0]).get("message") or {}
            content = msg.get("content")
            if (content is None or (isinstance(content, str) and not content.strip())) and msg.get("reasoning_content"):
                content = msg["reasoning_content"]
        except (urllib_error.URLError, urllib_error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            raise NIMClaimError(f"NIM request failed: {type(exc).__name__}") from exc

        return self.validate_nim_json(content)


def execute_ai_claim_check(
    review: ClaimReview,
    actor_user=None,
    ip_address: str = "127.0.0.1",
    nim_service: Optional[NIMClaimReviewService] = None,
) -> AIClaimCheck:
    """
    Run Step 1 AI Check (deterministic rules + optional NIM check) on a ClaimReview.
    Transitions: current -> ai_checking -> ai_checked | ai_unavailable.
    Never transitions to accepted or rejected.
    """
    bill = review.submission.bill
    patient = (
        bill.visit.patient
        if bill.visit_id
        else (bill.admission.patient if bill.admission_id else None)
    )

    transition_claim_status(review, ClaimReview.STATUS_AI_CHECKING)
    review.save(update_fields=["status", "updated_at"])

    flags, all_det_passed = run_deterministic_claim_checks(review)
    svc = nim_service or NIMClaimReviewService()
    payload = sanitize_claim_payload(review.submission.payload_json or {})

    ai_status = AIClaimCheck.AI_STATUS_COMPLETED
    nim_rec = AIClaimCheck.REC_REVIEW
    confidence = 0.0

    try:
        nim_result = svc.evaluate_claim(payload)
        nim_rec = nim_result["recommendation"]
        confidence = nim_result["confidence"]
        for r in nim_result["reasons"]:
            flags.append(
                {
                    "rule": "nim_plausibility",
                    "source": "nim",
                    "passed": nim_rec == "approve",
                    "severity": "ok" if nim_rec == "approve" else "warning",
                    "reason": r,
                }
            )
    except NIMClaimError as exc:
        ai_status = AIClaimCheck.AI_STATUS_UNAVAILABLE
        nim_rec = AIClaimCheck.REC_REVIEW
        confidence = 0.0
        flags.append(
            {
                "rule": "nim_plausibility",
                "source": "nim",
                "passed": False,
                "severity": "info",
                "reason": f"AI unavailable ({exc}); deterministic checks preserved for manual review.",
            }
        )
        logger.warning("Simulated insurer AI check unavailable for ClaimReview pk=%s", review.pk)

    # Combine deterministic + NIM into advisory recommendation:
    # Any failed deterministic rule or low confidence forces at least 'review'.
    cutoff = float(getattr(settings, "INSURER_AI_CONFIDENCE_CUTOFF", 0.65))
    if ai_status == AIClaimCheck.AI_STATUS_UNAVAILABLE:
        combined_rec = AIClaimCheck.REC_REVIEW
    elif not all_det_passed:
        combined_rec = AIClaimCheck.REC_REJECT if nim_rec == AIClaimCheck.REC_REJECT else AIClaimCheck.REC_REVIEW
    elif confidence < cutoff and nim_rec == AIClaimCheck.REC_APPROVE:
        combined_rec = AIClaimCheck.REC_REVIEW
    else:
        combined_rec = nim_rec

    ai_check, _ = AIClaimCheck.objects.update_or_create(
        review=review,
        defaults={
            "flags_json": flags,
            "recommendation": combined_rec,
            "confidence": confidence,
            "model_name": svc.model or "",
            "ai_status": ai_status,
        },
    )

    target_status = (
        ClaimReview.STATUS_AI_UNAVAILABLE
        if ai_status == AIClaimCheck.AI_STATUS_UNAVAILABLE
        else ClaimReview.STATUS_AI_CHECKED
    )
    transition_claim_status(review, target_status)
    review.save(update_fields=["status", "updated_at"])

    log_insurer_audit(
        patient=patient,
        user=actor_user,
        purpose=f"Insurer AI check ({ai_status})",
        ip_address=ip_address,
    )
    return ai_check
