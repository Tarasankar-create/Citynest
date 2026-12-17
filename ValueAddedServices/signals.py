from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from .models import ServiceRequest, RentAgreementRequest
from .tasks import send_vas_notification_task, _safe_delay


@receiver(post_save, sender=ServiceRequest)
def service_request_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_vas_notification_task, "request", instance.pk, "created")


@receiver(pre_save, sender=RentAgreementRequest)
def rent_agreement_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = RentAgreementRequest.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=RentAgreementRequest)
def rent_agreement_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_vas_notification_task, "agreement", instance.pk, "created")
    else:
        prev_status = getattr(instance, "_previous_status", None)
        if prev_status != instance.status:
            _safe_delay(send_vas_notification_task, "agreement", instance.pk, "status_updated")
