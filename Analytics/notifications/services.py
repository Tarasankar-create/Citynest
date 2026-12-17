import logging
import socket
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import build_daily_digest_payload, build_platform_milestone_payload

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _send_to_user(user, title: str, body: str, payload: dict):
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.warning("FCM failed for user_id=%s: %s", getattr(user, "user_id", user.pk), exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.warning("Webhook failed: %s", exc)


def dispatch_analytics_notifications(event_type: str, entity_pk: int = None, extra_data: dict = None):
    """Dispatches executive analytics notifications to all active Admins."""
    from Analytics.models import DailyAnalyticsSnapshot

    if event_type == "daily_digest":
        snapshot = DailyAnalyticsSnapshot.objects.filter(pk=entity_pk).first()
        if not snapshot:
            return

        payload = build_daily_digest_payload(snapshot)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, payload["title"], payload["message"], payload)

    elif event_type == "milestone":
        title = extra_data.get("title", "Milestone Achieved") if extra_data else "Milestone"
        msg = extra_data.get("message", "Target achieved") if extra_data else "Milestone reached"
        payload = build_platform_milestone_payload(title, msg)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, payload["title"], payload["message"], payload)
