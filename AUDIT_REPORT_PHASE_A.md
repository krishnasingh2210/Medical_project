# MediNear AI — Phase A Audit Report (Pre-Implementation)
## 2. Files Inspected (read-only)

Backend: `app.py`, `models.py`, `config.py`, `extensions.py`, `.env`, `.env.example`, `requirements.txt`, `ai_triage.py`, `seed_practo_doctors.py`, `test_backend.py`, `tests/`  
Services: `services/doctor_matcher_service.py`, `services/companion_service.py`, `services/razorpay_service.py`, `services/prescription_ocr_service.py`, `services/report_analyzer_service.py`, `services/sos_service.py`, `services/video_service.py`, `services/notification_service.py`, `services/sms_service.py`, `services/whatsapp_service.py`, `services/reminder_service.py`, `services/timeline_service.py`, `services/wellness_service.py`, `services/security_service.py`, `services/email_service.py`  
Frontend: `static/js/main.js`, `static/js/doctors.js`, `static/js/ai_assistant.js`, `static/js/appointments.js`, `static/js/emergency_sos.js`, `static/js/health_hub.js`, `static/js/prescription_scanner.js`, `static/js/video_consultation.js`, `templates/doctor_details.html`, `templates/components/location_modal.html`, `templates/doctors.html`, `templates/ai_assistant.html`, `templates/orders.html`, `templates/checkout.html`, plus `PROJECT_AUDIT.md`, `PROJECT_CORRECTIONS.md`, `TEST_REPORT.md`.

## 3. System Trace: Frontend → Backend → Database

### 3.1 Location: GPS → coordinates → Siliguri locality → nearby providers → distance

**Frontend**
- `static/js/main.js` — `MediNearLocation` state holder (`set`, `get`, `setLocalityByName`, `setRadius`, `updateUI`).
- `static/js/main.js:96-176` — `detect()`: `navigator.geolocation.getCurrentPosition` → `fetch('/api/reverse-geocode?lat=&lng=')` (line 122) → reads `geodata.locality || geodata.matched_locality` → `MediNearLocation.set({lat, lng, locality, city:'Siliguri', is_detected: true, displayName})`.
- `templates/components/location_modal.html` — manual locality pills (Sevoke Road, Hill Cart Road, …), radius pills, Apply button → writes `locality/radius/lat/lng` into URL query and reloads the page (lines 205-236).

**Backend**
- `app.py:316-365` — `api_reverse_geocode()`: nearest-point haversine match against `SILIGURI_LOCALITIES` + `urllib.request` call to Nominatim OpenStreetMap (1.5s timeout, custom User-Agent). Returns `{success, city, locality, address, latitude, longitude, …}`. **Note:** backend never returns a `matched_locality` key, so the frontend's fallback `geodata.matched_locality` is always undefined (harmless because `locality` is returned).
- `models.py:25-45` — `calculate_haversine_distance()`; `models.py:52-59` — `SILIGURI_DEFAULT_COORDS` (26.7271, 88.4312); `models.py:61-72` — `SILIGURI_LOCALITIES` (10 Siliguri localities with coords).

**Doctor matching (location-aware)**
- `static/js/doctors.js:200-237` — `btnRunSmartDoctorMatch` submits `POST /api/doctors/smart-match` with body `{symptoms, preferred_language, max_budget, latitude, longitude, locality}`.
- `app.py:4908-4941` — `api_smart_doctor_match()` reads `{query, specialty, locality, max_fee, language, lat, lng}` and calls `match_doctors_smart(...)`, returning `{"success": True, "count", "doctors": [...]}`.
- `services/doctor_matcher_service.py:64-210` — `match_doctors_smart()`: symptom→specialty lexicon (`SYMPTOM_SPECIALTY_MAP`, lines 14-62), 5-factor scoring (specialty 40, distance 25, fee 15, language 10, availability/rating 10), explainable `recommendation_badge`, `Doctor.query.filter_by(verification_status=True).all()` + live haversine distance.

**Database**
- `models.py:194-311` — `Doctor` model: `latitude`, `longitude`, `locality` (indexed), `city`, `consultation_fee`, `available_today`, `languages`, `to_dict(user_lat, user_lng)` computes live distance.
- `models.py:1200+` — `Appointment` model.

