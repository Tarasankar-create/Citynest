import random
import string

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import BaseUserManager, PermissionsMixin
from django.db import models, transaction
from CityNest.storage import private_storage
from django.utils import timezone
from django.utils.crypto import get_random_string


class UserRoles(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    BUYER = "BUYER", "Buyer"
    OWNER = "OWNER", "Owner"
    BUILDER_AGENT = "BUILDER_AGENT", "Builder Agent"
    BUILDER = "BUILDER", "Builder"
    SERVICE_PROVIDER = "SERVICE_PROVIDER", "Service Provider"
    CITY_NEST_AGENT = "CITY_NEST_AGENT", "City Nest Agent"


class PlanTypes(models.TextChoices):
    FREE = "FREE", "Free"
    PAID = "PAID", "Paid"


class VerificationStatus(models.TextChoices):
    UNVERIFIED = "UNVERIFIED", "Unverified"
    PENDING = "PENDING", "Pending"
    VERIFIED = "VERIFIED", "Verified"
    REJECTED = "REJECTED", "Rejected"


class PaymentStatus(models.TextChoices):
    NOT_REQUIRED = "NOT_REQUIRED", "Not Required"
    PENDING = "PENDING", "Pending"
    PAID = "PAID", "Paid"
    FAILED = "FAILED", "Failed"


class JobTypes(models.TextChoices):
    FULL_TIME = "FULL_TIME", "Full-time"
    PART_TIME = "PART_TIME", "Part-time"


class AccountStatus(models.TextChoices):
    ACTIVE = "Active", "Active"
    SUSPENDED = "Suspended", "Suspended"
    BANNED = "Banned", "Banned"


class UserIdMonthlyCounter(models.Model):
    PREFIX_ADMIN = "A"
    PREFIX_BUYER = "BU"
    PREFIX_OWNER = "OW"
    PREFIX_BUILDER_AGENT = "BA"
    PREFIX_BUILDER = "BL"
    PREFIX_SERVICE_PROVIDER = "SP"
    PREFIX_CITY_NEST_AGENT = "CNA"

    PREFIX_CHOICES = [
        (PREFIX_ADMIN, "Admin"),
        (PREFIX_BUYER, "Buyer"),
        (PREFIX_OWNER, "Owner"),
        (PREFIX_BUILDER_AGENT, "Builder Agent"),
        (PREFIX_BUILDER, "Builder"),
        (PREFIX_SERVICE_PROVIDER, "Service Provider"),
        (PREFIX_CITY_NEST_AGENT, "City Nest Agent"),
    ]

    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    prefix = models.CharField(max_length=3, choices=PREFIX_CHOICES)
    last_serial = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["year", "month", "prefix"], name="unique_user_id_monthly_counter"),
        ]
        indexes = [
            models.Index(fields=["year", "month", "prefix"]),
        ]

    def __str__(self):
        return f"UserIdMonthlyCounter({self.prefix} {self.year:04d}-{self.month:02d}: {self.last_serial})"


