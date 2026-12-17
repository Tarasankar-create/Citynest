import logging
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DailyAnalyticsSnapshot
from .notifications.services import _is_redis_available, dispatch_analytics_notifications

logger = logging.getLogger(__name__)


import threading


def _safe_dispatch(event_type: str, entity_pk: int = None, extra_data: dict = None):
    """Dispatches via Celery if Redis is up, otherwise runs non-blocking daemon thread."""
    if _is_redis_available():
        try:
            from .notifications.tasks import dispatch_analytics_notifications_task
            dispatch_analytics_notifications_task.delay(event_type, entity_pk, extra_data)
            return
        except Exception:
            pass
    threading.Thread(
        target=dispatch_analytics_notifications,
        args=(event_type, entity_pk, extra_data),
        daemon=True,
    ).start()


@receiver(post_save, sender=DailyAnalyticsSnapshot)
def on_daily_snapshot_saved(sender, instance, created, **kwargs):
    """Sends executive digest to Admins when a daily snapshot is recorded."""
    if created:
        _safe_dispatch(event_type="daily_digest", entity_pk=instance.pk)
