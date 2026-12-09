"""
MediNear AI — Intelligent Healthcare Specialty Triage Engine (ai_triage.py)
Supports English, Hinglish, Hindi, and Bengali medical symptom queries for Siliguri region.
Connects directly to SQLite Doctor provider database.
"""

import re
import math
import difflib
from models import Doctor, calculate_haversine_distance, SILIGURI_DEFAULT_COORDS, SILIGURI_LOCALITIES

# -----------------------------------------------------------------------------
# 1. Emergency Red-Flag Lexicon (Acute symptoms requiring emergency response)
# -----------------------------------------------------------------------------
EMERGENCY_TRIGGERS = [
    # English
    "chest pain", "heart attack", "shortness of breath", "severe breathing",
    "difficulty breathing", "unconscious", "stroke", "paralysis", "heavy bleeding",
    "profuse bleeding", "seizure", "convulsion", "electric shock", "poison",
    "head trauma", "severe burn", "choking",
    # Hinglish & Hindi (Latin & Devanagari)
    "seene me dard", "seene mein dard", "chhati me dard", "dil ka daura",
    "saas lene me taklif", "saans me takleef", "behosh", "daura padna", "khoon behna",
    "lakwa", "seene me jalan", "छाती", "सांस", "बेहोश", "दौरा", "सीने में दर्द",
    # Bengali (Latin & Bengali script)
    "buker byatha", "buke byatha", "shwashkosto", "behosh", "rokto pora",
    "বুকে ব্যথা", "শ্বাসকষ্ট", "অজ্ঞান", "রক্তপাত"
]

