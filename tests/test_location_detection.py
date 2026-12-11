import json
from unittest.mock import patch

import pytest

from app import app, db


@pytest.fixture
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        yield app.test_client()
        db.session.remove()
        db.drop_all()


class FakeGeocodeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_reverse_geocode_returns_precise_address_separately_from_nearest_locality(client):
    payload = {
        "address": {
            "house_number": "21",
            "road": "Siliguri Bypass",
            "neighbourhood": "Champasari",
            "suburb": "Champasari",
        }
    }

    with patch("app.urllib.request.urlopen", return_value=FakeGeocodeResponse(payload)):
        response = client.get("/api/reverse-geocode?lat=26.751&lng=88.411")

    data = response.get_json()
    assert response.status_code == 200
    assert data["locality"] == "Champasari"
    assert data["address"] == "21, Siliguri Bypass, Champasari, Siliguri"
    assert data["display_name"] == data["address"]


def test_reverse_geocode_uses_coordinates_when_address_lookup_fails(client):
    with patch("app.urllib.request.urlopen", side_effect=TimeoutError):
        response = client.get("/api/reverse-geocode?lat=26.751&lng=88.411")

    data = response.get_json()
    assert response.status_code == 200
    assert data["locality"] == "Champasari"
    assert data["display_name"] == "Siliguri (26.75100, 88.41100)"
