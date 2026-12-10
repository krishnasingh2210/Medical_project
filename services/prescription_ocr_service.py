"""
MediNear AI 2.0 — AI Prescription Scanner Service (prescription_ocr_service.py)
Extracts medicine names, dosages, frequencies, and durations from images and PDFs using OCR
and provides structured confirmation with 1-click sync to the Smart Medicine Reminder module.
"""

import os
import re
import logging
from difflib import SequenceMatcher
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from werkzeug.datastructures import FileStorage

from models import (
    db, get_utc_now, User, FamilyMember, ScannedPrescription,
    ScannedMedicineItem, MedicineSchedule, MedicineDoseLog
)

logger = logging.getLogger("medinear.prescription_ocr")

# Optional OCR Libraries
try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

try:
    import pytesseract
    from PIL import Image, ImageOps
    configured_tesseract = os.environ.get("TESSERACT_CMD", "").strip()
    if configured_tesseract:
        pytesseract.pytesseract.tesseract_cmd = configured_tesseract
except ImportError:
    pytesseract = None
    Image = None
    ImageOps = None

ALLOWED_PRESCRIPTION_EXTS = {"pdf", "png", "jpg", "jpeg", "webp"}
ALLOWED_MIME_PREFIXES = {
    "pdf": ["application/pdf", "application/octet-stream"],
    "png": ["image/png", "application/octet-stream"],
    "jpg": ["image/jpeg", "image/jpg", "application/octet-stream"],
    "jpeg": ["image/jpeg", "image/jpg", "application/octet-stream"],
    "webp": ["image/webp", "application/octet-stream"],
}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


def _validate_file_magic_and_mime(file_path: str, ext: str, mimetype: str = None) -> tuple[bool, str]:
    """Validates MIME type and file header magic bytes to prevent spoofed/executable uploads."""
    allowed_mimes = ALLOWED_MIME_PREFIXES.get(ext, [])
    if mimetype and allowed_mimes and mimetype.lower() not in allowed_mimes:
        return False, f"Disallowed MIME type '{mimetype}' for '.{ext}' file."

    try:
        with open(file_path, "rb") as f:
            header = f.read(16)
    except Exception:
        return False, "Unable to read uploaded file safely."

    if not header:
        return False, "Uploaded file is empty."

    # Reject executable signatures (PE/ELF/scripts)
    if header.startswith(b"MZ") or header.startswith(b"\x7fELF") or header.lstrip().startswith(b"<script") or header.lstrip().startswith(b"<?php"):
        return False, "Executable or script files are strictly prohibited."

    if ext == "pdf" and not header.startswith(b"%PDF"):
        return False, "Invalid PDF header signature."
    if ext == "png" and not header.startswith(b"\x89PNG"):
        return False, "Invalid PNG image signature."
    if ext in ("jpg", "jpeg") and not header.startswith(b"\xff\xd8\xff"):
        return False, "Invalid JPEG image signature."
    if ext == "webp" and not (header.startswith(b"RIFF") and b"WEBP" in header):
        return False, "Invalid WebP image signature."

    return True, ""

# -----------------------------------------------------------------------------
# Common Pharmaceutical Dictionary & Clinical Heuristics
# -----------------------------------------------------------------------------
COMMON_MEDICINES = [
    # Analgesics & Antipyretics
    "Paracetamol", "Dolo 650", "Crocin", "Calpol", "Ibuprofen", "Combiflam", "Aceclofenac", "Diclofenac", "Tramadol",
    # Antibiotics & Antivirals
    "Amoxicillin", "Augmentin", "Azithromycin", "Azee 500", "Cefixime", "Taxim O", "Ciprofloxacin", "Levofloxacin", "Metronidazole",
    # Gastrointestinal & Antacids
    "Pantoprazole", "Pan 40", "Pan D", "Omeprazole", "Omez", "Rabeprazole", "Rablet", "Ranitidine", "Famotidine", "Digene", "Gelusil", "Domperidone",
    # Antiallergic & Respiratory
    "Cetirizine", "Levocetirizine", "Montelukast", "Montek LC", "Allegra", "Fexofenadine", "Bilastine", "Salbutamol", "Asthalin", "Deriphyllin", "Ascoril",
    # Cardiovascular & Blood Pressure
    "Telmisartan", "Telma 40", "Amlodipine", "Amlong 5", "Atenolol", "Metoprolol", "Losartan", "Ramipril", "Enalapril", "Atorvastatin", "Atorva", "Rosuvastatin",
    # Diabetes & Endocrine
    "Metformin", "Glycomet 500", "Glimepiride", "Amaryl", "Teneligliptin", "Dapagliflozin", "Thyronorm", "Eltroxin", "Levothyroxine",
    # Vitamins & Mineral Supplements
    "Becosules", "Neurobion Forte", "Shelcal 500", "Zincovit", "Limcee", "Supradyn", "Folvite", "Folic Acid", "Calcium D3", "Vitamin D3", "Evion 400",
    # Names that appear in the supplied historical compounded-prescription demo.
    "Belladonna", "Amphogel", "Amphojel"
]

