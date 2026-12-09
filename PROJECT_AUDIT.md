# MediNear AI — Complete Technical Project Audit

**Audit Date:** 2026-12-07  
**Workspace:** `MediNear AI – Smart Healthcare and Doctor Finder`  
**Database Backup:** `instance/medinear.db.bak_audit`  
**Baseline Test Run:** `python -m pytest -v` -> **71 passed**, 0 failed (7 warnings: 2 `pytesseract` deprecation warnings + 5 SQLAlchemy `Query.get()` warnings in `services/sos_service.py`).

---

## 1. Existing Architecture & Features
- **Framework & Runtime:** Flask (`app.py`, ~5,165 lines), SQLAlchemy ORM (`models.py`, ~4,762 lines), Flask-WTF (`CSRFProtect`), Flask-Limiter, Flask-SocketIO (`async_mode="threading"`), APScheduler (`services/reminder_service.py`), Gunicorn (`Procfile` & `render.yaml`: `--worker-class gthread --threads 8`).
- **Implemented Modules:**
  - Role-based portals: Patient (`dashboard.html`), Healthcare Provider (`provider_dashboard.html`), Pharmacy Staff (`pharmacy_dashboard.html`), Delivery Operator (`delivery_dashboard.html`), Admin (`admin.html`).
  - Hyperlocal Discovery: Siliguri Doctors (with Practo dataset in `data/practo_doctors.py`), Hospitals, Pharmacies, Medicines, Lab Tests.
  - AI & Health Hub: AI Symptom Triage (`ai_triage.py`), AI Health Companion (`services/companion_service.py` with Gemini + rule-based fallback), Medical Report OCR & Trend Analyzer (`services/report_analyzer_service.py`), Prescription OCR Scanner (`services/prescription_ocr_service.py`), Family Health Profiles, Medicine Dose & Refill Reminders, Wellness Dashboard, Video Consultation (`services/video_service.py`), Emergency SOS (`services/sos_service.py`).
  - Commerce & Payments: Cart, Checkout, Stock Reservation, Razorpay Signature + Webhook Verification (`services/razorpay_service.py`), Order Lifecycle & Tracking.
  - Communications: Multi-channel Notification Engine (`services/notification_service.py`, `whatsapp_service.py`, `sms_service.py`) supporting WhatsApp, SMS fallback, and In-App alerts with opt-in consent & `STOP` webhook.

---

## 2. Critical Bugs
1. **Broken AI Assistant Quick Report Upload Handler:** `static/js/ai_assistant.js:618, 629, 637, 643` calls `appendAiBubble(...)`, which is undefined (`appendAssistantBubble` is at line 413), throwing a `ReferenceError` during chat report upload.
2. **Prescription OCR Auto-Confirmation State Bug:** `services/prescription_ocr_service.py:539-541` sets `is_confirmed = True` and `synced_to_reminder = True` across *all* items on a scanned prescription even when uncertain/unchecked items were skipped during `sync_prescription_to_reminders`.
3. **Prescription Scanner UI Field Mismatch:** `templates/prescription_scanner.html:164, 166` renders `p.filename` instead of `p.original_filename` and `p.doctor_name` instead of `p.doctor_detected`.
4. **Duplicate Route Registrations in `app.py`:**
   - `/prescription-scanner` (`app.py:4406-4407`)
   - `/health-timeline` (`app.py:4482-4483`)
   - `/wellness` (`app.py:4693-4695`, registered 3 times)
   - Legacy unsigned `/api/payments/webhook` (`app.py:2105`) vs signed `/api/payment/webhook` (`app.py:4862`).
5. **Negative Cart Quantity Accepted:** `api_cart_add` (`app.py:668, 708`) does not validate `quantity >= 1`, allowing negative quantities to bypass `quantity > available_stock`.
6. **Undefined `logger` in `models.py:2944`:** Fallback `except ImportError` calls `logger.warning(...)` where `logger` is not defined.
7. **Deprecated SQLAlchemy 1.x Calls:** `services/sos_service.py:175, 239` use `User.query.get(user_id)` instead of `db.session.get(User, user_id)`.
8. **Missing Frontend UI for Appointment Rescheduling:** `POST /api/appointments/<booking_ref>/reschedule` (`app.py:2932`) has no UI button/modal on `templates/dashboard.html` or `templates/provider_dashboard.html`.
9. **Broken `model.py` Import Fallback:** `app.py:44-57` falls back to `from model import ...` for 22 Health Hub/Notification models that `model.py` does not export, and `seed_practo_doctors.py` duplicates `data/practo_doctors.py`.

