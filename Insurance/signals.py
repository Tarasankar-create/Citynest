"""
Insurance Signals
Listens to InsuranceQuoteRequest save events and fires async Celery notifications.
Mirrors the pattern used in HomeLoans/signals.py and Enquiry/signals.py.
"""

import logging

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import InsuranceQuoteRequest
from .tasks import _safe_delay, send_insurance_notification_task

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# pre_save: stash previous state so post_save can diff it
# ---------------------------------------------------------------------------

@receiver(pre_save, sender=InsuranceQuoteRequest)
def stash_previous_quote_fields(sender, instance, **kwargs):
    """Cache the previous status and assigned_expert_id before the record is saved."""
    if instance.pk:
        old = InsuranceQuoteRequest.objects.filter(pk=instance.pk).values(
            "status", "assigned_expert_id"
        ).first()
        if old:
            instance._prev_status = old.get("status")
            instance._prev_expert_id = old.get("assigned_expert_id")
        else:
            instance._prev_status = None
            instance._prev_expert_id = None
    else:
        instance._prev_status = None
        instance._prev_expert_id = None


# ---------------------------------------------------------------------------
# post_save: fire notifications based on what changed
# ---------------------------------------------------------------------------

@receiver(post_save, sender=InsuranceQuoteRequest)
def on_insurance_quote_saved(sender, instance, created, **kwargs):
    """
    Fires on every InsuranceQuoteRequest save.

    Events dispatched:
        created=True, request_type=FREE_QUOTE   → "created"
        created=True, request_type=CALLBACK_30MIN → "callback_created"
        created=False, status changed            → "status_updated"
        created=False, expert changed            → "expert_assigned"
    """
    if created:
        event = (
            "callback_created"
            if instance.request_type == "CALLBACK_30MIN"
            else "created"
        )
        _safe_delay(send_insurance_notification_task, instance.pk, event)
        return

    # --- Status changed ---
    prev_status = getattr(instance, "_prev_status", None)
    if instance.status != prev_status:
        _safe_delay(send_insurance_notification_task, instance.pk, "status_updated")

    # --- Expert assigned or re-assigned ---
    prev_expert_id = getattr(instance, "_prev_expert_id", None)
    if instance.assigned_expert_id and instance.assigned_expert_id != prev_expert_id:
        _safe_delay(send_insurance_notification_task, instance.pk, "expert_assigned")
