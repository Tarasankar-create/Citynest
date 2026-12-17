import logging
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver
from .models import (
    ListingPaymentStatus,
    ProviderServiceListing,
    ProviderServiceListingEditRequest,
    ServiceListingEditRequestStatus,
    ServiceBooking,
    ServiceListingStatus,
    ServiceProviderProfile,
    ServiceProviderReview,
    ServiceProviderKYC,
)
from .tasks import send_sp_notification_task, _safe_delay

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=ServiceBooking)
def booking_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = ServiceBooking.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=ServiceBooking)
def booking_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_sp_notification_task, "booking", instance.pk, "created")
    else:
        # Venue Waitlist Cascade Notifications (Option C)
        try:
            from django.db.models import Q
            from LoginAccess.models import InAppNotification, NotificationType
            from .utils import do_shifts_collide

            # Collect all booked spaces (handling both m2m venue_spaces and fk venue_space)
            booked_spaces = list(instance.venue_spaces.all()) if hasattr(instance, "venue_spaces") else []
            if not booked_spaces and instance.venue_space:
                booked_spaces = [instance.venue_space]

            if booked_spaces and instance.event_or_move_date and instance.preferred_time_slot:
                inst_start_date = instance.event_or_move_date
                inst_end_date = getattr(instance, "event_end_date", None) or inst_start_date
                space_names = ", ".join([s.name for s in booked_spaces])
                space_ids = [s.id for s in booked_spaces]

                if instance.status == "confirmed":
                    other_inquiries = ServiceBooking.objects.filter(
                        Q(venue_space_id__in=space_ids) | Q(venue_spaces__id__in=space_ids)
                    ).exclude(id=instance.id).exclude(status__in=["cancelled", "completed"]).distinct()

                    notified_customers = set()
                    for b in other_inquiries:
                        b_start_date = b.event_or_move_date
                        b_end_date = getattr(b, "event_end_date", None) or b_start_date
                        b_slot = b.preferred_time_slot or getattr(b, "shifting_time", "")

                        if do_shifts_collide(
                            inst_start_date,
                            instance.preferred_time_slot,
                            b_start_date,
                            b_slot,
                            end_date1=inst_end_date,
                            end_date2=b_end_date,
                        ):
                            if b.customer and b.customer.id not in notified_customers:
                                notified_customers.add(b.customer.id)
                                InAppNotification.send_notification(
                                    recipient=b.customer,
                                    title="Venue Slot Confirmed by Primary Host",
                                    message=(
                                        f"The {instance.preferred_time_slot} shift on {inst_start_date} for "
                                        f"{space_names} has been confirmed by another client. "
                                        f"Please contact the venue manager to explore alternative shifts or dates."
                                    ),
                                    notification_type=NotificationType.LEAD,
                                    action_url="/my-visits",
                                )

                elif instance.status == "cancelled":
                    candidates = ServiceBooking.objects.filter(
                        Q(venue_space_id__in=space_ids) | Q(venue_spaces__id__in=space_ids)
                    ).exclude(id=instance.id).exclude(status__in=["cancelled", "completed"]).distinct().order_by("queue_position", "created_at")

                    notified_customers = set()
                    for next_in_line in candidates:
                        n_start_date = next_in_line.event_or_move_date
                        n_end_date = getattr(next_in_line, "event_end_date", None) or n_start_date
                        n_slot = next_in_line.preferred_time_slot or getattr(next_in_line, "shifting_time", "")

                        if do_shifts_collide(
                            inst_start_date,
                            instance.preferred_time_slot,
                            n_start_date,
                            n_slot,
                            end_date1=inst_end_date,
                            end_date2=n_end_date,
                        ):
                            if next_in_line.customer and next_in_line.customer.id not in notified_customers:
                                notified_customers.add(next_in_line.customer.id)
                                InAppNotification.send_notification(
                                    recipient=next_in_line.customer,
                                    title="Venue Slot Available - You are Now Primary Host!",
                                    message=(
                                        f"Great news! A higher-priority inquiry for {space_names} on "
                                        f"{inst_start_date} ({instance.preferred_time_slot}) was cancelled. "
                                        f"You are now the primary host in line! Contact the venue manager to finalize your booking."
                                    ),
                                    notification_type=NotificationType.LEAD,
                                    action_url="/my-visits",
                                )
                                break
        except Exception:
            pass

    # Automated Post-Service Review Prompt Loop (Gap 5)
    prev_status = getattr(instance, "_previous_status", None)
    if instance.status == "completed" and prev_status != "completed" and instance.customer:
        _safe_delay(send_sp_notification_task, "booking", instance.pk, "completed")


