"""
MediNear AI — Smart Patient Notification Engine (services/notification_service.py)
Centralizes automatic patient notifications across:
1. WhatsApp Business API (Primary)
2. Transactional SMS Gateway (Secondary / Automatic Fallback)
3. Existing In-App Notification Center

Enforces explicit user consent, opt-out honoring, category preferences,
duplicate event_key prevention, PHI-safe privacy templates, async background queue,
failed-message retry, and scheduled 24h / 1h appointment reminders.
"""

import json
import logging
import os
import threading
from datetime import datetime, date, timedelta
from flask import current_app
from sqlalchemy.exc import IntegrityError

from models import (
    db, User, Notification, NotificationPreference,
    NotificationEvent, MessageLog, NotificationTemplate,
    Appointment, get_utc_now
)
from services.whatsapp_service import send_whatsapp_message, normalize_phone, mask_phone
from services.sms_service import send_transactional_sms
from services.email_service import send_email_notification

logger = logging.getLogger("medinear.notifications")

_SENSITIVE_VARIABLE_KEYS = {
    "extracted_text", "raw_text", "diagnosis", "lab_values",
    "results", "file_path", "password", "password_hash", "clinical_note",
    "findings", "values", "biomarkers", "report_title"
}


# -----------------------------------------------------------------------------
# Approved Notification Event Catalog & Templates (PHI-Safe Copy)
# -----------------------------------------------------------------------------
EVENT_CATALOG = {
    # Patient Account & Consultations
    "REGISTRATION_SUCCESS": {
        "category": "general",
        "pref_field": None,
        "in_app_category": "alert",
        "whatsapp_template": "medinear_welcome_v1",
        "title": "Welcome to MediNear AI",
        "sms_text": "Welcome {patient_name}! Your MediNear AI account is ready. Book verified doctors, labs & medicines safely at {link_url}.",
        "default_link": "/dashboard",
    },
    "APPOINTMENT_BOOKED": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_booked_v1",
        "title": "Appointment Booked: {doctor_name}",
        "sms_text": "MediNear AI: Appointment {ref} with {doctor_name} on {date} at {time_slot} is booked. Details: {link_url}",
        "default_link": "/dashboard",
    },
    "APPOINTMENT_CONFIRMED": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_confirmed_v1",
        "title": "Appointment Confirmed: {doctor_name}",
        "sms_text": "MediNear AI: Your consultation {ref} with {doctor_name} on {date} at {time_slot} is confirmed.",
        "default_link": "/dashboard",
    },
    "APPOINTMENT_CANCELLED": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_cancelled_v1",
        "title": "Appointment Cancelled: {ref}",
        "sms_text": "MediNear AI: Appointment {ref} with {doctor_name} ({date}) has been cancelled. Rebook anytime on MediNear AI.",
        "default_link": "/doctors",
    },
    "APPOINTMENT_RESCHEDULED": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_rescheduled_v1",
        "title": "Appointment Rescheduled: {ref}",
        "sms_text": "MediNear AI: Appointment {ref} with {doctor_name} moved to {date} at {time_slot}. View: {link_url}",
        "default_link": "/dashboard",
    },
    "APPOINTMENT_REMINDER_24H": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_reminder_24h_v1",
        "title": "24h Appointment Reminder: {doctor_name}",
        "sms_text": "Reminder: Your visit with {doctor_name} (Ref {ref}) is scheduled for tomorrow {date} at {time_slot}.",
        "default_link": "/dashboard",
    },
    "APPOINTMENT_REMINDER_1H": {
        "category": "appointment",
        "pref_field": "appointment_reminders",
        "in_app_category": "appointment",
        "whatsapp_template": "medinear_appt_reminder_1h_v1",
        "title": "1-Hour Consultation Reminder",
        "sms_text": "Starting soon: Consultation {ref} with {doctor_name} at {time_slot} today. Open: {link_url}",
        "default_link": "/dashboard",
    },
    "PRESCRIPTION_UPLOADED": {
        "category": "prescription",
        "pref_field": "order_updates",
        "in_app_category": "prescription",
        "whatsapp_template": "medinear_rx_uploaded_v1",
        "title": "Prescription Uploaded: {ref}",
        "sms_text": "MediNear AI: Prescription {ref} uploaded securely and queued for pharmacist review. Track: {link_url}",
        "default_link": "/prescriptions",
    },
    "PRESCRIPTION_REVIEWED": {
        "category": "prescription",
        "pref_field": "order_updates",
        "in_app_category": "prescription",
        "whatsapp_template": "medinear_rx_reviewed_v1",
        "title": "Prescription Review: {status}",
        "sms_text": "MediNear AI: Pharmacist review for prescription {ref} is {status}. Sign in to view: {link_url}",
        "default_link": "/prescriptions",
    },
    "REPORT_ANALYSIS_COMPLETED": {
        "category": "report",
        "pref_field": "report_updates",
        "in_app_category": "lab",
        "whatsapp_template": "medinear_report_ready_v1",
        "title": "Medical Report Analysis Ready",
        "sms_text": "MediNear AI: Your uploaded report summary is ready in your private Health Hub. Sign in to view securely: {link_url}",
        "default_link": "/health-hub?tab=reports",
    },
    "LAB_TEST_BOOKED": {
        "category": "lab",
        "pref_field": "appointment_reminders",
        "in_app_category": "lab",
        "whatsapp_template": "medinear_lab_booked_v1",
        "title": "Lab Test Booked: {ref}",
        "sms_text": "MediNear AI: Lab booking {ref} ({test_name}) confirmed for {date} ({time_slot}). View: {link_url}",
        "default_link": "/dashboard",
    },
    "LAB_TEST_COMPLETED": {
        "category": "lab",
        "pref_field": "report_updates",
        "in_app_category": "lab",
        "whatsapp_template": "medinear_lab_completed_v1",
        "title": "Lab Test Completed: {ref}",
        "sms_text": "MediNear AI: Sample processing for booking {ref} is complete. Access results securely at {link_url}",
        "default_link": "/health-hub?tab=reports",
    },
    "PAYMENT_SUCCESS": {
        "category": "payment",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_payment_success_v1",
        "title": "Payment Confirmed: {ref}",
        "sms_text": "MediNear AI: Payment of Rs.{amount} for {ref} received successfully. Track order: {link_url}",
        "default_link": "/orders",
    },
    "PAYMENT_FAILED": {
        "category": "payment",
        "pref_field": "order_updates",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_payment_failed_v1",
        "title": "Payment Failed: {ref}",
        "sms_text": "MediNear AI: Payment for {ref} could not be completed. Cart preserved so you can retry at {link_url}",
        "default_link": "/checkout",
    },
    "REFUND_PROCESSED": {
        "category": "payment",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_refund_processed_v1",
        "title": "Refund Processed: {ref}",
        "sms_text": "MediNear AI: Refund of Rs.{amount} for {ref} has been initiated to your original payment method.",
        "default_link": "/orders",
    },

    # Pharmacy & Medicine Delivery Orders
    "ORDER_PLACED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_placed_v1",
        "title": "Order Placed: {order_number}",
        "sms_text": "MediNear AI: Order {order_number} placed (Rs.{amount}). Routed to partner pharmacy. Track: {link_url}",
        "default_link": "/orders",
    },
    "ORDER_ACCEPTED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_accepted_v1",
        "title": "Pharmacy Accepted Order {order_number}",
        "sms_text": "MediNear AI: Pharmacy accepted order {order_number} and started verification. Track: {link_url}",
        "default_link": "/orders",
    },
    "ORDER_PREPARING": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_preparing_v1",
        "title": "Order Preparation Started: {order_number}",
        "sms_text": "MediNear AI: Partner pharmacy is packing your medicines for order {order_number}.",
        "default_link": "/orders",
    },
    "ORDER_DISPATCHED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_dispatched_v1",
        "title": "Order Dispatched: {order_number}",
        "sms_text": "MediNear AI: Order {order_number} has been dispatched from the pharmacy. Track live: {link_url}",
        "default_link": "/orders",
    },
    "DELIVERY_PARTNER_ASSIGNED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_rider_assigned_v1",
        "title": "Delivery Partner Assigned: {order_number}",
        "sms_text": "MediNear AI: Rider {rider_name} assigned for order {order_number}. Track status: {link_url}",
        "default_link": "/orders",
    },
    "ORDER_OUT_FOR_DELIVERY": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_out_delivery_v1",
        "title": "Out for Delivery: {order_number}",
        "sms_text": "MediNear AI: Your medicine order {order_number} is out for delivery in {locality}. Track: {link_url}",
        "default_link": "/orders",
    },
    "ORDER_DELIVERED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_delivered_v1",
        "title": "Order Delivered: {order_number}",
        "sms_text": "MediNear AI: Order {order_number} delivered safely. Thank you for choosing MediNear AI!",
        "default_link": "/orders",
    },
    "ORDER_CANCELLED": {
        "category": "order",
        "pref_field": "order_updates",
        "in_app_category": "order",
        "whatsapp_template": "medinear_order_cancelled_v1",
        "title": "Order Cancelled: {order_number}",
        "sms_text": "MediNear AI: Order {order_number} was cancelled. Any reserved stock has been released.",
        "default_link": "/orders",
    },

    # Smart Medicine Reminders
    "MEDICINE_REMINDER_MORNING": {
        "category": "medicine",
        "pref_field": "medicine_reminders",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_dose_morning_v1",
        "title": "Morning Medicine Reminder: {medicine_name}",
        "sms_text": "Morning Dose Alert: Please take {medicine_name} ({dosage}) scheduled at {time_slot}. Log in Health Hub: {link_url}",
        "default_link": "/health-hub?tab=reminders",
    },
    "MEDICINE_REMINDER_AFTERNOON": {
        "category": "medicine",
        "pref_field": "medicine_reminders",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_dose_afternoon_v1",
        "title": "Afternoon Medicine Reminder: {medicine_name}",
        "sms_text": "Afternoon Dose Alert: Time for {medicine_name} ({dosage}) scheduled at {time_slot}. Health Hub: {link_url}",
        "default_link": "/health-hub?tab=reminders",
    },
    "MEDICINE_REMINDER_NIGHT": {
        "category": "medicine",
        "pref_field": "medicine_reminders",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_dose_night_v1",
        "title": "Night Medicine Reminder: {medicine_name}",
        "sms_text": "Night Dose Alert: Remember your evening dose of {medicine_name} ({dosage}) at {time_slot}. {link_url}",
        "default_link": "/health-hub?tab=reminders",
    },
    "MEDICINE_REMINDER_MISSED": {
        "category": "medicine",
        "pref_field": "medicine_reminders",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_dose_missed_v1",
        "title": "Missed Medicine Alert: {medicine_name}",
        "sms_text": "Missed Dose Check: {medicine_name} scheduled at {time_slot} was not marked taken. Update in Health Hub: {link_url}",
        "default_link": "/health-hub?tab=reminders",
    },
    "MEDICINE_REFILL_REMINDER": {
        "category": "medicine",
        "pref_field": "medicine_reminders",
        "in_app_category": "alert",
        "whatsapp_template": "medinear_refill_alert_v1",
        "title": "Medicine Refill Warning: {medicine_name}",
        "sms_text": "Refill Reminder: Only {remaining_qty} dose(s) remaining for {medicine_name}. Reorder medicines at {link_url}",
        "default_link": "/medicines",
    },
    "EMERGENCY_SOS_TRIGGERED": {
        "category": "emergency",
        "pref_field": None,
        "in_app_category": "alert",
        "whatsapp_template": "medinear_sos_notice_v1",
        "title": "Emergency SOS Initiated",
        "sms_text": "MediNear AI: Emergency SOS card opened ({locality}). For live ambulance dispatch call 108 or 112 immediately.",
        "default_link": "/dashboard",
    },
}