---

## 3. Security Vulnerabilities (Priority Critical)
1. **Exposed Credential & Hardcoded Secrets:**
   - `.env.example:24` contains a real live `GEMINI_API_KEY` and `.env.example:25` has an invalid model string (`Gemini API Key 2`).
   - `.env.example:5` and `app.py:105` contain hardcoded fallback `SECRET_KEY`. Production must require an environment `SECRET_KEY`.
   - `app.py:4963` uses predictable fallback `WHATSAPP_WEBHOOK_VERIFY_TOKEN` (`medinear-wa-verify-token`).
2. **Unsigned / Weakly Protected `@csrf.exempt` Endpoints (13 routes):**
   - **Critical — Unauthenticated Unsigned Payment Webhook:** `/api/payments/webhook` (`app.py:2105-2107`) accepts unauthenticated JSON with zero signature verification and can update payment/order states.
   - **Critical — Unverified SMS Webhook:** `/api/webhooks/sms` (`app.py:5038`) allows unauthenticated POSTs to mutate `MessageLog` statuses and opt out any user phone number.
   - **High — Conditional WhatsApp Signature Bypass:** `services/whatsapp_service.py:87-100` returns `True` in `DEMO_MODE=true` when `WHATSAPP_APP_SECRET` is unset, and `app.py:5004-5014` lacks Twilio signature verification when secret is unset.
   - **High — 9 Internal JSON/Upload APIs Exempt from CSRF:** `/api/ai-chat`, `/api/reports/compare`, `/api/prescriptions/scan`, `/api/prescriptions/<id>/confirm-sync`, `/api/health-vitals/log`, `/api/emergency-sos/trigger`, `/api/wellness/update`, `/api/wellness/screenings/<id>/complete`, `/api/doctors/smart-match`.
3. **Authentication & Session Gaps:**
   - No `SESSION_COOKIE_SECURE` (in production), `PERMANENT_SESSION_LIFETIME`, or `session.clear()` fixation defense on login.
   - `/login` (`app.py:2575-2623`) lacks `@limiter.limit`, failed-attempt account lockout, and open-redirect validation on `next` (`app.py:2581, 2619`).
   - No password reset flow exists.
4. **Authorization & File Access Issues:**
   - `/prescription/view/<id>` (`app.py:1457`): any `pharmacy_staff` can view any patient's prescription regardless of pharmacy assignment; uses `send_file` inline without `realpath` containment check.
   - `/reports/file/<id>` (`app.py:3888`): any `healthcare_provider` can download any patient's medical report without doctor-patient authorization; passes `report.file_path` directly without containment verification.
   - `family_member_id` on report upload and prescription scan is not validated to belong to `session["user_id"]`.
5. **Upload Validation Gaps:**
   - `/api/prescriptions/upload` (`app.py:1387`) and `/api/reports/upload` (`services/report_analyzer_service.py:871`) check filename extension only (missing MIME + magic-byte signature verification).
   - `services/prescription_ocr_service.py:35-41` permits broad `application/octet-stream` MIME type.
6. **Missing Browser Security Headers & Wildcard SocketIO CORS:**
   - No `@app.after_request` security headers (`CSP`, `X-Content-Type-Options`, `X-Frame-Options`, `Strict-Transport-Security`, `Referrer-Policy`).
   - `app.py:132` configures `SocketIO(app, cors_allowed_origins="*")` instead of environment-configured allowed origins.

---

## 4. Database & Deployment Problems
1. **Unconditional Production Seeding & Scheduler Duplication:** `app.py:138-142` runs `db.create_all()`, `seed_database(db)`, `ensure_default_templates()`, and `init_scheduler(app)` on every import without checking production flags or single-leader/scheduler guards.
2. **SQLite-Only Auto-Migrations:** `models.py:2555-2598` executes `PRAGMA table_info(...)` directly, failing silently on PostgreSQL. No Flask-Migrate setup exists.
3. **Transaction & Integrity Gaps:**
   - `PharmacyInventory` lacks `CHECK (stock_quantity >= 0)` / `CHECK (reserved_quantity >= 0)` constraints.
   - `api_pharmacy_order_action` (`reject`) and `api_delivery_update_status` (`DELIVERED`) lack state transition idempotency guards and row locks (`.with_for_update()`), risking double stock release or double deduction.
   - `api_request_appointment`, `api_reschedule_appointment`, and `api_book_video_consultation` do not catch `IntegrityError` cleanly on slot collisions.
