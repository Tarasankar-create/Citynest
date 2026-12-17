import uuid
from django.conf import settings
from django.db import models


class Wishlist(models.Model):
    """User favorited / saved properties."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wishlist_items",
    )
    listing = models.ForeignKey(
        "Listings.PropertyListing",
        on_delete=models.CASCADE,
        related_name="wishlist_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "listing"],
                name="unique_user_property_wishlist",
            )
        ]

    def __str__(self):
        title = getattr(self.listing, "listing_title", None) or getattr(self.listing, "listing_id", "Property")
        user_label = getattr(self.user, "name", None) or getattr(self.user, "mobile_number", "User")
        return f"{user_label} - {title}"


class ComparisonList(models.Model):
    """User's side-by-side comparison list (up to 4 properties)."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="comparison_sets",
    )
    session_key = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        help_text="For guest comparison sessions",
    )
    listings = models.ManyToManyField(
        "Listings.PropertyListing",
        related_name="in_comparisons",
        blank=True,
    )
    share_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        owner = self.user.name if self.user else f"Guest ({self.session_key})"
        return f"Comparison ({owner}) - {self.listings.count()} items"
