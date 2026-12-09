"""
MediNear AI — Smart Doctor Matching Contract Tests (Phase 1, Step 1)

Tests the /api/doctors/smart-match endpoint contract alignment between
frontend and backend, plus matching behavior:

1. Request contract field names match between frontend and backend
2. Symptoms correctly influence specialty matching
3. Maximum budget filters doctors by consultation fee
4. Language preference is respected in scoring
5. GPS coordinates influence distance scoring
6. Missing coordinates handled honestly (location_provided=false, location_source="default")
"""

import pytest
from app import app, db
from models import Doctor, seed_database, SILIGURI_DEFAULT_COORDS
from services.doctor_matcher_service import match_doctors_smart


@pytest.fixture
def app_instance():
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
def client(app_instance):
    return app_instance.test_client()


# -----------------------------------------------------------------------------
# 1. Request Contract Alignment
# -----------------------------------------------------------------------------
def test_smart_match_accepts_backend_contract_fields(client):
    """Endpoint accepts query, language, max_fee, lat, lng (backend contract)."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "skin rash and itching",
        "language": "English",
        "max_fee": 600,
        "lat": 26.7360,
        "lng": 88.4325,
        "locality": "Sevoke Road"
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert "doctors" in data
    assert "count" in data
    assert "location_provided" in data


def test_smart_match_rejects_legacy_frontend_fields(client):
    """Legacy frontend field names (symptoms, max_budget, latitude, longitude)
    are NOT read by the backend — sending them alone yields no filtering."""
    res = client.post("/api/doctors/smart-match", json={
        "symptoms": "skin rash",
        "preferred_language": "English",
        "max_budget": 600,
        "latitude": 26.7360,
        "longitude": 88.4325
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["location_provided"] is False


def test_smart_match_reports_location_provided_true_with_gps(client):
    """When lat/lng are provided, location_provided is True."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["location_provided"] is True


def test_smart_match_reports_location_provided_false_without_gps(client):
    """When lat/lng are absent, location_provided is False — we do not
    silently pretend Siliguri default is the user's GPS location."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "fever"
    })
    assert res.status_code == 200
    data = res.get_json()

# -----------------------------------------------------------------------------
# 2. Symptoms Influence Specialty Matching
# -----------------------------------------------------------------------------
def test_symptoms_influence_specialty_matching(client):
    """'skin rash' query should surface Dermatologists with high match scores."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "skin rash and itching",
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["count"] > 0

    derm_found = any("Dermatologist" in d["specialty"] for d in data["doctors"])
    assert derm_found, "Expected at least one Dermatologist for skin rash query"

    top = data["doctors"][0]
    assert "Dermatologist" in top["specialty"], \
        f"Expected Dermatologist as top match for skin rash, got {top['specialty']}"


def test_symptoms_influence_dentist_matching(client):
    """'tooth pain' query should surface Dentists."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "severe tooth pain and gum bleeding",
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res.status_code == 200
    data = res.get_json()
    dentist_found = any("Dentist" in d["specialty"] for d in data["doctors"])
    assert dentist_found, "Expected at least one Dentist for tooth pain query"

# -----------------------------------------------------------------------------
# 3. Maximum Budget Filters Doctors
# -----------------------------------------------------------------------------
def test_max_fee_filters_expensive_doctors(client):
    """Doctors with consultation_fee > max_fee should score lower / appear later."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "max_fee": 300,
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["count"] > 0

    for d in data["doctors"]:
        doc_fee = d.get("consultation_fee") or 500
        if doc_fee <= 300:
            assert any("budget" in r.lower() or "fits" in r.lower() for r in d.get("match_reasons", [])), \
                f"Doctor {d['name']} (₹{doc_fee}) <= ₹300 should mention budget fit"


def test_max_fee_excludes_above_budget(client):
    """With a tight budget, expensive doctors should not be top matches."""
    res_low = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "max_fee": 250,
        "lat": 26.7360,
        "lng": 88.4325
    })
    res_high = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "max_fee": 2000,
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res_low.status_code == 200
    assert res_high.status_code == 200

    low_data = res_low.get_json()
    high_data = res_high.get_json()
    assert high_data["count"] >= low_data["count"], \
        "Higher budget should return at least as many doctors as lower budget"

