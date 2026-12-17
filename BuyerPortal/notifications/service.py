import logging
from LoginAccess.models import Admin, InAppNotification, NotificationType
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import (
    build_buyer_requirement_posted_payload,
    build_buyer_requirement_admin_payload,
    build_saved_search_match_payload,
    build_buyer_welcome_payload,
    build_buyer_low_credit_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict, notif_type=NotificationType.SYSTEM):
    """
    Safely delivers notification via:
    1. In-App Notification (database inbox)
    2. FCM Push Notification (mobile)
    3. Webhook dispatch
    """
    if not user:
        return None

    # 1. In-App Notification (Database Inbox)
    in_app = None
    try:
        in_app = InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=notif_type,
            action_url=payload.get("action_url", ""),
        )
    except Exception as exc:
        logger.exception("InAppNotification failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    # 2. FCM Push Notification
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    # 3. Webhook Dispatch
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed for user_pk=%s: %s", getattr(user, "pk", None), exc)

    return in_app


def notify_buyer_welcome(user):
    """Sends welcome notification to newly registered buyer."""
    try:
        payload = build_buyer_welcome_payload(user)
        title = "Welcome to CityNest!"
        body = payload["message"]
        _send_to_user(user, title, body, payload, notif_type=NotificationType.SYSTEM)
    except Exception as exc:
        logger.exception("notify_buyer_welcome error: %s", exc)


def notify_buyer_requirement_posted(requirement):
    """
    1. Confirms posting to buyer.
    2. Broadcasts notification to all Admin & CityNest Agent accounts.
    """
    try:
        # 1. Notify Buyer
        buyer_payload = build_buyer_requirement_posted_payload(requirement)
        _send_to_user(
            requirement.buyer,
            "Requirement Posted Successfully",
            buyer_payload["message"],
            buyer_payload,
            notif_type=NotificationType.LEAD,
        )

        # 2. Broadcast to Admins
        admin_payload = build_buyer_requirement_admin_payload(requirement)
        InAppNotification.broadcast_to_admins(
            title=f"New Buyer Requirement in {requirement.city}",
            message=admin_payload["message"],
            notification_type=NotificationType.LEAD,
            action_url=admin_payload["action_url"],
        )
    except Exception as exc:
        logger.exception("notify_buyer_requirement_posted error: %s", exc)


def notify_saved_search_match(saved_search, listing):
    """Notifies buyer when a new or updated approved listing matches their saved search."""
    try:
        payload = build_saved_search_match_payload(saved_search, listing)
        title = f"Search Match: {saved_search.name}"
        body = payload["message"]
        _send_to_user(
            saved_search.buyer,
            title,
            body,
            payload,
            notif_type=NotificationType.PROPERTY,
        )
    except Exception as exc:
        logger.exception("notify_saved_search_match error: %s", exc)


def notify_buyer_low_credit(credit):
    """Notifies buyer when their contact reveal balance drops to 1 or 0 (Plan Enforcement Mode only)."""
    try:
        from Subscriptions.services import get_buyer_contact_reveal_policy
        policy = get_buyer_contact_reveal_policy(credit.buyer)
        if policy.get("is_unlimited"):
            return  # Do not notify when contact reveals are free & unlimited

        payload = build_buyer_low_credit_payload(credit)
        title = "Low Contact Credits Alert"
        body = payload["message"]
        _send_to_user(
            credit.buyer,
            title,
            body,
            payload,
            notif_type=NotificationType.PAYMENT,
        )
    except Exception as exc:
        logger.exception("notify_buyer_low_credit error: %s", exc)
