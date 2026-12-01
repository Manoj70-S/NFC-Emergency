"""
AI Medical Document Processing & Clinical Entity Extraction Engine.

Handles text extraction from uploaded medical files (PDFs, text, images),
clinical entity recognition for diseases, chronic conditions, medications,
allergies, and automated AI summary generation.
"""

import os
import re
import sys
import logging
import subprocess
import tempfile
from typing import Dict, Any, List, Optional

logger = logging.getLogger("api")

# Curated Medical Disease Dictionary with Categorization & Clinical Severity
DISEASE_KNOWLEDGE_BASE = [
    # Critical / High-Risk Emergencies
    {
        "patterns": [r"\btype\s*1\s*diabet(?:es)?\b", r"\bt1dm\b", r"\bdiabetic\s*ketoacidosis\b", r"\bdka\b"],
        "name": "Type 1 Diabetes Mellitus (DKA Risk)",
        "category": "Endocrine",
        "severity": "CRITICAL",
        "warning": "Critical insulin dependence. Risk of acute ketoacidosis.",
    },
    {
        "patterns": [r"\bmyocardial\s*infarct(?:ion)?\b", r"\bheart\s*attack\b", r"\bacute\s*coronary\s*syndrome\b", r"\bstemi\b", r"\bnstemi\b"],
        "name": "Myocardial Infarction / Acute Coronary Syndrome",
        "category": "Cardiovascular",
        "severity": "CRITICAL",
        "warning": "High cardiac emergency risk. Continuous ECG/telemetry required.",
    },
    {
        "patterns": [r"\bchronic\s*kidney\s*disease\b", r"\bckd\b", r"\bend[\s-]stage\s*renal\b", r"\besrd\b", r"\brenal\s*failure\b", r"\bnephropathy\b"],
        "name": "Chronic Kidney Disease (CKD / Renal Failure)",
        "category": "Renal",
        "severity": "CRITICAL",
        "warning": "Impaired renal clearance. Adjust drug dosages; avoid nephrotoxic NSAIDs/contrast.",
    },
    {
        "patterns": [r"\bepilepsy\b", r"\bseizure\s*disorder\b", r"\bstatus\s*epilepticus\b", r"\bconvulsion\b"],
        "name": "Epilepsy / Active Seizure Disorder",
        "category": "Neurological",
        "severity": "CRITICAL",
        "warning": "Seizure precautions mandatory. Maintain patent airway; verify anticonvulsant levels.",
    },
    {
        "patterns": [r"\bstroke\b", r"\bcerebrovascular\s*accident\b", r"\bcva\b", r"\btia\b", r"\btransient\s*ischemic\s*attack\b"],
        "name": "Cerebrovascular Accident (Stroke / TIA)",
        "category": "Neurological",
        "severity": "CRITICAL",
        "warning": "Neurological deficit risk. Screen for antiplatelet/anticoagulant therapy.",
    },
    {
        "patterns": [r"\bappendicitis\b", r"\bacute\s*appendicitis\b"],
        "name": "Acute Appendicitis",
        "category": "Surgical/Acute",
        "severity": "CRITICAL",
        "warning": "Acute surgical abdomen risk.",
    },
    {
        "patterns": [r"\bsepsis\b", r"\bsepticemia\b", r"\bseptic\s*shock\b"],
        "name": "Sepsis / Severe Infection",
        "category": "Infectious",
        "severity": "CRITICAL",
        "warning": "Systemic inflammatory response. Immediate broad-spectrum antibiotic protocol.",
    },
    {
        "patterns": [r"\bcancer\b", r"\bcarcinoma\b", r"\bmalignan(?:t|cy)\b", r"\bneoplasm\b", r"\blymphoma\b", r"\bleukemia\b", r"\bmetastat(?:ic|asis)\b"],
        "name": "Oncological Malignancy",
        "category": "Oncology",
        "severity": "CRITICAL",
        "warning": "Immunocompromised state possible due to chemotherapy/radiation.",
    },

    # High / Chronic Conditions
    {
        "patterns": [r"\btype\s*2\s*diabet(?:es)?\b", r"\bt2dm\b", r"\bdiabet(?:es|ic)\b", r"\bhyperglycemia\b"],
        "name": "Type 2 Diabetes Mellitus",
        "category": "Endocrine",
        "severity": "HIGH",
        "warning": "Check capillary blood glucose immediately on clinical intake.",
    },
    {
        "patterns": [r"\bhypertens(?:ion|ive)\b", r"\bhigh\s*blood\s*pressure\b", r"\bhtn\b"],
        "name": "Essential Hypertension",
        "category": "Cardiovascular",
        "severity": "HIGH",
        "warning": "Monitor baseline blood pressure and cardiac telemetry.",
    },
    {
        "patterns": [r"\bcoronary\s*artery\s*disease\b", r"\bcad\b", r"\bangina\b", r"\batherosclero(?:sis|tic)\b"],
        "name": "Coronary Artery Disease (CAD)",
        "category": "Cardiovascular",
        "severity": "HIGH",
        "warning": "Ischemia risk. Verify ongoing antiplatelet or beta-blocker therapy.",
    },
    {
        "patterns": [r"\basthma\b", r"\bbronchial\s*asthma\b"],
        "name": "Bronchial Asthma",
        "category": "Respiratory",
        "severity": "HIGH",
        "warning": "Risk of bronchospasm. Avoid non-selective beta-blockers.",
    },
    {
        "patterns": [r"\bcopd\b", r"\bchronic\s*obstructive\s*pulmonary\b", r"\bemphysema\b", r"\bchronic\s*bronchitis\b"],
        "name": "Chronic Obstructive Pulmonary Disease (COPD)",
        "category": "Respiratory",
        "severity": "HIGH",
        "warning": "CO2 retention risk; titrate supplemental oxygen carefully.",
    },
    {
        "patterns": [r"\bpneumonia\b", r"\bbronchopneumonia\b"],
        "name": "Pneumonia / Respiratory Infection",
        "category": "Respiratory",
        "severity": "HIGH",
        "warning": "Monitor oxygen saturation (SpO2) and respiratory effort.",
    },
    {
        "patterns": [r"\bcovid[\s-]*19\b", r"\bsars[\s-]*cov[\s-]*2\b"],
        "name": "COVID-19 Infection",
        "category": "Infectious",
        "severity": "HIGH",
        "warning": "Droplet/airborne precautions. Monitor for cytokine surge or hypoxemia.",
    },

    # Moderate / Routine Conditions
    {
        "patterns": [r"\bhypothyroid(?:ism)?\b", r"\bhashimoto\b"],
        "name": "Hypothyroidism",
        "category": "Endocrine",
        "severity": "MODERATE",
        "warning": "Thyroid hormone deficiency; check Levothyroxine compliance.",
    },
    {
        "patterns": [r"\bhyperthyroid(?:ism)?\b", r"\bgraves\b", r"\bthyrotoxicosis\b"],
        "name": "Hyperthyroidism",
        "category": "Endocrine",
        "severity": "MODERATE",
        "warning": "Check for tachycardia or arrhythmia risk.",
    },
    {
        "patterns": [r"\banemia\b", r"\biron\s*deficiency\b", r"\blow\s*hemoglobin\b"],
        "name": "Anemia (Low Hemoglobin)",
        "category": "Hematology",
        "severity": "MODERATE",
        "warning": "Check CBC and cross-match suitability if blood loss is suspected.",
    },
    {
        "patterns": [r"\bgerd\b", r"\bgastroesophageal\s*reflux\b", r"\bpeptic\s*ulcer\b", r"\bgastritis\b"],
        "name": "GERD / Peptic Ulcer Disease",
        "category": "Gastrointestinal",
        "severity": "MODERATE",
        "warning": "Caution with oral NSAIDs and aspirin due to gastric bleeding risk.",
    },
    {
        "patterns": [r"\bcholelithiasis\b", r"\bgallstones\b", r"\bcholecystitis\b"],
        "name": "Gallstone Disease (Cholelithiasis)",
        "category": "Gastrointestinal",
        "severity": "MODERATE",
        "warning": "Evaluate for right upper quadrant pain or biliary colic.",
    },
    {
        "patterns": [r"\brheumatoid\s*arthritis\b", r"\blupus\b", r"\bsle\b"],
        "name": "Autoimmune Disorder (RA / SLE)",
        "category": "Rheumatology",
        "severity": "MODERATE",
        "warning": "Evaluate for immunosuppressant or chronic steroid use.",
    },
    {
        "patterns": [r"\bdeep\s*vein\s*thrombosis\b", r"\bdvt\b", r"\bpulmonary\s*embolism\b", r"\bpe\b"],
        "name": "Thromboembolic Disease (DVT / PE)",
        "category": "Cardiovascular",
        "severity": "CRITICAL",
        "warning": "High risk of pulmonary embolism. Check anticoagulant status.",
    },
]

