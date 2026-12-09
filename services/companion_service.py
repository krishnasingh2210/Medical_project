"""
MediNear AI 5.0 — AI Personal Health Companion Service (services/companion_service.py)
Provides safe, personalized, context-aware healthcare assistance for registered patients.
Connects with patient profiles, allergies, chronic conditions, lab reports, and doctor directories.
Supports English, Hindi, and Bengali with strict medical safety guardrails.
"""

import os
import json
import logging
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
    "bn": "মেডিনিয়ার এআই হেলথ সাথী শুধুমাত্র স্বাস্থ্য সচেতনতা ও পরামর্শ সহায়তা প্রদান করে। এটি কোনো রোগ নির্ণয় করে না এবং ওষুধ লিখে বা পরিবর্তন করে না। জরুরি অবস্থায় অবিলম্বে ১০৮ / ১১২ নম্বরে যোগাযোগ করুন।"
}

EMERGENCY_REPLIES = {
    "en": "🚨 URGENT MEDICAL ATTENTION REQUIRED: Your symptoms indicate an acute medical emergency. Please call Ambulance (108) or Emergency Services (112) immediately, or visit the nearest hospital emergency room (e.g. North Bengal Medical College & Hospital / Siliguri District Hospital). Do not wait for an online reply.",
    "hi": "🚨 तत्काल आपातकालीन सहायता आवश्यक: आपके लक्षण गंभीर चिकित्सा आपात स्थिति का संकेत देते हैं। कृपया तुरंत एम्बुलेंस (108) या आपातकालीन हेल्पलाइन (112) पर कॉल करें या नजदीकी अस्पताल के इमरजेंसी वार्ड (उदा. NBMCH सिलीगुड़ी) जाएं।",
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
    specialty_match: dict,
    lang: str = "en"
) -> str:
    """
    Intelligent clinical rule-based synthesis engine when LLM API keys are not present.
    Takes into account patient profile, allergies, abnormal reports, and current medications.
    """
    target_name = context.get("target_name", "Patient")
    allergies = context.get("allergies", [])
    chronic_conditions = context.get("chronic_conditions", [])
    abnormal_findings = context.get("abnormal_findings", [])
    current_meds = context.get("current_medications", [])

    response_parts = []

    # Greeting / Context recognition
    if lang == "hi":
        response_parts.append(f"नमस्ते {target_name} जी, मैंने आपके स्वास्थ्य रिकॉर्ड और लक्षणों का विश्लेषण किया है।")
    elif lang == "bn":
        response_parts.append(f"নমস্কার {target_name}, আমি আপনার স্বাস্থ্য রেকর্ড এবং উপসর্গের বিবরণ পর্যালোচনা করেছি।")
    else:
        response_parts.append(f"Hello {target_name}, I have reviewed your query alongside your authorized health profile.")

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
        elif lang == "bn":
            response_parts.append(f"⚠️ গুরুত্বপূর্ণ সতর্কতা: আপনার স্বাস্থ্য রেকর্ডে '{warn_str}'-এর অ্যালার্জি উল্লেখ রয়েছে। এই উপাদান বা সম্পর্কিত ওষুধ এড়িয়ে চলুন এবং আপনার ডাক্তারকে জানান।")
        else:
            response_parts.append(f"⚠️ ALLERGY ALERT: Your health profile indicates a documented allergy to {warn_str}. Avoid this substance or any related medication and inform your doctor immediately.")

    # Chronic conditions context
    if chronic_conditions and any(c.lower() in q_lower for c in chronic_conditions):
        conds = ", ".join(chronic_conditions)
        if lang == "hi":
            response_parts.append(f"चूंकि आपके रिकॉर्ड में '{conds}' की स्थिति है, इसलिए रक्तचाप, शर्करा स्तर और नियमित जांच का विशेष ध्यान रखना आवश्यक है।")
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
        elif lang == "bn":
            response_parts.append(f"আপনার সাম্প্রতিক ল্যাব টেস্টের কিছু ফলাফল সাধারণ সীমার বাইরে রয়েছে: {ab_str}। আপনার ডাক্তারের সাথে পরামর্শ করুন।")
        else:
            response_parts.append(f"Note from your recent laboratory reports: values requiring physician review include {ab_str}.")

    # Specialty recommendation & guidance
    spec_name = specialty_match.get("display_name", "General Physician")
    reason = specialty_match.get("reasons", {}).get(lang) or specialty_match.get("reasons", {}).get("en") or "Consult a general physician for baseline evaluation."

    if lang == "hi":
        response_parts.append(f"आपके लक्षणों के आधार पर, हम **{spec_name}** से परामर्श की सलाह देते हैं। {reason}")
        response_parts.append("नीचे सिलीगुड़ी के सत्यापित डॉक्टरों की सूची दी गई है जिनसे आप अपॉइंटमेंट या ऑनलाइन वीडियो परामर्श बुक कर सकते हैं।")
    elif lang == "bn":
        response_parts.append(f"আপনার উপসর্গের ভিত্তিতে, আমরা **{spec_name}**-এর সাথে পরামর্শের সুপারিশ করছি। {reason}")
        response_parts.append("শিলিগুড়ির যাচাইকৃত চিকিৎসকদের তালিকা নিচে দেওয়া হলো, যেখান থেকে আপনি ইন-পার্সন বা ভিডিও কনসালটেশন বুক করতে পারেন।")
    else:
        response_parts.append(f"Based on your symptoms, we recommend consulting a **{spec_name}**. {reason}")
        response_parts.append("Below are verified healthcare practitioners in your area available for in-clinic visits or online video consultations.")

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
    if lang == "hinglish":
        lang = "en"
    clean_msg = (message or "").strip()

    if not clean_msg:
        empty_msg = {
            "en": "Please describe your symptoms, health question, or inquiry regarding your medical reports.",
            "hi": "कृपया अपने लक्षण, स्वास्थ्य संबंधी प्रश्न या मेडिकल रिपोर्ट के बारे में लिखें।",
            "bn": "দয়া করে আপনার উপসর্গ, স্বাস্থ্য সংক্রান্ত প্রশ্ন বা মেডিকেল রিপোর্ট সম্পর্কে লিখুন।"
        }.get(lang, "Please describe your symptoms or health query.")
        return {
            "reply_text": empty_msg,
            "recommended_specialty": "General Physician",
            "doctors": [],
            "is_emergency": False,
            "patient_context": {},
            "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"])
        }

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

    # 2. Build Patient Health Context
    context = build_patient_health_context(user_id, family_member_id)

    # 3. Analyze symptoms & match specialty
    triage_result = analyze_symptoms(clean_msg, lang)
    spec_key = triage_result.get("matched_specialty") or triage_result.get("recommended_specialty") or "General Physician"
    specialty_info = SPECIALTY_KNOWLEDGE_BASE.get(spec_key, {
        "display_name": spec_key,
        "db_keyword": spec_key,
        "reasons": {
            "en": "General assessment, initial clinical evaluation, and diagnostic workup.",
            "hi": "सामान्य स्वास्थ्य जांच और प्रारंभिक मूल्यांकन के लिए।",
            "bn": "সাধারণ স্বাস্থ্য পরীক্ষা এবং প্রাথমিক মূল্যায়নের জন্য।"
        }
    })

    # Fetch matching verified doctors
    recommended_doctors = find_matching_doctors(
        db_keyword=specialty_info.get("db_keyword", spec_key),
        user_lat=user_lat,
        user_lng=user_lng,
        limit=3
    )

    # 4. Generate Response (LLM API if available, else clinical synthesis)
    system_instruction = (
        f"You are the MediNear AI Personal Healthcare Companion. "
        f"You are assisting patient '{context.get('target_name', 'Patient')}'. "
        f"Language requested: {lang}. "
        f"Known patient allergies: {context.get('allergies', [])}. "
        f"Known chronic conditions: {context.get('chronic_conditions', [])}. "
        f"Active medications: {context.get('current_medications', [])}. "
        f"Recent abnormal lab findings: {context.get('abnormal_findings', [])}. "
        f"Recommended clinical specialty: {specialty_info.get('display_name', spec_key)}. "
        f"Strict Safety Instructions: "
        f"1. Never claim to provide a confirmed medical diagnosis. "
        f"2. Never alter or prescribe prescription medicines independently. "
        f"3. Provide safe, empathetic, educational health guidance. "
        f"4. If patient asks about taking medication that conflicts with their allergies, issue a clear warning. "
        f"5. Answer in {lang.upper()} language. Keep tone warm, clear, and professional. "
        f"6. Include recommendation to consult the matched specialist."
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
                "recommended_specialty": specialty_info.get("display_name", spec_key),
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
        "recommended_specialty": specialty_info.get("display_name", spec_key),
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
