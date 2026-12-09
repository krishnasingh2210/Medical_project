"""
MediNear AI 2.0 — Safety-First Emergency SOS & Medical Card Service (sos_service.py)
Coordinates emergency geolocation, hospital routing, medical ID card generation,
and hackathon-safe simulated dispatch alerts.
"""

import re
import json
import logging
from datetime import datetime

from models import (
    db, get_utc_now, User, PatientHealthProfile, Hospital,
    MedicineSchedule, EmergencySOSLog, EmergencyContact, SILIGURI_DEFAULT_COORDS,
    calculate_haversine_distance
)

logger = logging.getLogger("medinear.sos")

# National Emergency Numbers
EMERGENCY_HELPLINES = [
    {"name": "National Emergency Number (India)", "number": "112", "type": "All Emergencies", "desc": "Official Police, Fire & Medical Emergency Helpline"},
    {"name": "National Ambulance Service", "number": "108", "type": "Ambulance", "desc": "24x7 Emergency Medical Transport"},
    {"name": "Siliguri Police Emergency", "number": "100", "type": "Police", "desc": "Siliguri Police Commissionerate Control Room"},
    {"name": "Disaster Management Cell", "number": "1070", "type": "Disaster", "desc": "North Bengal Disaster Helpline"}
]

DEMO_NOTICE_TEXT = "DEMO MODE — No real emergency alert is being sent."
SAFETY_DISCLAIMER_TEXT = "This feature assists with emergency communication. It does not replace emergency services."


def validate_phone_number(phone: str) -> tuple[bool, str]:
    """Validates phone numbers (supports +91, spaces, hyphens; requires 10 to 15 digits)."""
    cleaned = (phone or "").strip()
    if not cleaned:
        return False, "Phone number is required."
    if not re.match(r"^\+?[\d\s\-()]{10,20}$", cleaned):
        return False, "Phone number contains invalid characters."
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 10 or len(digits) > 15:
        return False, "Phone number must contain between 10 and 15 digits."
    return True, cleaned


def _sync_primary_contact_to_profile(user_id: int):
    """Keeps User.emergency_contact and PatientHealthProfile synced with primary EmergencyContact."""
    primary = EmergencyContact.query.filter_by(user_id=user_id).order_by(
        EmergencyContact.is_primary.desc(), EmergencyContact.id.asc()
    ).first()
    user = db.session.get(User, user_id)
    profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
    if primary:
        if user:
            user.emergency_contact = f"{primary.phone} ({primary.name})"
        if profile:
            profile.emergency_contact_name = primary.name
            profile.emergency_contact_phone = primary.phone
            profile.emergency_contact_relation = primary.relationship
    db.session.commit()


def list_emergency_contacts(user_id: int) -> list[dict]:
    """Returns user's saved emergency contacts; imports profile contact on first load if none exist."""
    contacts = EmergencyContact.query.filter_by(user_id=user_id).order_by(
        EmergencyContact.is_primary.desc(), EmergencyContact.id.asc()
    ).all()

    if not contacts:
        user = db.session.get(User, user_id)
        profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
        seed_phone = None
        seed_name = "Primary Family Contact"
        seed_rel = "Family"
        if profile and profile.emergency_contact_phone:
            seed_phone = profile.emergency_contact_phone
            seed_name = profile.emergency_contact_name or seed_name
            seed_rel = profile.emergency_contact_relation or seed_rel
        elif user and user.emergency_contact:
            # Extract digits/phone part cleanly
            seed_phone = user.emergency_contact.split("(")[0].strip()

        if seed_phone:
            ok, _ = validate_phone_number(seed_phone)
            if ok:
                ec = EmergencyContact(
                    user_id=user_id,
                    name=seed_name,
                    phone=seed_phone,
                    relationship=seed_rel,
                    is_primary=True
                )
                db.session.add(ec)
                db.session.commit()
                contacts = [ec]

    return [c.to_dict() for c in contacts]


def add_emergency_contact(user_id: int, name: str, phone: str, relationship: str = "Family", is_primary: bool = False) -> tuple[dict, int]:
    """Adds a validated emergency contact for the authenticated user."""
    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return {"success": False, "message": "Contact name must be at least 2 characters."}, 400

    valid, clean_phone_or_err = validate_phone_number(phone)
    if not valid:
        return {"success": False, "message": clean_phone_or_err}, 400

    existing_count = EmergencyContact.query.filter_by(user_id=user_id).count()
    if existing_count == 0:
        is_primary = True

    if is_primary:
        EmergencyContact.query.filter_by(user_id=user_id).update({"is_primary": False})

    contact = EmergencyContact(
        user_id=user_id,
        name=clean_name,
        phone=clean_phone_or_err,
        relationship=(relationship or "Family").strip(),
        is_primary=bool(is_primary)
    )
    db.session.add(contact)
    db.session.commit()
    _sync_primary_contact_to_profile(user_id)
    return {"success": True, "message": "Emergency contact saved.", "contact": contact.to_dict()}, 201