def ensure_default_templates():
    """Seeds default NotificationTemplate rows if absent so Admin can manage them live."""
    try:
        for ev_type, cfg in EVENT_CATALOG.items():
            if not NotificationTemplate.query.filter_by(event_type=ev_type).first():
                db.session.add(NotificationTemplate(
                    event_type=ev_type,
                    category=cfg["category"],
                    whatsapp_template_name=cfg["whatsapp_template"],
                    sms_template_text=cfg["sms_text"],
                    title_template=cfg["title"],
                    is_active=True,
                ))
        db.session.commit()
    except Exception:
        db.session.rollback()


def get_or_create_preference(user_id: int, default_phone: str | None = None, auto_consent_if_none: bool = False) -> NotificationPreference:
    """Fetches or initializes NotificationPreference for a user safely."""
    pref = NotificationPreference.query.filter_by(user_id=user_id).first()
    if pref:
        return pref

    user = db.session.get(User, user_id)
    phone = default_phone or (user.phone if user else None)
    pref = NotificationPreference(
        user_id=user_id,
        whatsapp_enabled=True,
        sms_enabled=True,
        email_enabled=True,
        in_app_enabled=True,
        sms_fallback_enabled=True,
        appointment_reminders=True,
        medicine_reminders=True,
        order_updates=True,
        report_updates=True,
        verified_phone=phone,
        verified_email=user.email if user else None,
        consent_given=bool(auto_consent_if_none),
        consent_source="explicit_opt_in" if auto_consent_if_none else "unset",
        consent_timestamp=get_utc_now() if auto_consent_if_none else None,
    )
    db.session.add(pref)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        pref = NotificationPreference.query.filter_by(user_id=user_id).first()
    return pref


