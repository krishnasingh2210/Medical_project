"""
Comprehensive Security, RBAC, Database Integrity, Upload, Auth, AI Fallback,
and Email Notification Tests (tests/test_security_and_hardening.py).
"""

import io
import pytest
from PIL import Image

from app import app, db
from models import (
    Appointment,
    Cart,
    CartItem,
    MedicalReport,
    MessageLog,
    Order,
    PharmacyInventory,
    Product,
    ScannedMedicineItem,
    ScannedPrescription,
    User,
    seed_database,
)
from services.companion_service import process_companion_chat
from services.email_service import send_email_notification
from services.notification_service import dispatch_notification_event, ensure_default_templates
from services.prescription_ocr_service import sync_prescription_to_reminders
from services.security_service import (
    generate_password_reset_token,
    is_safe_redirect_url,
    resolve_safe_instance_path,
    verify_password_reset_token,
)


@pytest.fixture
def isolated_app():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"

    with app.app_context():
        db.create_all()
        seed_database(db)
        ensure_default_templates()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(isolated_app):
    return isolated_app.test_client()


def test_open_redirect_and_password_reset_and_lockout(client, isolated_app):
    # Open redirect URL safety
    assert is_safe_redirect_url("/dashboard") is True
    assert is_safe_redirect_url("//evil.example.com") is False
    assert is_safe_redirect_url("https://evil.example.com/phish") is False

    # Create dedicated user for lockout & password reset
    with isolated_app.app_context():
        u = User(name="Lockout Tester", email="locktest@example.com", phone="9811122233", role="patient")
        u.set_password("OldSecret123!")
        db.session.add(u)
        db.session.commit()
        uid = u.id

    # 5 consecutive failed attempts lock the account; 6th returns 429
    for _ in range(5):
        r = client.post("/login", data={"email": "locktest@example.com", "password": "wrong"})
        assert r.status_code in (200, 429)
    r_locked = client.post("/login", data={"email": "locktest@example.com", "password": "OldSecret123!"})
    assert r_locked.status_code == 429

    # Password reset token verifies, updates password, and cannot be reused
    with isolated_app.app_context():
        user_obj = db.session.get(User, uid)
        token = generate_password_reset_token(user_obj, isolated_app.secret_key)
        assert verify_password_reset_token(token, isolated_app.secret_key) is not None

    r_reset = client.post(
        f"/reset-password/{token}",
        data={"password": "NewPassword456!", "confirm_password": "NewPassword456!"},
        follow_redirects=False,
    )
    assert r_reset.status_code == 302

    with isolated_app.app_context():
        user_after = db.session.get(User, uid)
        assert user_after.check_password("NewPassword456!") is True
        assert user_after.failed_login_attempts == 0
        # Token invalidated after password change
        assert verify_password_reset_token(token, isolated_app.secret_key) is None


def test_cross_patient_order_and_report_idor_blocked(client, isolated_app):
    with isolated_app.app_context():
        patient_a = User.query.filter_by(role="patient").first()
        patient_b = User(name="Other Patient", email="other@example.com", phone="9822233344", role="patient")
        patient_b.set_password("Secret123!")
        db.session.add(patient_b)
        db.session.commit()

        ord_a = Order(
            order_number="MN-IDOR-TEST-1",
            user_id=patient_a.id,
            customer_name=patient_a.name,
            customer_phone=patient_a.phone,
            delivery_address_text="Secret Home Address",
            delivery_locality="Sevoke Road",
            subtotal=100.0,
            delivery_fee=25.0,
            total_amount=125.0,
            payment_method="COD",
            status="PLACED",
        )
        db.session.add(ord_a)
        db.session.commit()
        patient_b_id = patient_b.id

    # Login as Patient B
    with client.session_transaction() as sess:
        sess["user_id"] = patient_b_id
        sess["user_role"] = "patient"

    assert client.get("/order/MN-IDOR-TEST-1").status_code == 403
    assert client.get("/api/order/MN-IDOR-TEST-1").status_code == 403


def test_negative_cart_qty_and_security_headers_and_webhooks(client, isolated_app, monkeypatch):
    # Negative quantity rejected
    res_neg = client.post("/api/cart/add", json={"product_id": 1, "quantity": -5})
    assert res_neg.status_code == 400

    # Security headers present
    res_home = client.get("/health")
    assert res_home.status_code == 200
    assert res_home.headers.get("X-Content-Type-Options") == "nosniff"
    assert res_home.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert "default-src 'self'" in (res_home.headers.get("Content-Security-Policy") or "")

    # Unauthenticated unsigned /api/payments/webhook rejected (403)
    res_wh = client.post("/api/payments/webhook", json={"order_number": "ORD-1", "gateway_payment_id": "fake"})
    assert res_wh.status_code == 403

    # Production mode rejects unsigned SMS webhook
    monkeypatch.setenv("FLASK_ENV", "production")
    res_sms_wh = client.post("/api/webhooks/sms", json={"From": "+919876543210", "Body": "STOP"})
    assert res_sms_wh.status_code == 403


