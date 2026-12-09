"""
MediNear AI 2.0 — Smart Multi-Factor Doctor Matching Service (doctor_matcher_service.py)
Ranks doctors using transparent, multi-dimensional clinical heuristics:
specialty relevance, distance proximity, fee budget, language preference, and availability,
generating explainable 'Why Recommended' insight badges.
"""

import logging
from models import Doctor, SILIGURI_DEFAULT_COORDS, calculate_haversine_distance

logger = logging.getLogger("medinear.doctor_matcher")

# Mapping of common health queries & symptoms to medical specialties
SYMPTOM_SPECIALTY_MAP = {
    "fever": "General Physician",
    "cough": "General Physician",
    "cold": "General Physician",
    "weakness": "General Physician",
    "diabetes": "General Physician",
    "blood sugar": "General Physician",
    "chest pain": "Cardiologist",
    "heart": "Cardiologist",
    "palpitations": "Cardiologist",
    "high bp": "Cardiologist",
    "skin": "Dermatologist",
    "rash": "Dermatologist",
    "itching": "Dermatologist",
    "acne": "Dermatologist",
    "hair fall": "Dermatologist",
    "tooth": "Dentist",
    "teeth": "Dentist",
    "gum": "Dentist",
    "cavity": "Dentist",
    "child": "Pediatrician",
    "baby": "Pediatrician",
    "infant": "Pediatrician",
    "vaccination": "Pediatrician",
    "pregnancy": "Gynecologist & Obstetrician",
    "period": "Gynecologist & Obstetrician",
    "women": "Gynecologist & Obstetrician",
    "pcos": "Gynecologist & Obstetrician",
    "bone": "Orthopedic Surgeon",
    "joint": "Orthopedic Surgeon",
    "fracture": "Orthopedic Surgeon",
    "knee pain": "Orthopedic Surgeon",
    "back pain": "Orthopedic Surgeon",
    "ear": "ENT Specialist",
    "nose": "ENT Specialist",
    "throat": "ENT Specialist",
    "sinus": "ENT Specialist",
    "eye": "Eye Specialist",
    "vision": "Eye Specialist",
    "cataract": "Eye Specialist",
    "urine": "Urologist",
    "kidney stone": "Urologist",
    "prostate": "Urologist",
    "brain": "Neurosurgeon",
    "spine surgery": "Neurosurgeon",
    "diet": "Dietitian & Nutritionist",
    "nutrition": "Dietitian & Nutritionist",
    "weight loss": "Dietitian & Nutritionist"
}

