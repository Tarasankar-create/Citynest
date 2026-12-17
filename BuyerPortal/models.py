from django.conf import settings
from django.db import models


class BuyerSavedSearch(models.Model):
    """
    Persists buyer custom search filters and alert subscription states.
    Matches frontend Tab 3: 'Saved Searches'.
    """
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_saved_searches",
    )
    name = models.CharField(max_length=200, help_text="e.g. 3 BHK in Patia under 1 Cr")
    filters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Search filter parameters like city, bhk, min_price, max_price, etc.",
    )
    filter_summary = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Human-readable summary, e.g. Patia | 3 BHK | Under ₹1 Cr",
    )
    notifications_enabled = models.BooleanField(
        default=True,
        help_text="Toggle email/push/SMS notifications for new matching listings",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Buyer Saved Search"
        verbose_name_plural = "Buyer Saved Searches"

    def __str__(self):
        return f"{self.name} ({self.buyer.mobile_number})"


class BuyerRequirement(models.Model):
    """
    Persists buyer posted requirements.
    Matches frontend Quick Action: 'Post Requirement'.
    """
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_requirements",
    )
    title = models.CharField(max_length=200)
    property_type = models.CharField(
        max_length=50,
        default="Buy",
        help_text="Buy, Rent, Commercial, PG",
    )
    city = models.CharField(max_length=100, default="Bhubaneswar")
    preferred_localities = models.CharField(max_length=255, blank=True, default="")
    min_budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    max_budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    bhk = models.CharField(max_length=50, blank=True, default="")  # e.g. "3 BHK"
    possession_timeline = models.CharField(max_length=100, blank=True, default="Immediate")
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        default="active",
        choices=[("active", "Active"), ("matched", "Matched"), ("closed", "Closed")],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Buyer Requirement"
        verbose_name_plural = "Buyer Requirements"

    def __str__(self):
        return f"Req #{self.id}: {self.title} ({self.buyer.name})"


class BuyerPreferences(models.Model):
    """
    Persists buyer settings, default search presets, and notification toggles.
    Matches frontend Tab 6: 'Account Settings' -> 'Search Preferences' & 'Notification Settings'.
    """
    buyer = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_preferences",
    )
    default_city = models.CharField(max_length=100, default="Bhubaneswar")
    preferred_property_types = models.JSONField(
        default=list,
        blank=True,
        help_text='e.g. ["Buy", "Commercial"]',
    )
    budget_preset = models.CharField(
        max_length=50,
        default="1cr",
        help_text="50l (Under ₹50L), 1cr (₹50L-₹1Cr), 2cr (₹1Cr-₹2Cr), above (>₹2Cr)",
    )
    preferred_localities = models.TextField(
        default="Patia, Khandagiri, Saheed Nagar",
        blank=True,
    )
    push_notifications = models.BooleanField(default=True)
    email_notifications = models.BooleanField(default=True)
    sms_alerts = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Buyer Preferences"
        verbose_name_plural = "Buyer Preferences"

    def __str__(self):
        return f"Preferences for {self.buyer.name} ({self.buyer.mobile_number})"


class RecentlyViewedProperty(models.Model):
    """
    Tracks properties viewed by buyer.
    Matches frontend Tab 1 & Tab 2: 'Recently Viewed'.
    """
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_viewed_properties",
    )
    listing = models.ForeignKey(
        "Listings.PropertyListing",
        on_delete=models.CASCADE,
        related_name="viewed_by_buyers",
    )
    viewed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-viewed_at"]
        unique_together = ("buyer", "listing")
        verbose_name = "Recently Viewed Property"
        verbose_name_plural = "Recently Viewed Properties"

    def __str__(self):
        return f"{self.buyer.name} viewed {self.listing.listing_id} at {self.viewed_at}"