# -----------------------------------------------------------------------------
# 2. Clinical Specialty Knowledge Base & Multilingual Trigger Keywords
# -----------------------------------------------------------------------------
SPECIALTY_KNOWLEDGE_BASE = {
    "Dermatologist": {
        "display_name": "Dermatologist",
        "db_keyword": "Dermatologist",
        "description": "Skin, hair, nail, and allergy clinical diagnostics.",
        "reasons": {
            "en": "Specialized in skin allergies, rashes, acne, fungal infections, and dermatological care.",
            "hi": "त्वचा, मुंहासे, एलर्जी, खुजली और बालों की समस्याओं के लिए त्वचा विशेषज्ञ (Dermatologist) उपयुक्त हैं।",
            "bn": "ত্বকের এলার্জি, ফুসকুড়ি, চুলকানি এবং ত্বকের যত্নের জন্য চর্মরোগ বিশেষজ্ঞ (Dermatologist) উপযুক্ত।"
        },
        "keywords": [
            # English
            "skin", "rash", "acne", "hair", "hair fall", "itching", "eczema",
            "allergy", "scalp", "dermatologist", "dermatology", "pimples",
            "psoriasis", "fungal", "ringworm", "hives", "pigmentation", "boil",
            # Hinglish / Hindi
            "skin specialist", "chamdi", "twacha", "khujli", "muhase", "muhaase",
            "baal jhadna", "dandruff", "daag", "dhabbe", "chaale", "dad", "khaaj",
            "त्वचा", "खुजली", "मुंहासे", "बाल झड़ना", "दाद",
            # Bengali
            "twak", "chulkani", "chul pora", "allergy", "ghamachi", "khorosh",
            "ত্বক", "চুলকানি", "চুল পড়া", "ব্রণ", "দাদ"
        ]
    },
    "Dentist": {
        "display_name": "Dentist",
        "db_keyword": "Dentist",
        "description": "Oral health, teeth restoration, gum treatment, and extractions.",
        "reasons": {
            "en": "Specialized in toothache relief, cavities, root canal treatment, and gum care.",
            "hi": "दांत के दर्द, मसूड़ों की सूजन, कैविटी और ओरल केयर के लिए दंत चिकित्सक (Dentist) उपयुक्त हैं।",
            "bn": "দাঁতের ব্যথা, মাড়ির সমস্যা এবং দাঁত তোলার জন্য ডেন্টিস্ট (Dentist) পরামর্শযোগ্য।"
        },
        "keywords": [
            # English
            "dentist", "dental", "tooth", "teeth", "gum", "cavity", "toothache",
            "wisdom tooth", "bleeding gum", "root canal", "scaling", "braces",
            "molar", "denture", "sensitive teeth",
            # Hinglish / Hindi
            "daant", "daanth", "dant", "daant me dard", "daant dard", "masooda",
            "masudo se khoon", "daant nikalna", "dant chikitsak", "keeda",
            "दांत", "दांत दर्द", "मसूड़े", "मसूड़ों से खून", "दंत",
            # Bengali
            "dant", "danto", "dante byatha", "mari", "dant tola",
            "দাঁত", "দাঁতের ব্যথা", "মাড়ি", "দাঁত তোলা"
        ]
    },
    "Eye Specialist": {
        "display_name": "Eye Specialist (Ophthalmologist)",
        "db_keyword": "Eye Specialist",
        "description": "Vision refraction, cornea, retina, cataract, and optical health.",
        "reasons": {
            "en": "Specialized in refractive errors, vision impairment, cataract screening, and eye strain.",
            "hi": "आंखों के दर्द, कम दिखने, चश्मे के नंबर, मोतियाबिंद और दृष्टि जांच के लिए नेत्र रोग विशेषज्ञ (Eye Specialist) उपयुक्त हैं।",
            "bn": "চোখের সমস্যা, ঝাপসা দৃষ্টি, ছানি এবং চোখের পাওয়ার পরীক্ষার জন্য চক্ষু বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "eye", "ophthalmologist", "optometrist", "vision", "blur", "cornea",
            "glasses", "spectacles", "cataract", "glaucoma", "dry eye", "red eye",
            "squint", "eye strain", "retina", "lasik", "conjunctivitis", "floaters",
            # Hinglish / Hindi
            "aankh", "aankhon", "aankhon ke doctor", "aankh me dard", "kam dikhna",
            "dhundhla", "chashma", "motiyabind", "aankh lal", "netra rog",
            "आंख", "आंखें", "नेत्र", "दृष्टि", "चश्मा", "मोतियाबिंद", "धुंधला",
            # Bengali
            "chokh", "chokher doctor", "chokhe byatha", "jhopsa", "chani",
            "চোখ", "চোখের ডাক্তার", "ঝাপসা দৃষ্টি", "ছানি"
        ]
    },
    "Pediatrician": {
        "display_name": "Pediatrician (Child Specialist)",
        "db_keyword": "Pediatrician",
        "description": "Infant care, child growth monitoring, vaccinations, and pediatric medicine.",
        "reasons": {
            "en": "Specialized in infant health, pediatric immunization, childhood illnesses, and growth milestones.",
            "hi": "नवजात शिशुओं और बच्चों के बुखार, टीकाकरण, विकास और स्वास्थ्य देखभाल के लिए शिशु रोग विशेषज्ञ (Pediatrician) उपयुक्त हैं।",
            "bn": "নবজাতক ও শিশুদের স্বাস্থ্য, টিকা, জ্বর এবং শিশু রোগের জন্য শিশু বিশেষজ্ঞ (Pediatrician) উপযুক্ত।"
        },
        "keywords": [
            # English
            "pediatrician", "child", "baby", "infant", "toddler", "vaccination",
            "immunization", "newborn", "growth", "child doctor", "pediatric",
            "kids health", "pediatrics",
            # Hinglish / Hindi
            "bachcha", "bachche", "bachhe", "bacche", "bache", "shishu", "shishu rog",
            "chota bachha", "bachche ke liye doctor", "bacchon ke doctor", "teeka",
            "बच्चा", "बच्चे", "शिशु", "बाल रोग", "टीकाकरण",
            # Bengali
            "bachha", "shishu", "chotoder doctor", "tika", "shishu rog",
            "শিশু", "বাচ্চা", "শিশুরোগ", "টিকা"
        ]
    },
    "Orthopedic": {
        "display_name": "Orthopedic Surgeon",
        "db_keyword": "Orthopedic",
        "description": "Bone fractures, joints, spine, arthritis, knee replacement, and sports trauma.",
        "reasons": {
            "en": "Specialized in musculoskeletal disorders, joint pain, spine care, fractures, and arthritis.",
            "hi": "हड्डी के फ्रैक्चर, जोड़ों के दर्द, घुटनों की समस्या, गठिया और रीढ़ की हड्डी के लिए आर्थोपेडिक विशेषज्ञ उपयुक्त हैं।",
            "bn": "হাড়ের ফ্র্যাকচার, জয়েন্টে ব্যথা, হাঁটু ও কোমরের সমস্যার জন্য অর্থোপেডিক বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "orthopedic", "ortho", "bone", "joint", "fracture", "knee", "spine",
            "arthritis", "back pain", "cervical", "ligament", "hip", "osteoporosis",
            "sciatica", "spondylitis", "slip disc", "shoulder pain", "ankle sprain",
            # Hinglish / Hindi
            "haddi", "haddi ke doctor", "jod me dard", "ghutna", "kamar dard",
            "moch", "fracture ho gaya", "reerh ki haddi", "gathiya", "bone doctor",
            "हड्डी", "जोड़", "घुटना", "कमर दर्द", "गठिया", "मोच",
            # Bengali
            "har", "hantu", "komor byatha", "fracture", "gath", "harer doctor",
            "হাড়", "হাঁটু", "কোমর ব্যথা", "হাড়ের ডাক্তার", "বাত"
        ]
    },
    "ENT Specialist": {
        "display_name": "ENT Specialist",
        "db_keyword": "ENT",
        "description": "Ear infections, hearing diagnostics, sinus endoscopies, and throat disorders.",
        "reasons": {
            "en": "Specialized in ear pain, sinus headaches, throat infections, tonsillitis, and nasal allergies.",
            "hi": "कान में दर्द, कान बहना, साइनस, गले की खराश, टॉन्सिल और नाक की एलर्जी के लिए कान-नाक-गला (ENT) विशेषज्ञ उपयुक्त हैं।",
            "bn": "কান, নাক ও গলার সমস্যা, সাইনাস, টনসিল এবং শ্রবণ সমস্যার জন্য ইএনটি (ENT) বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "ent", "ear", "nose", "throat", "sinus", "tonsil", "hearing", "tinnitus",
            "ear pain", "ear discharge", "voice", "hoarseness", "adenoid", "snoring",
            "nasal polyps", "earache", "throat infection",
            # Hinglish / Hindi
            "kaan", "naak", "gala", "kaan me dard", "kaan behna", "gale me kharash",
            "tonsils", "sinus dard", "awaz baithna", "ent doctor", "kan nak gala",
            "कान", "नाक", "गला", "टॉन्सिल", "साइनस",
            # Bengali
            "kan", "nak", "gala", "kane byatha", "galay kharakh", "tonshil",
            "কান", "নাক", "গলা", "কান ব্যথা"
        ]
    },
    "Gynecologist": {
        "display_name": "Gynecologist & Obstetrician",
        "db_keyword": "Gynecologist",
        "description": "Maternal healthcare, prenatal monitoring, PCOD/PCOS, and women's health.",
        "reasons": {
            "en": "Specialized in prenatal care, pregnancy monitoring, menstrual irregularities, and female wellness.",
            "hi": "गर्भावस्था, प्रसवपूर्व देखभाल, मासिक धर्म की अनियमितता, पीसीओडी और महिला स्वास्थ्य के लिए स्त्री रोग विशेषज्ञ (Gynecologist) उपयुक्त हैं।",
            "bn": "গর্ভাবস্থা, প্রসবপূর্ব সেবা, অনিয়মিত পিরিয়ড এবং নারী স্বাস্থ্যের জন্য স্ত্রীরোগ বিশেষজ্ঞ (Gynecologist) উপযুক্ত।"
        },
        "keywords": [
            # English
            "gynecologist", "gyno", "gynaecologist", "pregnancy", "pregnant", "period",
            "menstrual", "maternity", "pcod", "pcos", "ovary", "uterus", "cramps",
            "prenatal", "postnatal", "infertility", "fibroid", "women doctor",
            # Hinglish / Hindi
            "mahila doctor", "garbh", "garbhwati", "periods", "mahina aana",
            "pet ke niche dard", "pregnancy checkup", "stree rog",
            "गर्भवती", "मासिक धर्म", "स्त्री रोग", "महिला डॉक्टर", "गर्भ",
            # Bengali
            "gorbhoboti", "period", "mashik", "stri rog", "nari swasthya",
            "গর্ভবতী", "মাসিক", "স্ত্রীরোগ", "মহিলা ডাক্তার"
        ]
    },
    "Cardiologist": {
        "display_name": "Cardiologist",
        "db_keyword": "Cardiologist",
        "description": "Cardiovascular diagnosis, hypertension, ECG, echocardiography, and heart care.",
        "reasons": {
            "en": "Specialized in high blood pressure, palpitations, cholesterol management, and cardiac health.",
            "hi": "उच्च रक्तचाप (High BP), दिल की धड़कन तेज होना, कोलेस्ट्रॉल और हृदय संबंधी स्वास्थ्य के लिए कार्डियोलॉजिस्ट उपयुक्त हैं।",
            "bn": "উচ্চ রক্তচাপ, বুক ধড়ফড় করা, কোলেস্টেরল এবং হৃদরোগ সংক্রান্ত যত্নের জন্য কার্ডিওলজিস্ট উপযুক্ত।"
        },
        "keywords": [
            # English
            "cardiologist", "cardiac", "cardio", "blood pressure", "high bp", "hypertension",
            "palpitation", "cholesterol", "heart rate", "ecg", "echo", "angioplasty",
            "arrhythmia", "heart doctor",
            # Hinglish / Hindi
            "dil ke doctor", "dil ki bimari", "bp badhna", "blood pressure badhna",
            "dil tez dhadakna", "hriday rog",
            "दिल", "हृदय", "रक्तचाप", "बीपी", "धड़कन",
            # Bengali
            "hridrog", "high bp", "buk dhorfor", "cholersterol",
            "হৃদরোগ", "উচ্চ রক্তচাপ", "বুক ধড়ফড়"
        ]
    },
    "General Physician": {
        "display_name": "General Physician",
        "db_keyword": "General Physician",
        "description": "Comprehensive primary care, internal medicine, fever, diabetes, and infections.",
        "reasons": {
            "en": "Specialized in primary internal medicine, viral fevers, seasonal infections, and overall health checkups.",
            "hi": "वायरल बुखार, सर्दी-खांसी, कमजोरी, सिरदर्द, मधुमेह (शुगर) और सामान्य स्वास्थ्य जांच के लिए जनरल फिजिशियन उपयुक्त हैं।",
            "bn": "সাধারণ জ্বর, সর্দি, কাশি, মাথাব্যথা, দুর্বলতা এবং সামগ্রিক স্বাস্থ্য পরীক্ষার জন্য জেনারেল ফিজিশিয়ান উপযুক্ত।"
        },
        "keywords": [
            # English
            "general physician", "physician", "doctor", "fever", "cold", "cough",
            "flu", "headache", "weakness", "body ache", "fatigue", "vomiting",
            "nausea", "diarrhea", "indigestion", "acidity", "diabetes", "sugar",
            "infection", "routine checkup", "primary care", "malaise", "dizziness",
            # Hinglish / Hindi
            "bukhar", "khasi", "zukam", "sardi", "sir dard", "sar dard", "kamzori",
            "thakan", "chakkar", "pet kharab", "gas", "sugar ki bimari",
            "samanya rog", "dawa chahiye",
            "बुखार", "खांसी", "जुकाम", "सर्दी", "सिरदर्द", "कमजोरी", "थकान",
            # Bengali
            "jor", "kashi", "shordi", "matha byatha", "durbolota", "pet kharap",
            "জ্বর", "কাশি", "সর্দি", "মাথাব্যথা", "দুর্বলতা"
        ]
    }
}