def _sanitize_variables(variables: dict | None) -> dict:
    """Strips PHI/report contents and constrains variable lengths cleanly."""
    clean = {}
    for k, v in (variables or {}).items():
        key_l = str(k).lower().strip()
        if key_l in _SENSITIVE_VARIABLE_KEYS:
            continue
        if v is None:
            clean[k] = ""
        else:
            clean[k] = " ".join(str(v).split())[:140]
    return clean


class _SafeFormatDict(dict):
    def __missing__(self, key):
        return ""


def _render_copy(event_type: str, variables: dict, link_url: str | None = None) -> tuple[str, str, str]:
    """Resolves active template (DB override if customized by admin, else EVENT_CATALOG)."""
    cfg = EVENT_CATALOG.get(event_type, {
        "title": "MediNear AI Update",
        "whatsapp_template": "medinear_general_update_v1",
        "sms_text": "MediNear AI update available. View securely at {link_url}",
        "default_link": "/dashboard",
    })
    tpl_row = NotificationTemplate.query.filter_by(event_type=event_type).first()
    wa_tpl = tpl_row.whatsapp_template_name if tpl_row else cfg["whatsapp_template"]
    sms_tpl = tpl_row.sms_template_text if tpl_row else cfg["sms_text"]
    title_tpl = tpl_row.title_template if tpl_row else cfg["title"]

    base_url = (os.environ.get("APP_BASE_URL") or "http://127.0.0.1:5000").rstrip("/")
    rel_link = link_url or cfg.get("default_link", "/dashboard")
    abs_link = rel_link if rel_link.startswith("http") else f"{base_url}{rel_link}"

    fmt_vars = _SafeFormatDict(variables)
    fmt_vars["link_url"] = abs_link
    title = title_tpl.format_map(fmt_vars)[:120]
    sms_text = sms_tpl.format_map(fmt_vars)[:320]
    return title, wa_tpl, sms_text


