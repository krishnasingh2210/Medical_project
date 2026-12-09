"""
MediNear AI — WhatsApp Business API Service (services/whatsapp_service.py)
Supports official Meta WhatsApp Cloud API and Twilio WhatsApp API with:
- Strict environment-variable credential loading (never exposed to frontend)
- Indian / E.164 phone number validation
- Approved template payload formatting with dynamic variables
- Retry logic on transient network/5xx errors
- Webhook HMAC-SHA256 signature verification
- Safe sandbox dispatch when API credentials are not configured
"""

import hashlib
import hmac
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import base64

logger = logging.getLogger("medinear.whatsapp")


def normalize_phone(phone: str) -> str | None:
    """
    Validates and normalizes an Indian or E.164 phone number into '+<country><number>'.
    Returns None if the phone number is invalid.
    """
    if not phone:
        return None
    raw = str(phone).strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}"
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return f"+91{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return f"+{digits}"
    if raw.startswith("+") and 10 <= len(digits) <= 15:
        return f"+{digits}"
    return None


def mask_phone(phone: str) -> str:
    """Returns a privacy-safe masked phone representation such as '+91******3210'."""
    norm = normalize_phone(phone) or (str(phone or "").strip())
    if len(norm) <= 4:
        return "****"
    return f"{norm[:3]}******{norm[-4:]}"