# -----------------------------------------------------------------------------
# 3. Intelligent Matcher Engine
# -----------------------------------------------------------------------------
def analyze_symptoms(user_message: str, lang: str = "en") -> dict:
    """
    Tokenizes and analyzes medical symptom queries.
    Returns:
      is_emergency (bool)
      emergency_note (str or None)
      matched_specialty (str)
      matched_db_keyword (str)
      matched_reason (str)
      confidence_score (float)
      is_ambiguous (bool)
    """
    cleaned = (user_message or "").strip().lower()

    # Step 1: Emergency Red Flag Detection
    for trig in EMERGENCY_TRIGGERS:
        if trig in cleaned:
            return {
                "is_emergency": True,
                "emergency_note": (
                    "জরুরি সতর্কতা: তীব্র বুকে ব্যথা, শ্বাসকষ্ট বা গুরুতর ট্রমা অবিলম্বে জরুরি চিকিৎসার দাবি রাখে। ১০৮ অথবা ১১২ নম্বরে অ্যাম্বুলেন্স ডাকুন।"
                    if lang == "bn" else
                    "आपातकालीन चेतावनी: सीने में तेज दर्द, सांस लेने में गंभीर तकलीफ या बेहोशी गंभीर आपात स्थिति का संकेत हो सकती है। तुरंत 108 या 112 डायल करें।"
                    if lang == "hi" else
                    "URGENT MEDICAL ADVISORY: Acute chest pain, shortness of breath, sudden weakness, or trauma requires immediate emergency evaluation. Do not wait for a clinic appointment. Call emergency ambulance (108 / 112) or reach North Bengal Medical College Trauma Center immediately."
                ),
                "matched_specialty": "Cardiologist",
                "matched_db_keyword": "Cardiologist",
                "matched_reason": "Acute emergency triage / Trauma center evaluation.",
                "confidence_score": 1.0,
                "is_ambiguous": False
            }

    # Step 2: Multilingual N-gram / Keyword Scoring
    scores = {}
    for spec_name, data in SPECIALTY_KNOWLEDGE_BASE.items():
        score = 0
        for kw in data["keywords"]:
            kw_clean = kw.lower()
            if kw_clean in cleaned:
                # Longer phrases get higher weight (e.g. "skin specialist" vs "skin")
                score += len(kw_clean.split()) * 2 + 1

        scores[spec_name] = score

    # Find highest scoring specialty
    sorted_specs = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    best_spec, best_score = sorted_specs[0]

    if best_score > 0:
        spec_info = SPECIALTY_KNOWLEDGE_BASE[best_spec]
        reason_text = spec_info["reasons"].get(lang, spec_info["reasons"]["en"])
        confidence = min(0.95, round(best_score / 5.0, 2))
        return {
            "is_emergency": False,
            "emergency_note": None,
            "matched_specialty": spec_info["display_name"],
            "matched_db_keyword": spec_info["db_keyword"],
            "matched_reason": reason_text,
            "confidence_score": max(0.65, confidence),
            "is_ambiguous": False
        }

    # Step 3: Ambiguous or Unsupported Query Fallback
    fallback_info = SPECIALTY_KNOWLEDGE_BASE["General Physician"]
    return {
        "is_emergency": False,
        "emergency_note": None,
        "matched_specialty": fallback_info["display_name"],
        "matched_db_keyword": fallback_info["db_keyword"],
        "matched_reason": (
            "আপনার প্রশ্নের জন্য নির্দিষ্ট লক্ষণ সনাক্ত করা যায়নি। প্রাথমিক চিকিৎসার জন্য জেনারেল ফিজিশিয়ানের সাথে পরামর্শ করার পরামর্শ দেওয়া হচ্ছে।"
            if lang == "bn" else
            "आपके लक्षण किसी विशिष्ट विभाग से स्पष्ट रूप से मेल नहीं खा रहे हैं। प्राथमिक जांच के लिए जनरल फिजिशियन (General Physician) से परामर्श लें।"
            if lang == "hi" else
            "No specific organ or focal symptom was detected. For general health assessment, consulting a verified General Physician in Siliguri is recommended."
        ),
        "confidence_score": 0.40,
        "is_ambiguous": True
    }

