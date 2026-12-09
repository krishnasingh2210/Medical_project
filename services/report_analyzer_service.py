"""
MediNear AI 5.0 — AI Medical Report Analyzer Service (services/report_analyzer_service.py)
Extracts, structures, analyzes, and explains medical laboratory test reports.
Technologies: PyMuPDF for text extraction, Tesseract OCR for scans, clinical regex parsing,
laboratory reference range evaluation, terminology simplification, and timeline tracking.
"""

import os
import re
import json
import logging
from datetime import datetime, date
from werkzeug.utils import secure_filename

# Configure PyMuPDF
try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        fitz = None

# Configure Tesseract OCR
try:
    import pytesseract
    from PIL import Image, ImageOps, ImageFilter
    # Standard Windows install path check
    if os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    elif os.path.exists(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"
except ImportError:
    pytesseract = None
    Image = None
    ImageOps = None
    ImageFilter = None

from models import (
    db, MedicalReport, MedicalReportResult, User, FamilyMember, get_utc_now
)

logger = logging.getLogger("medinear.reports")

ALLOWED_REPORT_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
MAX_REPORT_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

# -----------------------------------------------------------------------------
# Clinical Knowledge Base of Diagnostic Biomarkers & Reference Ranges
# -----------------------------------------------------------------------------
LAB_BIOMARKER_REGISTRY = {
    # 1. Hematology (Complete Blood Count - CBC)
    "hemoglobin": {
        "display_name": "Hemoglobin (Hb)",
        "category": "Hematology",
        "aliases": ["hemoglobin", "haemoglobin", "hb%", "hb"],
        "exclude": ["glycated", "glycosylated", "hba1c", "a1c", "mean corpuscular", "mchc", "mch", "mcv", "urine", "fetal", "reticulocyte"],
        "unit": "g/dL",
        "default_min": 12.0,
        "default_max": 17.0,
        "explanation": "Hemoglobin is the vital iron-rich protein in red blood cells that transports oxygen from your lungs to the rest of your body.",
        "low_hint": "Low levels may reflect anemia, iron deficiency, or chronic fatigue. Diet rich in leafy greens and iron may be advised.",
        "high_hint": "High levels may reflect dehydration, smoking, or elevated red cell mass."
    },
    "hematocrit": {
        "display_name": "Hematocrit (PCV)",
        "category": "Hematology",
        "aliases": ["packed cell volume", "hematocrit", "haematocrit", "pcv", "hct"],
        "unit": "%",
        "default_min": 36.0,
        "default_max": 50.0,
        "explanation": "Hematocrit (PCV) measures the percentage volume of your blood occupied by red blood cells.",
        "low_hint": "Low PCV often parallels low hemoglobin and anemia.",
        "high_hint": "Elevated PCV can occur in dehydration or erythrocytosis."
    },
    "wbc": {
        "display_name": "White Blood Cell Count (WBC)",
        "category": "Hematology",
        "aliases": ["total leukocyte count", "total leucocyte count", "white blood cell count", "white blood cells", "leukocyte count", "leucocyte count", "tlc", "wbc"],
        "exclude": ["differential", "dlc", "neutrophil", "lymphocyte"],
        "unit": "/cumm",
        "default_min": 4000.0,
        "default_max": 11000.0,
        "explanation": "White blood cells form the cornerstone of your immune system, fighting off bacterial, viral, and inflammatory challenges.",
        "low_hint": "Lower counts can suggest viral exposure, immune suppression, or bone marrow suppression.",
        "high_hint": "Elevated counts typically occur in response to bacterial infection, bodily inflammation, or physical stress."
    },
    "platelets": {
        "display_name": "Platelet Count",
        "category": "Hematology",
        "aliases": ["platelet count", "platelets", "thrombocytes", "plt"],
        "exclude": ["mean platelet", "mpv", "distribution", "pdw", "plateletcrit", "pct"],
        "unit": "Lakhs/cumm",
        "default_min": 1.5,
        "default_max": 4.5,
        "explanation": "Platelets are specialized cell fragments essential for forming blood clots and stopping bleeding after injury.",
        "low_hint": "Low platelets (thrombocytopenia) can cause easy bruising or bleeding; common in dengue or viral infections.",
        "high_hint": "Elevated platelets (thrombocytosis) can arise from reactive inflammation, tissue recovery, or iron deficiency."
    },
    "rbc": {
        "display_name": "Red Blood Cell Count (RBC)",
        "category": "Hematology",
        "aliases": ["total rbc count", "red blood cell count", "erythrocyte count", "rbc count", "rbc"],
        "exclude": ["nucleated", "nrbc", "morphology", "urine", "rdw"],
        "unit": "million/uL",
        "default_min": 4.0,
        "default_max": 5.8,
        "explanation": "Red blood cells carry oxygen throughout tissues and transport carbon dioxide back to the lungs.",
        "low_hint": "Associated with anemia or nutritional deficiencies.",
        "high_hint": "Can occur with dehydration or living at high altitude."
    },
    "mcv": {
        "display_name": "MCV (Mean Corpuscular Volume)",
        "category": "Hematology",
        "aliases": ["mean corpuscular volume", "mcv"],
        "unit": "fL",
        "default_min": 80.0,
        "default_max": 100.0,
        "explanation": "MCV measures the average size of individual red blood cells to help classify types of anemia.",
        "low_hint": "Microcytic (small) cells often suggest iron deficiency or thalassemia trait.",
        "high_hint": "Macrocytic (large) cells may reflect Vitamin B12 or folate deficiency."
    },
    "mch": {
        "display_name": "MCH (Mean Corpuscular Hemoglobin)",
        "category": "Hematology",
        "aliases": ["mean corpuscular hemoglobin", "mch"],
        "exclude": ["concentration", "mchc"],
        "unit": "pg",
        "default_min": 27.0,
        "default_max": 33.0,
        "explanation": "MCH reflects the average amount of oxygen-carrying hemoglobin inside each red blood cell.",
        "low_hint": "Lower MCH is commonly associated with iron deficiency anemia.",
        "high_hint": "Elevated MCH can occur alongside vitamin B12 or folate deficiency."
    },
    "mchc": {
        "display_name": "MCHC",
        "category": "Hematology",
        "aliases": ["mean corpuscular hemoglobin concentration", "mchc"],
        "unit": "g/dL",
        "default_min": 31.5,
        "default_max": 36.0,
        "explanation": "MCHC indicates the average concentration of hemoglobin relative to the size of the red blood cell.",
        "low_hint": "Low MCHC (hypochromia) is frequently seen in iron deficiency.",
        "high_hint": "Slightly elevated MCHC can be seen in spherocytosis or technical hemolysis."
    },
    "esr": {
        "display_name": "Erythrocyte Sedimentation Rate (ESR)",
        "category": "Hematology",
        "aliases": ["esr", "erythrocyte sedimentation rate"],
        "unit": "mm/hr",
        "default_min": 0.0,
        "default_max": 20.0,
        "explanation": "ESR is a general diagnostic marker that measures the rate at which red cells settle, indicating bodily inflammation.",
        "low_hint": "Normal physiological baseline.",
        "high_hint": "Elevated ESR indicates systemic inflammation, infection, or connective tissue responses."
    },

    # 2. Glycemic / Blood Sugar & Diabetes
    "fasting_blood_sugar": {
        "display_name": "Fasting Blood Glucose (FBS)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["fasting blood sugar", "fasting blood glucose", "fbs", "glucose fasting", "sugar fasting"],
        "unit": "mg/dL",
        "default_min": 70.0,
        "default_max": 100.0,
        "explanation": "Fasting blood sugar measures plasma glucose after an overnight fast of at least 8 to 10 hours.",
        "low_hint": "Hypoglycemia (under 70 mg/dL) can trigger shakiness, sweating, or dizziness.",
        "high_hint": "Values between 100-125 mg/dL suggest prediabetes; 126 mg/dL or higher on repeat tests indicates diabetes."
    },
    "ppbs": {
        "display_name": "Post Prandial Blood Glucose (PPBS)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["post prandial blood sugar", "post prandial glucose", "ppbs", "glucose post prandial", "sugar pp"],
        "unit": "mg/dL",
        "default_min": 70.0,
        "default_max": 140.0,
        "explanation": "PPBS measures your blood glucose exactly 2 hours after a meal, evaluating how efficiently your body clears dietary carbohydrates.",
        "low_hint": "Rarely observed; may indicate excessive insulin or reactive hypoglycemia.",
        "high_hint": "Values above 140 mg/dL indicate impaired glucose tolerance or diabetic response."
    },
    "random_blood_sugar": {
        "display_name": "Random Blood Glucose (RBS)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["random blood sugar", "random blood glucose", "blood glucose random", "rbs"],
        "unit": "mg/dL",
        "default_min": 70.0,
        "default_max": 140.0,
        "explanation": "Random blood glucose measures blood sugar at any time of day regardless of when you last ate.",
        "low_hint": "Low glucose (<70 mg/dL) may cause dizziness or sweating.",
        "high_hint": "Values >= 200 mg/dL with symptoms suggest diabetes mellitus requiring medical review."
    },
    "hba1c": {
        "display_name": "HbA1c (Glycated Hemoglobin)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["glycated hemoglobin", "glycosylated hemoglobin", "hba1c", "hb a1c", "a1c"],
        "exclude": ["prediabetes", "indicates", "estimated average"],
        "unit": "%",
        "default_min": 4.0,
        "default_max": 5.6,
        "explanation": "HbA1c provides a reliable 3-month average of your blood sugar levels by measuring sugar bound to red blood cell hemoglobin.",
        "low_hint": "Generally optimal glycemic baseline.",
        "high_hint": "5.7% to 6.4% indicates prediabetes; 6.5% or higher reflects diabetes mellitus requiring clinical attention."
    },

    # 3. Lipid Profile & Heart Health
    "total_cholesterol": {
        "display_name": "Total Cholesterol",
        "category": "Lipid Profile",
        "aliases": ["total cholesterol", "serum cholesterol", "cholesterol total", "cholesterol, total"],
        "exclude": ["ratio", "hdl", "ldl", "vldl"],
        "unit": "mg/dL",
        "default_min": 125.0,
        "default_max": 200.0,
        "explanation": "Total cholesterol quantifies all cholesterol circulating in your bloodstream, including beneficial and atherogenic fractions.",
        "low_hint": "Very low values are uncommon, occasionally seen in severe malnutrition or hyperthyroidism.",
        "high_hint": "Values above 200 mg/dL can accelerate arterial plaque accumulation; diet and cardio fitness are recommended."
    },
    "triglycerides": {
        "display_name": "Serum Triglycerides",
        "category": "Lipid Profile",
        "aliases": ["serum triglycerides", "triglycerides", "triglyceride", "tg"],
        "exclude": ["ratio"],
        "unit": "mg/dL",
        "default_min": 50.0,
        "default_max": 150.0,
        "explanation": "Triglycerides are the primary form of fat stored in your body, derived from surplus dietary calories, sugars, and carbohydrates.",
        "low_hint": "Healthy low cardiovascular baseline.",
        "high_hint": "Elevated triglycerides are linked to metabolic syndrome, high carb intake, or fatty liver."
    },
    "hdl_cholesterol": {
        "display_name": "HDL Cholesterol (Good)",
        "category": "Lipid Profile",
        "aliases": ["hdl cholesterol", "high density lipoprotein", "cholesterol hdl", "hdl"],
        "exclude": ["non-hdl", "non hdl", "nonhdl", "ratio", "chol/hdl", "ldl/hdl"],
        "unit": "mg/dL",
        "default_min": 40.0,
        "default_max": 65.0,
        "explanation": "High-Density Lipoprotein (HDL) acts as vascular scavengers, carrying excess cholesterol from arteries back to the liver for excretion.",
        "low_hint": "Low HDL (under 40 mg/dL) increases cardiovascular risk. Regular aerobic exercise helps raise it.",
        "high_hint": "Higher levels (>50-60 mg/dL) provide cardiovascular protection."
    },
    "ldl_cholesterol": {
        "display_name": "LDL Cholesterol (Bad)",
        "category": "Lipid Profile",
        "aliases": ["ldl cholesterol", "low density lipoprotein", "calculated ldl", "cholesterol ldl", "ldl"],
        "exclude": ["vldl", "ratio", "ldl/hdl"],
        "unit": "mg/dL",
        "default_min": 50.0,
        "default_max": 100.0,
        "explanation": "Low-Density Lipoprotein (LDL) deposits excess cholesterol inside blood vessel walls, potentially leading to arterial narrowing.",
        "low_hint": "Favorable cardiovascular baseline.",
        "high_hint": "Values over 100-130 mg/dL warrant clinical review, reduced saturated fats, and lifestyle modifications."
    },
    "vldl_cholesterol": {
        "display_name": "VLDL Cholesterol",
        "category": "Lipid Profile",
        "aliases": ["vldl cholesterol", "very low density lipoprotein", "vldl"],
        "unit": "mg/dL",
        "default_min": 5.0,
        "default_max": 30.0,
        "explanation": "VLDL transports triglycerides through the bloodstream and contributes to arterial plaque if elevated.",
        "low_hint": "Within healthy metabolic limits.",
        "high_hint": "Elevated VLDL often accompanies raised triglycerides."
    },

    # 4. Renal Function (Kidneys / KFT / RFT)
    "creatinine": {
        "display_name": "Serum Creatinine",
        "category": "Renal Function",
        "aliases": ["serum creatinine", "s. creatinine", "sr. creatinine", "sr creatinine", "creatinine"],
        "exclude": ["urine", "clearance", "egfr", "ratio"],
        "unit": "mg/dL",
        "default_min": 0.6,
        "default_max": 1.2,
        "explanation": "Creatinine is a waste byproduct of muscle breakdown cleanly filtered by healthy kidneys into the urine.",
        "low_hint": "May occur in low muscle mass, advanced age, or low dietary protein.",
        "high_hint": "Elevated creatinine points to reduced kidney filtration; require hydration check and nephrological review."
    },
    "bun": {
        "display_name": "Blood Urea Nitrogen (BUN)",
        "category": "Renal Function",
        "aliases": ["blood urea nitrogen", "serum bun", "bun"],
        "unit": "mg/dL",
        "default_min": 7.0,
        "default_max": 20.0,
        "explanation": "BUN reflects the nitrogen portion of urea produced by liver protein metabolism and cleared by the kidneys.",
        "low_hint": "Can reflect low-protein diet or high fluid intake.",
        "high_hint": "Elevations suggest dehydration, high-protein intake, or impaired renal excretion."
    },
    "blood_urea": {
        "display_name": "Blood Urea",
        "category": "Renal Function",
        "aliases": ["blood urea", "serum urea", "urea"],
        "exclude": ["nitrogen", "bun", "urine"],
        "unit": "mg/dL",
        "default_min": 15.0,
        "default_max": 40.0,
        "explanation": "Urea is formed in the liver from protein metabolism and eliminated through renal filtration.",
        "low_hint": "Can reflect low-protein diet or high fluid intake.",
        "high_hint": "Elevations above 40 mg/dL suggest dehydration or reduced renal clearance."
    },
    "uric_acid": {
        "display_name": "Serum Uric Acid",
        "category": "Renal Function",
        "aliases": ["serum uric acid", "s. uric acid", "uric acid"],
        "exclude": ["urine"],
        "unit": "mg/dL",
        "default_min": 3.5,
        "default_max": 7.2,
        "explanation": "Uric acid is generated from purine breakdown in foods (red meat, seafood, legumes) and excreted through kidneys.",
        "low_hint": "Uncommon, rarely of clinical concern.",
        "high_hint": "High uric acid can form urate crystals leading to joint pain (gout) or kidney stones."
    },

    # 5. Liver Function (LFT)
    "sgot_ast": {
        "display_name": "SGOT / AST (Aspartate Aminotransferase)",
        "category": "Liver Function",
        "aliases": ["aspartate aminotransferase", "aspartate transaminase", "sgot (ast)", "ast (sgot)", "sgot/ast", "sgot", "ast"],
        "exclude": ["ratio"],
        "unit": "U/L",
        "default_min": 10.0,
        "default_max": 40.0,
        "explanation": "SGOT is an enzyme found in liver cells, heart, and muscle tissue that spills into blood during tissue stress.",
        "low_hint": "Standard physiological baseline.",
        "high_hint": "Elevations can reflect liver inflammation, fatty liver, alcohol stress, or muscular exertion."
    },
    "sgpt_alt": {
        "display_name": "SGPT / ALT (Alanine Aminotransferase)",
        "category": "Liver Function",
        "aliases": ["alanine aminotransferase", "alanine transaminase", "sgpt (alt)", "alt (sgpt)", "sgpt/alt", "sgpt", "alt"],
        "exclude": ["ratio"],
        "unit": "U/L",
        "default_min": 10.0,
        "default_max": 45.0,
        "explanation": "SGPT is concentrated primarily within liver cells and is a sensitive indicator of liver injury or inflammation.",
        "low_hint": "Healthy liver function.",
        "high_hint": "Elevated SGPT indicates hepatic inflammation, medication impact, or metabolic fatty liver."
    },
    "alkaline_phosphatase": {
        "display_name": "Alkaline Phosphatase (ALP)",
        "category": "Liver Function",
        "aliases": ["alkaline phosphatase", "alp"],
        "unit": "U/L",
        "default_min": 40.0,
        "default_max": 130.0,
        "explanation": "ALP is an enzyme originating primarily in liver bile ducts and bone tissue.",
        "low_hint": "Rarely clinically concerning.",
        "high_hint": "Elevated ALP may indicate bile duct sluggishness or increased bone turnover."
    },
    "total_bilirubin": {
        "display_name": "Total Bilirubin",
        "category": "Liver Function",
        "aliases": ["total bilirubin", "serum bilirubin total", "bilirubin total", "bilirubin, total"],
        "exclude": ["direct", "indirect", "conjugated", "unconjugated", "urine"],
        "unit": "mg/dL",
        "default_min": 0.2,
        "default_max": 1.2,
        "explanation": "Bilirubin is a yellowish bile pigment formed from natural breakdown of old red blood cells processed by the liver.",
        "low_hint": "Normal clinical baseline.",
        "high_hint": "Elevated bilirubin causes jaundice (yellowing of eyes and skin); requires prompt liver/gallbladder evaluation."
    },
    "direct_bilirubin": {
        "display_name": "Direct Bilirubin",
        "category": "Liver Function",
        "aliases": ["direct bilirubin", "bilirubin direct", "conjugated bilirubin"],
        "unit": "mg/dL",
        "default_min": 0.0,
        "default_max": 0.3,
        "explanation": "Direct (conjugated) bilirubin has already been processed by the liver for excretion in bile.",
        "low_hint": "Normal physiological level.",
        "high_hint": "Raised direct bilirubin warrants evaluation of liver or bile duct outflow."
    },
    "total_protein": {
        "display_name": "Total Protein",
        "category": "Liver Function",
        "aliases": ["total protein", "serum total protein", "protein total"],
        "exclude": ["urine", "ratio"],
        "unit": "g/dL",
        "default_min": 6.4,
        "default_max": 8.3,
        "explanation": "Total protein measures albumin and globulin proteins vital for nutrition, immunity, and fluid balance.",
        "low_hint": "May reflect reduced dietary protein, liver synthesis decline, or loss.",
        "high_hint": "Can increase with dehydration or inflammatory states."
    },
    "serum_albumin": {
        "display_name": "Serum Albumin",
        "category": "Liver Function",
        "aliases": ["serum albumin", "albumin"],
        "exclude": ["urine", "microalbumin", "ratio", "globulin"],
        "unit": "g/dL",
        "default_min": 3.5,
        "default_max": 5.2,
        "explanation": "Albumin is synthesized exclusively by the liver and keeps fluid inside blood vessels.",
        "low_hint": "Low albumin may reflect nutritional deficiency, liver stress, or kidney protein loss.",
        "high_hint": "Usually reflects mild dehydration."
    },

    # 6. Thyroid & Vitamins
    "tsh": {
        "display_name": "Thyroid Stimulating Hormone (TSH)",
        "category": "Thyroid Profile",
        "aliases": ["thyroid stimulating hormone", "ultrasensitive tsh", "tsh"],
        "unit": "uIU/mL",
        "default_min": 0.4,
        "default_max": 4.5,
        "explanation": "TSH is produced by the pituitary gland to command your thyroid gland how much hormone (T3/T4) to produce.",
        "low_hint": "Suppressed TSH often indicates hyperthyroidism (overactive thyroid).",
        "high_hint": "Elevated TSH signals hypothyroidism (underactive thyroid), commonly causing lethargy, cold intolerance, or weight gain."
    },
    "t3_total": {
        "display_name": "Total T3 (Triiodothyronine)",
        "category": "Thyroid Profile",
        "aliases": ["triiodothyronine", "total t3", "serum t3", "t3"],
        "exclude": ["free t3", "ft3"],
        "unit": "ng/dL",
        "default_min": 80.0,
        "default_max": 200.0,
        "explanation": "T3 is the active thyroid hormone regulating metabolic energy and heart rate.",
        "low_hint": "Can occur in hypothyroidism or non-thyroidal illness.",
        "high_hint": "Elevated T3 points toward overactive thyroid function (hyperthyroidism)."
    },
    "t4_total": {
        "display_name": "Total T4 (Thyroxine)",
        "category": "Thyroid Profile",
        "aliases": ["thyroxine", "total t4", "serum t4", "t4"],
        "exclude": ["free t4", "ft4"],
        "unit": "ug/dL",
        "default_min": 5.0,
        "default_max": 12.0,
        "explanation": "T4 is the principal hormone secreted by the thyroid gland.",
        "low_hint": "Low T4 suggests underactive thyroid function (hypothyroidism).",
        "high_hint": "High T4 indicates excess circulating thyroid hormone."
    },
    "vitamin_d": {
        "display_name": "Vitamin D (25-OH)",
        "category": "Vitamins & Nutrition",
        "aliases": ["25-oh vitamin d", "25 hydroxy vitamin d", "vitamin d total", "vitamin d3", "vitamin d"],
        "unit": "ng/mL",
        "default_min": 30.0,
        "default_max": 100.0,
        "explanation": "Vitamin D regulates calcium absorption, bone strength, and immune balance.",
        "low_hint": "Values under 20-30 ng/mL indicate deficiency or insufficiency, very common with limited sunlight.",
        "high_hint": "Excess levels usually occur only from over-supplementation."
    },
    "vitamin_b12": {
        "display_name": "Vitamin B12",
        "category": "Vitamins & Nutrition",
        "aliases": ["vitamin b-12", "vitamin b12", "cyanocobalamin", "b12"],
        "unit": "pg/mL",
        "default_min": 200.0,
        "default_max": 900.0,
        "explanation": "Vitamin B12 is essential for red blood cell formation, nerve health, and energy metabolism.",
        "low_hint": "Low B12 can cause numbness/tingling, fatigue, or megaloblastic anemia.",
        "high_hint": "Elevated levels often reflect recent supplementation."
    }
}

# -----------------------------------------------------------------------------
# 1. Text Extraction: Spatial PyMuPDF Table Reconstruction & Upscaled Tesseract OCR
# -----------------------------------------------------------------------------
def _preprocess_image_for_ocr(img):
    """Applies EXIF orientation fix, LANCZOS upscaling for small scans, autocontrast, and border padding."""
    if ImageOps is None:
        return img
    img = ImageOps.exif_transpose(img).convert("L")
    w, h = img.size
    if 0 < w < 2000 and h >= 220:
        scale = min(3.0, 2400.0 / float(w))
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=1)
    img = ImageOps.expand(img, border=24, fill=255)
    return img


