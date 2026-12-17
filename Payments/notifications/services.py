import logging
import socket
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import (
    build_payment_failed_payload,
    build_payment_success_payload,
    build_refund_processed_payload,
)

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _send_to_user(user, title: str, body: str, payload: dict):
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.warning("FCM failed for user %s: %s", getattr(user, "user_id", user.pk), exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.warning("Webhook failed: %s", exc)

    try:
        from LoginAccess.models import InAppNotification, NotificationType
        action_url = payload.get("action_url") or ("/admin/payments" if getattr(user, "is_admin", False) else "/dashboard")
        InAppNotification.send_notification(
            user=user,
            title=title,
            message=body,
            notification_type=NotificationType.PAYMENT,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed for user %s: %s", getattr(user, "user_id", user.pk), exc)


def dispatch_payment_notifications(event_type: str, txn_pk: int):
    from Payments.models import PaymentTransaction

    txn = PaymentTransaction.objects.select_related("user").filter(pk=txn_pk).first()
    if not txn:
        return

    if event_type == "payment_success":
        payload = build_payment_success_payload(txn)
    elif event_type == "payment_failed":
        payload = build_payment_failed_payload(txn)
    elif event_type == "refund_processed":
        payload = build_refund_processed_payload(txn)
    else:
        logger.warning("Unrecognized payment event_type: %s for txn %s", event_type, txn_pk)
        return
    _send_to_user(txn.user, payload["title"], payload["message"], payload)

    if event_type == "payment_success":
        try:
            from .receipt_email import send_payment_receipt_email
            send_payment_receipt_email(txn, user=txn.user)
        except Exception as email_err:
            logger.warning("Receipt email dispatch failed for txn %s: %s", txn.transaction_id, email_err)