@receiver(post_save, sender=ServiceProviderProfile)
def profile_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_sp_notification_task, "provider", instance.pk, "created")


@receiver(pre_save, sender=ProviderServiceListing)
def service_listing_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = ProviderServiceListing.objects.filter(pk=instance.pk).values(
            "status",
            "payment_status",
            "payment_link",
            "is_plan_overridden",
            "override_price",
            "override_plan_id",
            "override_created_at",
        ).first()
        if old:
            instance._previous_status = old.get("status")
            instance._previous_payment_status = old.get("payment_status")
            instance._previous_payment_link = old.get("payment_link")
            instance._previous_is_plan_overridden = old.get("is_plan_overridden")
            instance._previous_override_price = old.get("override_price")
            instance._previous_override_plan_id = old.get("override_plan_id")
            instance._previous_override_created_at = old.get("override_created_at")
        else:
            instance._previous_status = None
            instance._previous_payment_status = None
            instance._previous_payment_link = None
            instance._previous_is_plan_overridden = None
            instance._previous_override_price = None
            instance._previous_override_plan_id = None
            instance._previous_override_created_at = None
    else:
        instance._previous_status = None
        instance._previous_payment_status = None
        instance._previous_payment_link = None
        instance._previous_is_plan_overridden = None
        instance._previous_override_price = None
        instance._previous_override_plan_id = None
        instance._previous_override_created_at = None


@receiver(post_save, sender=ProviderServiceListing)
def service_listing_post_save(sender, instance, created, **kwargs):
    if not getattr(instance, "_skip_post_save_notification", False):
        if created:
            _safe_delay(send_sp_notification_task, "listing", instance.pk, "submitted")
        else:
            prev_status = getattr(instance, "_previous_status", None)
            prev_pay_status = getattr(instance, "_previous_payment_status", None)
            prev_pay_link = getattr(instance, "_previous_payment_link", None)
            prev_is_ovr = getattr(instance, "_previous_is_plan_overridden", None)
            prev_ovr_price = getattr(instance, "_previous_override_price", None)
            prev_ovr_plan_id = getattr(instance, "_previous_override_plan_id", None)
            prev_ovr_created = getattr(instance, "_previous_override_created_at", None)

            if instance.status == ServiceListingStatus.APPROVED and prev_status != ServiceListingStatus.APPROVED:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "approved")
            elif instance.status == ServiceListingStatus.APPROVED and prev_status == ServiceListingStatus.APPROVED:
                if prev_is_ovr and not instance.is_plan_overridden:
                    _safe_delay(send_sp_notification_task, "listing", instance.pk, "override_removed")
                elif (
                    instance.is_plan_overridden != prev_is_ovr
                    or instance.override_price != prev_ovr_price
                    or instance.override_plan_id != prev_ovr_plan_id
                    or instance.override_created_at != prev_ovr_created
                ):
                    _safe_delay(send_sp_notification_task, "listing", instance.pk, "approved")
            elif instance.status == ServiceListingStatus.ACTIVE and prev_status != ServiceListingStatus.ACTIVE:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "active")
            elif instance.status == ServiceListingStatus.NEEDS_REVISION and prev_status != ServiceListingStatus.NEEDS_REVISION:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "needs_revision")
            elif instance.status == ServiceListingStatus.REJECTED and prev_status != ServiceListingStatus.REJECTED:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "rejected")
            elif instance.status == ServiceListingStatus.PENDING_APPROVAL and prev_status == ServiceListingStatus.NEEDS_REVISION:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "resubmitted")
            elif instance.status == ServiceListingStatus.PENDING_APPROVAL and prev_status == ServiceListingStatus.APPROVED:
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "reapproval_requested")
            elif (
                instance.payment_status == ListingPaymentStatus.PENDING_PAYMENT
                and getattr(instance, "payment_link", None)
                and (prev_pay_status != ListingPaymentStatus.PENDING_PAYMENT or not prev_pay_link)
            ):
                _safe_delay(send_sp_notification_task, "listing", instance.pk, "payment_pending")

    # Auto-sync provider profile category in DB to align with primary service offering
    try:
        if instance.provider_id and instance.provider_type:
            pt = str(instance.provider_type).strip()
            if pt and pt.lower() != "general":
                prof = instance.provider
                if prof and (not prof.category or prof.category.lower() == "general"):
                    prof.category = pt
                    prof.save(update_fields=["category"])
    except Exception as exc:
        logger.debug("Failed auto-syncing provider category from listing: %s", exc)