# Common Medication Patterns
MEDICATION_PATTERNS = [
    r"\b(metformin(?:\s+(?:hcl|er))?(?:\s+\d+\s*(?:mg|g))?)\b",
    r"\b(insulin(?:\s+(?:glargine|lispro|aspart|regular|nph))?(?:\s+\d+\s*(?:iu|units))?)\b",
    r"\b(glimepiride(?:\s+\d+\s*mg)?)\b",
    r"\b(lisinopril(?:\s+\d+\s*mg)?)\b",
    r"\b(amlodipine(?:\s+\d+\s*mg)?)\b",
    r"\b(losartan(?:\s+\d+\s*mg)?)\b",
    r"\b(telmisartan(?:\s+\d+\s*mg)?)\b",
    r"\b(atorvastatin(?:\s+\d+\s*mg)?)\b",
    r"\b(rosuvastatin(?:\s+\d+\s*mg)?)\b",
    r"\b(aspirin(?:\s+\d+\s*mg)?)\b",
    r"\b(clopidogrel(?:\s+\d+\s*mg)?)\b",
    r"\b(warfarin(?:\s+\d+\s*mg)?)\b",
    r"\b(apixaban|eliquis(?:\s+\d+\s*mg)?)\b",
    r"\b(rivaroxaban|xarelto(?:\s+\d+\s*mg)?)\b",
    r"\b(metoprolol(?:\s+(?:succinate|tartrate))?(?:\s+\d+\s*mg)?)\b",
    r"\b(atenolol(?:\s+\d+\s*mg)?)\b",
    r"\b(carvedilol(?:\s+\d+\s*mg)?)\b",
    r"\b(omeprazole(?:\s+\d+\s*mg)?)\b",
    r"\b(pantoprazole(?:\s+\d+\s*mg)?)\b",
    r"\b(levothyroxine(?:\s+\d+\s*mcg)?)\b",
    r"\b(salbutamol|albuterol(?:\s+inhaler)?)\b",
    r"\b(fluticasone(?:\s+inhaler)?)\b",
    r"\b(budesonide(?:\s+inhaler)?)\b",
    r"\b(paracetamol|acetaminophen(?:\s+\d+\s*mg)?)\b",
    r"\b(ibuprofen(?:\s+\d+\s*mg)?)\b",
    r"\b(amoxicillin(?:\s+(?:clavulanate|clav))?(?:\s+\d+\s*mg)?)\b",
    r"\b(azithromycin(?:\s+\d+\s*mg)?)\b",
    r"\b(ciprofloxacin(?:\s+\d+\s*mg)?)\b",
]

