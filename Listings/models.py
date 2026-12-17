from django.conf import settings
from django.db import models, transaction
from CityNest.storage import private_storage
from django.utils import timezone
from .validators import validate_image_file, validate_document_file

LISTING_ID_PREFIX = "LST"


class ListingIdMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_listing_monthly_counter_listings_app",
            )
        ]

    def __str__(self):
        return f"ListingCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_listing_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = ListingIdMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{LISTING_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class ListingVerificationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    IN_PROGRESS = "in_progress", "In Progress"
    VERIFIED = "verified", "Verified"
    UNVERIFIED = "unverified", "Unverified"



class ListingPaymentStatus(models.TextChoices):
    NOT_REQUIRED = "not_required", "Not Required"
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"


class ModerationStatus(models.TextChoices):
    AWAITING_BUILDER = "awaiting_builder", "Awaiting Builder Approval"
    PENDING = "pending", "Pending Approval"
    APPROVED = "approved", "Approved"
    NEEDS_REVISION = "needs_revision", "Needs Revision"
    REJECTED = "rejected", "Rejected"
    FLAGGED = "flagged", "Flagged"


class PropertyAvailabilityStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    ON_HOLD = "on_hold", "Temporary Hold"
    SOLD = "sold", "Sold"
    RENTED = "rented", "Rented"


