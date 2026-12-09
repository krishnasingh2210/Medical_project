# MediNear AI — Project Corrections & Architecture Upgrade Log

This document records every technical correction, security fix, database upgrade, AI/notification improvement, and frontend fix applied across the MediNear AI codebase following the technical audit in `PROJECT_AUDIT.md`.

---

## 1. Modified & Added Files

| File | Summary of Correction | Reason |
|---|---|---|
| `.env.example` | Removed exposed `GEMINI_API_KEY` and weak fallback secret placeholders; documented `AUTO_SEED_DEMO`, `CORS_ALLOWED_ORIGINS`, `GEMINI_MODEL=gemini-3.5-flash-lite`, and `SMTP_*` keys. | Prevent secret leakage into Git and document all runtime/Render config keys. |
| `config.py` *(new)* | Centralized `configure_app`, `resolve_secret_key`, `resolve_database_uri`, `resolve_cors_origins`. | Enforce production `SECRET_KEY`, `SESSION_COOKIE_SECURE`, `PERMANENT_SESSION_LIFETIME` (12h), `AUTO_SEED_DEMO=false` in prod, and origin-restricted SocketIO CORS. |
| `extensions.py` *(new)* | Centralized `csrf`, `limiter`, `migrate`, and `socketio` extensions. | Enable modular initialization and Flask-Migrate support without circular imports. |
| `services/security_service.py` *(new)* | Added `is_safe_redirect_url`, `validate_uploaded_file`, `resolve_safe_instance_path`, `can_access_prescription`, `can_access_medical_report`, `is_account_locked`, `record_failed_login`, `clear_login_failures`, SHA-256-bound `generate_password_reset_token`/`verify_password_reset_token`, and `apply_security_headers`. | Centralize CSRF/auth/upload/RBAC security enforcement cleanly. |
| `services/email_service.py` *(new)* | Added `get_email_config` and `send_email_notification` via SMTP TLS with clearly labeled `email_sandbox_mock` fallback when unconfigured. | Fulfill transactional Email notification support alongside WhatsApp and SMS. |
| `models.py` | Added `failed_login_attempts` & `locked_until` on `User`; `email_enabled` & `verified_email` on `NotificationPreference`; `CHECK` constraints on `PharmacyInventory`; PostgreSQL + SQLite `inspect()`-based `ensure_schema_migrations`; fixed undefined `logger` warning on line 2944. | Support persistent account lockout, email alerts, negative-stock constraints, and PostgreSQL compatibility. |
| `app.py` | Integrated `config.py`, `extensions.py`, `ProxyFix`, `@app.after_request` security headers, conditional `AUTO_SEED_DEMO`, login rate-limiting + lockout + session regeneration + open-redirect check, `/forgot-password` & `/reset-password/<token>`, centralized 429/500 error handlers, magic-byte upload checks & realpath confinement, strict owner/caregiver/pharmacy RBAC on `/order/<ref>`, `/api/order/<ref>`, `/prescription/view/<id>`, `/reports/file/<id>`, negative cart qty validation, inventory/delivery idempotency guards, appointment slot `IntegrityError` handling, signed `/api/payments/webhook` & `/api/webhooks/sms`, removed 9 unsafe `@csrf.exempt` decorators, removed fragile `model.py` fallback. | Resolve all critical IDOR, CSRF, unsigned webhook, session fixation, upload spoofing, and transaction race vulnerabilities. |
| `services/whatsapp_service.py` | Required `WHATSAPP_APP_SECRET` in production (`FLASK_ENV=production`); marked sandbox dispatches explicitly as `provider="whatsapp_sandbox_mock"`, `is_mock=True`. | Prevent production webhook bypass and ensure mock deliveries are never misrepresented as live sends. |
| `services/sms_service.py` | Marked sandbox deliveries as `provider="sms_sandbox_mock"`, `is_mock=True`; added `verify_sms_webhook_signature` (Twilio HMAC-SHA1 / `X-SMS-Webhook-Token`). | Enforce SMS webhook authenticity and transparent mock labeling. |
| `services/notification_service.py` | Added `EMAIL` channel dispatch & `retry_failed_log` EMAIL support, `EMERGENCY_SOS_TRIGGERED` catalog entry, and `email_sender is None` async check. | Unify WhatsApp, SMS fallback, Email, and In-App alerts cleanly. |
| `services/companion_service.py` | Returned explicit `response_source` (`gemini_ai`, `openai_ai`, `deterministic_emergency_guard`, `local_clinical_fallback`) and `is_fallback`; added `gemini-3.5-flash-lite` + REST fallback. | Ensure AI vs local fallback provenance is transparent and Gemini works reliably on Render. |
| `services/prescription_ocr_service.py` | Validated bytes via `validate_uploaded_file` before writing to disk; validated `family_member_id` ownership; honored `SCANNED_PRESCRIPTIONS_FOLDER`; fixed bug that marked unchecked/uncertain items `is_confirmed=True` on sync. | Prevent unsafe disk writes, cross-user IDOR, and accidental confirmation of unverified OCR items. |
| `services/report_analyzer_service.py` | Added `validate_uploaded_file` (MIME + magic bytes) and `family_member_id` ownership validation; honored `MEDICAL_REPORTS_FOLDER`. | Block spoofed uploads and honor configurable `STORAGE_ROOT`. |
| `services/sos_service.py` | Replaced deprecated `User.query.get` with `db.session.get`; emitted PHI-safe `EMERGENCY_SOS_TRIGGERED` notification. | Eliminate SQLAlchemy 2.0 deprecation warnings and record SOS alert audit cleanly. |
| `templates/login.html`, `templates/forgot_password.html`, `templates/reset_password.html` | Wired Forgot Password flow to backend token reset forms. | Provide complete self-service password recovery. |
| `templates/doctors.html`, `templates/index.html`, `templates/admin.html` | Rendered explicit `"Demo Listing"` / `"Sample Directory Profile"` badges when `is_sample_data=True`. | Ensure demo profiles are never presented as genuinely verified practitioners. |
| `templates/dashboard.html` | Added **Reschedule** button & modal (`POST /api/appointments/<booking_ref>/reschedule`) and **Email Alerts** toggle in notification settings. | Expose existing backend rescheduling and email opt-in controls in the patient UI. |
| `templates/prescription_scanner.html`, `static/js/ai_assistant.js`, `static/js/health_hub.js` | Fixed `p.original_filename`/`p.doctor_detected` display; fixed `appendAiBubble` -> `appendAssistantBubble` `ReferenceError`; added AI vs fallback provenance pill. | Eliminate browser runtime crashes and surface AI provenance clearly. |
| `static/js/main.js`, `templates/admin.html`, `cart.html`, `orders.html`, `order_tracking.html`, `medicines.html`, `medicine_details.html`, `pharmacy_dashboard.html`, `provider_dashboard.html`, `delivery_dashboard.html`, `lab_tests.html`, `lab_test_details.html`, `static/js/doctors.js`, `emergency_sos.js`, `health_hub.js`, `health_timeline.js`, `prescription_scanner.js`, `video_consultation.js`, `wellness.js` | Replaced all `80+` native `alert()`/`confirm()`/`prompt()` calls with `showToast`, `medinearConfirm`, and `medinearPrompt` modals; added `res.ok` and `try/catch` error handling across `fetch()` calls. | Deliver consistent healthcare SaaS UX and prevent unhandled network rejections. |
| `requirements.txt`, `render.yaml`, `migrations/` | Added `Flask-Migrate>=4.0.0`, `google-genai>=1.0.0`; updated `render.yaml` (`FLASK_ENV=production`, `AUTO_SEED_DEMO=false`, `DEMO_MODE=false`, `GEMINI_MODEL`); initialized `migrations/` (`flask db init`). | Ensure smooth Render cloud deployment and PostgreSQL migration readiness. |
| `tests/test_security_and_hardening.py` *(new)* | Added 6 tests verifying lockout, single-use reset tokens, open redirect block, `/api/order/` IDOR block, negative cart qty, security headers, signed webhooks, upload spoofing/traversal, OCR confirmation safety, AI provenance, and Email mock + retry. | Guard every newly fixed security and workflow invariant automatically. |

