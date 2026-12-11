"""
MediNear AI 5.0 — My Health Hub Advanced Ecosystem Automated Test Suite (tests/test_health_hub_ecosystem.py)
Tests:
1. Patient Health Profile creation, vitals, allergies, and update API
2. AI Personal Health Companion context-aware chat, emergency red-flags (108/112), and multilingual support
3. AI Medical Report Analyzer PDF/report upload, biomarker extraction, reference ranges, and trend comparison
4. Family Health Management member creation, consent-based RBAC permissions, and record segregation
5. Smart Medicine Reminder daily dose synchronization, adherence logging (TAKEN/SKIPPED), and refill alerts
6. Video Consultation booking, room token generation, strict participant authorization, and digital prescription issuance
7. Unified Health History timeline event aggregation
"""

import io
import json
import pytest
from datetime import date, datetime, timedelta

from app import app, db
from models import (
    User, Doctor, PatientHealthProfile, FamilyMember, FamilyAccessPermission,
    MedicalReport, MedicalReportResult, MedicineSchedule, MedicineDoseLog,
    ConsultationSession, Prescription, Appointment, seed_database
)

@pytest.fixture
def test_app():
    """Configures application with an isolated temporary SQLite database."""
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        seed_database(db)
        yield app
        db.session.remove()
        db.drop_all()

@pytest.fixture
def client(test_app):
    return test_app.test_client()

@pytest.fixture
def auth_patient(client, test_app):
    """Logs in as demo patient Arun Kumar."""
    with test_app.app_context():
        patient = User.query.filter_by(email="patient@example.com").first()
    with client.session_transaction() as sess:
        sess["user_id"] = patient.id
        sess["user_role"] = "patient"
        sess["user_name"] = patient.name
    return patient

@pytest.fixture
def auth_doctor(client, test_app):
    """Logs in as doctor Dr. Ananya Sharma."""
    with test_app.app_context():
        doctor_user = User.query.filter_by(role="healthcare_provider").first()
    with client.session_transaction() as sess:
        sess["user_id"] = doctor_user.id
        sess["user_role"] = "healthcare_provider"
        sess["user_name"] = doctor_user.name
    return doctor_user

# =============================================================================
# 1. Module 1: AI Personal Health Companion & Profile Tests
# =============================================================================
def test_health_profile_get_and_update(client, auth_patient):
    """Verifies retrieval and update of patient health profile."""
    # GET profile
    res = client.get("/api/health-companion/profile")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["profile"] is not None
    assert "allergies" in data["profile"]

    # UPDATE profile
    update_payload = {
        "gender": "Male",
        "blood_group": "B+ (Positive)",
        "height_cm": 176.0,
        "weight_kg": 73.5,
        "allergies": ["Penicillin", "Dust Mites", "Shellfish"],
        "chronic_conditions": ["Mild Hypertension", "Seasonal Allergy"],
        "current_medications": "Telmisartan 40mg (Daily Morning)",
        "emergency_contact_phone": "+91 98320 11999"
    }
    res_update = client.post("/api/health-companion/profile/update", json=update_payload)
    assert res_update.status_code == 200
    up_data = res_update.get_json()
    assert up_data["success"] is True
    assert "Shellfish" in up_data["profile"]["allergies"]
    assert up_data["profile"]["bmi"] is not None

def test_companion_chat_regular_query(client, auth_patient):
    """Verifies context-aware symptom analysis and verified doctor recommendations."""
    res = client.post("/api/health-companion/chat", json={
        "message": "I have been experiencing a persistent skin rash and itchy scalp for 3 days.",
        "language": "en"
    })
    assert res.status_code == 200
    data = res.get_json()
    assert "reply_text" in data
    assert "Dermatologist" in data["recommended_specialty"]
    assert len(data["doctors"]) >= 1
    assert data["is_emergency"] is False
    assert "disclaimer" in data