def match_doctors_smart(
    query_text: str = None,
    specialty_filter: str = None,
    locality_filter: str = None,
    max_fee: int = None,
    preferred_language: str = None,
    user_lat: float = None,
    user_lng: float = None,
    limit: int = 15
) -> list[dict]:
    """
    Computes a multi-factor match score (0-100%) for doctors based on:
    1. Specialty & symptom match (max 40 pts)
    2. Proximity / distance (max 25 pts)
    3. Fee budget fit (max 15 pts)
    4. Language fluency match (max 10 pts)
    5. Availability & rating (max 10 pts)
    """
    # Track whether user GPS coordinates were provided or defaults were used
    location_source = "gps" if (user_lat is not None and user_lng is not None) else "default"
    ref_lat = user_lat if user_lat is not None else SILIGURI_DEFAULT_COORDS["lat"]
    ref_lng = user_lng if user_lng is not None else SILIGURI_DEFAULT_COORDS["lng"]

    # Deduce target specialty from query if not explicitly passed
    target_specialty = specialty_filter
    if not target_specialty and query_text:
        q_lower = query_text.lower()
        for symp, spec in SYMPTOM_SPECIALTY_MAP.items():
            if symp in q_lower:
                target_specialty = spec
                break

    all_doctors = Doctor.query.filter_by(verification_status=True).all()
    ranked = []

    for doc in all_doctors:
        score = 0
        reasons = []

        # 1. Specialty / Query Match (Max 40 pts)
        if target_specialty:
            if target_specialty.lower() in doc.specialty.lower() or doc.specialty.lower() in target_specialty.lower():
                score += 40
                reasons.append(f"Specializes in {doc.specialty}")
            elif query_text and any(word in doc.about.lower() for word in query_text.lower().split() if len(word) > 3):
                score += 25
                reasons.append("Clinical background matches your symptoms")
            else:
                score += 5
        elif query_text:
            q_lower = query_text.lower()
            if q_lower in doc.name.lower() or q_lower in doc.clinic_name.lower():
                score += 40
                reasons.append("Exact name or clinic match")
            elif any(word in doc.specialty.lower() for word in q_lower.split() if len(word) > 3):
                score += 35
                reasons.append(f"Matches specialty: {doc.specialty}")
            elif any(word in doc.about.lower() for word in q_lower.split() if len(word) > 3):
                score += 20
                reasons.append("Clinical description matches query")
            else:
                score += 10
        else:
            score += 30  # Baseline when browsing all

        # 2. Location & Distance Proximity (Max 25 pts)
        dist = calculate_haversine_distance(ref_lat, ref_lng, doc.latitude, doc.longitude) or 2.0
        if locality_filter and locality_filter.lower() in doc.locality.lower():
            score += 25
            reasons.append(f"Located directly in {doc.locality}")
        elif dist <= 2.0:
            score += 25
            reasons.append(f"Nearby ({dist:.1f} km away in {doc.locality})")
        elif dist <= 5.0:
            score += 20
            reasons.append(f"Short transit ({dist:.1f} km away)")
        elif dist <= 10.0:
            score += 15
        else:
            score += 8

        # 3. Consultation Fee / Budget Fit (Max 15 pts)
        doc_fee = doc.consultation_fee or 500
        if max_fee:
            if doc_fee <= max_fee:
                score += 15
                reasons.append(f"Fee ₹{doc_fee} fits your budget limit (₹{max_fee})")
            elif doc_fee <= max_fee * 1.25:
                score += 8
            else:
                score += 2
        else:
            if doc_fee <= 500:
                score += 15
                reasons.append(f"Affordable consultation fee (₹{doc_fee})")
            elif doc_fee <= 800:
                score += 12
            else:
                score += 8

        # 4. Language Fluency Match (Max 10 pts)
        doc_langs = [l.lower() for l in doc.languages_list]
        if preferred_language:
            pref = preferred_language.lower()
            if pref in doc_langs:
                score += 10
                reasons.append(f"Fluent in {preferred_language.capitalize()}")
            else:
                score += 4
        else:
            # Default positive for multilingual practitioners (Bengali + Hindi + English)
            if "bengali" in doc_langs and "hindi" in doc_langs:
                score += 10
                reasons.append("Fluent in Bengali, Hindi & English")
            else:
                score += 7

        # 5. Availability & Ratings (Max 10 pts)
        if doc.available_today:
            score += 5
            reasons.append("Available today for appointments")
        else:
            score += 2

        if doc.rating >= 4.8:
            score += 5
            reasons.append(f"Top patient rating ({doc.rating} ★)")
        elif doc.rating >= 4.5:
            score += 3
        else:
            score += 1

        total_score = min(100, max(20, score))

        # Build Explainable Recommendation Badge Text
        # E.g.: "⭐ 94% Match: Specializes in Dermatology, located 1.0 km away in Sevoke Road, fluent in Hindi & Bengali, fee ₹400."
        badge_summary = " • ".join(reasons[:4]) if reasons else f"Recommended {doc.specialty} in {doc.locality}"

        doc_dict = doc.to_dict()
        doc_dict["match_score"] = total_score
        doc_dict["distance_km"] = round(dist, 1)
        doc_dict["location_source"] = location_source
        doc_dict["match_reasons"] = reasons
        doc_dict["recommendation_badge"] = f"⭐ {total_score}% Match: {badge_summary}"

        ranked.append(doc_dict)

    # Sort descending by match score, then distance ascending
    ranked.sort(key=lambda d: (-d["match_score"], d["distance_km"]))
    return ranked[:limit]