class AdminManager(BaseUserManager):
    ROLE_PREFIXES = {
        UserRoles.ADMIN: UserIdMonthlyCounter.PREFIX_ADMIN,
        UserRoles.BUYER: UserIdMonthlyCounter.PREFIX_BUYER,
        UserRoles.OWNER: UserIdMonthlyCounter.PREFIX_OWNER,
        UserRoles.BUILDER_AGENT: UserIdMonthlyCounter.PREFIX_BUILDER_AGENT,
        UserRoles.BUILDER: UserIdMonthlyCounter.PREFIX_BUILDER,
        UserRoles.SERVICE_PROVIDER: UserIdMonthlyCounter.PREFIX_SERVICE_PROVIDER,
        UserRoles.CITY_NEST_AGENT: UserIdMonthlyCounter.PREFIX_CITY_NEST_AGENT,
    }

    def create_user(self, name, email=None, mobile_number=None, password=None, **extra_fields):
        if not email and not mobile_number:
            raise ValueError("Either email or mobile number must be set")
        if email:
            email = self.normalize_email(email)

        role = extra_fields.get("role") or UserRoles.BUYER
        if extra_fields.get("is_admin") is True:
            role = UserRoles.ADMIN
            extra_fields["role"] = role

        if mobile_number:
            existing_user = self.model.objects.filter(mobile_number=mobile_number).first()
            if existing_user:
                raise ValueError("This mobile number is already registered.")
        if email and self.model.objects.filter(email=email).exists():
            raise ValueError("This email is already registered.")

        prefix = self.ROLE_PREFIXES.get(role, UserIdMonthlyCounter.PREFIX_BUYER)

        with transaction.atomic():
            today = timezone.now().date()
            counter, _created = UserIdMonthlyCounter.objects.select_for_update().get_or_create(
                year=today.year,
                month=today.month,
                prefix=prefix,
                defaults={"last_serial": 0},
            )
            counter.last_serial = int(counter.last_serial or 0) + 1
            counter.save(update_fields=["last_serial", "updated_at"])

            user_id = f"{prefix}{today:%d%m%y}{counter.last_serial:04d}"
            user = self.model(user_id=user_id, email=email, mobile_number=mobile_number, name=name, **extra_fields)
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.save(using=self._db)
            return user

    def create_superuser(self, name, email=None, mobile_number=None, password=None, **extra_fields):
        extra_fields.setdefault("is_admin", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", UserRoles.ADMIN)
        extra_fields.setdefault("verification_status", VerificationStatus.VERIFIED)
        extra_fields.setdefault("is_verified", True)
        if email:
            extra_fields.setdefault("is_email_verified", True)
        if mobile_number:
            extra_fields.setdefault("is_mobile_verified", True)
        return self.create_user(name, email, mobile_number, password, **extra_fields)


def document_upload_path(instance, filename):
    role = (instance.role or "user").lower()
    return f"user_documents/{role}/{instance.user_id or 'pending'}/{filename}"


def profile_image_upload_path(instance, filename):
    role = (instance.role or "user").lower()
    return f"profile_images/{role}/{instance.user_id or 'pending'}/{filename}"


class Admin(AbstractBaseUser, PermissionsMixin):
    user_id = models.CharField(max_length=20, unique=True, editable=False)
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True, blank=True, null=True)
    mobile_number = models.CharField(max_length=15, unique=True, blank=True, null=True)

    deleted_email = models.EmailField(blank=True, null=True)
    deleted_mobile_number = models.CharField(max_length=15, blank=True, null=True)
    is_verified = models.BooleanField(default=False)
    is_mobile_verified = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    is_admin = models.BooleanField(default=False)
    role = models.CharField(max_length=30, choices=UserRoles.choices, default=UserRoles.BUYER)

    profile_image = models.FileField(upload_to=profile_image_upload_path, blank=True, null=True)

    otp = models.CharField(max_length=6, blank=True, null=True)
    email_otp = models.CharField(max_length=6, blank=True, null=True)
    registered_at = models.DateTimeField(auto_now_add=True)
    email_verification_token = models.CharField(max_length=40, blank=True, null=True)
    verification_expiry = models.DateTimeField(blank=True, null=True)
    password_reset_token = models.CharField(max_length=40, blank=True, null=True)
    password_reset_expiry = models.DateTimeField(blank=True, null=True)
    can_reset_password = models.BooleanField(default=False)

    plan_type = models.CharField(max_length=10, choices=PlanTypes.choices, blank=True, null=True)
    terms_accepted = models.BooleanField(default=False)
    plan_started_at = models.DateTimeField(blank=True, null=True)
    trial_ends_at = models.DateTimeField(blank=True, null=True)
    subscription_ends_at = models.DateTimeField(blank=True, null=True)
    listings_deactivate_at = models.DateTimeField(blank=True, null=True)

    pan_number = models.CharField(max_length=20, blank=True, null=True)
    aadhar_number = models.CharField(max_length=20, blank=True, null=True)
    aadhaar_hash = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    gst_number = models.CharField(max_length=30, blank=True, null=True)
    cin_number = models.CharField(max_length=25, blank=True, null=True, db_index=True)
    rera_number = models.CharField(max_length=50, blank=True, null=True)
    trade = models.CharField(max_length=100, blank=True, null=True)
    license_number = models.CharField(max_length=50, blank=True, null=True)

    electric_bill = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    rera_certificate = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    license_file = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    gst_certificate = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    pan_card = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    aadhar_card = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)
    professional_license = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)

    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
    )
    verification_requested_at = models.DateTimeField(blank=True, null=True)
    verified_at = models.DateTimeField(blank=True, null=True)
    verified_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="verified_users",
    )
    rejection_reason = models.TextField(blank=True, null=True)
    document_feedback = models.JSONField(default=dict, blank=True)

    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.NOT_REQUIRED,
    )
    razorpay_order_id = models.CharField(max_length=100, blank=True, null=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=255, blank=True, null=True)
    payment_link = models.URLField(max_length=500, blank=True, null=True)
    payment_link_id = models.CharField(max_length=100, blank=True, null=True)
    payment_link_created_at = models.DateTimeField(blank=True, null=True)

    date_of_joining = models.DateField(blank=True, null=True)
    job_type = models.CharField(
        max_length=20,
        choices=JobTypes.choices,
        default=JobTypes.FULL_TIME,
        blank=True,
        null=True,
    )
    bio = models.TextField(blank=True, null=True)

    tenant_id = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    fcm_token = models.TextField(blank=True, null=True)

    @property
    def push_token(self):
        return self.fcm_token

    @push_token.setter
    def push_token(self, value):
        self.fcm_token = value

    trade_license = models.FileField(upload_to=document_upload_path, storage=private_storage, blank=True, null=True)

    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
        db_index=True,
    )
    suspension_reason = models.TextField(blank=True, null=True)
    internal_notes = models.JSONField(default=list, blank=True)

    # Notification Preferences (AdminTopbar & Profile Settings)
    email_notifications = models.BooleanField(default=True, help_text="User email notification preference")
    sms_notifications = models.BooleanField(default=False, help_text="User SMS notification preference")
    marketing_emails = models.BooleanField(default=True, help_text="User marketing emails preference")

    # Location & Address
    city = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    locality = models.CharField(max_length=150, blank=True, null=True)
    pincode = models.CharField(max_length=10, blank=True, null=True)
    full_address = models.TextField(blank=True, null=True)
    landmark = models.CharField(max_length=150, blank=True, null=True)

    objects = AdminManager()

    USERNAME_FIELD = "mobile_number"
    REQUIRED_FIELDS = ["name"]

    def __str__(self):
        return self.email or self.mobile_number or f"User {self.user_id}"

    @property
    def full_name(self):
        return self.name

    def has_perm(self, perm, obj=None):
        return self.is_admin or self.is_superuser

    def has_module_perms(self, app_label):
        return self.is_admin or self.is_superuser

    @property
    def is_staff(self):
        return self.is_admin or self.is_superuser

    def generate_otp(self):
        return "".join(random.choices(string.digits, k=6))

    def generate_verification_token(self):
        return get_random_string(40)

    def set_email_verification_token(self):
        self.email_verification_token = self.generate_verification_token()
        self.verification_expiry = timezone.now() + timezone.timedelta(minutes=15)
        self.save(update_fields=["email_verification_token", "verification_expiry"])

    def set_email_otp(self):
        self.email_otp = self.generate_otp()
        self.verification_expiry = timezone.now() + timezone.timedelta(minutes=10)
        self.save(update_fields=["email_otp", "verification_expiry"])

    def set_sms_otp(self):
        self.otp = self.generate_otp()
        self.verification_expiry = timezone.now() + timezone.timedelta(minutes=10)
        self.save(update_fields=["otp", "verification_expiry"])

    def set_login_otp(self):
        code = self.generate_otp()
        self.otp = code
        self.email_otp = code
        self.verification_expiry = timezone.now() + timezone.timedelta(minutes=10)
        self.save(update_fields=["otp", "email_otp", "verification_expiry"])
        return code

    def set_password_reset_token(self):
        self.password_reset_token = self.generate_verification_token()
        self.password_reset_expiry = timezone.now() + timezone.timedelta(hours=1)
        self.save(update_fields=["password_reset_token", "password_reset_expiry"])

    def submit_for_verification(self):
        self.verification_status = VerificationStatus.PENDING
        self.verification_requested_at = timezone.now()
        self.rejection_reason = None
        self.save(update_fields=["verification_status", "verification_requested_at", "rejection_reason"])

    def mark_verified(self, verified_by=None, approve_all_docs=False):
        self.verification_status = VerificationStatus.VERIFIED
        self.is_verified = True
        self.is_active = True
        self.verified_at = timezone.now()
        self.verified_by = verified_by
        self.rejection_reason = None
        if isinstance(self.document_feedback, dict) and self.document_feedback:
            auto_keys = {"pan_number", "aadhar_number", "gst_number", "pan", "aadhar", "gstin", "gst"}
            for doc_key in self.document_feedback:
                if isinstance(self.document_feedback[doc_key], dict):
                    if approve_all_docs or verified_by is not None or doc_key.lower() in auto_keys:
                        self.document_feedback[doc_key]["status"] = "APPROVED"
        self.save(update_fields=["verification_status", "is_verified", "is_active", "verified_at", "verified_by", "rejection_reason", "document_feedback"])

    def mark_rejected(self, reason=None, document_feedback=None):
        self.verification_status = VerificationStatus.REJECTED
        self.is_verified = False
        self.rejection_reason = reason or ""
        if document_feedback and isinstance(document_feedback, dict):
            self.document_feedback = document_feedback
        self.save(update_fields=["verification_status", "is_verified", "rejection_reason", "document_feedback"])

    def mark_revision_requested(self, reason=None, document_feedback=None):
        self.mark_rejected(reason=reason, document_feedback=document_feedback)

    @property
    def is_rera_verified(self):
        """True if user is verified and has an uploaded, non-rejected RERA certificate."""
        if not self.is_verified or self.verification_status != VerificationStatus.VERIFIED:
            return False
        if not (bool(self.rera_number) or bool(self.rera_certificate)):
            return False
        doc_feedback = getattr(self, "document_feedback", {}) or {}
        rera_fb = doc_feedback.get("rera_certificate")
        if isinstance(rera_fb, dict) and rera_fb.get("status") == "REJECTED":
            return False
        return True


