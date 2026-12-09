"""
MediNear AI — Route & Navigation API Tests (Phase 1, Step 2)

Tests the /api/route endpoint:

1. Valid coordinates return route with OSRM or straight-line fallback
2. Missing coordinates return 400
3. Invalid coordinates return 400
4. Coordinates out of valid range return 400
5. Route source is reported honestly (osrm vs straight_line)
6. Google Maps deep link is included
"""

import pytest
from app import app, db


@pytest.fixture
def app_instance():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app_instance):
    return app_instance.test_client()


# -----------------------------------------------------------------------------
# 1. Valid Coordinates
# -----------------------------------------------------------------------------
def test_route_valid_coordinates_returns_success(client):
    """Valid origin/destination coordinates return success with route data."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 26.7360,
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["origin"]["lat"] == 26.7360
    assert data["origin"]["lng"] == 88.4325
    assert data["destination"]["lat"] == 26.7145
    assert data["destination"]["lng"] == 88.3780
    assert data["distance_km"] is not None
    assert data["distance_km"] > 0
    assert "google_maps_url" in data
    assert "route_source" in data
    assert data["route_source"] in ("osrm", "straight_line")


def test_route_includes_google_maps_deep_link(client):
    """Response includes a Google Maps directions deep link."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 26.7360,
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    data = res.get_json()
    assert "google.com/maps/dir/" in data["google_maps_url"]
    assert "26.736" in data["google_maps_url"]

# -----------------------------------------------------------------------------
# 2. Missing Coordinates
# -----------------------------------------------------------------------------
def test_route_missing_origin_lat(client):
    """Missing origin_lat returns 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert data["error"] == "MISSING_COORDINATE"
    assert "origin_lat" in data["message"]


def test_route_missing_dest_lng(client):
    """Missing dest_lng returns 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 26.7360,
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145
                     })
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert data["error"] == "MISSING_COORDINATE"
    assert "dest_lng" in data["message"]


def test_route_all_missing(client):
    """All coordinates missing returns 400."""
    res = client.get("/api/route")
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False

# -----------------------------------------------------------------------------
# 3. Invalid Coordinates
# -----------------------------------------------------------------------------
def test_route_invalid_coordinate_type(client):
    """Non-numeric coordinates return 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": "not_a_number",
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert data["error"] == "INVALID_COORDINATE"


def test_route_empty_coordinate(client):
    """Empty string coordinates return 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": "",
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 400


# -----------------------------------------------------------------------------
# 4. Out of Range Coordinates
# -----------------------------------------------------------------------------
def test_route_lat_out_of_range(client):
    """Latitude 91 is out of range, returns 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 91.0,
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert data["error"] == "INVALID_COORDINATE"


def test_route_lng_out_of_range(client):
    """Longitude 181 is out of range, returns 400."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 26.7360,
                         "origin_lng": 181.0,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert data["error"] == "INVALID_COORDINATE"

# -----------------------------------------------------------------------------
# 5. Route Source Honesty
# -----------------------------------------------------------------------------
def test_route_source_reported(client):
    """route_source is either 'osrm' or 'straight_line', never fabricated."""
    res = client.get("/api/route",
                     query_string={
                         "origin_lat": 26.7360,
                         "origin_lng": 88.4325,
                         "dest_lat": 26.7145,
                         "dest_lng": 88.3780
                     })
    data = res.get_json()
    assert data["route_source"] in ("osrm", "straight_line")

    if data["route_source"] == "osrm":
        assert data["route_geometry"] is not None
        assert data["duration_s"] is not None
        assert data["duration_min"] is not None
    else:
        assert data["route_geometry"] is None
        assert data["duration_s"] is None
        assert data["duration_min"] is None


# -----------------------------------------------------------------------------
# 6. POST Method Support
# -----------------------------------------------------------------------------
def test_route_post_method(client):
    """POST with JSON body works the same as GET query params."""
    res = client.post("/api/route", json={
        "origin_lat": 26.7360,
        "origin_lng": 88.4325,
        "dest_lat": 26.7145,
        "dest_lng": 88.3780
    })
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["distance_km"] is not None
    assert "88.378" in data["google_maps_url"]