import logging
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import build_new_loan_application_payload, build_loan_status_updated_payload

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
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
        action_url = f"/loans/{payload.get('application_id', '')}" if payload.get("application_id") else "/admin/loans"
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.LOAN,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed in HomeLoans service for user_pk=%s: %s", getattr(user, "pk", None), exc)


def dispatch_loan_notifications(entity_type: str, entity_pk: int, event: str) -> None:
    from HomeLoans.models import HomeLoanApplication

    app = HomeLoanApplication.objects.filter(pk=entity_pk).select_related("bank", "user").first()
    if not app:
        return

    if event == "created":
        payload = build_new_loan_application_payload(app)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, "New Home Loan Application", payload["message"], payload)

    elif event == "status_updated":
        payload = build_loan_status_updated_payload(app)
        if app.user:
            _send_to_user(app.user, "Home Loan Status", payload["message"], payload)
