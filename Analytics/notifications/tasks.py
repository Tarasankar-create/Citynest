import logging
from celery import shared_task
from .services import dispatch_analytics_notifications

logger = logging.getLogger(__name__)


@shared_task(name="analytics.dispatch_notifications_task")
def dispatch_analytics_notifications_task(event_type: str, entity_pk: int = None, extra_data: dict = None):
    try:
        dispatch_analytics_notifications(event_type, entity_pk, extra_data)
    except Exception as exc:
        logger.exception("Failed to dispatch analytics notifications asynchronously: %s", exc)