def update_emergency_contact(user_id: int, contact_id: int, name: str = None, phone: str = None, relationship: str = None, is_primary: bool = None) -> tuple[dict, int]:
    """Updates an existing emergency contact owned by the authenticated user."""
    contact = EmergencyContact.query.filter_by(id=contact_id, user_id=user_id).first()
    if not contact:
        return {"success": False, "message": "Emergency contact not found or unauthorized."}, 404

    if name is not None:
        clean_name = name.strip()
        if len(clean_name) < 2:
            return {"success": False, "message": "Contact name must be at least 2 characters."}, 400
        contact.name = clean_name

    if phone is not None:
        valid, clean_phone_or_err = validate_phone_number(phone)
        if not valid:
            return {"success": False, "message": clean_phone_or_err}, 400
        contact.phone = clean_phone_or_err

    if relationship is not None:
        contact.relationship = relationship.strip() or "Family"

    if is_primary is True:
        EmergencyContact.query.filter_by(user_id=user_id).update({"is_primary": False})
        contact.is_primary = True

    db.session.commit()
    _sync_primary_contact_to_profile(user_id)
    return {"success": True, "message": "Emergency contact updated.", "contact": contact.to_dict()}, 200


def delete_emergency_contact(user_id: int, contact_id: int) -> tuple[dict, int]:
    """Deletes an emergency contact owned by the authenticated user."""
    contact = EmergencyContact.query.filter_by(id=contact_id, user_id=user_id).first()
    if not contact:
        return {"success": False, "message": "Emergency contact not found or unauthorized."}, 404

    db.session.delete(contact)
    db.session.commit()
    _sync_primary_contact_to_profile(user_id)
    return {"success": True, "message": "Emergency contact removed."}, 200

# -----------------------------------------------------------------------------
# 1. Emergency Medical ID Card Generator
# -----------------------------------------------------------------------------
def get_emergency_medical_card(user_id: int) -> dict:
    """Generates a shareable, vital Emergency Medical Card from patient records."""
    user = db.session.get(User, user_id)
    if not user:
        return {"success": False, "message": "User not found."}, 404

    profile = user.health_profile
    active_meds = MedicineSchedule.query.filter_by(user_id=user_id, is_active=True).all()
    med_names = [f"{m.medicine_name} ({m.dosage})" for m in active_meds]

    allergies = profile.allergies_list if profile else []
    conditions = profile.chronic_conditions_list if profile else []

    age = None
    if profile and profile.date_of_birth:
        today = datetime.now().date()
        age = today.year - profile.date_of_birth.year - (
            (today.month, today.day) < (profile.date_of_birth.month, profile.date_of_birth.day)
        )

    contacts = list_emergency_contacts(user_id)
    primary_contact = contacts[0] if contacts else None

    emergency_phone = (
        (primary_contact["phone"] if primary_contact else None)
        or (profile.emergency_contact_phone if profile and profile.emergency_contact_phone else None)
        or user.emergency_contact
        or "Not Added"
    )
    emergency_name = (
        (primary_contact["name"] if primary_contact else None)
        or (profile.emergency_contact_name if profile and profile.emergency_contact_name else None)
        or "Emergency Contact"
    )
    blood_group = profile.blood_group if (profile and profile.blood_group) else (user.blood_group or "O+ (Positive)")

    card = {
        "full_name": user.name,
        "patient_name": user.name,
        "age": age or 32,
        "gender": profile.gender if profile else "Not Specified",
        "blood_group": blood_group,
        "emergency_contact": emergency_phone,
        "emergency_contact_phone": emergency_phone,
        "emergency_contact_name": emergency_name,
        "emergency_contacts": contacts,
        "allergies": allergies if allergies else ["No known drug allergies reported"],
        "chronic_conditions": conditions if conditions else ["None declared"],
        "active_medications": med_names if med_names else ["No daily medications"],
        "emergency_notes": profile.lifestyle_notes if (profile and profile.lifestyle_notes) else "Patient carries MediNear AI digital health profile.",
        "card_id": f"MN-EMERGENCY-{user.id:04d}",
        "generated_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
        "demo_notice": DEMO_NOTICE_TEXT,
        "safety_disclaimer": SAFETY_DISCLAIMER_TEXT
    }

    return {"success": True, "emergency_card": card}

