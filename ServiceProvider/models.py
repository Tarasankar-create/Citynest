from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models, transaction
from django.utils import timezone

BOOKING_ID_PREFIX = "SRV"


class BookingMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_service_booking_counter",
            )
        ]

    def __str__(self):
        return f"BookingCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_booking_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = BookingMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{BOOKING_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


LISTING_ID_PREFIX = "SRV-LST"


class ServiceListingMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_service_listing_counter",
            )
        ]

    def __str__(self):
        return f"ServiceListingCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_service_listing_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = ServiceListingMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{LISTING_ID_PREFIX}-{today:%Y%m}-{counter.last_serial:04d}"


class ServiceCategory(models.TextChoices):
    # Default for onboarding without upfront primary category
    GENERAL = "general", "General Service Provider"

    # Frontend Provider Types (exact string matches from ServiceProviderForm)
    INTERIOR = "interior", "Interior Designer"
    PAINT = "paint", "Painting Service"
    CIVIL = "civil", "Civil Contractor"
    PLUMBING = "plumbing", "Plumbing Service"
    ELECTRICAL = "electrical", "Electrical Service"
    ARCHITECT = "architect", "Architect"
    CONTRACTOR = "contractor", "Contractor"
    VENUE_RENTAL = "venue_rental", "Venue / Hall Rental"
    PEST_CONTROL = "pest_control", "Pest Control"
    PACKERS_AND_MOVERS = "packers_movers", "Packers & Movers"

    # Venue & Celebration sub-categories
    MANDAP = "mandap", "Mandap"
    BANQUET = "banquet", "Banquet Hall"
    CONVENTION = "convention", "Convention Hall"
    PARTY_HALL = "party_hall", "Party Hall"
    OPEN_LAWN = "open_lawn", "Open Lawn"

    # Legacy choices for backward compatibility
    LEGACY_ARCHITECT = "ARCHITECT", "Architect & Interior Designer"
    LEGACY_CONTRACTOR = "CONTRACTOR", "Contractor (Civil, Electrical, Plumbing, Painting)"
    PACKERS_MOVERS = "PACKERS_MOVERS", "Packers & Movers"
    VENUE_HALL = "VENUE_HALL", "Marriage & Banquet Hall"


class VenueTier(models.TextChoices):
    LUXURY = "luxury", "Luxury"
    PREMIUM = "premium", "Premium"
    BUDGET = "budget", "Budget"


class ListingPaymentStatus(models.TextChoices):
    UNPAID = "unpaid", "Unpaid"
    PENDING_PAYMENT = "pending_payment", "Pending Payment"
    PAID = "paid", "Paid"
    WAIVED = "waived", "Waived"


