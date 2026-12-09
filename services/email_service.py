"""
MediNear AI — Email Notification Service (services/email_service.py)
Supports SMTP transactional email delivery when credentials are configured,
and cleanly reports simulated mock mode when SMTP is unconfigured.
"""

import logging
import os
import smtplib
import uuid
from email.message import EmailMessage

logger = logging.getLogger("medinear.email")


def get_email_config() -> dict:
    """Loads SMTP settings strictly from server environment variables."""
    host = (os.environ.get("SMTP_HOST") or "").strip()
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = (os.environ.get("SMTP_PASSWORD") or "").strip()
    port = int(os.environ.get("SMTP_PORT", "587") or 587)
    from_email = (os.environ.get("SMTP_FROM_EMAIL") or user or "noreply@medinear.ai").strip()
    use_tls = (os.environ.get("SMTP_USE_TLS", "true").strip().lower() == "true")
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_email": from_email,
        "use_tls": use_tls,
        "is_configured": bool(host and user and password),
    }


def send_email_notification(to_email: str, subject: str, body_text: str) -> dict:
    """
    Sends a transactional email via SMTP if configured, or records a clearly labeled
    local mock dispatch when SMTP credentials are unavailable.
    """
    cleaned = (to_email or "").strip().lower()
    if not cleaned or "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        return {
            "success": False,
            "status": "FAILED",
            "provider": "email_validation",
            "provider_message_id": None,
            "recipient": cleaned,
            "is_mock": False,
            "error": "Invalid or missing recipient email address.",
        }

    cfg = get_email_config()
    if cfg["is_configured"]:
        try:
            msg = EmailMessage()
            msg["Subject"] = (subject or "MediNear AI Notification")[:140]
            msg["From"] = cfg["from_email"]
            msg["To"] = cleaned
            msg.set_content(body_text or "MediNear AI update available. Sign in to view details.")

            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=10) as server:
                if cfg["use_tls"]:
                    server.starttls()
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)

            msg_id = f"smtp.{uuid.uuid4().hex[:14]}"
            logger.info("SMTP email sent subject='%s' id=%s", subject, msg_id)
            return {
                "success": True,
                "status": "SENT",
                "provider": "smtp",
                "provider_message_id": msg_id,
                "recipient": cleaned,
                "is_mock": False,
                "error": None,
            }
        except Exception as exc:
            logger.warning("SMTP delivery failed: %s", exc)
            return {
                "success": False,
                "status": "FAILED",
                "provider": "smtp",
                "provider_message_id": None,
                "recipient": cleaned,
                "is_mock": False,
                "error": str(exc)[:240],
            }

    mock_id = f"email.sandbox.{uuid.uuid4().hex[:12]}"
    logger.info("Email sandbox mock dispatch id=%s subject='%s'", mock_id, subject)
    return {
        "success": True,
        "status": "SENT",
        "provider": "email_sandbox_mock",
        "provider_message_id": mock_id,
        "recipient": cleaned,
        "is_mock": True,
        "error": None,
    }
