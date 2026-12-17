from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.db import models
from django.utils import timezone

from LoginAccess.models import UserRoles


def calculate_gst_breakdown(base_price, gst_percentage=Decimal("0.00")):
    """Return (base_price, gst_percentage, gst_amount, total_price) quantized to 2 decimals."""
    base = Decimal(str(base_price if base_price is not None else 0)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    gst_pct = Decimal(str(gst_percentage if gst_percentage is not None else 0)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    gst_amt = (base * gst_pct / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    total = (base + gst_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return base, gst_pct, gst_amt, total


class PlanRole(models.TextChoices):
    OWNER = "OWNER", "Owner"
    AGENT = "AGENT", "Agent"
    BUILDER = "BUILDER", "Builder"
    SERVICE_PROVIDER = "SERVICE_PROVIDER", "Service Provider"
    BUYER = "BUYER", "Buyer"


class ServiceProviderType(models.TextChoices):
    INTERIOR_DESIGNER = "Interior Designer", "Interior Designer"
    PAINTING_SERVICE = "Painting Service", "Painting Service"
    CIVIL_CONTRACTOR = "Civil Contractor", "Civil Contractor"
    PLUMBING_SERVICE = "Plumbing Service", "Plumbing Service"
    ELECTRICAL_SERVICE = "Electrical Service", "Electrical Service"
    VENUE_HALL_RENTAL = "Venue / Hall Rental", "Venue / Hall Rental"
    PEST_CONTROL = "Pest Control", "Pest Control"


class BillingCycle(models.TextChoices):
    MONTHLY = "MONTHLY", "Monthly"
    QUARTERLY = "QUARTERLY", "Quarterly (3 Months)"
    HALF_YEARLY = "HALF_YEARLY", "Half Yearly (6 Months)"
    YEARLY = "YEARLY", "Yearly (12 Months)"
    LIFETIME = "LIFETIME", "Lifetime / One-Time"


class PlanType(models.TextChoices):
    SUBSCRIPTION = "SUBSCRIPTION", "Subscription Plan"
    POST_PLAN = "POST_PLAN", "Post Plan"
    SHOW_ON_TOP = "SHOW_ON_TOP", "Show on Top"
    VERIFIED_TAG = "VERIFIED_TAG", "Verified Tag"


class SubscriptionStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    TRIAL = "TRIAL", "Trial"
    EXPIRED = "EXPIRED", "Expired"
    CANCELLED = "CANCELLED", "Cancelled"
    PENDING_PAYMENT = "PENDING_PAYMENT", "Pending Payment"


class SubscriptionPlan(models.Model):
    plan_type = models.CharField(
        max_length=50,
        choices=PlanType.choices,
        default=PlanType.SUBSCRIPTION,
        blank=True,
        help_text="Plan Type: SUBSCRIPTION (Subscription Plan) or POST_PLAN (Post Plan)",
    )
    role_type = models.CharField(
        max_length=50,
        choices=PlanRole.choices,
        default=PlanRole.OWNER,
        blank=True,
        help_text="Target user role (OWNER, AGENT, BUILDER, SERVICE_PROVIDER, BUYER)",
    )
    service_provider_type = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Sub-category for Service Provider role (e.g. Interior Designer, Painting Service)",
    )
    name = models.CharField(max_length=100, default="Subscription Plan", blank=True)
    code = models.SlugField(max_length=120, unique=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, blank=True)
    gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        blank=True,
        help_text="Configurable GST percentage (e.g. 18.00 for 18% GST)",
    )
    currency = models.CharField(max_length=3, default="INR", blank=True)
    billing_cycle = models.CharField(
        max_length=20,
        choices=BillingCycle.choices,
        default=BillingCycle.MONTHLY,
        blank=True,
    )
    duration_days = models.PositiveIntegerField(default=30, blank=True)
    trial_days = models.PositiveIntegerField(default=0, blank=True)

    # Quotas & Limits
    max_listings = models.PositiveIntegerField(
        default=0,
        null=True,
        blank=True,
        help_text="Maximum properties user can list concurrently (999 = Unlimited, 0/null = Not applicable)",
    )
    max_contact_reveals = models.PositiveIntegerField(
        default=999,
        null=True,
        blank=True,
        help_text="Direct owner contact reveals included (999 = Unlimited)",
    )
    listing_duration_days = models.PositiveIntegerField(
        default=60,
        null=True,
        blank=True,
        help_text="Days each property listing remains live before expiry",
    )
    features = models.JSONField(
        default=list,
        blank=True,
        help_text='List of feature bullet points (e.g. ["10 Listings", "20 Verified Listings"])',
    )
    display_order = models.PositiveIntegerField(
        default=1,
        null=True,
        blank=True,
        help_text="Display ordering sequence",
    )
    is_popular = models.BooleanField(default=False, blank=True)
    is_active = models.BooleanField(default=True, blank=True)

    # Personalized / Discounted Plan Targeting
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="custom_subscription_plans",
        help_text="If set, this plan is private and exclusive to this specific user (e.g. custom discounted offer).",
    )
    is_custom = models.BooleanField(
        default=False,
        blank=True,
        help_text="Whether this plan is a custom/private plan tailored for a specific user.",
    )
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Original public price before discount (to display strikethrough price e.g. ₹2,999 -> ₹1,499).",
    )
    discount_label = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Marketing/discount tag (e.g. '50% VIP Discount', 'Special Deal').",
    )
    single_use = models.BooleanField(
        default=True,
        blank=True,
        help_text="If True, auto-deactivates after max_redemptions is reached so discount cannot be reused indefinitely.",
    )
    max_redemptions = models.PositiveIntegerField(
        default=1,
        null=True,
        blank=True,
        help_text="Maximum times this private offer can be redeemed/purchased (default 1).",
    )
    redemption_count = models.PositiveIntegerField(
        default=0,
        blank=True,
        help_text="Number of times this private plan has been purchased/redeemed.",
    )
    offer_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Deadline after which this private offer expires and is hidden from available plans.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "role_type", "price"]

    @property
    def gst_amount(self):
        from Payments.invoice_utils import resolve_effective_gst_percentage
        _, _, gst_amt, _ = calculate_gst_breakdown(self.price, resolve_effective_gst_percentage(plan=self))
        return gst_amt

    @property
    def total_price(self):
        from Payments.invoice_utils import resolve_effective_gst_percentage
        _, _, _, total = calculate_gst_breakdown(self.price, resolve_effective_gst_percentage(plan=self))
        return total

    @property
    def is_offer_valid(self):
        if not self.is_active:
            return False
        if self.offer_expires_at and self.offer_expires_at <= timezone.now():
            return False
        if self.is_custom and self.single_use and self.redemption_count >= (self.max_redemptions or 1):
            return False
        return True

    def save(self, *args, **kwargs):
        if self.target_user:
            self.is_custom = True
        if not self.code:
            from django.utils.text import slugify
            import uuid
            r_name = self.role_type or "plan"
            p_name = self.name or "standard"
            b_cycle = self.billing_cycle or "monthly"
            user_part = f"-{self.target_user.user_id}" if self.target_user and getattr(self.target_user, "user_id", None) else ""
            base = slugify(f"{r_name}-{p_name}{user_part}-{b_cycle}")
            if not base:
                base = f"plan-{uuid.uuid4().hex[:6]}"
            slug = base
            counter = 1
            while SubscriptionPlan.objects.filter(code=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.code = slug
        super().save(*args, **kwargs)

    def __str__(self):
        prov = f" ({self.service_provider_type})" if self.service_provider_type else ""
        cust = f" [Custom for {self.target_user.user_id}]" if self.target_user and getattr(self.target_user, "user_id", None) else ""
        return f"{self.name} [{self.role_type}{prov}]{cust} — ₹{self.price}"


class UserSubscription(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscribers",
    )
    started_at = models.DateTimeField(default=timezone.now, blank=True)
    expires_at = models.DateTimeField(blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.ACTIVE,
        blank=True,
    )
    auto_renew = models.BooleanField(default=False, blank=True)
    razorpay_order_id = models.CharField(max_length=100, blank=True, null=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, null=True)
    payment_link = models.URLField(max_length=500, blank=True, null=True)
    payment_link_id = models.CharField(max_length=100, blank=True, null=True)

    # Snapshotted Quotas & Allowances at time of subscription (Grandfathered values)
    max_listings = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Snapshotted listing quota at time of subscription (999 = Unlimited)",
    )
    max_contact_reveals = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Snapshotted contact reveals allowance at time of subscription (999 = Unlimited)",
    )
    listing_duration_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Snapshotted live listing duration days at time of subscription",
    )
    used_renewal_slots = models.PositiveIntegerField(
        default=0,
        blank=True,
        help_text="Quota slots consumed by renewing listings under this subscription",
    )
    # Snapshotted Pricing & GST Breakdown at time of subscription
    base_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    gst_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_valid(self):
        if self.status != SubscriptionStatus.ACTIVE:
            return False
        if not self.expires_at:
            return True  # Lifetime / perpetual subscription
        return self.expires_at > timezone.now()

    @property
    def days_remaining(self):
        if not self.expires_at:
            return 9999 if self.status == SubscriptionStatus.ACTIVE else 0
        if self.expires_at <= timezone.now():
            return 0
        return (self.expires_at.date() - timezone.now().date()).days

    @property
    def effective_max_listings(self):
        plan_val = self.plan.max_listings if (self.plan and self.plan.max_listings is not None) else None
        snap_val = self.max_listings
        if plan_val == 999 or snap_val == 999:
            return 999
        if snap_val is not None and plan_val is not None:
            return max(snap_val, plan_val)
        return snap_val if snap_val is not None else (plan_val if plan_val is not None else 0)

    @property
    def effective_max_contact_reveals(self):
        plan_val = self.plan.max_contact_reveals if (self.plan and self.plan.max_contact_reveals is not None) else None
        snap_val = self.max_contact_reveals
        if plan_val == 999 or snap_val == 999:
            return 999
        if snap_val is not None and plan_val is not None:
            return max(snap_val, plan_val)
        return snap_val if snap_val is not None else (plan_val if plan_val is not None else 0)

    @property
    def effective_listing_duration_days(self):
        plan_val = self.plan.listing_duration_days if (self.plan and self.plan.listing_duration_days is not None) else None
        snap_val = self.listing_duration_days
        if snap_val is not None and plan_val is not None:
            return max(snap_val, plan_val)
        return snap_val if snap_val is not None else (plan_val if plan_val is not None else 60)

    @property
    def effective_remaining_listings(self):
        from .services import get_user_remaining_listing_slots
        res = get_user_remaining_listing_slots(self.user)
        return res.get("slots_remaining", 0)

    def save(self, *args, **kwargs):
        if self.plan:
            if self.max_listings is None and self.plan.max_listings is not None:
                self.max_listings = self.plan.max_listings
            if self.max_contact_reveals is None and self.plan.max_contact_reveals is not None:
                self.max_contact_reveals = self.plan.max_contact_reveals
            if self.listing_duration_days is None and self.plan.listing_duration_days is not None:
                self.listing_duration_days = self.plan.listing_duration_days
            if self.base_price is None or self.gst_percentage is None or self.gst_amount is None or self.total_price is None:
                from Payments.invoice_utils import resolve_effective_gst_percentage
                b_p, g_pct, g_amt, t_p = calculate_gst_breakdown(
                    self.plan.price, resolve_effective_gst_percentage(plan=self.plan)
                )
                if self.base_price is None:
                    self.base_price = b_p
                if self.gst_percentage is None:
                    self.gst_percentage = g_pct
                if self.gst_amount is None:
                    self.gst_amount = g_amt
                if self.total_price is None:
                    self.total_price = t_p
            if self.plan.billing_cycle == BillingCycle.LIFETIME:
                self.expires_at = None
            elif not self.expires_at:
                dur = self.plan.duration_days or 30
                trial = (self.plan.trial_days or 0) if self.status == SubscriptionStatus.TRIAL else 0
                days = dur + trial
                self.expires_at = timezone.now() + timedelta(days=days)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.user_id} — {self.plan.name} ({self.status})"