**Distance display:** doctor cards carry `data-distance` and the matcher returns `distance_km`, but there is **no backend "nearby providers within radius km" endpoint** — the radius chosen in the location modal is only passed as a URL param and is not consumed server-side.


**Project:** MediNear AI – Smart Healthcare and Doctor Finder (Siliguri-focused)
**Repo root:** `/home/krishna/Downloads/MediNear AI – Smart Healthcare and Doctor Finder (1)/MediNear AI – Smart Healthcare and Doctor Finder`
**Audit date:** 2026-12-09
**Constraint honored:** NO source-code edits were made during this audit. All findings are read-only observations.

## 1. Executive Summary

The application is a large Flask monolith (**app.py: 5,316 lines, 140 routes**; **models.py: 4,787 lines**; 14 service modules). Core scaffolding is present: SQLAlchemy models + migrations, Flask-Limiter, CSRF, Razorpay, Web Speech voice UI, Leaflet maps, Razorpay payments, OCR/report analysis, SocketIO video rooms, SOS, notifications, admin dashboards, and a test suite.

**Three priority systems reviewed in depth:**

| Priority area | Status | One-line verdict |
|---|---|---|
| **P1 Location** (GPS → coords → locality → nearby providers → distance) | PARTIAL | Frontend detection + reverse geocode work, but the smart-match **request contract is broken** (field-name mismatch) so user location/symptoms/budget are ignored by the backend matcher. |
| **P2 Voice** (mic → STT → AI → TTS; Hindi/Bengali/English) | PARTIAL | Fully implemented in-browser (Web Speech API) for Chrome/Edge; no server STT/TTS, no cross-browser fallback beyond silent text mode, no Hindi/Bengali TTS voice guarantee, no chat persistence on `/api/ai-chat`. |
| **P3 Route** (GPS origin → destination → route preview/external nav) | MISSING | No route endpoint exists; clinic/doctor maps are static markers only; no "navigate to clinic" link or route polyline anywhere. |

**Immediate action required before any feature work:** fix the `/api/doctors/smart-match` request/response contract (doctors.js sends `symptoms/max_budget/latitude/longitude`; the route reads `query/max_fee/lat/lng`), then add the Route/navigation feature.

### 3.2 Voice: mic → STT → AI → TTS (English / Hindi / Bengali)

**Frontend**
- `static/js/ai_assistant.js:44-45` — `window.SpeechRecognition || window.webkitSpeechRecognition`; `recognition.lang = getRecognitionLocale(lang)` (`hi → 'hi-IN'`, `bn → 'bn-IN'`, else `'en-IN'`, lines 37-41); interim + final transcripts; voice controls + soundwave animation.
- `static/js/ai_assistant.js` — `speakResponseText(text, lang)` (Web Speech `speechSynthesis`, language-matched voice selection, rate/pitch, mute/stop).
- `static/js/ai_assistant.js:360-390` — form submit → `POST /api/ai-chat` with `{message, language, user_lat, user_lng, locality}` from `MediNearLocation.get()`; network error → local `getOfflineTriageResponse()` fallback; replies spoken via TTS.
- `static/js/ai_assistant.js:589-654` — quick medical report upload → `POST /api/reports/upload` (multipart, `report_file`).

**Backend**
- `app.py:3715-3762` — `api_ai_chat()` (rate-limited 30/min) → `process_unified_healthcare_query(...)` in `ai_triage.py:576`: emergency red flags, multilingual intent (EN/Hinglish/HI/BN), order tracking, pharmacy stock, lab booking, doctor matching, strict disclaimer. **Stateless** — no conversation persistence.
- `ai_triage.py:15-28` — `EMERGENCY_TRIGGERS` lexicon; `ai_triage.py:33+` — `SPECIALTY_KNOWLEDGE_BASE` with multilingual keywords; `ai_triage.py:248` `analyze_symptoms()`; `ai_triage.py:332` `find_matching_doctors()`; `ai_triage.py:490` `extract_siliguri_locality()`.
- `app.py:3816-3840` — `/api/health-companion/chat` (`login_required`) → `services/companion_service.py:process_companion_chat()` — personalized companion (`PatientHealthProfile`, `FamilyMember`, `MedicalReport`, `MedicineSchedule`); multilingual disclaimers at `companion_service.py:28-38`; persists `HealthChatHistory`.

