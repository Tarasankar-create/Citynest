from decimal import Decimal
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from django.utils.text import slugify

LOAN_APPLICATION_PREFIX = "HLN"


class LoanCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_loan_application_counter",
            )
        ]


def generate_loan_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = LoanCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{LOAN_APPLICATION_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class BankPartner(models.Model):
    """Bank and NBFC partners listed in Home Loan Offers."""
    bank_name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    bank_code = models.CharField(max_length=20, blank=True, help_text="e.g. HDFC, SBI, ICICI")
    logo = models.ImageField(upload_to="loans/banks/logos/", blank=True, null=True)

    # Core Rates & Terms
    interest_rate_min = models.DecimalField(
        max_digits=5, decimal_places=2, default=8.40, help_text="e.g. 8.40%"
    )
    interest_rate_max = models.DecimalField(
        max_digits=5, decimal_places=2, default=9.25, help_text="e.g. 9.25%"
    )
    processing_fee_text = models.CharField(
        max_length=150, default="0.35% (Max ₹10,000)", help_text="e.g. 0.35% or Nil"
    )
    max_tenure_years = models.PositiveIntegerField(default=30)
    max_loan_amount = models.DecimalField(max_digits=14, decimal_places=2, default=100000000.00)
    avg_processing_days = models.CharField(max_length=50, default="2-4 Days")

    # Eligibility & Docs
    min_cibil_score = models.PositiveIntegerField(default=700)
    min_monthly_income = models.DecimalField(max_digits=10, decimal_places=2, default=25000.00)
    min_age = models.PositiveIntegerField(default=21)
    max_age = models.PositiveIntegerField(default=65)

    special_offers = models.CharField(
        max_length=255, blank=True, help_text="e.g. 0.05% discount for women borrowers"
    )
    features = models.JSONField(default=list, blank=True)
    required_documents = models.JSONField(
        default=list,
        blank=True,
        help_text="e.g. ['Aadhaar/PAN', 'Last 3 months salary slips', '6 months bank statements', 'Sale Agreement']",
    )
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=4.8)
    reviews_count = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "interest_rate_min"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.bank_name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.bank_name} ({self.interest_rate_min}% - {self.interest_rate_max}%)"


class LoanType(models.TextChoices):
    NEW_PURCHASE = "NEW_PURCHASE", "Home / Flat Purchase Loan"
    RESALE = "RESALE", "Resale Property Loan"
    CONSTRUCTION = "CONSTRUCTION", "Plot Purchase & Home Construction"
    BALANCE_TRANSFER = "BALANCE_TRANSFER", "Balance Transfer & Top-Up"
    LOAN_AGAINST_PROPERTY = "LOAN_AGAINST_PROPERTY", "Loan Against Property (LAP)"
    HOME_IMPROVEMENT = "HOME_IMPROVEMENT", "Home Improvement & Renovation"


class LoanProduct(models.Model):
    """Specific loan scheme offered by a bank."""
    bank = models.ForeignKey(BankPartner, on_delete=models.CASCADE, related_name="loan_products")
    product_name = models.CharField(max_length=200)
    loan_type = models.CharField(max_length=50, choices=LoanType.choices, default=LoanType.NEW_PURCHASE)
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, default=8.50)
    processing_fee = models.CharField(max_length=100, blank=True)
    max_ltv_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=80.00, help_text="Loan to value ratio e.g. 80.00%"
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.bank.bank_name} - {self.product_name}"


class EmploymentType(models.TextChoices):
    SALARIED = "Salaried", "Salaried"
    SELF_EMPLOYED_PROFESSIONAL = "Self-Employed Professional", "Self-Employed Professional (Doctor, CA, Lawyer)"
    SELF_EMPLOYED_BUSINESS = "Self-Employed Business", "Self-Employed Business Owner"


class ApplicationStatus(models.TextChoices):
    NEW = "new", "New Application"
    DOCUMENT_COLLECTION = "document_collection", "Document Collection"
    UNDER_REVIEW = "under_review", "Under Bank Review"
    SANCTIONED = "sanctioned", "Loan Sanctioned"
    DISBURSED = "disbursed", "Disbursed"
    REJECTED = "rejected", "Rejected"


