import logging
import socket
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import SubscriptionPlan, UserSubscription, SubscriptionStatus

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


@receiver(pre_save, sender=UserSubscription)
def on_subscription_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = UserSubscription.objects.filter(pk=instance.pk).values("status", "payment_link").first()
        if old:
            instance._previous_status = old.get("status")
            instance._previous_payment_link = old.get("payment_link")
        else:
            instance._previous_status = None
            instance._previous_payment_link = None
    else:
        instance._previous_status = None
        instance._previous_payment_link = None


@receiver(post_save, sender=UserSubscription)
def on_subscription_saved(sender, instance, created, **kwargs):
    from .tasks import send_subscription_notifications_task

    prev_status = getattr(instance, "_previous_status", None)
    prev_pay_link = getattr(instance, "_previous_payment_link", None)

    if instance.status == SubscriptionStatus.ACTIVE and (created or prev_status != SubscriptionStatus.ACTIVE):
        types = ["subscription_activated"]
        if created:
            types.append("admin_new_subscription")
        _safe_delay(send_subscription_notifications_task, instance.pk, types)
    elif (
        instance.status == SubscriptionStatus.PENDING_PAYMENT
        and getattr(instance, "payment_link", None)
        and (created or prev_status != SubscriptionStatus.PENDING_PAYMENT or not prev_pay_link)
    ):
        types = ["subscription_payment_pending"]
        _safe_delay(send_subscription_notifications_task, instance.pk, types)
    elif instance.status == SubscriptionStatus.CANCELLED and (created or prev_status != SubscriptionStatus.CANCELLED):
        types = ["subscription_cancelled"]
        _safe_delay(send_subscription_notifications_task, instance.pk, types)
    elif instance.status == SubscriptionStatus.EXPIRED and (created or prev_status != SubscriptionStatus.EXPIRED):
        types = ["subscription_expired"]
        _safe_delay(send_subscription_notifications_task, instance.pk, types)


@receiver(pre_save, sender=SubscriptionPlan)
def on_plan_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = SubscriptionPlan.objects.filter(pk=instance.pk).values("is_active").first()
        instance._previous_is_active = old.get("is_active") if old else None
    else:
        instance._previous_is_active = None


@receiver(post_save, sender=SubscriptionPlan)
def on_plan_saved(sender, instance, created, **kwargs):
    from .tasks import send_plan_catalog_notification_task

    prev_active = getattr(instance, "_previous_is_active", None)

    # If this is a newly created targeted personalized plan, notify the target user directly
    if created and instance.target_user and instance.is_active:
        from .notifications.service import dispatch_personalized_plan_offer_notification
        try:
            dispatch_personalized_plan_offer_notification(instance)
        except Exception as exc:
            logger.warning("Failed to dispatch personalized plan offer notification: %s", exc)

    if not instance.is_active:
        if created or prev_active is not False:
            event_type = "plan_status_changed"
        else:
            return
    elif created:
        event_type = "plan_created"
    else:
        event_type = "plan_updated"
    _safe_delay(send_plan_catalog_notification_task, instance.pk, event_type)
