from django.conf import settings
from django.db import models


class EnquiryType(models.TextChoices):
    GENERAL = "GENERAL", "General Enquiry"
    VISIT = "VISIT", "Site Visit Request"
    CALL = "CALL", "Call Request"
    PRICE_DETAILS = "PRICE_DETAILS", "Price & Payment Details"


class EnquiryStatus(models.TextChoices):
    # Frontend Admin statuses
    NEW = "new", "New"
    READ = "read", "Read"
    CONTACTED = "contacted", "Contacted"
    QUALIFIED = "qualified", "Qualified"
    CLOSED = "closed", "Closed"
    SPAM = "spam", "Spam"

    # Backward-compatible choices
    LEGACY_NEW = "NEW", "New (Legacy)"
    LEGACY_CONTACTED = "CONTACTED", "Contacted (Legacy)"
    IN_PROGRESS = "IN_PROGRESS", "In Progress"
    CONVERTED = "CONVERTED", "Converted"
    LOST = "LOST", "Lost"


class CallbackStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    CALLED = "CALLED", "Called"
    RESOLVED = "RESOLVED", "Resolved"
    CANCELLED = "CANCELLED", "Cancelled"


class Enquiry(models.Model):
    listing_id = models.CharField(max_length=20, blank=True, null=True)  # e.g. LST0101260001
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_enquiries",
    )
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=25)
    email = models.EmailField(blank=True, null=True)
    message = models.TextField()
    enquiry_type = models.CharField(
        max_length=20,
        choices=EnquiryType.choices,
        default=EnquiryType.GENERAL,
    )
    contact_type = models.CharField(
        max_length=20,
        default="message",
        help_text="call, whatsapp, message",
    )
    city = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=EnquiryStatus.choices,
        default=EnquiryStatus.NEW,
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_leads",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )
    follow_up_date = models.DateTimeField(blank=True, null=True)
    follow_ups = models.JSONField(
        default=list,
        blank=True,
        help_text="List of follow-up objects: [{'id': str, 'date': str, 'time': str, 'notes': str, 'completed': bool}]",
    )
    notes = models.TextField(blank=True, null=True)  # Buyer or general notes
    admin_notes = models.TextField(blank=True, default="")  # Internal staff/admin remarks
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Enquiries"

    def __str__(self):
        return f"Enquiry #{self.id} from {self.name} ({self.listing_id or 'General'})"


class InstantCallback(models.Model):
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=15)
    preferred_time = models.CharField(
        max_length=50,
        blank=True,
        default="ASAP",
        help_text="e.g. ASAP, Morning (9AM-12PM), Evening (4PM-8PM)",
    )
    status = models.CharField(
        max_length=20,
        choices=CallbackStatus.choices,
        default=CallbackStatus.PENDING,
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_callbacks",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Callback #{self.id} - {self.name} ({self.mobile})"


class ContactRevealCredit(models.Model):
    buyer = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contact_credits",
    )
    credits_total = models.PositiveIntegerField(default=999)
    credits_used = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def credits_remaining(self):
        try:
            from Subscriptions.services import get_buyer_contact_reveal_policy
            policy = get_buyer_contact_reveal_policy(self.buyer)
            if policy.get("is_unlimited"):
                return 999
            return max(0, policy.get("credits_total", self.credits_total) - self.credits_used)
        except Exception:
            return max(0, self.credits_total - self.credits_used)

    def __str__(self):
        return f"{self.buyer.user_id} - Remaining: {self.credits_remaining}/{self.credits_total}"


class RevealedContact(models.Model):
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="revealed_contacts",
    )
    listing_id = models.CharField(max_length=20)
    revealed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("buyer", "listing_id")

    def __str__(self):
        return f"{self.buyer.user_id} unlocked {self.listing_id}"
