import logging

from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import build_agent_absent_admin_payload

logger = logging.getLogger(__name__)


def _send_to_admin(admin_user, payload):
    if getattr(admin_user, "fcm_token", None):
        try:
            send_fcm_notification(admin_user.fcm_token, "Agent Marked Absent", payload["message"], payload)
        except Exception as exc:
            logger.exception("FCM failed for agent_absent admin_pk=%s: %s", admin_user.pk, exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed for agent_absent admin_pk=%s: %s", admin_user.pk, exc)

    # In-App Notification Inbox bridge
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        InAppNotification.send_notification(
            recipient=admin_user,
            title="Agent Marked Absent",
            message=payload.get("message", "Field agent has been marked absent/on leave."),
            notification_type=NotificationType.SYSTEM,
            action_url="/admin/availability",
        )
    except Exception as exc:
        logger.exception("InAppNotification failed for agent absence: %s", exc)


def dispatch_absence_notifications(availability_pk: int) -> None:
    from LoginAccess.models import Admin

    from ..models import AgentAvailability

    try:
        availability = AgentAvailability.objects.select_related("agent").get(pk=availability_pk)
    except AgentAvailability.DoesNotExist:
        logger.error("dispatch_absence_notifications: availability pk=%s not found", availability_pk)
        return

    payload = build_agent_absent_admin_payload(availability)
    admins = Admin.objects.filter(role="ADMIN", is_active=True)
    for admin_user in admins.iterator():
        _send_to_admin(admin_user, payload)