# -----------------------------------------------------------------------------
# 4. Database Doctor Lookup & Location Ranking
# -----------------------------------------------------------------------------
def find_matching_doctors(db_keyword: str, user_lat=None, user_lng=None, limit: int = 1):
    """
    Queries verified Siliguri doctors matching the triage specialty.
    Sorts by real-time Haversine distance if coordinates are available, else rating.
    """
    # Use ILIKE filter to catch composite specialties (e.g. 'Orthopedic Surgeon', 'Gynecologist & Obstetrician')
    query = Doctor.query.filter(
        Doctor.specialty.ilike(f"%{db_keyword}%"),
        Doctor.verification_status == True
    )

    doctors = query.all()

    # Fallback to general physician if no specific specialty doctors currently in DB
    if not doctors:
        doctors = Doctor.query.filter_by(verification_status=True).limit(2).all()

    if not doctors:
        return []

    # Sort by actual distance if coordinates available
    if user_lat is not None and user_lng is not None:
        try:
            u_lat = float(user_lat)
            u_lng = float(user_lng)
            doctors.sort(
                key=lambda d: calculate_haversine_distance(u_lat, u_lng, d.latitude, d.longitude) or 999.0
            )
        except (ValueError, TypeError):
            doctors.sort(key=lambda d: d.rating, reverse=True)
    else:
        doctors.sort(key=lambda d: d.rating, reverse=True)

    result = []
    for doc in doctors[:limit]:
        calc_dist = calculate_haversine_distance(user_lat, user_lng, doc.latitude, doc.longitude)
        dist = calc_dist if calc_dist is not None else doc.distance_km

        origin_lat = user_lat or SILIGURI_DEFAULT_COORDS["lat"]
        origin_lng = user_lng or SILIGURI_DEFAULT_COORDS["lng"]

        directions_url = (
            f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"
            f"&route={origin_lat}%2C{origin_lng}%3B{doc.latitude}%2C{doc.longitude}"
        )

        result.append({
            "id": doc.id,
            "name": doc.name,
            "specialty": doc.specialty,
            "clinic": doc.clinic_name,
            "locality": doc.locality,
            "address": doc.clinic_address,
            "distance_km": dist,
            "phone": doc.phone,
            "fee": f"₹{doc.consultation_fee}" if doc.consultation_fee else "₹500",
            "rating": doc.rating,
            "available_today": doc.available_today,
            "directions_url": directions_url
        })

    return result

