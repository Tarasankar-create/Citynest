import logging
import socket
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Enquiry, InstantCallback

logger = logging.getLogger(__name__)


def _safe_delay(task, *args):
    """Fires Celery task if Redis is reachable, otherwise falls back to synchronous local execution."""
    from CityNest.redis_utils import is_redis_available
    if is_redis_available():
        try:
            task.delay(*args)
            return
        except Exception:
            pass

    try:
        task(*args)
    except Exception as exc:
        logger.warning("Local dispatch fallback failed: %s", exc)


@receiver(pre_save, sender=Enquiry)
def stash_previous_enquiry_fields(sender, instance, **kwargs):
    if instance.pk:
        old = Enquiry.objects.filter(pk=instance.pk).values("assigned_agent_id", "status").first()
        if old:
            instance._prev_agent_id = old.get("assigned_agent_id")
            instance._prev_status = old.get("status")
        else:
            instance._prev_agent_id = None
            instance._prev_status = None
    else:
        instance._prev_agent_id = None
        instance._prev_status = None


@receiver(post_save, sender=Enquiry)
def on_enquiry_saved(sender, instance, created, **kwargs):
    from .tasks import send_enquiry_notifications_task

    if created:
        types = ["new_enquiry_admin", "new_enquiry_owner"]
        if instance.assigned_agent_id:
            types.append("lead_assigned_agent")
        _safe_delay(send_enquiry_notifications_task, instance.pk, types)
    else:
        prev_agent_id = getattr(instance, "_prev_agent_id", None)
        if instance.assigned_agent_id and instance.assigned_agent_id != prev_agent_id:
            _safe_delay(send_enquiry_notifications_task, instance.pk, ["lead_assigned_agent"])

        prev_status = getattr(instance, "_prev_status", None)
        if instance.status != prev_status and instance.status in ("contacted", "closed"):
            try:
                from .notifications.service import dispatch_enquiry_status_updated_notification
                dispatch_enquiry_status_updated_notification(
                    instance.pk, instance.status, getattr(instance, "notes", "") or ""
                )
            except Exception as exc:
                logger.warning("Status update notification failed: %s", exc)



@receiver(post_save, sender=InstantCallback)
def on_callback_saved(sender, instance, created, **kwargs):
    from .tasks import send_callback_notifications_task

    if created:
        _safe_delay(send_callback_notifications_task, instance.pk)
