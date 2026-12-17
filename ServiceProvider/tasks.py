import logging
import socket
from celery import shared_task

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _safe_delay(task_func, *args, **kwargs):
    if _is_redis_available():
        try:
            return task_func.delay(*args, **kwargs)
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_service_provider_notifications
        dispatch_service_provider_notifications(*args, **kwargs)
    except Exception as exc:
        logger.warning(f"Fallback notification dispatch failed: {exc}")


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_sp_notification_task(self, entity_type: str, entity_pk: int, event: str):
    from .notifications.service import dispatch_service_provider_notifications
    try:
        dispatch_service_provider_notifications(entity_type, entity_pk, event)
    except Exception as exc:
        logger.exception("send_sp_notification_task failed: %s", exc)
        raise self.retry(exc=exc)