def _deliver_external_channels_for_event(
    event_id: int,
    user_id: int,
    event_type: str,
    wa_template: str,
    variables: dict,
    sms_text: str,
    recipient_phone: str | None,
    wa_sender=None,
    sms_sender=None,
    email_sender=None,
    title: str = "MediNear AI Update",
):
    """
    Executes WhatsApp -> SMS Fallback pipeline inside an active Flask app context
    and stores delivery logs idempotently.
    """
    event_rec = db.session.get(NotificationEvent, event_id)
    if not event_rec:
        return

    pref = NotificationPreference.query.filter_by(user_id=user_id).first() if user_id else None
    phone = (pref.verified_phone if pref and pref.verified_phone else None) or recipient_phone
    if not phone and user_id:
        u = db.session.get(User, user_id)
        phone = u.phone if u else None

    cfg = EVENT_CATALOG.get(event_type, {})
    pref_field = cfg.get("pref_field")

    # 1. Explicit consent & opt-out enforcement
    if not pref or not pref.consent_given:
        db.session.add(MessageLog(
            event_id=event_rec.id,
            event_key=event_rec.event_key,
            user_id=user_id,
            event_type=event_type,
            channel="WHATSAPP",
            provider="policy_gate",
            recipient=mask_phone(phone) if phone else "none",
            template_name=wa_template,
            message_preview=sms_text[:200],
            delivery_status="SKIPPED",
            error_details="External messaging skipped: explicit consent not granted or user opted out.",
            consent_reference="NO_CONSENT",
        ))
        event_rec.status = "SKIPPED"
        event_rec.processed_at = get_utc_now()
        db.session.commit()
        return

    # 2. Category opt-out check
    if pref_field and not getattr(pref, pref_field, True):
        db.session.add(MessageLog(
            event_id=event_rec.id,
            event_key=event_rec.event_key,
            user_id=user_id,
            event_type=event_type,
            channel="WHATSAPP",
            provider="preference_gate",
            recipient=mask_phone(phone) if phone else "none",
            template_name=wa_template,
            message_preview=sms_text[:200],
            delivery_status="SKIPPED",
            error_details=f"Category '{pref_field}' disabled by patient preference.",
            consent_reference=f"CONSENT:{pref.consent_source}",
        ))
        event_rec.status = "SKIPPED"
        event_rec.processed_at = get_utc_now()
        db.session.commit()
        return

    # Check if template is active
    tpl_row = NotificationTemplate.query.filter_by(event_type=event_type).first()
    if tpl_row and not tpl_row.is_active:
        event_rec.status = "SKIPPED"
        event_rec.processed_at = get_utc_now()
        db.session.commit()
        return

    wa_fn = wa_sender or send_whatsapp_message
    sms_fn = sms_sender or send_transactional_sms
    email_fn = email_sender or send_email_notification
    consent_ref = f"OPTIN:{pref.consent_source}:{pref.consent_timestamp.strftime('%Y%m%d') if pref.consent_timestamp else 'active'}"

    wa_succeeded = False
    sms_succeeded = False
    email_succeeded = False

    # 3. Primary Channel: WhatsApp Business API
    if pref.whatsapp_enabled:
        wa_res = wa_fn(
            phone=phone or "",
            template_name=wa_template,
            variables=list(variables.values()),
            fallback_text=sms_text,
        )
        wa_succeeded = bool(wa_res.get("success"))
        db.session.add(MessageLog(
            event_id=event_rec.id,
            event_key=event_rec.event_key,
            user_id=user_id,
            event_type=event_type,
            channel="WHATSAPP",
            provider=wa_res.get("provider"),
            recipient=normalize_phone(phone) or (phone or "missing"),
            template_name=wa_template,
            message_preview=sms_text[:240],
            delivery_status="SENT" if wa_succeeded else "FAILED",
            provider_message_id=wa_res.get("provider_message_id"),
            error_details=wa_res.get("error"),
            consent_reference=consent_ref,
        ))

    # 4. Secondary / Automatic Fallback Channel: Transactional SMS
    should_send_sms = False
    fallback_reason = None
    if not pref.whatsapp_enabled and pref.sms_enabled:
        should_send_sms = True
        fallback_reason = "PRIMARY_SMS"
    elif pref.whatsapp_enabled and not wa_succeeded and pref.sms_enabled and pref.sms_fallback_enabled:
        should_send_sms = True
        fallback_reason = "FALLBACK_FROM_WHATSAPP"

    if should_send_sms:
        sms_res = sms_fn(phone=phone or "", message_text=sms_text)
        sms_succeeded = bool(sms_res.get("success"))
        db.session.add(MessageLog(
            event_id=event_rec.id,
            event_key=event_rec.event_key,
            user_id=user_id,
            event_type=event_type,
            channel="SMS",
            provider=sms_res.get("provider"),
            recipient=normalize_phone(phone) or (phone or "missing"),
            template_name=f"{fallback_reason}:{event_type}",
            message_preview=sms_text[:240],
            delivery_status="SENT" if sms_succeeded else "FAILED",
            provider_message_id=sms_res.get("provider_message_id"),
            error_details=sms_res.get("error"),
            consent_reference=consent_ref,
        ))

    # 5. Transactional Email Notification (SMTP or clearly labeled mock)
    if getattr(pref, "email_enabled", True):
        u_obj = db.session.get(User, user_id) if user_id else None
        target_email = getattr(pref, "verified_email", None) or (u_obj.email if u_obj else None)
        if target_email:
            email_res = email_fn(
                to_email=target_email,
                subject=title or "MediNear AI Healthcare Update",
                body_text=sms_text,
            )
            email_succeeded = bool(email_res.get("success"))
            db.session.add(MessageLog(
                event_id=event_rec.id,
                event_key=event_rec.event_key,
                user_id=user_id,
                event_type=event_type,
                channel="EMAIL",
                provider=email_res.get("provider"),
                recipient=target_email,
                template_name=event_type,
                message_preview=sms_text[:240],
                delivery_status="SENT" if email_succeeded else "FAILED",
                provider_message_id=email_res.get("provider_message_id"),
                error_details=email_res.get("error"),
                consent_reference=consent_ref,
            ))

    if wa_succeeded or sms_succeeded or email_succeeded:
        event_rec.status = "PROCESSED"
    elif pref.whatsapp_enabled or pref.sms_enabled or getattr(pref, "email_enabled", True):
        event_rec.status = "FAILED"
    else:
        event_rec.status = "SKIPPED"
    event_rec.processed_at = get_utc_now()
    db.session.commit()