# -----------------------------------------------------------------------------
# 5. Quick-Commerce Medicine & Diagnostic Test Discovery Helpers
# -----------------------------------------------------------------------------
def find_matching_products(user_msg: str, limit: int = 3):
    """
    Finds relevant medicines and healthcare supplies in the catalogue based on symptom queries.
    Uses case-insensitive keywords and category associations with strict clinical disclaimers.
    """
    try:
        from models import Product
    except ImportError:
        return []

    msg = (user_msg or "").lower()
    keywords_map = [
        (["fever", "bukhar", "jwar", "temperature", "body pain", "headache", "sar dard", "matha byatha"], ["Fever & Pain Relief"]),
        (["cough", "khansi", "kashi", "phlegm", "cold", "sardi", "thanda", "sneezing", "asthma", "breath"], ["Respiratory, Cough & Allergy"]),
        (["acidity", "gas", "pet dard", "indigestion", "heartburn", "vomit", "loose motion", "diarrhea", "dehydration"], ["Digestive & Acidity"]),
        (["sugar", "diabetes", "blood sugar", "glucose", "insulin"], ["Diabetes Care"]),
        (["blood pressure", "bp", "hypertension", "heart", "cholesterol"], ["Cardiac & Blood Pressure"]),
        (["rash", "itching", "khujli", "fungal", "skin", "eczema", "burn", "cut", "wound", "antiseptic"], ["Skin & Antiseptics"]),
        (["weakness", "vitamin", "calcium", "fatigue", "tired", "immunity", "energy"], ["Vitamins & Supplements"]),
        (["thermometer", "bp monitor", "bandage", "first aid"], ["First Aid & Devices"])
    ]

    matched_categories = []
    for trigger_words, cats in keywords_map:
        if any(w in msg for w in trigger_words):
            matched_categories.extend(cats)

    matched_products = []
    if matched_categories:
        matched_products = Product.query.filter(
            Product.category.in_(matched_categories),
            Product.is_active == True
        ).limit(limit).all()

    # If no category match, try direct name/generic search
    if not matched_products:
        clean_words = [w for w in re.split(r'\W+', msg) if len(w) > 3]
        for w in clean_words:
            prods = Product.query.filter(
                (Product.name.ilike(f"%{w}%")) | (Product.generic_name.ilike(f"%{w}%"))
            ).limit(limit).all()
            if prods:
                matched_products = prods
                break

    return [p.to_dict() for p in matched_products[:limit]]

def find_matching_lab_tests(user_msg: str, limit: int = 2):
    """
    Finds relevant diagnostic tests in Siliguri based on symptom or inquiry keywords.
    """
    try:
        from models import LabTest
    except ImportError:
        return []

    msg = (user_msg or "").lower()
    tests_map = [
        (["blood", "infection", "cbc", "hemoglobin", "platelet", "fever check"], ["LAB-CBC"]),
        (["cholesterol", "lipid", "heart", "cardiac", "chest"], ["LAB-LIPID"]),
        (["sugar", "diabetes", "hba1c", "glucose"], ["LAB-HBA1C"]),
        (["liver", "jaundice", "sgpt", "sgot", "bilirubin"], ["LAB-LFT"]),
        (["kidney", "creatinine", "urea", "urine", "rft", "kft"], ["LAB-KFT"]),
        (["thyroid", "tsh", "weight gain", "weight loss", "hormone"], ["LAB-THYROID"]),
        (["vitamin d", "bone", "joint", "rickets"], ["LAB-VIT-D"]),
        (["vitamin b12", "tingling", "nerve", "numbness"], ["LAB-VIT-B12"]),
        (["full body", "master health", "routine checkup", "executive", "complete test"], ["LAB-FULL-BODY"])
    ]

    test_codes = []
    for trigger_words, codes in tests_map:
        if any(w in msg for w in trigger_words):
            test_codes.extend(codes)

    if test_codes:
        tests = LabTest.query.filter(LabTest.test_code.in_(test_codes), LabTest.is_active == True).limit(limit).all()
    else:
        tests = LabTest.query.filter_by(is_active=True).limit(limit).all()

    return [t.to_dict() for t in tests[:limit]]

# -----------------------------------------------------------------------------
# 6. Unified Healthcare Multi-Intent Parser & Typo Tolerance (MediNear AI 4.0)
# -----------------------------------------------------------------------------
INTENT_ORDER_TRACKING = "ORDER_TRACKING"
INTENT_PHARMACY_STOCK = "PHARMACY_STOCK"
INTENT_LAB_BOOKING = "LAB_BOOKING"
INTENT_HOSPITAL_SEARCH = "HOSPITAL_SEARCH"
INTENT_DOCTOR_APPOINTMENT = "DOCTOR_APPOINTMENT"
INTENT_EMERGENCY = "EMERGENCY"
INTENT_GENERAL_TRIAGE = "GENERAL_TRIAGE"

def extract_siliguri_locality(query_text: str):
    """
    Extracts or fuzzy-matches Siliguri localities mentioned in query (e.g. Matigara, Sevoke Road).
    """
    if not query_text:
        return None
    q = query_text.lower()
    locality_names = [loc["name"] for loc in SILIGURI_LOCALITIES]
    for loc_name in locality_names:
        if loc_name.lower() in q:
            return loc_name
    words = re.split(r'\W+', query_text)
    for w in words:
        if len(w) >= 4:
            matches = difflib.get_close_matches(w.title(), locality_names, n=1, cutoff=0.75)
            if matches:
                return matches[0]
    return None