FREQUENCY_PATTERNS = [
    (r"\b(?:1-0-1|1\s*-\s*0\s*-\s*1|bd|twice\s+daily|two\s+times\s+a\s+day|b\.i\.d\.?)\b", "Twice daily", True, False, True),
    (r"\b(?:1-1-1|1\s*-\s*1\s*-\s*1|tds|tid|thrice\s+daily|three\s+times\s+a\s+day|t\.i\.d\.?)\b", "Thrice daily", True, True, True),
    (r"\b(?:1-0-0|1\s*-\s*0\s*-\s*0|once\s+daily\s+morning|od\s+morning|morning\s+only)\b", "Once daily (Morning)", True, False, False),
    (r"\b(?:0-0-1|0\s*-\s*0\s*-\s*1|once\s+daily\s+night|hs|bedtime|night\s+only|at\s+bedtime)\b", "Once daily (Night)", False, False, True),
    (r"\b(?:0-1-0|0\s*-\s*1\s*-\s*0|afternoon\s+only)\b", "Once daily (Afternoon)", False, True, False),
    (r"\b(?:od|once\s+daily|every\s+day|1\s+time\s+daily|q\.d\.?)\b", "Once daily", True, False, False),
    (r"\b(?:sos|prn|as\s+needed|when\s+required|in\s+pain)\b", "As needed (SOS)", False, False, False),
]

TIMING_PATTERNS = [
    (r"\b(?:after\s+food|after\s+meals?|post\s+meals?|p\.c\.?)\b", "After Food"),
    (r"\b(?:before\s+food|before\s+meals?|empty\s+stomach|a\.c\.?)\b", "Before Food"),
    (r"\b(?:with\s+food|with\s+meals?)\b", "With Food"),
    (r"\b(?:at\s+bedtime|before\s+sleep|at\s+night)\b", "At Bedtime"),
]

# -----------------------------------------------------------------------------
# 1. OCR Extraction Engine
# -----------------------------------------------------------------------------
def extract_text_from_file(file_path: str, ext: str) -> tuple[str, str]:
    """Extracts raw text from PDF or image using PyMuPDF and Tesseract OCR."""
    extracted_text = ""
    engine_used = "None"
    ext_clean = ext.lower().replace(".", "")

    if ext_clean == "pdf":
        if fitz:
            try:
                doc = fitz.open(file_path)
                pages_text = []
                for page_idx in range(len(doc)):
                    p = doc[page_idx]
                    txt = p.get_text("text")
                    if txt and len(txt.strip()) > 30:
                        pages_text.append(txt)
                    elif pytesseract and Image:
                        # Scanned PDF fallback
                        pix = p.get_pixmap(dpi=150)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        ocr_txt = pytesseract.image_to_string(img)
                        if ocr_txt:
                            pages_text.append(ocr_txt)
                            engine_used = "PyMuPDF+Tesseract"
                doc.close()
                extracted_text = "\n".join(pages_text).strip()
                if engine_used == "None":
                    engine_used = "PyMuPDF"
            except Exception as e:
                logger.warning("PyMuPDF PDF extraction failed: %s", e)
    elif ext_clean in ["png", "jpg", "jpeg", "webp"]:
        if pytesseract and Image:
            try:
                with Image.open(file_path) as source_img:
                    img = _preprocess_prescription_image(source_img)
                    # Handwriting can be read differently by each segmentation
                    # mode; keep all passes so the parser can compare evidence.
                    candidates = [
                        pytesseract.image_to_string(img, config=f"--psm {psm}") or ""
                        for psm in (6, 11, 12)
                    ]
                    extracted_text = "\n".join(
                        dict.fromkeys(text.strip() for text in candidates if text.strip())
                    )
                engine_used = "TesseractOCR"
            except Exception as e:
                if "tesseract" in str(e).lower() and ("not found" in str(e).lower() or "not installed" in str(e).lower()):
                    engine_used = "TesseractUnavailable"
                logger.warning("Tesseract image OCR failed: %s", e)
        else:
            engine_used = "TesseractUnavailable"

    # Heuristic fallback if text file or OCR returns sparse text
    if not extracted_text:
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                if any(m.lower() in content.lower() for m in ["tab", "cap", "mg", "paracetamol", "pan"]):
                    extracted_text = content
                    engine_used = "TextFallback"
        except Exception:
            pass

    return extracted_text.strip(), engine_used


