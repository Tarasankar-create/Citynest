import logging
import socket
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

logger = logging.getLogger(__name__)


from CityNest.redis_utils import is_redis_available as _is_redis_available


def _send_to_user(user, title: str, body: str, payload: dict):
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.warning("FCM dispatch failed for user_id=%s: %s", getattr(user, "user_id", user.pk), exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.warning("Webhook dispatch failed: %s", exc)


def dispatch_content_notifications(event_type: str, entity_pk: int, extra_data: dict = None):
    """
    Central dispatcher for ContentManagement events:
    - 'price_alert_match'
    - 'featured_news'
    - 'newsletter_welcome'
    - 'banner_campaign_created'
    """
    from ContentManagement.models import BannerCampaign, NewsArticle, NewsletterSubscriber, PriceAlertSubscription
    from Listings.models import PropertyListing
    from .payloads import (
        build_banner_campaign_created_payload,
        build_featured_news_payload,
        build_newsletter_welcome_payload,
        build_price_alert_match_payload,
    )

    if event_type == "price_alert_match":
        listing = PropertyListing.objects.filter(pk=entity_pk).first()
        if not listing:
            return

        price_per_sqft = extra_data.get("price_per_sqft") if extra_data else 0
        alert_id = extra_data.get("alert_id") if extra_data else None

        alert = PriceAlertSubscription.objects.filter(pk=alert_id).first() if alert_id else None
        if alert:
            payload = build_price_alert_match_payload(alert, listing, price_per_sqft)
            logger.info("Dispatched Price Alert to %s for listing #%s", alert.email, listing.listing_id)
            try:
                post_webhook(payload)
            except Exception as exc:
                logger.warning("Webhook failed: %s", exc)

    elif event_type in ("featured_news", "news_published"):
        article = NewsArticle.objects.filter(pk=entity_pk).first()
        if not article:
            return

        payload = build_featured_news_payload(article)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, payload["title"], payload["message"], payload)

        try:
            from LoginAccess.models import InAppNotification, NotificationType
            # Create in-app notification in inbox with bold **NEWS** header
            recipients = Admin.objects.filter(is_active=True)[:100]
            for user in recipients:
                InAppNotification.send_notification(
                    recipient=user,
                    title=payload["title"],
                    message=payload["message"],
                    notification_type=NotificationType.SYSTEM,
                    action_url=payload.get("action_url", f"/news/{article.slug}"),
                )
        except Exception as exc:
            logger.warning("InAppNotification dispatch failed for news article: %s", exc)

    elif event_type == "newsletter_welcome":
        subscriber = NewsletterSubscriber.objects.filter(pk=entity_pk).first()
        if not subscriber:
            return

        payload = build_newsletter_welcome_payload(subscriber)
        logger.info("Dispatched Newsletter Welcome to %s", subscriber.email)
        try:
            post_webhook(payload)
        except Exception as exc:
            logger.warning("Webhook failed for newsletter welcome: %s", exc)

    elif event_type == "banner_campaign_created":
        banner = BannerCampaign.objects.filter(pk=entity_pk).first()
        if not banner:
            return

        payload = build_banner_campaign_created_payload(banner)
        logger.info("Dispatched Banner Campaign notification for #%s (%s)", banner.id, banner.title)

        # Send FCM & In-App notification to linked advertiser user if exists
        target_user = banner.user
        if not target_user and banner.advertiser_email:
            target_user = Admin.objects.filter(email__iexact=banner.advertiser_email).first()

        if target_user:
            _send_to_user(target_user, payload["title"], payload["message"], payload)
            try:
                from LoginAccess.models import InAppNotification, NotificationType
                from ContentManagement.queue_services import resolve_banner_plan_duration
                from django.utils import timezone
                from datetime import timedelta

                duration = resolve_banner_plan_duration(banner)
                day_label = f"{duration} day" if duration == 1 else f"{duration} days"
                end_date_str = banner.end_date.strftime("%d %b %Y") if banner.end_date else ""

                if getattr(banner, "queue_status", "") == "ACTIVE":
                    title = "Your Ad is Now LIVE! 🎉"
                    msg = (
                        f"Congratulations! Your ad '{banner.title}' is now live on the CityNest Buyer Home Page "
                        f"for the next {day_label} (until {end_date_str})."
                    )
                else:
                    title = "Your Ad is in the Queue! ⏳"
                    msg = f"Your ad '{banner.title}' is approved and placed in the queue for {day_label} of display on CityNest."

                recent_exists = InAppNotification.objects.filter(
                    recipient=target_user,
                    title=title,
                    created_at__gte=timezone.now() - timedelta(seconds=60),
                ).exists()
                if not recent_exists:
                    InAppNotification.send_notification(
                        recipient=target_user,
                        title=title,
                        message=msg,
                        notification_type=NotificationType.APPROVAL,
                        action_url="/my-ads",
                    )
            except Exception as exc:
                logger.warning("InAppNotification failed for banner campaign: %s", exc)
        else:
            try:
                post_webhook(payload)
            except Exception as exc:
                logger.warning("Webhook failed for banner campaign: %s", exc)
