from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

DEAL_ID_PREFIX = "COM"


class CommissionCounter(models.Model):
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["year", "month"],
                name="unique_commission_counter",
            )
        ]

    def __str__(self):
        return f"CommissionCounter({self.year:04d}-{self.month:02d}: {self.last_serial})"


def generate_deal_id():
    today = timezone.now().date()
    with transaction.atomic():
        counter, _ = CommissionCounter.objects.select_for_update().get_or_create(
            year=today.year,
            month=today.month,
            defaults={"last_serial": 0},
        )
        counter.last_serial += 1
        counter.save(update_fields=["last_serial", "updated_at"])
        return f"{DEAL_ID_PREFIX}{today:%d%m%y}{counter.last_serial:04d}"


class DealCategory(models.TextChoices):
    RESIDENTIAL_SALE = "Residential Sale", "Residential Sale"
    RESIDENTIAL_RENT = "Residential Rent", "Residential Rent"
    COMMERCIAL_SALE = "Commercial Sale", "Commercial Sale"
    COMMERCIAL_RENT = "Commercial Rent", "Commercial Rent"
    CO_BROKING = "Co-Broking", "Co-Broking New Projects"
    INSPECTION = "Inspection", "Verified Property Inspection"


class BrokerageConfig(models.Model):
    """Global brokerage settings configurable from ManageCommission admin screen."""
    category = models.CharField(max_length=50, choices=DealCategory.choices, unique=True)
    enable_brokerage = models.BooleanField(default=True)
    brokerage_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=2.00, help_text="e.g. 2.00%"
    )
    buyer_platform_fee = models.DecimalField(
        max_digits=5, decimal_places=2, default=0.50, help_text="Buyer platform fee percentage"
    )
    brokerage_cap = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Max brokerage cap in INR (optional)"
    )
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return f"{self.category}: {self.brokerage_percentage}%"


class RuleScope(models.TextChoices):
    GLOBAL = "global", "Global"
    AGENT = "agent", "Agent"


class CommissionType(models.TextChoices):
    PERCENT = "percent", "Percentage"
    FIXED = "fixed", "Fixed Amount"


class CommissionRule(models.Model):
    """Specific agent or role-based commission split rules."""
    rule_id = models.CharField(max_length=30, unique=True, blank=True, null=True, help_text="e.g. GR001 or AR001")
    scope = models.CharField(max_length=20, choices=RuleScope.choices, default=RuleScope.GLOBAL)
    name = models.CharField(max_length=150, blank=True, default="", help_text="e.g. Senior Agent Sale Tier")
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="custom_commission_rules",
        help_text="Leave blank for global rule applying to all agents",
    )
    category = models.CharField(
        max_length=50,
        choices=DealCategory.choices,
        default=DealCategory.RESIDENTIAL_SALE,
        blank=True,
    )
    commission_type = models.CharField(
        max_length=20,
        choices=CommissionType.choices,
        default=CommissionType.PERCENT,
        help_text="Percentage or Fixed Amount",
    )
    commission_rate_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=2.00, help_text="Total commission % charged (when commission_type is percent)"
    )
    fixed_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Fixed commission amount in INR (when commission_type is fixed)"
    )
    agent_split_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=70.00, help_text="Agent share of the commission e.g. 70%"
    )
    platform_split_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=30.00, help_text="Platform share of commission e.g. 30%"
    )
    min_deal_value = models.DecimalField(max_digits=14, decimal_places=2, default=0.00)
    max_cap_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    effective_from = models.DateField(default=timezone.localdate)
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.agent:
            self.scope = RuleScope.AGENT
        else:
            self.scope = RuleScope.GLOBAL

        if not self.rule_id:
            today = timezone.now().date()
            prefix = "AR" if self.agent else "GR"
            count = CommissionRule.objects.filter(scope=self.scope).count() + 1
            candidate = f"{prefix}{count:03d}"
            if CommissionRule.objects.filter(rule_id=candidate).exists():
                candidate = f"{prefix}{today:%d%m%y}{timezone.now().microsecond:04d}"
            self.rule_id = candidate

        if not self.name:
            rate_desc = f"{self.commission_rate_percentage}%" if self.commission_type == CommissionType.PERCENT else f"Rs. {self.fixed_amount or 0}"
            if self.scope == RuleScope.AGENT and self.agent:
                agent_label = getattr(self.agent, "name", None) or getattr(self.agent, "user_id", "Agent")
                self.name = f"Agent Rule - {agent_label} ({rate_desc})"
            else:
                self.name = f"Global Rule ({rate_desc})"

        super().save(*args, **kwargs)

    def __str__(self):
        target = getattr(self.agent, "name", None) or getattr(self.agent, "user_id", "Agent") if self.agent else "Global"
        rate_desc = f"{self.commission_rate_percentage}%" if self.commission_type == CommissionType.PERCENT else f"Rs. {self.fixed_amount}"
        return f"[{self.rule_id or 'No ID'}] {self.name} ({target} - {rate_desc})"


