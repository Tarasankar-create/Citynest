import logging
from decimal import Decimal
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from Listings.models import PropertyListing
from .models import BannerCampaign, NewsArticle, NewsletterSubscriber, PriceAlertSubscription
from .notifications.service import _is_redis_available, dispatch_content_notifications

logger = logging.getLogger(__name__)


def _safe_dispatch(event_type: str, entity_pk: int, extra_data: dict = None):
    """Dispatches via Celery if Redis is up, otherwise runs synchronously."""
    if _is_redis_available():
        try:
            from .notifications.tasks import dispatch_content_notifications_task
            dispatch_content_notifications_task.delay(event_type, entity_pk, extra_data)
            return
        except Exception:
            pass
    dispatch_content_notifications(event_type, entity_pk, extra_data)


@receiver(post_save, sender=PropertyListing)
def check_price_alert_matches(sender, instance, created, **kwargs):
    """When a listing is created or price updated, notify matched price-alert subscribers."""
    if instance.is_active and instance.verification_status == "verified" and instance.property_price:
        area_str = str(instance.builtup_area or instance.carpet_area or 0).split()[0]
        try:
            area = float(area_str)
        except ValueError:
            area = 0.0

        if area > 0:
            price_per_sqft = Decimal(str(instance.property_price)) / Decimal(str(area))
            city = instance.city or "Bhubaneswar"
            locality = instance.locality or ""

            matching_alerts = PriceAlertSubscription.objects.filter(
                is_active=True,
                city_name__iexact=city,
                target_price_per_sqft__gte=price_per_sqft,
            )
            if locality:
                matching_alerts = matching_alerts.filter(
                    Q(locality_name__iexact=locality) | Q(locality_name="All Localities")
                )

            for alert in matching_alerts:
                _safe_dispatch(
                    event_type="price_alert_match",
                    entity_pk=instance.pk,
                    extra_data={
                        "alert_id": alert.pk,
                        "price_per_sqft": float(price_per_sqft),
                    },
                )


@receiver(pre_save, sender=NewsArticle)
def track_news_article_pre_save(sender, instance, **kwargs):
    """
    Track previous publication state to avoid duplicate notifications on minor edits.
    """
    if instance.pk:
        prev = (
            NewsArticle.objects.filter(pk=instance.pk)
            .values("is_published")
            .first()
        )
        if prev:
            instance._was_published = bool(prev.get("is_published"))
        else:
            instance._was_published = False
    else:
        instance._was_published = False


@receiver(post_save, sender=NewsArticle)
def on_featured_news_published(sender, instance, created, **kwargs):
    """
    Dispatches notifications when a news article is newly published.
    Avoids duplicate notifications when simply editing an existing published article.
    """
    is_now_published = bool(instance.is_published)
    was_already_published = getattr(instance, "_was_published", False)

    if is_now_published and (created or not was_already_published):
        _safe_dispatch(event_type="featured_news", entity_pk=instance.pk)


@receiver(post_save, sender=NewsletterSubscriber)
def on_newsletter_subscribed(sender, instance, created, **kwargs):
    """Dispatches welcome notification when a new user signs up for the newsletter."""
    if created and instance.is_active:
        _safe_dispatch(event_type="newsletter_welcome", entity_pk=instance.pk)


@receiver(post_save, sender=BannerCampaign)
def on_banner_campaign_created(sender, instance, created, **kwargs):
    """Dispatches notification when an advertising banner campaign is created/activated."""
    if created and instance.is_active:
        _safe_dispatch(event_type="banner_campaign_created", entity_pk=instance.pk)