@receiver(post_delete, sender=ProviderServiceListing)
def service_listing_post_delete_category_sync(sender, instance, **kwargs):
    """When a listing is deleted, update profile category to remaining listings or 'general'."""
    try:
        if instance.provider_id:
            prof = instance.provider
            if prof:
                remaining = prof.service_listings.exclude(pk=instance.pk).exclude(status=ServiceListingStatus.REJECTED)
                remaining_cat = remaining.values_list("provider_type", flat=True).first()
                new_cat = remaining_cat or "general"
                if prof.category != new_cat:
                    prof.category = new_cat
                    prof.save(update_fields=["category"])
    except Exception as exc:
        logger.debug("Failed syncing category on listing deletion: %s", exc)


@receiver(post_save, sender=ServiceProviderReview)
def review_post_save(sender, instance, created, **kwargs):
    if instance.provider:
        instance.provider.recalculate_rating()
    if created:
        _safe_delay(send_sp_notification_task, "review", instance.pk, "created")


@receiver(post_delete, sender=ServiceProviderReview)
def review_post_delete(sender, instance, **kwargs):
    if instance.provider:
        instance.provider.recalculate_rating()


@receiver(post_save, sender=ProviderServiceListing)
def service_listing_banner_sync(sender, instance, **kwargs):
    """
    Synchronizes linked BannerCampaign status when ProviderServiceListing status changes:
    - If EXPIRED or REJECTED: pauses linked active BannerCampaign instances.
    - If ACTIVE: resumes paused BannerCampaign instances (or queues them if capacity full).
    """
    try:
        from Listings.models import PropertyRequest
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        from ContentManagement.queue_services import get_banner_capacity_status
        from LoginAccess.models import InAppNotification, NotificationType
        from Listings.views import _resolve_ad_action_url

        linked_requests = PropertyRequest.objects.filter(
            service_listing=instance,
            banner_campaign__isnull=False,
        ).select_related("banner_campaign")

        should_pause = (not instance.is_active) or (instance.status in [ServiceListingStatus.EXPIRED, ServiceListingStatus.REJECTED, ServiceListingStatus.INACTIVE])

        for req in linked_requests:
            banner = req.banner_campaign
            if not banner:
                continue

            if should_pause:
                if banner.queue_status in [BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED]:
                    banner.queue_status = BannerQueueStatus.PAUSED
                    banner.is_active = False
                    banner.save(update_fields=["queue_status", "is_active"])

                    target_user = req.user or (instance.provider.user if getattr(instance, "provider", None) else None)
                    if target_user:
                        reason = "it is inactive" if (not instance.is_active or instance.status == ServiceListingStatus.INACTIVE) else f"status is {instance.status}"
                        try:
                            InAppNotification.send_notification(
                                recipient=target_user,
                                title=f"Ad Campaign Paused: {instance.title} ⏸️",
                                message=f"Your banner ad for '{instance.title}' has been automatically paused because {reason}. It will resume once reactivated.",
                                notification_type=NotificationType.SYSTEM,
                                action_url=_resolve_ad_action_url(target_user, req.request_id),
                            )
                        except Exception:
                            pass
            elif instance.status == ServiceListingStatus.ACTIVE and instance.is_active:
                if banner.queue_status == BannerQueueStatus.PAUSED:
                    capacity = get_banner_capacity_status(city=banner.target_city, locality=banner.target_locality)
                    if not capacity.get("is_full", False):
                        banner.queue_status = BannerQueueStatus.ACTIVE
                        banner.is_active = True
                    else:
                        banner.queue_status = BannerQueueStatus.QUEUED
                        banner.is_active = True
                    banner.save(update_fields=["queue_status", "is_active"])

                    target_user = req.user or (instance.provider.user if getattr(instance, "provider", None) else None)
                    if target_user:
                        try:
                            InAppNotification.send_notification(
                                recipient=target_user,
                                title=f"Ad Campaign Resumed: {instance.title} ▶️",
                                message=f"Your banner ad for '{instance.title}' has resumed rotation on the platform.",
                                notification_type=NotificationType.SYSTEM,
                                action_url=_resolve_ad_action_url(target_user, req.request_id),
                            )
                        except Exception:
                            pass
    except Exception:
        pass