def _run_async_worker(app, fn_kwargs: dict):
    with app.app_context():
        try:
            _deliver_external_channels_for_event(**fn_kwargs)
        except Exception as exc:
            logger.error("Async notification delivery error: %s", exc)
            try:
                db.session.rollback()
            except Exception:
                pass


def dispatch_notification_event(
    event_type: str,
    user_id: int | None,
    event_key: str,
    variables: dict | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    link_url: str | None = None,
    recipient_phone: str | None = None,
    create_in_app: bool = True,
    async_dispatch: bool | None = None,
    wa_sender=None,
    sms_sender=None,
    email_sender=None,
) -> dict:
    """
    Central entry point for emitting any MediNear AI healthcare notification event:
    - Deduplicates by unique event_key
    - Records In-App Notification synchronously (when user_id & create_in_app)
    - Dispatches WhatsApp -> SMS fallback asynchronously in production (or inline in tests)
    """
    if not event_key:
        event_key = f"{event_type}:{user_id or 'anon'}:{get_utc_now().isoformat()}"

    # Duplicate prevention check
    if NotificationEvent.query.filter_by(event_key=event_key).first():
        return {"success": True, "deduplicated": True, "event_key": event_key}

    sanitized = _sanitize_variables(variables)
    title, wa_template, sms_text = _render_copy(event_type, sanitized, link_url=link_url)
    cfg = EVENT_CATALOG.get(event_type, {})
    resolved_link = link_url or cfg.get("default_link", "/dashboard")

    event_rec = NotificationEvent(
        event_key=event_key,
        event_type=event_type,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        payload_summary_json=json.dumps(sanitized),
        status="QUEUED",
        created_at=get_utc_now(),
    )
    db.session.add(event_rec)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return {"success": True, "deduplicated": True, "event_key": event_key}

    # In-App Notification creation
    if create_in_app and user_id:
        pref = NotificationPreference.query.filter_by(user_id=user_id).first()
        if not pref or pref.in_app_enabled:
            in_app_notif = Notification(
                user_id=user_id,
                title=title,
                message=sms_text[:280],
                category=cfg.get("in_app_category", "order"),
                link_url=resolved_link,
            )
            db.session.add(in_app_notif)
            db.session.add(MessageLog(
                event_id=event_rec.id,
                event_key=event_key,
                user_id=user_id,
                event_type=event_type,
                channel="IN_APP",
                provider="internal_db",
                recipient=f"user#{user_id}",
                template_name=event_type,
                message_preview=title[:240],
                delivery_status="DELIVERED",
                provider_message_id=f"inapp-{event_rec.id}",
                consent_reference="PORTAL_IN_APP",
            ))

    db.session.commit()

    # Determine async vs inline execution
    if async_dispatch is None:
        try:
            is_testing = bool(current_app.config.get("TESTING"))
            app_obj = current_app._get_current_object()
        except Exception:
            is_testing = True
            app_obj = None
        run_async = (
            (not is_testing)
            and (app_obj is not None)
            and (wa_sender is None)
            and (sms_sender is None)
            and (email_sender is None)
        )
    else:
        run_async = bool(async_dispatch)
        app_obj = current_app._get_current_object() if run_async else None

    fn_kwargs = {
        "event_id": event_rec.id,
        "user_id": user_id,
        "event_type": event_type,
        "wa_template": wa_template,
        "variables": sanitized,
        "sms_text": sms_text,
        "recipient_phone": recipient_phone,
        "wa_sender": wa_sender,
        "sms_sender": sms_sender,
        "email_sender": email_sender,
        "title": title,
    }

    if run_async and app_obj is not None:
        t = threading.Thread(target=_run_async_worker, args=(app_obj, fn_kwargs), daemon=True)
        t.start()
    else:
        _deliver_external_channels_for_event(**fn_kwargs)

    return {"success": True, "deduplicated": False, "event_id": event_rec.id, "event_key": event_key}