def _ocr_image(img) -> str:
    """Runs Tesseract OCR with table-friendly PSM and picks the cleanest text."""
    if not (pytesseract and Image):
        return ""
    pre = _preprocess_image_for_ocr(img)
    txt_psm6 = pytesseract.image_to_string(pre, config="--psm 6") or ""
    if len(txt_psm6.strip()) >= 20:
        return txt_psm6
    txt_psm4 = pytesseract.image_to_string(pre, config="--psm 4") or ""
    return txt_psm4 if len(txt_psm4.strip()) > len(txt_psm6.strip()) else txt_psm6


def _extract_pdf_rows_spatially(page) -> str:
    """Reconstructs horizontal table rows from PyMuPDF word bounding boxes."""
    words = page.get_text("words") or []
    if not words:
        return page.get_text("text") or ""

    # Sort top-to-bottom then left-to-right, grouping words sharing roughly the same row y-center
    rows = []
    words_sorted = sorted(words, key=lambda w: (round(((w[1] + w[3]) / 2.0) / 4.0) * 4, w[0]))
    current_row = []
    current_y = None
    for w in words_sorted:
        y_mid = (w[1] + w[3]) / 2.0
        if current_y is None or abs(y_mid - current_y) <= 5.5:
            current_row.append(w)
            if current_y is None:
                current_y = y_mid
            else:
                current_y = (current_y * (len(current_row) - 1) + y_mid) / len(current_row)
        else:
            current_row.sort(key=lambda item: item[0])
            rows.append(" ".join(item[4] for item in current_row))
            current_row = [w]
            current_y = y_mid
    if current_row:
        current_row.sort(key=lambda item: item[0])
        rows.append(" ".join(item[4] for item in current_row))

    spatial_text = "\n".join(rows).strip()
    plain_text = (page.get_text("text") or "").strip()
    return spatial_text if spatial_text else plain_text


