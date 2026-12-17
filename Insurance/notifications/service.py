"""
Insurance Notification Service
Dispatches FCM push and webhook notifications for InsuranceQuoteRequest events.
Mirrors the pattern used in HomeLoans/notifications/service.py.
"""

import logging

from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import (
    build_new_quote_payload,
    build_quote_confirmation_payload,
    build_callback_confirmation_payload,
    build_quote_status_updated_payload,
    build_expert_assigned_payload,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _send_to_user(user, title: str, body: str, payload: dict) -> None:
    """Send FCM push + webhook + in-app notification to a single user. Errors are logged, not raised."""
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", user.pk, exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)

    # In-App Notification (Navbar Bell Dropdown)
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        action_url = f"/insurance/quotes/{payload.get('quote_id', '')}" if payload.get("quote_id") else "/admin/insurance"
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.INSURANCE,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed in Insurance service for user_pk=%s: %s", getattr(user, "pk", None), exc)


def _notify_all_admins(title: str, body: str, payload: dict) -> None:
    """Broadcast a notification to all active admin users."""
    admins = Admin.objects.filter(role="ADMIN", is_active=True)
    for admin_user in admins.iterator():
        _send_to_user(admin_user, title, body, payload)


# ---------------------------------------------------------------------------
# Main dispatcher — called from tasks.py (Celery) or directly as fallback
# ---------------------------------------------------------------------------

def dispatch_insurance_notifications(entity_pk: int, event: str) -> None:
    """
    Dispatch notifications for InsuranceQuoteRequest events.

    Events:
        - "created"           → admin alert + client confirmation
        - "callback_created"  → admin alert + 30-min callback confirmation to client
        - "status_updated"    → client status update
        - "expert_assigned"   → assigned expert lead alert
    """
    from Insurance.models import InsuranceQuoteRequest

    quote = (
        InsuranceQuoteRequest.objects
        .filter(pk=entity_pk)
        .select_related("provider", "user", "assigned_expert")
        .first()
    )
    if not quote:
        logger.warning("dispatch_insurance_notifications: quote pk=%s not found.", entity_pk)
        return

    if event == "created":
        # 1. Alert all admins
        payload = build_new_quote_payload(quote)
        _notify_all_admins("New Insurance Quote Request", payload["message"], payload)

        # 2. Confirm to the client if they are a registered user
        if quote.user:
            confirm_payload = build_quote_confirmation_payload(quote)
            _send_to_user(
                quote.user,
                "Quote Request Received",
                confirm_payload["message"],
                confirm_payload,
            )

    elif event == "callback_created":
        # 1. Alert all admins
        payload = build_new_quote_payload(quote)
        _notify_all_admins("New 30-Min Callback Request", payload["message"], payload)

        # 2. Confirm callback to client
        if quote.user:
            cb_payload = build_callback_confirmation_payload(quote)
            _send_to_user(
                quote.user,
                "Callback Confirmed",
                cb_payload["message"],
                cb_payload,
            )

    elif event == "status_updated":
        if quote.user:
            payload = build_quote_status_updated_payload(quote)
            _send_to_user(
                quote.user,
                "Insurance Quote Update",
                payload["message"],
                payload,
            )

    elif event == "expert_assigned":
        if quote.assigned_expert:
            payload = build_expert_assigned_payload(quote)
            _send_to_user(
                quote.assigned_expert,
                "Insurance Lead Assigned",
                payload["message"],
                payload,
            )

    else:
        logger.warning("dispatch_insurance_notifications: unknown event '%s'.", event)