class PropertyListing(models.Model):
    listing_id = models.CharField(max_length=20, unique=True, editable=False)
    user = models.CharField(max_length=20, db_index=True)  # User ID of creator (e.g. OW..., BA...)

    # Step 1: Basic info
    listing_type = models.CharField(max_length=100)  # Sale / Rent
    listing_title = models.CharField(max_length=255)
    sale_type = models.CharField(max_length=100)  # Resale / New / Commercial
    property_type = models.CharField(max_length=100)  # Flat, House, Villa, Plot, Commercial

    # Step 2: Location
    full_address = models.CharField(max_length=500)
    city = models.CharField(max_length=100)
    locality = models.CharField(max_length=255, blank=True)
    landmark = models.CharField(max_length=255, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Step 3: Specs
    noof_bhk = models.CharField(max_length=100, blank=True)
    carpet_area = models.CharField(max_length=100, blank=True)
    builtup_area = models.CharField(max_length=100, blank=True)
    floor_number = models.CharField(max_length=100, blank=True)
    total_floors = models.CharField(max_length=100, blank=True)
    property_age = models.CharField(max_length=100, blank=True)
    facing_direction = models.CharField(max_length=100, blank=True)
    furnishing = models.CharField(max_length=100, blank=True)
    parking_type = models.CharField(max_length=100, blank=True)
    possession_status = models.CharField(max_length=100, blank=True)

    # Step 4: Pricing & Amenities
    property_price = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    price_unit = models.CharField(max_length=50, blank=True, default="")
    if_negotiable = models.BooleanField(default=False)
    maintenance_charges = models.CharField(max_length=100, blank=True)
    security_deposit = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True, default="")
    bathrooms = models.CharField(max_length=50, blank=True, default="")
    amenities = models.JSONField(default=list, blank=True)
    custom_amenities = models.JSONField(default=list, blank=True)
    video = models.FileField(upload_to="properties/videos/", blank=True, null=True)
    video_url = models.CharField(max_length=500, blank=True, default="")
    latitude = models.CharField(max_length=50, blank=True, default="")
    longitude = models.CharField(max_length=50, blank=True, default="")
    share_mobile_number = models.BooleanField(default=False)
    request_verified_tag = models.BooleanField(default=False)
    specs_payload = models.JSONField(default=dict, blank=True)
    documents_urls = models.JSONField(default=list, blank=True)

    # Master Project Reference (e.g. for Builder Agents / Project Unit listings)
    builder_project = models.ForeignKey(
        "Builder.BuilderProject",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_listings",
        help_text="Optional BuilderProject linked to this property listing",
    )
    builder_approval_status = models.CharField(
        max_length=30,
        default="not_required",
        db_index=True,
        help_text="Developer authorization status: not_required, pending, approved, rejected",
    )
    builder_approval_message = models.TextField(blank=True, default="", help_text="Remarks/feedback from builder")
    builder_approved_at = models.DateTimeField(null=True, blank=True)
    builder_approval_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Deadline for developer to approve/reject agent request (default 7 days). Auto-expires and deactivates if unanswered.",
    )

    # Plan Selection & Payment Flow
    selected_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_listings",
        help_text="Plan selected by user during ad posting",
    )
    user_subscription = models.ForeignKey(
        "Subscriptions.UserSubscription",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_listings",
        help_text="The active user subscription under which this listing was posted",
    )
    selected_plan_name = models.CharField(max_length=150, blank=True, default="")
    selected_plan_price = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    # Admin Plan & Price Override (Negotiated / Custom Discount)
    override_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="overridden_property_listings",
        help_text="Custom or discounted plan assigned by Admin during review/approval",
    )
    override_plan_name = models.CharField(max_length=150, blank=True, default="")
    override_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text="Discounted price overridden by admin")
    override_gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Configurable GST percentage overridden by admin (inherits plan GST % if null)",
    )
    is_plan_overridden = models.BooleanField(default=False, help_text="True if admin applied an override plan or discounted price")
    override_reason = models.CharField(max_length=255, blank=True, default="", help_text="Reason for price/plan override (e.g. Telesales negotiation)")

    payment_status = models.CharField(
        max_length=20,
        choices=ListingPaymentStatus.choices,
        default=ListingPaymentStatus.NOT_REQUIRED,
    )
    requires_payment = models.BooleanField(default=False, help_text="True if new plan payment is required before publishing")
    payment_link = models.CharField(max_length=500, blank=True, default="", help_text="Razorpay payment link generated by admin")
    payment_link_id = models.CharField(max_length=100, blank=True, default="")

    # Verification & Moderation
    verification_status = models.CharField(
        max_length=20,
        choices=ListingVerificationStatus.choices,
        default=ListingVerificationStatus.UNVERIFIED,
    )
    verification_fee_paid = models.BooleanField(default=False)
    verification_payment_link = models.CharField(max_length=500, blank=True, default="")
    verification_payment_link_id = models.CharField(max_length=100, blank=True, default="")
    verification_fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, blank=True)
    slot_booking_datetime = models.DateTimeField(blank=True, null=True)
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="assigned_property_listings",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )

    moderation_status = models.CharField(
        max_length=20,
        choices=ModerationStatus.choices,
        default=ModerationStatus.PENDING,
    )
    rejection_reason = models.TextField(blank=True, default="")
    admin_message = models.TextField(blank=True, default="", help_text="Remarks/instructions from admin explaining required modifications")
    admin_feedback = models.JSONField(default=dict, blank=True, help_text="Field-specific feedback from admin for revision")
    revision_requested_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when admin requested modification")
    resubmitted_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when owner resubmitted the listing")
    is_active = models.BooleanField(default=False)
    availability_status = models.CharField(
        max_length=20,
        choices=PropertyAvailabilityStatus.choices,
        default=PropertyAvailabilityStatus.AVAILABLE,
        db_index=True,
        help_text="Current availability: available, on_hold, sold, or rented",
    )
    sold_or_rented_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the property was marked as sold or rented",
    )
    availability_hold_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the property was placed on temporary hold due to unanswered availability check-ins",
    )
    last_availability_check_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Timestamp of the last 15-day availability check-in notification sent to the owner",
    )
    unanswered_availability_checks = models.PositiveIntegerField(
        default=0,
        help_text="Consecutive unanswered 15-day availability check-ins before temporary hold",
    )
    expires_at = models.DateTimeField(blank=True, null=True, db_index=True)
    approved_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when admin approved this listing")
    approval_extensions_count = models.PositiveIntegerField(
        default=0,
        help_text="Tracks the number of times approval validity was self-extended by creator (max 1 permitted)."
    )

    # Show on Top / Boost (Featured Promotion)
    is_featured = models.BooleanField(default=False, db_index=True, help_text="Promoted to top of search results")
    featured_until = models.DateTimeField(blank=True, null=True, db_index=True, help_text="Timestamp when top promotion expires")
    featured_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when property was boosted")
    featured_fee_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, help_text="Total boost fee paid")

    # Performance & Analytics
    views_count = models.PositiveIntegerField(default=0, db_index=True, help_text="Total number of views by buyers")

    # Popularity & Engagement Tag
    is_popular = models.BooleanField(default=False, db_index=True, help_text="Trending or high engagement property")
    is_popular_manual = models.BooleanField(default=False, help_text="Set to True if manually set or locked by Admin")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.listing_id} — {self.listing_title}"

    @property
    def title(self):
        """Backward-compatible alias for listing_title."""
        return self.listing_title

    @property
    def user_profile(self):
        """Cached lookup of the listing creator's Admin account."""
        if not hasattr(self, "_cached_user_profile"):
            if not self.user:
                self._cached_user_profile = None
            else:
                from LoginAccess.models import Admin
                self._cached_user_profile = Admin.objects.filter(user_id=self.user).first()
        return self._cached_user_profile

    def save(self, *args, **kwargs):
        if not self.listing_id:
            self.listing_id = generate_listing_id()
        super().save(*args, **kwargs)


