import logging
import socket
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import PropertyListing, PropertyRequest, PropertyDocument
from .tasks import (
    async_dispatch_listing_notifications,
    async_dispatch_property_request_notifications,
    async_dispatch_edit_request_notifications,
)

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _on_commit(callback):
    """
    Runs notification dispatch only after the surrounding DB transaction commits, so a Celery
    worker (USE_CELERY=true) never looks for a record that is not committed yet. Outside a
    transaction Django runs the callback immediately.
    """
    import sys
    if "test" in sys.argv:
        callback()
        return

    try:
        transaction.on_commit(callback)
    except Exception as exc:
        logger.warning("on_commit scheduling failed, dispatching now: %s", exc)
        callback()


def _safe_delay(task_func, *args, **kwargs):
    _on_commit(lambda: _dispatch_listing_now(task_func, *args, **kwargs))


def _dispatch_listing_now(task_func, *args, **kwargs):
    if _is_redis_available():
        try:
            return task_func.delay(*args, **kwargs)
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_listing_notifications
        dispatch_listing_notifications(*args, **kwargs)
    except Exception as exc:
        logger.warning("Local dispatch fallback failed: %s", exc)


@receiver(pre_save, sender=PropertyListing)
def stash_previous_listing_state(sender, instance, **kwargs):
    if instance.pk:
        prev = (
            PropertyListing.objects.filter(pk=instance.pk)
            .values(
                "verification_status",
                "moderation_status",
                "request_verified_tag",
                "assigned_agent_id",
                "is_active",
                "availability_status",
                "resubmitted_at",
            )
            .first()
        )
        if prev:
            instance._previous_verification_status = prev.get("verification_status")
            instance._previous_moderation_status = prev.get("moderation_status")
            instance._previous_request_verified_tag = prev.get("request_verified_tag")
            instance._previous_assigned_agent_id = prev.get("assigned_agent_id")
            instance._previous_is_active = prev.get("is_active")
            instance._previous_availability_status = prev.get("availability_status")
            instance._previous_resubmitted_at = prev.get("resubmitted_at")


@receiver(post_save, sender=PropertyListing)
def listing_saved_handler(sender, instance, created, **kwargs):
    events = []
    if created:
        events.append("listing_created")
        if instance.assigned_agent:
            events.append("agent_verification_assigned")
        if getattr(instance, "request_verified_tag", False):
            events.append("verification_requested")
    else:
        prev_verif = getattr(instance, "_previous_verification_status", None)
        prev_mod = getattr(instance, "_previous_moderation_status", None)
        prev_req_verif = getattr(instance, "_previous_request_verified_tag", None)
        prev_agent_id = getattr(instance, "_previous_assigned_agent_id", None)
        prev_is_active = getattr(instance, "_previous_is_active", None)

        if instance.request_verified_tag and not prev_req_verif:
            events.append("verification_requested")

        if instance.verification_status == "verified" and prev_verif != "verified":
            events.append("listing_verified")

        if instance.assigned_agent_id and prev_agent_id != instance.assigned_agent_id:
            events.append("agent_verification_assigned")

        prev_resub = getattr(instance, "_previous_resubmitted_at", None)
        is_resubmitted = bool(
            instance.resubmitted_at
            and instance.resubmitted_at != prev_resub
            and instance.moderation_status in ("pending", "awaiting_builder")
        )

        if instance.moderation_status == "approved" and prev_mod != "approved":
            events.append("listing_approved")
        elif instance.moderation_status == "rejected" and prev_mod != "rejected":
            events.append("listing_rejected")
        elif instance.moderation_status == "needs_revision" and prev_mod != "needs_revision":
            events.append("listing_needs_revision")
        elif instance.moderation_status == "flagged" and prev_mod != "flagged":
            events.append("listing_flagged")
        elif is_resubmitted:
            events.append("listing_resubmitted")
        elif instance.moderation_status == "pending" and prev_mod == "approved":
            # Admin moved a live/approved listing back to review (unpublish).
            events.append("listing_unpublished")

        if instance.is_active and not prev_is_active:
            events.append("listing_published")

    # Synchronize linked promotional banner campaigns with property status
    try:
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        is_unavail = (
            not instance.is_active
            or getattr(instance, "availability_status", "") in ("sold", "rented")
            or getattr(instance, "moderation_status", "") in ("rejected", "flagged")
        )
        if is_unavail:
            linked_reqs = PropertyRequest.objects.filter(property_listing=instance, banner_campaign__isnull=False)
            for req in linked_reqs:
                if req.banner_campaign and req.banner_campaign.queue_status == BannerQueueStatus.ACTIVE:
                    req.banner_campaign.queue_status = BannerQueueStatus.PAUSED
                    req.banner_campaign.is_active = False
                    req.banner_campaign.save(update_fields=["queue_status", "is_active"])
        elif instance.is_active and getattr(instance, "moderation_status", "") == "approved" and getattr(instance, "availability_status", "") == "available":
            linked_reqs = PropertyRequest.objects.filter(property_listing=instance, banner_campaign__isnull=False)
            for req in linked_reqs:
                if req.banner_campaign and req.banner_campaign.queue_status == BannerQueueStatus.PAUSED and req.payment_status == "paid":
                    from ContentManagement.queue_services import get_banner_capacity_status
                    cap = get_banner_capacity_status(city=req.city, locality=req.locality)
                    req.banner_campaign.queue_status = BannerQueueStatus.ACTIVE if not cap.get("is_full", False) else BannerQueueStatus.QUEUED
                    req.banner_campaign.is_active = True
                    req.banner_campaign.save(update_fields=["queue_status", "is_active"])
    except Exception:
        pass

    if events:
        _safe_delay(async_dispatch_listing_notifications, instance.pk, events)


