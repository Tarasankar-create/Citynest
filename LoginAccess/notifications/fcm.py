import logging
import requests
from django.conf import settings

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_firebase_app = None


def _get_firebase_app():
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    import firebase_admin
    from firebase_admin import credentials

    service_account_path = getattr(settings, 'FIREBASE_SERVICE_ACCOUNT_PATH', '')
    if not service_account_path:
        raise RuntimeError(
            "FIREBASE_SERVICE_ACCOUNT_PATH is not configured. "
            "Set it in settings or .env to enable FCM push notifications."
        )

    cred = credentials.Certificate(service_account_path)
    _firebase_app = firebase_admin.initialize_app(cred)
    return _firebase_app


def _stringify_data(data: dict) -> dict:
    if not data:
        return {}
    return {str(k): str(v) if v is not None else "" for k, v in data.items()}


def is_expo_push_token(token: str) -> bool:
    if not isinstance(token, str):
        return False
    t = token.strip()
    return t.startswith("ExponentPushToken[") or t.startswith("ExpoPushToken[")


def send_expo_push_to_user(user, title: str, body: str, data_payload: dict = None) -> dict:
    """
    Dispatches push notifications to ALL active user sessions (devices) via Expo Push API.
    Respects UserNotificationPreference.
    """
    if not user:
        return {"skipped": True, "reason": "no_user"}

    # Respect user push notification preference
    try:
        from LoginAccess.models import UserNotificationPreference
        prefs = getattr(user, "notification_preferences", None) or UserNotificationPreference.objects.filter(user=user).first()
        notif_type = (data_payload or {}).get("type", "")
        if prefs and not prefs.allows("push", notif_type):
            logger.info("Push notification suppressed by user preference for user=%s type=%s", getattr(user, "pk", None), notif_type)
            return {"skipped": True, "reason": "user_preference_disabled"}
    except Exception:
        pass

    # Retrieve all active device tokens for this user
    active_tokens = list(user.device_push_tokens.filter(is_active=True).values_list("token", flat=True))
    if not active_tokens and getattr(user, "fcm_token", None):
        active_tokens = [user.fcm_token]

    if not active_tokens:
        logger.info("No active device push tokens for user=%s — skipping.", getattr(user, "pk", None))
        return {"skipped": True, "reason": "no_active_tokens"}

    return dispatch_expo_push_batch(active_tokens, title, body, data_payload, user=user)


def dispatch_expo_push_batch(tokens: list, title: str, body: str, data_payload: dict = None, user=None) -> dict:
    """
    Dispatches a batch of push notifications to multiple Expo push tokens in a single HTTP request.
    Handles per-device tickets and deactivates any unregistered device tokens.
    """
    valid_tokens = [t.strip() for t in tokens if t and is_expo_push_token(t)]
    non_expo_tokens = [t.strip() for t in tokens if t and not is_expo_push_token(t)]

    results = {"sent": True, "delivered_count": 0, "total_targets": len(tokens), "tickets": []}

    if valid_tokens:
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
            "Content-Type": "application/json",
        }
        expo_access_token = getattr(settings, "EXPO_ACCESS_TOKEN", "")
        if expo_access_token:
            headers["Authorization"] = f"Bearer {expo_access_token}"

        messages = [
            {
                "to": tok,
                "title": title or "CityNest",
                "body": body or "",
                "data": _stringify_data(data_payload),
                "sound": "default",
                "priority": "high",
                "channelId": "default",
            }
            for tok in valid_tokens
        ]

        try:
            response = requests.post(EXPO_PUSH_URL, json=messages, headers=headers, timeout=10)
            res_data = response.json()
            tickets = res_data.get("data", [])
            if isinstance(tickets, dict):
                tickets = [tickets]

            from LoginAccess.models import DevicePushToken, Admin
            for idx, ticket in enumerate(tickets):
                tok = valid_tokens[idx] if idx < len(valid_tokens) else None
                if ticket.get("status") == "ok":
                    results["delivered_count"] += 1
                    results["tickets"].append(ticket.get("id"))
                else:
                    err_code = ticket.get("details", {}).get("error", "")
                    if err_code == "DeviceNotRegistered" and tok:
                        DevicePushToken.objects.filter(token=tok).update(is_active=False)
                        Admin.objects.filter(fcm_token=tok).update(fcm_token="")
                        logger.info("Auto-pruned unregistered Expo token: %s", tok[:25])
        except Exception as exc:
            logger.exception("Failed to dispatch Expo push batch: %s", exc)
            results["sent"] = False
            results["error"] = str(exc)

    # Fallback for non-Expo legacy FCM tokens if present
    for tok in non_expo_tokens:
        try:
            _send_single_fcm_token(tok, title, body, data_payload, user=user)
            results["delivered_count"] += 1
        except Exception as exc:
            logger.warning("Legacy FCM push failed for token=%s: %s", tok[:15], exc)

    return results


