"""
OTP SMS delivery.

SMS_PROVIDER=console  -> log only (local development, tests).
SMS_PROVIDER=fast2sms -> real SMS through Fast2SMS, using FAST2SMS_ROUTE:
    otp: Fast2SMS "Send OTP" API (needs website verification + an OTP template ID)
    dlt: DLT route (needs an approved sender ID + DLT message template ID)

send_otp_sms() never raises: a failed SMS is logged and reported as False.
The OTP and the API key are never written to production logs.
"""
import logging
import re

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

FAST2SMS_OTP_URL = "https://www.fast2sms.com/dev/otp/send"
FAST2SMS_DLT_URL = "https://www.fast2sms.com/dev/bulkV2"

# Matches the model's OTP validity (Admin.set_login_otp / set_sms_otp: 10 minutes)
OTP_EXPIRY_MINUTES = 10

_INDIAN_MOBILE_RE = re.compile(r"^[6-9]\d{9}$")


def normalize_indian_mobile(raw) -> str | None:
    """Return a 10-digit Indian mobile number (no country code), or None if it isn't one."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if _INDIAN_MOBILE_RE.match(digits) else None


def _mask(mobile: str) -> str:
    return f"******{mobile[-4:]}" if mobile else "<none>"


def _fill(template: str, otp: str) -> str:
    return template.replace("{otp}", otp)


def _build_request(mobile: str, otp: str):
    """Return (url, json_body) for the configured route, or (None, missing_settings)."""
    route = getattr(settings, "FAST2SMS_ROUTE", "otp")
    if route == "dlt":
        missing = [
            name for name in ("FAST2SMS_SENDER_ID", "FAST2SMS_DLT_MESSAGE_ID")
            if not getattr(settings, name, "")
        ]
        if missing:
            return None, missing
        return FAST2SMS_DLT_URL, {
            "route": "dlt",
            "sender_id": settings.FAST2SMS_SENDER_ID,
            "message": settings.FAST2SMS_DLT_MESSAGE_ID,
            "variables_values": _fill(getattr(settings, "FAST2SMS_DLT_VARIABLES", "") or "{otp}", otp),
            "numbers": mobile,
        }

    if not getattr(settings, "FAST2SMS_OTP_ID", ""):
        return None, ["FAST2SMS_OTP_ID"]
    body = {
        "mobile": mobile,
        "otp_id": settings.FAST2SMS_OTP_ID,
        "otp": otp,
        "otp_length": len(otp),
        "otp_expiry": OTP_EXPIRY_MINUTES,
    }
    variables = getattr(settings, "FAST2SMS_OTP_VARIABLES", "")
    if variables:
        body["variables_values"] = _fill(variables, otp)
    return FAST2SMS_OTP_URL, body


def debug_otp_fields(otp) -> dict:
    """{'debug_otp': otp} when OTP_IN_RESPONSE is on (testing/staging only), else {}."""
    if getattr(settings, "OTP_IN_RESPONSE", False) and otp:
        return {"debug_otp": str(otp)}
    return {}


def send_otp_sms(mobile, otp) -> bool:
    """Send an OTP by SMS. Returns True on success, False on any failure (never raises)."""
    otp = str(otp or "").strip()
    number = normalize_indian_mobile(mobile)
    if not number:
        logger.warning("OTP SMS not sent: invalid Indian mobile number %r", _mask(str(mobile or "")))
        return False
    if not otp:
        logger.warning("OTP SMS not sent to %s: empty OTP", _mask(number))
        return False

    provider = getattr(settings, "SMS_PROVIDER", "console")
    if provider != "fast2sms":
        if settings.DEBUG:
            logger.info("[console SMS] OTP for %s is %s", _mask(number), otp)
        else:
            logger.info("[console SMS] OTP generated for %s (SMS_PROVIDER=console, not sent)", _mask(number))
        return True

    api_key = getattr(settings, "FAST2SMS_API_KEY", "")
    url, body = _build_request(number, otp)
    if not api_key or url is None:
        missing = (["FAST2SMS_API_KEY"] if not api_key else []) + (body if url is None else [])
        logger.error("OTP SMS not sent to %s: Fast2SMS settings missing: %s", _mask(number), ", ".join(missing))
        return False

    route = getattr(settings, "FAST2SMS_ROUTE", "otp")
    try:
        response = requests.post(
            url,
            json=body,
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            timeout=getattr(settings, "FAST2SMS_TIMEOUT", 10),
        )
    except requests.RequestException as exc:
        logger.error("Fast2SMS %s request failed for %s: %s", route, _mask(number), exc.__class__.__name__)
        return False

    try:
        data = response.json()
    except ValueError:
        data = {}

    returned = data.get("return") if isinstance(data, dict) else None
    if response.status_code == 200 and (returned is True or str(returned).lower() == "true"):
        logger.info("Fast2SMS %s OTP sent to %s (request_id=%s)", route, _mask(number), data.get("request_id"))
        return True

    logger.error(
        "Fast2SMS %s OTP failed for %s: http=%s status_code=%s message=%s",
        route,
        _mask(number),
        response.status_code,
        data.get("status_code") if isinstance(data, dict) else None,
        data.get("message") if isinstance(data, dict) else (response.text or "")[:200],
    )
    return False
