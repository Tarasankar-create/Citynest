import logging
import socket
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import InspectionSlot

logger = logging.getLogger(__name__)


def _safe_dispatch(task, fallback_types, slot_pk):
    """Fires Celery task if Redis is reachable, otherwise dispatches directly synchronously."""
    from CityNest.redis_utils import is_redis_available
    if is_redis_available():
        try:
            task.delay(slot_pk)
            return
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_inspection_notifications
        dispatch_inspection_notifications(slot_pk, fallback_types)
    except Exception as exc:
        logger.warning("Direct notification dispatch failed for slot %s: %s", slot_pk, exc)


@receiver(pre_save, sender=InspectionSlot)
def stash_previous_inspection_status(sender, instance, **kwargs):
    if instance.pk:
        instance._previous_status = (
            InspectionSlot.objects.filter(pk=instance.pk)
            .values_list("status", flat=True)
            .first()
        )
    else:
        instance._previous_status = None


@receiver(post_save, sender=InspectionSlot)
def on_inspection_slot_saved(sender, instance, created, **kwargs):
    from .models import InspectionStatus
    if instance.status == InspectionStatus.HOLD:
        return

    from .tasks import (
        send_inspection_booked_notifications,
        send_inspection_status_notifications,
    )

    if created:
        _safe_dispatch(send_inspection_booked_notifications, ["inspection_booked"], instance.pk)
    else:
        previous_status = getattr(instance, "_previous_status", None)
        if previous_status and previous_status != instance.status:
            if previous_status == InspectionStatus.HOLD and instance.status == InspectionStatus.CONFIRMED:
                _safe_dispatch(send_inspection_booked_notifications, ["inspection_booked"], instance.pk)
            else:
                _safe_dispatch(send_inspection_status_notifications, ["inspection_status_changed"], instance.pk)
