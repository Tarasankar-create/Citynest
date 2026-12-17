from django.conf import settings
from django.db import models, transaction
from CityNest.storage import private_storage
from django.utils import timezone
from django.utils.text import slugify

PROJECT_ID_PREFIX = "PRJ"


class ProjectMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_project_monthly_counter",
            )
        ]

    def __str__(self):
        return f"ProjectCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_project_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = ProjectMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{PROJECT_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class BuilderProfile(models.Model):
    """Company / Developer branding profile."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="builder_profile",
    )
    company_name = models.CharField(max_length=255)
    cin_number = models.CharField(max_length=25, blank=True, default="", help_text="Corporate Identification Number (MCA)")
    rera_number = models.CharField(max_length=100, blank=True)
    experience_years = models.PositiveIntegerField(default=0)
    established_year = models.PositiveIntegerField(blank=True, null=True)
    total_projects_completed = models.PositiveIntegerField(default=0)
    ongoing_projects_count = models.PositiveIntegerField(default=0)
    logo = models.ImageField(upload_to="builder/logos/", blank=True, null=True)
    website = models.URLField(blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_mobile = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=500, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    about = models.TextField(blank=True)
    is_verified = models.BooleanField(default=False)
    is_top_builder = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Featured in India's Top Real Estate Builders on the Buyer Home Page",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Display priority order (lower number = higher priority)",
    )
    operating_cities = models.JSONField(
        default=list,
        blank=True,
        help_text="List of cities where developer operates (e.g. ['Bhubaneswar', 'Cuttack', 'Puri'])",
    )
    cover_image = models.ImageField(
        upload_to="builder/covers/",
        blank=True,
        null=True,
        help_text="Cover banner photo for developer showcase page",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Builder Profile"
        verbose_name_plural = "Builder Profiles"
        ordering = ["-is_top_builder", "display_order", "-created_at"]

    def __str__(self):
        return f"{self.company_name} ({self.user.user_id})"


class ProjectType(models.TextChoices):
    RESIDENTIAL = "Residential", "Residential"
    COMMERCIAL = "Commercial", "Commercial"
    MIXED = "Mixed Use", "Mixed Use"
    TOWNSHIP = "Township", "Township"
    APARTMENT = "Apartment", "Apartment"
    VILLA = "Villa", "Villa"
    PLOTTED_SCHEME = "Plotted Scheme", "Plotted Scheme"
    OFFICE_SPACE = "Office Space", "Office Space"
    SHOP = "Shop", "Shop"
    WAREHOUSE = "Warehouse", "Warehouse"
    LAND = "Land", "Land"


class ProjectStatus(models.TextChoices):
    UPCOMING = "Upcoming", "Upcoming / New Launch"
    NEW_LAUNCH = "New Launch", "New Launch"
    UNDER_CONSTRUCTION = "Under Construction", "Under Construction / Ongoing"
    READY_TO_MOVE = "Ready to Move", "Ready to Move"
    COMPLETED = "Completed", "Completed"


class ProjectModerationStatus(models.TextChoices):
    PENDING = "pending", "Pending Approval"
    APPROVED = "approved", "Approved"
    NEEDS_REVISION = "needs_revision", "Needs Revision"
    REJECTED = "rejected", "Rejected"
    FLAGGED = "flagged", "Flagged"


class ProjectAvailabilityStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    ON_HOLD = "on_hold", "Temporary Hold"
    SOLD_OUT = "sold_out", "Sold Out"


class BuilderProject(models.Model):
    """Whole project development entity."""
    project_id = models.CharField(max_length=20, unique=True, editable=False)
    builder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="builder_projects",
    )
    project_name = models.CharField(max_length=255)
    developer_name = models.CharField(max_length=255, blank=True, default="")
    project_sell_type = models.CharField(max_length=50, blank=True, default="New")
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    project_type = models.CharField(
        max_length=100,
        choices=ProjectType.choices,
        default=ProjectType.RESIDENTIAL,
    )
    project_status = models.CharField(
        max_length=50,
        choices=ProjectStatus.choices,
        default=ProjectStatus.UNDER_CONSTRUCTION,
    )
    rera_number = models.CharField(max_length=100, blank=True)
    rera_certificate = models.FileField(
        upload_to="projects/rera_certificates/",
        blank=True,
        null=True,
        help_text="Project-specific RERA registration certificate (PDF/Image)",
    )
    rera_valid_until = models.DateField(
        blank=True,
        null=True,
        help_text="Expiry or validity date of the project's RERA registration",
    )
    is_rera_approved = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True if project RERA document is verified and approved to display 'RERA Approved' badge",
    )
    price = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    price_negotiable = models.BooleanField(default=False)
    min_price = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    max_price = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    total_land_area = models.CharField(max_length=100, blank=True, help_text="e.g. 5.5 Acres")
    total_towers = models.PositiveIntegerField(default=1)
    total_units = models.PositiveIntegerField(default=0)
    available_units = models.PositiveIntegerField(default=0)
    launch_date = models.DateField(blank=True, null=True)
    expected_possession_date = models.DateField(blank=True, null=True)

    # Location
    full_address = models.CharField(max_length=500)
    city = models.CharField(max_length=100)
    locality = models.CharField(max_length=255, blank=True)
    landmark = models.CharField(max_length=255, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    latitude = models.CharField(max_length=50, blank=True, default="")
    longitude = models.CharField(max_length=50, blank=True, default="")

    # Content & Media
    description = models.TextField(blank=True)
    amenities = models.JSONField(default=list, blank=True)
    custom_amenities = models.JSONField(default=list, blank=True)
    brochure = models.FileField(upload_to="projects/brochures/", blank=True, null=True)
    master_plan = models.FileField(upload_to="projects/master_plans/", blank=True, null=True)
    video = models.FileField(upload_to="projects/videos/", blank=True, null=True)
    video_url = models.CharField(max_length=500, blank=True, default="")

    # Specifications payload & verification (Builders do NOT have verified tag; permanently False)
    request_verified_tag = models.BooleanField(default=False, editable=False)
    specs_payload = models.JSONField(default=dict, blank=True)

    # Moderation & Visibility
    moderation_status = models.CharField(
        max_length=20,
        choices=ProjectModerationStatus.choices,
        default=ProjectModerationStatus.PENDING,
    )
    admin_message = models.TextField(blank=True, default="")
    admin_feedback = models.JSONField(default=dict, blank=True)
    rejection_reason = models.TextField(blank=True, default="")
    revision_requested_at = models.DateTimeField(null=True, blank=True)
    resubmitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_extensions_count = models.PositiveIntegerField(default=0, help_text="Number of times approval validity was extended")
    expires_at = models.DateTimeField(null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    availability_status = models.CharField(
        max_length=20,
        choices=ProjectAvailabilityStatus.choices,
        default=ProjectAvailabilityStatus.AVAILABLE,
        db_index=True,
        help_text="Current project availability: available, on_hold, or sold_out",
    )
    sold_out_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the project was marked as sold out",
    )
    availability_hold_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the project was placed on temporary hold due to unanswered 30-day check-ins",
    )
    last_availability_check_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Timestamp of the last 30-day availability check-in notification sent for this project",
    )
    unanswered_availability_checks = models.PositiveIntegerField(
        default=0,
        help_text="Consecutive unanswered 30-day availability check-ins before temporary hold",
    )

    open_for_channel_partners = models.BooleanField(
        default=True,
        db_index=True,
        help_text="If True, verified agents can reference this project for unit listings. If False, requires approved CoBroking partnership.",
    )

    # Subscription & Payment Tracking
    requires_payment = models.BooleanField(default=True)
    payment_status = models.CharField(max_length=20, default="pending")  # not_required, pending, paid
    selected_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="builder_projects",
    )
    selected_plan_name = models.CharField(max_length=255, blank=True, default="")
    selected_plan_price = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, null=True, blank=True)
    user_subscription = models.ForeignKey(
        "Subscriptions.UserSubscription",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="builder_projects",
    )

    # Admin Plan / Price Override
    override_plan = models.ForeignKey(
        "Subscriptions.SubscriptionPlan",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="overridden_builder_projects",
    )
    override_plan_name = models.CharField(max_length=255, blank=True, default="")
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

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def rera_approved(self) -> bool:
        """Returns True only if project has an uploaded RERA certificate, is approved by admin, and not expired."""
        if not (self.is_rera_approved and self.rera_certificate):
            return False
        if self.rera_valid_until and self.rera_valid_until < timezone.now().date():
            return False
        return True

    @property
    def rera_badge(self):
        """Returns 'RERA Approved' badge text if project is RERA verified, else None."""
        return "RERA Approved" if self.rera_approved else None

    @property
    def rera_status(self) -> str:
        """Returns current lifecycle status of project's RERA compliance."""
        if not self.rera_certificate:
            return "NOT_SUBMITTED"
        if self.rera_valid_until and self.rera_valid_until < timezone.now().date():
            return "EXPIRED"
        if self.is_rera_approved:
            return "APPROVED"
        return "UNDER_REVIEW"

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError
        errors = {}
        if self.min_price and self.max_price and self.min_price > self.max_price:
            errors["max_price"] = "Maximum price cannot be less than minimum price."
        if self.min_price and self.min_price < 0:
            errors["min_price"] = "Minimum price cannot be negative."
        if self.max_price and self.max_price < 0:
            errors["max_price"] = "Maximum price cannot be negative."
        if self.launch_date and self.expected_possession_date and self.launch_date > self.expected_possession_date:
            errors["expected_possession_date"] = "Expected possession date cannot be earlier than launch date."
        if self.total_units and self.available_units and self.available_units > self.total_units:
            errors["available_units"] = "Available units cannot exceed total units."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.clean()
        if not self.project_id:
            self.project_id = generate_project_id()
        if not self.slug:
            base_slug = slugify(f"{self.project_name}-{self.city}")
            self.slug = f"{base_slug}-{self.project_id.lower()}"
        if not self.rera_certificate:
            self.is_rera_approved = False
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.project_name} ({self.project_id})"