def _send_single_fcm_token(fcm_token: str, title: str, body: str, data_payload: dict, user=None) -> dict:
    """Internal helper to dispatch to a native Firebase Cloud Messaging token."""
    _get_firebase_app()
    from firebase_admin import messaging

    message = messaging.Message(
        notification=messaging.Notification(title=title, body=body),
        data=_stringify_data(data_payload),
        token=fcm_token,
    )
    message_id = messaging.send(message)
    logger.info("FCM message sent: %s", message_id)
    return {"sent": True, "message_id": message_id}


def send_fcm_notification(fcm_token: str, title: str, body: str, data_payload: dict, user=None) -> dict:
    """
    Primary push notification dispatch function.
    Backward-compatible with all existing backend modules.
    If the recipient has active DevicePushToken sessions, delivers to all of them.
    If fcm_token is an Expo push token, sends via the Expo Push API.
    If fcm_token is a native FCM token, dispatches via Firebase Admin.
    """
    if not fcm_token and not user:
        logger.info("No push token or user available — skipping push notification.")
        return {"skipped": True, "reason": "no_push_token"}

    # Respect user push notification preference
    if user:
        try:
            from LoginAccess.models import UserNotificationPreference
            prefs = getattr(user, "notification_preferences", None) or UserNotificationPreference.objects.filter(user=user).first()
            notif_type = (data_payload or {}).get("type", "")
            if prefs and not prefs.allows("push", notif_type):
                logger.info("Push suppressed by user preference for user=%s type=%s", getattr(user, "pk", None), notif_type)
                return {"skipped": True, "reason": "user_preference_disabled"}
        except Exception:
            pass

    # If user has multiple active DevicePushToken sessions, dispatch to all of them
    if user and hasattr(user, "device_push_tokens") and user.device_push_tokens.filter(is_active=True).exists():
        return send_expo_push_to_user(user, title, body, data_payload)

    # Route based on token type
    clean_token = (fcm_token or "").strip()
    if not clean_token:
        logger.info("No push token available for user=%s — skipping push notification.", getattr(user, "pk", None))
        return {"skipped": True, "reason": "no_push_token"}
    if is_expo_push_token(clean_token):
        return dispatch_expo_push_batch([clean_token], title, body, data_payload, user=user)

    # Native FCM fallback / legacy handling
    try:
        return _send_single_fcm_token(clean_token, title, body, data_payload, user=user)
    except Exception as exc:
        err_str = str(exc).lower()
        if "notregistered" in err_str or "invalidargument" in err_str or "unregistered" in err_str or "not found" in err_str:
            try:
                from LoginAccess.models import Admin, DevicePushToken
                Admin.objects.filter(fcm_token=clean_token).update(fcm_token="")
                DevicePushToken.objects.filter(token=clean_token).update(is_active=False)
                logger.info("Automatically pruned invalid/expired device token: %s", clean_token[:15])
            except Exception as prune_err:
                logger.debug("Could not auto-prune invalid token: %s", prune_err)
        raise Exception(f"FCM delivery failed: {exc}") from exc


send_expo_push_notification = send_fcm_notification
send_push_notification = send_fcm_notification