def retry_failed_log(log_id: int, wa_sender=None, sms_sender=None, email_sender=None) -> tuple[dict, int]:
    """Retries a single FAILED/RETRY_SCHEDULED message log, honoring current consent/preferences."""
    log_rec = db.session.get(MessageLog, log_id)
    if not log_rec:
        return {"success": False, "message": "Message log not found."}, 404
    if log_rec.delivery_status in ("SENT", "DELIVERED", "SKIPPED"):
        return {"success": False, "message": f"Message status is already '{log_rec.delivery_status}'."}, 400
    if (log_rec.retry_count or 0) >= (log_rec.max_retries or 3):
        return {"success": False, "message": "Maximum retry attempts reached."}, 400

    # Check consent if user linked
    if log_rec.user_id:
        pref = NotificationPreference.query.filter_by(user_id=log_rec.user_id).first()
        if not pref or not pref.consent_given:
            log_rec.delivery_status = "SKIPPED"
            log_rec.error_details = "Retry aborted: user opted out or lacks active consent."
            db.session.commit()
            return {"success": False, "message": log_rec.error_details}, 400

    if log_rec.channel == "WHATSAPP":
        fn = wa_sender or send_whatsapp_message
        res = fn(
            phone=log_rec.recipient,
            template_name=log_rec.template_name or "medinear_general_update_v1",
            variables=[],
            fallback_text=log_rec.message_preview or "MediNear AI update",
        )
    elif log_rec.channel == "EMAIL":
        fn = email_sender or send_email_notification
        res = fn(
            to_email=log_rec.recipient,
            subject=f"MediNear AI: {log_rec.event_type}",
            body_text=log_rec.message_preview or "MediNear AI update",
        )
    else:
        fn = sms_sender or send_transactional_sms
        res = fn(phone=log_rec.recipient, message_text=log_rec.message_preview or "MediNear AI update")

    log_rec.retry_count = (log_rec.retry_count or 0) + 1
    if res.get("success"):
        log_rec.delivery_status = "SENT"
        log_rec.provider = res.get("provider") or log_rec.provider
        log_rec.provider_message_id = res.get("provider_message_id")
        log_rec.error_details = None
        if log_rec.event:
            log_rec.event.status = "PROCESSED"
            log_rec.event.processed_at = get_utc_now()
    else:
        log_rec.error_details = res.get("error")

    db.session.commit()
    return {
        "success": bool(res.get("success")),
        "message": "Message retried successfully." if res.get("success") else f"Retry failed: {res.get('error')}",
        "log": log_rec.to_dict(),
    }, (200 if res.get("success") else 502)


