import logging
from celery import shared_task
from .notifications.service import dispatch_listing_notifications

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def async_dispatch_listing_notifications(self, listing_pk: int, event_types: list):
    try:
        dispatch_listing_notifications(listing_pk, event_types)
    except Exception as exc:
        logger.exception("Failed to dispatch listing notifications: %s", exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def async_dispatch_property_request_notifications(self, request_pk: int, event_type: str, extra_data: dict = None):
    try:
        from .notifications.service import dispatch_property_request_notification
        dispatch_property_request_notification(request_pk, event_type, extra_data)
    except Exception as exc:
        logger.exception("Failed to dispatch property request notification: %s", exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def async_dispatch_edit_request_notifications(self, edit_req_pk: int, event_type: str, extra_data: dict = None):
    try:
        from .notifications.service import dispatch_edit_request_notification
        dispatch_edit_request_notification(edit_req_pk, event_type, extra_data)
    except Exception as exc:
        logger.exception("Failed to dispatch edit request notification: %s", exc)
        raise self.retry(exc=exc)


@shared_task
def evaluate_popular_properties_task(threshold: int = 50):
    """Periodic Celery task to evaluate engagement and update popular property badges."""
    from .management.commands.evaluate_popular_properties import evaluate_popular_properties
    try:
        return evaluate_popular_properties(threshold=threshold, dry_run=False)
    except Exception as exc:
        logger.exception("Failed to evaluate popular properties: %s", exc)
        return {"error": str(exc)}


@shared_task
def check_expiring_listings_and_notify_task():
    """
    Daily scheduled task to:
    1. Read dynamic alert schedule from ListingLifecycleConfig (e.g. [7, 3, 1] days).
    2. Deactivate listings where expires_at <= now and notify owners.
    3. Send renewal reminders for listings expiring in N days.
    4. Warn users whose subscription slot window closes in slot_expiry_alert_days.
    """
    from datetime import timedelta
    from django.utils import timezone
    from Listings.models import PropertyListing, ListingLifecycleConfig
    from LoginAccess.models import InAppNotification, NotificationType, Admin
    from LoginAccess.notifications.fcm import send_fcm_notification

    now = timezone.now()
    config = ListingLifecycleConfig.get_config()
    stats = {
        "expired_deactivated": 0,
        "renewal_reminders_sent": 0,
        "slot_warnings_sent": 0,
    }

    # 1. Deactivate expired listings (and notify on_hold listings once upon expiry)
    from django.db.models import Q
    expired_listings = PropertyListing.objects.filter(
        Q(is_active=True) | Q(availability_status="on_hold"),
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for listing in expired_listings:
        was_active = listing.is_active
        if was_active:
            listing.is_active = False
            listing.save(update_fields=["is_active", "updated_at"])
            stats["expired_deactivated"] += 1

        owner = Admin.objects.filter(user_id=listing.user).first()
        if owner:
            title = "Listing Expired"
            message = f"Your listing '{listing.listing_title}' has expired. Click here to renew and restore public visibility."
            action_url = f"/owner/properties/{listing.listing_id}/renew"
            if not was_active and InAppNotification.objects.filter(
                recipient=owner,
                action_url=action_url,
                title=title,
                created_at__gte=listing.expires_at,
            ).exists():
                continue
            InAppNotification.send_notification(
                recipient=owner,
                title=title,
                message=message,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
            )
            send_fcm_notification(getattr(owner, "fcm_token", None), title, message, {"type": "listing_expired", "url": action_url}, user=owner)

    # 1.B Deactivate expired builder projects (and notify on_hold projects once upon expiry)
    from Builder.models import BuilderProject
    expired_projects = BuilderProject.objects.filter(
        Q(is_active=True) | Q(availability_status="on_hold"),
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for project in expired_projects:
        was_active = project.is_active
        if was_active:
            project.is_active = False
            project.save(update_fields=["is_active", "updated_at"])
            stats["expired_projects_deactivated"] = stats.get("expired_projects_deactivated", 0) + 1

        builder = project.builder
        if builder:
            is_ba = getattr(builder, "role", "") in ("BUILDER_AGENT", "AGENT")
            base_url = "/builder-agent/projects" if is_ba else "/builder/projects"
            title = "Project Expired"
            message = f"Your project '{project.project_name}' has expired. Click here to renew and restore public visibility."
            action_url = f"{base_url}/{project.project_id}/renew"
            if not was_active and InAppNotification.objects.filter(
                recipient=builder,
                action_url=action_url,
                title=title,
                created_at__gte=project.expires_at,
            ).exists():
                continue
            InAppNotification.send_notification(
                recipient=builder,
                title=title,
                message=message,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
            )
            send_fcm_notification(getattr(builder, "fcm_token", None), title, message, {"type": "project_expired", "url": action_url}, user=builder)

    # 1.C Lapse un-paid approved PropertyRequests whose approval window expired
    from Listings.models import PropertyRequest, PropertyRequestStatus
    approval_cutoff = now - timedelta(days=config.approval_validity_days)
    lapsed_requests = PropertyRequest.objects.filter(
        status=PropertyRequestStatus.APPROVED,
        payment_status="pending",
        approved_at__isnull=False,
        approved_at__lt=approval_cutoff,
    )
    for req in lapsed_requests:
        req.status = PropertyRequestStatus.NEEDS_REVISION
        req.locked_for_edit = False
        req.admin_note = f"{req.admin_note}\n[Approval Lapsed]: Unpaid within {config.approval_validity_days} days. Please update and resubmit.".strip()
        req.save(update_fields=["status", "locked_for_edit", "admin_note", "updated_at"])
        stats["property_requests_approval_lapsed"] = stats.get("property_requests_approval_lapsed", 0) + 1
        if req.user:
            from Listings.views import _resolve_ad_action_url
            InAppNotification.send_notification(
                recipient=req.user,
                title="Advertisement Approval Lapsed",
                message=f"Your approval for advertisement #{req.request_id} has lapsed because payment was not completed within {config.approval_validity_days} days. You may edit and resubmit.",
                notification_type=NotificationType.SYSTEM,
                action_url=_resolve_ad_action_url(req.user, req.request_id, "edit"),
            )

    # 1.D Deactivate expired service listings (both active and paused)
    from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
    expired_services = ProviderServiceListing.objects.filter(
        status__in=[ServiceListingStatus.ACTIVE, ServiceListingStatus.INACTIVE],
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for s_listing in expired_services:
        s_listing.is_active = False
        s_listing.status = ServiceListingStatus.EXPIRED
        s_listing.save(update_fields=["is_active", "status", "updated_at"])
        stats["expired_service_listings_deactivated"] = stats.get("expired_service_listings_deactivated", 0) + 1

        provider_user = s_listing.user
        if provider_user:
            title = "Service Listing Expired"
            message = f"Your service listing '{s_listing.title or s_listing.business_name}' has expired. Click here to renew and restore public visibility."
            action_url = f"/services/dashboard/listings/{s_listing.listing_id}/renew"
            InAppNotification.send_notification(
                recipient=provider_user,
                title=title,
                message=message,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
            )
            send_fcm_notification(getattr(provider_user, "fcm_token", None), title, message, {"type": "service_listing_expired", "url": action_url}, user=provider_user)

    # 1.E Lapse un-paid approved ProviderServiceListings whose approval window expired (respecting approval_valid_until)
    from django.db.models import Q
    service_approval_cutoff = now - timedelta(days=config.approval_validity_days)
    lapsed_services = ProviderServiceListing.objects.filter(
        status=ServiceListingStatus.APPROVED,
        is_active=False,
        requires_payment=True,
    ).filter(
        Q(approval_valid_until__isnull=False, approval_valid_until__lt=now)
        | Q(approval_valid_until__isnull=True, approved_at__isnull=False, approved_at__lt=service_approval_cutoff)
    )
    for s_listing in lapsed_services:
        s_listing.status = ServiceListingStatus.NEEDS_REVISION
        s_listing.admin_feedback = f"Approval validity ({config.approval_validity_days} days) has expired without plan activation. Please review your details and resubmit."
        s_listing.revision_requested_at = now
        s_listing.save(update_fields=["status", "admin_feedback", "revision_requested_at", "updated_at"])
        stats["service_listings_approval_lapsed"] = stats.get("service_listings_approval_lapsed", 0) + 1
        if s_listing.user:
            title = "Listing Approval Lapsed"
            message = f"Your approval for venue listing '{s_listing.title or s_listing.business_name}' has lapsed because plan activation was not completed within {config.approval_validity_days} days. You may edit and resubmit."
            action_url = f"/services/dashboard/listings/{s_listing.listing_id}/resubmit"
            InAppNotification.send_notification(
                recipient=s_listing.user,
                title=title,
                message=message,
                notification_type=NotificationType.SYSTEM,
                action_url=action_url,
            )
            send_fcm_notification(getattr(s_listing.user, "fcm_token", None), title, message, {"type": "service_approval_lapsed", "url": action_url}, user=s_listing.user)

    # 1.F Notify un-paid approved PropertyListing records whose approval window expired
    prop_approval_cutoff = now - timedelta(days=config.approval_validity_days)
    lapsed_properties = PropertyListing.objects.filter(
        moderation_status="approved",
        is_active=False,
        requires_payment=True,
        payment_status="pending",
        approved_at__isnull=False,
        approved_at__lt=prop_approval_cutoff,
    )
    for prop in lapsed_properties:
        ref_time = prop.approved_at
        if prop.request_verified_tag and prop.verification_status == "verified":
            from Listings.models import PropertyVerificationChecklist
            chk = PropertyVerificationChecklist.objects.filter(listing=prop, otp_verified=True).first()
            if chk and chk.verified_at:
                ref_time = max(ref_time, chk.verified_at)
        if ref_time and now <= ref_time + timedelta(days=config.approval_validity_days):
            continue

        stats["property_listings_approval_lapsed"] = stats.get("property_listings_approval_lapsed", 0) + 1
        owner = Admin.objects.filter(user_id=prop.user).first()
        if owner:
            is_ba = getattr(owner, "role", "") in ("BUILDER_AGENT", "AGENT")
            base_url = "/builder-agent/properties" if is_ba else "/owner/properties"
            action_url = f"{base_url}/{prop.listing_id}/payment-page"
            title = "Listing Approval Window Expired"
            message = f"The {config.approval_validity_days}-day payment window for your approved listing '{prop.listing_title}' has expired. Click here to extend approval and complete your publication."
            InAppNotification.send_notification(
                recipient=owner,
                title=title,
                message=message,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
            )
            send_fcm_notification(getattr(owner, "fcm_token", None), title, message, {"type": "approval_expired", "url": action_url}, user=owner)

    # 1.G Notify un-paid approved BuilderProject records whose approval window expired
    from Builder.models import BuilderProject
    proj_approval_cutoff = now - timedelta(days=config.approval_validity_days)
    lapsed_projects = BuilderProject.objects.filter(
        moderation_status="approved",
        is_active=False,
        requires_payment=True,
        payment_status="pending",
        approved_at__isnull=False,
        approved_at__lt=proj_approval_cutoff,
    )
    for b_proj in lapsed_projects:
        stats["builder_projects_approval_lapsed"] = stats.get("builder_projects_approval_lapsed", 0) + 1
        builder = b_proj.builder
        if builder:
            is_ba = getattr(builder, "role", "") == "BUILDER_AGENT"
            base_url = "/builder-agent/projects" if is_ba else "/builder/projects"
            action_url = f"{base_url}/{b_proj.project_id}/payment"
            title = "Project Approval Window Expired"
            message = f"The {config.approval_validity_days}-day payment window for your approved project '{b_proj.project_name}' has expired. Click here to extend approval and complete your publication."
            if not InAppNotification.objects.filter(recipient=builder, action_url=action_url, title=title, created_at__date=now.date()).exists():
                InAppNotification.send_notification(
                    recipient=builder,
                    title=title,
                    message=message,
                    notification_type=NotificationType.PROPERTY,
                    action_url=action_url,
                )
                send_fcm_notification(getattr(builder, "fcm_token", None), title, message, {"type": "approval_expired", "url": action_url}, user=builder)

    # 2. Multi-Stage Renewal Alerts (Dynamic intervals from Admin config)
    reminder_days = config.renewal_reminder_days or [7, 3, 1]
    for days in sorted(reminder_days, reverse=True):
        window_start = now + timedelta(days=days - 1, hours=12)
        window_end = now + timedelta(days=days, hours=12)
        expiring = PropertyListing.objects.filter(
            Q(is_active=True) | Q(availability_status="on_hold"),
            expires_at__range=(window_start, window_end),
        ).exclude(availability_status__in=["sold", "rented"])
        for listing in expiring:
            owner = Admin.objects.filter(user_id=listing.user).first()
            if owner:
                title = f"Listing Expiring in {days} Days" if days > 1 else "Listing Expires Tomorrow"
                message = f"Your listing '{listing.listing_title}' will expire in {days} day{'s' if days > 1 else ''}. Renew now to keep your property featured without interruption."
                action_url = f"/owner/properties/{listing.listing_id}/renew"
                # Deduplicate: Avoid sending multiple reminders on the same day if task runs repeatedly (2.E)
                already_notified = InAppNotification.objects.filter(
                    recipient=owner,
                    action_url=action_url,
                    created_at__date=now.date(),
                ).exists()
                if already_notified:
                    continue

                InAppNotification.send_notification(
                    recipient=owner,
                    title=title,
                    message=message,
                    notification_type=NotificationType.PROPERTY,
                    action_url=action_url,
                )
                send_fcm_notification(getattr(owner, "fcm_token", None), title, message, {"type": "listing_renewal_alert", "url": action_url}, user=owner)
                stats["renewal_reminders_sent"] += 1

        # 2.B Multi-Stage Renewal Alerts for Builder Projects (including temporarily held projects)
        expiring_projects = BuilderProject.objects.filter(
            Q(is_active=True) | Q(availability_status="on_hold"),
            moderation_status="approved",
            expires_at__range=(window_start, window_end),
        ).exclude(Q(availability_status="sold_out") | Q(project_status="Completed"))
        for project in expiring_projects:
            builder = project.builder
            if builder:
                is_ba = getattr(builder, "role", "") == "BUILDER_AGENT"
                base_url = "/builder-agent/projects" if is_ba else "/builder/projects"
                title = f"Project Expiring in {days} Days" if days > 1 else "Project Expires Tomorrow"
                message = f"Your project '{project.project_name}' will expire in {days} day{'s' if days > 1 else ''}. Renew now to keep your project featured without interruption."
                action_url = f"{base_url}/{project.project_id}/renew"

                already_notified = InAppNotification.objects.filter(
                    recipient=builder,
                    action_url=action_url,
                    created_at__date=now.date(),
                ).exists()
                if already_notified:
                    continue

                InAppNotification.send_notification(
                    recipient=builder,
                    title=title,
                    message=message,
                    notification_type=NotificationType.PROPERTY,
                    action_url=action_url,
                )
                send_fcm_notification(getattr(builder, "fcm_token", None), title, message, {"type": "project_renewal_alert", "url": action_url}, user=builder)
                stats["project_renewal_reminders_sent"] = stats.get("project_renewal_reminders_sent", 0) + 1

        # 2.C Multi-Stage Renewal Alerts for Service Listings (both active and paused)
        expiring_services = ProviderServiceListing.objects.filter(
            status__in=[ServiceListingStatus.ACTIVE, ServiceListingStatus.INACTIVE],
            expires_at__range=(window_start, window_end),
        )
        for s_listing in expiring_services:
            provider_user = s_listing.user
            if provider_user:
                title = f"Service Listing Expiring in {days} Days" if days > 1 else "Service Listing Expires Tomorrow"
                message = f"Your service listing '{s_listing.title or s_listing.business_name}' will expire in {days} day{'s' if days > 1 else ''}. Renew now to keep your listing active without interruption."
                action_url = f"/services/dashboard/listings/{s_listing.listing_id}/renew"

                already_notified = InAppNotification.objects.filter(
                    recipient=provider_user,
                    action_url=action_url,
                    created_at__date=now.date(),
                ).exists()
                if already_notified:
                    continue

                InAppNotification.send_notification(
                    recipient=provider_user,
                    title=title,
                    message=message,
                    notification_type=NotificationType.PROPERTY,
                    action_url=action_url,
                )
                send_fcm_notification(getattr(provider_user, "fcm_token", None), title, message, {"type": "service_listing_renewal_alert", "url": action_url}, user=provider_user)
                stats["service_renewal_reminders_sent"] = stats.get("service_renewal_reminders_sent", 0) + 1

    # 3. Warn users with unused subscription credits (Approach 2 slot window alert)
    try:
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        slot_alert_days = config.slot_expiry_alert_days or 7
        sub_start = now + timedelta(days=slot_alert_days - 1, hours=12)
        sub_end = now + timedelta(days=slot_alert_days, hours=12)
        expiring_subs = UserSubscription.objects.filter(
            status=SubscriptionStatus.ACTIVE,
            expires_at__range=(sub_start, sub_end),
            plan__max_listings__gt=1,
        )
        for sub in expiring_subs:
            role_str = str(getattr(sub.user, "role", "")).upper()
            unused_slots = 0
            title = "Unused Listing Credits Expiring Soon"
            message = ""
            action_url = "/owner/properties/new"

            if role_str in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
                from Subscriptions.services import get_service_provider_remaining_slots
                slot_info = get_service_provider_remaining_slots(sub.user)
                unused_slots = slot_info.get("slots_remaining", 0)
                if unused_slots > 0:
                    title = "Unused Service Listing Credits Expiring Soon"
                    message = f"You have {unused_slots} unused service slot{'s' if unused_slots > 1 else ''} in your plan that will expire in {slot_alert_days} days. Submit your service listing or promotional ad before the window closes!"
                    action_url = "/service-providers/advertise/"
            elif role_str in ("BUILDER_AGENT", "AGENT"):
                from Subscriptions.services import get_builder_remaining_project_slots
                slot_info = get_builder_remaining_project_slots(sub.user)
                unused_slots = slot_info.get("slots_remaining", 0)
                if unused_slots > 0:
                    title = "Unused Listing Credits Expiring Soon"
                    message = f"You have {unused_slots} unused commercial slot{'s' if unused_slots > 1 else ''} in your plan that will expire in {slot_alert_days} days. Submit your property or master project before the window closes!"
                    action_url = "/builder-agent/properties/new"
            elif role_str == "BUILDER":
                from Subscriptions.services import get_builder_remaining_project_slots
                slot_info = get_builder_remaining_project_slots(sub.user)
                unused_slots = slot_info.get("slots_remaining", 0)
                if unused_slots > 0:
                    title = "Unused Project Credits Expiring Soon"
                    message = f"You have {unused_slots} unused project slot{'s' if unused_slots > 1 else ''} in your plan that will expire in {slot_alert_days} days. Submit your project before the window closes!"
                    action_url = "/builder/projects/new"
            else:
                from Subscriptions.services import get_user_remaining_listing_slots
                slot_info = get_user_remaining_listing_slots(sub.user)
                unused_slots = slot_info.get("slots_remaining", 0)
                if unused_slots > 0:
                    title = "Unused Listing Credits Expiring Soon"
                    message = f"You have {unused_slots} unused property listing credit{'s' if unused_slots > 1 else ''} in your plan that will expire in {slot_alert_days} days. Submit your property before the window closes!"
                    action_url = "/owner/properties/new"

            if unused_slots > 0:
                if not InAppNotification.objects.filter(recipient=sub.user, action_url=action_url, title=title, created_at__date=now.date()).exists():
                    InAppNotification.send_notification(
                        recipient=sub.user,
                        title=title,
                        message=message,
                        notification_type=NotificationType.SUBSCRIPTION,
                        action_url=action_url,
                    )
                    stats["slot_warnings_sent"] += 1
    except Exception as sub_err:
        logger.warning("Slot expiry warning check failed: %s", sub_err)

    # 4. Alert owners of stale approved listings nearing or past approval validity (2.D)
    try:
        from django.db.models import Q
        approval_validity = getattr(config, "approval_validity_days", 14) or 14
        stale_threshold = now - timedelta(days=approval_validity)
        stale_approved = PropertyListing.objects.filter(
            moderation_status="approved",
            requires_payment=True,
            is_active=False,
            approved_at__isnull=False,
            approved_at__lte=stale_threshold,
        ).exclude(Q(request_verified_tag=True) & ~Q(verification_status="verified"))
        for listing in stale_approved:
            owner = Admin.objects.filter(user_id=listing.user).first()
            if owner:
                action_url = f"/owner/properties/{listing.listing_id}"
                stale_title = "Listing Approval Expired"
                if not InAppNotification.objects.filter(recipient=owner, action_url=action_url, title=stale_title, created_at__date=now.date()).exists():
                    InAppNotification.send_notification(
                        recipient=owner,
                        title=stale_title,
                        message=f"The {approval_validity}-day plan selection window for your approved listing '{listing.listing_title}' has expired. Please contact admin or request re-approval.",
                        notification_type=NotificationType.PROPERTY,
                        action_url=action_url,
                    )

        # 4.B Alert builders of stale approved projects past approval validity window
        from Builder.models import BuilderProject
        stale_projects = BuilderProject.objects.filter(
            moderation_status="approved",
            requires_payment=True,
            is_active=False,
            approved_at__isnull=False,
            approved_at__lte=stale_threshold,
        )
        for proj in stale_projects:
            builder = proj.builder
            if builder:
                prefix = "builder-agent" if getattr(builder, "role", "") == "BUILDER_AGENT" else "builder"
                action_url = f"/{prefix}/projects/{proj.project_id}/payment"
                stale_title = "Project Approval Expired"
                if not InAppNotification.objects.filter(recipient=builder, action_url=action_url, title=stale_title, created_at__date=now.date()).exists():
                    InAppNotification.send_notification(
                        recipient=builder,
                        title=stale_title,
                        message=f"The {approval_validity}-day plan selection window for your approved project '{proj.project_name}' has expired. Please extend approval validity or contact admin.",
                        notification_type=NotificationType.PROPERTY,
                        action_url=action_url,
                    )

        # 4.C Alert owners of paid verified tag listings who haven't booked an inspection slot after 2+ days
        unbooked_verif_threshold = now - timedelta(days=2)
        unbooked_verif_listings = PropertyListing.objects.filter(
            moderation_status="approved",
            is_active=False,
            request_verified_tag=True,
            verification_fee_paid=True,
            slot_booking_datetime__isnull=True,
            updated_at__lte=unbooked_verif_threshold,
        )
        for listing in unbooked_verif_listings:
            owner = Admin.objects.filter(user_id=listing.user).first()
            if owner:
                action_url = f"/owner/properties/{listing.listing_id}/book-inspection-slot"
                unbooked_title = "Action Required: Book Your Inspection Slot"
                if not InAppNotification.objects.filter(recipient=owner, action_url=action_url, title=unbooked_title, created_at__date=now.date()).exists():
                    InAppNotification.send_notification(
                        recipient=owner,
                        title=unbooked_title,
                        message=f"You have paid the verified badge fee for '{listing.listing_title}'. Please schedule your on-site physical inspection slot so our field agent can verify and publish your listing.",
                        notification_type=NotificationType.PROPERTY,
                        action_url=action_url,
                    )
    except Exception as stale_err:
        logger.warning("Stale approval alert check failed: %s", stale_err)

    return stats


@shared_task
def daily_sync_banner_campaigns_task():
    """
    Daily scheduled task to:
    1. Expire outdated active banner campaigns.
    2. Auto-promote queued campaigns whose start_date has arrived into available slots.
    3. Alert platform admins if slots are available and waitlisted requests exist.
    """
    try:
        from ContentManagement.models import BannerPlacement
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        for placement in [
            BannerPlacement.HOMEPAGE_HERO,
            BannerPlacement.SEARCH_SIDEBAR,
            BannerPlacement.NEWS_TOP,
            BannerPlacement.FEATURED_SECTION,
        ]:
            sync_and_promote_banner_queue(placement=placement)
        return {"success": True}
    except Exception as exc:
        logger.exception("daily_sync_banner_campaigns_task failed: %s", exc)
        return {"error": str(exc)}


def _run_listing_availability_check_sweep(
    interval_days: int,
    hold_grace_days: int,
    target_roles: tuple,
    max_unanswered_checks: int = 1,
):
    """
    Shared sweep that checks active, available PropertyListings for `target_roles`,
    dispatches interactive Yes/No availability check-ins, and places ignored listings
    on Temporary Hold (`availability_status="on_hold"`, `is_active=False`).
    """
    from datetime import timedelta
    from django.conf import settings
    from django.db.models import Q
    from django.utils import timezone
    from Listings.models import PropertyListing, PropertyAvailabilityStatus
    from Listings.utils import build_availability_email_action_url, resolve_listing_portal_url
    from LoginAccess.models import InAppNotification, NotificationType, Admin, UserNotificationPreference
    from LoginAccess.notifications.service import send_notification_email

    now = timezone.now()
    interval_cutoff = now - timedelta(days=interval_days)
    hold_cutoff = now - timedelta(days=hold_grace_days)
    stats = {
        "checked": 0,
        "notifications_sent": 0,
        "temporary_holds": 0,
        "skipped_no_owner": 0,
        "skipped_role": 0,
        "skipped_same_day": 0,
    }

    due_for_checkin = Q(unanswered_availability_checks__lt=max_unanswered_checks) & (
        Q(last_availability_check_at__lte=interval_cutoff)
        | Q(last_availability_check_at__isnull=True, approved_at__isnull=False, approved_at__lte=interval_cutoff)
        | Q(last_availability_check_at__isnull=True, approved_at__isnull=True, created_at__lte=interval_cutoff)
    )
    due_for_hold = Q(
        unanswered_availability_checks__gte=max_unanswered_checks,
        last_availability_check_at__isnull=False,
        last_availability_check_at__lte=hold_cutoff,
    )

    due_listings = (
        PropertyListing.objects.filter(
            is_active=True,
            moderation_status="approved",
            availability_status=PropertyAvailabilityStatus.AVAILABLE,
        )
        .exclude(expires_at__isnull=False, expires_at__lte=now)
        .filter(due_for_checkin | due_for_hold)
    )

    allowed_roles = {r.upper() for r in target_roles} if target_roles else None
    frontend_base = getattr(settings, "FRONTEND_URL", "").rstrip("/")
    site_base = getattr(settings, "SITE_URL", "").rstrip("/")

    def _can_send_email(user_obj) -> bool:
        if not getattr(user_obj, "email", None) or not getattr(user_obj, "email_notifications", True):
            return False
        try:
            prefs = getattr(user_obj, "notification_preferences", None)
            if not prefs:
                prefs = UserNotificationPreference.objects.filter(user=user_obj).first()
            if prefs and not prefs.allows("email", NotificationType.PROPERTY):
                return False
        except Exception:
            pass
        return True

    def _build_email_actions(listing_obj, owner_obj, yes_label: str, no_label: str, endpoint_prefix: str):
        return [
            {
                "label": yes_label,
                "url": build_availability_email_action_url(
                    listing_obj.listing_id, owner_obj.user_id, "yes", base_url=site_base, endpoint_prefix=endpoint_prefix
                ),
                "color": "#dc2626",
            },
            {
                "label": no_label,
                "url": build_availability_email_action_url(
                    listing_obj.listing_id, owner_obj.user_id, "no", base_url=site_base, endpoint_prefix=endpoint_prefix
                ),
                "color": "#16a34a",
            },
        ]

    for listing in due_listings:
        stats["checked"] += 1
        owner = Admin.objects.filter(user_id=listing.user).first()
        if not owner:
            stats["skipped_no_owner"] += 1
            continue

        role = str(getattr(owner, "role", "") or "").upper()
        if allowed_roles is not None and role not in allowed_roles:
            stats["skipped_role"] += 1
            continue

        # Avoid sending on the same day as a renewal/expiry alert or another availability check/hold notice
        if InAppNotification.objects.filter(
            recipient=owner,
            created_at__date=now.date(),
        ).filter(
            Q(action_url__endswith=f"/{listing.listing_id}/renew")
            | Q(
                metadata__kind__in=["listing_availability_check", "listing_availability_hold"],
                metadata__listing_id=listing.listing_id,
            )
        ).exists():
            stats["skipped_same_day"] += 1
            continue

        is_sale = str(listing.listing_type).strip().lower() in ("sale", "buy", "resale")
        target_status = PropertyAvailabilityStatus.SOLD if is_sale else PropertyAvailabilityStatus.RENTED
        action_word = "sold" if is_sale else "rented"

        is_ba = role in ("BUILDER_AGENT", "AGENT")
        endpoint_prefix = "builder-agent" if is_ba else "listings"
        response_endpoint = f"/api/{endpoint_prefix}/properties/{listing.listing_id}/availability-check-respond/"
        action_url = resolve_listing_portal_url(listing, role)
        full_action_url = f"{frontend_base}{action_url}" if frontend_base else action_url

        # Escalation: place on Temporary Hold if owner/agent ignored the check-in prompt past the grace window
        if (listing.unanswered_availability_checks or 0) >= max_unanswered_checks:
            listing.is_active = False
            listing.availability_status = PropertyAvailabilityStatus.ON_HOLD
            listing.availability_hold_at = now
            listing.last_availability_check_at = now
            listing.save(update_fields=[
                "is_active",
                "availability_status",
                "availability_hold_at",
                "last_availability_check_at",
                "updated_at",
            ])

            hold_title = f"Listing on Temporary Hold: '{listing.listing_title}'"
            hold_msg = (
                f"Your property '{listing.listing_title}' ({listing.listing_id}) has been placed on temporary hold "
                f"because our availability check-in was not answered within {hold_grace_days} days. "
                f"Respond below to remove the hold if it is still available, or mark it as {action_word}."
            )
            hold_metadata = {
                "kind": "listing_availability_hold",
                "listing_id": listing.listing_id,
                "target_status": target_status,
                "response_endpoint": response_endpoint,
                "options": [
                    {
                        "key": "yes",
                        "label": f"Yes, Mark as {action_word.title()}",
                        "action": f"mark_{target_status}",
                        "style": "primary",
                    },
                    {
                        "key": "no",
                        "label": "No, Still Available (Remove Hold)",
                        "action": "keep_available",
                        "style": "secondary",
                    },
                ],
            }
            InAppNotification.send_notification(
                recipient=owner,
                title=hold_title,
                message=hold_msg,
                notification_type=NotificationType.PROPERTY,
                action_url=action_url,
                send_push=True,
                metadata=hold_metadata,
            )
            if _can_send_email(owner):
                try:
                    send_notification_email(
                        recipient_email=owner.email,
                        subject=hold_title,
                        title=hold_title,
                        message=hold_msg,
                        action_url=full_action_url,
                        action_text="Respond to Unhold or Update Listing",
                        extra_actions=_build_email_actions(
                            listing,
                            owner,
                            yes_label=f"Yes, Mark as {action_word.title()}",
                            no_label="No, Still Available (Remove Hold)",
                            endpoint_prefix=endpoint_prefix,
                        ),
                    )
                except Exception as email_err:
                    logger.warning("Temporary hold email failed for %s: %s", listing.listing_id, email_err)
            stats["temporary_holds"] += 1
            continue

        title = f"Is '{listing.listing_title}' {action_word}?"
        message = (
            f"Your property '{listing.listing_title}' ({listing.listing_id}) is still marked as available. "
            f"Has it been {action_word}? Please confirm within {hold_grace_days} days, otherwise the listing will be placed on temporary hold."
        )
        metadata = {
            "kind": "listing_availability_check",
            "listing_id": listing.listing_id,
            "target_status": target_status,
            "response_endpoint": response_endpoint,
            "options": [
                {
                    "key": "yes",
                    "label": f"Yes, Mark as {action_word.title()}",
                    "action": f"mark_{target_status}",
                    "style": "primary",
                },
                {
                    "key": "no",
                    "label": "No, Still Available",
                    "action": "keep_available",
                    "style": "secondary",
                },
            ],
        }

        notif = InAppNotification.send_notification(
            recipient=owner,
            title=title,
            message=message,
            notification_type=NotificationType.PROPERTY,
            action_url=action_url,
            send_push=True,
            metadata=metadata,
        )
        email_sent = False
        if _can_send_email(owner):
            try:
                email_sent = send_notification_email(
                    recipient_email=owner.email,
                    subject=title,
                    title=title,
                    message=message,
                    action_url=full_action_url,
                    action_text="Confirm Property Status",
                    extra_actions=_build_email_actions(
                        listing,
                        owner,
                        yes_label=f"Yes, Mark as {action_word.title()}",
                        no_label="No, Still Available",
                        endpoint_prefix=endpoint_prefix,
                    ),
                )
            except Exception as email_err:
                logger.warning("Availability check email failed for %s: %s", listing.listing_id, email_err)

        # Always advance check tracking even if in-app preferences suppressed `notif`,
        # so muted notification settings cannot indefinitely bypass the Temporary Hold cycle.
        listing.last_availability_check_at = now
        listing.unanswered_availability_checks = (listing.unanswered_availability_checks or 0) + 1
        listing.save(update_fields=["last_availability_check_at", "unanswered_availability_checks", "updated_at"])
        if notif or email_sent:
            stats["notifications_sent"] += 1

    return stats


@shared_task
def check_owner_listing_availability_task(
    interval_days: int = None,
    hold_grace_days: int = None,
    target_roles: tuple = ("OWNER",),
    max_unanswered_checks: int = 1,
):
    """Daily scheduled task for OWNER PropertyListings availability check-ins and Temporary Hold."""
    from Listings.models import ListingLifecycleConfig

    config = ListingLifecycleConfig.get_config()
    if interval_days is None:
        interval_days = getattr(config, "availability_check_interval_days", 15) or 15
    if hold_grace_days is None:
        hold_grace_days = getattr(config, "availability_hold_grace_days", 3) or 3

    return _run_listing_availability_check_sweep(
        interval_days=interval_days,
        hold_grace_days=hold_grace_days,
        target_roles=target_roles,
        max_unanswered_checks=max_unanswered_checks,
    )


@shared_task
def check_builder_agent_listing_availability_task(
    interval_days: int = None,
    hold_grace_days: int = None,
    target_roles: tuple = ("BUILDER_AGENT", "AGENT"),
    max_unanswered_checks: int = 1,
):
    """Daily scheduled task for BUILDER_AGENT / AGENT PropertyListings availability check-ins and Temporary Hold."""
    from Listings.models import ListingLifecycleConfig

    config = ListingLifecycleConfig.get_config()
    if interval_days is None:
        interval_days = getattr(config, "builder_agent_availability_check_interval_days", 15) or 15
    if hold_grace_days is None:
        hold_grace_days = getattr(config, "builder_agent_availability_hold_grace_days", 3) or 3

    return _run_listing_availability_check_sweep(
        interval_days=interval_days,
        hold_grace_days=hold_grace_days,
        target_roles=target_roles,
        max_unanswered_checks=max_unanswered_checks,
    )