class ProjectMedia(models.Model):
    """Media gallery for builder projects."""
    project = models.ForeignKey(
        BuilderProject,
        on_delete=models.CASCADE,
        related_name="media_files",
    )
    image = models.ImageField(upload_to="projects/images/")
    caption = models.CharField(max_length=255, blank=True)
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Media #{self.id} for {self.project.project_id}"


class ProjectUnitConfiguration(models.Model):
    """Unit types/configurations available in a project (e.g. 2 BHK, 3 BHK)."""
    project = models.ForeignKey(
        BuilderProject,
        on_delete=models.CASCADE,
        related_name="unit_configurations",
    )
    config_name = models.CharField(max_length=100, help_text="e.g. 2 BHK Luxury, 3 BHK Executive")
    bhk_type = models.CharField(max_length=50, help_text="e.g. 1 BHK, 2 BHK, 3 BHK, Penthouse")
    super_builtup_area = models.CharField(max_length=100, help_text="e.g. 1,250 sqft")
    carpet_area = models.CharField(max_length=100, help_text="e.g. 980 sqft")
    starting_price = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    floor_plan_image = models.FileField(
        upload_to="projects/floor_plans/",
        blank=True,
        null=True,
        help_text="Floor plan or unit layout document (PDF, PNG, JPG, WebP)",
    )
    units_count = models.PositiveIntegerField(default=0)
    units_available = models.PositiveIntegerField(default=0)
    specs_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def floor_plan_url(self):
        if self.floor_plan_image:
            try:
                return self.floor_plan_image.url
            except Exception:
                return str(self.floor_plan_image)
        return ""

    def __str__(self):
        return f"{self.config_name} - {self.project.project_name}"


class InventoryUnitStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    BOOKED = "booked", "Booked"
    BLOCKED = "blocked", "Blocked"
    SOLD = "sold", "Sold"


class ProjectUnitInventory(models.Model):
    """Individual flat/unit inventory tracking (for bulk upload / sales)."""
    project = models.ForeignKey(
        BuilderProject,
        on_delete=models.CASCADE,
        related_name="inventory_units",
    )
    tower = models.CharField(max_length=100, default="Tower A")
    floor_number = models.CharField(max_length=50)
    unit_number = models.CharField(max_length=50)
    bhk_type = models.CharField(max_length=50)
    super_builtup_area = models.CharField(max_length=100, blank=True)
    carpet_area = models.CharField(max_length=100, blank=True)
    price = models.DecimalField(max_digits=14, decimal_places=2)
    facing_direction = models.CharField(max_length=50, blank=True)
    status = models.CharField(
        max_length=20,
        choices=InventoryUnitStatus.choices,
        default=InventoryUnitStatus.AVAILABLE,
    )
    buyer_name = models.CharField(max_length=150, blank=True)
    buyer_contact = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tower", "unit_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "tower", "unit_number"],
                name="unique_project_unit_inventory",
            )
        ]

    def __str__(self):
        return f"{self.project.project_name} - {self.tower} #{self.unit_number} ({self.status})"