def extract_text_from_file(file_path: str, file_ext: str) -> tuple[str, str]:
    """
    Extracts text from PDF or image using spatial PyMuPDF row reconstruction and upscaled Tesseract OCR.
    Returns: (extracted_text, ocr_engine_used)
    """
    extracted_text = ""
    engine_used = "None"
    ext = file_ext.lower().replace(".", "")

    if ext == "pdf":
        if fitz:
            try:
                doc = fitz.open(file_path)
                pdf_texts = []
                used_ocr = False
                for page_num in range(len(doc)):
                    page = doc[page_num]
                    page_text = _extract_pdf_rows_spatially(page)
                    if page_text and len(page_text.strip()) > 30:
                        pdf_texts.append(page_text)
                    elif pytesseract and Image:
                        pix = page.get_pixmap(dpi=250)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        ocr_page = _ocr_image(img)
                        if ocr_page:
                            pdf_texts.append(ocr_page)
                            used_ocr = True
                doc.close()
                extracted_text = "\n".join(pdf_texts).strip()
                if used_ocr:
                    engine_used = "PyMuPDF+TesseractOCR"
                elif extracted_text:
                    engine_used = "PyMuPDF"
            except Exception as e:
                logger.warning("PyMuPDF PDF extraction failed: %s", e)
                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        fallback_txt = f.read()
                    if any(term in fallback_txt for term in ["Hemoglobin", "Glucose", "Platelet", "Blood", "Count", "Cholesterol"]):
                        extracted_text = fallback_txt.strip()
                        engine_used = "PlainTextFallback"
                except Exception:
                    pass

    elif ext in ["png", "jpg", "jpeg"]:
        if pytesseract and Image:
            try:
                with Image.open(file_path) as img:
                    extracted_text = _ocr_image(img)
                engine_used = "TesseractOCR"
            except Exception as e:
                logger.warning("Tesseract image OCR failed: %s", e)

    return extracted_text.strip(), engine_used

