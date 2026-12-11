"""
MediNear AI 5.0 — AI Personal Health Companion Service (services/companion_service.py)
Provides safe, personalized, context-aware healthcare assistance for registered patients.
Connects with patient profiles, allergies, chronic conditions, lab reports, and doctor directories.
Supports English, Hindi, and Bengali with strict medical safety guardrails.
"""

import os
import json
import logging
import re
from datetime import datetime, date

from models import (
    db, User, Doctor, PatientHealthProfile, FamilyMember,
    MedicalReport, MedicalReportResult, MedicineSchedule, MedicineDoseLog,
    Appointment, HealthChatHistory, get_utc_now
)
from ai_triage import (
    analyze_symptoms, find_matching_doctors, EMERGENCY_TRIGGERS,
    SPECIALTY_KNOWLEDGE_BASE, SILIGURI_DEFAULT_COORDS
)

logger = logging.getLogger("medinear.companion")

# -----------------------------------------------------------------------------
# Clinical Safety Guardrails & Multilingual Disclaimers
# -----------------------------------------------------------------------------
DISCLAIMERS = {
    "en": "MediNear AI Health Companion provides educational health guidance and specialty navigation. It is NOT a medical doctor, does NOT provide a confirmed diagnosis, and CANNOT prescribe or alter medications. For urgent or worsening symptoms, consult a qualified physician or call 108 / 112.",
    "hi": "मेडीनियर एआई हेल्थ साथी केवल स्वास्थ्य मार्गदर्शन और विशेषज्ञ परामर्श सहायता प्रदान करता है। यह किसी बीमारी का निश्चित निदान (diagnosis) नहीं करता और न ही दवाएं लिखता या बदलता है। आपातकालीन स्थिति में तुरंत 108 / 112 पर कॉल करें।",
    "hinglish": "MediNear AI sirf general health guidance aur doctor dhoondhne mein madad karta hai. Yeh doctor nahi hai (NOT a doctor), diagnosis nahi karta aur dawa prescribe ya change nahi karta. Emergency mein 108 / 112 par call karein.",
    "bn": "মেডিনিয়ার এআই হেলথ সাথী শুধুমাত্র স্বাস্থ্য সচেতনতা ও পরামর্শ সহায়তা প্রদান করে। এটি কোনো রোগ নির্ণয় করে না এবং ওষুধ লিখে বা পরিবর্তন করে না। জরুরি অবস্থায় অবিলম্বে ১০৮ / ১১২ নম্বরে যোগাযোগ করুন।"
}

EMERGENCY_REPLIES = {
    "en": "🚨 URGENT MEDICAL ATTENTION REQUIRED: Your symptoms indicate an acute medical emergency. Please call Ambulance (108) or Emergency Services (112) immediately, or visit the nearest hospital emergency room (e.g. North Bengal Medical College & Hospital / Siliguri District Hospital). Do not wait for an online reply.",
    "hi": "🚨 तत्काल आपातकालीन सहायता आवश्यक: आपके लक्षण गंभीर चिकित्सा आपात स्थिति का संकेत देते हैं। कृपया तुरंत एम्बुलेंस (108) या आपातकालीन हेल्पलाइन (112) पर कॉल करें या नजदीकी अस्पताल के इमरजेंसी वार्ड (उदा. NBMCH सिलीगुड़ी) जाएं।",
    "hinglish": "🚨 Yeh emergency ho sakti hai. Online reply ka intezar na karein—abhi ambulance 108 ya emergency helpline 112 par call karein, ya nearest hospital emergency department jaayein.",
    "bn": "🚨 অবিলম্বে জরুরি চিকিৎসা সহায়তা প্রয়োজন: আপনার লক্ষণগুলি তীব্র জরুরি চিকিৎসার ইঙ্গিত দেয়। দয়া করে অবিলম্বে অ্যাম্বুলেন্স (১০৮) বা জরুরি হেল্পলাইনে (১১২) কল করুন অথবা নিকটতম হাসপাতালের জরুরি বিভাগে যান।"
}