---

## 2. Database Migrations & Dependencies
- **New Python dependencies (`requirements.txt`):** `Flask-Migrate>=4.0.0`, `google-genai>=1.0.0`.
- **Database schema updates applied automatically via `ensure_schema_migrations(db)` (and Flask-Migrate initialized in `migrations/`):**
  - `users.failed_login_attempts` (`INTEGER DEFAULT 0`)
  - `users.locked_until` (`DATETIME`/`TIMESTAMP`)
  - `notification_preferences.email_enabled` (`BOOLEAN DEFAULT 1/TRUE`)
  - `notification_preferences.verified_email` (`VARCHAR(150)`)
  - `pharmacy_inventories` `CHECK (stock_quantity >= 0)` and `CHECK (reserved_quantity >= 0)` constraints on fresh schema creation.

---

## 3. Required Production Environment Variables
- **Core & Security:** `FLASK_ENV=production`, `FLASK_DEBUG=0`, `SECRET_KEY` (strong random $\ge 16$ chars), `DATABASE_URL` (Render PostgreSQL URL), `APP_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `AUTO_SEED_DEMO=false`, `DEMO_MODE=false`, `RUN_SCHEDULER=true` (on one worker process only), `STORAGE_ROOT` (persistent disk mount path for private medical uploads).
- **External Integrations (optional; safely fall back to labeled mock/local mode when unset):**
  - AI Companion: `GEMINI_API_KEY` (or `OPENAI_API_KEY`), `GEMINI_MODEL=gemini-3.5-flash-lite`
  - Payments: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
  - WhatsApp / SMS / Email: `WHATSAPP_*`, `SMS_*`, `SMS_WEBHOOK_SECRET`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`

---

## 4. Remaining External / Infrastructure Items
- Live third-party delivery (WhatsApp Business Cloud API / Twilio / Fast2SMS / SMTP / Razorpay) activates only when valid credentials are configured in `.env` (local) or Render Environment Variables; unconfigured channels execute in clearly labeled `*_sandbox_mock` mode.
- Render Free Tier uses ephemeral disk by default — attach a Render Persistent Disk (`STORAGE_ROOT`) and Render Managed PostgreSQL (`DATABASE_URL`) for durable production storage across restarts.
