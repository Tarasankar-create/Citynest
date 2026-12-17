from django.db.models.signals import post_save, m2m_changed, pre_save
from django.dispatch import receiver
from .models import CommissionDeal, AgentPayout, CommissionRule, DealStatus, PayoutStatus
from .tasks import send_commission_notification_task, _safe_delay


@receiver(pre_save, sender=CommissionDeal)
def deal_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = CommissionDeal.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=CommissionDeal)
def deal_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_commission_notification_task, "deal", instance.pk, "created")
    else:
        prev_status = getattr(instance, "_previous_status", None)
        if prev_status != instance.status:
            _safe_delay(send_commission_notification_task, "deal", instance.pk, "status_updated")


@receiver(pre_save, sender=AgentPayout)
def payout_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = AgentPayout.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=AgentPayout)
def payout_post_save(sender, instance, created, **kwargs):
    prev_status = getattr(instance, "_previous_status", None)
    status_changed = created or (prev_status != instance.status)

    if not status_changed:
        return

    if instance.status in (PayoutStatus.COMPLETED, "completed"):
        # Mark associated deals as PAID so financial ledger stays consistent
        instance.deals.exclude(status=DealStatus.PAID).update(status=DealStatus.PAID)
        _safe_delay(send_commission_notification_task, "payout", instance.pk, "completed")
    elif instance.status in (PayoutStatus.REVERSED, "reversed"):
        instance.deals.filter(status=DealStatus.PAID).update(status=DealStatus.APPROVED)
        _safe_delay(send_commission_notification_task, "payout", instance.pk, "reversed")
    elif instance.status in (PayoutStatus.FAILED, "failed"):
        instance.deals.filter(status=DealStatus.PAID).update(status=DealStatus.APPROVED)
        _safe_delay(send_commission_notification_task, "payout", instance.pk, "failed")
    elif created:
        _safe_delay(send_commission_notification_task, "payout", instance.pk, "created")


@receiver(m2m_changed, sender=AgentPayout.deals.through)
def payout_deals_changed(sender, instance, action, pk_set, **kwargs):
    """When deals are attached to an already-completed payout, immediately mark them as PAID."""
    if action == "post_add" and (instance.status == PayoutStatus.COMPLETED or instance.status == "completed") and pk_set:
        CommissionDeal.objects.filter(pk__in=pk_set).exclude(status=DealStatus.PAID).update(status=DealStatus.PAID)


@receiver(post_save, sender=CommissionRule)
def rule_post_save(sender, instance, created, **kwargs):
    """Notifies the agent whenever an agent-specific commission rule is created or updated."""
    if instance.scope == "agent" and instance.agent:
        event = "created" if created else "updated"
        _safe_delay(send_commission_notification_task, "rule", instance.pk, event)

