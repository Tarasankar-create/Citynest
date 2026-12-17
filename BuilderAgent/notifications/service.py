import logging
from LoginAccess.models import InAppNotification, NotificationType
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

logger = logging.getLogger(__name__)


def send_builder_agent_notification(
    recipient,
    title: str,
    message: str,
    payload: dict,
    notification_type: str = NotificationType.PROPERTY,
    send_push: bool = False,
    metadata: dict = None,
):
    """
    Unified dispatcher for Builder Agent notifications:
    - In-app inbox (InAppNotification)
    - FCM Push notifications (if device token present)
    - Webhook event dispatch
    """
    if not recipient:
        return None

    # 1. FCM Push
    if getattr(recipient, "fcm_token", None):
        try:
            send_fcm_notification(recipient.fcm_token, title, message, payload)
        except Exception as exc:
            logger.warning("FCM push failed for builder agent user_pk=%s: %s", getattr(recipient, "pk", None), exc)

    # 2. Outgoing Webhooks
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.warning("Webhook dispatch failed for builder agent payload: %s", exc)

    # 3. Persistent In-App Notification
    try:
        action_url = payload.get("action_url") or ""
        # Auto-classify notification type if using default
        resolved_type = notification_type
        if resolved_type == NotificationType.PROPERTY:
            event_str = str(payload.get("event") or payload.get("type") or payload.get("notification_type") or "").lower()
            if "lead" in event_str:
                resolved_type = NotificationType.LEAD
            elif "approved" in event_str or "rejected" in event_str or "revision" in event_str:
                resolved_type = NotificationType.APPROVAL
            elif "payment" in event_str or "order" in event_str:
                resolved_type = NotificationType.PAYMENT

        return InAppNotification.send_notification(
            recipient=recipient,
            title=title,
            message=message,
            notification_type=resolved_type,
            action_url=action_url,
            send_push=send_push,
            metadata=metadata,
        )
    except Exception as exc:
        logger.warning("Failed creating InAppNotification for builder agent user_pk=%s: %s", getattr(recipient, "pk", None), exc)
        return None