**Gap:** STT/TTS are **browser-only Web Speech APIs** — Chrome/Edge only. Firefox, Safari, iOS degrade silently to text. No server-side STT/TTS (google-genai is in requirements but not wired to voice), no guaranteed Hindi/Bengali synthesis voices (OS-dependent), and `/api/ai-chat` conversations are not persisted (unlike companion chat, which uses `HealthChatHistory`).

### 3.3 Route: GPS origin → destination → route preview / external navigation

**Status: NOT IMPLEMENTED.**

- `templates/doctor_details.html:239-253` — Leaflet map for the clinic: static marker + popup (`clinic_address`), no polyline, no "Directions" button, no external navigator link (Google Maps / Waze / Apple Maps deep link).
- `static/js/doctors.js:28-71` — doctors listing map: markers with popups linking to `/doctor/<id>` and `/doctor/<id>#book`; centered on `SILIGURI_DEFAULT_COORDS`; no route from user location; no `L.Routing` / OSRM; no origin→destination polyline.
- `app.py` — 140 routes; **none** named `/api/route`, `/api/directions`, `/api/navigation`, or similar (verified via grep).
- `models.py:Doctor.latitude/longitude` exist, so destination coords are available; origin coords exist via `MediNearLocation.get()` — only the client→server routing feature is absent.

## 4. Prioritized Findings

### P0 — Fix before any new feature work

**P0-F1 — Broken smart-match request contract (Location system, core user flow)**
- **Where:** `static/js/doctors.js:229-236` sends `{symptoms, preferred_language, max_budget, latitude, longitude, locality}`; `app.py:4912-4918` reads `{query/q, specialty, locality, max_fee, language, lat, lng}`; `services/doctor_matcher_service.py:64-73` signature is `(query_text, specialty_filter, locality_filter, max_fee, preferred_language, user_lat, user_lng, limit)`.
- **Root cause:** frontend field names never matched the backend route; the route does not read `symptoms` at all.
- **Impact:** `query_text=None`, `max_fee=None`, `language=None`, `user_lat/lng=None` → matcher falls back to Siliguri center coordinates and returns *all verified doctors* with generic scoring. User-entered symptoms, budget, and detected GPS location are silently ignored. The "Smart AI Doctor Matcher" modal effectively performs an unfiltered listing.
- **Fix direction:** align the contract — update `doctors.js` to send `query/specialty/max_fee/language/lat/lng`, or make `app.py:4908` accept both naming conventions. Return key `doctors` already matches frontend consumption (`data.doctors`).

**P0-F2 — Route/navigation feature entirely missing**
- **Where:** no route endpoint in `app.py`; `templates/doctor_details.html:239-253` (static clinic map only); `static/js/doctors.js:28-71` (markers only).
- **Impact:** users cannot see a route from their detected GPS location to a clinic, nor launch external navigation — a core promised feature ("GPS origin → destination → route preview/external nav").
- **Fix direction:** add backend endpoint (e.g. `/api/route` returning OSRM/straight-line polyline + distance/ETA from `MediNearLocation` origin to doctor/clinic destination) + frontend "Show route"/"Navigate to clinic" (external Google Maps deep link) on doctor cards and `doctor_details.html`.

### P1 — Partial / at-risk implementations

**P1-F3 — Voice is browser-only; Hindi/Bengali TTS not guaranteed; no cross-browser fallback UI**
- **Where:** `static/js/ai_assistant.js:44-45` (`webkitSpeechRecognition`), `speakResponseText` (speechSynthesis); `app.py:3715-3762` `/api/ai-chat`.
- **Impact:** On Firefox/Safari/iOS the mic button shows "text chat fallback active" — voice is unavailable. Hindi/Bengali synthesis depends on installed OS voices (`getRecognitionLocale` sets `lang` but no voice fallback chain).
- **Fix direction:** add a browser capability banner; document Chrome/Edge requirement for voice; optionally wire server STT/TTS (google-genai is already in `requirements.txt:19` but unused for voice).

