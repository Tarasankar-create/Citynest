from decimal import Decimal
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

TRANSACTION_ID_PREFIX = "TXN"
INVOICE_ID_PREFIX = "INV"


class TransactionMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_transaction_monthly_counter",
            )
        ]

    def __str__(self):
        return f"TxnCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_transaction_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = TransactionMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        txn_str = f"{TRANSACTION_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"
        while PaymentTransaction.objects.filter(transaction_id=txn_str).exists():
            counter.last_serial += 1
            counter.save(update_fields=["last_serial", "updated_at"])
            txn_str = f"{TRANSACTION_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"
        return txn_str


class InvoiceMonthlyCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_invoice_monthly_counter",
            )
        ]

    def __str__(self):
        return f"InvoiceCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_invoice_number():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = InvoiceMonthlyCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        inv_str = f"{INVOICE_ID_PREFIX}-{today:%Y%m}-{counter.last_serial:04d}"
        while PaymentTransaction.objects.filter(invoice_number=inv_str).exists():
            counter.last_serial += 1
            counter.save(update_fields=["last_serial", "updated_at"])
            inv_str = f"{INVOICE_ID_PREFIX}-{today:%Y%m}-{counter.last_serial:04d}"
        return inv_str


class PaymentPurpose(models.TextChoices):
    SUBSCRIPTION = "SUBSCRIPTION", "Subscription Plan"
    RENT_AGREEMENT = "RENT_AGREEMENT", "Rent Agreement E-Stamp Duty"
    LISTING_VERIFICATION = "LISTING_VERIFICATION", "Listing Physical Verification Fee"
    BANNER_AD = "BANNER_AD", "Banner Advertisement Campaign"
    SERVICE_BOOKING = "SERVICE_BOOKING", "Service Provider Advance Booking"
    COMMISSION_PAYOUT = "COMMISSION_PAYOUT", "Agent Commission Payout"
    PROPERTY_BOOST = "PROPERTY_BOOST", "Property Show-on-Top Boost"
    SERVICE_BOOST = "SERVICE_BOOST", "Service Listing Show-on-Top Boost"
    SP_PROFILE_BOOST = "SP_PROFILE_BOOST", "Service Provider Profile Boost"
    OTHER = "OTHER", "Other Value-Added Service"


class PaymentStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    SUCCESS = "SUCCESS", "Success / Paid"
    FAILED = "FAILED", "Failed"
    REFUNDED = "REFUNDED", "Refunded"
    CANCELLED = "CANCELLED", "Cancelled"
    EXPIRED = "EXPIRED", "Expired"


class PaymentMethod(models.TextChoices):
    RAZORPAY = "RAZORPAY", "Razorpay (UPI / Card / Netbanking)"
    BANK_TRANSFER = "BANK_TRANSFER", "Direct Bank Transfer (NEFT/RTGS)"
    WALLET = "WALLET", "Wallet / Credits"
    OFFLINE = "OFFLINE", "Offline / Cash"


class PaymentTransaction(models.Model):
    """Platform-wide centralized financial transaction ledger."""
    transaction_id = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_transactions",
    )
    purpose = models.CharField(max_length=40, choices=PaymentPurpose.choices)
    reference_id = models.CharField(
        max_length=100,
        blank=True,
        help_text="Linked entity ID (e.g. plan_id, agreement_id, listing_id, campaign_id)",
    )
    description = models.CharField(max_length=255, blank=True)

    # Financials
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)  # Base Amount
    gst_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)  # Total Paid
    currency = models.CharField(max_length=3, default="INR")

    # Subscription / Plan Metadata for Invoice Grouping
    plan_type = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="Subscription plan type: SUBSCRIPTION, POST_PLAN, SHOW_ON_TOP, VERIFIED_TAG",
    )
    subscription = models.ForeignKey(
        "Subscriptions.UserSubscription",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_transactions",
    )

    # Status & Gateway details
    payment_method = models.CharField(
        max_length=30,
        choices=PaymentMethod.choices,
        default=PaymentMethod.RAZORPAY,
    )
    status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    gateway_order_id = models.CharField(max_length=100, blank=True, null=True)
    gateway_payment_id = models.CharField(max_length=100, blank=True, null=True)
    gateway_signature = models.CharField(max_length=255, blank=True, null=True)
    gateway_response = models.JSONField(default=dict, blank=True)

    # Invoice & Fulfillment
    invoice_number = models.CharField(max_length=50, blank=True, null=True, unique=True)
    is_fulfilled = models.BooleanField(default=False)

    # Refund fields
    is_refunded = models.BooleanField(default=False)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    refund_reason = models.TextField(blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.transaction_id:
            self.transaction_id = generate_transaction_id()
        if not self.total_amount:
            amt = Decimal(str(self.amount or 0))
            gst = Decimal(str(self.gst_amount or 0))
            self.total_amount = amt + gst
        if self.status == PaymentStatus.SUCCESS and not self.invoice_number:
            self.invoice_number = generate_invoice_number()
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = list(set(update_fields) | {"invoice_number"})
        elif not self.invoice_number:
            self.invoice_number = None
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.transaction_id} — {self.user.user_id} — ₹{self.total_amount} ({self.status})"


class PlatformGSTConfig(models.Model):
    """
    Singleton configuration model for platform-wide GST rate and Seller invoice details.
    Updating gst_percentage via Admin GST Config API can automatically sync SubscriptionPlans.
    """
    gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Default platform GST percentage (e.g. 18.00 for 18% GST).",
    )
    apply_to_all_plans = models.BooleanField(
        default=True,
        help_text="When True, updating global GST automatically updates all SubscriptionPlan records.",
    )
    seller_company_name = models.CharField(
        max_length=150,
        default="CityNest Technologies Pvt. Ltd.",
    )
    seller_gstin = models.CharField(
        max_length=30,
        default="21AABCC1234F1Z5",
    )
    seller_address = models.CharField(
        max_length=255,
        default="DLF Cybercity, Patia, Bhubaneswar, Odisha 751024",
    )
    seller_support_email = models.EmailField(
        default="support@citynest.com",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Platform GST Configuration"
        verbose_name_plural = "Platform GST Configuration"

    @classmethod
    def get_config(cls):
        config, _ = cls.objects.get_or_create(
            pk=1,
            defaults={"gst_percentage": Decimal("0.00"), "apply_to_all_plans": True},
        )
        return config

    def save(self, *args, **kwargs):
        is_new = self.pk is None or not PlatformGSTConfig.objects.filter(pk=self.pk).exists()
        old_gst = None
        if not is_new:
            old_gst = PlatformGSTConfig.objects.filter(pk=self.pk).values_list("gst_percentage", flat=True).first()
        super().save(*args, **kwargs)
        if not is_new and self.apply_to_all_plans and old_gst is not None and Decimal(str(old_gst)) != Decimal(str(self.gst_percentage)):
            from Subscriptions.models import SubscriptionPlan
            SubscriptionPlan.objects.all().update(
                gst_percentage=Decimal(str(self.gst_percentage)),
                updated_at=timezone.now(),
            )

    def __str__(self):
        return f"Platform GST Config ({self.gst_percentage}% | {self.seller_gstin})"