def test_companion_greeting_asks_for_symptoms_without_profile_lookup(client, auth_patient, monkeypatch):
    """A greeting should start intake, without accessing profile data or recommending doctors."""
    import services.companion_service as companion_service

    def unexpected_profile_lookup(*args, **kwargs):
        raise AssertionError("A greeting must not access the health profile.")

    monkeypatch.setattr(companion_service, "build_patient_health_context", unexpected_profile_lookup)
    res = client.post("/api/health-companion/chat", json={
        "message": "hi",
        "language": "en"
    })

    assert res.status_code == 200
    data = res.get_json()
    assert data["response_source"] == "guided_symptom_intake"
    assert data["recommended_specialty"] is None
    assert data["doctors"] == []
    assert data["patient_context"] == {}
    assert "what symptoms" in data["reply_text"].lower()

def test_companion_symptom_response_asks_follow_up(client, auth_patient, monkeypatch):
    """Recognized symptoms should keep triage and ask about duration and severity."""
    import services.companion_service as companion_service

    monkeypatch.setattr(
        companion_service,
        "query_llm_api",
        lambda *args, **kwargs: (None, "local_clinical_fallback"),
    )
    res = client.post("/api/health-companion/chat", json={
        "message": "I have a persistent skin rash and itchy scalp",
        "language": "en"
    })

    assert res.status_code == 200
    data = res.get_json()
    assert data["recommended_specialty"] == "Dermatologist"
    assert "how long" in data["reply_text"].lower()
    assert "severe" in data["reply_text"].lower()

def test_companion_chat_emergency_detection(client, auth_patient):
    """Verifies that acute red-flag symptoms trigger immediate emergency advice (108/112)."""
    res = client.post("/api/health-companion/chat", json={
        "message": "I have sudden severe chest pain, left arm numbness and cannot breathe",
        "language": "en"
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["is_emergency"] is True
    assert "108" in data["reply_text"] or "112" in data["reply_text"]
    assert "EMERGENCY" in data["reply_text"].upper()

def test_companion_chat_multilingual(client, auth_patient):
    """Verifies companion responses in Hindi and Bengali."""
    # Hindi query
    res_hi = client.post("/api/health-companion/chat", json={
        "message": "मुझे दो दिन से तेज बुखार और सिरदर्द है, कौन से डॉक्टर को दिखाऊं?",
        "language": "hi"
    })
    assert res_hi.status_code == 200
    data_hi = res_hi.get_json()
    assert len(data_hi["reply_text"]) > 20

    # Bengali query
    res_bn = client.post("/api/health-companion/chat", json={
        "message": "আমার ত্বকে এলার্জি এবং চুলকানি হচ্ছে, কোন বিশেষজ্ঞের কাছে যাব?",
        "language": "bn"
    })
    assert res_bn.status_code == 200
    data_bn = res_bn.get_json()
    assert len(data_bn["reply_text"]) > 20

# =============================================================================
# 2. Module 2: AI Medical Report Analyzer Tests
# =============================================================================
def test_medical_report_upload_and_extraction(client, auth_patient):
    """Verifies text extraction, biomarker parsing, and AI explanation on report upload."""
    # Create valid sample clinical report PDF
    report_text = (
        "SILIGURI CENTRAL DIAGNOSTIC PATHOLOGY LABORATORY\n"
        "Patient Name: Arun Kumar   Age: 34   Date: 2026-10-20\n"
        "COMPLETE BLOOD COUNT & METABOLIC PANEL\n"
        "Hemoglobin (Hb): 11.2 g/dL   Reference: 13.0 - 17.0 g/dL\n"
        "Total Leukocyte Count (WBC): 6800 /cumm   Reference: 4000 - 11000\n"
        "Platelet Count: 2.1 Lakhs/cumm   Reference: 1.5 - 4.5 Lakhs/cumm\n"
        "Fasting Blood Glucose: 135 mg/dL   Reference: 70 - 100 mg/dL\n"
        "Total Cholesterol: 220 mg/dL   Reference: 125 - 200 mg/dL\n"
        "Serum Creatinine: 0.85 mg/dL   Reference: 0.7 - 1.3 mg/dL\n"
    )
    try:
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 72), report_text)
        pdf_bytes = doc.tobytes()
        doc.close()
    except Exception:
        pdf_bytes = report_text.encode("utf-8")

    data = {
        "report_file": (io.BytesIO(pdf_bytes), "blood_test_october.pdf"),
        "report_title": "Routine October Metabolic Panel",
        "report_type": "Blood Test",
        "report_date": "2026-10-20",
        "laboratory_name": "Siliguri Central Diagnostic Pathology Laboratory"
    }

    res = client.post("/api/reports/upload", data=data, content_type="multipart/form-data")
    assert res.status_code == 201
    rep_data = res.get_json()
    assert rep_data["success"] is True
    report = rep_data["report"]
    assert report["total_tests_count"] >= 4
    assert report["abnormal_count"] >= 1  # Hemoglobin low, Fasting sugar high, Cholesterol high
    assert len(report["results"]) >= 4

    # Verify individual biomarker evaluations
    results = report["results"]
    hb = next((r for r in results if "Hemoglobin" in r["test_name"]), None)
    if hb:
        assert hb["status"] in ["LOW", "NORMAL", "HIGH"]
        assert len(hb["terminology_explanation"]) > 10

    fbs = next((r for r in results if "Fasting" in r["test_name"]), None)
    if fbs:
        assert fbs["status"] == "HIGH"