# Allergy / Contraindication Patterns
ALLERGY_PATTERNS = [
    (r"\bpenicillin\b", "Penicillin / Beta-lactams"),
    (r"\bamoxicillin\b", "Amoxicillin / Beta-lactams"),
    (r"\bcephalosporin\b", "Cephalosporins"),
    (r"\bsulfa\b|\bsulfonamide\b|\bbactrim\b", "Sulfonamides / Sulfa drugs"),
    (r"\baspirin\b|\bnsaid\b|\bibuprofen\b", "Aspirin & NSAIDs"),
    (r"\bcontrast\s*(?:media|dye|agent)?\b|\biodine\b", "Radiocontrast / Iodine Dye"),
    (r"\bpeanut\b|\btree\s*nut\b", "Peanuts & Tree Nuts"),
    (r"\blatex\b", "Latex"),
    (r"\bmorphine\b|\bcodeine\b|\bopioid\b", "Opioids / Morphine"),
]


def extract_text_from_file(file_path: str, mime_type: str = "") -> str:
    """
    Extracts readable text content from a file (PDF, plain text, or image).
    Falls back gracefully if OCR/pypdf is unparseable.
    """
    if not os.path.exists(file_path):
        return ""

    ext = os.path.splitext(file_path)[1].lower()
    text = ""

    # 1. PDF Extraction
    if ext == ".pdf" or "pdf" in mime_type.lower():
        try:
            import pypdf
            reader = pypdf.PdfReader(file_path)
            extracted_pages = []
            for i, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    extracted_pages.append(f"--- Page {i + 1} ---\n{page_text}")
            text = "\n\n".join(extracted_pages)
        except Exception as e:
            logger.warning("pypdf text extraction failed for %s: %s", file_path, e)

    # 2. Plain Text Extraction
    elif ext in [".txt", ".csv", ".json", ".log"]:
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except Exception as e:
            logger.warning("Plaintext read failed for %s: %s", file_path, e)

    # 3. Image OCR Extraction (pytesseract if available, else Windows native OCR fallback)
    elif ext in [".jpg", ".jpeg", ".png", ".webp", ".bmp"]:
        try:
            import pytesseract
            from PIL import Image
            img = Image.open(file_path)
            text = pytesseract.image_to_string(img)
        except Exception:
            text = _windows_ocr_image(file_path) if sys.platform == "win32" else ""

    return text.strip()