# -----------------------------------------------------------------------------
# 1. Patient Context Builder
# -----------------------------------------------------------------------------
def build_patient_health_context(user_id: int, family_member_id: int = None) -> dict:
    """
    Assembles authorized clinical context for the user or family member:
    - Vitals & Anthropometrics (BMI, age, gender)
    - Documented Allergies & Chronic Conditions
    - Active Medications & Schedules
    - Recent Medical Reports & Abnormal Lab Findings
    """
    user = db.session.get(User, user_id)
    if not user:
        return {}

    target_name = user.name
    gender = "Not Specified"
    age = None
    blood_group = user.blood_group
    allergies = []
    chronic_conditions = []
    current_meds = []
    height_cm = None
    weight_kg = None
    bmi = None
    emergency_contact = user.emergency_contact

    if family_member_id:
        fam = FamilyMember.query.filter_by(id=family_member_id, primary_user_id=user_id).first()
        if fam:
            target_name = f"{fam.name} ({fam.relationship})"
            gender = fam.gender
            age = fam.age
            blood_group = fam.blood_group or blood_group
            allergies = fam.allergies_list
            chronic_conditions = fam.chronic_conditions_list
            emergency_contact = fam.emergency_phone or emergency_contact
    else:
        profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
        if profile:
            gender = profile.gender
            age = profile.age
            blood_group = profile.blood_group or blood_group
            allergies = profile.allergies_list
            chronic_conditions = profile.chronic_conditions_list
            height_cm = profile.height_cm
            weight_kg = profile.weight_kg
            bmi = profile.bmi
            if profile.emergency_contact_phone:
                emergency_contact = f"{profile.emergency_contact_name or 'Emergency'} ({profile.emergency_contact_phone})"

    # Active medicine schedules
    sched_query = MedicineSchedule.query.filter_by(is_active=True)
    if family_member_id:
        sched_query = sched_query.filter_by(family_member_id=family_member_id)
    else:
        sched_query = sched_query.filter_by(user_id=user_id, family_member_id=None)
    active_schedules = sched_query.all()
    for s in active_schedules:
        current_meds.append(f"{s.medicine_name} ({s.dosage}, {s.instructions})")

    # Recent medical reports
    report_query = MedicalReport.query
    if family_member_id:
        report_query = report_query.filter_by(family_member_id=family_member_id)
    else:
        report_query = report_query.filter_by(user_id=user_id, family_member_id=None)
    recent_reports = report_query.order_by(MedicalReport.created_at.desc()).limit(3).all()

    reports_summary = []
    abnormal_findings = []
    for rep in recent_reports:
        reports_summary.append({
            "title": rep.report_title,
            "type": rep.report_type,
            "date": rep.report_date.isoformat() if rep.report_date else None,
            "abnormal_count": rep.abnormal_count,
            "summary": rep.ai_summary
        })
        for res in rep.results:
            if res.status in ["HIGH", "LOW", "CRITICAL"]:
                abnormal_findings.append({
                    "test": res.test_name,
                    "value": f"{res.value_text} {res.unit or ''}".strip(),
                    "reference": res.reference_text or f"{res.reference_min}-{res.reference_max}",
                    "status": res.status,
                    "explanation": res.terminology_explanation
                })

    return {
        "target_name": target_name,
        "is_family_member": family_member_id is not None,
        "age": age,
        "gender": gender,
        "blood_group": blood_group,
        "bmi": bmi,
        "allergies": allergies,
        "chronic_conditions": chronic_conditions,
        "current_medications": current_meds,
        "emergency_contact": emergency_contact,
        "recent_reports": reports_summary,
        "abnormal_findings": abnormal_findings
    }

# -----------------------------------------------------------------------------
# 2. Emergency Red-Flag Detector
# -----------------------------------------------------------------------------
def check_emergency_triggers(text: str) -> bool:
    """Detects critical red-flag symptoms requiring emergency response."""
    if not text:
        return False

    lower_text = text.lower()
    for trigger in EMERGENCY_TRIGGERS:
        if trigger.lower() in lower_text:
            return True
    return False


