import logging
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import BuyerPreferences, BuyerRequirement, BuyerSavedSearch
from .notifications.service import (
    notify_buyer_welcome,
    notify_buyer_requirement_posted,
    notify_saved_search_match,
    notify_buyer_low_credit,
)
from Enquiry.models import ContactRevealCredit
from Listings.models import PropertyListing

logger = logging.getLogger(__name__)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def initialize_buyer_profile_and_preferences(sender, instance, created, **kwargs):
    """
    Auto-creates default BuyerPreferences for newly created buyer accounts,
    and delivers an in-app welcome notification.
    """
    if created and getattr(instance, "role", "") == "BUYER":
        try:
            BuyerPreferences.objects.get_or_create(buyer=instance)
            notify_buyer_welcome(instance)
            logger.info(f"Initialized BuyerPreferences and dispatched welcome notification for {instance.mobile_number}")
        except Exception as e:
            logger.exception(f"Error in initialize_buyer_profile_and_preferences for {instance.mobile_number}: {e}")


@receiver(post_save, sender=BuyerRequirement)
def on_buyer_requirement_posted(sender, instance, created, **kwargs):
    """
    Fires when a buyer submits a new requirement.
    Confirms to the buyer and broadcasts an alert to admins and agents.
    """
    if created:
        try:
            notify_buyer_requirement_posted(instance)
            logger.info(f"Dispatched requirement posted notification for requirement #{instance.id}")
        except Exception as e:
            logger.exception(f"Error in on_buyer_requirement_posted for #{instance.id}: {e}")


@receiver(post_save, sender=PropertyListing)
def trigger_saved_search_alerts_on_approved_listing(sender, instance, created=False, **kwargs):
    """
    Scans active BuyerSavedSearch entries when a property listing is approved/active,
    and dispatches match notifications to buyers with notifications enabled.
    Only fires when newly created as approved/active or transitioned into approved/active.
    """
    is_approved_and_active = (
        str(getattr(instance, "moderation_status", "")).lower() == "approved"
        and getattr(instance, "is_active", True)
    )
    if not is_approved_and_active:
        return

    prev_mod = str(getattr(instance, "_previous_moderation_status", "") or "").lower()
    prev_active = getattr(instance, "_previous_is_active", None)
    transitioned = (prev_mod != "approved") or (prev_active is False)

    if not created and not transitioned:
        return

    try:
        searches = BuyerSavedSearch.objects.filter(notifications_enabled=True).select_related("buyer")
        listing_city = (getattr(instance, "city", "") or "").lower()
        listing_loc = (getattr(instance, "locality", "") or "").lower()
        listing_bhk = (str(getattr(instance, "noof_bhk", "") or getattr(instance, "bhk", "") or "")).lower()
        listing_price = getattr(instance, "property_price", None)

        for s in searches:
            # Don't notify the owner of the listing if they are also a buyer
            if s.buyer.user_id == getattr(instance, "user", None):
                continue

            filters = s.filters or {}
            matched = True

            # 1. City Filter
            req_city = (filters.get("city") or "").lower()
            if req_city and req_city not in listing_city:
                matched = False

            # 2. Locality Filter
            req_loc = (filters.get("locality") or "").lower()
            if req_loc and req_loc not in listing_loc and req_loc not in listing_city:
                matched = False

            # 3. BHK Filter
            req_bhk = (str(filters.get("bhk") or "")).lower()
            if req_bhk and listing_bhk and req_bhk not in listing_bhk:
                matched = False

            # 4. Max Price Filter
            max_p = filters.get("max_price")
            if max_p and listing_price:
                try:
                    if float(listing_price) > float(max_p):
                        matched = False
                except (ValueError, TypeError):
                    pass

            if matched:
                notify_saved_search_match(s, instance)

    except Exception as e:
        logger.exception(f"Error in trigger_saved_search_alerts_on_approved_listing: {e}")


@receiver(post_save, sender=ContactRevealCredit)
def on_contact_credits_updated(sender, instance, created, **kwargs):
    """
    Warns the buyer when their contact reveal credits drop to 1 or 0,
    prompting them to upgrade (only active in Plan Enforcement Mode).
    """
    if not created and instance.credits_used > 0:
        try:
            from Subscriptions.services import get_buyer_contact_reveal_policy
            policy = get_buyer_contact_reveal_policy(instance.buyer)
            if policy.get("is_unlimited"):
                return  # Do not dispatch low credit notifications in Free & Unlimited Mode!

            if instance.credits_remaining <= 1:
                notify_buyer_low_credit(instance)
        except Exception as e:
            logger.exception(f"Error in on_contact_credits_updated: {e}")