@receiver(pre_delete, sender=ProviderServiceListing)
def service_listing_banner_pre_delete_sync(sender, instance, **kwargs):
    """
    When a ProviderServiceListing is deleted:
    Pauses linked BannerCampaign instances before foreign key is set to NULL,
    preventing dead 404 links on public banners, and alerts the provider.
    """
    try:
        from Listings.models import PropertyRequest
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        from django.db.models import Q
        from LoginAccess.models import InAppNotification, NotificationType
        from Listings.views import _resolve_ad_action_url

        # Check linked requests as well as target_url containing listing_id or id
        reqs = list(PropertyRequest.objects.filter(
            service_listing=instance,
            banner_campaign__isnull=False,
        ).select_related("banner_campaign"))

        banner_ids = {r.banner_campaign_id for r in reqs if r.banner_campaign_id}

        banners_to_pause = list(BannerCampaign.objects.filter(
            Q(id__in=banner_ids)
            | Q(target_url__icontains=str(instance.listing_id))
            | Q(target_url__icontains=f"/{instance.id}")
        ).filter(queue_status__in=[BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED]))

        for banner in banners_to_pause:
            banner.queue_status = BannerQueueStatus.PAUSED
            banner.is_active = False
            banner.save(update_fields=["queue_status", "is_active"])

        # Alert the provider user
        target_user = getattr(instance, "user", None) or (getattr(instance.provider, "user", None) if getattr(instance, "provider", None) else None)
        if target_user and banners_to_pause:
            action_url = "/service-providers/advertise/"
            if reqs:
                action_url = _resolve_ad_action_url(target_user, reqs[0].request_id)
            try:
                InAppNotification.send_notification(
                    recipient=target_user,
                    title=f"Ad Campaign Paused: {instance.title or 'Service Listing'} ⏸️",
                    message=f"Your promotional banner ad for '{instance.title or instance.business_name}' has been paused because the linked service listing was deleted.",
                    notification_type=NotificationType.SYSTEM,
                    action_url=action_url,
                )
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Error in service_listing_banner_pre_delete_sync: %s", exc)

    # Also deactivate orphaned single-use custom override plans even on QuerySet/bulk deletes
    try:
        if instance.override_plan_id:
            ovr_plan = instance.override_plan
            if (
                ovr_plan
                and getattr(ovr_plan, "is_custom", False)
                and ovr_plan.target_user_id == instance.user_id
                and not ProviderServiceListing.objects.filter(override_plan_id=ovr_plan.id).exclude(pk=instance.pk).exists()
            ):
                ovr_plan.is_active = False
                ovr_plan.save(update_fields=["is_active", "updated_at"])
    except Exception as exc:
        logger.warning("Error deactivating orphaned override plan in pre_delete: %s", exc)


@receiver(post_save, sender=ServiceProviderProfile)
def service_provider_profile_banner_sync(sender, instance, created, **kwargs):
    """
    When a ServiceProviderProfile is deactivated or re-activated:
    - If is_active is False: pauses all active/queued promotional BannerCampaigns belonging to this provider's user and sends alert.
    - If is_active is True: resumes paused BannerCampaigns where the underlying request and listing are active and approved.
    """
    try:
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "is_active" not in update_fields:
            return

        if not instance.user:
            return

        from Listings.models import PropertyRequest
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        from ContentManagement.queue_services import get_banner_capacity_status
        from LoginAccess.models import InAppNotification, NotificationType
        from Listings.views import _resolve_ad_action_url

        user_requests = PropertyRequest.objects.filter(
            user=instance.user,
            status="approved",
            banner_campaign__isnull=False,
        ).select_related("banner_campaign", "service_listing")

        for req in user_requests:
            banner = req.banner_campaign
            if not banner:
                continue

            if not instance.is_active:
                if banner.queue_status in [BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED]:
                    banner.queue_status = BannerQueueStatus.PAUSED
                    banner.is_active = False
                    banner.save(update_fields=["queue_status", "is_active"])
                    try:
                        InAppNotification.send_notification(
                            recipient=instance.user,
                            title=f"Ad Campaign Paused: Profile Deactivated ⏸️",
                            message=f"Your promotional banner ad '{banner.title}' has been automatically paused because your service provider profile is inactive.",
                            notification_type=NotificationType.SYSTEM,
                            action_url=_resolve_ad_action_url(instance.user, req.request_id),
                        )
                    except Exception:
                        pass
            else:
                # Profile re-activated:
                # Do not unpause if linked service listing is still expired, rejected, or inactive
                if (
                    banner.queue_status == BannerQueueStatus.PAUSED
                    and req.service_listing
                    and (req.service_listing.status != ServiceListingStatus.ACTIVE or not req.service_listing.is_active)
                ):
                    continue

                if banner.queue_status == BannerQueueStatus.PAUSED:
                    capacity = get_banner_capacity_status(city=banner.target_city, locality=banner.target_locality)
                    if not capacity.get("is_full", False):
                        banner.queue_status = BannerQueueStatus.ACTIVE
                        banner.is_active = True
                    else:
                        banner.queue_status = BannerQueueStatus.QUEUED
                        banner.is_active = True
                    banner.save(update_fields=["queue_status", "is_active"])
                    try:
                        InAppNotification.send_notification(
                            recipient=instance.user,
                            title=f"Ad Campaign Resumed: Profile Active ▶️",
                            message=f"Your promotional banner ad '{banner.title}' has resumed rotation now that your profile is active.",
                            notification_type=NotificationType.SYSTEM,
                            action_url=_resolve_ad_action_url(instance.user, req.request_id),
                        )
                    except Exception:
                        pass
    except Exception:
        pass