# -----------------------------------------------------------------------------
# 2. Emergency SOS Trigger & Proximity Coordinator
# -----------------------------------------------------------------------------
def trigger_emergency_sos(user_id: int, lat: float = None, lng: float = None, locality: str = None, emergency_type: str = "Acute Medical Emergency") -> tuple[dict, int]:
    """
    Handles emergency SOS trigger: locates nearest 24/7 trauma hospitals,
    snapshots the medical card, creates audit log, and outputs simulated alerts.
    """
    user = db.session.get(User, user_id)
    if not user:
        return {"success": False, "message": "User not found."}, 404

    use_lat = lat if lat is not None else SILIGURI_DEFAULT_COORDS["lat"]
    use_lng = lng if lng is not None else SILIGURI_DEFAULT_COORDS["lng"]
    use_locality = locality or "Siliguri Central Medical Corridor"

    # 1. Find Nearest 24/7 Emergency Hospitals
    hospitals = Hospital.query.filter_by(emergency_24x7=True).all()
    scored_hospitals = []
    for h in hospitals:
        dist = calculate_haversine_distance(use_lat, use_lng, h.latitude, h.longitude) or 2.0
        scored_hospitals.append({
            "name": h.name,
            "category": h.category,
            "address": h.address,
            "locality": h.locality,
            "distance_km": round(dist, 1),
            "emergency_contact": h.emergency_contact or "0353 258 5478",
            "icu_beds": h.icu_beds_available,
            "lat": h.latitude,
            "lng": h.longitude
        })
    scored_hospitals.sort(key=lambda x: x["distance_km"])
    nearest_hospitals = scored_hospitals[:4]

    # 2. Get Medical Snapshot
    card_data = get_emergency_medical_card(user_id).get("emergency_card", {})
    saved_contacts = card_data.get("emergency_contacts", [])

    # 3. Contacts Prepared for Manual Share (Never claims an alert was dispatched externally)
    contacts_notified = [
        {"name": c["name"], "phone": c["phone"], "relationship": c["relationship"], "status": "DEMO MODE — Ready for direct call / SMS / WhatsApp share"}
        for c in saved_contacts
    ] or [
        {"name": "National Emergency (India)", "phone": "112", "status": "Direct manual call link ready"}
    ]

    map_url = f"https://www.openstreetmap.org/?mlat={use_lat}&mlon={use_lng}#map=16/{use_lat}/{use_lng}"

    # 4. Create Audit Log (Simulation Flag Explicit)
    sos_record = EmergencySOSLog(
        user_id=user_id,
        latitude=use_lat,
        longitude=use_lng,
        resolved_locality=use_locality,
        emergency_type=emergency_type,
        is_simulation=True,
        contacts_notified_json=json.dumps(contacts_notified),
        hospitals_suggested_json=json.dumps(nearest_hospitals),
        medical_snapshot_json=json.dumps(card_data),
        status="DEMO_WORKFLOW_OPENED"
    )
    db.session.add(sos_record)
    db.session.commit()

    try:
        from services.notification_service import dispatch_notification_event
        dispatch_notification_event(
            event_type="EMERGENCY_SOS_TRIGGERED",
            user_id=user_id,
            event_key=f"SOS:{sos_record.id}",
            variables={"locality": use_locality},
            entity_type="EmergencySOSLog",
            entity_id=str(sos_record.id),
            link_url="/dashboard",
            recipient_phone=user.phone,
            create_in_app=True,
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": "Emergency SOS panel ready (DEMO MODE — No real emergency alert is being sent).",
        "sos_id": sos_record.id,
        "locality": use_locality,
        "coordinates": {"lat": use_lat, "lng": use_lng},
        "map_url": map_url,
        "is_simulation": True,
        "demo_notice": DEMO_NOTICE_TEXT,
        "safety_disclaimer": SAFETY_DISCLAIMER_TEXT,
        "simulation_disclaimer": f"{DEMO_NOTICE_TEXT} {SAFETY_DISCLAIMER_TEXT}",
        "emergency_card": card_data,
        "emergency_contacts": saved_contacts,
        "nearest_hospitals": nearest_hospitals,
        "helplines": EMERGENCY_HELPLINES,
        "triggered_at": sos_record.triggered_at.strftime("%I:%M:%S %p")
    }, 201
