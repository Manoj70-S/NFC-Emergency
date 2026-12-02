"""
NVIDIA NIM OpenAI-compatible document extraction service and doctor note keyword detector.

Privacy & Safety Rules:
- Reads NIM_BASE_URL, NIM_API_KEY, NIM_MODEL from Django settings / environment.
- Forces strict JSON output and validates extracted fields (blood group, height, weight, allergies).
- Never logs raw document contents, base64 payloads, or raw NIM responses.
- Keyword detection on doctor notes ONLY suggests candidate allergies; doctor must approve.
"""

import base64
import io
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings

logger = logging.getLogger("api")

VALID_BLOOD_GROUPS = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}

ALLERGY_KEYWORDS = ("allergy", "allergic to", "hypersensitive", "anaphylaxis")


class NIMExtractionError(Exception):
    """Raised when NIM configuration is missing, request fails/times out, or JSON is invalid."""


def detect_allergy_suggestions(note_text: str) -> List[str]:
    """
    Scan a doctor's free-text note for allergy keywords and suggest candidate allergens.
    Keywords ONLY suggest; the doctor must explicitly approve any entry before saving.
    """
    if not note_text or not isinstance(note_text, str):
        return []

    text = note_text.strip()
    lower = text.lower()
    if not any(kw in lower for kw in ALLERGY_KEYWORDS):
        return []

    suggestions: List[str] = []
    seen = set()

    def _add_candidate(raw: str) -> None:
        cleaned = re.sub(r"^(?:to|of|against|with)\s+", "", raw.strip(), flags=re.IGNORECASE)
        cleaned = re.split(r"\b(?:and|or|causing|with|noted|observed|reported|reaction)\b", cleaned, maxsplit=1, flags=re.IGNORECASE)[0]
        cleaned = cleaned.strip(" .,:;!?()[]{}\"'")
        if 2 <= len(cleaned) <= 80 and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            suggestions.append(cleaned)

    # Pattern 1: "... allergic to <substance>" / "hypersensitive to <substance>" / "anaphylaxis to <substance>"
    after_trigger = re.findall(
        r"(?:allergic\s+to|hypersensitive\s+to|anaphylaxis\s+(?:to|from)|allergy\s*(?:to|:|-))\s+([^.;,\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    for match in after_trigger:
        for part in re.split(r"[,/]", match):
            _add_candidate(part)

    # Pattern 2: "<substance> allergy / hypersensitivity / anaphylaxis"
    before_trigger = re.findall(
        r"\b([A-Za-z][A-Za-z0-9\-\s]{1,40}?)\s+(?:allergy|hypersensitivity|anaphylaxis)\b",
        text,
        flags=re.IGNORECASE,
    )
    for match in before_trigger:
        if match.strip().lower() not in {"no", "known", "drug", "food", "severe", "mild", "new", "possible", "suspected"}:
            _add_candidate(match)

    # Fallback: if keyword matched but phrase could not be isolated, return trigger clause for review
    if not suggestions:
        for sentence in re.split(r"[.\n;]+", text):
            if any(kw in sentence.lower() for kw in ALLERGY_KEYWORDS):
                snippet = sentence.strip()[:80]
                if snippet and snippet.lower() not in seen:
                    seen.add(snippet.lower())
                    suggestions.append(snippet)

    return suggestions


def verify_document_identity(extracted: Dict[str, Any], patient) -> bool:
    """
    Rule 4 identity verification:
    If the document contains patient_name or patient_id, it must match the patient record.
    Returns True if consistent (or absent), False if conflicting.
    """
    doc_id = (extracted.get("patient_id") or "").strip()
    if doc_id and getattr(patient, "abha_id", "").strip():
        norm_doc_id = re.sub(r"[\s\-]+", "", doc_id).lower()
        norm_pat_id = re.sub(r"[\s\-]+", "", patient.abha_id).lower()
        if norm_doc_id != norm_pat_id:
            return False

    doc_name = (extracted.get("patient_name") or "").strip()
    if doc_name:
        pat_name = (patient.full_name or "").strip().lower()
        doc_tokens = [t for t in re.split(r"\s+", re.sub(r"[^a-z\s]", "", doc_name.lower())) if len(t) > 1]
        pat_tokens = [t for t in re.split(r"\s+", re.sub(r"[^a-z\s]", "", pat_name)) if len(t) > 1]
        if doc_tokens and pat_tokens:
            if not set(doc_tokens).intersection(set(pat_tokens)):
                return False

    return True


def _read_env_setting(name: str, default: str = "") -> str:
    """Read setting from Django settings, os.environ, or live backend/.env file."""
    val = getattr(settings, name, "") or os.environ.get(name, "")
    if val:
        return str(val).strip()
    base_dir = getattr(settings, "BASE_DIR", "")
    env_path = os.path.join(str(base_dir), ".env") if base_dir else ""
    if env_path and os.path.exists(env_path):
        try:
            from decouple import RepositoryEnv

            env_data = RepositoryEnv(env_path).data
            if name in env_data and str(env_data[name]).strip():
                return str(env_data[name]).strip()
        except Exception:
            pass
    return default


class NIMDocumentService:
    """
    OpenAI-compatible client wrapping NVIDIA NIM for structured clinical document extraction.
    Isolated in one class so it can be swapped or mocked cleanly in tests.
    """

    DEFAULT_VISION_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    PLACEHOLDER_KEYS = {"", "nvapi-your-key-here", "your-api-key", "changeme"}

    SYSTEM_PROMPT = (
        "You are a strict clinical document parser. Extract only facts explicitly printed in the document. "
        "Respond exclusively with ONE valid JSON object (no markdown fences, no commentary) using these exact keys: "
        '{"readable": bool, "doc_type": string, "patient_name": string|null, '
        '"patient_id": string|null (ABHA ID or government health ID ONLY; set null if only lab sample/order ID appears), '
        '"blood_group": "A+"|"A-"|"B+"|"B-"|"AB+"|"AB-"|"O+"|"O-"|null, '
        '"height_cm": number|null, "weight_kg": number|null, "allergies": string[]}. '
        "If unreadable or uncertain, set readable=false and leave uncertain fields null or []."
    )

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        self.base_url = (base_url or _read_env_setting("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")).rstrip("/")
        if api_key is not None:
            self.api_key = str(api_key).strip()
        else:
            self.api_key = _read_env_setting("NIM_API_KEY", "")
        self.model = model or _read_env_setting("NIM_MODEL", self.DEFAULT_VISION_MODEL)
        raw_timeout = timeout or getattr(settings, "NIM_TIMEOUT_SECONDS", 25)
        try:
            self.timeout = int(raw_timeout)
        except (TypeError, ValueError):
            self.timeout = 25

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.model and self.api_key and self.api_key.lower() not in self.PLACEHOLDER_KEYS)

    def status_info(self) -> Dict[str, Any]:
        return {
            "configured": self.is_configured,
            "model": self.model or "",
        }

    @staticmethod
    def _encode_image_bytes(raw_bytes: bytes, prefer_png: bool = False) -> tuple[str, str]:
        """Resize oversized images cleanly before base64 encoding for NVIDIA NIM Vision."""
        try:
            from PIL import Image

            img = Image.open(io.BytesIO(raw_bytes))
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            if prefer_png and img.mode == "RGBA":
                img.save(out, format="PNG", optimize=True)
                return base64.b64encode(out.getvalue()).decode("ascii"), "image/png"
            if img.mode == "RGBA":
                img = img.convert("RGB")
            img.save(out, format="JPEG", quality=90)
            return base64.b64encode(out.getvalue()).decode("ascii"), "image/jpeg"
        except Exception:
            mime = "image/png" if prefer_png else "image/jpeg"
            return base64.b64encode(raw_bytes).decode("ascii"), mime

    def _build_messages(self, file_path: str, mime_type: str, doc_type: str) -> List[Dict[str, Any]]:
        ext = os.path.splitext(file_path)[1].lower()
        instruction = (
            f"{self.SYSTEM_PROMPT}\n\n"
            f"Parse this uploaded medical document (declared type: {doc_type or 'lab_report'}) into the required JSON schema."
        )
        # Note: Llama 3.2 Vision on NVIDIA NIM forbids role='system' with image_url payloads,
        # so we place all instructions in the single 'user' message cleanly.
        user_content: List[Dict[str, Any]] = [{"type": "text", "text": instruction}]

        if ext in {".jpg", ".jpeg", ".png"} or mime_type in {"image/jpeg", "image/png"}:
            with open(file_path, "rb") as fh:
                b64, img_mime = self._encode_image_bytes(fh.read(), prefer_png=(ext == ".png" or mime_type == "image/png"))
            user_content.append({"type": "image_url", "image_url": {"url": f"data:{img_mime};base64,{b64}"}})
        else:
            from .ai_docs import extract_text_from_file

            text = extract_text_from_file(file_path, mime_type)
            if text:
                user_content.append({"type": "text", "text": text[:12000]})
            else:
                # Fallback for scanned image-only PDFs: extract first embedded page image for NIM Vision
                scan_bytes = self._extract_first_pdf_image(file_path)
                if not scan_bytes:
                    raise NIMExtractionError("PDF contains no readable text or scan image.")
                b64, img_mime = self._encode_image_bytes(scan_bytes)
                user_content.append({"type": "image_url", "image_url": {"url": f"data:{img_mime};base64,{b64}"}})

        return [{"role": "user", "content": user_content}]

    @staticmethod
    def _extract_first_pdf_image(file_path: str) -> Optional[bytes]:
        try:
            import pypdf

            reader = pypdf.PdfReader(file_path)
            best_data: Optional[bytes] = None
            for page in reader.pages[:2]:
                for img_file in getattr(page, "images", []) or []:
                    data = getattr(img_file, "data", None)
                    if data and (best_data is None or len(data) > len(best_data)):
                        best_data = data
            return best_data
        except Exception:
            return None

    @staticmethod
    def validate_extraction_payload(raw_data: Any) -> Dict[str, Any]:
        """Validate and normalize NIM JSON output. Raises NIMExtractionError on invalid data."""
        if isinstance(raw_data, str):
            cleaned = raw_data.strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
            try:
                raw_data = json.loads(cleaned)
            except json.JSONDecodeError:
                match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                if not match:
                    raise NIMExtractionError("NIM returned non-JSON output.")
                try:
                    raw_data = json.loads(match.group(0))
                except json.JSONDecodeError as exc:
                    raise NIMExtractionError("NIM returned non-JSON output.") from exc

        if not isinstance(raw_data, dict):
            raise NIMExtractionError("NIM output must be a JSON object.")

        readable = raw_data.get("readable", True)
        if not isinstance(readable, bool):
            raise NIMExtractionError("NIM 'readable' field must be boolean.")

        blood_group = raw_data.get("blood_group")
        if blood_group is not None:
            if not isinstance(blood_group, str):
                raise NIMExtractionError("NIM 'blood_group' must be string or null.")
            bg_norm = blood_group.strip().upper()
            if bg_norm == "" or bg_norm == "UNKNOWN":
                blood_group = None
            elif bg_norm not in VALID_BLOOD_GROUPS:
                raise NIMExtractionError("NIM returned invalid blood_group value.")
            else:
                blood_group = bg_norm

        def _parse_metric(val: Any, min_v: float, max_v: float, label: str) -> Optional[float]:
            if val is None or val == "":
                return None
            try:
                num = float(val)
            except (TypeError, ValueError) as exc:
                raise NIMExtractionError(f"NIM returned invalid {label}.") from exc
            if not (min_v <= num <= max_v):
                raise NIMExtractionError(f"NIM {label} out of valid physiological bounds.")
            return round(num, 1)

        height_cm = _parse_metric(raw_data.get("height_cm"), 30.0, 300.0, "height_cm")
        weight_kg = _parse_metric(raw_data.get("weight_kg"), 1.0, 500.0, "weight_kg")

        raw_allergies = raw_data.get("allergies", [])
        if raw_allergies is None:
            raw_allergies = []
        if not isinstance(raw_allergies, list):
            raise NIMExtractionError("NIM 'allergies' must be a list.")

        allergies: List[str] = []
        seen = set()
        for item in raw_allergies:
            if not isinstance(item, str):
                raise NIMExtractionError("NIM allergy items must be strings.")
            val = item.strip()
            if val and val.lower() not in {"none", "nkda", "no known drug allergies"} and val.lower() not in seen:
                seen.add(val.lower())
                allergies.append(val[:180])

        patient_name = raw_data.get("patient_name")
        if patient_name is not None and not isinstance(patient_name, str):
            patient_name = None
        patient_id = raw_data.get("patient_id")
        if patient_id is not None and not isinstance(patient_id, str):
            patient_id = None
        doc_type = raw_data.get("doc_type")
        if not isinstance(doc_type, str):
            doc_type = "lab_report"

        return {
            "readable": readable,
            "doc_type": doc_type.strip()[:64] or "lab_report",
            "patient_name": patient_name.strip()[:150] if patient_name else None,
            "patient_id": patient_id.strip()[:64] if patient_id else None,
            "blood_group": blood_group,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
            "allergies": allergies,
        }

    def extract_document_data(self, file_path: str, mime_type: str = "", doc_type: str = "lab_report") -> Dict[str, Any]:
        """Call OpenAI-compatible NVIDIA NIM endpoint and validate extracted clinical JSON."""
        if not self.is_configured:
            raise NIMExtractionError("NVIDIA NIM API key is not configured.")

        messages = self._build_messages(file_path, mime_type, doc_type)
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        # Omit response_format so vision models accept multimodal payloads cleanly.
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": 1536,
        }
        if "nemotron" in self.model.lower():
            # Disable slow/token-exhausting CoT reasoning on Nemotron VL for crisp ~1s JSON output
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=self.timeout)
            if resp.status_code in (400, 422) and "chat_template_kwargs" in payload:
                payload.pop("chat_template_kwargs", None)
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=self.timeout)
            # Auto-fallback once if a previously configured model (e.g. llama-3.2-90b-vision) returns 404/410
            if resp.status_code in (404, 410) and self.model != self.DEFAULT_VISION_MODEL:
                logger.warning("NIM model %s returned HTTP %s; retrying with %s", self.model, resp.status_code, self.DEFAULT_VISION_MODEL)
                payload["model"] = self.DEFAULT_VISION_MODEL
                if "nemotron" in self.DEFAULT_VISION_MODEL.lower():
                    payload["chat_template_kwargs"] = {"enable_thinking": False}
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=self.timeout)
        except requests.RequestException as exc:
            logger.warning("NIM extraction network/timeout failure: %s", type(exc).__name__)
            raise NIMExtractionError("NIM service request failed or timed out.") from exc

        if resp.status_code >= 400:
            logger.warning("NIM extraction HTTP error status=%s", resp.status_code)
            raise NIMExtractionError(f"NIM service returned HTTP {resp.status_code}.")

        try:
            body = resp.json()
            msg = body["choices"][0]["message"]
            content = msg.get("content")
            if (content is None or (isinstance(content, str) and not content.strip())) and msg.get("reasoning_content"):
                content = msg["reasoning_content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("NIM response envelope parse failure")
            raise NIMExtractionError("NIM returned an unexpected response structure.") from exc

        if content is None or (isinstance(content, str) and not content.strip()):
            raise NIMExtractionError("NIM returned an empty response.")

        return self.validate_extraction_payload(content)


def summarize_patient_for_doctor(
    patient_context: Dict[str, Any],
    message: str = "",
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, str]:
    """
    Summarize or answer doctor clinical questions about an opened patient using NVIDIA NIM.
    Never logs PHI or raw responses. Raises NIMExtractionError on config/network failure.
    """
    svc = NIMDocumentService()
    if not svc.is_configured:
        raise NIMExtractionError("NVIDIA NIM API key is not configured in backend/.env.")

    system_prompt = (
        "You are an AI clinical assistant for an authorized hospital physician. "
        "Summarize and answer questions strictly from the provided verified patient record below. "
        "Never invent lab values, allergies, diagnoses, or medications not present in the record. "
        "Be concise, structured with clear bullet points, and highlight allergies/contraindications first."
    )

    chat_messages: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": f"{system_prompt}\n\nPatient Record JSON:\n{json.dumps(patient_context, ensure_ascii=False)}",
        }
    ]

    for turn in (history or [])[-6:]:
        if isinstance(turn, dict):
            role = turn.get("role")
            text = str(turn.get("content") or "").strip()
            if role in ("user", "assistant") and text:
                chat_messages.append({"role": role, "content": text[:1500]})

    user_prompt = (message or "").strip()[:1000] or (
        "Summarize all details about this patient cleanly for the attending physician: "
        "demographics & identifiers, blood group & vitals, allergies & risks, "
        "recent clinical visits/prescriptions, medical reports, and current admission/bill status."
    )
    chat_messages.append({"role": "user", "content": user_prompt})

    endpoint = f"{svc.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {svc.api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": svc.model,
        "messages": chat_messages,
        "temperature": 0.2,
        "max_tokens": 768,
    }
    if "nemotron" in svc.model.lower():
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    try:
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=svc.timeout)
        if resp.status_code in (400, 422) and "chat_template_kwargs" in payload:
            payload.pop("chat_template_kwargs", None)
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=svc.timeout)
        if resp.status_code in (404, 410) and svc.model != svc.DEFAULT_VISION_MODEL:
            payload["model"] = svc.DEFAULT_VISION_MODEL
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=svc.timeout)
    except requests.RequestException as exc:
        logger.warning("NIM doctor chat network/timeout failure: %s", type(exc).__name__)
        raise NIMExtractionError("NVIDIA NIM request failed or timed out.") from exc

    if resp.status_code >= 400:
        logger.warning("NIM doctor chat HTTP error status=%s", resp.status_code)
        raise NIMExtractionError(f"NVIDIA NIM service returned HTTP {resp.status_code}.")

    try:
        msg = resp.json()["choices"][0]["message"]
        reply = msg.get("content")
        if (reply is None or (isinstance(reply, str) and not reply.strip())) and msg.get("reasoning_content"):
            reply = msg["reasoning_content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise NIMExtractionError("NVIDIA NIM returned an unexpected response structure.") from exc

    reply_text = str(reply or "").strip()
    if not reply_text:
        raise NIMExtractionError("NVIDIA NIM returned an empty summary.")

    return {"reply": reply_text, "model": payload["model"]}