def get_whatsapp_config() -> dict:
    """Loads WhatsApp API configuration strictly from server environment variables."""
    provider = (os.environ.get("WHATSAPP_PROVIDER") or "meta").strip().lower()
    return {
        "provider": provider,
        "access_token": (os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip(),
        "phone_number_id": (os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip(),
        "business_account_id": (os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID") or "").strip(),
        "api_version": (os.environ.get("WHATSAPP_API_VERSION") or "v19.0").strip(),
        "webhook_verify_token": (os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN") or "").strip(),
        "app_secret": (os.environ.get("WHATSAPP_APP_SECRET") or "").strip(),
        "twilio_sid": (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip(),
        "twilio_token": (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip(),
        "twilio_whatsapp_number": (os.environ.get("TWILIO_WHATSAPP_NUMBER") or "").strip(),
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


def verify_whatsapp_webhook_signature(raw_body: bytes | str, signature_header: str) -> bool:
    """Verifies Meta X-Hub-Signature-256 HMAC-SHA256 webhook signature (required in production)."""
    secret = get_whatsapp_config().get("app_secret")
    if not secret:
        is_prod = (os.environ.get("FLASK_ENV", "development").strip().lower() == "production")
        if is_prod:
            return False
        return (os.environ.get("DEMO_MODE", "true").lower() == "true")
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        raw_body if isinstance(raw_body, bytes) else raw_body.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def send_whatsapp_message(
    phone: str,
    template_name: str,
    variables: list | dict | None = None,
    fallback_text: str = "",
    max_attempts: int = 2,
    http_post=None,
) -> dict:
    """
    Dispatches an approved WhatsApp template message via Meta Cloud API or Twilio WhatsApp API.
    Falls back to structured sandbox delivery when live credentials are not configured.
    """
    normalized = normalize_phone(phone)
    if not normalized:
        return {
            "success": False,
            "status": "FAILED",
            "provider": "validation",
            "provider_message_id": None,
            "recipient": phone,
            "error": "Invalid recipient phone number.",
        }

    cfg = get_whatsapp_config()
    provider = cfg["provider"]
    poster = http_post or _default_http_post

    # Normalize ordered template parameter values
    if isinstance(variables, dict):
        param_values = [str(v) for v in variables.values() if v is not None]
    elif isinstance(variables, list):
        param_values = [str(v) for v in variables if v is not None]
    else:
        param_values = []

    # Meta WhatsApp Cloud API
    if provider == "meta" and cfg["access_token"] and cfg["phone_number_id"]:
        url = f"https://graph.facebook.com/{cfg['api_version']}/{cfg['phone_number_id']}/messages"
        headers = {
            "Authorization": f"Bearer {cfg['access_token']}",
            "Content-Type": "application/json",
        }
        template_obj = {
            "name": template_name,
            "language": {"code": "en"},
        }
        if param_values:
            template_obj["components"] = [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": val[:250]} for val in param_values],
                }
            ]
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": normalized.lstrip("+"),
            "type": "template",
            "template": template_obj,
        }
        body_bytes = json.dumps(payload).encode("utf-8")

        last_err = None
        for attempt in range(max_attempts):
            code, resp_text = poster(url, headers, body_bytes, timeout=8)
            if 200 <= code < 300:
                try:
                    parsed = json.loads(resp_text)
                    msg_id = (parsed.get("messages") or [{}])[0].get("id") or f"wamid.{uuid.uuid4().hex[:14]}"
                except Exception:
                    msg_id = f"wamid.{uuid.uuid4().hex[:14]}"
                return {
                    "success": True,
                    "status": "SENT",
                    "provider": "meta_cloud",
                    "provider_message_id": msg_id,
                    "recipient": normalized,
                    "error": None,
                }
            last_err = f"Meta WhatsApp HTTP {code}: {resp_text[:240]}"
            if code in (0, 429) or code >= 500:
                time.sleep(0.15 * (attempt + 1))
            else:
                break

        logger.warning("WhatsApp Meta API delivery failed for %s: %s", mask_phone(normalized), last_err)
        return {
            "success": False,
            "status": "FAILED",
            "provider": "meta_cloud",
            "provider_message_id": None,
            "recipient": normalized,
            "error": last_err,
        }

    # Twilio WhatsApp API
    if provider == "twilio" and cfg["twilio_sid"] and cfg["twilio_token"] and cfg["twilio_whatsapp_number"]:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg['twilio_sid']}/Messages.json"
        auth_b64 = base64.b64encode(f"{cfg['twilio_sid']}:{cfg['twilio_token']}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        from_num = cfg["twilio_whatsapp_number"]
        if not from_num.startswith("whatsapp:"):
            from_num = f"whatsapp:{from_num}"
        form_bytes = urllib.parse.urlencode({
            "From": from_num,
            "To": f"whatsapp:{normalized}",
            "Body": (fallback_text or f"MediNear AI notification ({template_name})")[:1000],
        }).encode("utf-8")

        last_err = None
        for attempt in range(max_attempts):
            code, resp_text = poster(url, headers, form_bytes, timeout=8)
            if 200 <= code < 300:
                try:
                    parsed = json.loads(resp_text)
                    msg_id = parsed.get("sid") or f"SM{uuid.uuid4().hex[:16]}"
                except Exception:
                    msg_id = f"SM{uuid.uuid4().hex[:16]}"
                return {
                    "success": True,
                    "status": "SENT",
                    "provider": "twilio_whatsapp",
                    "provider_message_id": msg_id,
                    "recipient": normalized,
                    "error": None,
                }
            last_err = f"Twilio WhatsApp HTTP {code}: {resp_text[:240]}"
            if code in (0, 429) or code >= 500:
                time.sleep(0.15 * (attempt + 1))
            else:
                break

        logger.warning("WhatsApp Twilio API delivery failed for %s: %s", mask_phone(normalized), last_err)
        return {
            "success": False,
            "status": "FAILED",
            "provider": "twilio_whatsapp",
            "provider_message_id": None,
            "recipient": normalized,
            "error": last_err,
        }

    # Explicit mock error trigger ONLY for automated tests when template starts with "__force_fail__"
    if template_name == "__force_fail__":
        return {
            "success": False,
            "status": "FAILED",
            "provider": "whatsapp_sandbox",
            "provider_message_id": None,
            "recipient": normalized,
            "error": "Simulated WhatsApp gateway failure.",
        }

    # Structured Sandbox / Demo dispatch when live credentials are absent
    sandbox_id = f"wamid.sandbox.{uuid.uuid4().hex[:12]}"
    logger.info("WhatsApp sandbox mock sent template=%s to=%s id=%s", template_name, mask_phone(normalized), sandbox_id)
    return {
        "success": True,
        "status": "SENT",
        "provider": "whatsapp_sandbox_mock",
        "provider_message_id": sandbox_id,
        "recipient": normalized,
        "is_mock": True,
        "error": None,
    }