# -----------------------------------------------------------------------------
# 2. Clinical Regex Parser & Biomarker Extractor
# -----------------------------------------------------------------------------
_NON_RESULT_LINE_RE = re.compile(
    r'^\s*(note|interpretation|comment|comments|clinical note|reference note|patient name|referred by|sample|collected|reported|page\s+\d+|https?://)',
    re.I
)
_DATE_TOKEN_RE = re.compile(r'\b\d{1,4}[-/]\d{1,2}[-/]\d{2,4}\b')
_LEADING_TAG_RE = re.compile(r'^[\s:\-\|\[\(]*\([^)]{1,28}\)\s*')


def _line_matches_alias(line_clean: str, meta: dict):
    """Returns matched regex Match object if line matches biomarker and none of its exclusions."""
    line_lower = line_clean.lower()
    if _NON_RESULT_LINE_RE.search(line_lower):
        return None
    for excl in meta.get("exclude", []):
        excl_pat = r'\b' + re.escape(excl) + r'\b' if len(excl) <= 4 else re.escape(excl)
        if re.search(excl_pat, line_lower):
            return None

    # Prefer longer, more specific aliases first
    for alias in sorted(meta["aliases"], key=len, reverse=True):
        pat = (r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])') if len(alias) <= 5 else re.escape(alias)
        m = re.search(pat, line_lower)
        if m:
            return m
    return None


