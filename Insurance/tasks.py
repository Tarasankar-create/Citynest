"""
Insurance Celery Tasks
Async notification dispatch with Redis availability check and sync fallback.
Mirrors the pattern used in HomeLoans/tasks.py.
"""

import logging
import socket

from celery import shared_task

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Redis guard
# ---------------------------------------------------------------------------

from CityNest.redis_utils import is_redis_available as _is_redis_available


def _safe_delay(task_func, *args, **kwargs) -> None:
    """
    Fire a Celery task if Redis is up, else fall back to synchronous dispatch.
    This ensures notifications are never silently dropped in dev/staging environments
    that don't run a broker.
    """
    if _is_redis_available():
        try:
            task_func.delay(*args, **kwargs)
            return
        except Exception as exc:
            logger.warning("Celery dispatch failed, falling back to sync: %s", exc)

    # Synchronous fallback
    try:
        from .notifications.service import dispatch_insurance_notifications
        dispatch_insurance_notifications(*args, **kwargs)
    except Exception as exc:
        logger.warning("Sync fallback notification dispatch failed: %s", exc)


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------

@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_insurance_notification_task(self, entity_pk: int, event: str):
    """
    Celery task to dispatch insurance quote notifications.

    Args:
        entity_pk: Primary key of InsuranceQuoteRequest.
        event: One of 'created', 'callback_created', 'status_updated', 'expert_assigned'.
    """
    from .notifications.service import dispatch_insurance_notifications
    try:
        dispatch_insurance_notifications(entity_pk, event)
    except Exception as exc:
        logger.exception("send_insurance_notification_task failed: %s", exc)
        raise self.retry(exc=exc)