@receiver(pre_save, sender=ServiceProviderKYC)
def sp_kyc_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = ServiceProviderKYC.objects.filter(pk=instance.pk).values("kyc_status").first()
        instance._previous_kyc_status = old.get("kyc_status") if old else None
    else:
        instance._previous_kyc_status = None


@receiver(post_save, sender=ServiceProviderKYC)
def sp_kyc_post_save(sender, instance, created, **kwargs):
    prev_status = getattr(instance, "_previous_kyc_status", None)
    provider = instance.provider
    user = getattr(provider, "user", None)
    if not user:
        return

    from LoginAccess.models import InAppNotification, NotificationType

    if instance.kyc_status == "approved" and prev_status != "approved":
        try:
            InAppNotification.send_notification(
                recipient=user,
                title="Service Partner Verified 🚀",
                message="Your business KYC has been verified via live registry. Your service listings and booking calendar are now active!",
                notification_type=NotificationType.APPROVAL,
                action_url="/service-provider/dashboard",
            )
        except Exception:
            pass
    elif instance.kyc_status == "rejected" and prev_status != "rejected":
        try:
            InAppNotification.send_notification(
                recipient=user,
                title="Service Partner KYC Action Required ⚠️",
                message="Your business KYC verification could not be completed. Please review your submitted documents and re-submit.",
                notification_type=NotificationType.APPROVAL,
                action_url="/service-provider/dashboard",
            )
        except Exception:
            pass
    elif prev_status == "approved" and instance.kyc_status in ("pending", "rejected"):
        try:
            InAppNotification.send_notification(
                recipient=user,
                title="Service Partner KYC Revoked ⚠️",
                message="Your business KYC approval has been revoked. Please update your business documentation to re-activate your services.",
                notification_type=NotificationType.SYSTEM,
                action_url="/service-provider/dashboard",
            )
        except Exception:
            pass






@receiver(pre_save, sender=ProviderServiceListingEditRequest)
def edit_request_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = ProviderServiceListingEditRequest.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=ProviderServiceListingEditRequest)
def edit_request_post_save(sender, instance, created, **kwargs):
    if getattr(instance, "_skip_post_save_notification", False):
        return
    if created:
        _safe_delay(send_sp_notification_task, "edit_request", instance.pk, "created")
    else:
        prev_status = getattr(instance, "_previous_status", None)
        if instance.status != prev_status:
            if instance.status == ServiceListingEditRequestStatus.APPROVED:
                _safe_delay(send_sp_notification_task, "edit_request", instance.pk, "approved")
            elif instance.status == ServiceListingEditRequestStatus.REJECTED:
                _safe_delay(send_sp_notification_task, "edit_request", instance.pk, "rejected")
            elif instance.status == ServiceListingEditRequestStatus.NEEDS_REVISION:
                _safe_delay(send_sp_notification_task, "edit_request", instance.pk, "needs_revision")
            elif instance.status == ServiceListingEditRequestStatus.CANCELLED:
                _safe_delay(send_sp_notification_task, "edit_request", instance.pk, "cancelled")