class RolePlan(models.Model):
    role = models.CharField(max_length=30, choices=UserRoles.choices)
    plan_type = models.CharField(max_length=10, choices=PlanTypes.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="INR")
    duration_days = models.PositiveIntegerField(default=30)
    trial_days = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "plan_type"], condition=models.Q(is_active=True), name="unique_active_role_plan"),
        ]
        ordering = ["role", "plan_type"]

    def __str__(self):
        return f"{self.role} {self.plan_type} {self.amount} {self.currency}"


class TemporaryUpdate(models.Model):
    FIELD_CHOICES = [
        ("email", "Email"),
        ("mobile_number", "Mobile Number"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    field_name = models.CharField(max_length=50, choices=FIELD_CHOICES)
    new_value = models.CharField(max_length=255)
    otp = models.CharField(max_length=40, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    def is_expired(self):
        if self.expires_at:
            return self.expires_at <= timezone.now()
        return False

    def __str__(self):
        return f"Temporary update for {self.user} - {self.field_name}"


class AgentDeletionLog(models.Model):
    user_id = models.CharField(max_length=20)
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, null=True)
    mobile_number = models.CharField(max_length=15, blank=True, null=True)
    reason = models.CharField(max_length=255)
    notes = models.TextField(blank=True, null=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="deleted_agents_log",
    )
    deleted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-deleted_at"]

    def __str__(self):
        return f"Deletion of {self.name} ({self.user_id}) - {self.reason}"


class AgentAddress(models.Model):
    agent = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="address",
    )
    line1 = models.CharField(max_length=255, help_text="Flat / house no., street")
    line2 = models.CharField(max_length=255, blank=True, default="", help_text="Locality, area")
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pin = models.CharField(max_length=10, help_text="PIN code")
    country = models.CharField(max_length=100, default="India")
    office = models.TextField(blank=True, default="", help_text="Work / office address")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Agent Address"
        verbose_name_plural = "Agent Addresses"

    def __str__(self):
        agent_name = getattr(self.agent, "name", "Agent")
        agent_id = getattr(self.agent, "user_id", "")
        return f"Address of {agent_name} ({agent_id}): {self.city}, {self.state} - {self.pin}"


class AgentProfile(models.Model):
    """Public commercial profile for real estate property agents (BUILDER_AGENT / AGENT)."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agent_profile",
    )
    agency_name = models.CharField(max_length=255, blank=True, default="", help_text="Brokerage / Agency firm name")
    experience_years = models.PositiveIntegerField(default=1)
    license_number = models.CharField(max_length=100, blank=True, default="")
    about = models.TextField(blank=True, default="")
    specialization = models.JSONField(
        default=list,
        blank=True,
        help_text="e.g. ['Residential Apartments', 'Luxury Villas', 'Plots & Land', 'Commercial']",
    )
    operating_localities = models.JSONField(
        default=list,
        blank=True,
        help_text="e.g. ['Patia', 'Saheed Nagar', 'Khandagiri', 'Pahal']",
    )
    deals_closed = models.PositiveIntegerField(default=0)
    is_top_agent = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Featured in the Top Property Agents section on the Buyer Home Page",
    )
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Agent Profile"
        verbose_name_plural = "Agent Profiles"
        ordering = ["-is_top_agent", "display_order", "-created_at"]

    def __str__(self):
        agent_name = getattr(self.user, "name", "Agent")
        return f"{agent_name} ({self.agency_name or 'Independent Agent'})"


class NotificationType(models.TextChoices):
    PROPERTY = "property", "Property"
    APPROVAL = "approval", "Listing Approval"
    LEAD = "lead", "Enquiry / Lead"
    CHAT = "chat", "Chat Message"
    PAYMENT = "payment", "Payment"
    DEAL = "deal", "Commission Deal"
    INSPECTION = "inspection", "Property Inspection"
    SUBSCRIPTION = "subscription", "Subscription Plan"
    LOAN = "loan", "Home Loan"
    INSURANCE = "insurance", "Insurance"
    SERVICE = "service", "Value Added Service"
    SYSTEM = "system", "System Alert"


class DevicePushToken(models.Model):
    """
    Tracks multiple active device push notification sessions (Expo Push Tokens) per user.
    Enables concurrent multi-device push delivery and selective token deactivation on logout.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="device_push_tokens",
    )
    token = models.CharField(max_length=512, unique=True, db_index=True)
    platform = models.CharField(max_length=20, default="android", blank=True)
    device_id = models.CharField(max_length=128, blank=True, null=True, db_index=True)
    device_name = models.CharField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True, db_index=True)
    last_used_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Device Push Token"
        verbose_name_plural = "Device Push Tokens"
        indexes = [
            models.Index(fields=["user", "is_active"]),
        ]

    def __str__(self):
        user_id = getattr(self.user, "user_id", str(self.user_id))
        status = "Active" if self.is_active else "Inactive"
        return f"PushToken({user_id}, {self.platform}, {status}, {self.token[:20]}...)"

    @classmethod
    def register_token(cls, user, token: str, platform: str = "android", device_name: str = "", device_id: str = None):
        """Registers or reassigns an Expo push token to a user session and marks it active."""
        cleaned_token = token.strip()
        obj, _ = cls.objects.update_or_create(
            token=cleaned_token,
            defaults={
                "user": user,
                "platform": platform or "android",
                "device_name": device_name or "",
                "device_id": device_id or None,
                "is_active": True,
            },
        )
        if getattr(user, "fcm_token", None) != cleaned_token:
            user.fcm_token = cleaned_token
            user.save(update_fields=["fcm_token"])
        return obj

    @classmethod
    def deactivate_token(cls, user, token: str = None):
        """Deactivates a specific device push token on logout (or all user tokens if token is None)."""
        if token:
            cleaned = token.strip()
            cls.objects.filter(user=user, token=cleaned).update(is_active=False)
            if getattr(user, "fcm_token", None) == cleaned:
                active_remaining = cls.objects.filter(user=user, is_active=True).first()
                user.fcm_token = active_remaining.token if active_remaining else None
                user.save(update_fields=["fcm_token"])
        else:
            cls.objects.filter(user=user).update(is_active=False)
            user.fcm_token = None
            user.save(update_fields=["fcm_token"])