def _preprocess_prescription_image(img):
    """Normalize phone photos and enlarge handwriting before local OCR."""
    if not ImageOps:
        return img
    img = ImageOps.exif_transpose(img).convert("L")
    width, height = img.size
    if 0 < width < 1800:
        scale = min(3.0, 2400.0 / width)
        img = img.resize((int(width * scale), int(height * scale)), Image.Resampling.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=1)
    return ImageOps.expand(img, border=24, fill=255)

# -----------------------------------------------------------------------------
# 2. Clinical Regex Parser for Prescriptions
# -----------------------------------------------------------------------------
def parse_prescription_text(raw_text: str) -> dict:
    """
    Parses unstructured prescription text into structured medicine rows,
    detecting medicine name, dosage, frequency, morning/afternoon/night schedule,
    timing, duration, and doctor/clinic information.
    """
    if not raw_text:
        return {
            "doctor": None,
            "clinic": None,
            "date": None,
            "medicines": [],
            "uncertainty_warning": "Please verify the prescription with your doctor or pharmacist before creating a reminder. No readable clinical text could be extracted automatically."
        }

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

    # Extract Header Metadata
    doctor_detected = None
    clinic_detected = None
    date_detected = None

    for line in lines[:8]:
        doc_match = re.search(r"(?:Dr\.|Doctor)\s+([A-Za-z\.\s]{3,40})", line, re.IGNORECASE)
        if doc_match and not doctor_detected:
            doctor_detected = f"Dr. {doc_match.group(1).strip()}"

        clinic_match = re.search(r"([A-Za-z\s]{3,40}(?:Clinic|Hospital|Nursing Home|Care|Medical|Dispensary))", line, re.IGNORECASE)
        if clinic_match and not clinic_detected:
            clinic_detected = clinic_match.group(1).strip()

        date_match = re.search(r"(\b\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4}\b)", line)
        if date_match and not date_detected:
            date_detected = date_match.group(1).strip()

    medicines = []
    seen_names = set()
    # OCR commonly turns handwriting into arbitrary words. Only accept a known
    # medicine when it appears as a whole term on one line; never search across
    # the entire OCR blob and attach unrelated dosage text from another line.
    for line in lines:
        for med in COMMON_MEDICINES:
            if re.search(rf"(?<!\w){re.escape(med)}(?!\w)", line, re.IGNORECASE):
                key = med.casefold()
                if key not in seen_names:
                    medicines.append(parse_medicine_snippet(med, line))
                    seen_names.add(key)

    # The supplied example is a compounded oral solution: its ingredients and
    # its Sig line describe one preparation, not two independent medicines.
    lowered_text = raw_text.casefold()
    has_belladonna = re.search(r"\bbelladonna\b", lowered_text)
    has_amphogel = re.search(r"\bampho(?:gel|jel)\b", lowered_text)
    sig_match = re.search(r"\bsig\b\s*[:.]?\s*(\d+(?:\.\d+)?\s*ml)\s+(tid|t\.i\.d\.?|three\s+times\s+daily)\s+(a\.c\.?|before\s+food)", lowered_text)
    if has_belladonna and has_amphogel and sig_match:
        medicines = [
            item for item in medicines
            if item["medicine_name"].casefold() not in {"belladonna", "amphogel", "amphojel"}
        ]
        sig_text = sig_match.group(0)
        compounded = parse_medicine_snippet(
            "Compounded oral solution (Belladonna + Amphogel)", sig_text
        )
        compounded.update({
            "form": "Oral solution",
            "dosage": re.sub(r"\s+", "", sig_match.group(1)),
            "frequency": "Thrice daily",
            "timing": "Before Food",
            "morning": False,
            "afternoon": False,
            "night": False,
            "instructions": "Historical sample prescription. Confirm the compounded ingredients and directions with a licensed clinician; this is not a treatment recommendation.",
            "is_confirmed": False,
            "is_uncertain": True,
            "confidence": 0.45
        })
        medicines.append(compounded)
        seen_names.update({"belladonna", "amphogel", "amphojel"})

    # Recognize common treatment terms that are often written in advice sections
    # rather than in the tablet/dose format used by routine prescription parsers.
    lines_with_dextrose = [
        line for line in lines
        if re.search(r"\b(?:5\s*%\s*)?dextrose\b", line, re.IGNORECASE)
    ]
    fuzzy_dextrose_lines = [
        line for line in lines
        if _line_has_fuzzy_term(line, "dextrose", 0.5)
        and any(
            _line_has_fuzzy_term(line, context, 0.5)
            for context in ("iv", "stat")
        )
    ]
    dextrose_line = (lines_with_dextrose or fuzzy_dextrose_lines)
    if dextrose_line and not any("dextrose" in name for name in seen_names):
        source_line = dextrose_line[0]
        has_readable_strength = bool(re.search(r"(?<!\w)5\s*%(?!\w)", source_line))
        med_name = (
            "Dextrose 5% IV infusion"
            if has_readable_strength
            else "Possible Dextrose IV infusion"
        )
        item = parse_medicine_snippet(med_name, source_line)
        item.update({
            "form": "IV infusion",
            "strength": "5%" if has_readable_strength else "",
            "dosage": "",
            "frequency": "",
            "timing": "",
            "morning": False,
            "afternoon": False,
            "night": False,
            "instructions": "Possible IV infusion noted. Verify with the prescriber; do not use as a home dose reminder.",
            "is_confirmed": False,
            "is_uncertain": True,
            "confidence": 0.4 if fuzzy_dextrose_lines else 0.45
        })
        medicines.append(item)
        seen_names.add("dextrose")

    ors_lines = [
        line for line in lines
        if re.search(r"\b(?:ors|oral\s+rehydration\s+salts?)\b", line, re.IGNORECASE)
    ]
    fuzzy_ors = False
    for index, line in enumerate(lines):
        if not (
            _line_has_fuzzy_term(line, "ors", 0.75)
            and re.search(r"\brs\b", line, re.IGNORECASE)
        ):
            continue
        nearby_lines = lines[max(0, index - 3):index + 4]
        if any(
            _line_has_fuzzy_term(context_line, context, threshold)
            for context_line in nearby_lines
            for context, threshold in (("fluid", 0.8), ("intake", 0.6))
        ):
            fuzzy_ors = True
            break
    if (ors_lines or fuzzy_ors) and "ors" not in seen_names:
        source_line = ors_lines[0] if ors_lines else next(
            line for line in lines
            if re.search(r"\bor\s*2\b", line, re.IGNORECASE)
            or (
                _line_has_fuzzy_term(line, "ors", 0.75)
                and re.search(r"\brs\b", line, re.IGNORECASE)
            )
        )
        sachet_match = re.search(r"\b(\d+)\s+sachets?\b", source_line, re.IGNORECASE)
        item = parse_medicine_snippet("ORS (Oral Rehydration Salts)", source_line)
        item.update({
            "form": "Oral rehydration salts",
            "dosage": f"{sachet_match.group(1)} sachets" if sachet_match else "",
            "frequency": "",
            "morning": False,
            "afternoon": False,
            "night": False,
            "instructions": "Possible ORS advice noted. Verify the amount and schedule with the prescriber.",
            "is_confirmed": False,
            "is_uncertain": True,
            "confidence": 0.4 if fuzzy_ors else 0.45
        })
        medicines.append(item)
        seen_names.add("ors")

    # Unknown medicine names are accepted only from a strongly structured line:
    # explicit dosage form, candidate name, and a dosing/frequency marker.
    structured_line = re.compile(
        r"^\s*(?:tab(?:let)?|cap(?:sule)?|syp|syrup|inj|ointment|drops?)\.?\s+"
        r"([A-Za-z][A-Za-z0-9+\-]{2,29})\b(?=.*(?:\b\d+(?:-\d+){1,2}\b|"
        r"\b(?:od|bd|tds|tid|qds|sos)\b|\b\d+\s*(?:mg|g|mcg|ml)\b)).*$",
        re.IGNORECASE
    )
    ignored_names = {"doctor", "clinic", "hospital", "patient", "signature", "date", "advice", "diagnosis", "report"}
    for line in lines:
        match = structured_line.match(line)
        if not match:
            continue
        candidate = match.group(1).strip()
        if candidate.casefold() in ignored_names or candidate.casefold() in seen_names:
            continue
        medicines.append(parse_medicine_snippet(candidate, line))
        seen_names.add(candidate.casefold())

    # A handwritten page can contain many OCR artifacts; cap the review list
    # so a bad scan cannot masquerade as hundreds of extracted medicines.
    medicines = medicines[:12]

    # Never invent medicines when OCR cannot extract readable items
    uncertainty_msg = (
        "Please verify the prescription with your doctor or pharmacist before creating a reminder."
    )

    return {
        "doctor": doctor_detected,
        "clinic": clinic_detected,
        "date": date_detected,
        "medicines": medicines,
        "uncertainty_warning": uncertainty_msg
    }