class HomeLoanApplication(models.Model):
    """Customer home loan lead and application."""
    application_id = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="home_loan_applications",
    )
    bank = models.ForeignKey(
        BankPartner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applications",
    )
    loan_type = models.CharField(
        max_length=50,
        choices=LoanType.choices,
        default=LoanType.NEW_PURCHASE,
    )

    # Applicant details
    applicant_name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=100)
    gender = models.CharField(max_length=20, blank=True, default="Male")
    employment_type = models.CharField(
        max_length=50,
        choices=EmploymentType.choices,
        default=EmploymentType.SALARIED,
    )
    monthly_income = models.DecimalField(max_digits=12, decimal_places=2)
    existing_emi = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    # Loan specs
    loan_amount_required = models.DecimalField(max_digits=14, decimal_places=2)
    loan_tenure_years = models.PositiveIntegerField(default=20)
    property_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    property_type = models.CharField(max_length=100, blank=True, default="Flat / Apartment")
    property_status = models.CharField(
        max_length=50, default="Selected", help_text="Selected / Identified / Searching"
    )

    # Co-applicant
    has_co_applicant = models.BooleanField(default=False)
    co_applicant_name = models.CharField(max_length=150, blank=True)
    co_applicant_income = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    # Status & Assignment
    status = models.CharField(
        max_length=30,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.NEW,
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_loan_leads",
        limit_choices_to={"role__in": ["CITY_NEST_AGENT", "ADMIN"]},
    )
    sanctioned_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    sanctioned_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.application_id:
            self.application_id = generate_loan_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.application_id} - {self.applicant_name} ({self.get_loan_type_display()})"


class BankListing(models.Model):
    """
    Bank listing created by Admin in CityNest Admin Portal.
    Represents specific bank offerings for different sub-loan types (Flat, Land, Construction, etc.).
    """
    bank_partner = models.ForeignKey(
        BankPartner, on_delete=models.SET_NULL, null=True, blank=True, related_name="admin_listings"
    )
    bank_name = models.CharField(max_length=150)
    loan_type = models.CharField(max_length=50, default="Home Loan")
    sub_loan_type = models.CharField(
        max_length=100,
        help_text="e.g. Flat, Land, New House Construction, Repair & Renovation, Furnishing, Resale House/Flat, Loan against Property, Loan Transfer, Top Up",
    )
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="e.g. 8.50%")
    contact_person = models.CharField(max_length=150, blank=True, null=True)
    mobile_number = models.CharField(max_length=20, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    eligibility = models.TextField(blank=True, null=True)
    document_checklist = models.JSONField(
        default=list,
        blank=True,
        help_text="List of document checklist items, e.g. [{'id': '1', 'name': 'Identity Proof'}]",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        rate_val = Decimal(str(self.interest_rate)) if self.interest_rate is not None else Decimal("8.50")
        self.interest_rate = rate_val
        if not self.bank_partner:
            bp = BankPartner.objects.filter(bank_name__iexact=self.bank_name).first()
            if not bp:
                bp = BankPartner.objects.create(
                    bank_name=self.bank_name,
                    bank_code=self.bank_name[:10].upper().replace(" ", ""),
                    interest_rate_min=rate_val,
                    interest_rate_max=rate_val + Decimal("0.75"),
                    required_documents=[
                        d.get("name", str(d)) if isinstance(d, dict) else str(d)
                        for d in (self.document_checklist or [])
                    ],
                    special_offers=f"Contact: {self.contact_person} ({self.mobile_number})" if self.contact_person else "",
                    is_active=self.is_active,
                )
            else:
                bp.interest_rate_min = rate_val
                bp.is_active = self.is_active
                bp.save(update_fields=["interest_rate_min", "is_active", "updated_at"])
            self.bank_partner = bp
        else:
            self.bank_partner.interest_rate_min = rate_val
            self.bank_partner.save(update_fields=["interest_rate_min", "updated_at"])
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.bank_name} - {self.sub_loan_type} ({self.interest_rate}%)"
