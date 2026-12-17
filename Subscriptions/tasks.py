import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_subscription_notifications_task(self, subscription_pk: int, notification_types: list):
    from .notifications.service import dispatch_subscription_notifications
    try:
        dispatch_subscription_notifications(subscription_pk, notification_types)
    except Exception as exc:
        logger.exception("send_subscription_notifications_task failed for pk=%s: %s", subscription_pk, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_plan_catalog_notification_task(self, plan_pk: int, event_type: str = "plan_updated"):
    from .notifications.service import dispatch_plan_catalog_notifications
    try:
        dispatch_plan_catalog_notifications(plan_pk, event_type)
    except Exception as exc:
        logger.exception("send_plan_catalog_notification_task failed for plan_pk=%s: %s", plan_pk, exc)
        raise self.retry(exc=exc)


@shared_task
def sweep_subscription_expiries_and_reminders_task():
    """
    Periodic background task:
    1. Finds all active subscriptions where expires_at <= now, updates status to EXPIRED,
       and triggers post_save (which fires subscription_expired notifications).
    2. Finds active subscriptions expiring in 1 to 3 days, and dispatches subscription_expiring reminders.
    3. Auto-deactivates property listings where expires_at <= now.
    """
    from datetime import timedelta
    from django.utils import timezone
    from .models import UserSubscription, SubscriptionStatus
    from .notifications.service import dispatch_subscription_notifications
    from Listings.models import PropertyListing

    now = timezone.now()
    summary = {"expired_count": 0, "reminders_sent": 0, "listings_deactivated": 0}

    # 1. Transition past-due subscriptions to EXPIRED
    past_due = UserSubscription.objects.filter(
        status=SubscriptionStatus.ACTIVE,
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    for sub in past_due:
        sub.status = SubscriptionStatus.EXPIRED
        sub.save(update_fields=["status", "updated_at"])
        summary["expired_count"] += 1

    # 2. Multi-stage expiry reminders (7 days, 3 days, 1 day before expiration)
    from django.core.cache import cache
    seven_days_later = now + timedelta(days=7)
    expiring_soon = UserSubscription.objects.filter(
        status=SubscriptionStatus.ACTIVE,
        expires_at__isnull=False,
        expires_at__gt=now,
        expires_at__lte=seven_days_later,
    ).select_related("user", "plan")

    reminders_by_role = {"AGENT": 0, "BUILDER": 0, "SERVICE_PROVIDER": 0, "OWNER": 0, "OTHER": 0}

    for sub in expiring_soon:
        days = sub.days_remaining
        if days <= 1:
            stage_tier = "1d"
        elif days <= 3:
            stage_tier = "3d"
        elif days <= 7:
            stage_tier = "7d"
        else:
            continue

        cache_key = f"sub_expiry_reminder_{sub.pk}_{stage_tier}_{now.strftime('%Y%m%d')}"
        if cache.get(cache_key):
            continue
        try:
            dispatch_subscription_notifications(sub.pk, ["subscription_expiring"])
            cache.set(cache_key, True, timeout=86400 * 2)
            summary["reminders_sent"] += 1

            u_role = str(getattr(sub.user, "role", "") or "").upper()
            if u_role in ("BUILDER_AGENT", "AGENT"):
                reminders_by_role["AGENT"] += 1
            elif u_role == "BUILDER":
                reminders_by_role["BUILDER"] += 1
            elif u_role == "SERVICE_PROVIDER":
                reminders_by_role["SERVICE_PROVIDER"] += 1
            elif u_role == "OWNER":
                reminders_by_role["OWNER"] += 1
            else:
                reminders_by_role["OTHER"] += 1
        except Exception as exc:
            logger.warning("Failed to dispatch expiry reminder for sub %s: %s", sub.pk, exc)

    summary["reminders_by_role"] = reminders_by_role

    # 3. Auto-deactivate past-due properties
    deactivated = PropertyListing.objects.filter(
        is_active=True,
        expires_at__isnull=False,
        expires_at__lte=now,
    ).update(is_active=False)
    summary["listings_deactivated"] = deactivated

    # 4. Auto-expire past-due provider service listings
    try:
        from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
        expired_services = ProviderServiceListing.objects.filter(
            status__in=[ServiceListingStatus.ACTIVE, ServiceListingStatus.INACTIVE],
            expires_at__isnull=False,
            expires_at__lte=now,
        ).update(status=ServiceListingStatus.EXPIRED, is_active=False)
        summary["service_listings_expired"] = expired_services

        # 4.B Alert providers whose active listing is expiring within 3 days
        expiring_services = ProviderServiceListing.objects.filter(
            status=ServiceListingStatus.ACTIVE,
            is_active=True,
            expires_at__isnull=False,
            expires_at__lte=now + timedelta(days=3),
            expires_at__gt=now,
        ).select_related("user")

        for srv in expiring_services:
            if srv.user:
                InAppNotification.send_notification(
                    recipient=srv.user,
                    title="Service Listing Expiring Soon ⏰",
                    message=f"Your listing '{srv.title or srv.business_name}' expires soon. Renew now to stay active!",
                    notification_type=NotificationType.EXPIRY,
                    action_url=f"/services/dashboard/listings/{srv.listing_id}/renew",
                )

        # 4.C Alert providers whose 14-day approval window is expiring soon (within 48h), respecting approval_valid_until
        from django.db.models import Q
        from Listings.models import ListingLifecycleConfig
        from LoginAccess.models import InAppNotification, NotificationType

        lifecycle_cfg = ListingLifecycleConfig.get_config()
        validity_days = getattr(lifecycle_cfg, "approval_validity_days", 14) or 14
        cutoff_warn = now - timedelta(days=max(1, validity_days - 2))
        cutoff_expired = now - timedelta(days=validity_days)

        approved_awaiting = ProviderServiceListing.objects.filter(
            status=ServiceListingStatus.APPROVED,
            is_active=False,
            requires_payment=True,
        ).exclude(
            payment_status__in=("paid", "quota_assigned", "free_trial", "waived", "not_required")
        ).filter(
            Q(approval_valid_until__isnull=False, approval_valid_until__gt=now, approval_valid_until__lte=now + timedelta(hours=48))
            | Q(approval_valid_until__isnull=True, approved_at__isnull=False, approved_at__lte=cutoff_warn, approved_at__gt=cutoff_expired)
        ).select_related("user")

        for srv in approved_awaiting:
            if srv.user:
                InAppNotification.send_notification(
                    recipient=srv.user,
                    title="Approval Expiring Soon ⏰",
                    message=f"Your approval for '{srv.title or srv.business_name}' expires in less than 48 hours. Complete payment to publish your listing!",
                    notification_type=NotificationType.APPROVAL,
                    action_url=f"/services/dashboard/listings/{srv.listing_id}/payment-page",
                )
    except Exception as exc:
        logger.warning("Failed to sweep provider service listings: %s", exc)
        summary["service_listings_expired"] = 0

    # 5. Demote expired top-slot featured boosts (Properties & Services)
    try:
        demoted_boosts = PropertyListing.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__lte=now,
        ).update(is_featured=False)
        summary["boosts_demoted"] = demoted_boosts
    except Exception as exc:
        logger.warning("Failed to demote expired boosts: %s", exc)
        summary["boosts_demoted"] = 0

    try:
        from ServiceProvider.models import ProviderServiceListing, ServiceProviderProfile
        demoted_srv_boosts = ProviderServiceListing.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__lte=now,
        ).update(is_featured=False)
        demoted_sp_profile_boosts = ServiceProviderProfile.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__lte=now,
        ).update(is_featured=False)
        summary["service_boosts_demoted"] = demoted_srv_boosts + demoted_sp_profile_boosts
    except Exception as exc:
        logger.warning("Failed to demote expired service boosts: %s", exc)
        summary["service_boosts_demoted"] = 0

    # 6. Pre-expiry reminders for Boosts (Properties, Services, and Service Provider Profiles)
    # Alerts users 24h before their top featured placement expires so they can renew.
    one_day_later = now + timedelta(days=1)
    boost_reminders_sent = 0
    from django.core.cache import cache

    # Properties
    try:
        from LoginAccess.models import Admin, InAppNotification, NotificationType
        expiring_prop_boosts = PropertyListing.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__gt=now,
            featured_until__lte=one_day_later,
        )
        for prop in expiring_prop_boosts:
            cache_key = f"prop_boost_expiring_rem_{prop.listing_id}_{now.strftime('%Y%m%d')}"
            if cache.get(cache_key):
                continue
            owner = Admin.objects.filter(user_id=prop.user).first()
            if owner:
                try:
                    InAppNotification.send_notification(
                        recipient=owner,
                        title="Top Boost Expiring Soon ⏰",
                        message=f"Your boosted listing '{prop.listing_title}' will expire within 24 hours. Renew your boost now to stay pinned to the top of search results!",
                        notification_type=NotificationType.SYSTEM,
                        action_url=f"/properties/{prop.listing_id}",
                    )
                    cache.set(cache_key, True, timeout=86400 * 2)
                    boost_reminders_sent += 1
                except Exception as b_err:
                    logger.warning("Failed to send property boost reminder for %s: %s", prop.listing_id, b_err)
    except Exception as exc:
        logger.warning("Failed to process property boost pre-expiry reminders: %s", exc)

    # Provider Service Listings
    try:
        from ServiceProvider.models import ProviderServiceListing
        from LoginAccess.models import InAppNotification, NotificationType
        expiring_srv_boosts = ProviderServiceListing.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__gt=now,
            featured_until__lte=one_day_later,
        ).select_related("user")
        for srv in expiring_srv_boosts:
            cache_key = f"srv_boost_expiring_rem_{srv.listing_id}_{now.strftime('%Y%m%d')}"
            if cache.get(cache_key):
                continue
            if srv.user:
                try:
                    InAppNotification.send_notification(
                        recipient=srv.user,
                        title="Service Listing Boost Expiring Soon ⏰",
                        message=f"Your boost for '{srv.title}' will expire within 24 hours. Renew today to maintain top placement in service search results!",
                        notification_type=NotificationType.SYSTEM,
                        action_url=f"/services/{srv.listing_id}",
                    )
                    cache.set(cache_key, True, timeout=86400 * 2)
                    boost_reminders_sent += 1
                except Exception as s_err:
                    logger.warning("Failed to send service listing boost reminder for %s: %s", srv.listing_id, s_err)
    except Exception as exc:
        logger.warning("Failed to process service listing boost pre-expiry reminders: %s", exc)

    # Service Provider Profiles
    try:
        from ServiceProvider.models import ServiceProviderProfile
        from LoginAccess.models import InAppNotification, NotificationType
        expiring_sp_boosts = ServiceProviderProfile.objects.filter(
            is_featured=True,
            featured_until__isnull=False,
            featured_until__gt=now,
            featured_until__lte=one_day_later,
        ).select_related("user")
        for prof in expiring_sp_boosts:
            cache_key = f"sp_prof_boost_expiring_rem_{prof.id}_{now.strftime('%Y%m%d')}"
            if cache.get(cache_key):
                continue
            if prof.user:
                try:
                    InAppNotification.send_notification(
                        recipient=prof.user,
                        title="Provider Directory Boost Expiring Soon ⏰",
                        message=f"Your featured placement for '{prof.business_name}' will expire within 24 hours. Renew your boost now to remain on top of the provider directory!",
                        notification_type=NotificationType.SYSTEM,
                        action_url=f"/services/providers/{prof.id}",
                    )
                    cache.set(cache_key, True, timeout=86400 * 2)
                    boost_reminders_sent += 1
                except Exception as p_err:
                    logger.warning("Failed to send provider profile boost reminder for %s: %s", prof.id, p_err)
    except Exception as exc:
        logger.warning("Failed to process provider profile boost pre-expiry reminders: %s", exc)

    summary["boost_reminders_sent"] = boost_reminders_sent

    logger.info("Subscription sweep completed: %s", summary)
    return summary