class PropertyMedia(models.Model):
    listing = models.ForeignKey(
        PropertyListing,
        on_delete=models.CASCADE,
        related_name="media_files",
    )
    image = models.ImageField(upload_to="properties/images/", validators=[validate_image_file])

    @property
    def file_url(self):
        if self.image and hasattr(self.image, "url"):
            try:
                return self.image.url
            except Exception:
                return ""
        return ""

    def __str__(self):
        return f"Media for {self.listing.listing_id}"


class PropertyDocument(models.Model):
    """Rent legal / agreement / verification document files."""
    listing = models.ForeignKey(
        PropertyListing,
        on_delete=models.CASCADE,
        related_name="document_files",
    )
    file = models.FileField(upload_to="properties/documents/", storage=private_storage, validators=[validate_document_file])
    original_name = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Document for {self.listing.listing_id} ({self.original_name or self.id})"


class ListingDraft(models.Model):
    user = models.CharField(max_length=20, db_index=True)
    step = models.PositiveSmallIntegerField(default=1)
    draft_data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Draft for {self.user} (Step {self.step})"


class VerificationFeeConfig(models.Model):
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=999.00)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Verification Fee Config"

    def __str__(self):
        return f"Verification Fee: ₹{self.fee_amount}"


class ListingLifecycleConfig(models.Model):
    """
    Singleton model storing dynamic Admin configuration for the listing & subscription lifecycle.
    """
    require_kyc_for_listing = models.BooleanField(
        default=True,
        help_text="If True, owners must have verified KYC status before posting listings.",
    )
    enforce_one_time_free_trial = models.BooleanField(
        default=True,
        help_text="If True, limits the number of times a user can claim price=0 free trial plans.",
    )
    max_free_trial_claims_per_user = models.PositiveIntegerField(
        default=1,
        help_text="Maximum allowed complimentary free trial listings per user account.",
    )
    renewal_reminder_days = models.JSONField(
        default=list,
        blank=True,
        help_text="List of days before expiry to send renewal alerts, e.g. [7, 3, 1].",
    )
    slot_expiry_alert_days = models.PositiveIntegerField(
        default=7,
        help_text="Days before subscription slot window closes to alert user of unused credits.",
    )
    default_renewal_days = models.PositiveIntegerField(
        default=30,
        help_text="Default number of days added when renewing an active listing.",
    )
    approval_validity_days = models.PositiveIntegerField(
        default=14,
        help_text="Days an admin-approved listing remains eligible for plan payment before approval lapses.",
    )
    project_quota_weight = models.PositiveIntegerField(
        default=1,
        help_text="Dynamic quota slots consumed per master project in pooled subscription quota (default 1).",
    )
    enable_dynamic_unit_renewal = models.BooleanField(
        default=False,
        help_text="If True, multi-listing pack prices are dynamically prorated into per-unit renewal rates when no single plan exists.",
    )
    max_banner_slots = models.PositiveIntegerField(
        default=6,
        help_text="Dynamic limit on active banner slots shown on home page.",
    )
    availability_check_interval_days = models.PositiveIntegerField(
        default=15,
        help_text="Interval in days between owner property availability check-in notifications.",
    )
    availability_hold_grace_days = models.PositiveIntegerField(
        default=3,
        help_text="Grace window in days after an unanswered check-in before placing the property on temporary hold.",
    )
    builder_agent_availability_check_interval_days = models.PositiveIntegerField(
        default=15,
        help_text="Interval in days between Builder Agent property availability check-in notifications.",
    )
    builder_agent_availability_hold_grace_days = models.PositiveIntegerField(
        default=3,
        help_text="Grace window in days after an unanswered check-in before placing a Builder Agent property on temporary hold.",
    )
    builder_project_availability_check_interval_days = models.PositiveIntegerField(
        default=30,
        help_text="Interval in days between Builder Project availability check-in notifications.",
    )
    builder_project_availability_hold_grace_days = models.PositiveIntegerField(
        default=3,
        help_text="Grace window in days after an unanswered check-in before placing a Builder Project on temporary hold.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Listing Lifecycle Configuration"

    @classmethod
    def get_config(cls):
        """Returns the singleton config instance, creating defaults if not present."""
        config, created = cls.objects.get_or_create(
            pk=1,
            defaults={
                "require_kyc_for_listing": True,
                "enforce_one_time_free_trial": True,
                "max_free_trial_claims_per_user": 1,
                "renewal_reminder_days": [7, 3, 1],
                "slot_expiry_alert_days": 7,
                "default_renewal_days": 30,
                "approval_validity_days": 14,
                "project_quota_weight": 1,
                "enable_dynamic_unit_renewal": False,
                "max_banner_slots": 6,
                "availability_check_interval_days": 15,
                "availability_hold_grace_days": 3,
                "builder_agent_availability_check_interval_days": 15,
                "builder_agent_availability_hold_grace_days": 3,
                "builder_project_availability_check_interval_days": 30,
                "builder_project_availability_hold_grace_days": 3,
            },
        )
        if created or not config.renewal_reminder_days:
            config.renewal_reminder_days = [7, 3, 1]
            config.save(update_fields=["renewal_reminder_days"])
        return config

    def __str__(self):
        return f"Listing Lifecycle Config (KYC={self.require_kyc_for_listing}, OneTimeTrial={self.enforce_one_time_free_trial}, MaxBannerSlots={self.max_banner_slots})"


class AgentCityAssignment(models.Model):
    agent = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="city_assignment_listing",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )
    assigned_city = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.agent} -> {self.assigned_city}"


class AdvertisementRequestMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_advertisement_request_monthly_counter",
            )
        ]

    def __str__(self):
        return f"AdvertisementRequestCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


class AdvertisementRequestStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    NEEDS_REVISION = "needs_revision", "Needs Revision"
    WAITLISTED = "waitlisted", "Waitlisted"
    CANCELLATION_REQUESTED = "cancellation_requested", "Cancellation Requested"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"


class AdvertisementRequestPaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class AdvertisementRequest(models.Model):
    request_id = models.CharField(max_length=30, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
    )
    plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
    )
    plan_name = models.CharField(max_length=150, blank=True, default="")
    plan_price = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    is_plan_overridden = models.BooleanField(default=False, help_text="True if admin modified or discounted the plan/price")
    override_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="overridden_property_requests",
        help_text="Custom or modified subscription plan assigned by admin",
    )
    override_plan_name = models.CharField(max_length=150, blank=True, default="", help_text="Display name for override plan")
    override_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text="Custom price assigned by admin (overrides standard plan price)")
    override_gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Configurable GST percentage overridden by admin (inherits plan GST % if null)",
    )
    override_reason = models.TextField(blank=True, default="", help_text="Reason or note explaining why admin overrode the plan/price")
    submitter_name = models.CharField(max_length=150, blank=True, default="")
    submitter_email = models.EmailField(blank=True, default="")
    submitter_phone = models.CharField(max_length=20, blank=True, default="")
    title = models.CharField(max_length=200, blank=True, default="")
    post_type = models.CharField(max_length=50, default="New Project")
    description = models.TextField(blank=True)
    publication_date = models.DateField(null=True, blank=True, help_text="Desired publication date")
    city = models.CharField(max_length=100, blank=True, default="", help_text="Target city for the advertisement")
    locality = models.CharField(max_length=150, blank=True, default="", help_text="Target locality for the advertisement")
    agree_to_terms = models.BooleanField(default=True)
    status = models.CharField(
        max_length=30,
        choices=AdvertisementRequestStatus.choices,
        default=AdvertisementRequestStatus.PENDING,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=AdvertisementRequestPaymentStatus.choices,
        default=AdvertisementRequestPaymentStatus.PENDING,
    )
    amount_requested = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, help_text="Amount refunded upon cancellation")
    refund_status = models.CharField(max_length=50, blank=True, default="", help_text="Refund status: none, requested, processed, failed")
    cancellation_reason = models.TextField(blank=True, default="")
    is_covered_by_subscription = models.BooleanField(default=False, help_text="True if covered under user active subscription plan quota")
    quota_exceeded = models.BooleanField(default=False, help_text="True if user has exceeded their plan's included ads quota")
    requires_payment = models.BooleanField(default=True, help_text="False if covered by plan, True if payment is needed")
    payment_link = models.URLField(max_length=500, blank=True, default="", help_text="Razorpay payment link generated by admin")
    payment_link_id = models.CharField(max_length=100, blank=True, default="")
    admin_note = models.TextField(blank=True, default="")
    rejection_reason = models.TextField(blank=True, default="")
    revision_notes = models.TextField(blank=True, default="")
    waitlist_notes = models.TextField(blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    locked_for_edit = models.BooleanField(default=False, help_text="Locked from user editing after approval")
    messages_history = models.JSONField(default=list, blank=True)
    payment_requests_history = models.JSONField(default=list, blank=True)
    images_urls = models.JSONField(default=list, blank=True)
    documents_urls = models.JSONField(default=list, blank=True)
    banner_campaign = models.ForeignKey(
        "ContentManagement.BannerCampaign",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
        help_text="The live banner campaign created from this ad request.",
    )
    is_banner_posted = models.BooleanField(
        default=False,
        help_text="True if admin has posted this ad in the banner section",
    )
    builder_project = models.ForeignKey(
        "Builder.BuilderProject",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
        help_text="Optional BuilderProject linked to this advertisement",
    )
    property_listing = models.ForeignKey(
        "Listings.PropertyListing",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
        help_text="Optional PropertyListing linked to this advertisement",
    )
    service_listing = models.ForeignKey(
        "ServiceProvider.ProviderServiceListing",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="property_requests",
        help_text="Optional ProviderServiceListing linked to this advertisement",
    )
    submitted_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def approval_expires_at(self):
        """Timestamp when approved request lapses if unpaid."""
        if self.approved_at and self.status in [AdvertisementRequestStatus.APPROVED, AdvertisementRequestStatus.NEEDS_REVISION]:
            from datetime import timedelta
            from Listings.models import ListingLifecycleConfig
            cfg = ListingLifecycleConfig.get_config()
            return self.approved_at + timedelta(days=cfg.approval_validity_days)
        return None

    @property
    def is_approval_expired(self):
        """True if admin approval validity period has lapsed without payment."""
        if self.status == AdvertisementRequestStatus.APPROVED and self.payment_status != "paid" and self.approved_at:
            exp = self.approval_expires_at
            return bool(exp and timezone.now() > exp)
        return False

    class Meta:
        ordering = ["-submitted_at", "-created_at"]
        verbose_name = "Advertisement Request"
        verbose_name_plural = "Advertisement Requests"

    def __str__(self):
        return f"{self.request_id} — {self.title or self.post_type} ({self.status})"

    def save(self, *args, **kwargs):
        if not self.request_id:
            today = timezone.now().date()
            with transaction.atomic():
                counter, _ = AdvertisementRequestMonthlyCounter.objects.select_for_update().get_or_create(
                    year=today.year,
                    month=today.month,
                    defaults={"last_serial": 0},
                )
                counter.last_serial += 1
                counter.save(update_fields=["last_serial", "updated_at"])
                req_id = f"PR-{today.year}-{counter.last_serial:04d}"
                while AdvertisementRequest.objects.filter(request_id=req_id).exists():
                    counter.last_serial += 1
                    counter.save(update_fields=["last_serial", "updated_at"])
                    req_id = f"PR-{today.year}-{counter.last_serial:04d}"
                self.request_id = req_id
        super().save(*args, **kwargs)


class AdvertisementRequestMedia(models.Model):
    request = models.ForeignKey(
        AdvertisementRequest,
        on_delete=models.CASCADE,
        related_name="media_files",
    )
    file = models.FileField(upload_to="property_requests/")
    file_type = models.CharField(max_length=20, default="image")  # "image" or "document"
    document_type = models.CharField(max_length=100, blank=True, default="")
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Media for {self.request.request_id} ({self.file_type}: {self.document_type or self.original_name})"


# Backward compatibility aliases for existing apps and migrations
PropertyRequestStatus = AdvertisementRequestStatus
PropertyRequestPaymentStatus = AdvertisementRequestPaymentStatus
PropertyRequest = AdvertisementRequest
PropertyRequestMedia = AdvertisementRequestMedia
PropertyRequestMonthlyCounter = AdvertisementRequestMonthlyCounter


class PropertyVerificationChecklist(models.Model):
    """
    Physical field verification checklist conducted by CityNest agents on-site.
    Contains Ownership verification (PDF), Owner ID verification (PDF), Property Photos,
    and Owner 6-digit OTP verification.
    """
    listing = models.OneToOneField(
        PropertyListing,
        on_delete=models.CASCADE,
        related_name="verification_checklist",
    )
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_checklists",
    )

    # Section 1: Ownership Verification (PDF document)
    ownership_doc_type = models.CharField(
        max_length=50,
        blank=True,
        default="",
        choices=[
            ("electricity_bill", "Electricity Bill"),
            ("utility_bill", "Utility Bill"),
            ("property_tax_receipt", "Property Tax Receipt (Holding Tax)"),
            ("other", "Other"),
        ],
    )
    ownership_document = models.FileField(
        upload_to="properties/verification/ownership/",
        storage=private_storage,
        blank=True,
        null=True,
        validators=[validate_document_file],
    )
    ownership_verified = models.BooleanField(default=False)

    # Section 2: Owner ID Verification (PDF document)
    owner_id_doc_type = models.CharField(
        max_length=50,
        blank=True,
        default="",
        choices=[
            ("aadhar_card", "Aadhaar Card"),
            ("pan_card", "PAN Card"),
            ("other", "Other"),
        ],
    )
    owner_id_document = models.FileField(
        upload_to="properties/verification/owner_id/",
        storage=private_storage,
        blank=True,
        null=True,
        validators=[validate_document_file],
    )
    owner_id_verified = models.BooleanField(default=False)

    # Section 3: Property Photos
    photos_verified = models.BooleanField(default=False)

    # Section 4: Owner OTP Verification
    otp = models.CharField(max_length=6, blank=True, default="")
    otp_expiry = models.DateTimeField(null=True, blank=True)
    otp_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Property Verification Checklist"
        verbose_name_plural = "Property Verification Checklists"

    def __str__(self):
        return f"Checklist for {self.listing.listing_id} — {'Verified' if self.otp_verified else 'In Progress'}"


