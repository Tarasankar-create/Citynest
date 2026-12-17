import logging
from decimal import Decimal
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from Listings.models import PropertyListing
from .models import Wishlist

logger = logging.getLogger(__name__)


def _safe_dispatch_notification(user_id, message, notification_type="price_drop", action_url=""):
    """
    Dispatches notification to user via InAppNotification inbox and FCM push.
    Safe fallback if external service/Redis is unavailable.
    """
    logger.info(f"[{notification_type.upper()}] Notifying user #{user_id}: {message}")
    try:
        from LoginAccess.models import InAppNotification, NotificationType, Admin
        from LoginAccess.notifications.fcm import send_fcm_notification

        user = (
            Admin.objects.filter(pk=user_id).first()
            if isinstance(user_id, int)
            else Admin.objects.filter(user_id=user_id).first()
        )
        if not user:
            return

        title = "Price Drop Alert!" if notification_type == "price_drop" else "Listing Milestone Reached!"
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=message,
            notification_type=NotificationType.PROPERTY,
            action_url=action_url,
        )

        if user:
            try:
                send_fcm_notification(
                    getattr(user, "fcm_token", None),
                    title,
                    message,
                    {"type": notification_type, "url": action_url},
                    user=user,
                )
            except Exception as fcm_err:
                logger.warning("FCM notification failed in WishlistCompare: %s", fcm_err)
    except Exception as exc:
        logger.warning("Notification dispatch failed in WishlistCompare: %s", exc)


@receiver(pre_save, sender=PropertyListing)
def stash_previous_property_price(sender, instance, **kwargs):
    """Stores the previous price before updating the property."""
    if instance.pk:
        old = PropertyListing.objects.filter(pk=instance.pk).values("property_price").first()
        if old and old.get("property_price") is not None:
            instance._prev_price = old.get("property_price")
        else:
            instance._prev_price = None
    else:
        instance._prev_price = None


@receiver(post_save, sender=PropertyListing)
def trigger_price_drop_alerts(sender, instance, created, **kwargs):
    """Triggers price drop notifications to all users who have this property in their wishlist."""
    if not created and hasattr(instance, "_prev_price") and instance._prev_price is not None:
        prev_price = Decimal(str(instance._prev_price))
        new_price = Decimal(str(instance.property_price)) if instance.property_price else Decimal(0)

        # Price dropped!
        if 0 < new_price < prev_price:
            wishlist_users = Wishlist.objects.filter(listing=instance).select_related("user")
            drop_amount = prev_price - new_price
            action_url = f"/listings/{instance.listing_id}" if getattr(instance, "listing_id", None) else "/listings"

            for entry in wishlist_users:
                msg = (
                    f"Price Drop Alert! '{instance.listing_title}' in {instance.locality or 'your wishlist'} "
                    f"dropped by ₹{drop_amount:,.0f} to ₹{new_price:,.0f}."
                )
                _safe_dispatch_notification(entry.user.id, msg, notification_type="price_drop", action_url=action_url)


@receiver(post_save, sender=Wishlist)
def trigger_hot_listing_milestone(sender, instance, created, **kwargs):
    """Notifies the owner or agent when property reaches milestone wishlist saves (5, 10, 25, 50)."""
    if created:
        listing = instance.listing
        total_saves = Wishlist.objects.filter(listing=listing).count()

        if total_saves in (5, 10, 25, 50):
            recipient = getattr(listing, "assigned_agent", None) or getattr(listing, "user", None)
            if recipient:
                action_url = f"/listings/{listing.listing_id}" if getattr(listing, "listing_id", None) else "/listings"
                msg = f"🔥 Your property '{listing.listing_title}' was just shortlisted by {total_saves} buyers!"
                recipient_id = getattr(recipient, "id", recipient)
                _safe_dispatch_notification(recipient_id, msg, notification_type="hot_listing", action_url=action_url)
