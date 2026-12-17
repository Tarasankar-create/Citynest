import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from django.utils.text import slugify

INSURANCE_QUOTE_PREFIX = "INS"


class InsuranceQuoteCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_insurance_quote_counter",
            )
        ]


def generate_insurance_quote_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = InsuranceQuoteCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{INSURANCE_QUOTE_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class InsuranceProvider(models.Model):
    """
    Insurance Provider Company onboarding model (HDFC ERGO, ICICI Lombard, etc.).
    Supports comprehensive nested plans, coverage types, exclusions, highlights, and awards.
    """
    name = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    short_name = models.CharField(max_length=100, blank=True, help_text="e.g. HDFC ERGO")
    logo = models.ImageField(upload_to="insurance/providers/logos/", blank=True, null=True)

    # Classification
    type = models.CharField(max_length=100, default="Home Insurance")
    sub_types = models.JSONField(
        default=list,
        blank=True,
        help_text='List of sub types, e.g. ["Home Insurance", "Fire Insurance", "Flood Cover"]'
    )

    # Company Background
    established = models.PositiveIntegerField(null=True, blank=True, help_text="e.g. 2002")
    headquarters = models.CharField(max_length=255, blank=True, help_text="e.g. Mumbai, Maharashtra")

    # Financial & Policy Metrics
    claim_settlement_ratio = models.DecimalField(
        max_digits=5, decimal_places=2, default=95.00, help_text="e.g. 96.30 (%)"
    )
    premium_min = models.DecimalField(
        max_digits=12, decimal_places=2, default=2500.00, help_text="Minimum starting annual premium in INR"
    )
    premium_max = models.DecimalField(
        max_digits=12, decimal_places=2, default=25000.00, help_text="Maximum annual premium in INR"
    )
    coverage_min = models.DecimalField(
        max_digits=14, decimal_places=2, default=1000000.00, help_text="Minimum coverage sum insured in INR"
    )
    coverage_max = models.DecimalField(
        max_digits=14, decimal_places=2, default=50000000.00, help_text="Maximum coverage sum insured in INR"
    )

    # Descriptions & Verification
    about = models.TextField(blank=True, help_text="Short overview of the insurer")
    long_about = models.TextField(blank=True, help_text="Full background story & corporate history")
    verified = models.BooleanField(default=True)
    featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=4.8)

    # Contact Info
    phone = models.CharField(max_length=50, blank=True, default="1800-2700-700")
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)

    # Structured Lists & Catalogs
    highlights = models.JSONField(
        default=list,
        blank=True,
        help_text='List of bullet points, e.g. ["96.3% Claim Settlement Ratio", "24x7 Claims Support"]'
    )
    plans = models.JSONField(
        default=list,
        blank=True,
        help_text='List of plan dicts: [{"name": "Home Shield Basic", "coverageAmount": "₹10–50 Lakhs", "annualPremium": "₹2,500–₹5,000", "keyFeatures": [...]}]'
    )
    coverage_types = models.JSONField(
        default=list,
        blank=True,
        help_text='List of covered perils: ["Fire & Allied Perils", "Earthquake", "Flood & Cyclone", ...]'
    )
    exclusions = models.JSONField(
        default=list,
        blank=True,
        help_text='List of policy exclusions: ["Wilful Damage", "Wear & Tear", "War & Nuclear Risks", ...]'
    )
    awards = models.JSONField(
        default=list,
        blank=True,
        help_text='List of recognitions: ["Best Home Insurance Provider — BFSI Awards 2023", ...]'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-featured", "-claim_settlement_ratio", "name"]
        verbose_name = "Insurance Provider"
        verbose_name_plural = "Insurance Providers"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.short_name or self.name)
            candidate = base_slug
            idx = 1
            while InsuranceProvider.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base_slug}-{idx}"
                idx += 1
            self.slug = candidate
        if not self.short_name:
            self.short_name = self.name[:50]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.claim_settlement_ratio}% CSR)"


class InsuranceQuoteRequest(models.Model):
    """
    Client quote request or 30-minute callback request for a specific insurance provider & plan.
    """
    REQUEST_TYPE_CHOICES = [
        ("FREE_QUOTE", "Free Insurance Quote"),
        ("CALLBACK_30MIN", "30-Minute Callback Request"),
    ]

    STATUS_CHOICES = [
        ("NEW", "New Request"),
        ("CONTACTED", "Client Contacted"),
        ("QUOTED", "Quote Delivered"),
        ("POLICY_ISSUED", "Policy Issued"),
        ("CLOSED", "Closed / Not Interested"),
    ]

    quote_id = models.CharField(max_length=25, unique=True, editable=False)
    provider = models.ForeignKey(
        InsuranceProvider,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="quotes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="insurance_quotes",
    )

    # Client Info
    client_name = models.CharField(max_length=150)
    client_mobile = models.CharField(max_length=20)
    client_email = models.EmailField(blank=True)

    # Property & Plan Details
    property_type = models.CharField(max_length=100, default="Apartment")
    property_age = models.CharField(max_length=50, blank=True)
    coverage_amount = models.CharField(max_length=100, blank=True)
    plan_name = models.CharField(max_length=150, blank=True)

    # Workflow & Tracking
    request_type = models.CharField(max_length=30, choices=REQUEST_TYPE_CHOICES, default="FREE_QUOTE")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="NEW")
    description = models.TextField(blank=True)
    assigned_expert = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_insurance_quotes",
    )
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Insurance Quote Request"
        verbose_name_plural = "Insurance Quote Requests"

    def save(self, *args, **kwargs):
        if not self.quote_id:
            self.quote_id = generate_insurance_quote_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.quote_id} - {self.client_name} ({self.provider.short_name if self.provider else 'General'})"