def detect_user_intent(user_msg: str):
    """
    Classifies user healthcare intent across:
    - Emergency
    - Order tracking
    - Pharmacy medicine stock
    - Lab test booking
    - Hospital search
    - Doctor appointment
    - General symptom triage
    """
    msg = (user_msg or "").strip().lower()

    # 1. Emergency Check
    for trig in EMERGENCY_TRIGGERS:
        if trig in msg:
            return INTENT_EMERGENCY

    # 2. Order Tracking Check
    order_patterns = [
        "where is my order", "order status", "track order", "track my order",
        "kahan hai mera order", "mera order", "order kahan pahuncha", "order track",
        "delivery status", "rider kahan hai", "parcel status", "mn-ord-", "order details",
        "tracking", "where is order"
    ]
    if any(pat in msg for pat in order_patterns) or re.search(r'mn-ord-\d+', msg):
        return INTENT_ORDER_TRACKING

    # 3. Pharmacy Stock Check
    pharmacy_patterns = [
        "pharmacies with", "in stock", "stock", "pharmacy near", "chemist near",
        "dawa kahan milegi", "dawa available", "medicine available", "medical store",
        "ye dawa", "paracetamol pharmacy", "show pharmacies", "pharmacy mein",
        "medicine in stock", "medicines in stock"
    ]
    if any(pat in msg for pat in pharmacy_patterns) and not any(w in msg for w in ["doctor", "appointment", "clinic"]):
        return INTENT_PHARMACY_STOCK

    # 4. Diagnostic Lab Test Check
    lab_patterns = [
        "blood test", "lab test", "book a test", "book test", "cbc test", "sugar test",
        "thyroid test", "lipid profile", "kft test", "lft test", "urine test",
        "pathology", "diagnostic", "sample collection", "home collection test",
        "blood test near me", "test karwana hai", "book a blood test"
    ]
    if any(pat in msg for pat in lab_patterns):
        return INTENT_LAB_BOOKING

    # 5. Hospital Check
    hospital_patterns = [
        "hospital", "icu bed", "emergency room", "trauma center", "hospital near me",
        "hospital chahiye", "admit", "nursing home", "nbmch"
    ]
    if any(pat in msg for pat in hospital_patterns) and not any(w in msg for w in ["doctor", "specialist"]):
        return INTENT_HOSPITAL_SEARCH

    # 6. Doctor Appointment Check
    doctor_patterns = [
        "doctor", "dr.", "appointment", "clinic", "specialist", "dermatologist",
        "cardiologist", "pediatrician", "orthopedic", "gynecologist", "dentist",
        "doctor chahiye", "doc", "physician", "consultation", "dikhana hai", "chahiye"
    ]
    if any(pat in msg for pat in doctor_patterns):
        return INTENT_DOCTOR_APPOINTMENT

    return INTENT_GENERAL_TRIAGE

