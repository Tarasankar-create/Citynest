import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_enquiry_notifications_task(self, enquiry_pk: int, notification_types: list):
    from .notifications.service import dispatch_enquiry_notifications
    try:
        dispatch_enquiry_notifications(enquiry_pk, notification_types)
    except Exception as exc:
        logger.exception("send_enquiry_notifications_task failed for pk=%s: %s", enquiry_pk, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_callback_notifications_task(self, callback_pk: int):
    from .notifications.service import dispatch_callback_notifications
    try:
        dispatch_callback_notifications(callback_pk)
    except Exception as exc:
        logger.exception("send_callback_notifications_task failed for pk=%s: %s", callback_pk, exc)
        raise self.retry(exc=exc)