class ServiceProviderProfile(models.Model):
    """Main profile for a registered service partner."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_provider_profile",
    )
    category = models.CharField(max_length=50, choices=ServiceCategory.choices, default="general", blank=True)
    business_name = models.CharField(max_length=255)
    owner_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=500, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Business Metrics
    experience_years = models.PositiveIntegerField(default=1)
    team_size = models.PositiveIntegerField(default=5)
    projects_completed = models.PositiveIntegerField(default=0)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0.00)
    reviews_count = models.PositiveIntegerField(default=0)
    price_starting = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    price_unit = models.CharField(
        max_length=50, default="per project", help_text="e.g. per sqft, per day, per move, per hour"
    )

    about = models.TextField(blank=True)
    services_offered = models.JSONField(default=list, blank=True, help_text="List of service tags")
    working_hours = models.CharField(max_length=100, default="09:00 AM - 05:00 PM")
    business_start_time = models.TimeField(null=True, blank=True, default="09:00:00")
    business_end_time = models.TimeField(null=True, blank=True, default="17:00:00")

    logo = models.ImageField(upload_to="services/logos/", blank=True, null=True)
    cover_image = models.ImageField(upload_to="services/covers/", blank=True, null=True)

    is_verified = models.BooleanField(default=False)
    verification_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending Review"),
            ("approved", "Approved"),
            ("needs_revision", "Needs Revision"),
            ("rejected", "Rejected"),
        ],
        default="pending",
        db_index=True,
        help_text="Admin business onboarding review status",
    )
    admin_remarks = models.TextField(blank=True, default="", help_text="Admin feedback / revision notes")
    rejection_reason = models.TextField(blank=True, default="")
    verified_at = models.DateTimeField(null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    featured_until = models.DateTimeField(
        blank=True,
        null=True,
        db_index=True,
        help_text="Timestamp when provider profile promotion expires",
    )
    featured_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text="Timestamp when provider profile promotion started",
    )
    featured_fee_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        blank=True,
        help_text="Total promotion fee paid for show on top boost",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def office_name(self):
        return self.business_name

    @office_name.setter
    def office_name(self, value):
        self.business_name = value

    @property
    def description(self):
        return self.about

    @description.setter
    def description(self, value):
        self.about = value

    @property
    def weighted_rating(self):
        """
        Bayesian weighted score: (v / (v + m)) * R + (m / (v + m)) * C
        Where:
            v = reviews_count
            m = 3 (minimum reviews threshold weight)
            R = average rating
            C = 4.0 (platform prior mean)
        Returns float between 0.0 and 5.0 (or 0.0 if 0 reviews).
        """
        v = self.reviews_count
        if v == 0:
            return 0.0
        m = 3.0
        c = 4.0
        r = float(self.rating)
        return round((v / (v + m)) * r + (m / (v + m)) * c, 2)

    def recalculate_rating(self):
        """
        Recalculates average rating and reviews count from all approved reviews.
        """
        agg = self.reviews.filter(is_approved=True).aggregate(
            avg_rating=models.Avg("rating"),
            total_reviews=models.Count("id"),
        )
        avg = agg.get("avg_rating")
        total = agg.get("total_reviews") or 0
        self.rating = round(float(avg), 2) if (avg is not None and total > 0) else 0.00
        self.reviews_count = total
        self.save(update_fields=["rating", "reviews_count", "updated_at"])
        return self.rating, self.reviews_count

    class Meta:
        ordering = ["-is_featured", "-featured_at", "-rating", "-created_at"]

    def __str__(self):
        return f"{self.business_name} ({self.get_category_display()}) - {self.city}"


class ServiceProviderKYC(models.Model):
    """Legal & verification details from registration Step 2."""
    provider = models.OneToOneField(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="kyc_details",
    )
    pan_number = models.CharField(max_length=20)
    aadhar_number = models.CharField(max_length=20, blank=True)
    gst_number = models.CharField(max_length=25, blank=True)
    cin_number = models.CharField(max_length=25, blank=True, default="", help_text="Corporate Identification Number (MCA)")
    certificate_number = models.CharField(max_length=100, blank=True, help_text="Trade / Professional License")
    liquor_license_number = models.CharField(max_length=100, blank=True, help_text="For Banquet / Party Halls")
    
    # Specific frontend license fields
    trade_license = models.CharField(max_length=100, blank=True)
    fssai_license = models.CharField(max_length=100, blank=True)
    pollution_control = models.CharField(max_length=100, blank=True)
    liquor_license = models.CharField(max_length=100, blank=True)

    kyc_status = models.CharField(
        max_length=20,
        choices=[("pending", "Pending Review"), ("approved", "Approved"), ("rejected", "Rejected")],
        default="pending",
    )
    admin_remarks = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"KYC: {self.provider.business_name} ({self.kyc_status})"


class VenueHallDetail(models.Model):
    """Special attributes for Marriage & Banquet Halls (Step 3 for Venue providers)."""
    provider = models.OneToOneField(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="hall_details",
    )
    venue_type = models.CharField(max_length=50, blank=True, default="banquet_hall")
    hall_type = models.CharField(max_length=100, default="Banquet Hall")
    hall_capacity = models.PositiveIntegerField(default=500, blank=True, null=True)
    hall_size = models.PositiveIntegerField(default=2500, blank=True, null=True)
    guest_capacity_min = models.PositiveIntegerField(default=50)
    guest_capacity_max = models.PositiveIntegerField(default=500)
    hall_size_sqft = models.PositiveIntegerField(default=2500)
    
    # Pricing
    price_per_day = models.DecimalField(max_digits=12, decimal_places=2, default=25000.00)
    price_per_hour = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, default=0.00)
    price_per_plate_veg = models.DecimalField(max_digits=8, decimal_places=2, default=550.00)
    price_per_plate_non_veg = models.DecimalField(max_digits=8, decimal_places=2, default=750.00)
    advance_booking_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=30.00)
    advance_payment = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, default=0.00)
    
    # Amenity flags (frontend checkboxes)
    parking_available = models.BooleanField(default=False)
    ac_available = models.BooleanField(default=False)
    catering_available = models.BooleanField(default=False)
    decoration_available = models.BooleanField(default=False)
    sound_system = models.BooleanField(default=False)
    projector_available = models.BooleanField(default=False)
    stage_available = models.BooleanField(default=False)
    changing_rooms = models.BooleanField(default=False)
    has_kitchen = models.BooleanField(default=False)

    amenities = models.JSONField(
        default=list, blank=True, help_text="e.g. ['AC', 'AV System', 'CCTV', '24x7 Security', 'Valet Parking']"
    )
    cancellation_policy = models.TextField(blank=True)

    def __str__(self):
        return f"Hall: {self.provider.business_name} (Cap: {self.hall_capacity or self.guest_capacity_max})"


class PortfolioProject(models.Model):
    """Past work portfolio for Architects and Contractors."""
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="portfolio_projects",
    )
    title = models.CharField(max_length=255)
    project_type = models.CharField(max_length=100, default="Residential")
    location = models.CharField(max_length=150, blank=True)
    area_sqft = models.CharField(max_length=100, blank=True)
    budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    completion_year = models.CharField(max_length=10, blank=True)
    image = models.ImageField(upload_to="services/portfolio/", blank=True, null=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} by {self.provider.business_name}"


class ProviderMedia(models.Model):
    """Gallery images for service provider profiles."""
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="media_files",
    )
    image = models.ImageField(upload_to="services/gallery/")
    caption = models.CharField(max_length=255, blank=True)
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Image #{self.id} for {self.provider.business_name}"


class BookingStatus(models.TextChoices):
    NEW = "new", "New Quote Request"
    CONTACTED = "contacted", "Contacted"
    QUOTE_SENT = "quote_sent", "Quote Sent"
    CONFIRMED = "confirmed", "Booking Confirmed"
    COMPLETED = "completed", "Service Completed"
    CANCELLED = "cancelled", "Cancelled"


class ServiceBooking(models.Model):
    """Customer quote request and booking model."""
    booking_id = models.CharField(max_length=20, unique=True, editable=False)
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="bookings",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_bookings",
    )
    customer_name = models.CharField(max_length=150)
    customer_mobile = models.CharField(max_length=20)
    customer_email = models.EmailField(blank=True)
    service_type = models.CharField(max_length=100)
    event_or_move_date = models.DateField(null=True, blank=True)
    guest_count = models.PositiveIntegerField(null=True, blank=True, help_text="For Hall bookings")
    from_location = models.CharField(max_length=255, blank=True, help_text="For Packers & Movers")
    to_location = models.CharField(max_length=255, blank=True, help_text="For Packers & Movers")
    budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    preferred_time_slot = models.CharField(max_length=100, blank=True, default="", help_text="e.g. 09:00 AM - 10:00 AM or 9-10")
    preferred_date = models.DateField(null=True, blank=True)
    service_listing = models.ForeignKey(
        "ProviderServiceListing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bookings",
    )
    venue_space = models.ForeignKey(
        "VenueHallSpace",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bookings",
        help_text="Selected hall/lawn for the venue walkthrough (primary space)",
    )
    venue_spaces = models.ManyToManyField(
        "VenueHallSpace",
        blank=True,
        related_name="multi_space_bookings",
        help_text="Selected halls/lawns booked together for the event",
    )
    event_end_date = models.DateField(
        null=True,
        blank=True,
        help_text="End date for multi-day events",
    )
    is_overnight = models.BooleanField(
        default=False,
        help_text="True if shift crosses midnight into the next morning",
    )
    event_type = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Wedding, Reception, Engagement, Birthday, Corporate, etc.",
    )
    visit_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date buyer plans to physically visit the venue",
    )
    visit_time_slot = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="e.g. 10am-1pm, 11:00 AM, 4:00 PM",
    )
    catering_preference = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="pure_veg, veg_non_veg, own_catering",
    )
    queue_position = models.PositiveIntegerField(
        default=1,
        help_text="Inquiry priority rank for this hall, date and shift (1 = primary lead, 2+ = waitlisted)",
    )
    is_waitlisted = models.BooleanField(
        default=False,
        help_text="True if another active inquiry was already scheduled for this shift before this booking",
    )
    message = models.TextField(help_text="Describe scope, area, budget, timeline")
    status = models.CharField(
        max_length=20,
        choices=BookingStatus.choices,
        default=BookingStatus.NEW,
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.booking_id:
            self.booking_id = generate_booking_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.booking_id} - {self.customer_name} -> {self.provider.business_name}"


class ServiceListingStatus(models.TextChoices):
    PENDING_APPROVAL = "pending_approval", "Pending Approval"
    APPROVED = "approved", "Approved"
    NEEDS_REVISION = "needs_revision", "Needs Revision"
    ACTIVE = "active", "Active"
    REJECTED = "rejected", "Rejected"
    EXPIRED = "expired", "Expired"
    DRAFT = "draft", "Draft"
    INACTIVE = "inactive", "Inactive"


class ProviderServiceListing(models.Model):
    """
    Individual service offering posted by a registered Service Provider.
    Enforces subscription quotas (max_listings) and validity durations (listing_duration_days).
    Requires Admin moderation and approval before becoming public.
    """
    listing_id = models.CharField(max_length=30, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_listings",
    )
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="service_listings",
    )
    title = models.CharField(max_length=255, blank=True, help_text="e.g. Professional Pest Control in Bhubaneswar")
    provider_type = models.CharField(max_length=50, choices=ServiceCategory.choices, default=ServiceCategory.PEST_CONTROL)

    # Auto-populated from profile (customizable per listing)
    business_name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=500, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Services offered in this listing (stored as list of tags in JSON)
    services_offered = models.JSONField(default=list, blank=True, help_text="List of service tags")
    description = models.TextField(blank=True)
    price_starting = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    price_unit = models.CharField(max_length=50, default="per service", blank=True)
    business_start_time = models.TimeField(null=True, blank=True)
    business_end_time = models.TimeField(null=True, blank=True)
    working_hours = models.CharField(max_length=100, blank=True, default="")

    business_image = models.ImageField(upload_to="services/listings/", blank=True, null=True)

    # Venues & Celebrations Specific Fields
    venue_tier = models.CharField(
        max_length=20,
        choices=VenueTier.choices,
        blank=True,
        null=True,
        default=None,
        help_text="Venue category tier: luxury, premium, budget",
    )
    payment_status = models.CharField(
        max_length=25,
        choices=ListingPaymentStatus.choices,
        default=ListingPaymentStatus.UNPAID,
    )
    payment_link = models.URLField(max_length=500, blank=True, default="")
    payment_link_id = models.CharField(max_length=100, blank=True, default="")
    listing_fee_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    # Customer-facing venue-wide pricing & specifications
    advance_booking_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00, blank=True)
    price_per_plate_veg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    price_per_plate_non_veg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    amenities = models.JSONField(default=list, blank=True, help_text="e.g. ['AC', 'Parking', 'Catering', 'Decoration']")
    cancellation_policy = models.TextField(blank=True)
    guest_capacity_min = models.PositiveIntegerField(default=None, blank=True, null=True)
    guest_capacity_max = models.PositiveIntegerField(default=None, blank=True, null=True)

    # Moderation & Lifecycle
    status = models.CharField(
        max_length=25,
        choices=ServiceListingStatus.choices,
        default=ServiceListingStatus.PENDING_APPROVAL,
    )
    is_active = models.BooleanField(default=False, db_index=True)
    rejection_reason = models.TextField(blank=True)
    admin_notes = models.TextField(blank=True)
    admin_feedback = models.JSONField(default=list, blank=True, help_text="Feedback notes from admin when revision requested")
    resubmitted_at = models.DateTimeField(null=True, blank=True)
    revision_requested_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    listing_duration_days = models.PositiveIntegerField(default=60)

    # Plan Selection & Post-Approval Monetization
    selected_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_listings",
    )
    selected_plan_name = models.CharField(max_length=200, blank=True)
    selected_plan_price = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    is_plan_overridden = models.BooleanField(default=False)
    override_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="overridden_service_listings",
    )
    override_plan_name = models.CharField(max_length=200, blank=True, default="")
    override_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    override_gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Configurable GST percentage overridden by admin (inherits plan GST % if null)",
    )
    override_reason = models.TextField(blank=True, default="")
    override_created_at = models.DateTimeField(null=True, blank=True)
    approval_valid_until = models.DateTimeField(null=True, blank=True)
    approval_extensions_count = models.PositiveIntegerField(default=0)
    edit_quota_reset_at = models.DateTimeField(null=True, blank=True)
    user_subscription = models.ForeignKey(
        "Subscriptions.UserSubscription",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_listings",
    )
    requires_payment = models.BooleanField(default=True)

    # Renewal Tracking
    renewed_at = models.DateTimeField(null=True, blank=True)
    renewal_count = models.PositiveIntegerField(default=0)

    # Show on Top Promotion / Boost
    is_featured = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Promoted to top of search and category results",
    )
    featured_until = models.DateTimeField(
        blank=True,
        null=True,
        db_index=True,
        help_text="Timestamp when top promotion expires",
    )
    featured_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text="Timestamp when promotion started",
    )
    featured_fee_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        blank=True,
        help_text="Total promotion fee paid for show on top boost",
    )
    featured_paused_seconds = models.PositiveIntegerField(
        default=0,
        blank=True,
        help_text="Remaining boost seconds frozen while listing is paused",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "-featured_at", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.listing_id:
            self.listing_id = generate_service_listing_id()
        if not self.title:
            category_name = dict(ServiceCategory.choices).get(self.provider_type, self.provider_type)
            self.title = f"{category_name} - {self.business_name} ({self.city})"
        # Auto-sync is_active with status
        if self.status == ServiceListingStatus.ACTIVE:
            self.is_active = True
        elif self.status in (
            ServiceListingStatus.PENDING_APPROVAL,
            ServiceListingStatus.APPROVED,
            ServiceListingStatus.NEEDS_REVISION,
            ServiceListingStatus.REJECTED,
            ServiceListingStatus.EXPIRED,
            ServiceListingStatus.DRAFT,
            ServiceListingStatus.INACTIVE,
        ):
            self.is_active = False

        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            uf = set(update_fields)
            if "status" in uf:
                uf.add("is_active")
                kwargs["update_fields"] = list(uf)
        super().save(*args, **kwargs)

    @property
    def is_live(self):
        if self.status != ServiceListingStatus.ACTIVE:
            return False
        if not self.is_active:
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True

    @property
    def effective_approval_expires_at(self):
        if self.approval_valid_until:
            return self.approval_valid_until
        if not self.approved_at:
            return None
        from datetime import timedelta
        try:
            from Listings.models import ListingLifecycleConfig
            validity_days = getattr(ListingLifecycleConfig.get_config(), "approval_validity_days", 14) or 14
        except Exception:
            validity_days = 14
        return self.approved_at + timedelta(days=validity_days)

    @property
    def is_approval_expired(self):
        if self.status != ServiceListingStatus.APPROVED or self.is_active:
            return False
        if not self.requires_payment or self.payment_status in ("paid", "quota_assigned", "free_trial", "waived", "not_required"):
            return False
        exp = self.effective_approval_expires_at
        return bool(exp and timezone.now() > exp)

    @property
    def approval_validity_remaining_seconds(self):
        exp = self.effective_approval_expires_at
        if not exp or self.status != ServiceListingStatus.APPROVED or self.is_active:
            return 0
        now = timezone.now()
        return max(0, int((exp - now).total_seconds()))

    @property
    def approval_validity_remaining_hours(self):
        return round(self.approval_validity_remaining_seconds / 3600, 1)

    @property
    def can_extend_approval(self):
        if self.status != ServiceListingStatus.APPROVED or self.is_active:
            return False
        has_override = bool(self.is_plan_overridden and (self.override_plan_id or self.override_price is not None))
        return bool(not has_override and (self.approval_extensions_count or 0) < 1)

    @property
    def can_revert_override_to_extend(self):
        if self.status != ServiceListingStatus.APPROVED or self.is_active:
            return False
        has_override = bool(self.is_plan_overridden and (self.override_plan_id or self.override_price is not None))
        return bool(has_override and (self.approval_extensions_count or 0) < 1)

    def delete(self, *args, **kwargs):
        try:
            from Listings.models import PropertyRequest
            from ContentManagement.models import BannerCampaign, BannerQueueStatus
            from django.db.models import Q
            banner_ids = set(PropertyRequest.objects.filter(
                service_listing=self,
                banner_campaign__isnull=False,
            ).values_list("banner_campaign_id", flat=True))

            banners_to_pause = BannerCampaign.objects.filter(
                Q(id__in=banner_ids)
                | Q(target_url__icontains=str(self.listing_id))
                | Q(target_url__icontains=f"/{self.id}")
            ).filter(queue_status__in=[BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED])

            for banner in banners_to_pause:
                banner.queue_status = BannerQueueStatus.PAUSED
                banner.is_active = False
                banner.save(update_fields=["queue_status", "is_active"])
        except Exception:
            pass
        # Deactivate orphaned single-use custom override plan if no other listing uses it
        try:
            if self.override_plan_id:
                ovr_plan = self.override_plan
                if (
                    ovr_plan
                    and getattr(ovr_plan, "is_custom", False)
                    and ovr_plan.target_user_id == self.user_id
                    and not ProviderServiceListing.objects.filter(override_plan_id=ovr_plan.id).exclude(pk=self.pk).exists()
                ):
                    ovr_plan.is_active = False
                    ovr_plan.save(update_fields=["is_active", "updated_at"])
        except Exception:
            pass
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.listing_id}: {self.title} [{self.status}]"


class ProviderServiceListingMedia(models.Model):
    """Gallery images attached to a specific service listing."""
    listing = models.ForeignKey(
        ProviderServiceListing,
        on_delete=models.CASCADE,
        related_name="gallery_images",
    )
    image = models.ImageField(upload_to="services/listing_gallery/")
    caption = models.CharField(max_length=255, blank=True)
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_cover", "-created_at"]

    def __str__(self):
        return f"Image #{self.id} for {self.listing.listing_id}"


class VenueHallSpace(models.Model):
    """
    Individual space/hall configured under a Venue & Celebration service listing.
    e.g. Hall 1, Hall 2, Open Lawn, Grand Ballroom.
    Includes square feet, dynamically calculated/custom price, and available time slots.
    """
    listing = models.ForeignKey(
        ProviderServiceListing,
        on_delete=models.CASCADE,
        related_name="spaces",
    )
    name = models.CharField(max_length=150, help_text="e.g. Hall 1, Main Lawn, Grand Ballroom")
    space_type = models.CharField(max_length=50, blank=True, default="banquet")
    area_sqft = models.PositiveIntegerField(help_text="Area in square feet")
    price = models.DecimalField(max_digits=12, decimal_places=2, help_text="Price dynamically calculated from sqft or custom")
    time_slot = models.CharField(max_length=150, blank=True, default="", help_text="e.g. Morning (8 AM - 3 PM), Evening (5 PM - 11 PM), Full Day")
    time_slots = models.JSONField(
        default=list,
        blank=True,
        help_text="Configured operational shift aliases e.g. ['10-9', '9-12']",
    )
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    guest_capacity_min = models.PositiveIntegerField(default=50, blank=True, null=True)
    guest_capacity_max = models.PositiveIntegerField(default=500, blank=True, null=True)
    turnaround_buffer_minutes = models.PositiveIntegerField(
        default=30,
        blank=True,
        help_text="Turnaround / cleaning buffer in minutes between bookings",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.name} ({self.area_sqft} sqft) - ₹{self.price} - {self.listing.listing_id}"

    @property
    def shifting_time(self) -> str:
        from .utils import format_shift_time_short
        return format_shift_time_short(self.start_time, self.end_time, default=self.time_slot or "10am-1pm")

    @shifting_time.setter
    def shifting_time(self, value):
        from .utils import parse_shift_time_range
        st, et, _, short_val = parse_shift_time_range(value)
        if st:
            self.start_time = st
        if et:
            self.end_time = et
        self.time_slot = short_val or str(value or "")

    @property
    def shiftingTime(self) -> str:
        return self.shifting_time

    @shiftingTime.setter
    def shiftingTime(self, value):
        self.shifting_time = value

    @property
    def shift_time_short(self) -> str:
        return self.shifting_time

    @shift_time_short.setter
    def shift_time_short(self, value):
        self.shifting_time = value

    @property
    def shiftTimeShort(self) -> str:
        return self.shifting_time

    @shiftTimeShort.setter
    def shiftTimeShort(self, value):
        self.shifting_time = value

    def save(self, *args, **kwargs):
        from .utils import parse_shift_time_range, parse_time_value, normalize_space_time_slots
        # Synchronize time_slots and time_slot
        if self.time_slots and isinstance(self.time_slots, list):
            aliases, formatted_labels, shifts_meta = normalize_space_time_slots(self.time_slots)
            self.time_slots = aliases
            if not self.time_slot:
                self.time_slot = ", ".join(aliases)
            if shifts_meta and (not self.start_time or not self.end_time):
                if not self.start_time and shifts_meta[0].get("start_time"):
                    st = parse_time_value(shifts_meta[0]["start_time"], is_end=False)
                    if st:
                        self.start_time = st
                if not self.end_time and shifts_meta[0].get("end_time"):
                    et = parse_time_value(shifts_meta[0]["end_time"], is_end=True)
                    if et:
                        self.end_time = et
        elif self.time_slot:
            aliases, _, _ = normalize_space_time_slots(self.time_slot)
            self.time_slots = aliases

        # If start_time or end_time are missing, parse them from time_slot
        if (not self.start_time or not self.end_time) and self.time_slot:
            st, et, _, _ = parse_shift_time_range(self.time_slot)
            if st and not self.start_time:
                self.start_time = st
            if et and not self.end_time:
                self.end_time = et
        super().save(*args, **kwargs)


class ServiceProviderReview(models.Model):
    """
    Verified customer rating and review for a service provider profile.
    Can be submitted by any customer (BUYER, OWNER, BUILDER, BUILDER_AGENT, or cross-hiring SERVICE_PROVIDER)
    who has booked and completed a service with the provider.
    """
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="reviews",
        help_text="Service provider receiving this review",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_reviews",
        help_text="Authenticated user who booked and took the service",
    )
    booking = models.OneToOneField(
        "ServiceBooking",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="review",
        help_text="Verified completed booking that qualifies this review",
    )
    service_listing = models.ForeignKey(
        "ProviderServiceListing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
        help_text="Specific service listing package if applicable",
    )
    venue_space = models.ForeignKey(
        "VenueHallSpace",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
        help_text="Specific hall or space booked for venue rentals",
    )

    # Categories & Sub-categories snapshot
    category = models.CharField(
        max_length=50,
        blank=True,
        help_text="Primary category (e.g. venue_rental, interior, civil, paint, plumbing, pest_control)",
    )
    subcategory = models.CharField(
        max_length=50,
        blank=True,
        help_text="Granular sub-category (e.g. mandap, banquet, convention, party_hall, open_lawn, termite_control)",
    )
    service_type = models.CharField(
        max_length=150,
        blank=True,
        help_text="Readable service label snapshot from booking",
    )

    # Ratings
    rating = models.DecimalField(
        max_digits=2,
        decimal_places=1,
        validators=[MinValueValidator(1.0), MaxValueValidator(5.0)],
        help_text="Overall star rating between 1.0 and 5.0",
    )
    quality_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Optional quality of work rating (1-5)",
    )
    punctuality_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Optional punctuality & timeline rating (1-5)",
    )
    pricing_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="Optional value for money rating (1-5)",
    )

    title = models.CharField(max_length=150, blank=True, help_text="Short headline for the review")
    comment = models.TextField(help_text="Detailed feedback and customer experience")
    images = models.JSONField(default=list, blank=True, help_text="List of before/after work photo URLs")

    # Status & Moderation
    is_verified_consumer = models.BooleanField(
        default=True,
        help_text="True if review is confirmed by a verified platform booking",
    )
    is_approved = models.BooleanField(
        default=True,
        help_text="Admin approval flag for moderation",
    )

    # Provider Reply
    provider_reply = models.TextField(blank=True, help_text="Provider owner response to customer review")
    provider_replied_at = models.DateTimeField(null=True, blank=True)

    # Audit Trail & Edit Window
    is_edited = models.BooleanField(
        default=False,
        help_text="True if review content or rating was modified after initial posting",
    )
    edited_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when customer last edited this review",
    )

    # Provider Dispute & Moderation Flagging
    is_disputed = models.BooleanField(
        default=False,
        help_text="True if service provider has flagged or disputed this review",
    )
    dispute_reason = models.CharField(
        max_length=50,
        blank=True,
        help_text="Reason code for dispute (e.g. inappropriate_language, fake_customer, extortion)",
    )
    dispute_details = models.TextField(
        blank=True,
        help_text="Provider explanation and supporting context for the dispute",
    )
    disputed_at = models.DateTimeField(null=True, blank=True)
    dispute_status = models.CharField(
        max_length=25,
        default="none",
        choices=[
            ("none", "None"),
            ("pending", "Pending Admin Review"),
            ("upheld", "Upheld (Review Hidden)"),
            ("dismissed", "Dismissed (Review Kept)"),
        ],
        help_text="Admin decision on provider dispute",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Service Provider Review"
        verbose_name_plural = "Service Provider Reviews"

    def __str__(self):
        return f"{self.rating}★ by {self.customer} for {self.provider.business_name} ({self.subcategory or self.category})"





class ServiceListingEditRequestStatus(models.TextChoices):
    PENDING = "pending", "Pending Admin Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    NEEDS_REVISION = "needs_revision", "Needs Revision"
    CANCELLED = "cancelled", "Cancelled by Provider"


class ProviderServiceListingEditRequest(models.Model):
    """
    Stores proposed modifications to an already approved/active service listing.
    Allows moderation of post-approval changes without taking down the live listing.
    """
    listing = models.ForeignKey(
        "ProviderServiceListing",
        on_delete=models.CASCADE,
        related_name="edit_requests",
    )
    provider = models.ForeignKey(
        ServiceProviderProfile,
        on_delete=models.CASCADE,
        related_name="listing_edit_requests",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_listing_edit_requests",
    )
    requested_changes = models.JSONField(
        default=dict,
        blank=True,
        help_text="Dictionary of proposed field changes (e.g. title, price_starting, description)",
    )
    proposed_business_image = models.ImageField(
        upload_to="services/listings/edits/",
        blank=True,
        null=True,
        help_text="Replacement cover/business image if proposed",
    )
    provider_notes = models.TextField(
        blank=True,
        help_text="Reason or notes from provider explaining the edit",
    )
    status = models.CharField(
        max_length=20,
        choices=ServiceListingEditRequestStatus.choices,
        default=ServiceListingEditRequestStatus.PENDING,
        db_index=True,
    )
    admin_remarks = models.TextField(
        blank=True,
        help_text="Feedback or remark provided by admin upon approval or rejection",
    )
    revision_notes = models.TextField(
        blank=True,
        default="",
        help_text="Revision notes provided by admin when requesting edits to the change request",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_listing_edits",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Service Listing Edit Request"
        verbose_name_plural = "Service Listing Edit Requests"
        indexes = [
            models.Index(fields=["listing", "status"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"EditRequest #{self.id} for {self.listing.listing_id} ({self.status})"

    def apply_to_listing(self, admin_user=None, remarks="", override_changes=None):
        """
        Applies requested changes (or admin override changes) to the live ProviderServiceListing.
        Supports listing fields, venue hall spaces, and gallery image additions/deletions atomically.
        """
        from decimal import Decimal, InvalidOperation
        from django.db import transaction
        from django.utils.dateparse import parse_time

        listing = self.listing
        changes = override_changes if override_changes is not None else (self.requested_changes or {})
        allowed_fields = {
            "title", "business_name", "contact_person", "phone", "email",
            "city", "state", "address", "pincode", "services_offered",
            "description", "price_starting", "price_unit", "business_start_time",
            "business_end_time", "working_hours", "venue_tier", "amenities",
            "cancellation_policy", "guest_capacity_min", "guest_capacity_max",
            "advance_booking_percentage",
        }

        def _coerce_value(fname, val):
            if val is None:
                return val
            if fname in ("business_start_time", "business_end_time", "start_time", "end_time") and isinstance(val, str):
                parsed_t = parse_time(val.strip())
                return parsed_t if parsed_t is not None else val
            if fname in ("price_starting", "advance_booking_percentage", "price") and not isinstance(val, Decimal):
                try:
                    return Decimal(str(val))
                except (InvalidOperation, ValueError, TypeError):
                    return val
            return val

        with transaction.atomic():
            update_fields = []
            for field, value in changes.items():
                if field in allowed_fields and hasattr(listing, field):
                    setattr(listing, field, _coerce_value(field, value))
                    update_fields.append(field)

            if self.proposed_business_image:
                listing.business_image = self.proposed_business_image
                update_fields.append("business_image")

            if update_fields:
                if hasattr(listing, "updated_at"):
                    listing.updated_at = timezone.now()
                    update_fields.append("updated_at")
                listing.save(update_fields=list(set(update_fields)))
            else:
                listing.save()

            # 1. Update/Add venue hall spaces
            spaces_data = changes.get("spaces") or changes.get("halls")
            if spaces_data and isinstance(spaces_data, list):
                valid_space_fields = {
                    "name", "space_type", "area_sqft", "price", "time_slot",
                    "time_slots", "start_time", "end_time", "guest_capacity_min",
                    "guest_capacity_max", "turnaround_buffer_minutes", "is_active",
                }
                for s in spaces_data:
                    if not isinstance(s, dict):
                        continue
                    space_id = s.get("id")
                    if space_id:
                        space_obj = listing.spaces.filter(id=space_id).first()
                        if space_obj:
                            for k, v in s.items():
                                if k in valid_space_fields:
                                    setattr(space_obj, k, _coerce_value(k, v))
                            space_obj.save()
                    else:
                        create_kwargs = {k: _coerce_value(k, v) for k, v in s.items() if k in valid_space_fields}
                        create_kwargs["listing"] = listing
                        if "name" not in create_kwargs:
                            create_kwargs["name"] = "Hall Space"
                        if "area_sqft" not in create_kwargs:
                            create_kwargs["area_sqft"] = 1000
                        if "price" not in create_kwargs:
                            create_kwargs["price"] = Decimal("0.00")
                        VenueHallSpace.objects.create(**create_kwargs)

            # 2. Delete specified spaces
            deleted_space_ids = changes.get("deleted_space_ids")
            if deleted_space_ids and isinstance(deleted_space_ids, list):
                listing.spaces.filter(id__in=deleted_space_ids).delete()

            # 3. Add staged gallery images
            for staged in self.staged_gallery_images.all():
                ProviderServiceListingMedia.objects.create(
                    listing=listing,
                    image=staged.image,
                    caption=staged.caption or "",
                )

            # 4. Delete specified gallery images
            deleted_img_ids = changes.get("deleted_gallery_image_ids")
            if deleted_img_ids and isinstance(deleted_img_ids, list):
                listing.gallery_images.filter(id__in=deleted_img_ids).delete()

            save_fields = ["status", "reviewed_by", "reviewed_at", "admin_remarks", "updated_at"]
            if override_changes is not None:
                self.requested_changes = dict(changes)
                save_fields.append("requested_changes")
            self.status = ServiceListingEditRequestStatus.APPROVED
            self.reviewed_by = admin_user
            self.reviewed_at = timezone.now()
            if remarks:
                self.admin_remarks = remarks
            self.save(update_fields=save_fields)

    def reject(self, admin_user=None, remarks=""):
        """Rejects the edit request with admin remarks."""
        self.status = ServiceListingEditRequestStatus.REJECTED
        self.reviewed_by = admin_user
        self.reviewed_at = timezone.now()
        self.admin_remarks = remarks or ""
        self.save(update_fields=["status", "reviewed_by", "reviewed_at", "admin_remarks", "updated_at"])

    def request_revision(self, admin_user=None, notes=""):
        """Requests revision on proposed changes with admin notes."""
        self.status = ServiceListingEditRequestStatus.NEEDS_REVISION
        self.reviewed_by = admin_user
        self.reviewed_at = timezone.now()
        self.revision_notes = notes or ""
        self.admin_remarks = notes or ""
        self.save(update_fields=["status", "reviewed_by", "reviewed_at", "revision_notes", "admin_remarks", "updated_at"])


class ProviderServiceListingEditMedia(models.Model):
    """
    Stores proposed gallery images for an edit request before admin approval.
    """
    edit_request = models.ForeignKey(
        ProviderServiceListingEditRequest,
        on_delete=models.CASCADE,
        related_name="staged_gallery_images",
    )
    image = models.ImageField(upload_to="services/listings/edits/gallery/")
    caption = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Staged Listing Edit Image"
        verbose_name_plural = "Staged Listing Edit Images"

    def __str__(self):
        return f"StagedImage #{self.id} for EditRequest #{self.edit_request_id}"
