from django.conf import settings
from django.db import models, transaction
from CityNest.storage import private_storage
from django.utils import timezone

RENT_AGREEMENT_PREFIX = "RNT"
SERVICE_REQUEST_PREFIX = "VAS"


class RentAgreementCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_rent_agreement_counter",
            )
        ]


def generate_rent_agreement_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = RentAgreementCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{RENT_AGREEMENT_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class ServiceRequestCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_service_request_counter",
            )
        ]


def generate_service_request_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = ServiceRequestCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{SERVICE_REQUEST_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class RentAgreementStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class RentAgreementRequest(models.Model):
    """Simplified Rent Agreement service request submitted by buyers."""
    agreement_id = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rent_agreements",
    )
    service = models.ForeignKey(
        "Configuration.RentAgreementServiceConfig",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rent_agreement_requests",
    )
    service_name = models.CharField(max_length=150, default="")
    name = models.CharField(max_length=150, default="")
    email = models.EmailField(default="")
    phone_number = models.CharField(max_length=20, default="")
    terms_accepted = models.BooleanField(default=False)
    request_callback = models.BooleanField(default=False)
    status = models.CharField(
        max_length=30,
        choices=RentAgreementStatus.choices,
        default=RentAgreementStatus.PENDING,
    )
    assigned_expert = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_rent_agreements",
        limit_choices_to={"role__in": ["CITY_NEST_AGENT", "ADMIN"]},
    )
    admin_notes = models.TextField(blank=True, default="")
    agreement_pdf = models.FileField(upload_to="agreements/pdf/", storage=private_storage, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.agreement_id:
            self.agreement_id = generate_rent_agreement_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"RentAgreement {self.agreement_id} - {self.service_name} ({self.name})"


class InsurancePolicy(models.Model):
    """Home & Property insurance plans directory."""
    company_name = models.CharField(max_length=255)
    plan_name = models.CharField(max_length=255)
    coverage_type = models.CharField(
        max_length=100,
        help_text="e.g. Building Structure, Household Contents, Comprehensive All-Risk, Landlord Protection",
    )
    claim_settlement_ratio = models.DecimalField(
        max_digits=5, decimal_places=2, default=94.50, help_text="e.g. 94.50%"
    )
    starting_annual_premium = models.DecimalField(max_digits=10, decimal_places=2, default=2499.00)
    max_coverage_amount = models.DecimalField(max_digits=14, decimal_places=2, default=10000000.00)
    features = models.JSONField(default=list, blank=True)
    exclusions = models.JSONField(default=list, blank=True)
    company_logo = models.ImageField(upload_to="insurance/logos/", blank=True, null=True)
    contact_phone = models.CharField(max_length=30, blank=True, default="1800-3009")
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=4.8)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_featured", "-claim_settlement_ratio"]

    def __str__(self):
        return f"{self.plan_name} ({self.company_name})"


class ServiceRequestType(models.TextChoices):
    PROPERTY_VALUATION = "PROPERTY_VALUATION", "Property Valuation"
    LEGAL_SERVICES = "LEGAL_SERVICES", "Legal Services"
    PLAN_APPROVAL = "PLAN_APPROVAL", "Plan Approval"
    INSURANCE_QUOTE = "INSURANCE_QUOTE", "Insurance Quote"
    PARTNER_FOR_SALE = "PARTNER_FOR_SALE", "Partner For Sale"
    INTERIORS_ESTIMATION = "INTERIORS_ESTIMATION", "Interiors Estimation"
    PROPERTY_LISTING = "PROPERTY_LISTING", "Property Listing"
    SELL_OR_RENT = "SELL_OR_RENT", "SELL or RENT"


class ServiceRequestStatus(models.TextChoices):
    NEW = "new", "New Request"
    IN_PROGRESS = "in_progress", "In Progress"
    REPORT_GENERATED = "report_generated", "Report / Proposal Generated"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class ServiceRequest(models.Model):
    """Unified request model for Valuation, Legal, Plan Sanction, Insurance, Partner for Sale, Interiors."""
    request_id = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="value_added_service_requests",
    )
    service_type = models.CharField(max_length=50, choices=ServiceRequestType.choices)
    sub_service_type = models.CharField(
        max_length=150, blank=True, help_text="e.g. Title Verification, Fire NOC, 3BHK Premium Interiors"
    )

    # Client / Business Partner Info
    client_name = models.CharField(max_length=150)
    client_mobile = models.CharField(max_length=20)
    client_email = models.EmailField(blank=True)
    company_name = models.CharField(max_length=200, blank=True, default="")
    partner_type = models.CharField(max_length=100, blank=True, default="")
    experience_years = models.CharField(max_length=50, blank=True, default="")
    city = models.CharField(max_length=100)

    # Property / Project Specs
    property_type = models.CharField(max_length=100, blank=True)
    property_size_sqft = models.CharField(max_length=100, blank=True)
    property_address = models.CharField(max_length=500, blank=True)
    estimated_budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    description = models.TextField(blank=True)
    uploaded_document = models.FileField(upload_to="vas/documents/", storage=private_storage, blank=True, null=True)

    # Additional Parameters (JSON for flexible calculator/request data)
    parameters = models.JSONField(default=dict, blank=True)

    # Fulfillment
    status = models.CharField(
        max_length=30,
        choices=ServiceRequestStatus.choices,
        default=ServiceRequestStatus.NEW,
    )
    assigned_expert = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_vas_requests",
        limit_choices_to={"role__in": ["CITY_NEST_AGENT", "ADMIN"]},
    )
    expert_notes = models.TextField(blank=True)
    report_file = models.FileField(upload_to="vas/reports/", storage=private_storage, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.request_id:
            self.request_id = generate_service_request_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.request_id} - {self.get_service_type_display()} ({self.client_name})"
