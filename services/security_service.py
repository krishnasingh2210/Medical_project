"""
MediNear AI — Healthcare Application Security Service (services/security_service.py)
Centralizes upload signature validation, safe path resolution, RBAC ownership checks,
open-redirect protection, login lockout, password reset tokens, and HTTP security headers.
"""

import hashlib
import os
from datetime import timedelta
from urllib.parse import urlparse
from flask import current_app, request
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from models import (
    db, Appointment, ConsultationSession, FamilyAccessPermission,
    Order, OrderItem, User, get_utc_now
)

_MAGIC_SIGNATURES = {
    "pdf": [b"%PDF-"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "webp": [b"RIFF"],
}

_ALLOWED_MIMES = {
    "pdf": {"application/pdf"},
    "png": {"image/png"},
    "jpg": {"image/jpeg", "image/jpg"},
    "jpeg": {"image/jpeg", "image/jpg"},
    "webp": {"image/webp"},
}

_DANGEROUS_PAYLOAD_MARKERS = (
    b"<script",
    b"<?php",
    b"\x7fELF",
)


def is_safe_redirect_url(target: str | None) -> bool:
    """Prevents open redirects by permitting only same-origin relative paths."""
    if not target:
        return False
    cleaned = str(target).strip()
    if not cleaned.startswith("/") or cleaned.startswith("//") or "\\" in cleaned:
        return False
    parsed = urlparse(cleaned)
    return not parsed.scheme and not parsed.netloc


def validate_uploaded_file(file_storage, allowed_exts: set[str] | None = None, max_bytes: int = 10 * 1024 * 1024) -> tuple[bool, str, str, bytes]:
    """
    Validates uploaded medical documents using extension, size, MIME, magic-byte headers,
    and active executable/script content checks.
    Returns (is_valid, error_message, file_ext, file_bytes).
    """
    exts = {e.lower() for e in (allowed_exts or {"pdf", "png", "jpg", "jpeg"})}
    if not file_storage or not getattr(file_storage, "filename", ""):
        return False, "No file uploaded.", "", b""

    filename = str(file_storage.filename)
    if "." not in filename:
        return False, "File must have a valid extension.", "", b""

    ext = filename.rsplit(".", 1)[1].lower().strip()
    if ext not in exts:
        return False, f"Unsupported file format '.{ext}'. Allowed: {', '.join(sorted(exts)).upper()}.", "", b""

    stream = file_storage.stream
    pos = stream.tell() if hasattr(stream, "tell") else 0
    raw = stream.read()
    try:
        stream.seek(pos)
    except Exception:
        pass

    if not raw:
        return False, "Uploaded file is empty (0 bytes).", "", b""
    if len(raw) > max_bytes:
        return False, f"File exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).", "", b""

    # Reject dangerous executable/script headers
    head_lower = raw[:4096].lower()
    if raw.startswith(b"MZ") or any(marker in head_lower for marker in _DANGEROUS_PAYLOAD_MARKERS):
        return False, "Prohibited executable or unsafe script content detected in file.", "", b""

    # MIME check when provided by browser
    content_type = (getattr(file_storage, "content_type", None) or getattr(file_storage, "mimetype", None) or "").split(";")[0].strip().lower()
    if content_type and content_type != "application/octet-stream":
        allowed_for_ext = _ALLOWED_MIMES.get(ext, set())
        if allowed_for_ext and content_type not in allowed_for_ext:
            return False, f"MIME type '{content_type}' does not match '.{ext}' document.", "", b""

    # Magic-byte validation
    sigs = _MAGIC_SIGNATURES.get(ext, [])
    if sigs and not any(raw.startswith(sig) for sig in sigs):
        return False, f"File signature does not match a genuine {ext.upper()} file.", "", b""
    if ext == "webp" and raw[8:12] != b"WEBP":
        return False, "Invalid WEBP container signature.", "", b""

    return True, "", ext, raw


def resolve_safe_instance_path(base_dir: str, stored_path: str | None) -> str | None:
    """
    Resolves stored relative or absolute upload paths safely inside `base_dir`,
    blocking directory traversal attacks.
    """
    if not base_dir or not stored_path:
        return None
    real_base = os.path.realpath(base_dir)
    candidate = stored_path if os.path.isabs(stored_path) else os.path.join(real_base, stored_path)
    real_target = os.path.realpath(candidate)
    try:
        if os.path.commonpath([real_base, real_target]) != real_base:
            return None
    except ValueError:
        return None
    return real_target


def can_access_prescription(prescription, user_id: int | None, role: str | None) -> bool:
    """
    Enforces strict authorization on private prescription documents:
    - Owner patient
    - Administrator
    - Pharmacy staff ONLY when the prescription is awaiting verification or tied to an order for their pharmacy.
    """
    if not prescription or not user_id:
        return False
    if prescription.user_id == user_id or role == "admin":
        return True
    if role == "pharmacy_staff":
        if prescription.status == "PENDING_VERIFICATION":
            return True
        staff = db.session.get(User, user_id)
        if staff and staff.pharmacy_id:
            linked_order = (
                Order.query.join(OrderItem, Order.id == OrderItem.order_id)
                .filter(
                    Order.prescription_id == prescription.id,
                    OrderItem.pharmacy_id == staff.pharmacy_id,
                )
                .first()
            )
            if linked_order:
                return True
    return False


def can_access_medical_report(report, user_id: int | None, role: str | None) -> bool:
    """
    Enforces patient-authorized access on private medical reports:
    - Report owner patient
    - Administrator
    - Authorized family caregiver (FamilyAccessPermission)
    - Healthcare provider ONLY if the doctor has an Appointment or ConsultationSession with the patient.
    """
    if not report or not user_id:
        return False
    if report.user_id == user_id or role == "admin":
        return True
    if report.family_member_id:
        perm = FamilyAccessPermission.query.filter_by(
            family_member_id=report.family_member_id,
            granted_user_id=user_id,
        ).first()
        if perm and perm.can_view_reports:
            return True
    if role == "healthcare_provider":
        provider = db.session.get(User, user_id)
        if provider and provider.doctor_id:
            has_appt = Appointment.query.filter(
                Appointment.doctor_id == provider.doctor_id,
                Appointment.user_id == report.user_id,
                Appointment.status != "Cancelled",
            ).first()
            if has_appt:
                return True
            has_video = ConsultationSession.query.filter(
                ConsultationSession.doctor_id == provider.doctor_id,
                ConsultationSession.patient_user_id == report.user_id,
            ).first()
            if has_video:
                return True
    return False


def is_account_locked(user: User | None) -> tuple[bool, int]:
    """Returns (locked, remaining_seconds) if account lockout is currently active."""
    if not user or not user.locked_until:
        return False, 0
    now = get_utc_now().replace(tzinfo=None)
    locked_until = user.locked_until.replace(tzinfo=None)
    if locked_until > now:
        return True, int((locked_until - now).total_seconds())
    return False, 0


def record_failed_login(user: User | None) -> bool:
    """Increments failed attempts and locks account after configured threshold."""
    if not user:
        return False
    max_attempts = int(current_app.config.get("MAX_LOGIN_ATTEMPTS", 5))
    lock_minutes = int(current_app.config.get("LOGIN_LOCKOUT_MINUTES", 15))
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    locked = False
    if user.failed_login_attempts >= max_attempts:
        user.locked_until = get_utc_now().replace(tzinfo=None) + timedelta(minutes=lock_minutes)
        locked = True
    db.session.commit()
    return locked


def clear_login_failures(user: User | None):
    """Resets login failure counter upon successful authentication."""
    if not user:
        return
    if (user.failed_login_attempts or 0) > 0 or user.locked_until is not None:
        user.failed_login_attempts = 0
        user.locked_until = None
        db.session.commit()


def generate_password_reset_token(user: User, secret_key: str) -> str:
    """Generates a time-limited, single-use password reset token tied to current password digest."""
    serializer = URLSafeTimedSerializer(secret_key, salt="medinear-pwd-reset")
    ph_digest = hashlib.sha256((user.password_hash or "").encode("utf-8")).hexdigest()[:24]
    return serializer.dumps({
        "uid": user.id,
        "ph": ph_digest,
    })


def verify_password_reset_token(token: str, secret_key: str, max_age: int = 1800) -> User | None:
    """Validates a password reset token and ensures password has not already changed."""
    if not token:
        return None
    serializer = URLSafeTimedSerializer(secret_key, salt="medinear-pwd-reset")
    try:
        payload = serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    uid = payload.get("uid")
    ph_digest = payload.get("ph")
    user = db.session.get(User, uid)
    expected = hashlib.sha256((user.password_hash or "").encode("utf-8")).hexdigest()[:24] if user else ""
    if not user or expected != ph_digest:
        return None
    return user


def apply_security_headers(response):
    """Applies browser security headers across all responses without breaking healthcare UI CDNs."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), microphone=(self), camera=(self)")
    csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://cdn.socket.io https://checkout.razorpay.com https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
        "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://cdn.jsdelivr.net https://unpkg.com; "
        "connect-src 'self' ws: wss: https://api.razorpay.com https://lumberjack.razorpay.com https://cdn.jsdelivr.net https://unpkg.com; "
        "frame-src 'self' https://api.razorpay.com https://checkout.razorpay.com; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'self';"
    )
    response.headers.setdefault("Content-Security-Policy", csp)
    if request.is_secure or current_app.config.get("IS_PRODUCTION"):
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response
