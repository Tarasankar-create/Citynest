from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from .models import BuilderProject, BuilderLead, CoBrokingProject, BuilderProfile
from .tasks import send_builder_notification_task, _safe_delay


@receiver(pre_save, sender=BuilderProject)
def stash_previous_project_state(sender, instance, **kwargs):
    if instance.pk:
        prev = (
            BuilderProject.objects.filter(pk=instance.pk)
            .values("moderation_status", "is_active", "resubmitted_at", "expires_at", "is_plan_overridden", "availability_status")
            .first()
        )
        if prev:
            instance._previous_moderation_status = prev.get("moderation_status")
            instance._previous_is_active = prev.get("is_active")
            instance._previous_resubmitted_at = prev.get("resubmitted_at")
            instance._previous_expires_at = prev.get("expires_at")
            instance._previous_is_plan_overridden = prev.get("is_plan_overridden")
            instance._previous_availability_status = prev.get("availability_status")


@receiver(post_save, sender=BuilderProject)
def project_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_builder_notification_task, "project", instance.pk, "created")
    else:
        prev_mod = getattr(instance, "_previous_moderation_status", None)
        prev_active = getattr(instance, "_previous_is_active", None)
        prev_resub = getattr(instance, "_previous_resubmitted_at", None)
        prev_override = getattr(instance, "_previous_is_plan_overridden", None)

        if instance.moderation_status in ("approved", "rejected", "needs_revision", "flagged") and prev_mod != instance.moderation_status:
            _safe_delay(send_builder_notification_task, "project", instance.pk, instance.moderation_status)
        elif instance.moderation_status == "approved" and prev_mod == "approved" and prev_override is not None and prev_override != instance.is_plan_overridden:
            _safe_delay(send_builder_notification_task, "project", instance.pk, "approved")
        elif not prev_resub and instance.resubmitted_at:
            _safe_delay(send_builder_notification_task, "project", instance.pk, "resubmitted")

        # Independent of the moderation branch: approval and activation can happen in the same save.
        if not prev_active and instance.is_active and instance.moderation_status == "approved":
            _safe_delay(send_builder_notification_task, "project", instance.pk, "published")

        # Sync linked promotional banner campaigns with project status
        try:
            from Listings.models import AdvertisementRequest, PropertyRequest
            from ContentManagement.models import BannerCampaign, BannerQueueStatus
            from LoginAccess.models import InAppNotification, NotificationType
            is_sold_out = bool(
                instance.total_units
                and instance.total_units > 0
                and instance.available_units is not None
                and instance.available_units <= 0
            )
            should_pause = (
                (not instance.is_active)
                or (instance.moderation_status in ("rejected", "flagged"))
                or (getattr(instance, "availability_status", "available") in ("on_hold", "sold_out"))
                or is_sold_out
            )
            if should_pause:
                linked_reqs = AdvertisementRequest.objects.filter(builder_project=instance, banner_campaign__isnull=False)
                for req in linked_reqs:
                    if req.banner_campaign and req.banner_campaign.queue_status == BannerQueueStatus.ACTIVE:
                        req.banner_campaign.queue_status = BannerQueueStatus.PAUSED
                        req.banner_campaign.is_active = False
                        req.banner_campaign.save(update_fields=["queue_status", "is_active"])
                        from Listings.views import _resolve_ad_action_url
                        recipients = set()
                        if req.user:
                            recipients.add(req.user)
                        if instance.builder:
                            recipients.add(instance.builder)
                        reason = "all units are sold out" if is_sold_out else "project is inactive"
                        for target_recipient in recipients:
                            try:
                                InAppNotification.send_notification(
                                    recipient=target_recipient,
                                    title=f"Ad Campaign Paused: {instance.project_name} ⏸️",
                                    message=f"Your banner ad for '{instance.project_name}' has been automatically paused because {reason}. It will resume once inventory is updated.",
                                    notification_type=NotificationType.SYSTEM,
                                    action_url=_resolve_ad_action_url(target_recipient, req.request_id),
                                )
                            except Exception:
                                pass
            elif instance.is_active and instance.moderation_status == "approved" and not is_sold_out:
                linked_reqs = AdvertisementRequest.objects.filter(builder_project=instance, banner_campaign__isnull=False)
                for req in linked_reqs:
                    if req.banner_campaign and req.banner_campaign.queue_status == BannerQueueStatus.PAUSED and req.payment_status == "paid":
                        from ContentManagement.queue_services import get_banner_capacity_status
                        cap = get_banner_capacity_status(city=req.city, locality=req.locality)
                        req.banner_campaign.queue_status = BannerQueueStatus.ACTIVE if not cap.get("is_full", False) else BannerQueueStatus.QUEUED
                        req.banner_campaign.is_active = True
                        req.banner_campaign.save(update_fields=["queue_status", "is_active"])
                        from Listings.views import _resolve_ad_action_url
                        recipients = set()
                        if req.user:
                            recipients.add(req.user)
                        if instance.builder:
                            recipients.add(instance.builder)
                        for target_recipient in recipients:
                            try:
                                InAppNotification.send_notification(
                                    recipient=target_recipient,
                                    title=f"Ad Campaign Resumed: {instance.project_name} ▶️",
                                    message=f"Your banner ad for '{instance.project_name}' has automatically resumed rotation on the homepage hero slider.",
                                    notification_type=NotificationType.SYSTEM,
                                    action_url=_resolve_ad_action_url(target_recipient, req.request_id),
                                )
                            except Exception:
                                pass
        except Exception:
            pass

        # Synchronize linked Channel Partner project unit listings with master project state
        try:
            from Listings.models import PropertyListing
            from django.utils import timezone
            from django.db.models import Q
            now = timezone.now()

            prev_exp = getattr(instance, "_previous_expires_at", None)
            prev_avail = getattr(instance, "_previous_availability_status", None)
            # A. If project was renewed / expiry extended, cascade new expires_at to approved units
            if instance.expires_at and instance.expires_at != prev_exp and instance.moderation_status == "approved":
                PropertyListing.objects.filter(
                    builder_project=instance,
                    builder_approval_status="approved",
                    moderation_status="approved",
                ).update(expires_at=instance.expires_at)
                if instance.is_active:
                    PropertyListing.objects.filter(
                        builder_project=instance,
                        builder_approval_status="approved",
                        moderation_status="approved",
                        availability_status="available",
                    ).update(is_active=True)

            # B. If project is deactivated or unapproved, cascade deactivation to linked units
            if not instance.is_active or instance.moderation_status != "approved":
                affected_qs = PropertyListing.objects.filter(
                    builder_project=instance,
                    is_active=True,
                )
                affected_units = list(affected_qs.values("user", "listing_id", "listing_title"))
                if affected_units:
                    affected_qs.update(is_active=False)
                    proj_avail = getattr(instance, "availability_status", "available")
                    if proj_avail in ("on_hold", "sold_out"):
                        from LoginAccess.models import Admin, InAppNotification, NotificationType
                        builder_uid = getattr(instance.builder, "user_id", "") if instance.builder else ""
                        reason_label = "placed on temporary hold" if proj_avail == "on_hold" else "marked as sold out"
                        for u_info in affected_units:
                            uid = u_info.get("user")
                            if not uid or uid == builder_uid:
                                continue
                            agent_user = Admin.objects.filter(user_id=uid).first()
                            if agent_user:
                                InAppNotification.send_notification(
                                    recipient=agent_user,
                                    title=f"Unit Paused: {u_info.get('listing_title', 'Project Unit')}",
                                    message=(
                                        f"Your unit listing '{u_info.get('listing_title')}' ({u_info.get('listing_id')}) "
                                        f"was temporarily paused because parent project '{instance.project_name}' was {reason_label}."
                                    ),
                                    notification_type=NotificationType.PROPERTY,
                                    action_url=f"/builder-agent/project-units/{u_info.get('listing_id')}",
                                )
            # C. If project was reactivated, re-activate approved available units with future expiry
            elif instance.is_active and instance.moderation_status == "approved" and not prev_active:
                resumable_qs = PropertyListing.objects.filter(
                    builder_project=instance,
                    builder_approval_status="approved",
                    moderation_status="approved",
                    availability_status="available",
                    is_active=False,
                ).filter(
                    Q(expires_at__isnull=True) | Q(expires_at__gt=now)
                )
                resumed_units = list(resumable_qs.values("user", "listing_id", "listing_title"))
                if resumed_units:
                    resumable_qs.update(is_active=True)
                    if prev_avail == "on_hold":
                        from LoginAccess.models import Admin, InAppNotification, NotificationType
                        builder_uid = getattr(instance.builder, "user_id", "") if instance.builder else ""
                        for u_info in resumed_units:
                            uid = u_info.get("user")
                            if not uid or uid == builder_uid:
                                continue
                            agent_user = Admin.objects.filter(user_id=uid).first()
                            if agent_user:
                                InAppNotification.send_notification(
                                    recipient=agent_user,
                                    title=f"Unit Live Again: {u_info.get('listing_title', 'Project Unit')}",
                                    message=(
                                        f"Your unit listing '{u_info.get('listing_title')}' ({u_info.get('listing_id')}) "
                                        f"is live again because parent project '{instance.project_name}' was reactivated."
                                    ),
                                    notification_type=NotificationType.PROPERTY,
                                    action_url=f"/builder-agent/project-units/{u_info.get('listing_id')}",
                                )
        except Exception:
            pass