class InAppNotification(models.Model):
    """
    Centralized in-app notification inbox model powering the top navbar bell dropdown.
    """
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="inbox_notifications",
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=50,
        choices=NotificationType.choices,
        default=NotificationType.SYSTEM,
        db_index=True,
    )
    action_url = models.CharField(max_length=300, blank=True, default="")
    metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text="Optional structured metadata or interactive action options (e.g. Yes/No prompts)",
    )
    is_read = models.BooleanField(default=False, db_index=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "In-App Notification"
        verbose_name_plural = "In-App Notifications"

    def __str__(self):
        recipient_name = getattr(self.recipient, "name", str(self.recipient_id))
        return f"[{self.notification_type}] {self.title} -> {recipient_name} ({'Read' if self.is_read else 'Unread'})"

    @classmethod
    def send_notification(
        cls,
        recipient=None,
        title="",
        message="",
        notification_type=NotificationType.SYSTEM,
        action_url="",
        expires_at=None,
        is_resolved=False,
        send_push=False,
        metadata=None,
        **kwargs,
    ):
        """
        Safely creates an InAppNotification for a given recipient (Admin instance, user_id, or pk).
        If recipient is None, routes to the first active superuser/admin.
        Supports both recipient= and user= keyword arguments.
        Respects user's notification preferences.
        If send_push=True, automatically dispatches an Expo push notification to all active devices of the recipient.
        """
        import logging
        log = logging.getLogger(__name__)
        try:
            from django.contrib.auth import get_user_model
            User = get_user_model()

            actual_user = None
            target = recipient or kwargs.get("user")
            if isinstance(target, User):
                actual_user = target
            elif isinstance(target, int):
                actual_user = User.objects.filter(pk=target).first()
            elif isinstance(target, str):
                actual_user = User.objects.filter(user_id=target).first() or User.objects.filter(email=target).first()

            if not actual_user:
                log.warning("InAppNotification: No suitable recipient found to deliver notification: %s (target=%s)", title, target)
                return None

            # Respect UserNotificationPreference
            try:
                prefs = getattr(actual_user, "notification_preferences", None)
                if not prefs:
                    prefs = UserNotificationPreference.objects.filter(user=actual_user).first()
                if prefs and not prefs.allows("in_app", notification_type):
                    log.info("InAppNotification: suppressed by user preference for user=%s type=%s", actual_user.pk, notification_type)
                    return None
            except Exception:
                pass

            notif = cls.objects.create(
                recipient=actual_user,
                title=title,
                message=message,
                notification_type=notification_type,
                action_url=action_url,
                metadata=metadata or {},
                expires_at=expires_at,
                is_resolved=is_resolved,
            )

            if send_push and actual_user:
                try:
                    from .notifications.fcm import send_expo_push_to_user
                    push_data = {
                        "type": str(notification_type),
                        "action_url": action_url,
                        "id": str(notif.id),
                    }
                    if metadata:
                        push_data["metadata"] = metadata
                    send_expo_push_to_user(
                        user=actual_user,
                        title=title,
                        body=message,
                        data_payload=push_data,
                    )
                except Exception as push_err:
                    log.warning("InAppNotification: push dispatch failed: %s", push_err)

            return notif
        except Exception as exc:
            log.exception("Failed to create InAppNotification: %s", exc)
            return None

    @classmethod
    def broadcast_to_admins(cls, title, message, notification_type=NotificationType.SYSTEM, action_url="", expires_at=None, send_push=False):
        """
        Dispatches an in-app notification to all superusers and admin accounts.
        With send_push=True each admin also gets an Expo push on their active devices.
        """
        import logging
        log = logging.getLogger(__name__)
        try:
            from django.contrib.auth import get_user_model
            from django.db.models import Q
            User = get_user_model()
            admins = User.objects.filter(Q(is_superuser=True) | Q(role__iexact="ADMIN"))
            created = []
            for adm in admins:
                item = cls.send_notification(
                    recipient=adm,
                    title=title,
                    message=message,
                    notification_type=notification_type,
                    action_url=action_url,
                    expires_at=expires_at,
                    send_push=send_push,
                )
                if item:
                    created.append(item)
            return created
        except Exception as exc:
            log.exception("Failed to broadcast in-app notification: %s", exc)
            return []


class UserNotificationPreference(models.Model):
    """
    Granular channel and category preferences for each user.
    Controls delivery across In-App, FCM Push, Email, and SMS.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )

    # Master Channel Toggles
    in_app_enabled = models.BooleanField(default=True)
    push_enabled = models.BooleanField(default=True)
    email_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=True)

    # Category Toggles (Maps to NotificationType)
    property_alerts = models.BooleanField(default=True, help_text="New property matches, price drops, verification")
    lead_alerts = models.BooleanField(default=True, help_text="Buyer enquiries, callbacks, chat requests")
    booking_alerts = models.BooleanField(default=True, help_text="Service bookings, site visits, inspection slots")
    payment_alerts = models.BooleanField(default=True, help_text="Payment receipts, renewal confirmations, boost activations")
    system_alerts = models.BooleanField(default=True, help_text="Security notices, administrative updates")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User Notification Preference"
        verbose_name_plural = "User Notification Preferences"

    def __str__(self):
        user_name = getattr(self.user, "name", str(self.user_id))
        return f"Preferences for {user_name}"

    @classmethod
    def get_preferences_for_user(cls, user):
        """Returns or creates default preferences for a user."""
        prefs, _ = cls.objects.get_or_create(user=user)
        return prefs

    def allows(self, channel: str, notification_type: str = "") -> bool:
        """
        Evaluates whether a notification is permitted for this channel and notification_type.
        """
        # Master channel check
        if channel == "in_app" and not self.in_app_enabled:
            return False
        if channel == "push" and not self.push_enabled:
            return False
        if channel == "email" and not self.email_enabled:
            return False
        if channel == "sms" and not self.sms_enabled:
            return False

        # Category check
        ntype = str(notification_type).lower()
        if ntype in ("lead", "enquiry") and not self.lead_alerts:
            return False
        if ntype in ("payment", "subscription", "deal", "loan", "insurance") and not self.payment_alerts:
            return False
        if ntype in ("property", "approval", "inspection") and not self.property_alerts:
            return False
        if ntype in ("service", "booking") and not self.booking_alerts:
            return False
        if ntype in ("system",) and not self.system_alerts:
            return False

        return True