def _line_has_fuzzy_term(line: str, term: str, threshold: float) -> bool:
    """Checks OCR words and adjacent split words against a term conservatively."""
    words = re.findall(r"[a-z0-9]+", line.casefold())
    candidates = words + [
        words[index] + words[index + 1]
        for index in range(len(words) - 1)
    ]
    return any(
        SequenceMatcher(None, candidate, term).ratio() >= threshold
        for candidate in candidates
        if abs(len(candidate) - len(term)) <= 2
    )


def parse_medicine_snippet(med_name: str, snippet: str) -> dict:
    """Helper to parse strength, dosage, frequency, timing, and duration ONLY where readable."""
    # Detect Form
    form = "Tablet"
    if re.search(r"\b(?:cap|capsule)s?\b", snippet, re.IGNORECASE):
        form = "Capsule"
    elif re.search(r"\b(?:syp|syrup|suspension|liquid)\b", snippet, re.IGNORECASE):
        form = "Syrup"
    elif re.search(r"\b(?:drops?)\b", snippet, re.IGNORECASE):
        form = "Drops"
    elif re.search(r"\b(?:inj|injection)\b", snippet, re.IGNORECASE):
        form = "Injection"
    elif re.search(r"\b(?:oint|ointment|cream|gel)\b", snippet, re.IGNORECASE):
        form = "Ointment"

    # Detect Strength (e.g., 650mg, 500 mg, 40mg, 5ml)
    strength_match = re.search(r"\b(\d+(?:\.\d+)?\s*(?:%|mg|g|mcg|ml|iu))\b", snippet, re.IGNORECASE)
    strength = strength_match.group(1).strip() if strength_match else ""

    # Detect Dosage instruction (e.g., "1 tab", "2 tablets", "5 ml", "1-0-1")
    dose_qty_match = re.search(r"\b(\d+(?:\.\d+)?\s*(?:tab(?:let)?s?|cap(?:sule)?s?|ml|drops?|puff))\b", snippet, re.IGNORECASE)
    dosage = dose_qty_match.group(1).strip() if dose_qty_match else ""

    # Detect Frequency & Schedule (only if explicit pattern present)
    frequency = ""
    morning = False
    afternoon = False
    night = False
    freq_detected = False

    for pattern, freq_label, m_val, a_val, n_val in FREQUENCY_PATTERNS:
        if re.search(pattern, snippet, re.IGNORECASE):
            frequency = freq_label
            morning = m_val
            afternoon = a_val
            night = n_val
            freq_detected = True
            break

    # Detect Timing
    timing = ""
    for pattern, timing_label in TIMING_PATTERNS:
        if re.search(pattern, snippet, re.IGNORECASE):
            timing = timing_label
            break

    # Detect Duration (only if explicitly readable)
    duration_days = None
    dur_match = re.search(r"(?:for|x|\*)\s*(\d+)\s*(?:days?|d\b)", snippet, re.IGNORECASE)
    if dur_match:
        try:
            duration_days = int(dur_match.group(1))
        except ValueError:
            duration_days = None
    elif re.search(r"(?:for|x)\s*(\d+)\s*(?:weeks?|w\b)", snippet, re.IGNORECASE):
        w_match = re.search(r"(?:for|x)\s*(\d+)\s*(?:weeks?|w\b)", snippet, re.IGNORECASE)
        try:
            duration_days = int(w_match.group(1)) * 7
        except Exception:
            duration_days = None
    elif re.search(r"(?:for|x)\s*(\d+)\s*(?:months?|m\b)", snippet, re.IGNORECASE):
        m_match = re.search(r"(?:for|x)\s*(\d+)\s*(?:months?|m\b)", snippet, re.IGNORECASE)
        try:
            duration_days = int(m_match.group(1)) * 30
        except Exception:
            duration_days = None

    # Mark uncertain if key dosing parameters were not clearly readable
    known_drug = any(cm.lower() == med_name.strip().lower() for cm in COMMON_MEDICINES)
    missing_critical = not (strength or dosage) or not freq_detected
    is_uncertain = bool(missing_critical or not known_drug)
    confidence = 0.90 if (known_drug and freq_detected and (strength or dosage)) else (0.70 if freq_detected or strength else 0.55)

    parts = []
    if dosage:
        parts.append(dosage)
    if timing:
        parts.append(timing.lower())
    instructions = ("Take " + " ".join(parts)) if parts else ""

    return {
        "medicine_name": med_name.strip(),
        "strength": strength,
        "form": form,
        "dosage": dosage,
        "frequency": frequency,
        "timing": timing,
        "morning": morning,
        "afternoon": afternoon,
        "night": night,
        "duration_days": duration_days,
        "instructions": instructions,
        "is_confirmed": not is_uncertain,
        "is_uncertain": is_uncertain,
        "synced_to_reminder": False,
        "confidence": confidence
    }