def test_medical_report_trends_comparison(client, auth_patient):
    """Verifies biomarker historical trends endpoint for Chart.js graphing."""
    res = client.get("/api/reports/compare?test_name=Cholesterol")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert "trends" in data

# =============================================================================
# 3. Module 3: Family Health Management Tests
# =============================================================================
def test_family_member_crud_and_permissions(client, auth_patient):
    """Verifies adding a family member, toggling RBAC permissions, and removing member."""
    # List initial family members (seeded Suman and Meera)
    res_list = client.get("/api/family/members")
    assert res_list.status_code == 200
    fam_data = res_list.get_json()
    assert len(fam_data["members"]) >= 2

    # Add new family member
    new_fam_payload = {
        "name": "Rohan Kumar",
        "relationship": "Child",
        "gender": "Male",
        "date_of_birth": "2022-04-10",
        "blood_group": "B+ (Positive)",
        "allergies": ["Lactose"],
        "chronic_conditions": [],
        "emergency_phone": "+91 98320 11000",
        "notes": "Toddler, regular pediatric vaccination schedule."
    }
    res_add = client.post("/api/family/members/add", json=new_fam_payload)
    assert res_add.status_code == 201
    member = res_add.get_json()["member"]
    member_id = member["id"]
    assert member["name"] == "Rohan Kumar"

    # Update consent permissions
    perm_payload = {
        "can_view_records": True,
        "can_upload_reports": True,
        "can_book_appointments": True,
        "can_manage_medicines": False
    }
    res_perm = client.post(f"/api/family/members/{member_id}/permissions", json=perm_payload)
    assert res_perm.status_code == 200
    assert res_perm.get_json()["permissions"]["can_manage_medicines"] is False

    # Delete family member
    res_del = client.post(f"/api/family/members/{member_id}/delete")
    assert res_del.status_code == 200
    assert res_del.get_json()["success"] is True

# =============================================================================
# 4. Module 4: Smart Medicine Reminder Tests
# =============================================================================
def test_medicine_reminder_daily_doses_and_adherence(client, auth_patient):
    """Verifies daily dose synchronization and marking doses as TAKEN / SKIPPED."""
    # Fetch today's doses
    res_today = client.get("/api/reminders/today")
    assert res_today.status_code == 200
    today_data = res_today.get_json()
    assert today_data["success"] is True
    assert len(today_data["doses"]) >= 1

    first_dose = today_data["doses"][0]
    dose_id = first_dose["id"]

    # Mark as TAKEN
    res_taken = client.post(f"/api/reminders/doses/{dose_id}/status", json={"action": "TAKEN"})
    assert res_taken.status_code == 200
    taken_data = res_taken.get_json()
    assert taken_data["success"] is True
    assert taken_data["dose"]["status"] == "TAKEN"

    # Mark as SKIPPED
    res_skipped = client.post(f"/api/reminders/doses/{dose_id}/status", json={"action": "SKIPPED"})
    assert res_skipped.status_code == 200
    assert res_skipped.get_json()["dose"]["status"] == "SKIPPED"