def _get_intake_language(language: str, message: str) -> str:
    if language in ("hi", "hinglish", "bn"):
        return language
    if re.search(r"[\u0900-\u097f]", message):
        return "hi"
    if re.search(r"[\u0980-\u09ff]", message):
        return "bn"

    words = set(re.findall(r"[a-z]+", message.lower()))
    hinglish_words = {"tum", "kya", "kar", "sakte", "ho", "hai", "mujhe", "aap", "kaise", "batao"}
    if len(words & hinglish_words) >= 2:
        return "hinglish"
    return "en"


def _is_personal_health_record_query(message: str) -> bool:
    text = f" {message.lower()} "
    refers_to_self = any(
        marker in text
        for marker in (" my ", " meri ", " mera ", " mere ", " i have ", "मेरी", "मेरा", "मेरे", "আমার")
    )
    asks_about_records = any(
        marker in text
        for marker in (
            "report", "lab", "test result", "medication", "medicine", "allerg",
            "health profile", "medical history", "blood pressure", "cholesterol",
            "रिपोर्ट", "दवा", "एलर्जी", "ওষুধ", "রিপোর্ট"
        )
    )
    return refers_to_self and asks_about_records


def _symptom_intake_response(language: str) -> dict:
    replies = {
        "en": (
            "Hi! I can share general health information and help you find doctors, labs, or pharmacies. "
            "I can't diagnose or prescribe medicine. What symptoms or health concern would you like help with? "
            "Please tell me what you're feeling, when it started, and how severe it is. "
            "Avoid sharing passwords, phone numbers, or other details that aren't needed. "
            "For severe chest pain, trouble breathing, fainting, or heavy bleeding, call 108 or 112 now."
        ),
        "hi": (
            "नमस्ते! मैं सामान्य स्वास्थ्य जानकारी और डॉक्टर, लैब या फार्मेसी ढूँढने में मदद कर सकता हूँ। "
            "मैं बीमारी का निदान या दवा prescribe नहीं करता। आपको क्या लक्षण या स्वास्थ्य समस्या है? "
            "बताइए यह कब शुरू हुई और कितनी गंभीर है। पासवर्ड या फोन नंबर जैसी गैर-ज़रूरी निजी जानकारी साझा न करें। "
            "सीने में तेज दर्द, सांस लेने में तकलीफ, बेहोशी या अधिक रक्तस्राव हो तो तुरंत 108 या 112 पर कॉल करें।"
        ),
        "hinglish": (
            "Namaste! Main simple health information aur doctor, lab ya pharmacy dhoondhne mein help kar sakta hoon. "
            "Main diagnosis nahi karta aur dawa prescribe nahi karta. Aapko kya symptoms ya health concern hai? "
            "Kya feel ho raha hai, kab se, aur kitna severe hai? Password ya phone number jaise unnecessary details share na karein. "
            "Severe chest pain, saans lene mein dikkat, behoshi, ya heavy bleeding ho to abhi 108 ya 112 par call karein."
        ),
        "bn": (
            "নমস্কার! আমি সাধারণ স্বাস্থ্য তথ্য দিতে এবং ডাক্তার, ল্যাব বা ফার্মেসি খুঁজে পেতে সাহায্য করতে পারি। "
            "আমি রোগ নির্ণয় বা ওষুধ prescribe করি না। আপনার কী উপসর্গ বা স্বাস্থ্য-সংক্রান্ত উদ্বেগ আছে? "
            "কখন শুরু হয়েছে এবং কতটা গুরুতর, জানাবেন? অপ্রয়োজনীয় ব্যক্তিগত তথ্য দেবেন না। "
            "তীব্র বুকে ব্যথা, শ্বাসকষ্ট, অজ্ঞান হওয়া বা বেশি রক্তপাত হলে এখনই ১০৮ বা ১১২ নম্বরে কল করুন।"
        )
    }
    return {
        "reply_text": replies.get(language, replies["en"]),
        "recommended_specialty": None,
        "doctors": [],
        "is_emergency": False,
        "response_source": "guided_symptom_intake",
        "is_fallback": True,
        "patient_context": {},
        "disclaimer": DISCLAIMERS.get(language, DISCLAIMERS["en"])
    }