def retry_failed_notifications_job(app):
    """Scheduled background job retrying failed messages below max_retries."""
    with app.app_context():
        try:
            failed = MessageLog.query.filter(
                MessageLog.delivery_status.in_(["FAILED", "RETRY_SCHEDULED"]),
                MessageLog.retry_count < MessageLog.max_retries,
                MessageLog.channel.in_(["WHATSAPP", "SMS"]),
            ).order_by(MessageLog.created_at.asc()).limit(20).all()
            for item in failed:
                retry_failed_log(item.id)
        except Exception as exc:
            logger.warning("retry_failed_notifications_job error: %s", exc)
            db.session.rollback()


def _parse_appt_datetime(date_str: str, time_str: str) -> datetime | None:
    try:
        dt_part = datetime.strptime(str(date_str).strip(), "%Y-%m-%d").date()
        t_clean = str(time_str).strip().upper()
        for fmt in ("%I:%M %p", "%H:%M"):
            try:
                tm = datetime.strptime(t_clean, fmt).time()
                return datetime.combine(dt_part, tm)
            except ValueError:
                continue
    except Exception:
        return None
    return None


def check_appointment_reminders_job(app=None, reference_now: datetime | None = None):
    """
    Scans active Confirmed appointments for 24-hour and 1-hour reminder windows.
    Uses idempotent event_keys so restarts never duplicate reminders.
    """
    sent_24h = 0
    sent_1h = 0
    target_app = app or current_app._get_current_object()
    with target_app.app_context():
        try:
            now_dt = reference_now or datetime.now()
            appts = Appointment.query.filter(Appointment.status.in_(["Confirmed", "Pending"])).all()
            for apt in appts:
                if not apt.user_id:
                    continue
                apt_dt = _parse_appt_datetime(apt.appointment_date, apt.time_slot)
                if not apt_dt:
                    continue
                hours_until = (apt_dt - now_dt).total_seconds() / 3600.0
                doc_name = apt.doctor.name if getattr(apt, "doctor", None) else getattr(apt, "doctor_name", "Doctor")

                vars_payload = {
                    "patient_name": apt.patient_name,
                    "doctor_name": doc_name,
                    "ref": apt.booking_ref,
                    "date": apt.appointment_date,
                    "time_slot": apt.time_slot,
                }
                # 24h Reminder Window: 22h to 25h before consultation
                if 22.0 <= hours_until <= 25.0:
                    r24 = dispatch_notification_event(
                        event_type="APPOINTMENT_REMINDER_24H",
                        user_id=apt.user_id,
                        event_key=f"APPT_REM_24H:{apt.booking_ref}:{apt.appointment_date}",
                        variables=vars_payload,
                        entity_type="Appointment",
                        entity_id=apt.booking_ref,
                        recipient_phone=apt.patient_phone,
                    )
                    if r24.get("success") and not r24.get("deduplicated"):
                        sent_24h += 1

                # 1h Reminder Window: 0.25h (15m) to 1.25h before consultation
                if 0.25 <= hours_until <= 1.25:
                    r1 = dispatch_notification_event(
                        event_type="APPOINTMENT_REMINDER_1H",
                        user_id=apt.user_id,
                        event_key=f"APPT_REM_1H:{apt.booking_ref}:{apt.appointment_date}:{apt.time_slot}",
                        variables=vars_payload,
                        entity_type="Appointment",
                        entity_id=apt.booking_ref,
                        recipient_phone=apt.patient_phone,
                    )
                    if r1.get("success") and not r1.get("deduplicated"):
                        sent_1h += 1
        except Exception as exc:
            logger.warning("check_appointment_reminders_job error: %s", exc)
            db.session.rollback()
    return {"sent_24h": sent_24h, "sent_1h": sent_1h}