def _parse_number_token(tok: str) -> float | None:
    try:
        return float(tok.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _extract_value_and_tail(after_alias: str):
    """Extracts the first measured numeric value after an alias and returns (val, tail_str)."""
    text = after_alias
    # Strip trailing method/abbreviation tags in parentheses immediately adjacent to alias, e.g. "(HbA1c)", "(Hb)", "(2-point)"
    for _ in range(2):
        stripped = _LEADING_TAG_RE.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped

    # Ignore date strings like 2026-10-20 or 12/03/2026
    sanitized = _DATE_TOKEN_RE.sub(" ", text)
    # Match first measured value (supports Indian/standard commas like 2,40,000 or 7,800 or 13.8)
    m_val = re.search(r'(?:^|[\s:\-\|=\[\]\*<>]|(?<=[a-z]))(\d+(?:,\d+)*(?:\.\d+)?)', sanitized, re.I)
    if not m_val:
        return None, ""
    val = _parse_number_token(m_val.group(1))
    tail = sanitized[m_val.end():]
    return val, tail


def _extract_reference_range(tail: str, meta: dict):
    """Extracts min/max reference bounds strictly from text after the measured value, guarding against OCR dot loss."""
    ref_min = meta["default_min"]
    ref_max = meta["default_max"]
    extracted_custom = False

    # 1. Look for explicit min - max range (supports commas and decimals, excludes dates)
    m_range = re.search(
        r'(\d+(?:,\d+)*(?:\.\d+)?)\s*(?:-|–|—|\bto\b)\s*(\d+(?:,\d+)*(?:\.\d+)?)',
        tail,
        re.I
    )
    if m_range:
        r_min = _parse_number_token(m_range.group(1))
        r_max = _parse_number_token(m_range.group(2))
        if r_min is not None and r_max is not None and r_min < r_max:
            ref_min, ref_max = r_min, r_max
            extracted_custom = True
    else:
        # 2. Support single-sided bounds common on lipid/glycemic reports (e.g. "< 200", "Up to 150", "> 40")
        m_upper = re.search(r'(?:<=?|up\s*to|below|under)\s*(\d+(?:,\d+)*(?:\.\d+)?)', tail, re.I)
        m_lower = re.search(r'(?:>=?|above)\s*(\d+(?:,\d+)*(?:\.\d+)?)', tail, re.I)
        if m_upper:
            r_max = _parse_number_token(m_upper.group(1))
            if r_max is not None and r_max > 0:
                ref_min, ref_max = 0.0, r_max
                extracted_custom = True
        elif m_lower:
            r_min = _parse_number_token(m_lower.group(1))
            if r_min is not None and r_min >= 0:
                ref_min = r_min
                ref_max = max(meta["default_max"], r_min * 2.0)
                extracted_custom = True

    return ref_min, ref_max, extracted_custom


def _normalize_biomarker_units(biomarker_key: str, val_float: float, ref_min: float, ref_max: float,
                               tail: str, meta: dict, extracted_custom: bool):
    """Normalizes unit differences cleanly (e.g. Platelets 2,40,000 or 240 x10^3/uL vs Lakhs/cumm) and guards corrupted OCR ranges."""
    tail_lower = (tail or "").lower()

    if biomarker_key == "platelets":
        if "lakh" in tail_lower or "lac" in tail_lower:
            pass  # already in Lakhs/cumm
        elif val_float >= 10000:
            val_float = round(val_float / 100000.0, 2)
            if extracted_custom and ref_max >= 10000:
                ref_min = round(ref_min / 100000.0, 2)
                ref_max = round(ref_max / 100000.0, 2)
        elif val_float >= 20 and ref_max >= 50:
            # Machine count in 10^3/uL (e.g. 240 with ref 150-450)
            val_float = round(val_float / 100.0, 2)
            ref_min = round(ref_min / 100.0, 2)
            ref_max = round(ref_max / 100.0, 2)
        elif val_float >= 20:
            val_float = round(val_float / 100.0, 2)

        # If extracted range wasn't scaled into Lakhs, fallback safely
        if ref_max > 15.0:
            ref_min, ref_max = meta["default_min"], meta["default_max"]

    elif biomarker_key == "wbc":
        if val_float < 50:
            val_float = round(val_float * 1000.0, 0)
            if extracted_custom and ref_max < 50:
                ref_min = round(ref_min * 1000.0, 0)
                ref_max = round(ref_max * 1000.0, 0)
        if extracted_custom and ref_max < 100:
            ref_min, ref_max = meta["default_min"], meta["default_max"]

    else:
        # Guard against OCR dropping decimal points in ranges (e.g. "13.0-17.0" misread as "130-170")
        if extracted_custom:
            d_max = meta["default_max"]
            if d_max > 0 and (ref_max > d_max * 4.5 or ref_max < meta["default_min"] * 0.2):
                ref_min, ref_max = meta["default_min"], meta["default_max"]

        # Recover dropped decimal in OCR for HbA1c when unit is '%' (e.g. '6.5 %' misread as '65%')
        if biomarker_key == "hba1c" and "mmol" not in tail_lower and ref_max <= 10.0:
            if 25 <= val_float <= 180 and float(val_float).is_integer():
                val_float = round(val_float / 10.0, 1)

    return val_float, ref_min, ref_max


def parse_biomarkers_from_text(raw_text: str) -> list[dict]:
    """
    Scans extracted lab report text to identify biomarker names, numeric values,
    units, and lab reference ranges accurately across tabular PDFs and OCR images.
    """
    if not raw_text:
        return []

    results = []
    seen_keys = set()
    lines = [ln.strip() for ln in raw_text.splitlines()]

    for i, line_clean in enumerate(lines):
        if not line_clean or len(line_clean) < 2:
            continue

        for biomarker_key, meta in LAB_BIOMARKER_REGISTRY.items():
            if biomarker_key in seen_keys:
                continue

            match_alias = _line_matches_alias(line_clean, meta)
            if not match_alias:
                continue

            after_alias = line_clean[match_alias.end():]
            val_float, tail = _extract_value_and_tail(after_alias)

            # Single-column PDF fallback: if test label is alone on line i and numbers are on line i+1
            if val_float is None and i + 1 < len(lines):
                next_line = lines[i + 1]
                # Ensure next_line is not itself another biomarker label
                is_another_marker = any(_line_matches_alias(next_line, m) for m in LAB_BIOMARKER_REGISTRY.values())
                if not is_another_marker and next_line:
                    val_float, tail = _extract_value_and_tail(" " + next_line)
                    # Check line i+2 for reference range if wrapped across multiple rows
                    if val_float is not None and not re.search(r'\d+\s*[-–to]+\s*\d+', tail, re.I) and i + 2 < len(lines):
                        third_line = lines[i + 2]
                        if not any(_line_matches_alias(third_line, m) for m in LAB_BIOMARKER_REGISTRY.values()):
                            tail = tail + " " + third_line

            if val_float is None:
                continue

            ref_min, ref_max, extracted_custom = _extract_reference_range(tail, meta)
            val_float, ref_min, ref_max = _normalize_biomarker_units(
                biomarker_key, val_float, ref_min, ref_max, tail, meta, extracted_custom
            )

            status = "NORMAL"
            if val_float < ref_min:
                status = "LOW"
            elif val_float > ref_max:
                status = "HIGH"

            seen_keys.add(biomarker_key)
            results.append({
                "key": biomarker_key,
                "test_name": meta["display_name"],
                "test_category": meta["category"],
                "measured_value": val_float,
                "value_text": str(val_float),
                "unit": meta["unit"],
                "reference_min": ref_min,
                "reference_max": ref_max,
                "reference_text": f"{ref_min} - {ref_max} {meta['unit']}",
                "status": status,
                "terminology_explanation": meta["explanation"],
                "clinical_note": meta["low_hint"] if status == "LOW" else (meta["high_hint"] if status == "HIGH" else "Within standard reference limits.")
            })
            # One line belongs primarily to one matched biomarker
            break

    return results

# -----------------------------------------------------------------------------
# 3. Report Interpretation & Patient-Friendly Summary Generator
# -----------------------------------------------------------------------------
def generate_report_summary(results: list[dict], patient_name: str = "Patient") -> tuple[str, str]:
    """
    Synthesizes an intelligent, safe, patient-understandable explanation of the report.
    Returns: (ai_summary, ai_interpretation)
    """
    if not results:
        return (
            "Medical report successfully archived. No automated blood test markers were detected in standard tabular format.",
            "Please review the uploaded report document directly with your treating physician for personalized interpretation."
        )

    total_count = len(results)
    abnormal_items = [r for r in results if r["status"] in ["HIGH", "LOW", "CRITICAL"]]
    abnormal_count = len(abnormal_items)

    # 1. Summary
    if abnormal_count == 0:
        summary = (
            f"All {total_count} evaluated laboratory parameters are within their standard physiological reference ranges. "
            f"Glycemic, hematological, and organ filtration markers indicate baseline health stability."
        )
    else:
        ab_names = [f"{a['test_name']} ({a['status']} at {a['value_text']} {a['unit']})" for a in abnormal_items]
        summary = (
            f"Analysis of {total_count} diagnostic parameters identified {abnormal_count} value(s) outside "
            f"standard clinical reference ranges: {', '.join(ab_names)}."
        )

    # 2. Detailed Interpretation
    interpretation_lines = [
        f"**Health Summary for {patient_name}:**",
    ]

    if abnormal_items:
        interpretation_lines.append("\n**Findings Outside Reference Limits:**")
        for item in abnormal_items:
            interpretation_lines.append(
                f"- **{item['test_name']}**: Measured at **{item['value_text']} {item['unit']}** "
                f"(Reference range: {item['reference_text']}). Status: **{item['status']}**.\n"
                f"  *Clinical Context:* {item['clinical_note']}"
            )
        interpretation_lines.append(
            "\n**Important Notice:** Out-of-range laboratory values do NOT constitute a definitive disease diagnosis. "
            "Normal variations can arise from hydration, recent diet, stress, or laboratory calibration. "
            "Please present this analysis to your doctor for clinical correlation."
        )
    else:
        interpretation_lines.append(
            "\nYour diagnostic markers demonstrate healthy biological function across the panels reviewed. "
            "Continue standard nutritional habits, adequate hydration, and schedule routine preventive checkups."
        )

    interpretation = "\n".join(interpretation_lines)
    return summary, interpretation

# -----------------------------------------------------------------------------
# 4. Save and Process Uploaded Report
# -----------------------------------------------------------------------------
def process_report_upload(
    user_id: int,
    file_storage,
    report_title: str,
    report_type: str = "Blood Test",
    report_date_str: str = None,
    laboratory_name: str = "Diagnostic Laboratory",
    family_member_id: int = None
) -> tuple[dict, int]:
    """
    Validates, saves, extracts, and analyzes an uploaded medical report.
    Returns: (response_data_dict, http_status_code)
    """
    if not file_storage or not file_storage.filename:
        return {"success": False, "message": "No file uploaded."}, 400

    from services.security_service import validate_uploaded_file
    ok_file, err_msg, ext, raw_bytes = validate_uploaded_file(
        file_storage, allowed_exts=ALLOWED_REPORT_EXTENSIONS, max_bytes=MAX_REPORT_SIZE_BYTES
    )
    if not ok_file:
        return {"success": False, "message": err_msg}, 400

    filename = secure_filename(file_storage.filename)

    # Validate family_member_id belongs to uploading user (IDOR prevention)
    if family_member_id:
        fam_check = FamilyMember.query.filter_by(id=family_member_id, primary_user_id=user_id).first()
        if not fam_check:
            return {"success": False, "message": "Invalid family member reference."}, 403

    # Ensure private uploads folder outside static exists (honors STORAGE_ROOT config when present)
    try:
        from flask import current_app
        upload_dir = current_app.config.get("MEDICAL_REPORTS_FOLDER") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "instance", "uploads", "medical_reports"
        )
    except Exception:
        upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "instance", "uploads", "medical_reports")
    os.makedirs(upload_dir, exist_ok=True)

    # Unique secure storage filename
    unique_filename = f"med_report_{user_id}_{int(datetime.now().timestamp())}_{filename}"
    save_path = os.path.join(upload_dir, unique_filename)
    with open(save_path, "wb") as fh:
        fh.write(raw_bytes)
    file_size = len(raw_bytes)

    # Parse report date
    rep_date = None
    if report_date_str:
        try:
            rep_date = datetime.strptime(report_date_str, "%Y-%m-%d").date()
        except ValueError:
            rep_date = date.today()
    else:
        rep_date = date.today()

    # Step 1: Text extraction
    extracted_text, ocr_engine = extract_text_from_file(save_path, ext)

    # Step 2: Biomarker extraction
    biomarkers = parse_biomarkers_from_text(extracted_text)

    # Target patient name for explanation
    user = db.session.get(User, user_id)
    pat_name = user.name if user else "Patient"
    if family_member_id:
        fam = FamilyMember.query.filter_by(id=family_member_id, primary_user_id=user_id).first()
        if fam:
            pat_name = fam.name

    # Step 3: Synthesis of summary & explanation
    summary, interpretation = generate_report_summary(biomarkers, pat_name)
    abnormal_count = sum(1 for b in biomarkers if b["status"] in ["HIGH", "LOW", "CRITICAL"])

    # Step 4: Persist MedicalReport in DB
    report_rec = MedicalReport(
        user_id=user_id,
        family_member_id=family_member_id,
        report_title=report_title or f"{report_type} Report",
        report_type=report_type or "Blood Test",
        report_date=rep_date,
        laboratory_name=laboratory_name or "Diagnostic Laboratory",
        file_path=save_path,
        file_name=filename,
        file_type=ext,
        file_size_bytes=file_size,
        extracted_text=extracted_text[:4000] if extracted_text else "",
        ai_summary=summary,
        ai_interpretation=interpretation,
        abnormal_count=abnormal_count,
        total_tests_count=len(biomarkers),
        ocr_engine_used=ocr_engine,
        status="PROCESSED"
    )
    db.session.add(report_rec)
    db.session.commit()

    # Step 5: Persist results
    for b in biomarkers:
        res_rec = MedicalReportResult(
            report_id=report_rec.id,
            test_name=b["test_name"],
            test_category=b["test_category"],
            measured_value=b["measured_value"],
            value_text=b["value_text"],
            unit=b["unit"],
            reference_min=b["reference_min"],
            reference_max=b["reference_max"],
            reference_text=b["reference_text"],
            status=b["status"],
            terminology_explanation=b["terminology_explanation"],
            clinical_note=b["clinical_note"]
        )
        db.session.add(res_rec)
    db.session.commit()

    # Notify patient via In-App + WhatsApp/SMS (PHI-safe link only, zero lab results in message)
    try:
        from services.notification_service import dispatch_notification_event
        dispatch_notification_event(
            event_type="REPORT_ANALYSIS_COMPLETED",
            user_id=user_id,
            event_key=f"REPORT_READY:{report_rec.id}",
            variables={"patient_name": pat_name},
            entity_type="MedicalReport",
            entity_id=str(report_rec.id),
            link_url="/health-hub?tab=reports",
        )
    except Exception as exc:
        logger.warning("Failed to dispatch report notification: %s", exc)

    return {
        "success": True,
        "message": "Medical report uploaded and analyzed successfully.",
        "report": report_rec.to_dict()
    }, 201