class CoBrokingStatus(models.TextChoices):
    PENDING = "pending", "Pending Review"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"


class CoBrokingProject(models.Model):
    """Co-Broking listing & developer onboarding application."""
    initiator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cobroking_requests",
    )
    builder_project = models.ForeignKey(
        BuilderProject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cobroking_requests",
    )
    property_listing = models.ForeignKey(
        "Listings.PropertyListing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cobroking_requests",
    )
    company_name = models.CharField(max_length=255, blank=True)
    contact_person = models.CharField(max_length=150)
    contact_mobile = models.CharField(max_length=20)
    contact_email = models.EmailField(blank=True)
    pan_number = models.CharField(max_length=20, blank=True)
    pan_photo = models.ImageField(upload_to="cobroking/pan/", storage=private_storage, blank=True, null=True)
    company_address = models.CharField(max_length=500, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Project Details
    project_name = models.CharField(max_length=255, blank=True)
    rera_number = models.CharField(max_length=100, blank=True)
    project_type = models.CharField(
        max_length=50,
        choices=ProjectType.choices,
        default=ProjectType.RESIDENTIAL,
    )
    project_location = models.CharField(max_length=255, blank=True, null=True)
    total_land_area = models.CharField(max_length=100, blank=True)
    total_units = models.PositiveIntegerField(default=0)
    price_range = models.CharField(max_length=100, blank=True, null=True)
    expected_launch_date = models.DateField(blank=True, null=True)
    expected_completion_date = models.DateField(blank=True, null=True)
    project_description = models.TextField(blank=True, null=True)

    # Terms & Callback
    callback_requested = models.BooleanField(default=False)
    commission_split_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=2.00, help_text="e.g. 2.00%"
    )
    marketing_support_needed = models.TextField(blank=True)
    brochure_file = models.FileField(upload_to="cobroking/brochures/", blank=True, null=True)

    # Status
    status = models.CharField(
        max_length=20,
        choices=CoBrokingStatus.choices,
        default=CoBrokingStatus.PENDING,
    )
    admin_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        target = self.project_name or (self.property_listing.listing_title if self.property_listing else "Listing")
        owner = self.company_name or self.contact_person
        return f"CoBrok: {target} by {owner} ({self.status})"


class BuilderLeadStatus(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    SITE_VISIT_SCHEDULED = "site_visit_scheduled", "Site Visit Scheduled"
    QUALIFIED = "qualified", "Qualified"
    CLOSED = "closed", "Closed / Booked"
    LOST = "lost", "Lost"


class BuilderLead(models.Model):
    """Customer enquiries / leads generated for a builder project or developer profile."""
    builder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="builder_leads_received",
    )
    project = models.ForeignKey(
        BuilderProject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
    )
    unit_config = models.ForeignKey(
        ProjectUnitConfiguration,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="builder_leads",
    )
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    preferred_bhk = models.CharField(max_length=50, blank=True)
    budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    message = models.TextField(blank=True)
    status = models.CharField(
        max_length=30,
        choices=BuilderLeadStatus.choices,
        default=BuilderLeadStatus.NEW,
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_builder_leads",
        limit_choices_to={"role": "CITY_NEST_AGENT"},
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        target = self.project.project_name if self.project else getattr(self.builder, "name", "Developer")
        return f"Lead: {self.name} for {target} ({self.status})"