**P1-F4 — Reverse geocode depends on external Nominatim; locality = nearest registry point**
- **Where:** `app.py:316-365` (`urllib.request.urlopen(..., timeout=1.5)` to nominatim.openstreetmap.org); `models.py:61-72` registry of exactly 10 localities.
- **Impact:** If Nominatim is blocked/slow, the 1.5s timeout swallows the exception and the nearest-point fallback still works — graceful degradation, but not true administrative reverse geocoding; localities outside the 10-point registry snap to the nearest point.
- **Fix direction:** keep the haversine-nearest fallback (already resilient); consider caching resolved localities per coordinates.

**P1-F5 — Prescription OCR depends on undeclared system binary**
- **Where:** `requirements.txt:15` `pytesseract>=0.3.10`; `services/prescription_ocr_service.py`; `static/js/prescription_scanner.js`; `templates/prescription_scanner.html`.
- **Impact:** `pytesseract` requires the `tesseract-ocr` system package, which is not declared anywhere (not in requirements, no Dockerfile/build.sh provisioning) — OCR will fail in clean deployments.
- **Fix direction:** add `tesseract-ocr` to build/provisioning docs (`build.sh`, `render.yaml`, `RENDER_DEPLOY_GUIDE.md`) and add a startup health check.

**P1-F6 — Razorpay payment credentials not verified**
- **Where:** `services/razorpay_service.py`; `app.py:4947-4975` (`/api/payment/create-order`, `/verify`, `/failure`, test mode); `.env` / `.env.example` exist but were not audited for key presence.
- **Impact:** Payments may fail in production if `RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET` are missing or test-only keys are used.
- **Fix direction:** validate env keys at startup; document in `.env.example`.

**P1-F7 — Location modal radius is not consumed server-side**
- **Where:** `templates/components/location_modal.html:190-202` (radius pills) → URL param only; no `/api/doctors/nearby?radius=` endpoint.
- **Fix direction:** add radius-filtered doctor/hospital/pharmacy listing endpoint or apply `locality_filter` + haversine cap in `match_doctors_smart`.

### P2 — Polish / hardening

**P2-F8 — `/api/ai-chat` is stateless; no conversation persistence**
- **Where:** `app.py:3715-3762`; `models.py` `HealthChatHistory` (relationship at `User.health_chat_messages`, line 107) exists and is used only by the companion service.
- **Fix direction:** persist AI assistant turns to `HealthChatHistory` and restore on reload.

**P2-F9 — Stale `Doctor.distance_km` column**
- **Where:** `models.py:209` `distance_km = db.Column(db.Float, default=1.0)`.
- **Impact:** column defaults to 1.0 km and is never updated; matcher computes live distance in `to_dict()` — misleading stored value.
- **Fix direction:** drop/ignore the column or recompute on seed.

**P2-F10 — Frontend reads `geodata.matched_locality` which backend never returns**
- **Where:** `static/js/main.js:126` vs `app.py:359-364`.
- **Impact:** None today (falls back to `locality`), but a latent contract fragility.

## 5. Capability Status Summary

