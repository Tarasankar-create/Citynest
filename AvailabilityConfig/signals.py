import logging

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import AgentAvailability, AvailabilityStatus

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=AgentAvailability)
def stash_previous_status(sender, instance, **kwargs):
    if instance.pk:
        instance._previous_status = (
            AgentAvailability.objects.filter(pk=instance.pk)
            .values_list("availability_status", flat=True)
            .first()
        )
    else:
        instance._previous_status = None


from CityNest.redis_utils import is_redis_available as _is_redis_available


@receiver(post_save, sender=AgentAvailability)
def on_availability_saved(sender, instance, created, **kwargs):
    previous_status = getattr(instance, "_previous_status", None)
    is_now_unavailable = instance.availability_status in (
        AvailabilityStatus.ABSENT,
        AvailabilityStatus.ON_LEAVE,
    )
    was_previously_available = previous_status not in (
        AvailabilityStatus.ABSENT,
        AvailabilityStatus.ON_LEAVE,
    )

    if not (created and is_now_unavailable) and not (is_now_unavailable and was_previously_available):
        return

    # 1. Trigger automated cascade reassignment for all booked visits on that date
    try:
        from Inspection.services import reassign_absent_agent_bookings
        reassigned = reassign_absent_agent_bookings(instance.agent_id, instance.date)
        logger.info(
            "Cascade reassignment completed for agent=%s on date=%s. %s visit(s) reassigned.",
            instance.agent_id, instance.date, reassigned
        )
    except Exception as exc:
        logger.exception(
            "Failed cascade reassignment for agent=%s date=%s: %s",
            instance.agent_id, instance.date, exc
        )

    # 2. Dispatch absence notification
    if _is_redis_available():
        try:
            from .tasks import send_absence_notifications
            send_absence_notifications.delay(instance.pk)
            logger.info("Absence notification enqueued for availability_pk=%s", instance.pk)
            return
        except Exception:
            pass

    def _dispatch_fallback():
        try:
            from .notifications.service import dispatch_absence_notifications
            dispatch_absence_notifications(instance.pk)
        except Exception as fb_exc:
            logger.exception("Direct absence notification dispatch failed: %s", fb_exc)

    import threading
    threading.Thread(target=_dispatch_fallback, daemon=True).start()