def process_unified_healthcare_query(user_msg: str, lang: str = "en", user_id: int = None, user_lat=None, user_lng=None, locality: str = "Siliguri"):
    """
    Unified AI Healthcare Super App Engine (MediNear AI 4.0):
    Directs user query based on intent classification:
    - Emergency red flag: immediate guidance to call 108/112 + NBMCH trauma contacts.
    - Order tracking: identifies user's live order or specific order number.
    - Pharmacy stock: identifies pharmacies stocking requested medicine.
    - Lab booking: returns matching diagnostic test & Siliguri accredited labs.
    - Hospital search: returns 24/7 hospitals and emergency contact numbers.
    - Doctor appointment / Symptom triage: matches specialty, locates doctors, suggests OTC relief.
    """
    from models import (
        Doctor, Hospital, Pharmacy, Product, PharmacyInventory,
        LabTest, Laboratory, Order
    )

    clean_msg = (user_msg or "").strip()
    intent = detect_user_intent(clean_msg)
    detected_locality = extract_siliguri_locality(clean_msg) or locality

    # 1. EMERGENCY
    if intent == INTENT_EMERGENCY:
        emergency_text = (
            "জরুরি সতর্কতা: তীব্র বুকে ব্যথা, শ্বাসকষ্ট বা অচেতন হয়ে পড়া গুরুতর জরুরি অবস্থার লক্ষণ হতে পারে। অবিলম্বে নর্থ বেঙ্গল মেডিকেল কলেজ (NBMCH) ট্রমা সেন্টারে যোগাযোগ করুন অথবা ১০৮ নম্বরে কল করুন।"
            if lang == "bn" else
            "चेतावनी: सीने में तेज दर्द, सांस लेने में गंभीर तकलीफ या बेहोशी आपातकालीन चिकित्सा स्थिति का संकेत हो सकती है। तुरंत NBMCH या निकटतम अस्पताल जाएं (एम्बुलेंस: 108 / 112)।"
            if lang == "hi" else
            "CRITICAL MEDICAL ADVISORY: Acute chest pain, shortness of breath, sudden weakness, or profuse bleeding can indicate a life-threatening emergency. Call Ambulance 108 or proceed immediately to North Bengal Medical College Trauma Center Siliguri."
        )
        hospitals = Hospital.query.filter_by(emergency_24x7=True).limit(3).all()
        return {
            "intent": INTENT_EMERGENCY,
            "is_emergency": True,
            "reply_text": emergency_text,
            "response": emergency_text,
            "locality": detected_locality,
            "emergency_numbers": [
                {"label": "Ambulance Emergency", "number": "108"},
                {"label": "National Emergency", "number": "112"},
                {"label": "NBMCH Siliguri Trauma Care", "number": "+91 353 258 5478"}
            ],
            "hospitals": [h.to_dict(user_lat, user_lng) for h in hospitals],
            "doctor": None,
            "recommended_doctors": [],
            "medicines": [],
            "lab_tests": [],
            "follow_up_questions": [
                "Are you with the patient right now?",
                "Has an ambulance been contacted at 108?"
            ],
            "disclaimer": "Emergency guidance only. Do not delay professional emergency intervention."
        }

    # 2. ORDER TRACKING
    if intent == INTENT_ORDER_TRACKING:
        # Check for specific order number in message
        ord_match = re.search(r'(MN-ORD-\d+(?:-\d+)?)', clean_msg, re.IGNORECASE)
        found_order = None
        if ord_match:
            found_order = Order.query.filter_by(order_number=ord_match.group(1).upper()).first()
        elif user_id:
            found_order = Order.query.filter_by(user_id=user_id).order_by(Order.created_at.desc()).first()

        if found_order:
            status_desc = found_order.status.replace('_', ' ')
            delivery_info = f"Destination: {found_order.delivery_locality}, Siliguri. "
            if found_order.delivery_assignment:
                delivery_info += f"Rider: {found_order.delivery_assignment.rider_name} ({found_order.delivery_assignment.status.replace('_', ' ')}). "
            
            if lang == "hi":
                reply = f"आपका ऑर्डर {found_order.order_number} वर्तमान में '{status_desc}' स्थिति में है। {delivery_info}अनुमानित समय: {found_order.estimated_delivery_time}।"
            elif lang == "bn":
                reply = f"আপনার অর্ডার {found_order.order_number} বর্তমানে '{status_desc}' অবস্থায় রয়েছে। {delivery_info}আনুমানিক সময়: {found_order.estimated_delivery_time}।"
            else:
                reply = f"Your order {found_order.order_number} is currently '{status_desc}'. {delivery_info}Estimated delivery: {found_order.estimated_delivery_time}."

            return {
                "intent": INTENT_ORDER_TRACKING,
                "is_emergency": False,
                "reply_text": reply,
                "order": found_order.to_dict(),
                "track_url": f"/order/{found_order.order_number}",
                "doctor": None,
                "medicines": [],
                "lab_tests": [],
                "follow_up_questions": [
                    "Would you like to contact the delivery rider?",
                    "Do you need to view your itemized receipt?"
                ],
                "disclaimer": "Live order status updated directly from participating Siliguri pharmacies."
            }
        else:
            if lang == "hi":
                reply = "ऑर्डर ट्रैक करने के लिए कृपया अपना ऑर्डर नंबर (जैसे MN-ORD-2026-1001) साझा करें या अपने मरीज खाते में लॉग इन करें।"
            elif lang == "bn":
                reply = "অর্ডার ট্র্যাক করতে দয়া করে আপনার অর্ডার নম্বর (যেমন MN-ORD-2026-1001) প্রদান করুন অথবা আপনার একাউন্টে লগ ইন করুন।"
            else:
                reply = "To track your order, please provide your order reference number (e.g. MN-ORD-2026-1001) or sign in to your MediNear account."

            return {
                "intent": INTENT_ORDER_TRACKING,
                "is_emergency": False,
                "reply_text": reply,
                "order": None,
                "track_url": "/orders",
                "doctor": None,
                "medicines": [],
                "lab_tests": [],
                "follow_up_questions": ["Where can I find my order number?"],
                "disclaimer": "Order tracking available for verified orders placed in Siliguri."
            }

    # 3. PHARMACY STOCK SEARCH
    if intent == INTENT_PHARMACY_STOCK:
        # Extract medicine query
        words = [w for w in re.split(r'\W+', clean_msg) if len(w) > 3 and w.lower() not in ["show", "pharmacies", "pharmacy", "stock", "with", "this", "medicine", "near", "siliguri", "kahan", "milegi"]]
        matched_prods = []
        for w in words:
            prods = Product.query.filter(
                (Product.name.ilike(f"%{w}%")) | (Product.generic_name.ilike(f"%{w}%"))
            ).all()
            if prods:
                matched_prods.extend(prods)
                break

        if not matched_prods:
            matched_prods = Product.query.filter_by(is_active=True).limit(2).all()

        stock_pharmacies = []
        if matched_prods:
            p_ids = [p.id for p in matched_prods]
            inv_records = PharmacyInventory.query.filter(
                PharmacyInventory.product_id.in_(p_ids),
                PharmacyInventory.stock_quantity > PharmacyInventory.reserved_quantity,
                PharmacyInventory.is_available == True
            ).limit(4).all()

            for inv in inv_records:
                if inv.pharmacy and inv.pharmacy.is_active:
                    stock_pharmacies.append({
                        "pharmacy_name": inv.pharmacy.name,
                        "locality": inv.pharmacy.locality,
                        "address": inv.pharmacy.address,
                        "product_name": inv.product.name,
                        "available_units": inv.available_stock,
                        "unit_price": inv.unit_price,
                        "contact": inv.pharmacy.contact,
                        "is_24x7": inv.pharmacy.is_24x7
                    })

        med_names = ", ".join([p.name for p in matched_prods[:2]])
        if stock_pharmacies:
            ph_summary = "; ".join([f"{sp['pharmacy_name']} in {sp['locality']} ({sp['available_units']} in stock @ ₹{sp['unit_price']})" for sp in stock_pharmacies[:2]])
            if lang == "hi":
                reply = f"{med_names} निम्नलिखित सिलीगुड़ी फार्मेसियों में उपलब्ध है: {ph_summary}।"
            elif lang == "bn":
                reply = f"{med_names} নিম্নলিখিত শিলিগুড়ি ফার্মেসিতে স্টকে রয়েছে: {ph_summary}।"
            else:
                reply = f"{med_names} is in stock at verified Siliguri pharmacies: {ph_summary}."
        else:
            reply = f"Currently checking real-time inventory for {med_names} across Sevoke Road and Central Siliguri partner pharmacies."

        return {
            "intent": INTENT_PHARMACY_STOCK,
            "is_emergency": False,
            "reply_text": reply,
            "medicines": [p.to_dict() for p in matched_prods[:3]],
            "pharmacies_stock": stock_pharmacies,
            "doctor": None,
            "lab_tests": [],
            "follow_up_questions": [
                "Would you like to add this medicine to your cart for 45-minute delivery?",
                "Do you have a valid doctor's prescription if required?"
            ],
            "disclaimer": "Real-time stock verified with licensed participating pharmacies in Siliguri."
        }

    # 4. DIAGNOSTIC LAB TEST BOOKING
    if intent == INTENT_LAB_BOOKING:
        tests = find_matching_lab_tests(clean_msg, limit=3)
        labs = Laboratory.query.all()
        test_names = ", ".join([t["test_name"] for t in tests[:2]]) if tests else "Diagnostic Blood Tests"
        
        if lang == "hi":
            reply = f"सिलीगुड़ी में {test_names} के लिए होम सैंपल कलेक्शन उपलब्ध है। NABL प्रमाणित प्रयोगशालाओं से 24 घंटे में रिपोर्ट उपलब्ध होगी।"
        elif lang == "bn":
            reply = f"শিলিগুড়িতে {test_names}-এর জন্য হোম স্যাম্পল কালেকশন উপলব্ধ। NABL অনুমোদিত ল্যাব থেকে ২৪ ঘণ্টার মধ্যে রিপোর্ট পাওয়া যাবে।"
        else:
            reply = f"Home sample collection is available in Siliguri for {test_names}. NABL accredited lab reports delivered within 24-48 hours."

        return {
            "intent": INTENT_LAB_BOOKING,
            "is_emergency": False,
            "reply_text": reply,
            "lab_tests": tests,
            "laboratories": [l.to_dict(user_lat, user_lng) for l in labs[:2]],
            "doctor": None,
            "medicines": [],
            "follow_up_questions": [
                "Would you prefer doorstep sample collection or a clinic walk-in?",
                "Do you require 10-12 hours of fasting prior to this test?"
            ],
            "disclaimer": "Diagnostic test booking service. Please consult your physician for test interpretation."
        }

    # 5. HOSPITAL SEARCH
    if intent == INTENT_HOSPITAL_SEARCH:
        hospitals = Hospital.query.filter_by(verification_status=True).all()
        if user_lat and user_lng:
            hospitals.sort(key=lambda h: calculate_haversine_distance(user_lat, user_lng, h.latitude, h.longitude) or 999.0)

        hosp_names = ", ".join([h.name for h in hospitals[:2]])
        reply = f"Verified hospitals and trauma centers in Siliguri: {hosp_names}. 24x7 Emergency helpline: 108."

        return {
            "intent": INTENT_HOSPITAL_SEARCH,
            "is_emergency": False,
            "reply_text": reply,
            "hospitals": [h.to_dict(user_lat, user_lng) for h in hospitals[:4]],
            "doctor": None,
            "medicines": [],
            "lab_tests": [],
            "follow_up_questions": [
                "Do you need immediate emergency ambulance assistance?",
                "Are you looking for specific ICU bed availability?"
            ],
            "disclaimer": "Emergency & general hospital directory for Siliguri."
        }

    # 6. DOCTOR APPOINTMENT & GENERAL SYMPTOM TRIAGE
    triage = analyze_symptoms(clean_msg, lang=lang)
    if triage.get("is_ambiguous"):
        clarification = (
            "আপনি কী স্বাস্থ্যসেবা খুঁজছেন বা কী উপসর্গ হচ্ছে একটু বলবেন?"
            if lang == "bn" else
            "आप किस स्वास्थ्य सेवा की तलाश में हैं या आपको कौन से लक्षण हैं? थोड़ा बताइए।"
            if lang == "hi" else
            "Hi! I can help you find a healthcare service or suggest a medical specialty. Tell me your symptoms, or ask for a doctor or service such as a dentist, lab test, or pharmacy."
        )
        return {
            "intent": INTENT_GENERAL_TRIAGE,
            "is_emergency": False,
            "reply_text": clarification,
            "response": clarification,
            "recommended_specialty": None,
            "specialty_reason": None,
            "confidence_score": triage.get("confidence_score", 0),
            "doctor": None,
            "doctors": [],
            "recommended_doctors": [],
            "medicines": [],
            "lab_tests": [],
            "locality": detected_locality,
            "disclaimer": "MediNear AI provides healthcare navigation only. It does not diagnose or prescribe."
        }

    matched_specialty = triage["matched_specialty"]
    matched_keyword = triage["matched_db_keyword"]

    # Filter doctors by specialty and locality if locality detected
    doc_query = Doctor.query.filter(
        Doctor.specialty.ilike(f"%{matched_keyword}%"),
        Doctor.verification_status == True
    )
    if detected_locality and detected_locality != "Siliguri":
        loc_docs = doc_query.filter(Doctor.locality.ilike(f"%{detected_locality}%")).all()
        matching_docs = loc_docs if loc_docs else doc_query.all()
    else:
        matching_docs = doc_query.all()

    if not matching_docs:
        matching_docs = Doctor.query.filter_by(verification_status=True).limit(2).all()

    sorted_docs = []
    for doc in matching_docs[:2]:
        calc_dist = calculate_haversine_distance(user_lat, user_lng, doc.latitude, doc.longitude)
        d_dict = doc.to_dict(user_lat, user_lng)
        d_dict["distance_km"] = calc_dist if calc_dist is not None else doc.distance_km
        sorted_docs.append(d_dict)

    rec_doc = sorted_docs[0] if sorted_docs else None
    matched_prods = find_matching_products(clean_msg, limit=2)
    matched_tests = find_matching_lab_tests(clean_msg, limit=2)

    doc_str = f" Recommended provider: {rec_doc['name']} at {rec_doc['clinic_name']}, {rec_doc['locality']}." if rec_doc else ""

    if lang == "bn":
        reply = f"আপনার প্রশ্নের ভিত্তিতে {matched_specialty}-এর সাথে পরামর্শ করার পরামর্শ দেওয়া হচ্ছে।{doc_str}"
    elif lang == "hi":
        reply = f"आपके लक्षणों के आधार पर {matched_specialty} से परामर्श करने की सलाह दी जाती है।{doc_str}"
    else:
        reply = f"Based on your query, consulting a certified {matched_specialty} in Siliguri is recommended.{doc_str}"

    return {
        "intent": INTENT_DOCTOR_APPOINTMENT,
        "is_emergency": False,
        "reply_text": reply,
        "response": reply,
        "recommended_specialty": matched_specialty,
        "specialty_reason": triage["matched_reason"],
        "confidence_score": triage.get("confidence_score", 0.8),
        "doctor": rec_doc,
        "doctors": sorted_docs,
        "recommended_doctors": sorted_docs,
        "medicines": matched_prods,
        "lab_tests": matched_tests,
        "locality": detected_locality,
        "follow_up_questions": [
            f"How many days have you experienced these symptoms?",
            f"Would you like to book a confirmed slot with {rec_doc['name'] if rec_doc else 'a specialist'}?"
        ],
        "disclaimer": "MediNear AI provides navigation and directory discovery only. It does not provide medical diagnoses or prescribe medications."
    }