| System | Status | Key evidence |
|---|---|---|
| Location detection + reverse geocode | WORKING | `main.js:96-176` → `/api/reverse-geocode` (`app.py:316`) |
| Locality / manual selection modal | WORKING | `templates/components/location_modal.html` |
| Smart doctor match (symptom / fee / language / distance) | PARTIAL — contract broken | `doctors.js:229-236` vs `app.py:4908-4941` vs `doctor_matcher_service.py:64` |
| Doctor map (markers, list/map toggle) | WORKING, static only | `doctors.js:28-71`, `doctor_details.html:239-253` |
| Route / navigation | MISSING | No route endpoint in `app.py` (140 routes checked) |
| Voice STT / TTS (en / hi / bn) | PARTIAL — Chrome/Edge only | `ai_assistant.js:44-45`, `speakResponseText` |
| AI triage + multilingual + red flags | WORKING, stateless | `ai_triage.py:15-332,576`; `/api/ai-chat` `app.py:3715` |
| Health Companion (personalized, login-gated) | WORKING | `/api/health-companion/chat` `app.py:3816`; `companion_service.py` |
| Appointment booking | WORKING (basic) | `doctor_details.html:256-306` → `/api/appointments/request`; `models.py:1200` |
| Medicine cart / checkout / order tracking | WORKING | `cart.html`, `checkout.html`, `orders.html`; `Order`/`OrderItem`/`OrderEvent` models |
| Razorpay payments | PARTIAL — test mode, env unverified | `services/razorpay_service.py`; `app.py:4947+` |
| Prescription scanner / OCR | PARTIAL — tesseract binary risk | `services/prescription_ocr_service.py`; `requirements.txt:15` |
| Medical report analyzer | WORKING | `/api/reports/upload`; `services/report_analyzer_service.py` |
| Notifications / SMS / WhatsApp | IMPLEMENTED, not deeply audited | `services/notification_service.py`, `sms_service.py`, `whatsapp_service.py` |
| Emergency SOS | IMPLEMENTED, not deeply audited | `static/js/emergency_sos.js`; `services/sos_service.py` |
| Video consultation | IMPLEMENTED, not deeply audited | `services/video_service.py`; SocketIO; `video_room.html` |
| Medicine reminders / wellness / timeline | IMPLEMENTED, not deeply audited | `services/reminder_service.py`, `wellness_service.py`, `timeline_service.py` |
| Admin workflows | IMPLEMENTED | `templates/admin.html`; `/api/admin/*` routes |

## 6. Implementation Plan (For Approval — No Edits Yet)

**Phase 1 — P0 fixes (location contract + route feature)**
1.1 Align `/api/doctors/smart-match` request contract: update `static/js/doctors.js` payload to `{query, specialty, max_fee, language, lat, lng}` (or make `app.py:4908` accept both naming conventions). Verify symptoms drive `SYMPTOM_SPECIALTY_MAP` → specialty; budget caps fee; lat/lng drive distance scoring.
1.2 Add route/navigation: server-side `/api/route` (straight-line/OSRM polyline + distance/ETA from `MediNearLocation` origin to doctor/clinic destination) + frontend "Show route on map" (Leaflet polyline) in `doctors.js` map and `doctor_details.html`, plus "Navigate to clinic" external deep link (`https://www.google.com/maps/dir/?api=1&origin=...&destination=...`).
1.3 Consume `radius` from location modal in nearby-provider filtering.

**Phase 2 — Voice hardening**
2.1 Add browser speech capability detection banner (graceful text fallback already exists; make it explicit).
2.2 Document Chrome/Edge requirement for voice; evaluate server STT/TTS using existing `google-genai` dependency (`requirements.txt:19`).
2.3 (Optional) Persist `/api/ai-chat` turns to `HealthChatHistory`.

**Phase 3 — Deployment hardening**
3.1 Declare `tesseract-ocr` system dependency (`build.sh` / `render.yaml` / deploy guide); add OCR smoke test.
3.2 Startup validation of Razorpay keys (`RAZORPAY_KEY_ID`/`SECRET`) against `.env.example`.
3.3 Remove/repurpose stale `Doctor.distance_km` default; align `matched_locality` contract.
3.4 Add pytest coverage for `match_doctors_smart`, `calculate_haversine_distance`, `api_reverse_geocode`, `api_smart_doctor_match`.

**Later (post-approval, out of Phase A scope):** appointment statuses/doctor dashboard, order tracking UX, prescription scanner QA, SOS/video/notification end-to-end tests, admin workflow audits.

## 7. Open Questions Before Implementation

1. For P0-F1: should the frontend payload be changed to match the backend contract, or should the backend accept both naming conventions?
2. For the Route feature: is use of a public OSRM demo server acceptable, or should routing be limited to Google Maps deep links (no server dependency)?
3. Should Phase 2 include persisting `/api/ai-chat` history, given `HealthChatHistory` already exists?

---

**Next step:** Please review this report and approve (or request changes to) the implementation plan. No source code has been modified. On approval, I will implement Phase 1 fixes first.