def _windows_ocr_image(file_path: str) -> str:
    """Use Windows built-in WinRT OCR engine on image reports when Tesseract is absent."""
    temp_png = None
    try:
        from PIL import Image
        img = Image.open(file_path).convert("RGB")
        # Upscale small images for cleaner character recognition in WinRT OCR
        if img.width < 800:
            scale = 2
            img = img.resize((img.width * scale, img.height * scale), Image.Resampling.LANCZOS)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            temp_png = tmp.name
        img.save(temp_png, format="PNG")
        escaped_path = temp_png.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime\n"
            "$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]\n"
            "$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]\n"
            "$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]\n"
            "function Await($WinRtTask, $ResultType) {\n"
            "  $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
            "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
            "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]\n"
            "  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)\n"
            "  $netTask = $asTask.Invoke($null, @($WinRtTask))\n"
            "  $netTask.Wait(-1) | Out-Null\n"
            "  $netTask.Result\n"
            "}\n"
            f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{escaped_path}')) ([Windows.Storage.StorageFile])\n"
            "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])\n"
            "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])\n"
            "$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])\n"
            "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()\n"
            "if ($null -ne $engine) {\n"
            "  $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])\n"
            "  Write-Output $res.Text\n"
            "}\n"
        )
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_script],
            text=True,
            timeout=15,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except Exception as exc:
        logger.warning("Windows OCR fallback failed for %s: %s", file_path, exc)
        return ""
    finally:
        if temp_png and os.path.exists(temp_png):
            try:
                os.remove(temp_png)
            except OSError:
                pass


def _normalize_rh(rh_raw: str) -> Optional[str]:
    rh = rh_raw.strip().lower()
    if rh in {"+", "+ve", "pos", "positive"}:
        return "+"
    if rh in {"-", "-ve", "neg", "negative"}:
        return "-"
    return None