class DealStatus(models.TextChoices):
    PENDING = "pending", "Pending Approval"
    APPROVED = "approved", "Approved"
    PAID = "paid", "Paid"
    CANCELLED = "cancelled", "Cancelled"


class CommissionDeal(models.Model):
    """Deal transaction ledger for property sales, rentals, and builder co-broking."""
    deal_id = models.CharField(max_length=20, unique=True, editable=False)
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="commission_deals",
        limit_choices_to={"role__in": ["CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT", "ADMIN"]},
    )
    category = models.CharField(max_length=50, choices=DealCategory.choices)
    listing_id = models.CharField(max_length=50, blank=True, help_text="e.g. LST0809260001 or PRJ0809260001")
    property_title = models.CharField(max_length=255)
    city = models.CharField(max_length=100, blank=True)

    # Party details
    client_name = models.CharField(max_length=150)
    client_mobile = models.CharField(max_length=20)
    seller_name = models.CharField(max_length=150, blank=True)

    # Financials
    deal_value = models.DecimalField(max_digits=14, decimal_places=2)
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="Commission rate % applied")
    total_commission = models.DecimalField(max_digits=14, decimal_places=2)
    agent_payout = models.DecimalField(max_digits=14, decimal_places=2, help_text="Amount owed to agent")
    platform_revenue = models.DecimalField(max_digits=14, decimal_places=2, help_text="CityNest revenue")

    # GST on Brokerage Invoiced to Client (18% under Indian GST Law)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=18.00, help_text="GST % charged on brokerage")
    gst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0.00, help_text="GST amount in INR")
    total_receivable = models.DecimalField(max_digits=14, decimal_places=2, default=0.00, help_text="Total commission + GST billed to client")

    deal_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=20,
        choices=DealStatus.choices,
        default=DealStatus.PENDING,
    )
    invoice_number = models.CharField(max_length=50, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-deal_date", "-created_at"]

    def save(self, *args, **kwargs):
        from decimal import Decimal
        if not self.deal_id:
            self.deal_id = generate_deal_id()
        if not self.invoice_number:
            self.invoice_number = f"INV-{self.deal_id}"
        if self.deal_value and self.total_commission is not None and self.commission_rate is None:
            self.commission_rate = ((Decimal(str(self.total_commission)) / Decimal(str(self.deal_value))) * Decimal("100")).quantize(Decimal("0.01"))
        if self.total_commission is not None:
            gst_pct = Decimal(str(self.gst_rate)) if self.gst_rate is not None else Decimal("18.00")
            total_comm = Decimal(str(self.total_commission))
            self.gst_amount = (total_comm * (gst_pct / Decimal("100"))).quantize(Decimal("0.01"))
            self.total_receivable = (total_comm + self.gst_amount).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)

    def __str__(self):
        agent_name = getattr(self.agent, "name", None) or getattr(self.agent, "user_id", "Agent")
        return f"{self.deal_id} - {agent_name} (Rs. {self.deal_value:,.2f})"


