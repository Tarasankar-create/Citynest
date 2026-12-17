import logging
import socket
from celery import shared_task

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


import threading

def _safe_delay(task_func, *args, **kwargs):
    if _is_redis_available():
        try:
            return task_func.delay(*args, **kwargs)
        except Exception:
            pass
    def _fallback_dispatch():
        try:
            from .notifications.service import dispatch_commission_notifications
            dispatch_commission_notifications(*args, **kwargs)
        except Exception as exc:
            logger.warning(f"Fallback notification dispatch failed: {exc}")
    thread = threading.Thread(target=_fallback_dispatch, daemon=True)
    thread.start()


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_commission_notification_task(self, entity_type: str, entity_pk: int, event: str):
    from .notifications.service import dispatch_commission_notifications
    try:
        dispatch_commission_notifications(entity_type, entity_pk, event)
    except Exception as exc:
        logger.exception("send_commission_notification_task failed: %s", exc)
        raise self.retry(exc=exc)