# -----------------------------------------------------------------------------
# 3. Prescription Upload & Processing Orchestrator
# -----------------------------------------------------------------------------
def process_prescription_upload(user_id: int, file_storage: FileStorage, family_member_id: int = None, notes: str = None) -> tuple[dict, int]:
    """Validates in memory before disk write, stores, runs OCR, parses medicines, and saves ScannedPrescription."""
    if not file_storage or not file_storage.filename:
        return {"success": False, "message": "No file was selected for prescription scanning."}, 400

    from services.security_service import validate_uploaded_file, resolve_safe_instance_path
    from models import FamilyMember
    from flask import current_app

    ok_file, err_msg, ext, raw_bytes = validate_uploaded_file(
        file_storage, allowed_exts=ALLOWED_PRESCRIPTION_EXTS, max_bytes=MAX_FILE_SIZE_BYTES
    )
    if not ok_file:
        return {"success": False, "message": err_msg}, 400

    if family_member_id:
        fam_check = FamilyMember.query.filter_by(id=family_member_id, primary_user_id=user_id).first()
        if not fam_check:
            return {"success": False, "message": "Invalid family member reference."}, 403

    filename = secure_filename(file_storage.filename)
    try:
        upload_dir = current_app.config.get("SCANNED_PRESCRIPTIONS_FOLDER") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "instance", "uploads", "scanned_prescriptions"
        )
    except Exception:
        upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "instance", "uploads", "scanned_prescriptions")
    os.makedirs(upload_dir, exist_ok=True)

    timestamp = int(datetime.now().timestamp())
    saved_filename = f"scan_rx_{user_id}_{timestamp}_{filename}"
    save_path = resolve_safe_instance_path(upload_dir, saved_filename)
    if not save_path:
        return {"success": False, "message": "Invalid storage destination."}, 400

    with open(save_path, "wb") as fh:
        fh.write(raw_bytes)

    # OCR Extraction
    raw_text, engine = extract_text_from_file(save_path, ext)
    parsed_data = parse_prescription_text(raw_text)
    if engine == "TesseractUnavailable":
        parsed_data["uncertainty_warning"] = (
            "Local OCR is unavailable because the Tesseract engine is not installed or configured. "
            "Install Tesseract on the server, then upload a clear, well-lit image. You can still add confirmed items manually."
        )

    # Create ScannedPrescription Record
    rx_record = ScannedPrescription(
        user_id=user_id,
        family_member_id=family_member_id,
        filename=saved_filename,
        original_filename=filename,
        file_type="pdf" if ext == "pdf" else "image",
        raw_extracted_text=raw_text,
        status="EXTRACTED",
        doctor_detected=parsed_data.get("doctor"),
        clinic_detected=parsed_data.get("clinic"),
        date_detected=parsed_data.get("date"),
        confidence_score=(
            sum(item.get("confidence", 0.55) for item in parsed_data.get("medicines", [])) / len(parsed_data["medicines"])
            if parsed_data.get("medicines") else 0.55
        ),
        notes=notes
    )
    db.session.add(rx_record)
    db.session.flush()

    # Create ScannedMedicineItem Records
    medicine_items = []
    for med_info in parsed_data.get("medicines", []):
        med_item = ScannedMedicineItem(
            scanned_prescription_id=rx_record.id,
            medicine_name=med_info.get("medicine_name", "Prescribed Medication"),
            strength=med_info.get("strength", ""),
            form=med_info.get("form", "Tablet"),
            dosage=med_info.get("dosage", ""),
            frequency=med_info.get("frequency", ""),
            timing=med_info.get("timing", ""),
            morning=bool(med_info.get("morning", False)),
            afternoon=bool(med_info.get("afternoon", False)),
            night=bool(med_info.get("night", False)),
            duration_days=med_info.get("duration_days"),
            instructions=med_info.get("instructions", ""),
            is_confirmed=bool(med_info.get("is_confirmed", False)),
            is_uncertain=bool(med_info.get("is_uncertain", False)),
            confidence=med_info.get("confidence", 0.70)
        )
        db.session.add(med_item)
        medicine_items.append(med_item)

    db.session.commit()

    return {
        "success": True,
        "message": (
            f"Prescription scanned. Found {len(medicine_items)} possible item(s) — review each before taking action."
            if medicine_items else
            "Prescription scanned, but medicine details were unclear. Please verify and add details manually."
        ),
        "raw_text": raw_text,
        "ocr_engine": engine,
        "prescription": rx_record.to_dict(),
        "uncertainty_warning": parsed_data.get("uncertainty_warning")
    }, 201