class PayoutStatus(models.TextChoices):
    REQUESTED = "requested", "Requested"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    REVERSED = "reversed", "Reversed"


class PayoutPaymentMethod(models.TextChoices):
    BANK_TRANSFER = "bank_transfer", "NEFT / RTGS / IMPS"
    UPI = "upi", "UPI"
    RAZORPAY_PAYOUT = "razorpay_payout", "RazorpayX Payout"
    CHEQUE = "cheque", "Cheque"


class AgentPayout(models.Model):
    """Disbursements / Payouts made to agents."""
    payout_id = models.CharField(max_length=30, unique=True, editable=False)
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="agent_payouts",
    )
    deals = models.ManyToManyField(CommissionDeal, related_name="payout_records", blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, help_text="Net amount disbursed")

    # Tax Withholding (TDS) & Gross Financials (Section 194H)
    gross_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, help_text="Gross commission earned before TDS")
    tds_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=5.00, help_text="TDS % (default 5.00%)")
    tds_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0.00, help_text="TDS withheld")
    net_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, help_text="Net amount payable after TDS")

    # Beneficiary Banking & UPI Details
    beneficiary_name = models.CharField(max_length=150, blank=True)
    bank_account_number = models.CharField(max_length=50, blank=True)
    bank_ifsc = models.CharField(max_length=20, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)

    payment_method = models.CharField(
        max_length=30,
        choices=PayoutPaymentMethod.choices,
        default=PayoutPaymentMethod.BANK_TRANSFER,
    )
    transaction_reference = models.CharField(max_length=100, blank=True, help_text="UTR / Ref Number")
    status = models.CharField(
        max_length=20,
        choices=PayoutStatus.choices,
        default=PayoutStatus.COMPLETED,
    )
    paid_at = models.DateTimeField(default=timezone.now)
    remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-paid_at"]

    def save(self, *args, **kwargs):
        from decimal import Decimal
        if self.gross_amount is not None:
            gross = Decimal(str(self.gross_amount))
            tds_pct = Decimal(str(self.tds_percentage)) if self.tds_percentage is not None else Decimal("0.00")
            self.tds_amount = (gross * (tds_pct / Decimal("100"))).quantize(Decimal("0.01"))
            self.net_amount = (gross - self.tds_amount).quantize(Decimal("0.01"))
            self.amount = self.net_amount
        elif self.amount is not None and self.gross_amount is None:
            amt = Decimal(str(self.amount))
            self.gross_amount = amt
            self.net_amount = amt
            self.tds_amount = Decimal("0.00")

        if not self.payout_id:
            import uuid
            today = timezone.now().date()
            unique_hex = uuid.uuid4().hex[:6].upper()
            self.payout_id = f"PAY{today:%d%m%y}{unique_hex}"
        super().save(*args, **kwargs)

    def __str__(self):
        try:
            agent_name = getattr(self.agent, "name", None) or getattr(self.agent, "user_id", "Agent")
        except Exception:
            agent_name = "Agent"
        amount_display = f"{self.amount:,.2f}" if self.amount is not None else "0.00"
        return f"Payout {self.payout_id}: Rs. {amount_display} to {agent_name}"


class AgentBankProfile(models.Model):
    """Saved default banking and payout details for an Agent."""
    agent = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="commission_bank_profile",
    )
    beneficiary_name = models.CharField(max_length=150)
    bank_account_number = models.CharField(max_length=50)
    bank_ifsc = models.CharField(max_length=20)
    bank_name = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)
    pan_number = models.CharField(max_length=20, blank=True, help_text="Agent PAN for Section 194H TDS compliance")
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        last_digits = self.bank_account_number[-4:] if len(self.bank_account_number) >= 4 else self.bank_account_number
        return f"{self.agent.name} - {self.bank_name or 'Bank'} (*{last_digits})"
