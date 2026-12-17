import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_absence_notifications(self, availability_pk):
    from AvailabilityConfig.notifications.service import dispatch_absence_notifications

    try:
        dispatch_absence_notifications(availability_pk)
    except Exception as exc:
        logger.exception(
            "Absence notification dispatch failed for availability_pk=%s: %s", availability_pk, exc
        )
        raise self.retry(exc=exc)
