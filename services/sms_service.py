"""
MediNear AI — Transactional SMS Gateway Service (services/sms_service.py)
Secondary & fallback communication channel supporting:
- Twilio SMS REST API and Fast2SMS gateway via environment credentials
- Phone validation & sanitization (reused from whatsapp_service)
- Delivery tracking & retry handling on transient errors
- Safe sandbox dispatch when live gateway credentials are not configured
"""

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from services.whatsapp_service import normalize_phone, mask_phone

logger = logging.getLogger("medinear.sms")


def get_sms_config() -> dict:
    """Loads SMS gateway credentials strictly from environment variables."""
    return {
        "provider": (os.environ.get("SMS_PROVIDER") or "twilio").strip().lower(),
        "api_key": (os.environ.get("SMS_API_KEY") or "").strip(),
        "twilio_sid": (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip(),
        "twilio_token": (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip(),
        "twilio_sms_number": (os.environ.get("TWILIO_SMS_NUMBER") or "").strip(),
    }


def _default_http_post(url: str, headers: dict, body_bytes: bytes, timeout: int = 8) -> tuple[int, str]:
    req = urllib.request.Request(url=url, data=body_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore") if hasattr(e, "read") else str(e)
        return e.code, err_body
    except Exception as e:
        return 0, str(e)


def send_transactional_sms(
    phone: str,
    message_text: str,
    template_id: str | None = None,
    max_attempts: int = 2,
    http_post=None,
) -> dict:
    """
    Sends a concise transactional SMS notification using the configured provider,
    falling back to safe sandbox logging when gateway keys are not set.
    """
    normalized = normalize_phone(phone)
    if not normalized:
        return {
            "success": False,
            "status": "FAILED",
            "provider": "validation",
            "provider_message_id": None,
            "recipient": phone,
            "error": "Invalid recipient mobile number.",
        }

    clean_text = " ".join(str(message_text or "").split())[:320]
    if not clean_text:
        return {
            "success": False,
            "status": "FAILED",
            "provider": "validation",
            "provider_message_id": None,
            "recipient": normalized,
            "error": "Empty SMS message content.",
        }

    cfg = get_sms_config()
    provider = cfg["provider"]
    poster = http_post or _default_http_post

    # Twilio Programmable SMS
    if provider == "twilio" and cfg["twilio_sid"] and cfg["twilio_token"] and cfg["twilio_sms_number"]:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg['twilio_sid']}/Messages.json"
        auth_b64 = base64.b64encode(f"{cfg['twilio_sid']}:{cfg['twilio_token']}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        form_bytes = urllib.parse.urlencode({
            "From": cfg["twilio_sms_number"],
            "To": normalized,
            "Body": clean_text,
        }).encode("utf-8")

        last_err = None
        for attempt in range(max_attempts):
            code, resp_text = poster(url, headers, form_bytes, timeout=8)
            if 200 <= code < 300:
                try:
                    parsed = json.loads(resp_text)
                    sid = parsed.get("sid") or f"SMS{uuid.uuid4().hex[:14]}"
                except Exception:
                    sid = f"SMS{uuid.uuid4().hex[:14]}"
                return {
                    "success": True,
                    "status": "SENT",
                    "provider": "twilio_sms",
                    "provider_message_id": sid,
                    "recipient": normalized,
                    "error": None,
                }
            last_err = f"Twilio SMS HTTP {code}: {resp_text[:240]}"
            if code in (0, 429) or code >= 500:
                time.sleep(0.15 * (attempt + 1))
            else:
                break

        return {
            "success": False,
            "status": "FAILED",
            "provider": "twilio_sms",
            "provider_message_id": None,
            "recipient": normalized,
            "error": last_err,
        }

    # Fast2SMS Transactional Route
    if provider == "fast2sms" and cfg["api_key"]:
        url = "https://www.fast2sms.com/dev/bulkV2"
        headers = {
            "authorization": cfg["api_key"],
            "Content-Type": "application/json",
        }
        local_10 = normalized[-10:]
        payload = {
            "route": "q",
            "message": clean_text,
            "language": "english",
            "flash": 0,
            "numbers": local_10,
        }
        if template_id:
            payload["template_id"] = template_id
        body_bytes = json.dumps(payload).encode("utf-8")

        last_err = None
        for attempt in range(max_attempts):
            code, resp_text = poster(url, headers, body_bytes, timeout=8)
            if 200 <= code < 300:
                try:
                    parsed = json.loads(resp_text)
                    req_id = parsed.get("request_id") or f"f2s.{uuid.uuid4().hex[:12]}"
                except Exception:
                    req_id = f"f2s.{uuid.uuid4().hex[:12]}"
                return {
                    "success": True,
                    "status": "SENT",
                    "provider": "fast2sms",
                    "provider_message_id": req_id,
                    "recipient": normalized,
                    "error": None,
                }
            last_err = f"Fast2SMS HTTP {code}: {resp_text[:240]}"
            if code in (0, 429) or code >= 500:
                time.sleep(0.15 * (attempt + 1))
            else:
                break

        return {
            "success": False,
            "status": "FAILED",
            "provider": "fast2sms",
            "provider_message_id": None,
            "recipient": normalized,
            "error": last_err,
        }

    # Safe Sandbox Dispatch when live gateway keys are unset
    msg_id = f"sms.sandbox.{uuid.uuid4().hex[:12]}"
    logger.info("SMS sandbox mock sent to=%s id=%s", mask_phone(normalized), msg_id)
    return {
        "success": True,
        "status": "SENT",
        "provider": "sms_sandbox_mock",
        "provider_message_id": msg_id,
        "recipient": normalized,
        "is_mock": True,
        "error": None,
    }


def verify_sms_webhook_signature(raw_url: str, form_params: dict | None, signature_header: str, shared_token_header: str = "") -> bool:
    """
    Verifies incoming SMS webhook authenticity:
    - If SMS_WEBHOOK_SECRET is configured, checks shared HMAC/secret header.
    - If TWILIO_AUTH_TOKEN is configured and X-Twilio-Signature is present, validates HMAC-SHA1.
    - In production, rejects unverified webhooks if neither secret is configured.
    """
    import hmac
    import hashlib
    webhook_secret = (os.environ.get("SMS_WEBHOOK_SECRET") or "").strip()
    if webhook_secret:
        return bool(shared_token_header and hmac.compare_digest(shared_token_header.strip(), webhook_secret))

    twilio_token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    if twilio_token and signature_header and form_params is not None:
        s = raw_url + "".join(f"{k}{form_params[k]}" for k in sorted(form_params.keys()))
        digest = base64.b64encode(hmac.new(twilio_token.encode("utf-8"), s.encode("utf-8"), hashlib.sha1).digest()).decode("utf-8")
        return hmac.compare_digest(digest, signature_header.strip())

    is_prod = (os.environ.get("FLASK_ENV", "development").strip().lower() == "production")
    if is_prod:
        return False
    return (os.environ.get("DEMO_MODE", "true").lower() == "true")
