import logging
from celery import shared_task
from .services import dispatch_payment_notifications

logger = logging.getLogger(__name__)


@shared_task(name="payments.dispatch_notifications_task")
def dispatch_payment_notifications_task(event_type: str, txn_pk: int):
    try:
        dispatch_payment_notifications(event_type, txn_pk)
    except Exception as exc:
        logger.exception("Failed to dispatch payment notification asynchronously: %s", exc)


@shared_task(name="payments.cleanup_stale_payment_orders_task")
def cleanup_stale_payment_orders_task(hours_threshold: int = 24):
    """
    Finds PENDING payment transactions older than `hours_threshold` hours and
    transitions them to EXPIRED to prevent dangling transactions.
    """
    from datetime import timedelta
    from django.utils import timezone
    from Payments.models import PaymentTransaction, PaymentStatus

    cutoff = timezone.now() - timedelta(hours=hours_threshold)
    stale_qs = PaymentTransaction.objects.filter(
        status=PaymentStatus.PENDING,
        created_at__lt=cutoff,
    )
    count = stale_qs.count()
    if count > 0:
        updated = stale_qs.update(status=PaymentStatus.EXPIRED, updated_at=timezone.now())
        logger.info("Marked %d stale pending payment transactions as EXPIRED (cutoff %s)", updated, cutoff)
        return {"expired_count": updated, "cutoff": cutoff.isoformat()}
    return {"expired_count": 0, "cutoff": cutoff.isoformat()}