# -----------------------------------------------------------------------------
# 3. LLM Gateway & Clinical Response Engine
# -----------------------------------------------------------------------------
def query_llm_api(prompt: str, system_instruction: str, return_meta: bool = False):
    """
    Queries an LLM API (Google Gemini or OpenAI) if an API key is configured.
    Returns None (or (None, 'local_clinical_fallback')) if unconfigured or on failure.
    """
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if gemini_key:
        preferred_model = (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
        candidate_models = []
        for m in (preferred_model, "gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"):
            if m and m not in candidate_models:
                candidate_models.append(m)

        full_prompt = f"{system_instruction}\n\nUser Question:\n{prompt}"
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)
            for model_name in candidate_models:
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=full_prompt
                    )
                    if response and response.text:
                        text = response.text.strip()
                        return (text, "gemini_ai") if return_meta else text
                except Exception as model_err:
                    logger.warning("Gemini model '%s' failed: %s", model_name, model_err)
        except Exception as e:
            logger.warning("Gemini SDK unavailable, trying REST fallback: %s", e)
            import urllib.request
            import urllib.parse
            for model_name in candidate_models:
                try:
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{urllib.parse.quote(model_name)}:generateContent?key={urllib.parse.quote(gemini_key)}"
                    )
                    body = json.dumps({"contents": [{"parts": [{"text": full_prompt}]}]}).encode("utf-8")
                    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        text_out = (
                            data.get("candidates", [{}])[0]
                            .get("content", {})
                            .get("parts", [{}])[0]
                            .get("text", "")
                        )
                        if text_out:
                            text = text_out.strip()
                            return (text, "gemini_ai") if return_meta else text
                except Exception as rest_err:
                    logger.warning("Gemini REST fallback '%s' failed: %s", model_name, rest_err)

    openai_key = os.environ.get("OPENAI_API_KEY")
    if openai_key:
        try:
            import urllib.request
            req_data = json.dumps({
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.4
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=req_data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {openai_key}"
                }
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = data["choices"][0]["message"]["content"].strip()
                return (text, "openai_ai") if return_meta else text
        except Exception as e:
            logger.warning("OpenAI API call failed, falling back to local engine: %s", e)

    return (None, "local_clinical_fallback") if return_meta else None

def synthesize_clinical_response(
    query: str,
    context: dict,
    specialty_match: dict = None,
    lang: str = "en"
) -> str:
    """
    Intelligent clinical rule-based synthesis engine when LLM API keys are not present.
    Takes into account patient profile, allergies, abnormal reports, and current medications.
    """
    allergies = context.get("allergies", [])
    chronic_conditions = context.get("chronic_conditions", [])
    abnormal_findings = context.get("abnormal_findings", [])
    current_meds = context.get("current_medications", [])
    recent_reports = context.get("recent_reports", [])

    response_parts = []

    # Acknowledge the concern without claiming a diagnosis or profile review.
    if lang == "hi":
        response_parts.append("आपने जो बताया, उसके लिए धन्यवाद। मैं सुरक्षित सामान्य जानकारी दे सकता हूँ।")
    elif lang == "hinglish":
        response_parts.append("Share karne ke liye shukriya. Main safe, general health information de sakta hoon.")
    elif lang == "bn":
        response_parts.append("আপনার কথা জানানোর জন্য ধন্যবাদ। আমি নিরাপদ সাধারণ স্বাস্থ্য তথ্য দিতে পারি।")
    else:
        response_parts.append("Thanks for sharing that. I can offer safe, general health information.")

    # Check query for allergy / medication cautions
    q_lower = query.lower()
    allergy_warnings = []
    for allergy in allergies:
        if allergy.lower() in q_lower:
            allergy_warnings.append(allergy)

    if allergy_warnings:
        warn_str = ", ".join(allergy_warnings)
        if lang == "hi":
            response_parts.append(f"⚠️ महत्वपूर्ण चेतावनी: आपके स्वास्थ्य रिकॉर्ड में '{warn_str}' से एलर्जी दर्ज है। इस घटक या संबंधित दवाओं से बचें और चिकित्सक को पहले बताएं।")
        elif lang == "hinglish":
            response_parts.append(f"⚠️ Aapke saved profile mein {warn_str} allergy listed hai. Iske baare mein clinician ko zaroor batayein; main dawa recommend nahi kar sakta.")
        elif lang == "bn":
            response_parts.append(f"⚠️ গুরুত্বপূর্ণ সতর্কতা: আপনার স্বাস্থ্য রেকর্ডে '{warn_str}'-এর অ্যালার্জি উল্লেখ রয়েছে। এই উপাদান বা সম্পর্কিত ওষুধ এড়িয়ে চলুন এবং আপনার ডাক্তারকে জানান।")
        else:
            response_parts.append(f"⚠️ ALLERGY ALERT: Your health profile indicates a documented allergy to {warn_str}. Avoid this substance or any related medication and inform your doctor immediately.")

    # Chronic conditions context
    if chronic_conditions and any(c.lower() in q_lower for c in chronic_conditions):
        conds = ", ".join(chronic_conditions)
        if lang == "hi":
            response_parts.append(f"चूंकि आपके रिकॉर्ड में '{conds}' की स्थिति है, इसलिए रक्तचाप, शर्करा स्तर और नियमित जांच का विशेष ध्यान रखना आवश्यक है।")
        elif lang == "hinglish":
            response_parts.append(f"Aapke saved profile mein {conds} listed hai. Iske baare mein apne clinician se regular follow-up karein.")
        elif lang == "bn":
            response_parts.append(f"যেহেতু আপনার রেকর্ডে '{conds}' রয়েছে, তাই নিয়মিত পরীক্ষা ও রক্তচাপ/সুগার পর্যবেক্ষণে রাখা বিশেষ প্রয়োজন।")
        else:
            response_parts.append(f"Given your recorded history of {conds}, ongoing monitoring and physician-guided management are especially vital.")

    # Abnormal report findings check
    if abnormal_findings and any(k in q_lower for k in ["report", "test", "cholesterol", "sugar", "blood", "creatinine", "রিপোর্ট", "जांच"]):
        ab_list = [f"{a['test']} ({a['value']} - {a['status']})" for a in abnormal_findings[:3]]
        ab_str = "; ".join(ab_list)
        if lang == "hi":
            response_parts.append(f"आपके हालिया लैब टेस्ट में कुछ परिणाम सामान्य सीमा से बाहर हैं: {ab_str}। अपने डॉक्टर से इस पर परामर्श अवश्य लें।")
        elif lang == "hinglish":
            response_parts.append(f"Aapki recent lab report mein kuch values review karne ki zaroorat hai: {ab_str}. Inhe clinician ke saath discuss karein.")
        elif lang == "bn":
            response_parts.append(f"আপনার সাম্প্রতিক ল্যাব টেস্টের কিছু ফলাফল সাধারণ সীমার বাইরে রয়েছে: {ab_str}। আপনার ডাক্তারের সাথে পরামর্শ করুন।")
        else:
            response_parts.append(f"Note from your recent laboratory reports: values requiring physician review include {ab_str}.")

    # Personal record questions should not be turned into unsupported doctor matches.
    if not specialty_match:
        if any(term in q_lower for term in ("report", "lab", "test result", "रिपोर्ट", "রিপোর্ট")):
            if recent_reports:
                response_parts.append(
                    "I found a saved report summary, but I can't diagnose from it. Share the specific test name, value, unit, and reference range if you'd like help understanding the wording."
                    if lang == "en" else
                    "Aapki saved report ka summary mila, lekin main diagnosis nahi kar sakta. Samajhne mein help ke liye test ka naam, value, unit aur reference range bhejein."
                    if lang == "hinglish" else
                    "मुझे आपकी सेव की गई रिपोर्ट का सारांश मिला, लेकिन मैं निदान नहीं कर सकता। समझाने के लिए जाँच का नाम, परिणाम, इकाई और reference range साझा करें।"
                    if lang == "hi" else
                    "আপনার সংরক্ষিত রিপোর্টের সারাংশ পেয়েছি, তবে আমি রোগ নির্ণয় করতে পারি না। বুঝতে সাহায্যের জন্য পরীক্ষার নাম, ফল, একক এবং reference range জানান।"
                )
            else:
                response_parts.append(
                    "I couldn't find a saved report for this question. You can upload it or share the test name and result, without personal identifiers."
                    if lang == "en" else
                    "Is sawal ke liye koi saved report nahi mili. Aap report upload kar sakte hain ya test ka naam aur result share kar sakte hain—personal ID ke bina."
                    if lang == "hinglish" else
                    "इस प्रश्न से जुड़ी कोई सेव की गई रिपोर्ट नहीं मिली। आप रिपोर्ट अपलोड कर सकते हैं या जाँच का नाम और परिणाम साझा कर सकते हैं—व्यक्तिगत पहचान की जानकारी के बिना।"
                    if lang == "hi" else
                    "এই প্রশ্নের জন্য কোনো সংরক্ষিত রিপোর্ট পাইনি। ব্যক্তিগত পরিচয় না দিয়ে রিপোর্ট আপলোড করুন বা পরীক্ষার নাম ও ফল জানান।"
                )
        elif any(term in q_lower for term in ("allerg", "एलर्जी", "অ্যালার্জি")):
            if allergies:
                response_parts.append(f"Your saved allergy entries are: {', '.join(allergies)}. Please confirm them with your clinician.")
            else:
                response_parts.append("I don't see any allergies recorded in the profile selected for this chat.")
        elif any(term in q_lower for term in ("medication", "medicine", "medicines", "दवा", "ওষুধ")):
            if current_meds:
                response_parts.append(
                    f"Your saved active medicines are: {', '.join(current_meds)}. Do not start, stop, or change a medicine without a clinician's advice."
                )
            else:
                response_parts.append("I don't see active medicines recorded in the profile selected for this chat.")
        elif chronic_conditions:
            response_parts.append(f"Your saved health profile lists: {', '.join(chronic_conditions)}.")
        else:
            response_parts.append("I couldn't find matching information in the selected health profile. You can tell me which symptom or record you'd like help with.")
        return "\n\n".join(response_parts)

    # Specialty recommendation & guidance
    spec_name = specialty_match.get("display_name", "General Physician")
    reason = specialty_match.get("reasons", {}).get(lang) or specialty_match.get("reasons", {}).get("en") or "Consult a general physician for baseline evaluation."

    if lang == "hi":
        response_parts.append(f"आपके लक्षणों के आधार पर, हम **{spec_name}** से परामर्श की सलाह देते हैं। {reason}")
        response_parts.append("नीचे सिलीगुड़ी के सत्यापित डॉक्टरों की सूची दी गई है जिनसे आप अपॉइंटमेंट या ऑनलाइन वीडियो परामर्श बुक कर सकते हैं।")
        response_parts.append("बेहतर मार्गदर्शन के लिए बताइए: ये लक्षण कब से हैं, कितने गंभीर हैं और क्या कोई अन्य लक्षण भी है?")
    elif lang == "hinglish":
        response_parts.append(f"Aapke bataye symptoms ke liye **{spec_name}** se consult karna ek option ho sakta hai. {reason}")
        response_parts.append("Behtar madad ke liye batayein: symptoms kab se hain, kitne severe hain, aur koi aur symptoms bhi hain?")
    elif lang == "bn":
        response_parts.append(f"আপনার উপসর্গের ভিত্তিতে, আমরা **{spec_name}**-এর সাথে পরামর্শের সুপারিশ করছি। {reason}")
        response_parts.append("শিলিগুড়ির যাচাইকৃত চিকিৎসকদের তালিকা নিচে দেওয়া হলো, যেখান থেকে আপনি ইন-পার্সন বা ভিডিও কনসালটেশন বুক করতে পারেন।")
        response_parts.append("আরও ভালোভাবে সাহায্যের জন্য বলুন: উপসর্গগুলি কতদিন ধরে আছে, কতটা গুরুতর, এবং অন্য কোনো উপসর্গ আছে কি?")
    else:
        response_parts.append(f"Based on your symptoms, we recommend consulting a **{spec_name}**. {reason}")
        response_parts.append("Below are verified healthcare practitioners in your area available for in-clinic visits or online video consultations.")
        response_parts.append("To guide you better, how long have you had these symptoms, how severe are they, and are there any others?")

    return "\n\n".join(response_parts)

# -----------------------------------------------------------------------------
# 4. Master Companion Chat Handler
# -----------------------------------------------------------------------------
def process_companion_chat(
    user_id: int,
    message: str,
    language: str = "en",
    session_id: str = "default",
    family_member_id: int = None,
    user_lat: float = None,
    user_lng: float = None,
    locality: str = "Siliguri"
) -> dict:
    """
    Main entry point for AI Personal Health Companion:
    1. Checks for emergency indicators.
    2. Builds personalized patient context (allergies, chronic illnesses, reports, medications).
    3. Runs clinical symptom triaging & doctor specialty matching.
    4. Generates an AI response (via LLM API or fallback clinical synthesizer).
    5. Saves interaction history to database.
    """
    lang = language if language in ["en", "hi", "bn", "hinglish"] else "en"
    clean_msg = (message or "").strip()
    intake_lang = _get_intake_language(lang, clean_msg)

    if not clean_msg:
        return _symptom_intake_response(intake_lang)

    # 1. Emergency Check
    is_emergency = check_emergency_triggers(clean_msg)
    if is_emergency:
        emergency_reply = EMERGENCY_REPLIES.get(lang, EMERGENCY_REPLIES["en"])
        emergency_doc = find_matching_doctors("General Physician", user_lat, user_lng, limit=2)
        # Log emergency event
        try:
            chat_rec = HealthChatHistory(
                user_id=user_id,
                family_member_id=family_member_id,
                session_id=session_id,
                sender="user",
                message=clean_msg,
                language=lang,
                context_metadata_json=json.dumps({"is_emergency": True})
            )
            ai_rec = HealthChatHistory(
                user_id=user_id,
                family_member_id=family_member_id,
                session_id=session_id,
                sender="ai",
                message=emergency_reply,
                language=lang,
                context_metadata_json=json.dumps({"is_emergency": True, "specialty": "Emergency Medicine"})
            )
            db.session.add_all([chat_rec, ai_rec])
            db.session.commit()
        except Exception as e:
            logger.error("Failed to save emergency chat record: %s", e)
            db.session.rollback()

        return {
            "reply_text": emergency_reply,
            "recommended_specialty": "Emergency Critical Care",
            "doctors": [d.to_dict() if hasattr(d, "to_dict") else d for d in emergency_doc],
            "is_emergency": True,
            "response_source": "deterministic_emergency_guard",
            "is_fallback": True,
            "patient_context": {},
            "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"])
        }

    # Do not expose saved profile data or recommend a doctor for greetings or unclear requests.
    triage_result = analyze_symptoms(clean_msg, lang)
    has_symptom_match = not triage_result.get("is_ambiguous", True)
    is_record_query = _is_personal_health_record_query(clean_msg)
    if not has_symptom_match and not is_record_query:
        return _symptom_intake_response(intake_lang)

    # Build authorized health context only for symptom guidance or an explicit personal-record request.
    context = build_patient_health_context(user_id, family_member_id)

    spec_key = triage_result.get("matched_specialty") or triage_result.get("recommended_specialty")
    specialty_info = SPECIALTY_KNOWLEDGE_BASE.get(spec_key) if has_symptom_match and not is_record_query else None

    # Fetch matching verified doctors
    recommended_doctors = find_matching_doctors(
        db_keyword=specialty_info.get("db_keyword", spec_key),
        user_lat=user_lat,
        user_lng=user_lng,
        limit=3
    ) if specialty_info else []

    # 4. Generate Response (LLM API if available, else clinical synthesis)
    specialty_instruction = (
        f"Symptom evidence supports the specialty {specialty_info['display_name']}. "
        "You may suggest this specialty for navigation, not as a diagnosis. "
        if specialty_info else
        "No symptom-based specialty match was established. Do not recommend a doctor or specialty. "
        "Answer only the user's explicit saved-record question and say when the profile has no matching data. "
    )
    system_instruction = (
        "You are the MediNear AI Personal Healthcare Companion. "
        f"Language requested: {lang}. "
        f"Known patient allergies: {context.get('allergies', [])}. "
        f"Known chronic conditions: {context.get('chronic_conditions', [])}. "
        f"Active medications: {context.get('current_medications', [])}. "
        f"Recent abnormal lab findings: {context.get('abnormal_findings', [])}. "
        f"{specialty_instruction}"
        f"Strict Safety Instructions: "
        f"1. Never claim to diagnose a condition or prescribe, start, stop, or change medicine or dosage. "
        f"2. Use plain, empathetic language; do not make assumptions from missing information. "
        f"3. Ask one or two relevant follow-up questions about duration, severity, or other symptoms when needed. "
        f"4. If the user asks about an allergy or medication that conflicts with their saved profile, clearly flag it and refer them to a clinician. "
        f"5. Answer in {lang.upper()} language. "
        f"6. For emergency warning signs, direct the user to 108 / 112 immediately."
    )

    llm_output, response_source = query_llm_api(clean_msg, system_instruction, return_meta=True)
    is_fallback = False
    if not llm_output:
        response_source = "local_clinical_fallback"
        is_fallback = True
        llm_output = synthesize_clinical_response(
            query=clean_msg,
            context=context,
            specialty_match=specialty_info,
            lang=lang
        )

    # 5. Persist Chat Record
    try:
        user_entry = HealthChatHistory(
            user_id=user_id,
            family_member_id=family_member_id,
            session_id=session_id,
            sender="user",
            message=clean_msg,
            language=lang,
            context_metadata_json=json.dumps({
                "locality": locality,
                "family_member_id": family_member_id
            })
        )
        ai_entry = HealthChatHistory(
            user_id=user_id,
            family_member_id=family_member_id,
            session_id=session_id,
            sender="ai",
            message=llm_output,
            language=lang,
            context_metadata_json=json.dumps({
                "recommended_specialty": specialty_info.get("display_name") if specialty_info else None,
                "doctors_count": len(recommended_doctors),
                "is_emergency": False,
                "response_source": response_source,
                "is_fallback": is_fallback,
            })
        )
        db.session.add_all([user_entry, ai_entry])
        db.session.commit()
    except Exception as e:
        logger.error("Failed to save health companion chat: %s", e)
        db.session.rollback()

    return {
        "reply_text": llm_output,
        "recommended_specialty": specialty_info.get("display_name") if specialty_info else None,
        "doctors": [d.to_dict() if hasattr(d, "to_dict") else d for d in recommended_doctors],
        "is_emergency": False,
        "response_source": response_source,
        "is_fallback": is_fallback,
        "patient_context": {
            "name": context.get("target_name"),
            "allergies": context.get("allergies"),
            "chronic_conditions": context.get("chronic_conditions"),
            "active_medications": context.get("current_medications"),
            "bmi": context.get("bmi")
        },
        "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"])
    }