@receiver(post_save, sender=PropertyDocument)
def property_document_saved_handler(sender, instance, created, **kwargs):
    if created and instance.listing:
        if getattr(instance.listing, "request_verified_tag", False):
            _safe_delay(async_dispatch_listing_notifications, instance.listing.pk, ["verification_requested"])


def _safe_delay_property_request(request_pk: int, event_type: str, extra_data: dict = None):
    _on_commit(lambda: _dispatch_property_request_now(request_pk, event_type, extra_data))


def _dispatch_property_request_now(request_pk: int, event_type: str, extra_data: dict = None):
    if _is_redis_available():
        try:
            return async_dispatch_property_request_notifications.delay(request_pk, event_type, extra_data)
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_property_request_notification
        dispatch_property_request_notification(request_pk, event_type, extra_data)
    except Exception as exc:
        logger.warning("Local dispatch fallback failed for property request: %s", exc)


def _safe_delay_edit_request(edit_req_pk: int, event_type: str, extra_data: dict = None):
    _on_commit(lambda: _dispatch_edit_request_now(edit_req_pk, event_type, extra_data))


def _dispatch_edit_request_now(edit_req_pk: int, event_type: str, extra_data: dict = None):
    if _is_redis_available():
        try:
            return async_dispatch_edit_request_notifications.delay(edit_req_pk, event_type, extra_data)
        except Exception:
            pass
    try:
        from .notifications.service import dispatch_edit_request_notification
        dispatch_edit_request_notification(edit_req_pk, event_type, extra_data)
    except Exception as exc:
        logger.warning("Local dispatch fallback failed for edit request: %s", exc)


@receiver(pre_save, sender=PropertyRequest)
def property_request_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = PropertyRequest.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=PropertyRequest)
def property_request_saved_handler(sender, instance, created, **kwargs):
    try:
        if created:
            _safe_delay_property_request(instance.pk, "status", {"status": "submitted", "note": "Request received"})
            # Alert Admin team of new ad post request
            try:
                from LoginAccess.models import InAppNotification, NotificationType
                submitter = instance.submitter_name or (instance.user.name if instance.user else "User")
                InAppNotification.broadcast_to_admins(
                    title="New Ad Post Request Submitted",
                    message=f"New ad request '{instance.title or instance.post_type}' ({instance.request_id}) submitted by {submitter}. Pending review.",
                    notification_type=NotificationType.PROPERTY,
                    action_url=f"/admin/advertise/{instance.request_id}",
                )
            except Exception as admin_notif_err:
                logger.warning("Admin broadcast notification failed for property request: %s", admin_notif_err)
        elif instance.status in ["approved", "rejected", "needs_revision", "waitlisted", "cancelled"]:
            prev_status = getattr(instance, "_previous_status", None)
            if prev_status != instance.status:
                _safe_delay_property_request(instance.pk, "status", {"status": instance.status, "note": instance.admin_note})
    except Exception as exc:
        logger.warning("Property request notification dispatch failed: %s", exc)