# -----------------------------------------------------------------------------
# 5. Historical Biomarker Comparison Over Time
# -----------------------------------------------------------------------------
def get_historical_biomarker_trends(user_id: int, test_name: str = None, family_member_id: int = None) -> list[dict]:
    """
    Returns time-series data points for a specific test marker (e.g. Hemoglobin, Fasting Blood Glucose)
    across all uploaded reports for trend charting in Chart.js.
    """
    query = db.session.query(
        MedicalReport.report_date,
        MedicalReport.report_title,
        MedicalReportResult.test_name,
        MedicalReportResult.measured_value,
        MedicalReportResult.value_text,
        MedicalReportResult.unit,
        MedicalReportResult.reference_min,
        MedicalReportResult.reference_max,
        MedicalReportResult.status
    ).join(MedicalReport, MedicalReportResult.report_id == MedicalReport.id).filter(
        MedicalReport.user_id == user_id
    )

    if family_member_id:
        query = query.filter(MedicalReport.family_member_id == family_member_id)
    else:
        query = query.filter(MedicalReport.family_member_id == None)

    if test_name:
        query = query.filter(MedicalReportResult.test_name.ilike(f"%{test_name}%"))

    records = query.order_by(MedicalReport.report_date.asc()).all()

    trends = []
    for r in records:
        trends.append({
            "date": r.report_date.isoformat() if r.report_date else "Unknown",
            "report_title": r.report_title,
            "test_name": r.test_name,
            "measured_value": r.measured_value,
            "value_text": r.value_text,
            "unit": r.unit,
            "ref_min": r.reference_min,
            "ref_max": r.reference_max,
            "status": r.status
        })

    return trends