4. **Sample Data vs Verified Providers:** `Doctor`, `Hospital`, and `Pharmacy` models default `verification_status=True` and `is_sample_data=True`, and `/pharmacies` + `/api/pharmacies` do not filter out unverified/inactive pharmacies.

---

## 5. Frontend, AI & Notification Gaps
1. **Excessive Native Browser Popups:** `80+` `alert()`, `confirm()`, and `prompt()` calls across `admin.html`, `cart.html`, `medicines.html`, `medicine_details.html`, `orders.html`, `order_tracking.html`, `pharmacy_dashboard.html`, `provider_dashboard.html`, `doctors.js`, `emergency_sos.js`, `health_hub.js`, `health_timeline.js`, `prescription_scanner.js`, `video_consultation.js`, and `wellness.js`.
2. **Missing `res.ok` / Network Error Handling:** Multiple `fetch()` handlers (`delivery_dashboard.html`, `lab_tests.html`, `orders.html`, `order_tracking.html`, `pharmacy_dashboard.html`, `cart.html`, `emergency_sos.js`) assume HTTP 200 JSON without checking `res.ok` or handling exceptions.
3. **AI Response Provenance:** `services/companion_service.py` does not expose whether a response came from Gemini/OpenAI or the deterministic local fallback (`response_source`, `is_fallback`), and `health_hub.js` / `ai_assistant.js` do not display this indicator.
4. **Email / SMTP Notification Channel Missing:** `services/notification_service.py` only implements WhatsApp, SMS, and In-App notifications (`NotificationPreference` lacks `email_enabled`, `NotificationService` lacks SMTP/email delivery + mock mode).

---

## 6. Correction Priorities (Phases 2–10)
1. **Phase 2 (Security Fixes):** Sanitize `.env.example`; enforce production `SECRET_KEY`, secure cookies (`HttpOnly`, `SameSite=Lax`, `Secure` in prod), `PERMANENT_SESSION_LIFETIME`, session regeneration on login, open-redirect protection, login rate limiting + account lockout + password reset; enforce signatures/auth across `@csrf.exempt` webhooks and remove unnecessary CSRF exemptions; harden file upload MIME + magic-byte checks + realpath confinement + strict owner/authorized RBAC; add security headers & origin-aware SocketIO CORS.
2. **Phase 3 (Database & Deployment):** Production-safe `config.py` & `extensions.py`, Flask-Migrate (`migrations/`) + PostgreSQL-safe migrations, `CHECK` constraints & `IntegrityError`/idempotency guards, production-gated `seed_database` (`AUTO_SEED_DEMO`), explicit `is_sample_data` / `verification_status` clarity, updated `render.yaml` & `requirements.txt`.
3. **Phase 4 (Backend Architecture):** Modularize shared security/config/extensions (`config.py`, `extensions.py`, `routes/` blueprints where clean & risk-free while keeping every existing route compatible), remove duplicate routes and broken `model.py` fallback, centralize error handlers & structured logging.
4. **Phase 5–7 (Workflows, AI & Notifications):** Fix negative cart quantity, pharmacy/delivery idempotency, video booking slot check, `prescription_ocr_service.py` unchecked confirmation bug, `companion_service.py` `response_source`/`is_fallback` & deterministic emergency layer, `sos_service.py` SQLAlchemy 2.0 `db.session.get` & location consent tracking, and add SMTP Email channel + mock mode to `notification_service.py`.
5. **Phase 8 (Frontend & UI/UX):** Global toast/confirm/prompt modal helpers replacing native `alert()`/`confirm()`/`prompt()`, fix `ai_assistant.js:appendAiBubble` & `prescription_scanner.html`, add Appointment Reschedule UI on Patient Dashboard, add `res.ok`/network error handling.
6. **Phase 9–10 (Verification & Deliverables):** Expand `tests/` security/auth/notification/workflow coverage, run `python -m pytest -v` and compilation/audit checks, update `README.md`, and write `PROJECT_CORRECTIONS.md` + `TEST_REPORT.md`.