class PropertyVerificationPhoto(models.Model):
    """
    On-site physical photos taken during property verification.
    """
    checklist = models.ForeignKey(
        PropertyVerificationChecklist,
        on_delete=models.CASCADE,
        related_name="verification_photos",
    )
    image = models.ImageField(upload_to="properties/verification/photos/", validators=[validate_image_file])
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Photo #{self.pk} for Checklist {self.checklist_id}"


class PropertyBoostPlan(models.Model):
    name = models.CharField(max_length=100, default="7 Days on Top")
    duration_days = models.PositiveIntegerField(default=7, help_text="Duration in days listing stays on top")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=499.00, help_text="Fee for this boost package")
    badge_text = models.CharField(max_length=50, default="Featured", blank=True, help_text="Badge text displayed on card")
    features = models.JSONField(default=list, blank=True, help_text="Features bullet points")
    is_popular = models.BooleanField(default=False, blank=True)
    is_active = models.BooleanField(default=True, blank=True)
    display_order = models.PositiveIntegerField(default=1, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "price"]

    def __str__(self):
        return f"{self.name} ({self.duration_days} days) — ₹{self.price}"


class EditRequestTargetType(models.TextChoices):
    LISTING = "LISTING", "Property Listing"
    ADVERTISEMENT = "ADVERTISEMENT", "Advertisement Request"
    BUILDER_PROJECT = "BUILDER_PROJECT", "Builder Project"


class EditRequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pending Review"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    NEEDS_REVISION = "NEEDS_REVISION", "Needs Revision"
    CANCELLED = "CANCELLED", "Cancelled"


class ListingEditRequest(models.Model):
    """
    Seamless Staging model (Approach B) for live listings and advertisements:
    Allows owners to submit proposed modifications while the original listing/ad stays live with ZERO downtime.
    Admin reviews the proposed changes and can:
      - APPROVE: Merges changes directly into the live record (syncing banner campaigns where applicable).
      - REJECT: Discards changes; the original live listing was never interrupted.
      - REQUEST_REVISION: Requests changes on the proposed draft while the original version continues live.
    """
    change_id = models.CharField(max_length=50, unique=True, db_index=True, blank=True)
    target_type = models.CharField(
        max_length=20,
        choices=EditRequestTargetType.choices,
        default=EditRequestTargetType.LISTING,
        db_index=True,
    )
    property_listing = models.ForeignKey(
        "PropertyListing",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="edit_requests",
    )
    property_request = models.ForeignKey(
        "AdvertisementRequest",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="edit_requests",
    )
    builder_project = models.ForeignKey(
        "Builder.BuilderProject",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="edit_requests",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="submitted_edit_requests",
    )
    status = models.CharField(
        max_length=20,
        choices=EditRequestStatus.choices,
        default=EditRequestStatus.PENDING,
        db_index=True,
    )
    proposed_changes = models.JSONField(default=dict, blank=True, help_text="Dictionary of proposed modified field values")
    current_snapshot = models.JSONField(default=dict, blank=True, help_text="Snapshot of original field values prior to edit request")
    proposed_photos = models.JSONField(default=list, blank=True, help_text="Proposed replacement or additional photo URLs")
    proposed_documents = models.JSONField(default=list, blank=True, help_text="Proposed replacement document URLs")
    owner_notes = models.TextField(blank=True, default="", help_text="Notes from owner explaining the requested changes")
    admin_notes = models.TextField(blank=True, default="", help_text="Admin decision remarks or rejection reason")
    revision_notes = models.TextField(blank=True, default="", help_text="Admin feedback when revision is requested on proposed edit")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_edit_requests",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        target = (
            self.property_listing.listing_id
            if self.property_listing
            else (self.property_request.request_id if self.property_request else "N/A")
        )
        return f"Edit Request {self.change_id} for {self.target_type} ({target}) — {self.status}"

    def save(self, *args, **kwargs):
        if not self.change_id:
            import random
            from django.utils import timezone
            yr = timezone.now().strftime("%Y")
            rnd = random.randint(1000, 9999)
            if self.target_type == EditRequestTargetType.LISTING:
                prefix = "EDT"
            elif self.target_type == EditRequestTargetType.BUILDER_PROJECT:
                prefix = "PRJ-EDT"
            else:
                prefix = "AD-EDT"
            self.change_id = f"{prefix}-{yr}-{rnd}"
        super().save(*args, **kwargs)



