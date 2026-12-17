from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from .models import HomeLoanApplication
from .tasks import send_loan_notification_task, _safe_delay


@receiver(pre_save, sender=HomeLoanApplication)
def loan_application_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = HomeLoanApplication.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=HomeLoanApplication)
def loan_application_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_loan_notification_task, "application", instance.pk, "created")
    else:
        prev_status = getattr(instance, "_previous_status", None)
        if prev_status != instance.status:
            _safe_delay(send_loan_notification_task, "application", instance.pk, "status_updated")
