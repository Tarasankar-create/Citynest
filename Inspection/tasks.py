import logging
from datetime import timedelta
from celery import shared_task
from django.utils import timezone

from .models import InspectionSlot, InspectionReminder, ReminderType

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_inspection_booked_notifications(self, slot_pk: int):
    from .notifications.service import dispatch_inspection_notifications
    try:
        dispatch_inspection_notifications(slot_pk, ["inspection_booked"])
    except Exception as exc:
        logger.exception("send_inspection_booked_notifications failed for slot_pk=%s: %s", slot_pk, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_inspection_status_notifications(self, slot_pk: int):
    from .notifications.service import dispatch_inspection_notifications
    try:
        dispatch_inspection_notifications(slot_pk, ["inspection_status_changed"])
    except Exception as exc:
        logger.exception("send_inspection_status_notifications failed for slot_pk=%s: %s", slot_pk, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_inspection_reminders(self):
    """Celery Beat task running every 5 minutes."""
    from LoginAccess.notifications.fcm import send_fcm_notification
    from LoginAccess.notifications.webhooks import post_webhook
    from .notifications.payloads import build_inspection_reminder_payload

    now = timezone.now()
    w24_start, w24_end = now + timedelta(hours=23), now + timedelta(hours=25)
    w1_start, w1_end = now + timedelta(minutes=55), now + timedelta(hours=1, minutes=5)

    slots_24h = InspectionSlot.objects.filter(
        scheduled_datetime__range=(w24_start, w24_end),
        status__in=["pending", "confirmed"],
    ).select_related("agent")

    slots_1h = InspectionSlot.objects.filter(
        scheduled_datetime__range=(w1_start, w1_end),
        status__in=["pending", "confirmed"],
    ).select_related("agent")

    processed = 0
    for slot, timing_label in [(s, "24 hours") for s in slots_24h] + [(s, "1 hour") for s in slots_1h]:
        _, created = InspectionReminder.objects.get_or_create(
            slot=slot,
            reminder_type=ReminderType.PUSH,
            timing_label=timing_label,
        )
        if not created:
            continue

        processed += 1
        payload = build_inspection_reminder_payload(slot, timing_label)

        # 1. Notify Assigned Field Inspector
        if slot.agent:
            try:
                title = f"Upcoming Inspection ({timing_label})"
                body = f"Inspection for {slot.listing_id} is scheduled at {slot.scheduled_datetime.strftime('%I:%M %p')}"
                send_fcm_notification(getattr(slot.agent, "fcm_token", None), title, body, payload, user=slot.agent)
            except Exception as e:
                logger.warning("FCM reminder failed: %s", e)

        # 2. Notify Listing Owner / Customer
        try:
            from Listings.models import PropertyListing
            from LoginAccess.models import Admin, InAppNotification, NotificationType

            owner_user = None
            listing = PropertyListing.objects.filter(listing_id=slot.listing_id).first()
            if listing and listing.user:
                owner_user = Admin.objects.filter(user_id=listing.user).first()
            if not owner_user and slot.buyer_mobile:
                owner_user = Admin.objects.filter(mobile_number=slot.buyer_mobile).first()

            if owner_user:
                cust_title = f"Inspection Visit Reminder ({timing_label})"
                cust_body = (
                    f"Reminder: An on-site verification inspection for {slot.listing_id} is scheduled for "
                    f"{(slot.slot_start or slot.scheduled_datetime).strftime('%d %b at %I:%M %p')}. "
                    f"Please ensure the premises are accessible."
                )
                try:
                    send_fcm_notification(getattr(owner_user, "fcm_token", None), cust_title, cust_body, payload, user=owner_user)
                except Exception:
                    pass
                InAppNotification.send_notification(
                    recipient=owner_user,
                    title=cust_title,
                    message=cust_body,
                    notification_type=NotificationType.PROPERTY,
                    action_url=f"/properties/{slot.listing_id}",
                )
        except Exception as owner_err:
            logger.warning("Customer inspection reminder failed: %s", owner_err)

        try:
            post_webhook(payload)
        except Exception as e:
            logger.warning("Webhook reminder failed: %s", e)

    return f"Reminders processed: {processed} slots"


@shared_task
def purge_expired_slot_holds_task():
    """Periodic task running every 5 minutes to clean up dead HOLD reservation rows."""
    from .services import purge_expired_slot_holds
    try:
        deleted = purge_expired_slot_holds()
        return f"Purged {deleted} expired hold reservations."
    except Exception as exc:
        logger.warning("Failed to purge expired slot holds: %s", exc)
        return "Purge failed"