def reanalyze_report_by_id(report_id: int, user_id: int, is_admin: bool = False) -> tuple[dict, int]:
    """Re-extracts text from the stored file (if present) and re-parses biomarkers cleanly."""
    report_rec = db.session.get(MedicalReport, report_id)
    if not report_rec:
        return {"success": False, "message": "Report not found."}, 404
    if report_rec.user_id != user_id and not is_admin:
        return {"success": False, "message": "Unauthorized access to report."}, 403

    extracted_text = report_rec.extracted_text or ""
    ocr_engine = report_rec.ocr_engine_used or "CachedText"
    if report_rec.file_path and os.path.exists(report_rec.file_path):
        fresh_text, fresh_engine = extract_text_from_file(report_rec.file_path, report_rec.file_type or "pdf")
        if fresh_text:
            extracted_text = fresh_text
            ocr_engine = fresh_engine

    biomarkers = parse_biomarkers_from_text(extracted_text)

    user = db.session.get(User, report_rec.user_id)
    pat_name = user.name if user else "Patient"
    if report_rec.family_member_id:
        fam = db.session.get(FamilyMember, report_rec.family_member_id)
        if fam:
            pat_name = fam.name

    summary, interpretation = generate_report_summary(biomarkers, pat_name)
    abnormal_count = sum(1 for b in biomarkers if b["status"] in ["HIGH", "LOW", "CRITICAL"])

    # Replace old result rows
    MedicalReportResult.query.filter_by(report_id=report_rec.id).delete()
    for b in biomarkers:
        db.session.add(MedicalReportResult(
            report_id=report_rec.id,
            test_name=b["test_name"],
            test_category=b["test_category"],
            measured_value=b["measured_value"],
            value_text=b["value_text"],
            unit=b["unit"],
            reference_min=b["reference_min"],
            reference_max=b["reference_max"],
            reference_text=b["reference_text"],
            status=b["status"],
            terminology_explanation=b["terminology_explanation"],
            clinical_note=b["clinical_note"]
        ))

    report_rec.extracted_text = extracted_text[:4000] if extracted_text else ""
    report_rec.ai_summary = summary
    report_rec.ai_interpretation = interpretation
    report_rec.abnormal_count = abnormal_count
    report_rec.total_tests_count = len(biomarkers)
    report_rec.ocr_engine_used = ocr_engine
    report_rec.status = "PROCESSED"
    db.session.commit()

    return {
        "success": True,
        "message": f"Report re-analyzed ({len(biomarkers)} diagnostic markers detected).",
        "report": report_rec.to_dict()
    }, 200


def delete_report_by_id(report_id: int, user_id: int, is_admin: bool = False) -> tuple[dict, int]:
    """Deletes an uploaded medical report and its stored file."""
    report_rec = db.session.get(MedicalReport, report_id)
    if not report_rec:
        return {"success": False, "message": "Report not found."}, 404
    if report_rec.user_id != user_id and not is_admin:
        return {"success": False, "message": "Unauthorized access to report."}, 403

    file_path = report_rec.file_path
    db.session.delete(report_rec)
    db.session.commit()
    if file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass
    return {"success": True, "message": "Medical report deleted."}, 200