def extract_blood_group_from_text(text: str) -> Optional[str]:
    """Extract canonical ABO+Rh blood group (e.g. 'O+', 'AB-') from lab report text."""
    if not text:
        return None

    # 1. Explicit labeled single-line patterns (e.g., "Blood Group: AB Positive", "Blood Type: O-")
    labeled_pat = re.compile(
        r"(?:blood\s*(?:group|type)|abo\s*(?:group|type|/\s*rh)?|blood\s*grouping(?:\s*(?:&|and)\s*rh\s*typing)?)"
        r"\s*[:\-=]?\s*(?:group\s*)?['\"]?(AB|A|B|O)['\"]?\s*(?:\(\s*)?"
        r"(positive|negative|pos|neg|\+ve|-ve|\+|\-)(?:\s*\))?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    labeled_matches = set()
    for abo, rh_raw in labeled_pat.findall(text):
        rh = _normalize_rh(rh_raw)
        if rh:
            labeled_matches.add(f"{abo.upper()}{rh}")
    if len(labeled_matches) == 1:
        return next(iter(labeled_matches))
    if len(labeled_matches) > 1:
        # Conflicting labeled blood groups in same report -> reject as ambiguous
        return None

    # 2. Split ABO & Rh lines (e.g., "ABO Group: A\nRh Factor: Negative")
    abo_match = re.search(
        r"(?:abo(?:\s*group|\s*type)?|blood\s*(?:group|type))\s*[:\-=]?\s*['\"]?(AB|A|B|O)['\"]?(?:\s|$|,|;|\.)",
        text,
        re.IGNORECASE,
    )
    rh_match = re.search(
        r"(?:rh(?:\s*\(d\))?(?:\s*(?:factor|type|typing|status|d))?)\s*[:\-=]?\s*"
        r"(positive|negative|pos|neg|\+ve|-ve|\+|\-)(?![A-Za-z0-9])",
        text,
        re.IGNORECASE,
    )
    if abo_match and rh_match:
        rh = _normalize_rh(rh_match.group(1))
        if rh:
            return f"{abo_match.group(1).upper()}{rh}"

    # 3. Standalone blood type token (avoiding false positives like "Grade A+" or "Hepatitis B+")
    standalone_pat = re.compile(
        r"(?<![A-Za-z0-9])(?<!grade\s)(?<!vitamin\s)(?<!hepatitis\s)"
        r"(AB|A|B|O)\s*(?:\(\s*)?(positive|negative|\+ve|-ve|\+|\-)(?:\s*\))?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    standalone_matches = set()
    for abo, rh_raw in standalone_pat.findall(text):
        rh = _normalize_rh(rh_raw)
        if rh:
            standalone_matches.add(f"{abo.upper()}{rh}")
    if len(standalone_matches) == 1:
        return next(iter(standalone_matches))
    return None


def verify_blood_group_proof(selected_blood_group: str, file_path: str, mime_type: str = "") -> Dict[str, Any]:
    """Compare selected blood group against extracted blood group in uploaded proof report."""
    selected = (selected_blood_group or "").strip().upper()
    if not selected or selected == "UNKNOWN":
        return {
            "verified": False,
            "detected_blood_group": "",
            "note": "Select a valid blood group (A+, O-, etc.) to verify against your proof report.",
        }

    extracted_text = extract_text_from_file(file_path, mime_type=mime_type)
    if not extracted_text:
        return {
            "verified": False,
            "detected_blood_group": "",
            "note": "No readable text found in proof report. Upload a text PDF, TXT, or clear lab report image.",
        }

    detected = extract_blood_group_from_text(extracted_text)
    if not detected:
        return {
            "verified": False,
            "detected_blood_group": "",
            "note": "Could not detect a clear blood group in the uploaded proof report.",
        }

    if detected == selected:
        return {
            "verified": True,
            "detected_blood_group": detected,
            "note": f"Verified: Proof report confirms {detected}, matching your selected blood group.",
        }

    return {
        "verified": False,
        "detected_blood_group": detected,
        "note": f"Mismatch: Proof report indicates {detected}, which does not match selected {selected}. Hidden from emergency card.",
    }


def analyze_medical_document_text(text: str, title: str = "") -> Dict[str, Any]:
    """
    Performs AI Clinical Entity Recognition and synthesis on extracted medical report text.
    Identifies diseases, active medications, allergy risks, and drafts a structured summary.
    """
    combined_content = f"{title}\n{text}".lower()

    detected_diseases = []
    seen_disease_names = set()

    for item in DISEASE_KNOWLEDGE_BASE:
        for pat in item["patterns"]:
            if re.search(pat, combined_content, re.IGNORECASE):
                if item["name"] not in seen_disease_names:
                    seen_disease_names.add(item["name"])
                    detected_diseases.append({
                        "name": item["name"],
                        "category": item["category"],
                        "severity": item["severity"],
                        "warning": item["warning"],
                    })
                break

    # Extract Medications
    detected_meds = []
    seen_meds = set()
    for pat in MEDICATION_PATTERNS:
        matches = re.findall(pat, combined_content, re.IGNORECASE)
        for m in matches:
            cleaned = m.strip().title()
            if cleaned.lower() not in seen_meds:
                seen_meds.add(cleaned.lower())
                detected_meds.append(cleaned)

    # Extract Allergies
    detected_allergies = []
    seen_allergies = set()
    for pat, label in ALLERGY_PATTERNS:
        if re.search(pat, combined_content, re.IGNORECASE):
            # Check context: must not be 'no allergies to'
            negation = re.search(r"\bno\s+(?:known\s+)?allerg(?:y|ies)\s+to\s+" + pat, combined_content, re.IGNORECASE)
            if not negation and label not in seen_allergies:
                seen_allergies.add(label)
                detected_allergies.append(label)

    # Check for generic diagnosis or impression sections
    diag_matches = re.findall(r"(?:diagnosis|impression|findings|assessment):\s*([^\n\r.]+)", text, re.IGNORECASE)
    for d in diag_matches[:3]:
        d_clean = d.strip()
        if len(d_clean) > 4 and d_clean.lower() not in seen_disease_names:
            seen_disease_names.add(d_clean.lower())
            detected_diseases.append({
                "name": d_clean.title(),
                "category": "Clinical Finding",
                "severity": "MODERATE",
                "warning": "Clinical finding extracted from report impression.",
            })

    # Determine Triage Severity
    has_critical = any(d["severity"] == "CRITICAL" for d in detected_diseases)
    has_high = any(d["severity"] == "HIGH" for d in detected_diseases)
    if has_critical:
        triage_level = "CRITICAL EMERGENCY ALERT"
    elif has_high or detected_allergies:
        triage_level = "HIGH PRIORITY MONITORING"
    else:
        triage_level = "ROUTINE REVIEW"

    # Synthesize AI Clinical Summary Text
    doc_header = f"Report '{title}'" if title else "Uploaded Medical Document"
    summary_parts = [f"AI Clinical Analysis of {doc_header}: Triage Assessment = {triage_level}."]

    if detected_diseases:
        disease_names = [f"{d['name']} [{d['severity']}]" for d in detected_diseases]
        summary_parts.append(f"Highlighted Conditions/Diseases: {', '.join(disease_names)}.")
    else:
        summary_parts.append("No acute or critical disease markers flagged in textual content.")

    if detected_allergies:
        summary_parts.append(f"ALERT: Potential Allergens/Contraindications detected: {', '.join(detected_allergies)}.")

    if detected_meds:
        summary_parts.append(f"Active Medications/Prescriptions noted: {', '.join(detected_meds)}.")

    ai_summary = " ".join(summary_parts)

    return {
        "extracted_text": text[:10000],  # Keep first 10k chars for audit
        "ai_summary": ai_summary,
        "highlighted_diseases": detected_diseases,
        "detected_medications": detected_meds,
        "detected_allergies": detected_allergies,
        "triage_level": triage_level,
    }
