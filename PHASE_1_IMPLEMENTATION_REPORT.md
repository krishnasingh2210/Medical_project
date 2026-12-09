# MediNear AI — Phase 1 Implementation Report

**Branch:** `phase-1-implementation`
**Report date:** 2026-12-09

## 1. Bugs Fixed (Complete)

### P0-F1 — Smart Doctor Matching Contract Mismatch

**Root cause:** Frontend sent `{symptoms, preferred_language, max_budget, latitude, longitude, locality}` while backend read `{query/q, specialty, locality, max_fee, language, lat, lng}`. Matcher received `None` for all filtering fields, fell back to Siliguri center, returned all doctors unfiltered.

**Fix:** Update frontend to match backend contract. Payload now sends `query: symptoms`, `language: language`, `max_fee: budget`, `lat: lat`, `lng: lng`. GPS defaults to `null`; `location_provided` flag reports availability.

**Files changed:**
- `static/js/doctors.js:212-236` — new payload fields
- `app.py:4941-4946` — `location_provided` in response
- `services/doctor_matcher_service.py:82-83` — `location_source` per doctor
- `tests/test_smart_match_contract.py` — 14 new tests

### P0-F2 — Route & Navigation Feature Missing

**Root cause:** No `/api/route` endpoint; maps were static markers only.

**Fix:** Added `/api/route` with OSRM + haversine fallback, Google Maps deep link, Leaflet polyline, and browser integration.

**Files changed:**
- `app.py:4950-5100` — new endpoint + validators
- `static/js/doctors.js` — route button, handler, polyline, status
- `tests/test_route_api.py` — 11 new tests

## 6. Manual Browser Tests Still Required

- Smart-match modal: symptoms → specialty, budget → filter, GPS → distance ordering
- Route on doctors listing: detect GPS, click "Route" on doctor card → polyline on map, distance/duration shown, Google Maps link works
- GPS permission denied → "Location not available" message
- OSRM unavailable → straight-line fallback with Google Maps deep link
- Language switching (English/Hindi/Bengali) → language preference respected

## 7. Configuration and Deployment Steps

1. Optional: set `app.config["OSRM_BASE_URL"]` for self-hosted OSRM
2. Verify `RAZORPAY_KEY_ID`/`SECRET` in `.env`
3. Install system `tesseract-ocr` for prescription scanner
4. Run with `FLASK_ENV=testing` for pytest; `FLASK_DEBUG=0` for production