def test_upload_magic_byte_validation_and_traversal_block(client, isolated_app):
    assert resolve_safe_instance_path("/tmp/base", "../../etc/passwd") is None

    with isolated_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        pid = patient.id

    with client.session_transaction() as sess:
        sess["user_id"] = pid
        sess["user_role"] = "patient"

    # Disguised script uploaded as .pdf to medical report analyzer must be rejected (400)
    bad_pdf = io.BytesIO(b"<script>alert(1)</script>")
    res_bad_rep = client.post(
        "/api/reports/upload",
        data={"report_file": (bad_pdf, "bad.pdf", "application/pdf"), "report_title": "Bad"},
        content_type="multipart/form-data",
    )
    assert res_bad_rep.status_code == 400

    # Disguised executable uploaded to /api/prescriptions/upload must be rejected (400)
    bad_rx = io.BytesIO(b"MZ\x90\x00notapng")
    res_bad_rx = client.post(
        "/api/prescriptions/upload",
        data={"prescription_file": (bad_rx, "rx.png", "image/png")},
        content_type="multipart/form-data",
    )
    assert res_bad_rx.status_code == 400


def test_ocr_confirm_sync_does_not_confirm_unchecked_items(isolated_app):
    with isolated_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        rx = ScannedPrescription(
            user_id=patient.id,
            filename="rx_test.png",
            original_filename="rx_test.png",
            file_type="image",
            status="EXTRACTED",
        )
        db.session.add(rx)
        db.session.flush()

        item_checked = ScannedMedicineItem(
            scanned_prescription_id=rx.id,
            medicine_name="Paracetamol",
            strength="650mg",
            dosage="1 tablet",
            is_confirmed=False,
            is_uncertain=False,
        )
        item_uncertain = ScannedMedicineItem(
            scanned_prescription_id=rx.id,
            medicine_name="UnclearRx",
            strength="",
            dosage="",
            is_confirmed=False,
            is_uncertain=True,
        )
        db.session.add_all([item_checked, item_uncertain])
        db.session.commit()

        res, code = sync_prescription_to_reminders(
            user_id=patient.id,
            scanned_prescription_id=rx.id,
            confirmed_medicines=[{
                "id": item_checked.id,
                "medicine_name": "Paracetamol",
                "strength": "650mg",
                "dosage": "1 tablet",
                "morning": True,
                "duration_days": 3,
                "is_confirmed": True,
            }],
        )
        assert code == 200
        db.session.refresh(item_checked)
        db.session.refresh(item_uncertain)
        assert item_checked.synced_to_reminder is True
        assert item_uncertain.synced_to_reminder is False
        assert item_uncertain.is_confirmed is False


def test_ai_provenance_and_email_mock_channel(isolated_app, monkeypatch):
    # Ensure no LLM keys -> deterministic local fallback clearly labeled
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with isolated_app.app_context():
        patient = User.query.filter_by(role="patient").first()
        resp = process_companion_chat(user_id=patient.id, message="I have mild seasonal headache", language="en")
        assert resp["response_source"] == "local_clinical_fallback"
        assert resp["is_fallback"] is True

        em = send_email_notification(patient.email, "Test Subject", "Test body")
        assert em["success"] is True
        assert em["is_mock"] is True
        assert em["provider"] == "email_sandbox_mock"

        dispatch_notification_event(
            event_type="ORDER_PLACED",
            user_id=patient.id,
            event_key="EMAIL_CHANNEL_TEST:1",
            variables={"order_number": "ORD-EM-1", "amount": "200.00"},
        )
        em_log = MessageLog.query.filter_by(
            user_id=patient.id, event_key="EMAIL_CHANNEL_TEST:1", channel="EMAIL"
        ).first()
        assert em_log is not None
        assert em_log.delivery_status == "SENT"

        # Verify retrying a failed EMAIL log routes cleanly through email_sender
        from services.notification_service import retry_failed_log
        failed_em = MessageLog(
            user_id=patient.id,
            recipient=patient.email,
            channel="EMAIL",
            event_type="ORDER_PLACED",
            message_preview="Retry email test",
            delivery_status="FAILED",
        )
        db.session.add(failed_em)
        db.session.commit()
        r_retry, code_retry = retry_failed_log(failed_em.id)
        assert code_retry == 200
        assert r_retry["success"] is True