@receiver(post_save, sender=BuilderLead)
def lead_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_builder_notification_task, "lead", instance.pk, "created")


@receiver(pre_save, sender=CoBrokingProject)
def cobroking_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = CoBrokingProject.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=CoBrokingProject)
def cobroking_post_save(sender, instance, created, **kwargs):
    if created:
        _safe_delay(send_builder_notification_task, "cobroking", instance.pk, "submitted")
    else:
        prev_status = getattr(instance, "_previous_status", None)
        if prev_status != instance.status:
            _safe_delay(send_builder_notification_task, "cobroking", instance.pk, "status_updated")


@receiver(pre_save, sender=BuilderProfile)
def builder_profile_pre_save(sender, instance, **kwargs):
    if instance.pk:
        old = BuilderProfile.objects.filter(pk=instance.pk).values("is_verified").first()
        instance._previous_is_verified = old.get("is_verified") if old else None
    else:
        instance._previous_is_verified = None


@receiver(post_save, sender=BuilderProfile)
def builder_profile_post_save(sender, instance, created, **kwargs):
    prev_ver = getattr(instance, "_previous_is_verified", None)
    user = getattr(instance, "user", None)
    if not user:
        return

    from LoginAccess.models import InAppNotification, NotificationType

    if instance.is_verified and not prev_ver:
        try:
            InAppNotification.send_notification(
                recipient=user,
                title="Developer Profile Verified 🏢",
                message=f"Congratulations! Developer profile for '{instance.company_name}' has been verified. The verified builder badge is now displayed across all your projects.",
                notification_type=NotificationType.APPROVAL,
                action_url="/builder/dashboard",
            )
        except Exception:
            pass
    elif prev_ver and not instance.is_verified:
        try:
            InAppNotification.send_notification(
                recipient=user,
                title="Developer Badge Deactivated ⚠️",
                message=f"Developer profile verification for '{instance.company_name}' has been revoked. Projects will no longer display the verified builder badge until resolved.",
                notification_type=NotificationType.SYSTEM,
                action_url="/builder/dashboard",
            )
        except Exception:
            pass