def test_add_medicine_schedule_and_refill_threshold(client, auth_patient):
    """Verifies schedule creation and refill tracking."""
    sched_payload = {
        "medicine_name": "Amlong 5 Tablet",
        "dosage": "1 Tablet (5mg)",
        "instructions": "Take daily in the evening",
        "start_date": str(date.today()),
        "schedule_morning": False,
        "schedule_afternoon": False,
        "schedule_night": True,
        "night_time": "20:00",
        "total_quantity": 10,
        "refill_threshold": 4
    }
    res = client.post("/api/reminders/schedules/add", json=sched_payload)
    assert res.status_code == 201
    data = res.get_json()
    assert data["success"] is True
    assert data["schedule"]["medicine_name"] == "Amlong 5 Tablet"
    assert data["schedule"]["daily_frequency"] == 1

# =============================================================================
# 5. Module 5: Video Consultation Tests
# =============================================================================
def test_video_consultation_booking_and_room_access(client, auth_patient, auth_doctor, test_app):
    """Verifies online consultation booking, unique room generation, and participant authorization."""
    # Explicitly authenticate client as patient for booking
    with client.session_transaction() as sess:
        sess["user_id"] = auth_patient.id
        sess["user_role"] = "patient"
        sess["user_name"] = auth_patient.name

    with test_app.app_context():
        doc = Doctor.query.filter_by(specialty="General Physician").first()
        doc_id = doc.id

    book_payload = {
        "doctor_id": doc_id,
        "appointment_date": str(date.today()),
        "time_slot": "04:30 PM",
        "symptoms": "Follow-up consultation for seasonal rhinitis"
    }
    res_book = client.post("/api/video/consultations/book", json=book_payload)
    assert res_book.status_code == 201
    book_data = res_book.get_json()
    assert book_data["success"] is True
    room_id = book_data["session"]["room_id"]
    assert room_id.startswith("mn-tele-")

    # Patient joins room view
    res_room = client.get(f"/video/room/{room_id}")
    assert res_room.status_code == 200
    assert b"Video Consultation Room" in res_room.data

    # Doctor completes consultation and issues digital prescription
    with client.session_transaction() as sess:
        sess["user_id"] = auth_doctor.id
        sess["user_role"] = "healthcare_provider"

    complete_payload = {
        "notes": "Patient evaluated over video. Throat clear, mild nasal congestion.",
        "prescription_text": "1. Cetirizine 10mg — 1 tab bedtime for 5 days\n2. Saline nasal drops"
    }
    res_complete = client.post(f"/api/video/room/{room_id}/complete", json=complete_payload)
    assert res_complete.status_code == 200
    comp_data = res_complete.get_json()
    assert comp_data["success"] is True
    assert comp_data["session"]["status"] == "COMPLETED"

    # Verify patient now has prescription
    with test_app.app_context():
        rx = Prescription.query.filter_by(user_id=auth_patient.id).order_by(Prescription.id.desc()).first()
        assert rx is not None
        assert "Cetirizine" in rx.extracted_text

# =============================================================================
# 6. Module 6: Health History & Main Hub View Tests
# =============================================================================
def test_health_hub_portal_view(client, auth_patient):
    """Verifies that the central My Health Hub portal renders successfully with all tabs."""
    res = client.get("/health-hub")
    assert res.status_code == 200
    assert b"My Health Hub" in res.data
    assert b"1. My Health AI" in res.data
    assert b"2. Medical Reports" in res.data
    assert b"3. Family Health" in res.data
    assert b"4. Medicine Tracker" in res.data
    assert b"5. Video Consultation" in res.data
    assert b"6. Health History" in res.data

def test_health_history_timeline_api(client, auth_patient):
    """Verifies aggregation of appointments, reports, consultations, and prescriptions."""
    res = client.get("/api/health-history")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert len(data["events"]) >= 1