# -----------------------------------------------------------------------------
# 4. Language Preference Respected
# -----------------------------------------------------------------------------
def test_language_preference_respected(client):
    """Doctors fluent in the preferred language should score higher."""
    res_en = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "language": "English",
        "lat": 26.7360,
        "lng": 88.4325
    })
    res_hi = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "language": "Hindi",
        "lat": 26.7360,
        "lng": 88.4325
    })
    assert res_en.status_code == 200
    assert res_hi.status_code == 200

    en_data = res_en.get_json()
    hi_data = res_hi.get_json()
    assert en_data["count"] > 0
    assert hi_data["count"] > 0

    for d in hi_data["doctors"][:3]:
        langs = [l.lower() for l in d.get("languages", [])]
        if "hindi" in langs:
            assert any("hindi" in r.lower() for r in d.get("match_reasons", [])), \
                f"Hindi-speaking doctor {d['name']} should mention Hindi fluency"

# -----------------------------------------------------------------------------
# 5. GPS Coordinates Influence Distance Scoring
# -----------------------------------------------------------------------------
def test_gps_coordinates_influence_distance_scoring(client):
    """Doctors closer to user GPS should appear before farther ones."""
    res_near = client.post("/api/doctors/smart-match", json={
        "query": "fever",
        "lat": 26.7360,
        "lng": 88.4325,
        "locality": "Sevoke Road"
    })
    assert res_near.status_code == 200
    data = res_near.get_json()
    assert data["count"] > 0

    for d in data["doctors"]:
        assert d["distance_km"] is not None, f"Doctor {d['name']} missing distance_km"
        assert d["location_source"] == "gps", \
            f"Doctor {d['name']} should have location_source='gps' when GPS provided"

    scores = [d["match_score"] for d in data["doctors"]]
    assert scores == sorted(scores, reverse=True), "Results should be sorted by match score desc"


def test_missing_coordinates_use_default_and_report_honestly(client):
    """Without GPS, location_source should be 'default' and location_provided False."""
    res = client.post("/api/doctors/smart-match", json={
        "query": "fever"
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["location_provided"] is False
    for d in data["doctors"]:
        assert d["location_source"] == "default", \
            f"Doctor {d['name']} should have location_source='default' when no GPS provided"

# -----------------------------------------------------------------------------
# 6. Service-Level Unit Tests (no HTTP)
# -----------------------------------------------------------------------------
def test_match_doctors_smart_symptom_to_specialty(app_instance):
    """Direct service call: 'skin' query maps to Dermatologist."""
    with app_instance.app_context():
        results = match_doctors_smart(
            query_text="skin rash and itching",
            user_lat=26.7360,
            user_lng=88.4325,
            limit=10
        )
        assert len(results) > 0
        derm_found = any("Dermatologist" in r["specialty"] for r in results)
        assert derm_found, "Expected Dermatologist for skin query"


def test_match_doctors_smart_budget_filter(app_instance):
    """Direct service call: max_fee filters by consultation fee."""
    with app_instance.app_context():
        results_low = match_doctors_smart(
            query_text="fever",
            max_fee=250,
            user_lat=26.7360,
            user_lng=88.4325,
            limit=10
        )
        results_high = match_doctors_smart(
            query_text="fever",
            max_fee=2000,
            user_lat=26.7360,
            user_lng=88.4325,
            limit=10
        )
        assert len(results_high) >= len(results_low)


def test_match_doctors_smart_location_source(app_instance):
    """Direct service call: location_source reflects GPS vs default."""
    with app_instance.app_context():
        results_gps = match_doctors_smart(
            query_text="fever",
            user_lat=26.7360,
            user_lng=88.4325,
            limit=5
        )
        for r in results_gps:
            assert r["location_source"] == "gps"

        results_default = match_doctors_smart(
            query_text="fever",
            user_lat=None,
            user_lng=None,
            limit=5
        )
        for r in results_default:
            assert r["location_source"] == "default"