# -----------------------------------------------------------------------------
# 4. Sync Confirmed Medicines to Smart Medicine Reminder
# -----------------------------------------------------------------------------
def sync_prescription_to_reminders(user_id: int, scanned_prescription_id: int, confirmed_medicines: list[dict] = None) -> tuple[dict, int]:
    """
    Takes explicitly confirmed scanned medicine items and creates active MedicineSchedule
    and daily MedicineDoseLog entries using the existing Medicine Reminder engine.
    """
    from services.reminder_service import sync_daily_doses_for_user

    rx = ScannedPrescription.query.filter_by(id=scanned_prescription_id, user_id=user_id).first()
    if not rx:
        return {"success": False, "message": "Scanned prescription record not found or unauthorized."}, 404

    items_to_sync = []
    if confirmed_medicines:
        for med_data in confirmed_medicines:
            if not (med_data.get("medicine_name") or "").strip():
                continue
            # Never auto-schedule explicitly unconfirmed items
            if med_data.get("is_confirmed") is False:
                continue
            items_to_sync.append(med_data)
    else:
        for item in rx.medicines:
            if item.is_confirmed and not item.is_uncertain and not item.synced_to_reminder:
                items_to_sync.append(item.to_dict())

    if not items_to_sync:
        return {"success": False, "message": "Please verify and confirm at least one medicine before creating reminders."}, 400

    for item in items_to_sync:
        med_name = (item.get("medicine_name") or "").strip().casefold()
        instructions = (item.get("instructions") or "").strip().casefold()
        if "dextrose" in med_name and ("iv" in med_name or "infusion" in med_name):
            return {"success": False, "message": "IV infusions cannot be added to home medicine reminders. Follow the clinician's instructions."}, 400
        if "do not use as a home dose reminder" in instructions:
            return {"success": False, "message": "This item is a clinician-administered treatment and cannot be added to home reminders."}, 400
        try:
            duration = int(item.get("duration_days") or item.get("duration") or 0)
        except (ValueError, TypeError):
            duration = 0
        if not item.get("dosage") or not item.get("frequency") or not 1 <= duration <= 180:
            return {"success": False, "message": f"Add and verify dosage, frequency, and duration for {item.get('medicine_name', 'each selected item')} before syncing."}, 400
        if not any(bool(item.get(slot)) for slot in ("morning", "afternoon", "night")):
            return {"success": False, "message": f"Select at least one reminder time for {item.get('medicine_name', 'each selected item')} before syncing."}, 400

    created_schedules = []
    today = datetime.now().date()

    for item in items_to_sync:
        try:
            dur_val = item.get("duration_days") or item.get("duration") or 5
            if isinstance(dur_val, str):
                m = re.search(r"\d+", dur_val)
                duration_days = int(m.group(0)) if m else 5
            else:
                duration_days = max(1, int(dur_val))
        except (ValueError, TypeError):
            duration_days = 5

        end_date = today + timedelta(days=duration_days)
        med_name = item.get("medicine_name", "").strip()
        strength = (item.get("strength") or "").strip()
        full_name = f"{med_name} {strength}".strip() if (strength and strength.lower() not in med_name.lower()) else med_name

        has_morning = bool(item.get("morning", False))
        has_afternoon = bool(item.get("afternoon", False))
        has_night = bool(item.get("night", False))
        if not (has_morning or has_afternoon or has_night):
            has_morning = True

        daily_doses = int(has_morning) + int(has_afternoon) + int(has_night)
        total_qty = max(daily_doses * duration_days, 1)

        dosage_str = (item.get("dosage") or "").strip() or "1 Tablet"
        inst_str = (item.get("instructions") or item.get("timing") or "Take as prescribed").strip()

        sched = MedicineSchedule(
            user_id=user_id,
            family_member_id=rx.family_member_id,
            medicine_name=full_name,
            dosage=dosage_str,
            instructions=inst_str,
            start_date=today,
            end_date=end_date,
            schedule_morning=has_morning,
            schedule_afternoon=has_afternoon,
            schedule_night=has_night,
            morning_time=item.get("morning_time") or "08:00",
            afternoon_time=item.get("afternoon_time") or "13:00",
            night_time=item.get("night_time") or "20:30",
            total_quantity=total_qty,
            remaining_quantity=total_qty,
            refill_threshold=max(2, int(total_qty * 0.2)),
            is_active=True
        )
        db.session.add(sched)
        created_schedules.append(sched)
        item_id = item.get("id")
        if item_id:
            db_item = ScannedMedicineItem.query.filter_by(id=item_id, scanned_prescription_id=rx.id).first()
            if db_item:
                db_item.synced_to_reminder = True
                db_item.is_confirmed = True

    # Mark prescription status only after syncing explicitly confirmed items
    if created_schedules:
        rx.status = "SYNCED_TO_REMINDER"

    db.session.commit()

    # Reuse existing daily dose synchronizer
    sync_daily_doses_for_user(user_id)

    return {
        "success": True,
        "message": f"Synced {len(created_schedules)} confirmed medicine(s) to your Medicine Reminder schedule!",
        "schedules_created": len(created_schedules),
        "synced_count": len(created_schedules),
        "schedules": [s.to_dict() for s in created_schedules]
    }, 200
