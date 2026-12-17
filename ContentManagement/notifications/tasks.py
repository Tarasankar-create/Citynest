import logging
from celery import shared_task
from .services import dispatch_content_notifications

logger = logging.getLogger(__name__)


@shared_task(name="content.dispatch_notifications_task")
def dispatch_content_notifications_task(event_type: str, entity_pk: int, extra_data: dict = None):
    try:
        dispatch_content_notifications(event_type, entity_pk, extra_data)
    except Exception as exc:
        logger.exception("Failed to dispatch content notifications asynchronously: %s", exc)
