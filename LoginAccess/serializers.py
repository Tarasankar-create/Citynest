import datetime
import logging
import re

from django.utils import timezone
from rest_framework import serializers

logger = logging.getLogger(__name__)

from .models import (
    AccountStatus,
    Admin,
    AgentAddress,
    AgentDeletionLog,
    InAppNotification,
    JobTypes,
    PaymentStatus,
    PlanTypes,
    RolePlan,
    TemporaryUpdate,
    UserRoles,
    VerificationStatus,
)
from .services import apply_plan_dates, create_user_subscription_record, get_active_role_plan


MAX_UPLOAD_SIZE = 5 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}

ROLE_ALIASES = {
    "BUYER": UserRoles.BUYER,
    "OWNER": UserRoles.OWNER,
    "AGENT": UserRoles.BUILDER_AGENT,
    "BUILDER AGENT": UserRoles.BUILDER_AGENT,
    "BUILDER_AGENT": UserRoles.BUILDER_AGENT,
    "BUILDER": UserRoles.BUILDER,
    "SERVICE PROVIDER": UserRoles.SERVICE_PROVIDER,
    "SERVICE_PROVIDER": UserRoles.SERVICE_PROVIDER,
    "CITY NEST AGENT": UserRoles.CITY_NEST_AGENT,
    "CITY_NEST_AGENT": UserRoles.CITY_NEST_AGENT,
    "FIELD AGENT": UserRoles.CITY_NEST_AGENT,
    "FIELD_AGENT": UserRoles.CITY_NEST_AGENT,
}

ROLE_REQUIREMENTS = {
    UserRoles.BUYER: {
        "fields": ["plan_type"],
        "terms": True,
        "files": [],
    },
    UserRoles.OWNER: {
        "fields": ["pan_number", "aadhar_number"],
        "terms": True,
        "files": [],
    },
    UserRoles.BUILDER_AGENT: {
        "fields": ["pan_number", "aadhar_number", "gst_number"],
        "terms": True,
        "files": [],
    },
    UserRoles.BUILDER: {
        "fields": ["pan_number", "aadhar_number", "gst_number"],
        "terms": True,
        "files": [],
    },
    UserRoles.SERVICE_PROVIDER: {
        "fields": ["pan_number", "aadhar_number", "gst_number"],
        "terms": False,
        "files": [],
    },
    UserRoles.CITY_NEST_AGENT: {
        "fields": ["pan_number", "aadhar_number"],
        "terms": False,
        "files": [],
    },
}


def normalize_role(value):
    key = str(value or "").strip().upper().replace("-", " ")
    key = " ".join(key.split())
    role = ROLE_ALIASES.get(key)
    if not role:
        raise serializers.ValidationError("Invalid role")
    return role


def validate_upload(file_obj):
    if not file_obj:
        return
    filename = file_obj.name.lower()
    extension = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise serializers.ValidationError("Only PDF, JPG, PNG, and WebP files are allowed")
    if file_obj.size > MAX_UPLOAD_SIZE:
        raise serializers.ValidationError("File size must be 5MB or less")


def validate_rera_format(val):
    if not val:
        return ""
    v_str = str(val).strip().upper()
    if not v_str:
        return ""
    if v_str in ("NA", "N/A", "NONE", "NULL", "123", "NIL", "TEST"):
        raise serializers.ValidationError("Please provide a valid RERA registration number.")
    if len(v_str) < 5:
        raise serializers.ValidationError("RERA registration number must be at least 5 characters.")
    if not re.match(r"^[A-Z0-9/\-_ ]{5,60}$", v_str):
        raise serializers.ValidationError("RERA number contains invalid characters. Use letters, numbers, and standard delimiters (-, /, _).")
    return v_str


def parse_date_flexible(val):
    if not val:
        return None
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val if isinstance(val, datetime.date) else val.date()
    val_str = str(val).strip()
    if not val_str:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(val_str, fmt).date()
        except ValueError:
            continue
    try:
        from django.utils.dateparse import parse_date
        return parse_date(val_str)
    except Exception:
        return None


def normalize_job_type(val):
    if not val:
        return JobTypes.FULL_TIME
    clean = str(val).strip().upper().replace(" ", "_").replace("-", "_")
    if "PART" in clean:
        return JobTypes.PART_TIME
    return JobTypes.FULL_TIME


class RolePlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = RolePlan
        fields = ["id", "role", "plan_type", "amount", "currency", "duration_days", "trial_days", "is_active"]


class AdminSerializer(serializers.ModelSerializer):
    name = serializers.CharField(required=False)
    full_name = serializers.CharField(source="name", required=False, write_only=True)
    role = serializers.CharField(required=True)
    plan_id = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    planId = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    plan_type = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    planType = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)
    razorpay_order = serializers.SerializerMethodField(read_only=True)
    selected_plan = serializers.SerializerMethodField(read_only=True)
    profile_image_url = serializers.SerializerMethodField()
    gst_certificate_url = serializers.SerializerMethodField()
    pan_card_url = serializers.SerializerMethodField()
    aadhar_card_url = serializers.SerializerMethodField()
    professional_license_url = serializers.SerializerMethodField()

    class Meta:
        model = Admin
        fields = [
            "user_id",
            "name",
            "full_name",
            "email",
            "mobile_number",
            "password",
            "role",
            "plan_id",
            "planId",
            "plan_type",
            "planType",
            "terms_accepted",
            "profile_image",
            "profile_image_url",
            "pan_number",
            "aadhar_number",
            "gst_number",
            "cin_number",
            "rera_number",
            "trade",
            "license_number",
            "date_of_joining",
            "job_type",
            "bio",
            "electric_bill",
            "rera_certificate",
            "license_file",
            "gst_certificate",
            "gst_certificate_url",
            "pan_card",
            "pan_card_url",
            "aadhar_card",
            "aadhar_card_url",
            "professional_license",
            "professional_license_url",
            "verification_status",
            "payment_status",
            "trial_ends_at",
            "subscription_ends_at",
            "listings_deactivate_at",
            "razorpay_order_id",
            "razorpay_order",
            "selected_plan",
            "registered_at",
        ]
        read_only_fields = [
            "user_id",
            "verification_status",
            "payment_status",
            "trial_ends_at",
            "subscription_ends_at",
            "listings_deactivate_at",
            "razorpay_order_id",
            "razorpay_order",
            "selected_plan",
            "registered_at",
            "gst_certificate_url",
            "pan_card_url",
            "aadhar_card_url",
            "professional_license_url",
        ]
        extra_kwargs = {
            "password": {"write_only": True, "required": False, "allow_null": True, "allow_blank": True},
            "mobile_number": {"validators": []},
            "email": {"validators": []},
        }

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        alias_map = {
            "fullName": "name",
            "full_name": "name",
            "mobile": "mobile_number",
            "mobileNumber": "mobile_number",
            "phone": "mobile_number",
            "planId": "plan_id",
            "planType": "plan_type",
            "subscriptionPlan": "subscription_plan",
            "subscription_plan": "subscription_plan",
            "plan": "subscription_plan",
            "planName": "plan_name",
            "plan_name": "plan_name",
            "panCard": "pan_card",
            "pancard": "pan_card",
            "pan_card": "pan_card",
            "aadharCard": "aadhar_card",
            "adharcard": "aadhar_card",
            "adharCard": "aadhar_card",
            "adhar_card": "aadhar_card",
            "adhaar_card": "aadhar_card",
            "adhaarCard": "aadhar_card",
            "panNumber": "pan_number",
            "pannumber": "pan_number",
            "aadharNumber": "aadhar_number",
            "aadharnumber": "aadhar_number",
            "adharNumber": "aadhar_number",
            "adharnumber": "aadhar_number",
            "adhar_number": "aadhar_number",
            "adhaar_number": "aadhar_number",
            "adhaarNumber": "aadhar_number",
            "electricBill": "electric_bill",
            "electric_bill": "electric_bill",
            "reraCertificate": "rera_certificate",
            "rera_certificate": "rera_certificate",
            "tradeLicense": "trade_license",
            "trade_license": "trade_license",
            "gstCertificate": "gst_certificate",
            "gst_certificate": "gst_certificate",
            "gstNumber": "gst_number",
            "gst_number": "gst_number",
            "cinNumber": "cin_number",
            "cinnumber": "cin_number",
            "cin_number": "cin_number",
            "reraNumber": "rera_number",
            "rera_number": "rera_number",
            "professionalLicense": "professional_license",
            "professional_license": "professional_license",
            "licenseNumber": "license_number",
            "license_number": "license_number",
            "profilePhoto": "profile_image",
            "profileImage": "profile_image",
            "avatar": "profile_image",
        }
        for alias, target in alias_map.items():
            if alias in data and target not in data:
                data[target] = data[alias]
        return super().to_internal_value(data)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        pan_url = self._file_url(instance.pan_card)
        aadhar_url = self._file_url(instance.aadhar_card)
        if pan_url:
            ret["pan_card"] = pan_url
            ret["pan_card_url"] = pan_url
        if aadhar_url:
            ret["aadhar_card"] = aadhar_url
            ret["aadhar_card_url"] = aadhar_url

        # Essential plan info for the registered user
        role_plan = getattr(instance, "_role_plan", None)
        if not role_plan:
            try:
                from Subscriptions.models import UserSubscription
                sub = UserSubscription.objects.select_related("plan").filter(user=instance).order_by("-id").first()
                if sub and sub.plan:
                    role_plan = sub.plan
            except Exception:
                pass

        if role_plan:
            clean_plan = role_plan.name.strip()
            if clean_plan.lower().endswith(" plan") and len(clean_plan) > 5:
                clean_plan = clean_plan[:-5].strip()
            ret["plan"] = clean_plan
            ret["plan_name"] = role_plan.name
            ret["subscription_plan"] = role_plan.name
        elif instance.plan_type:
            p_name = instance.plan_type.title()
            ret["plan"] = p_name
            ret["plan_name"] = p_name
            ret["subscription_plan"] = p_name
        else:
            ret["plan"] = None
            ret["plan_name"] = None
            ret["subscription_plan"] = None

        return ret

    def _file_url(self, file_field):
        if file_field:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(file_field.url)
            return file_field.url
        return ""

    def get_profile_image_url(self, obj):
        return self._file_url(obj.profile_image)

    def get_gst_certificate_url(self, obj):
        return self._file_url(obj.gst_certificate)

    def get_pan_card_url(self, obj):
        return self._file_url(obj.pan_card)

    def get_aadhar_card_url(self, obj):
        return self._file_url(obj.aadhar_card)

    def get_professional_license_url(self, obj):
        return self._file_url(obj.professional_license or obj.license_file)

    def get_razorpay_order(self, obj):
        return getattr(obj, "_razorpay_order", None)

    def get_selected_plan(self, obj):
        role_plan = getattr(obj, "_role_plan", None)
        if not role_plan:
            try:
                from Subscriptions.models import UserSubscription
                sub = UserSubscription.objects.select_related("plan").filter(user=obj).order_by("-id").first()
                if sub and sub.plan:
                    role_plan = sub.plan
            except Exception:
                pass
        if role_plan:
            try:
                from Subscriptions.serializers import SubscriptionPlanSerializer
                return SubscriptionPlanSerializer(role_plan).data
            except Exception:
                pass
        return None

    def validate_role(self, value):
        role = normalize_role(value)
        if role == UserRoles.CITY_NEST_AGENT:
            raise serializers.ValidationError("CITY_NEST_AGENT can only be created by admin")
        return role

    def validate(self, data):
        if data.get("is_admin"):
            raise serializers.ValidationError({"is_admin": "Registration through this endpoint is not allowed."})

        if data.get("full_name") and not data.get("name"):
            data["name"] = data.pop("full_name")

        errors = {}
        for field in ["name", "mobile_number", "email", "role"]:
            if not data.get(field):
                errors[field] = "This field is required."

        role = data.get("role")

        # Resolve plan_id or plan identifier from all common alias keys
        plan_id = data.get("plan_id") or data.get("planId")
        plan_name = data.get("plan_name") or data.get("planName")
        sub_plan_raw = data.get("subscription_plan") or data.get("subscriptionPlan") or data.get("plan")
        if hasattr(self, "initial_data"):
            if not plan_id:
                plan_id = self.initial_data.get("planId") or self.initial_data.get("plan_id")
            if not sub_plan_raw:
                sub_plan_raw = self.initial_data.get("subscriptionPlan") or self.initial_data.get("subscription_plan") or self.initial_data.get("plan")
            if not plan_name:
                plan_name = self.initial_data.get("planName") or self.initial_data.get("plan_name")

        if sub_plan_raw is not None:
            if isinstance(sub_plan_raw, int) or (isinstance(sub_plan_raw, str) and sub_plan_raw.strip().isdigit()):
                plan_id = int(sub_plan_raw)
            elif str(sub_plan_raw).strip().upper() in PlanTypes.values:
                data["plan_type"] = str(sub_plan_raw).strip().upper()
            elif not plan_name:
                plan_name = str(sub_plan_raw).strip()

        if plan_id is not None:
            try:
                plan_id = int(plan_id)
            except (ValueError, TypeError):
                pass

        plan_type = data.get("plan_type") or data.get("planType")
        if not plan_type and hasattr(self, "initial_data"):
            plan_type = self.initial_data.get("planType") or self.initial_data.get("plan_type")

        selected_plan = None
        from Subscriptions.models import SubscriptionPlan
        if plan_id:
            selected_plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()
            if not selected_plan:
                errors["plan_id"] = "Selected subscription plan not found or inactive."

        if not selected_plan and plan_name:
            selected_plan = SubscriptionPlan.objects.filter(name__iexact=plan_name, is_active=True).first()
            if not selected_plan:
                selected_plan = SubscriptionPlan.objects.filter(name__icontains=plan_name, is_active=True).first()

        if not selected_plan and plan_type:
            plan_type = str(plan_type).strip().upper()
            if plan_type not in PlanTypes.values:
                errors["plan_type"] = "Invalid plan_type. Use FREE or PAID."
            else:
                data["plan_type"] = plan_type
                if role:
                    selected_plan = get_active_role_plan(role, plan_type=plan_type)

        # Automatic Free Plan Assignment:
        # Check if an active Free plan (price == 0) exists for this user's role.
        # If an active free plan exists, auto-assign it so the user can immediately use free tier features.
        # If NO free plan exists for this role, do not force a paid plan at registration.
        if not selected_plan and role:
            free_plan = get_active_role_plan(role, plan_type=PlanTypes.FREE)
            if free_plan and getattr(free_plan, "price", 0) == 0:
                selected_plan = free_plan

        if selected_plan:
            plan_price = getattr(selected_plan, "price", 0)
            data["plan_type"] = PlanTypes.FREE if plan_price == 0 else PlanTypes.PAID
            data["_role_plan"] = selected_plan
        else:
            data["plan_type"] = None
            data["_role_plan"] = None

        if role and role != UserRoles.CITY_NEST_AGENT:
            requirements = ROLE_REQUIREMENTS.get(role, {})
            # Terms and conditions acceptance required at registration
            if requirements.get("terms") and data.get("terms_accepted") is not True:
                errors["terms_accepted"] = "Terms and conditions must be accepted for this role."

        mobile_number = data.get("mobile_number")
        email = data.get("email")

        # Typo recovery: If an unverified pending account matches the mobile or email, allow updating it
        unverified_match = None
        if mobile_number:
            existing_m = Admin.objects.filter(mobile_number=mobile_number).first()
            if existing_m:
                if (
                    not existing_m.is_email_verified
                    and not existing_m.is_mobile_verified
                    and existing_m.payment_status != PaymentStatus.PAID
                ):
                    unverified_match = existing_m
                else:
                    errors["mobile_number"] = "This mobile number is already registered."

        if email:
            existing_e = Admin.objects.filter(email__iexact=email).first()
            if existing_e and existing_e != unverified_match:
                if (
                    not existing_e.is_email_verified
                    and not existing_e.is_mobile_verified
                    and existing_e.payment_status != PaymentStatus.PAID
                ):
                    unverified_match = existing_e
                else:
                    errors["email"] = "This email is already registered."

        if unverified_match and not errors:
            data["_existing_unverified_user"] = unverified_match

        for field in [
            "electric_bill",
            "rera_certificate",
            "license_file",
            "gst_certificate",
            "pan_card",
            "aadhar_card",
            "professional_license",
        ]:
            if data.get(field):
                try:
                    validate_upload(data[field])
                except serializers.ValidationError as exc:
                    errors[field] = exc.detail[0] if isinstance(exc.detail, list) else exc.detail

        if errors:
            raise serializers.ValidationError(errors)
        return data

    def create(self, validated_data):
        role_plan = validated_data.pop("_role_plan", None)
        validated_data.pop("plan_id", None)
        validated_data.pop("planId", None)
        validated_data.pop("planType", None)
        role = validated_data.get("role")

        if role == UserRoles.BUYER:
            validated_data["is_active"] = True
            validated_data["is_verified"] = True
            validated_data["verification_status"] = VerificationStatus.VERIFIED
            validated_data["verified_at"] = timezone.now()
        else:
            validated_data["is_active"] = True
            validated_data["is_verified"] = False
            validated_data["verification_status"] = VerificationStatus.UNVERIFIED

        if validated_data.get("plan_type") == PlanTypes.FREE:
            validated_data["payment_status"] = PaymentStatus.NOT_REQUIRED
        elif validated_data.get("plan_type") == PlanTypes.PAID:
            validated_data["payment_status"] = PaymentStatus.PENDING
        else:
            validated_data["payment_status"] = PaymentStatus.NOT_REQUIRED if role == UserRoles.BUYER else PaymentStatus.PENDING

        if validated_data.get("email") or validated_data.get("mobile_number"):
            import random
            import string
            shared_otp = "".join(random.choices(string.digits, k=6))
            expiry = timezone.now() + timezone.timedelta(minutes=10)
            if validated_data.get("email"):
                validated_data["email_otp"] = shared_otp
            if validated_data.get("mobile_number"):
                validated_data["otp"] = shared_otp
            validated_data["verification_expiry"] = expiry

        existing_user = validated_data.pop("_existing_unverified_user", None)
        if existing_user:
            for k, v in validated_data.items():
                setattr(existing_user, k, v)
            existing_user.save()
            user = existing_user
        else:
            user = Admin.objects.create_user(**validated_data)

        if role == UserRoles.BUILDER:
            try:
                from Builder.models import BuilderProfile
                BuilderProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        "company_name": user.name or "Developer",
                        "contact_person": user.name or "",
                        "contact_email": user.email or "",
                        "contact_mobile": user.mobile_number or "",
                        "city": user.city or "",
                        "operating_cities": [user.city] if user.city else [],
                        "address": user.full_address or "",
                        "pincode": user.pincode or "",
                        "cin_number": user.cin_number or "",
                        "rera_number": user.rera_number or "",
                        "is_verified": bool(user.is_verified),
                    }
                )
            except Exception as exc:
                logger.warning("Failed to auto-create BuilderProfile on registration for user_pk=%s: %s", user.pk, exc)

        if role in (UserRoles.BUILDER_AGENT, "AGENT", "BUILDERAGENT"):
            try:
                from LoginAccess.models import AgentProfile
                AgentProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        "agency_name": getattr(user, "company_name", "") or getattr(user, "name", "") or "Independent Agent",
                        "experience_years": getattr(user, "experience_years", 1) or 1,
                        "license_number": getattr(user, "license_number", "") or getattr(user, "rera_number", "") or "",
                        "operating_localities": [user.locality] if getattr(user, "locality", None) else ([user.city] if getattr(user, "city", None) else []),
                    }
                )
            except Exception as exc:
                logger.warning("Failed to auto-create AgentProfile on registration for user_pk=%s: %s", user.pk, exc)
        if role_plan:
            apply_plan_dates(user, role_plan)
            user.save(
                update_fields=[
                    "plan_started_at",
                    "trial_ends_at",
                    "subscription_ends_at",
                    "listings_deactivate_at",
                ]
            )
            create_user_subscription_record(user, role_plan)

        user._role_plan = role_plan
        return user


def verify_login_otp_with_strikes(user, submitted_otp):
    """
    Verifies login OTP with a 5-strike brute-force lockout.
    After 5 consecutive failed attempts, clears the active OTP and invalidates the session.
    """
    from django.core.cache import cache
    strike_key = f"login_otp_strikes_{user.pk}"
    strikes = cache.get(strike_key, 0)
    if strikes >= 5:
        user.otp = None
        user.email_otp = None
        user.save(update_fields=["otp", "email_otp"])
        cache.delete(strike_key)
        raise serializers.ValidationError({"otp": "Maximum OTP verification attempts exceeded. Your OTP has been invalidated. Please request a new OTP."})

    if not user.verification_expiry or user.verification_expiry < timezone.now():
        raise serializers.ValidationError({"otp": "OTP has expired"})

    clean_otp = str(submitted_otp or "").strip()
    if user.otp != clean_otp and user.email_otp != clean_otp:
        strikes += 1
        if strikes >= 5:
            user.otp = None
            user.email_otp = None
            user.save(update_fields=["otp", "email_otp"])
            cache.delete(strike_key)
            raise serializers.ValidationError({"otp": "Maximum OTP verification attempts exceeded. Your OTP has been invalidated. Please request a new OTP."})
        else:
            cache.set(strike_key, strikes, timeout=600)
            remaining = 5 - strikes
            raise serializers.ValidationError({"otp": f"Invalid OTP. ({remaining} attempt{'s' if remaining > 1 else ''} remaining before OTP is invalidated)."})

    cache.delete(strike_key)


class AdminLoginSerializer(serializers.Serializer):
    mobile_number = serializers.CharField(required=False, allow_blank=True)
    mobile = serializers.CharField(required=False, allow_blank=True, write_only=True)
    email = serializers.CharField(required=False, allow_blank=True, write_only=True)
    identifier = serializers.CharField(required=False, allow_blank=True, write_only=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    otp = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=6)
    channel = serializers.CharField(required=False, allow_blank=True, default="both")

    def validate(self, data):
        identifier = (
            data.get("mobile_number")
            or data.get("mobile")
            or data.get("email")
            or data.get("identifier")
        )
        if not identifier:
            raise serializers.ValidationError({"detail": "Mobile number or email is required."})
        user = _resolve_login_user(identifier)
        if user is None:
            raise serializers.ValidationError({"detail": "Invalid login credentials"})
        validate_user_can_login(user)

        otp = str(data.get("otp") or "").strip()
        password = data.get("password")

        if otp:
            verify_login_otp_with_strikes(user, otp)
            data["login_mode"] = "otp"
        elif password:
            if not user.check_password(password):
                raise serializers.ValidationError({"detail": "Invalid login credentials"})
            data["login_mode"] = "password"
        else:
            data["login_mode"] = "request_otp"

        data["user"] = user
        return data


def _resolve_login_user(identifier: str):
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    if "@" in identifier:
        return Admin.objects.filter(email__iexact=identifier).first()
    user = (
        Admin.objects.filter(mobile_number=identifier).first()
        or Admin.objects.filter(user_id__iexact=identifier).first()
    )
    if not user:
        cleaned_mobile = identifier.replace("+91", "").replace(" ", "").replace("-", "")
        if cleaned_mobile.startswith("91") and len(cleaned_mobile) == 12:
            cleaned_mobile = cleaned_mobile[2:]
        if cleaned_mobile and cleaned_mobile != identifier:
            user = Admin.objects.filter(mobile_number=cleaned_mobile).first()
    if not user and identifier.isdigit():
        user = Admin.objects.filter(pk=int(identifier)).first()
    return user


class LoginOTPRequestSerializer(serializers.Serializer):
    mobile_number = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    identifier = serializers.CharField(required=False, allow_blank=True)
    channel = serializers.CharField(required=False, allow_blank=True, default="both")

    def validate(self, data):
        identifier = data.get("identifier") or data.get("email") or data.get("mobile_number")
        if not identifier:
            raise serializers.ValidationError({"detail": "Either email or mobile_number is required."})
        user = _resolve_login_user(identifier)
        if user is None:
            raise serializers.ValidationError({"detail": "User not found."})
        validate_user_can_login(user)
        data["user"] = user
        data["is_email"] = bool(data.get("email") or ("@" in str(identifier)))
        return data


class LoginOTPVerifySerializer(serializers.Serializer):
    mobile_number = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    identifier = serializers.CharField(required=False, allow_blank=True)
    otp = serializers.CharField(required=True, max_length=6)

    def validate(self, data):
        identifier = data.get("identifier") or data.get("email") or data.get("mobile_number")
        if not identifier:
            raise serializers.ValidationError({"detail": "Either email or mobile_number is required."})
        user = _resolve_login_user(identifier)
        if user is None:
            raise serializers.ValidationError({"detail": "User not found."})
        validate_user_can_login(user)
        verify_login_otp_with_strikes(user, data.get("otp"))
        data["user"] = user
        return data


def validate_user_can_login(user):
    if getattr(user, "account_status", None) == AccountStatus.BANNED:
        raise serializers.ValidationError({"detail": "Your account has been banned. Please contact support."})
    if getattr(user, "account_status", None) == AccountStatus.SUSPENDED:
        reason = getattr(user, "suspension_reason", "") or "Policy violation"
        raise serializers.ValidationError({"detail": f"Your account is suspended: {reason}."})
    if not user.is_active:
        raise serializers.ValidationError({"detail": "Your account is deactivated. Please contact support."})


class PaymentVerifySerializer(serializers.Serializer):
    user_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    userId = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)
    razorpay_order_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    razorpayOrderId = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)
    razorpay_payment_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    razorpayPaymentId = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)
    razorpay_signature = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    razorpaySignature = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)
    razorpay_payment_link_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    razorpayPaymentLinkId = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        for k in [
            "user_id", "userId", "razorpay_order_id", "razorpayOrderId",
            "razorpay_payment_id", "razorpayPaymentId", "razorpay_signature",
            "razorpaySignature", "razorpay_payment_link_id", "razorpayPaymentLinkId"
        ]:
            if k in mutable_data and mutable_data[k] is None:
                mutable_data[k] = ""
        if "userId" in mutable_data and not mutable_data.get("user_id"):
            mutable_data["user_id"] = mutable_data.pop("userId")
        if "razorpayOrderId" in mutable_data and not mutable_data.get("razorpay_order_id"):
            mutable_data["razorpay_order_id"] = mutable_data.pop("razorpayOrderId")
        if "razorpayPaymentId" in mutable_data and not mutable_data.get("razorpay_payment_id"):
            mutable_data["razorpay_payment_id"] = mutable_data.pop("razorpayPaymentId")
        if "razorpaySignature" in mutable_data and not mutable_data.get("razorpay_signature"):
            mutable_data["razorpay_signature"] = mutable_data.pop("razorpaySignature")
        if "razorpayPaymentLinkId" in mutable_data and not mutable_data.get("razorpay_payment_link_id"):
            mutable_data["razorpay_payment_link_id"] = mutable_data.pop("razorpayPaymentLinkId")
        return super().to_internal_value(mutable_data)

    def validate(self, data):
        user_id = data.get("user_id")
        user = Admin.objects.filter(user_id=user_id).first() if user_id else None
        if not user and data.get("razorpay_order_id"):
            user = Admin.objects.filter(razorpay_order_id=data["razorpay_order_id"]).first()
        if not user and data.get("razorpay_payment_link_id"):
            user = Admin.objects.filter(payment_link_id=data["razorpay_payment_link_id"]).first()
        if not user:
            raise serializers.ValidationError({"user_id": "User not found"})
        
        # Ensure order id matches or sync
        if not data.get("razorpay_order_id"):
            data["razorpay_order_id"] = user.razorpay_order_id or data.get("razorpay_payment_link_id") or user.payment_link_id or f"order_{user.user_id}"
        if not data.get("razorpay_payment_id"):
            import uuid
            data["razorpay_payment_id"] = f"pay_{uuid.uuid4().hex[:10]}"
        if not data.get("razorpay_signature"):
            data["razorpay_signature"] = ""

        data["user"] = user
        return data


class PaymentOrderCreateSerializer(serializers.Serializer):
    user_id = serializers.CharField(required=False, allow_blank=True, default="")
    userId = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "userId" in mutable_data and not mutable_data.get("user_id"):
            mutable_data["user_id"] = mutable_data.pop("userId")
        return super().to_internal_value(mutable_data)

    def validate(self, data):
        user_id = data.get("user_id")
        user = Admin.objects.filter(user_id=user_id).first() if user_id else None
        if not user:
            raise serializers.ValidationError({"user_id": "User not found"})
        if user.plan_type != PlanTypes.PAID:
            user.plan_type = PlanTypes.PAID
            user.save(update_fields=["plan_type"])
        if user.payment_status == PaymentStatus.PAID:
            raise serializers.ValidationError({"payment_status": "Payment is already completed"})
        role_plan = get_active_role_plan(user.role, PlanTypes.PAID)
        if not role_plan:
            # Fallback to any active role plan
            role_plan = get_active_role_plan(user.role)
        data["user"] = user
        data["role_plan"] = role_plan
        return data


class AdminCreateCityNestAgentSerializer(AdminSerializer):
    def to_internal_value(self, data):
        # Safely convert QueryDict or dict into standard dictionary
        mutable_data = {}
        if hasattr(data, "get"):
            for k in data.keys():
                mutable_data[k] = data.get(k)
        else:
            mutable_data = dict(data)

        if "fullName" in mutable_data and not mutable_data.get("name"):
            mutable_data["name"] = mutable_data.get("fullName")
        if "mobile" in mutable_data and not mutable_data.get("mobile_number"):
            mutable_data["mobile_number"] = mutable_data.get("mobile")
        if "aadhar" in mutable_data and not mutable_data.get("aadhar_card"):
            mutable_data["aadhar_card"] = mutable_data.get("aadhar")
        if "pan" in mutable_data and not mutable_data.get("pan_card"):
            mutable_data["pan_card"] = mutable_data.get("pan")
        if "profileImage" in mutable_data and not mutable_data.get("profile_image"):
            mutable_data["profile_image"] = mutable_data.get("profileImage")
        elif "avatar" in mutable_data and not mutable_data.get("profile_image"):
            mutable_data["profile_image"] = mutable_data.get("avatar")
        elif "image" in mutable_data and not mutable_data.get("profile_image"):
            mutable_data["profile_image"] = mutable_data.get("image")

        # Normalize role
        raw_role = mutable_data.get("role")
        if not raw_role or str(raw_role).strip().lower() in ("field agent", "field_agent", "city_nest_agent", "city nest agent"):
            mutable_data["role"] = UserRoles.CITY_NEST_AGENT
        else:
            mutable_data["role"] = normalize_role(raw_role)

        # Auto-generate email if omitted or empty
        raw_email = mutable_data.get("email")
        if not raw_email or not str(raw_email).strip():
            import re
            name_seed = re.sub(r"[^a-zA-Z0-9]", "", str(mutable_data.get("name", "agent"))).lower()
            if not name_seed:
                name_seed = "agent"
            base_email = f"{name_seed}@citynest.com"
            candidate_email = base_email
            counter = 1
            while Admin.objects.filter(email=candidate_email).exists():
                candidate_email = f"{name_seed}{counter}@citynest.com"
                counter += 1
            mutable_data["email"] = candidate_email

        # Date of joining
        raw_doj = mutable_data.get("date_of_joining") or mutable_data.get("doj") or mutable_data.get("dateOfJoining") or mutable_data.get("dob")
        if raw_doj:
            parsed_doj = parse_date_flexible(raw_doj)
            if parsed_doj:
                mutable_data["date_of_joining"] = parsed_doj

        # Job type (Full-time / Part-time)
        raw_job = mutable_data.get("job_type") or mutable_data.get("jobType")
        if raw_job:
            mutable_data["job_type"] = normalize_job_type(raw_job)

        # Bio / notes
        if "notes" in mutable_data and not mutable_data.get("bio"):
            mutable_data["bio"] = mutable_data.get("notes")

        # No need to create experience
        mutable_data.pop("experience", None)

        return super().to_internal_value(mutable_data)

    def validate_role(self, value):
        role = normalize_role(value)
        if role != UserRoles.CITY_NEST_AGENT:
            raise serializers.ValidationError("Admin creation endpoint only supports Field Agent (CITY_NEST_AGENT)")
        return role

    def validate(self, data):
        errors = {}
        # Core required fields matching the frontend modal
        for field in ["name", "mobile_number"]:
            if not data.get(field):
                errors[field] = "This field is required."

        mobile = str(data.get("mobile_number") or "").strip()
        if mobile:
            import re
            if not re.match(r"^\d{10,15}$", mobile):
                errors["mobile_number"] = "Mobile number must be 10–15 digits."
            elif Admin.objects.filter(mobile_number=mobile).exists():
                errors["mobile_number"] = "This mobile number is already registered."

        email = data.get("email")
        if email and Admin.objects.filter(email=email).exists():
            errors["email"] = "This email is already registered."

        for field in ["gst_certificate", "pan_card", "aadhar_card", "professional_license", "license_file"]:
            if data.get(field):
                try:
                    validate_upload(data[field])
                except serializers.ValidationError as exc:
                    errors[field] = exc.detail[0] if isinstance(exc.detail, list) else exc.detail

        if errors:
            raise serializers.ValidationError(errors)
        return data

    def create(self, validated_data):
        validated_data["role"] = UserRoles.CITY_NEST_AGENT
        validated_data["is_active"] = True
        validated_data["is_verified"] = True
        validated_data["is_mobile_verified"] = True
        validated_data["is_email_verified"] = False
        validated_data["verification_status"] = VerificationStatus.VERIFIED
        validated_data["verified_at"] = timezone.now()
        validated_data["payment_status"] = PaymentStatus.NOT_REQUIRED
        return Admin.objects.create_user(**validated_data)


class CityNestAgentDocumentUploadSerializer(serializers.Serializer):
    """Serializer for uploading or updating City Nest Agent documents."""
    gst_certificate = serializers.FileField(required=False, allow_null=True)
    pan_card = serializers.FileField(required=False, allow_null=True)
    aadhar_card = serializers.FileField(required=False, allow_null=True)
    professional_license = serializers.FileField(required=False, allow_null=True)
    license_file = serializers.FileField(required=False, allow_null=True)

    def validate(self, data):
        doc_fields = ["gst_certificate", "pan_card", "aadhar_card", "professional_license", "license_file"]
        if not any(data.get(f) for f in doc_fields):
            raise serializers.ValidationError("At least one document file must be provided (gst_certificate, pan_card, aadhar_card, professional_license).")

        errors = {}
        for field in doc_fields:
            if data.get(field):
                try:
                    validate_upload(data[field])
                except serializers.ValidationError as exc:
                    errors[field] = exc.detail[0] if isinstance(exc.detail, list) else exc.detail

        if errors:
            raise serializers.ValidationError(errors)
        return data

    def save_to_user(self, user):
        data = self.validated_data
        updated_fields = []

        if data.get("gst_certificate"):
            user.gst_certificate = data["gst_certificate"]
            updated_fields.append("gst_certificate")

        if data.get("pan_card"):
            user.pan_card = data["pan_card"]
            updated_fields.append("pan_card")

        if data.get("aadhar_card"):
            user.aadhar_card = data["aadhar_card"]
            updated_fields.append("aadhar_card")

        license_doc = data.get("professional_license") or data.get("license_file")
        if license_doc:
            user.professional_license = license_doc
            user.license_file = license_doc
            updated_fields.extend(["professional_license", "license_file"])

        if updated_fields:
            user.save(update_fields=list(set(updated_fields)))
        return user


class AgentAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentAddress
        fields = [
            "id",
            "line1",
            "line2",
            "city",
            "state",
            "pin",
            "country",
            "office",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        # Normalize field aliases
        # line1: address_line1, addressLine1, street, address, residential_address
        if "line1" not in mutable_data or not mutable_data["line1"]:
            for a in ["address_line1", "addressLine1", "street", "address", "residential_address"]:
                if a in mutable_data and mutable_data[a]:
                    mutable_data["line1"] = mutable_data[a]
                    break

        # line2: address_line2, addressLine2, locality, area
        if "line2" not in mutable_data or not mutable_data["line2"]:
            for a in ["address_line2", "addressLine2", "locality", "area"]:
                if a in mutable_data and mutable_data[a]:
                    mutable_data["line2"] = mutable_data[a]
                    break

        # pin: pincode, pin_code, pinCode, zip, postal_code
        if "pin" not in mutable_data or not mutable_data["pin"]:
            for a in ["pincode", "pin_code", "pinCode", "zip", "postal_code"]:
                if a in mutable_data and mutable_data[a]:
                    mutable_data["pin"] = mutable_data[a]
                    break

        # office: office_address, officeAddress, work_address, workAddress
        if "office" not in mutable_data or not mutable_data["office"]:
            for a in ["office_address", "officeAddress", "work_address", "workAddress"]:
                if a in mutable_data and mutable_data[a]:
                    mutable_data["office"] = mutable_data[a]
                    break

        return super().to_internal_value(mutable_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Add alias fields in representation
        data["pincode"] = instance.pin
        data["address_line1"] = instance.line1
        data["address_line2"] = instance.line2
        data["office_address"] = instance.office
        return data


class CityNestAgentDetailSerializer(serializers.ModelSerializer):
    """Serializer for retrieving City Nest Agent info with absolute document URLs, address, and frontend aliases."""
    profile_image_url = serializers.SerializerMethodField()
    gst_certificate_url = serializers.SerializerMethodField()
    pan_card_url = serializers.SerializerMethodField()
    aadhar_card_url = serializers.SerializerMethodField()
    professional_license_url = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()

    class Meta:
        model = Admin
        fields = [
            "id",
            "user_id",
            "name",
            "email",
            "mobile_number",
            "role",
            "profile_image",
            "profile_image_url",
            "address",
            "pan_number",
            "aadhar_number",
            "gst_number",
            "license_number",
            "date_of_joining",
            "job_type",
            "bio",
            "is_active",
            "is_verified",
            "is_email_verified",
            "is_mobile_verified",
            "verification_status",
            "gst_certificate",
            "gst_certificate_url",
            "pan_card",
            "pan_card_url",
            "aadhar_card",
            "aadhar_card_url",
            "professional_license",
            "professional_license_url",
            "registered_at",
        ]
        read_only_fields = fields

    def get_address(self, obj):
        addr = getattr(obj, "address", None)
        if addr:
            return AgentAddressSerializer(addr, context=self.context).data
        return {
            "line1": "",
            "line2": "",
            "city": "",
            "state": "",
            "pin": "",
            "pincode": "",
            "country": "India",
            "office": "",
        }

    def _file_url(self, file_field):
        if file_field:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(file_field.url)
            return file_field.url
        return ""

    def get_profile_image_url(self, obj):
        return self._file_url(obj.profile_image)

    def get_gst_certificate_url(self, obj):
        return self._file_url(obj.gst_certificate)

    def get_pan_card_url(self, obj):
        return self._file_url(obj.pan_card)

    def get_aadhar_card_url(self, obj):
        return self._file_url(obj.aadhar_card)

    def get_professional_license_url(self, obj):
        return self._file_url(obj.professional_license or obj.license_file)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Profile image frontend aliases
        profile_url = self._file_url(instance.profile_image)
        data["profile_image"] = profile_url
        data["profile_image_url"] = profile_url
        data["profileImage"] = profile_url
        data["avatar"] = profile_url
        data["avatarUrl"] = profile_url
        data["photo"] = profile_url

        # Frontend camelCase aliases for AgentPage-4oA8X6yd.js
        data["agentId"] = instance.user_id
        data["mobile"] = instance.mobile_number or ""
        data["emailVerified"] = instance.is_email_verified
        data["mobileVerified"] = instance.is_mobile_verified
        data["aadharUrl"] = data.get("aadhar_card_url") or ""
        data["panUrl"] = data.get("pan_card_url") or ""
        data["aadharVerified"] = instance.is_verified or bool(instance.aadhar_card)
        data["panVerified"] = instance.is_verified or bool(instance.pan_card)
        data["status"] = instance.is_active
        data["role"] = "Field Agent"

        # Date of joining aliases
        doj_str = instance.date_of_joining.strftime("%Y-%m-%d") if instance.date_of_joining else ""
        doj_display = instance.date_of_joining.strftime("%d/%m/%Y") if instance.date_of_joining else ""
        data["date_of_joining"] = doj_str
        data["dateOfJoining"] = doj_str
        data["doj"] = doj_str
        data["date_of_joining_display"] = doj_display

        # Job type aliases
        data["job_type"] = instance.job_type or JobTypes.FULL_TIME
        job_display = "Part-time" if instance.job_type == JobTypes.PART_TIME else "Full-time"
        data["jobType"] = job_display
        data["job_type_display"] = job_display
        data["bio"] = instance.bio or ""

        # Address top-level aliases for direct access in frontend modals
        addr = getattr(instance, "address", None)
        if addr:
            data["line1"] = addr.line1
            data["line2"] = addr.line2
            data["city"] = addr.city
            data["state"] = addr.state
            data["pin"] = addr.pin
            data["pincode"] = addr.pin
            data["country"] = addr.country
            data["office"] = addr.office
            data["office_address"] = addr.office
        else:
            data["line1"] = ""
            data["line2"] = ""
            data["city"] = ""
            data["state"] = ""
            data["pin"] = ""
            data["pincode"] = ""
            data["country"] = "India"
            data["office"] = ""
            data["office_address"] = ""

        return data


class AdminSetPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(required=True, min_length=6, write_only=True)


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer for authenticated users to change their own password."""
    old_password = serializers.CharField(required=False, write_only=True)
    new_password = serializers.CharField(required=True, min_length=6, write_only=True)
    confirm_password = serializers.CharField(required=False, write_only=True)

    def to_internal_value(self, data):
        mutable = {}
        if hasattr(data, "get"):
            for k in data.keys():
                mutable[k] = data.get(k)
        elif isinstance(data, dict):
            mutable = data.copy()

        for k in ["current_password", "currentPassword", "oldPassword"]:
            if k in mutable and not mutable.get("old_password"):
                mutable["old_password"] = mutable[k]
        for k in ["newPassword"]:
            if k in mutable and not mutable.get("new_password"):
                mutable["new_password"] = mutable[k]
        for k in ["confirmPassword", "newPasswordConfirm", "confirm"]:
            if k in mutable and not mutable.get("confirm_password"):
                mutable["confirm_password"] = mutable[k]
        return super().to_internal_value(mutable)

    def validate(self, data):
        user = self.context.get("target_user")
        if not user and "request" in self.context and getattr(self.context["request"], "user", None):
            user = self.context["request"].user

        old_pwd = data.get("old_password")
        if not old_pwd:
            raise serializers.ValidationError({"old_password": "Current password is required."})
        if user and not user.check_password(old_pwd):
            raise serializers.ValidationError({"old_password": "Current password is incorrect."})
        if data.get("old_password") == data.get("new_password"):
            raise serializers.ValidationError({"new_password": "New password cannot be the same as current password."})
        if data.get("confirm_password") and data.get("new_password") != data.get("confirm_password"):
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return data

    def save(self):
        user = self.context.get("target_user")
        if not user and "request" in self.context and getattr(self.context["request"], "user", None):
            user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])
        return user


class LogoutSerializer(serializers.Serializer):
    """Serializer for user logout, accepting an optional JWT refresh token to blacklist."""
    refresh = serializers.CharField(required=False, allow_blank=True, default="")
    refresh_token = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        mutable = {}
        if hasattr(data, "get"):
            for k in data.keys():
                mutable[k] = data.get(k)
        elif isinstance(data, dict):
            mutable = data.copy()
        if "refreshToken" in mutable and not mutable.get("refresh"):
            mutable["refresh"] = mutable["refreshToken"]
        if "refresh_token" in mutable and not mutable.get("refresh"):
            mutable["refresh"] = mutable["refresh_token"]
        return super().to_internal_value(mutable)


class DeleteAccountSerializer(serializers.Serializer):
    """Serializer for self-service account deletion, supporting password or OTP verification."""
    password = serializers.CharField(required=False, allow_blank=True, default="", write_only=True)
    otp = serializers.CharField(required=False, allow_blank=True, default="", max_length=6, write_only=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    confirmation = serializers.CharField(required=False, allow_blank=True, default="")
    refresh = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        mutable = {}
        if hasattr(data, "get"):
            for k in data.keys():
                mutable[k] = data.get(k)
        elif isinstance(data, dict):
            mutable = data.copy()
        for k in ["current_password", "currentPassword", "pass"]:
            if k in mutable and not mutable.get("password"):
                mutable["password"] = mutable[k]
        for k in ["otp", "delete_otp", "deleteOtp"]:
            if k in mutable and not mutable.get("otp"):
                mutable["otp"] = mutable[k]
        if "refreshToken" in mutable and not mutable.get("refresh"):
            mutable["refresh"] = mutable["refreshToken"]
        if "refresh_token" in mutable and not mutable.get("refresh"):
            mutable["refresh"] = mutable["refresh_token"]
        return super().to_internal_value(mutable)





class PasswordResetRequestOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False)
    mobile_number = serializers.CharField(required=False)

    def validate(self, data):
        if not data.get("email") and not data.get("mobile_number"):
            raise serializers.ValidationError("Provide either email or mobile_number")
        if data.get("email") and data.get("mobile_number"):
            raise serializers.ValidationError("Provide only one: email or mobile_number")
        return data


class PasswordResetVerifyOTPSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    otp = serializers.CharField(max_length=6)


class PasswordResetConfirmOTPSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    new_password = serializers.CharField(write_only=True)


class ResendOTPSerializer(serializers.Serializer):
    mobile_number = serializers.CharField(required=False)
    email = serializers.EmailField(required=False)

    def validate(self, data):
        if not data.get("mobile_number") and not data.get("email"):
            raise serializers.ValidationError("Provide either mobile_number or email")
        return data


def resolve_user_subscription_info(user):
    """
    Resolves active/pending subscription plan details and notification preferences for a user.
    Returns clean names and formatted dates matching frontend AdminTopbar & Profile Settings requirements.
    """
    if not user:
        return {
            "plan": "Free",
            "plan_name": "Free",
            "subscription_plan": "Free",
            "active_plan": "",
            "active_plan_name": "",
            "pending_plan": None,
            "pending_plan_name": "",
            "pending_plan_id": None,
            "pending_amount": 0.0,
            "has_pending_plan": False,
            "assigned_plan": None,
            "plan_expiry": "2026-12-31",
            "plan_duration": 30,
            "join_date": "January 2024",
            "email_notifications": True,
            "sms_notifications": False,
            "marketing_emails": True,
            "payment_link": "",
            "payment_link_id": "",
            "has_pending_payment_link": False,
            "payment_status": "PENDING",
            "taken_plans": [],
            "available_plans": [],
            "available_plans_by_type": {
                "subscription_plans": [],
                "post_plans": [],
                "verified_tag_plans": [],
                "show_on_top_plans": [],
            },
            "taken_plans_by_type": {
                "subscription_plans": [],
                "post_plans": [],
                "verified_tag_plans": [],
                "show_on_top_plans": [],
            },
            "active_subscriptions": [],
            "pending_subscriptions": [],
            "current_subscription_plan": None,
            "current_post_plan": None,
            "current_verified_tag_plan": None,
            "current_show_on_top_plan": None,
            "has_active_post_plan": False,
            "has_active_verified_tag": False,
            "has_active_show_on_top": False,
            "has_active_plan": False,
            "total_allowed_listings": 0,
            "total_active_listings": 0,
            "remaining_listings": 0,
            "can_post_listing": False,
            "is_listing": False,
        }

    current_cache_key = (
        getattr(user, "payment_status", None),
        getattr(user, "payment_link", None),
        getattr(user, "payment_link_id", None),
        getattr(user, "plan_type", None),
    )
    if getattr(user, "_resolved_sub_cache_key", None) == current_cache_key and hasattr(user, "_resolved_subscription_info"):
        return user._resolved_subscription_info

    sub = None
    active_sub = None
    pending_sub = None
    try:
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        active_sub = UserSubscription.objects.select_related("plan").filter(user=user, status=SubscriptionStatus.ACTIVE).order_by("-id").first()
        pending_sub = UserSubscription.objects.select_related("plan").filter(user=user, status=SubscriptionStatus.PENDING_PAYMENT).order_by("-id").first()
    except Exception:
        pass

    payment_link = getattr(user, "payment_link", "") or ""
    payment_link_id = getattr(user, "payment_link_id", "") or ""
    payment_status = getattr(user, "payment_status", "PENDING") or "PENDING"
    if not payment_link and pending_sub and getattr(pending_sub, "payment_link", ""):
        payment_link = pending_sub.payment_link
        payment_link_id = getattr(pending_sub, "payment_link_id", "") or ""
    elif not payment_link and active_sub and getattr(active_sub, "payment_link", ""):
        payment_link = active_sub.payment_link
        payment_link_id = getattr(active_sub, "payment_link_id", "") or ""

    if str(payment_status).upper() in ("PENDING", "PENDING_PAYMENT") and (payment_link_id or payment_link):
        try:
            from .services import sync_user_payment_status
            if sync_user_payment_status(user=user):
                user.refresh_from_db()
                payment_link = getattr(user, "payment_link", "") or ""
                payment_link_id = getattr(user, "payment_link_id", "") or ""
                payment_status = getattr(user, "payment_status", "PAID") or "PAID"
                try:
                    from Subscriptions.models import UserSubscription
                    active_sub = UserSubscription.objects.select_related("plan").filter(user=user, status="ACTIVE").order_by("-id").first()
                    pending_sub = UserSubscription.objects.select_related("plan").filter(user=user, status="PENDING_PAYMENT").order_by("-id").first()
                except Exception:
                    pass
        except Exception:
            pass

    if active_sub and active_sub.plan and active_sub.plan.price > 0:
        if str(payment_status).upper() != "PAID":
            payment_status = "PAID"
            if getattr(user, "payment_status", None) != "PAID":
                user.payment_status = "PAID"
                user.plan_type = "PAID"
                try:
                    user.save(update_fields=["payment_status", "plan_type"])
                except Exception:
                    pass

    has_pending_link = bool(payment_link and str(payment_status).upper() in ("PENDING", "PENDING_PAYMENT"))

    pending_plan_data = None
    pending_plan_name = ""
    pending_plan_id = None
    pending_amount = 0.0
    has_pending_plan = False

    if pending_sub and pending_sub.plan:
        from Subscriptions.serializers import SubscriptionPlanSerializer
        pending_plan_data = SubscriptionPlanSerializer(pending_sub.plan).data
        pending_plan_name = pending_sub.plan.name
        pending_plan_id = pending_sub.plan.id
        pending_amount = float(pending_sub.plan.price)
        has_pending_plan = True

    active_plan_name = active_sub.plan.name if active_sub and active_sub.plan else ""

    # If the user has a pending payment link or pending plan (e.g. created/assigned by Admin),
    # prioritize showing the pending plan in the profile subscription section so the user sees the admin's plan!
    if has_pending_link and pending_sub and pending_sub.plan:
        sub = pending_sub
    elif active_sub and active_sub.plan:
        sub = active_sub
    elif pending_sub and pending_sub.plan:
        sub = pending_sub
    else:
        sub = None

    raw_plan_name = None
    plan_duration = None
    expiry_dt = None

    if sub and sub.plan:
        raw_plan_name = sub.plan.name
        plan_duration = sub.plan.duration_days or 30
        expiry_dt = sub.expires_at or getattr(user, "subscription_ends_at", None)

    if not raw_plan_name:
        try:
            from Subscriptions.models import SubscriptionPlan
            from django.db.models import Q
            role_key = str(getattr(user, "role", "") or "").strip().upper().replace(" ", "_").replace("-", "_")
            if role_key in ("BUILDER_AGENT", "AGENT", "BUILDERAGENT"):
                role_key = "AGENT"
            elif role_key in ("SERVICEPROVIDER", "SERVICE_PROVIDER"):
                role_key = "SERVICE_PROVIDER"

            qs = SubscriptionPlan.objects.filter(is_active=True).filter(
                Q(role_type=role_key) | Q(role_type__iexact=getattr(user, "role", ""))
            )
            role_plan = None
            if getattr(user, "plan_type", None) == "PAID":
                role_plan = qs.exclude(price=0).order_by("display_order", "price").first()
            elif getattr(user, "plan_type", None) == "FREE":
                role_plan = qs.filter(price=0).order_by("display_order", "id").first()
            if not role_plan:
                role_plan = qs.order_by("display_order", "price").first()

            if role_plan:
                raw_plan_name = role_plan.name
                plan_duration = role_plan.duration_days or 30
        except Exception:
            pass

    if not raw_plan_name:
        p_type = getattr(user, "plan_type", "") or ""
        raw_plan_name = p_type.title() if p_type else "Free"
        plan_duration = 90 if str(p_type).upper() == "PAID" else 30

    if not expiry_dt:
        expiry_dt = getattr(user, "subscription_ends_at", None) or getattr(user, "trial_ends_at", None)

    # Clean plan name so it doesn't duplicate ' Plan' in UI: '{user.plan} Plan'
    clean_plan = raw_plan_name.strip()
    if clean_plan.lower().endswith(" plan") and len(clean_plan) > 5:
        clean_plan = clean_plan[:-5].strip()

    if expiry_dt:
        plan_expiry_str = expiry_dt.strftime("%B %d, %Y")
        plan_expiry_iso = expiry_dt.strftime("%Y-%m-%d")
    else:
        plan_expiry_str = "December 31, 2026"
        plan_expiry_iso = "2026-12-31"

    # Join date
    if getattr(user, "date_of_joining", None):
        join_date_str = user.date_of_joining.strftime("%B %Y")
    elif getattr(user, "registered_at", None):
        join_date_str = user.registered_at.strftime("%B %Y")
    else:
        join_date_str = "January 2024"

    email_notif = getattr(user, "email_notifications", True)
    sms_notif = getattr(user, "sms_notifications", False)
    mkt_emails = getattr(user, "marketing_emails", True)
    assigned_plan_data = pending_plan_data
    if not assigned_plan_data and active_sub and active_sub.plan:
        from Subscriptions.serializers import SubscriptionPlanSerializer
        assigned_plan_data = SubscriptionPlanSerializer(active_sub.plan).data

    taken_avail = {}
    try:
        from Subscriptions.services import get_user_taken_and_available_plans
        taken_avail = get_user_taken_and_available_plans(user)
    except Exception as exc:
        logger.debug("Could not resolve taken and available plans: %s", exc)

    result = {
        "plan": clean_plan,
        "plan_name": raw_plan_name,
        "subscription_plan": raw_plan_name,
        "active_plan": active_plan_name,
        "active_plan_name": active_plan_name,
        "pending_plan": pending_plan_data,
        "pending_plan_name": pending_plan_name,
        "pending_plan_id": pending_plan_id,
        "pending_amount": pending_amount,
        "has_pending_plan": has_pending_plan,
        "assigned_plan": assigned_plan_data,
        "plan_expiry": plan_expiry_iso,
        "plan_duration": plan_duration or 30,
        "join_date": join_date_str,
        "email_notifications": bool(email_notif),
        "sms_notifications": bool(sms_notif),
        "marketing_emails": bool(mkt_emails),
        "payment_link": payment_link,
        "payment_link_id": payment_link_id,
        "has_pending_payment_link": has_pending_link,
        "payment_status": payment_status,
        # Comprehensive taken and available plans for Profile Subscription section
        "taken_plans": taken_avail.get("taken_plans", []),
        "available_plans": taken_avail.get("available_plans", []),
        "available_plans_by_type": taken_avail.get("available_plans_by_type", {}),
        "taken_plans_by_type": taken_avail.get("taken_plans_by_type", {}),
        "active_subscriptions": taken_avail.get("active_subscriptions", []),
        "pending_subscriptions": taken_avail.get("pending_subscriptions", []),
        "current_subscription_plan": taken_avail.get("current_subscription_plan"),
        "current_post_plan": taken_avail.get("current_post_plan"),
        "current_verified_tag_plan": taken_avail.get("current_verified_tag_plan"),
        "current_show_on_top_plan": taken_avail.get("current_show_on_top_plan"),
        "has_active_subscription": taken_avail.get("has_active_subscription", bool(active_sub and active_sub.plan)),
        "has_active_post_plan": taken_avail.get("has_active_post_plan", False),
        "has_active_verified_tag": taken_avail.get("has_active_verified_tag", False),
        "has_active_show_on_top": taken_avail.get("has_active_show_on_top", False),
        "has_active_plan": taken_avail.get("has_active_plan", bool(active_sub and active_sub.plan)),
        "total_allowed_listings": taken_avail.get("total_allowed_listings", 0),
        "total_active_listings": taken_avail.get("total_active_listings", 0),
        "remaining_listings": taken_avail.get("remaining_listings", 0),
        "can_post_listing": taken_avail.get("can_post_listing", False),
        "is_listing": taken_avail.get("is_listing", taken_avail.get("can_post_listing", False)),
    }
    try:
        user._resolved_subscription_info = result
        user._resolved_sub_cache_key = current_cache_key
    except Exception:
        pass
    return result


class UpdateProfileSerializer(serializers.ModelSerializer):
    """
    Comprehensive serializer for Admin Profile Setting and user self-service profile.
    Handles Personal Info, Profile Photo, Location/Address, Bio, and dual snake_case/camelCase aliases.
    Supports Subscription Plan & Notification Preferences for frontend AdminTopbar modal.
    """
    avatar = serializers.SerializerMethodField()
    profile_image_url = serializers.SerializerMethodField()
    has_pending_payment_link = serializers.SerializerMethodField()

    pan_card = serializers.SerializerMethodField()
    pan_card_url = serializers.SerializerMethodField()
    aadhar_card = serializers.SerializerMethodField()
    aadhar_card_url = serializers.SerializerMethodField()
    gst_certificate = serializers.SerializerMethodField()
    gst_certificate_url = serializers.SerializerMethodField()
    rera_certificate = serializers.SerializerMethodField()
    rera_certificate_url = serializers.SerializerMethodField()
    electric_bill = serializers.SerializerMethodField()
    electric_bill_url = serializers.SerializerMethodField()
    trade_license = serializers.SerializerMethodField()
    trade_license_url = serializers.SerializerMethodField()
    professional_license = serializers.SerializerMethodField()
    professional_license_url = serializers.SerializerMethodField()

    # Notification Preferences
    email_notifications = serializers.BooleanField(required=False)
    sms_notifications = serializers.BooleanField(required=False)
    marketing_emails = serializers.BooleanField(required=False)

    # Subscription Plan & Expiry
    plan = serializers.SerializerMethodField()
    plan_name = serializers.SerializerMethodField()
    subscription_plan = serializers.SerializerMethodField()
    active_plan = serializers.SerializerMethodField()
    active_plan_name = serializers.SerializerMethodField()
    pending_plan = serializers.SerializerMethodField()
    pending_plan_name = serializers.SerializerMethodField()
    pending_plan_id = serializers.SerializerMethodField()
    pending_amount = serializers.SerializerMethodField()
    has_pending_plan = serializers.SerializerMethodField()
    assigned_plan = serializers.SerializerMethodField()
    plan_expiry = serializers.SerializerMethodField()
    plan_duration = serializers.SerializerMethodField()
    join_date = serializers.SerializerMethodField()

    # Multi-plan breakdown (taken plans, available plans, active subscriptions)
    taken_plans = serializers.SerializerMethodField()
    available_plans = serializers.SerializerMethodField()
    available_plans_by_type = serializers.SerializerMethodField()
    taken_plans_by_type = serializers.SerializerMethodField()
    active_subscriptions = serializers.SerializerMethodField()
    pending_subscriptions = serializers.SerializerMethodField()
    current_subscription_plan = serializers.SerializerMethodField()
    current_post_plan = serializers.SerializerMethodField()
    current_verified_tag_plan = serializers.SerializerMethodField()
    current_show_on_top_plan = serializers.SerializerMethodField()
    has_active_post_plan = serializers.SerializerMethodField()
    has_active_verified_tag = serializers.SerializerMethodField()
    has_active_show_on_top = serializers.SerializerMethodField()
    has_active_plan = serializers.SerializerMethodField()
    total_allowed_listings = serializers.SerializerMethodField()
    total_active_listings = serializers.SerializerMethodField()
    remaining_listings = serializers.SerializerMethodField()
    can_post_listing = serializers.SerializerMethodField()
    is_listing = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    business_name = serializers.SerializerMethodField()
    agency_name = serializers.SerializerMethodField()

    class Meta:
        model = Admin
        fields = [
            "id",
            "user_id",
            "name",
            "email",
            "mobile_number",
            "role",
            "is_admin",
            "profile_image",
            "avatar",
            "profile_image_url",
            "bio",
            "city",
            "locality",
            "pincode",
            "full_address",
            "landmark",
            "date_of_joining",
            "job_type",
            "account_status",
            "is_active",
            "is_verified",
            "is_email_verified",
            "is_mobile_verified",
            "verification_status",
            "verification_requested_at",
            "rejection_reason",
            "document_feedback",
            "payment_status",
            "payment_link",
            "payment_link_id",
            "has_pending_payment_link",
            "plan_type",
            "registered_at",
            "pan_number",
            "aadhar_number",
            "pan_card",
            "pan_card_url",
            "aadhar_card",
            "aadhar_card_url",
            "gst_number",
            "gst_certificate",
            "gst_certificate_url",
            "cin_number",
            "rera_number",
            "rera_certificate",
            "rera_certificate_url",
            "trade",
            "trade_license",
            "trade_license_url",
            "license_number",
            "professional_license",
            "professional_license_url",
            "electric_bill",
            "electric_bill_url",
            # Notification Preferences
            "email_notifications",
            "sms_notifications",
            "marketing_emails",
            # Subscription Plan & Expiry
            "plan",
            "plan_name",
            "subscription_plan",
            "active_plan",
            "active_plan_name",
            "pending_plan",
            "pending_plan_name",
            "pending_plan_id",
            "pending_amount",
            "has_pending_plan",
            "assigned_plan",
            "plan_expiry",
            "plan_duration",
            "join_date",
            "taken_plans",
            "available_plans",
            "available_plans_by_type",
            "taken_plans_by_type",
            "active_subscriptions",
            "pending_subscriptions",
            "current_subscription_plan",
            "current_post_plan",
            "current_verified_tag_plan",
            "current_show_on_top_plan",
            "has_active_post_plan",
            "has_active_verified_tag",
            "has_active_show_on_top",
            "has_active_plan",
            "total_allowed_listings",
            "total_active_listings",
            "remaining_listings",
            "can_post_listing",
            "is_listing",
            "company_name",
            "business_name",
            "agency_name",
        ]
        read_only_fields = [
            "id",
            "user_id",
            "company_name",
            "business_name",
            "agency_name",
            "role",
            "is_admin",
            "registered_at",
            "verification_status",
            "verification_requested_at",
            "rejection_reason",
            "document_feedback",
            "payment_status",
            "payment_link",
            "payment_link_id",
            "has_pending_payment_link",
            "plan_type",
            "pan_card_url",
            "aadhar_card_url",
            "gst_certificate_url",
            "rera_certificate_url",
            "electric_bill_url",
            "trade_license_url",
            "professional_license_url",
            "plan",
            "plan_name",
            "subscription_plan",
            "active_plan",
            "active_plan_name",
            "pending_plan",
            "pending_plan_name",
            "pending_plan_id",
            "pending_amount",
            "has_pending_plan",
            "assigned_plan",
            "plan_expiry",
            "plan_duration",
            "join_date",
            "taken_plans",
            "available_plans",
            "available_plans_by_type",
            "taken_plans_by_type",
            "active_subscriptions",
            "pending_subscriptions",
            "current_subscription_plan",
            "current_post_plan",
            "current_verified_tag_plan",
            "current_show_on_top_plan",
            "has_active_post_plan",
            "has_active_verified_tag",
            "has_active_show_on_top",
            "has_active_plan",
            "total_allowed_listings",
            "total_active_listings",
            "remaining_listings",
            "can_post_listing",
            "is_listing",
        ]

    def get_plan(self, obj):
        return resolve_user_subscription_info(obj).get("plan", "Free")

    def get_plan_name(self, obj):
        return resolve_user_subscription_info(obj).get("plan_name", "Free")

    def get_subscription_plan(self, obj):
        return resolve_user_subscription_info(obj).get("subscription_plan", "Free")

    def get_active_plan(self, obj):
        return resolve_user_subscription_info(obj).get("active_plan", "")

    def get_active_plan_name(self, obj):
        return resolve_user_subscription_info(obj).get("active_plan_name", "")

    def get_pending_plan(self, obj):
        return resolve_user_subscription_info(obj).get("pending_plan", None)

    def get_pending_plan_name(self, obj):
        return resolve_user_subscription_info(obj).get("pending_plan_name", "")

    def get_pending_plan_id(self, obj):
        return resolve_user_subscription_info(obj).get("pending_plan_id", None)

    def get_pending_amount(self, obj):
        return resolve_user_subscription_info(obj).get("pending_amount", 0.0)

    def get_has_pending_plan(self, obj):
        return resolve_user_subscription_info(obj).get("has_pending_plan", False)

    def get_assigned_plan(self, obj):
        return resolve_user_subscription_info(obj).get("assigned_plan", None)

    def get_plan_expiry(self, obj):
        return resolve_user_subscription_info(obj).get("plan_expiry", "2026-12-31")

    def get_plan_duration(self, obj):
        return resolve_user_subscription_info(obj).get("plan_duration", 30)

    def get_join_date(self, obj):
        return resolve_user_subscription_info(obj).get("join_date", "January 2024")

    def get_has_pending_payment_link(self, obj):
        try:
            from .services import sync_user_payment_status
            if obj.payment_status == PaymentStatus.PENDING and (obj.payment_link_id or obj.payment_link):
                if sync_user_payment_status(user=obj):
                    obj.refresh_from_db()
        except Exception:
            pass
        return bool(obj.payment_link and obj.payment_status == PaymentStatus.PENDING)

    def get_taken_plans(self, obj):
        return resolve_user_subscription_info(obj).get("taken_plans", [])

    def get_available_plans(self, obj):
        return resolve_user_subscription_info(obj).get("available_plans", [])

    def get_available_plans_by_type(self, obj):
        return resolve_user_subscription_info(obj).get("available_plans_by_type", {})

    def get_taken_plans_by_type(self, obj):
        return resolve_user_subscription_info(obj).get("taken_plans_by_type", {})

    def get_active_subscriptions(self, obj):
        return resolve_user_subscription_info(obj).get("active_subscriptions", [])

    def get_pending_subscriptions(self, obj):
        return resolve_user_subscription_info(obj).get("pending_subscriptions", [])

    def get_current_subscription_plan(self, obj):
        return resolve_user_subscription_info(obj).get("current_subscription_plan")

    def get_current_post_plan(self, obj):
        return resolve_user_subscription_info(obj).get("current_post_plan")

    def get_current_verified_tag_plan(self, obj):
        return resolve_user_subscription_info(obj).get("current_verified_tag_plan")

    def get_current_show_on_top_plan(self, obj):
        return resolve_user_subscription_info(obj).get("current_show_on_top_plan")

    def get_has_active_post_plan(self, obj):
        return resolve_user_subscription_info(obj).get("has_active_post_plan", False)

    def get_has_active_verified_tag(self, obj):
        return resolve_user_subscription_info(obj).get("has_active_verified_tag", False)

    def get_has_active_show_on_top(self, obj):
        return resolve_user_subscription_info(obj).get("has_active_show_on_top", False)

    def get_has_active_plan(self, obj):
        return resolve_user_subscription_info(obj).get("has_active_plan", False)

    def get_total_allowed_listings(self, obj):
        return resolve_user_subscription_info(obj).get("total_allowed_listings", 0)

    def get_total_active_listings(self, obj):
        return resolve_user_subscription_info(obj).get("total_active_listings", 0)

    def get_remaining_listings(self, obj):
        return resolve_user_subscription_info(obj).get("remaining_listings", 0)

    def get_can_post_listing(self, obj):
        return resolve_user_subscription_info(obj).get("can_post_listing", False)

    def get_is_listing(self, obj):
        return resolve_user_subscription_info(obj).get("is_listing", resolve_user_subscription_info(obj).get("can_post_listing", False))

    def get_company_name(self, obj):
        b_prof = getattr(obj, "builder_profile", None)
        if b_prof and b_prof.company_name:
            return b_prof.company_name
        doc_fb = getattr(obj, "document_feedback", {}) or {}
        gst_doc = doc_fb.get("gst_number", {}) if isinstance(doc_fb, dict) else {}
        if gst_doc.get("company_name"):
            return gst_doc.get("company_name")
        sp_prof = getattr(obj, "service_provider_profile", None)
        if sp_prof and sp_prof.business_name:
            return sp_prof.business_name
        ag_prof = getattr(obj, "agent_profile", None)
        if ag_prof and ag_prof.agency_name:
            return ag_prof.agency_name
        return getattr(obj, "office_name", None) or getattr(obj, "name", "")

    def get_business_name(self, obj):
        return self.get_company_name(obj)

    def get_agency_name(self, obj):
        ag_prof = getattr(obj, "agent_profile", None)
        if ag_prof and ag_prof.agency_name:
            return ag_prof.agency_name
        return self.get_company_name(obj)

    def _file_url(self, file_field):
        if file_field:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(file_field.url)
            return file_field.url
        return ""

    def get_avatar(self, obj):
        return self._file_url(obj.profile_image)

    def get_profile_image_url(self, obj):
        return self._file_url(obj.profile_image)

    def get_pan_card(self, obj):
        return self._file_url(obj.pan_card)

    def get_pan_card_url(self, obj):
        return self._file_url(obj.pan_card)

    def get_aadhar_card(self, obj):
        return self._file_url(obj.aadhar_card)

    def get_aadhar_card_url(self, obj):
        return self._file_url(obj.aadhar_card)

    def get_gst_certificate(self, obj):
        return self._file_url(obj.gst_certificate)

    def get_gst_certificate_url(self, obj):
        return self._file_url(obj.gst_certificate)

    def get_rera_certificate(self, obj):
        return self._file_url(obj.rera_certificate)

    def get_rera_certificate_url(self, obj):
        return self._file_url(obj.rera_certificate)

    def get_electric_bill(self, obj):
        return self._file_url(obj.electric_bill)

    def get_electric_bill_url(self, obj):
        return self._file_url(obj.electric_bill)

    def get_trade_license(self, obj):
        return self._file_url(obj.trade_license or obj.license_file)

    def get_trade_license_url(self, obj):
        return self._file_url(obj.trade_license or obj.license_file)

    def get_professional_license(self, obj):
        return self._file_url(obj.professional_license or obj.license_file)

    def get_professional_license_url(self, obj):
        return self._file_url(obj.professional_license or obj.license_file)

    def to_internal_value(self, data):
        mutable_data = {}
        if hasattr(data, "get"):
            for k in data.keys():
                mutable_data[k] = data.get(k)
        elif isinstance(data, dict):
            mutable_data = data.copy()

        # Handle aliases
        if "fullName" in mutable_data and not mutable_data.get("name"):
            mutable_data["name"] = mutable_data.get("fullName")
        if "adminName" in mutable_data and not mutable_data.get("name"):
            mutable_data["name"] = mutable_data.get("adminName")

        if "mobile" in mutable_data and not mutable_data.get("mobile_number"):
            mutable_data["mobile_number"] = mutable_data.get("mobile")
        if "phone" in mutable_data and not mutable_data.get("mobile_number"):
            mutable_data["mobile_number"] = mutable_data.get("phone")

        if "address" in mutable_data and not mutable_data.get("full_address"):
            mutable_data["full_address"] = mutable_data.get("address")
        if "fullAddress" in mutable_data and not mutable_data.get("full_address"):
            mutable_data["full_address"] = mutable_data.get("fullAddress")

        if "pin" in mutable_data and not mutable_data.get("pincode"):
            mutable_data["pincode"] = mutable_data.get("pin")
        if "pinCode" in mutable_data and not mutable_data.get("pincode"):
            mutable_data["pincode"] = mutable_data.get("pinCode")

        if "jobType" in mutable_data and not mutable_data.get("job_type"):
            mutable_data["job_type"] = normalize_job_type(mutable_data.get("jobType"))

        if "dateOfJoining" in mutable_data and not mutable_data.get("date_of_joining"):
            mutable_data["date_of_joining"] = parse_date_flexible(mutable_data.get("dateOfJoining"))

        for p_num_key in ["panNumber", "pannumber"]:
            if p_num_key in mutable_data and not mutable_data.get("pan_number"):
                mutable_data["pan_number"] = mutable_data.get(p_num_key)

        for a_num_key in ["aadharNumber", "aadharnumber", "adharNumber", "adhar_number", "adharnumber", "adhaar_number", "adhaarNumber"]:
            if a_num_key in mutable_data and not mutable_data.get("aadhar_number"):
                mutable_data["aadhar_number"] = mutable_data.get(a_num_key)

        for g_num_key in ["gstNumber", "gstnumber", "gstin", "GSTIN"]:
            if g_num_key in mutable_data and not mutable_data.get("gst_number"):
                mutable_data["gst_number"] = mutable_data.get(g_num_key)

        for c_num_key in ["cinNumber", "cinnumber", "cin_number", "CIN"]:
            if c_num_key in mutable_data and not mutable_data.get("cin_number"):
                mutable_data["cin_number"] = mutable_data.get(c_num_key)

        # Document uploads from multiple possible upload keys
        file_map = {
            "profile_image": ["profile_image", "profileImage", "avatar", "profilePhoto", "image", "photo"],
            "pan_card": ["pan_card", "panCard", "pancard"],
            "aadhar_card": ["aadhar_card", "aadharCard", "adharcard", "adhar_card", "adhaar_card", "adhaarCard", "adharCard"],
            "electric_bill": ["electric_bill", "electricBill"],
            "rera_certificate": ["rera_certificate", "reraCertificate"],
            "gst_certificate": ["gst_certificate", "gstCertificate"],
            "trade_license": ["trade_license", "tradeLicense"],
            "professional_license": ["professional_license", "professionalLicense", "license_file", "licenseFile"],
        }
        for field, aliases in file_map.items():
            for alias in aliases:
                val = mutable_data.get(alias)
                if val and hasattr(val, "read"):
                    mutable_data[field] = val
                    break

        # Map notification preference aliases
        for ek in ["emailNotifications", "email_notifications"]:
            if ek in mutable_data:
                val = mutable_data.get(ek)
                mutable_data["email_notifications"] = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                break

        for sk in ["smsNotifications", "sms_notifications"]:
            if sk in mutable_data:
                val = mutable_data.get(sk)
                mutable_data["sms_notifications"] = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                break

        for mk in ["marketingEmails", "marketing_emails"]:
            if mk in mutable_data:
                val = mutable_data.get(mk)
                mutable_data["marketing_emails"] = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                break

        return super().to_internal_value(mutable_data)

    def to_representation(self, instance):
        try:
            from .services import sync_user_payment_status
            if getattr(instance, "payment_status", None) == PaymentStatus.PENDING and (getattr(instance, "payment_link_id", None) or getattr(instance, "payment_link", None)):
                if sync_user_payment_status(user=instance):
                    instance.refresh_from_db()
                    if hasattr(instance, "_resolved_subscription_info"):
                        delattr(instance, "_resolved_subscription_info")
        except Exception:
            pass
        if hasattr(instance, "_resolved_subscription_info"):
            try:
                delattr(instance, "_resolved_subscription_info")
                delattr(instance, "_resolved_sub_cache_key")
            except Exception:
                pass
        data = super().to_representation(instance)
        sub_info = resolve_user_subscription_info(instance)
        for k, v in sub_info.items():
            data[k] = v
        data["companyName"] = data.get("company_name")
        data["businessName"] = data.get("business_name")
        data["agencyName"] = data.get("agency_name")
        return data

    def validate(self, data):
        instance = getattr(self, "instance", None)
        instance_id = instance.id if instance else None

        if "email" in data and data["email"]:
            new_email = str(data["email"]).strip()
            if instance and new_email != instance.email:
                if Admin.objects.filter(email__iexact=new_email).exclude(id=instance_id).exists():
                    raise serializers.ValidationError({"email": "This email address is already registered."})

        if "mobile_number" in data and data["mobile_number"]:
            new_mobile = str(data["mobile_number"]).strip()
            if instance and new_mobile != instance.mobile_number:
                if Admin.objects.filter(mobile_number=new_mobile).exclude(id=instance_id).exists():
                    raise serializers.ValidationError({"mobile_number": "This mobile number is already registered."})

        if "rera_number" in data and data["rera_number"]:
            data["rera_number"] = validate_rera_format(data["rera_number"])

        for f_name in ["profile_image", "pan_card", "aadhar_card", "electric_bill", "rera_certificate", "gst_certificate", "trade_license", "professional_license"]:
            if f_name in data and hasattr(data[f_name], "read"):
                validate_upload(data[f_name])

        return data

    def update(self, instance, validated_data):
        # Prevent post-verification tampering of legal identity fields
        if getattr(instance, "is_verified", False):
            locked_fields = {
                "pan_number": "PAN Number",
                "aadhar_number": "Aadhaar Number",
                "gst_number": "GSTIN",
                "cin_number": "Corporate Identification Number (CIN)",
            }
            for l_field, label in locked_fields.items():
                if l_field in validated_data:
                    old_v = str(getattr(instance, l_field, "") or "").strip().upper()
                    new_v = str(validated_data[l_field] or "").strip().upper()
                    if l_field == "aadhar_number":
                        clean_old = old_v.replace(" ", "").replace("-", "")
                        clean_new = new_v.replace(" ", "").replace("-", "")
                        if clean_old.endswith(clean_new[-4:]) or clean_new.endswith(clean_old[-4:]):
                            continue
                    if old_v and new_v and old_v != new_v:
                        raise serializers.ValidationError({
                            l_field: f"Your account is verified. {label} cannot be modified directly. Please contact CityNest support."
                        })

        file_fields = [
            "profile_image", "pan_card", "aadhar_card", "electric_bill",
            "rera_certificate", "gst_certificate", "trade_license", "professional_license"
        ]
        file_aliases = {
            "profile_image": ["profile_image", "profileImage", "avatar", "profilePhoto", "image", "photo"],
            "pan_card": ["pan_card", "panCard", "pancard"],
            "aadhar_card": ["aadhar_card", "aadharCard", "adharcard", "adhar_card", "adhaar_card", "adhaarCard", "adharCard"],
            "electric_bill": ["electric_bill", "electricBill"],
            "rera_certificate": ["rera_certificate", "reraCertificate"],
            "gst_certificate": ["gst_certificate", "gstCertificate"],
            "trade_license": ["trade_license", "tradeLicense"],
            "professional_license": ["professional_license", "professionalLicense", "license_file", "licenseFile"],
        }
        for field in file_fields:
            file_obj = validated_data.pop(field, None)
            if not file_obj and hasattr(self, "initial_data"):
                for alias in file_aliases.get(field, [field]):
                    val = self.initial_data.get(alias)
                    if val and hasattr(val, "read"):
                        file_obj = val
                        break
            if file_obj:
                validate_upload(file_obj)
                setattr(instance, field, file_obj)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()
        return instance


class EmailOTPVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    email_otp = serializers.CharField(max_length=6, required=False, allow_blank=True)
    otp = serializers.CharField(max_length=6, required=False, allow_blank=True, write_only=True)

    def validate(self, data):
        code = (data.get("email_otp") or data.get("otp") or "").strip()
        if not code:
            raise serializers.ValidationError({"email_otp": "This field is required."})
        user = Admin.objects.filter(email__iexact=data.get("email")).first()
        if not user:
            raise serializers.ValidationError({"email": "User with this email not found"})
        if not user.verification_expiry or user.verification_expiry < timezone.now():
            raise serializers.ValidationError({"otp": "OTP has expired"})
        if user.email_otp != code and user.otp != code:
            raise serializers.ValidationError({"otp": "Invalid OTP"})
        data["user"] = user
        return data


class TemporaryUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TemporaryUpdate
        fields = ["id", "field_name", "new_value", "otp", "created_at", "expires_at"]


class AdminUserAdminPatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Admin
        fields = ["name", "email", "mobile_number", "is_active", "verification_status"]


class AdminUserDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Admin
        fields = [
            "user_id",
            "name",
            "email",
            "mobile_number",
            "deleted_email",
            "deleted_mobile_number",
            "is_active",
            "is_admin",
            "is_verified",
            "is_mobile_verified",
            "is_email_verified",
            "registered_at",
            "role",
            "verification_status",
            "payment_status",
            "plan_type",
            "trial_ends_at",
            "subscription_ends_at",
        ]

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        prof = getattr(instance, "service_provider_profile", None)
        if not prof and getattr(instance, "role", None) == UserRoles.SERVICE_PROVIDER:
            from ServiceProvider.models import ServiceProviderProfile
            prof = ServiceProviderProfile.objects.filter(user=instance).first()
        if prof:
            exp = prof.experience_years if prof.experience_years is not None else 1
            rep["experience_years"] = exp
            rep["experienceYears"] = exp
            rep["years_of_experience"] = exp
            rep["yearsOfExperience"] = exp
            rep["year_of_experience"] = exp
            rep["yearOfExperience"] = exp
            rep["years_experience"] = exp
            rep["yearsExperience"] = exp
            rep["experience"] = exp
            rep["business_name"] = prof.business_name or rep.get("name", "")
            rep["businessName"] = rep["business_name"]
        return rep


class AdminUserManagementSerializer(serializers.ModelSerializer):
    """
    Comprehensive serializer for Admin Manage Clients and Add New User form.
    Supports all 5 roles: Buyer, Owner, Builder, BuilderAgent, ServiceProvider (plus Admin / CityNestAgent).
    Handles snake_case and camelCase field aliases, document uploads, and location data.
    """
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    full_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    mobile = serializers.CharField(write_only=True, required=False, allow_blank=True)
    reraNumber = serializers.CharField(write_only=True, required=False, allow_blank=True)
    fullAddress = serializers.CharField(write_only=True, required=False, allow_blank=True)
    subscriptionPlan = serializers.CharField(write_only=True, required=False, allow_blank=True)
    cinNumber = serializers.CharField(write_only=True, required=False, allow_blank=True)

    role = serializers.CharField(required=True)
    plan_type = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    account_status = serializers.CharField(required=False, allow_blank=True)

    # Document upload fields
    panCard = serializers.FileField(write_only=True, required=False)
    aadharCard = serializers.FileField(write_only=True, required=False)
    electricBill = serializers.FileField(write_only=True, required=False)
    reraCertificate = serializers.FileField(write_only=True, required=False)
    tradeLicense = serializers.FileField(write_only=True, required=False)
    gstCertificate = serializers.FileField(write_only=True, required=False)
    professionalLicense = serializers.FileField(write_only=True, required=False)
    profilePhoto = serializers.FileField(write_only=True, required=False)

    class Meta:
        model = Admin
        fields = [
            "id",
            "user_id",
            "name",
            "full_name",
            "email",
            "mobile_number",
            "mobile",
            "password",
            "role",
            "account_status",
            "suspension_reason",
            "internal_notes",
            "is_active",
            "is_verified",
            "is_mobile_verified",
            "is_email_verified",
            "verification_status",
            "document_feedback",
            "plan_type",
            "subscriptionPlan",
            "city",
            "locality",
            "pincode",
            "full_address",
            "fullAddress",
            "landmark",
            "rera_number",
            "reraNumber",
            "cin_number",
            "cinNumber",
            # Files
            "pan_card",
            "panCard",
            "aadhar_card",
            "aadharCard",
            "electric_bill",
            "electricBill",
            "rera_certificate",
            "reraCertificate",
            "trade_license",
            "tradeLicense",
            "gst_certificate",
            "gstCertificate",
            "professional_license",
            "professionalLicense",
            "profile_image",
            "profilePhoto",
            "registered_at",
            "trial_ends_at",
            "subscription_ends_at",
        ]
        read_only_fields = [
            "id",
            "user_id",
            "registered_at",
            "trial_ends_at",
            "subscription_ends_at",
        ]
        extra_kwargs = {
            "name": {"required": False},
            "mobile_number": {"required": False, "validators": []},
            "email": {"required": False, "validators": []},
        }

    def _file_url(self, file_field):
        if file_field:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(file_field.url)
            return file_field.url
        return None

    def to_internal_value(self, data):
        # Support QueryDict or standard dict
        data = data.copy() if hasattr(data, "copy") else dict(data)

        # Alias mappings
        alias_map = {
            "fullName": "name",
            "full_name": "name",
            "mobile": "mobile_number",
            "reraNumber": "rera_number",
            "fullAddress": "full_address",
            "subscriptionPlan": "plan_type",
            "status": "account_status",
            "panCard": "pan_card",
            "pancard": "pan_card",
            "pan_card": "pan_card",
            "aadharCard": "aadhar_card",
            "aadhar_card": "aadhar_card",
            "adharcard": "aadhar_card",
            "adharCard": "aadhar_card",
            "adhar_card": "aadhar_card",
            "adhaar_card": "aadhar_card",
            "adhaarCard": "aadhar_card",
            "panNumber": "pan_number",
            "pannumber": "pan_number",
            "aadharNumber": "aadhar_number",
            "aadharnumber": "aadhar_number",
            "adharNumber": "aadhar_number",
            "adharnumber": "aadhar_number",
            "adhar_number": "aadhar_number",
            "adhaar_number": "aadhar_number",
            "adhaarNumber": "aadhar_number",
            "gstNumber": "gst_number",
            "cinNumber": "cin_number",
            "cinnumber": "cin_number",
            "licenseNumber": "license_number",
            "electricBill": "electric_bill",
            "reraCertificate": "rera_certificate",
            "tradeLicense": "trade_license",
            "gstCertificate": "gst_certificate",
            "professionalLicense": "professional_license",
            "profilePhoto": "profile_image",
            "profileImage": "profile_image",
            "avatar": "profile_image",
        }
        for alias, target in alias_map.items():
            if alias in data and target not in data:
                data[target] = data[alias]

        if "role" in data and data["role"]:
            val = str(data["role"]).strip().upper().replace("-", "_").replace(" ", "_")
            role_map = {
                "BUYER": UserRoles.BUYER,
                "OWNER": UserRoles.OWNER,
                "BUILDER": UserRoles.BUILDER,
                "BUILDERAGENT": UserRoles.BUILDER_AGENT,
                "BUILDER_AGENT": UserRoles.BUILDER_AGENT,
                "SERVICEPROVIDER": UserRoles.SERVICE_PROVIDER,
                "SERVICE_PROVIDER": UserRoles.SERVICE_PROVIDER,
                "CITY_NEST_AGENT": UserRoles.CITY_NEST_AGENT,
                "CITYNESTAGENT": UserRoles.CITY_NEST_AGENT,
                "ADMIN": UserRoles.ADMIN,
            }
            if val in role_map:
                data["role"] = role_map[val]

        if "plan_type" in data and data["plan_type"]:
            p = str(data["plan_type"]).strip().lower()
            if p == "free":
                data["plan_type"] = PlanTypes.FREE
            else:
                data["plan_type"] = PlanTypes.PAID

        if "account_status" in data and data["account_status"]:
            s = str(data["account_status"]).strip().capitalize()
            if s in ("Active", "Suspended", "Banned"):
                data["account_status"] = s

        return super().to_internal_value(data)

    def validate_role(self, value):
        val_str = str(value or "").strip()
        normalized = val_str.upper().replace("-", "_").replace(" ", "_")
        role_map = {
            "BUYER": UserRoles.BUYER,
            "OWNER": UserRoles.OWNER,
            "BUILDER": UserRoles.BUILDER,
            "BUILDERAGENT": UserRoles.BUILDER_AGENT,
            "BUILDER_AGENT": UserRoles.BUILDER_AGENT,
            "SERVICEPROVIDER": UserRoles.SERVICE_PROVIDER,
            "SERVICE_PROVIDER": UserRoles.SERVICE_PROVIDER,
            "CITY_NEST_AGENT": UserRoles.CITY_NEST_AGENT,
            "CITYNESTAGENT": UserRoles.CITY_NEST_AGENT,
            "ADMIN": UserRoles.ADMIN,
        }
        if normalized not in role_map:
            raise serializers.ValidationError(f"Invalid role '{value}'. Supported: Buyer, Owner, Builder, BuilderAgent, ServiceProvider.")
        return role_map[normalized]

    def validate(self, attrs):
        is_create = self.instance is None

        # Resolve name
        name = attrs.get("name")
        if is_create and not name:
            raise serializers.ValidationError({"name": "Full Name is required."})

        # Resolve mobile number
        mobile = attrs.get("mobile_number")
        if is_create and not mobile:
            raise serializers.ValidationError({"mobile_number": "Mobile number is required."})

        # Resolve role
        role = attrs.get("role")
        if is_create and not role:
            raise serializers.ValidationError({"role": "Role is required."})

        # Check unique mobile
        if mobile:
            qs = Admin.objects.filter(mobile_number=mobile)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"mobile_number": "A user with this mobile number already exists."})

        # Check unique email
        email = attrs.get("email")
        if email:
            qs = Admin.objects.filter(email=email)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"email": "A user with this email already exists."})

        # Normalize plan_type
        plan_type = attrs.get("plan_type")
        if plan_type:
            plan_clean = str(plan_type).strip().lower()
            if plan_clean == "free":
                attrs["plan_type"] = PlanTypes.FREE
            else:
                attrs["plan_type"] = PlanTypes.PAID

        # Sync license_file with trade_license if provided
        if attrs.get("trade_license") and not attrs.get("license_file"):
            attrs["license_file"] = attrs["trade_license"]

        if attrs.get("rera_number"):
            attrs["rera_number"] = validate_rera_format(attrs["rera_number"])
        if attrs.get("reraNumber"):
            attrs["reraNumber"] = validate_rera_format(attrs["reraNumber"])

        return attrs

    def create(self, validated_data):
        from django.utils.crypto import get_random_string

        password = validated_data.pop("password", None)
        if not password:
            password = get_random_string(12)

        name = validated_data.pop("name")
        email = validated_data.pop("email", None)
        mobile_number = validated_data.pop("mobile_number")

        # Set default verification and active status for admin-created users
        validated_data.setdefault("is_verified", True)
        validated_data.setdefault("is_active", True)
        validated_data.setdefault("is_mobile_verified", True)
        validated_data.setdefault("is_email_verified", True)
        validated_data.setdefault("verification_status", VerificationStatus.VERIFIED)
        validated_data.setdefault("account_status", AccountStatus.ACTIVE)

        # Strip write-only alias keys
        alias_keys = (
            "mobile", "fullName", "full_name", "reraNumber", "fullAddress",
            "subscriptionPlan", "cinNumber", "panCard", "aadharCard", "electricBill",
            "reraCertificate", "tradeLicense", "gstCertificate", "professionalLicense",
            "profilePhoto", "planId", "plan_id", "planAmount", "plan_amount",
            "planPrice", "plan_price", "customAmount", "custom_amount"
        )
        for k in alias_keys:
            validated_data.pop(k, None)

        user = Admin.objects.create_user(
            name=name,
            email=email,
            mobile_number=mobile_number,
            password=password,
            **validated_data,
        )

        # Attach SubscriptionPlan if plan_id or plan_type provided
        selected_plan = None
        if hasattr(self, "initial_data"):
            from Subscriptions.models import SubscriptionPlan
            raw_val = (
                self.initial_data.get("planId")
                or self.initial_data.get("plan_id")
                or self.initial_data.get("subscriptionPlan")
                or self.initial_data.get("subscription_plan")
                or self.initial_data.get("plan")
                or self.initial_data.get("planName")
                or self.initial_data.get("plan_name")
            )
            if raw_val not in (None, ""):
                if isinstance(raw_val, int) or (isinstance(raw_val, str) and raw_val.strip().isdigit()):
                    try:
                        selected_plan = SubscriptionPlan.objects.filter(pk=int(raw_val), is_active=True).first()
                    except (ValueError, TypeError):
                        pass
                elif str(raw_val).strip().upper() not in ("FREE", "PAID"):
                    selected_plan = SubscriptionPlan.objects.filter(name__iexact=str(raw_val).strip(), is_active=True).first()
                    if not selected_plan:
                        selected_plan = SubscriptionPlan.objects.filter(name__icontains=str(raw_val).strip(), is_active=True).first()

        if not selected_plan and user.plan_type:
            selected_plan = get_active_role_plan(user.role, plan_type=user.plan_type)

        if selected_plan:
            user.plan_type = PlanTypes.FREE if getattr(selected_plan, "price", 0) == 0 else PlanTypes.PAID
            apply_plan_dates(user, selected_plan)
            user.save(
                update_fields=[
                    "plan_type",
                    "plan_started_at",
                    "trial_ends_at",
                    "subscription_ends_at",
                    "listings_deactivate_at",
                ]
            )
            create_user_subscription_record(user, selected_plan)
            user._role_plan = selected_plan
        elif user.plan_type:
            now = timezone.now()
            days = 90 if user.plan_type == PlanTypes.PAID else 30
            user.plan_started_at = now
            user.subscription_ends_at = now + timezone.timedelta(days=days)
            user.save(update_fields=["plan_started_at", "subscription_ends_at"])

        # Sync AgentAddress if address/city provided
        if user.city or user.full_address:
            try:
                AgentAddress.objects.update_or_create(
                    agent=user,
                    defaults={
                        "line1": user.full_address or "",
                        "line2": user.locality or "",
                        "city": user.city or "",
                        "pin": user.pincode or "",
                        "state": "",
                    },
                )
            except Exception:
                pass

        return user

    def update(self, instance, validated_data):
        # Strip write-only alias keys
        alias_keys = (
            "mobile", "fullName", "full_name", "reraNumber", "fullAddress",
            "subscriptionPlan", "cinNumber", "panCard", "aadharCard", "electricBill",
            "reraCertificate", "tradeLicense", "gstCertificate", "professionalLicense",
            "profilePhoto", "planId", "plan_id", "planAmount", "plan_amount",
            "planPrice", "plan_price", "customAmount", "custom_amount"
        )
        for k in alias_keys:
            validated_data.pop(k, None)

        password = validated_data.pop("password", None)
        if password:
            instance.set_password(password)

        account_status = validated_data.get("account_status")
        if account_status:
            if account_status in (AccountStatus.SUSPENDED, AccountStatus.BANNED):
                instance.is_active = False
            elif account_status == AccountStatus.ACTIVE:
                instance.is_active = True

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # Check if plan is being updated
        if hasattr(self, "initial_data"):
            from Subscriptions.models import SubscriptionPlan
            raw_val = (
                self.initial_data.get("planId")
                or self.initial_data.get("plan_id")
                or self.initial_data.get("subscriptionPlan")
                or self.initial_data.get("subscription_plan")
                or self.initial_data.get("plan")
                or self.initial_data.get("planName")
                or self.initial_data.get("plan_name")
            )
            new_plan = None
            if raw_val not in (None, ""):
                if isinstance(raw_val, int) or (isinstance(raw_val, str) and raw_val.strip().isdigit()):
                    try:
                        new_plan = SubscriptionPlan.objects.filter(pk=int(raw_val), is_active=True).first()
                    except (ValueError, TypeError):
                        pass
                elif str(raw_val).strip().upper() not in ("FREE", "PAID"):
                    new_plan = SubscriptionPlan.objects.filter(name__iexact=str(raw_val).strip(), is_active=True).first()
                    if not new_plan:
                        new_plan = SubscriptionPlan.objects.filter(name__icontains=str(raw_val).strip(), is_active=True).first()

            if new_plan:
                instance.plan_type = PlanTypes.FREE if getattr(new_plan, "price", 0) == 0 else PlanTypes.PAID
                apply_plan_dates(instance, new_plan)
                create_user_subscription_record(instance, new_plan)
                instance._role_plan = new_plan

        instance.save()

        # Sync AgentAddress
        if instance.city or instance.full_address:
            try:
                AgentAddress.objects.update_or_create(
                    agent=instance,
                    defaults={
                        "line1": instance.full_address or "",
                        "line2": instance.locality or "",
                        "city": instance.city or "",
                        "pin": instance.pincode or "",
                        "state": "",
                    },
                )
            except Exception:
                pass

        return instance

    def to_representation(self, instance):
        try:
            from .services import sync_user_payment_status
            if getattr(instance, "payment_status", None) == PaymentStatus.PENDING and (getattr(instance, "payment_link_id", None) or getattr(instance, "payment_link", None)):
                if sync_user_payment_status(user=instance):
                    instance.refresh_from_db()
        except Exception:
            pass
        role_label = instance.role
        if role_label == UserRoles.BUILDER_AGENT:
            role_label = "Builder Agent"
        elif role_label == UserRoles.SERVICE_PROVIDER:
            role_label = "Service Provider"
        elif role_label == UserRoles.BUYER:
            role_label = "Buyer"
        elif role_label == UserRoles.OWNER:
            role_label = "Owner"
        elif role_label == UserRoles.BUILDER:
            role_label = "Builder"

        created_str = instance.registered_at.strftime("%Y-%m-%d") if instance.registered_at else "just now"
        plan_expiry_str = instance.subscription_ends_at.strftime("%Y-%m-%d") if instance.subscription_ends_at else ""

        status_val = instance.account_status or ("Active" if instance.is_active else "Suspended")

        # Resolve user subscription plan, amount, and taken/available plans
        from Subscriptions.models import UserSubscription, SubscriptionPlan
        from Payments.models import PaymentTransaction, PaymentPurpose

        sub_summary = {}
        try:
            from Subscriptions.services import get_user_taken_and_available_plans
            sub_summary = get_user_taken_and_available_plans(instance)
        except Exception:
            pass

        # Resolve user activity summary (Listings, Advertising, Leads, Chats)
        act_summary = {}
        try:
            activity_map = self.context.get("activity_map") if hasattr(self, "context") and self.context else None
            if activity_map and instance.user_id in activity_map:
                act_summary = activity_map[instance.user_id]
            else:
                from .services import get_user_activity_summary
                act_summary = get_user_activity_summary(instance)
        except Exception:
            act_summary = {}

        listings_info = act_summary.get("listings", {})
        ads_info = act_summary.get("advertising", {})
        interactions_info = act_summary.get("interactions", {})

        plan = None
        txn_amount = None

        if getattr(instance, "_role_plan", None):
            plan = instance._role_plan

        if not plan:
            try:
                subs = list(instance.subscriptions.all()) if hasattr(instance, "subscriptions") else []
                if subs:
                    sub = next((s for s in subs if s.status in ("PENDING_PAYMENT", "ACTIVE")), subs[0])
                    if sub and sub.plan:
                        plan = sub.plan
                else:
                    sub = UserSubscription.objects.select_related("plan").filter(user=instance).order_by("-id").first()
                    if sub and sub.plan:
                        plan = sub.plan
            except Exception:
                pass

        if not plan:
            try:
                from django.db.models import Q
                role_key = str(instance.role or "").strip().upper().replace(" ", "_").replace("-", "_")
                if role_key in ("BUILDER_AGENT", "AGENT", "BUILDERAGENT"):
                    role_key = "AGENT"
                elif role_key in ("CITY_NEST_AGENT", "CITYNESTAGENT", "FIELD_AGENT"):
                    role_key = "AGENT"
                elif role_key in ("SERVICEPROVIDER", "SERVICE_PROVIDER"):
                    role_key = "SERVICE_PROVIDER"

                qs = SubscriptionPlan.objects.filter(is_active=True).filter(
                    Q(role_type=role_key) | Q(role_type__iexact=instance.role)
                )
                if instance.plan_type == PlanTypes.PAID:
                    plan = qs.exclude(price=0).order_by("display_order", "price").first()
                elif instance.plan_type == PlanTypes.FREE:
                    plan = qs.filter(price=0).order_by("display_order", "id").first()
                if not plan:
                    plan = qs.order_by("display_order", "price").first()
            except Exception:
                pass

        plan_price = float(plan.price) if plan and plan.price is not None else 0.0
        plan_name = plan.name if plan else (instance.plan_type or "Free")
        plan_id = plan.id if plan else None
        plan_duration = plan.duration_days if plan and plan.duration_days else (90 if instance.plan_type == PlanTypes.PAID else 30)
        currency = getattr(plan, "currency", "INR") if plan else "INR"

        plan_data = None
        if plan:
            try:
                from Subscriptions.serializers import SubscriptionPlanSerializer
                plan_data = SubscriptionPlanSerializer(plan).data
            except Exception:
                pass

        from LoginAccess.digio_service import build_user_verification_badges
        v_badges = build_user_verification_badges(instance)

        rep = {
            "id": instance.pk,
            "user_id": instance.user_id,
            "name": instance.name,
            "mobile": instance.mobile_number,
            "mobile_number": instance.mobile_number,
            "email": instance.email or "",
            "role": role_label,
            "role_code": instance.role,
            "status": status_val,
            "account_status": status_val,
            "suspension_reason": instance.suspension_reason or "",
            "internal_notes": instance.internal_notes or [],
            "is_active": instance.is_active,
            "is_verified": instance.is_verified,
            "is_mobile_verified": instance.is_mobile_verified,
            "is_email_verified": instance.is_email_verified,
            "is_kyc_verified": instance.verification_status == VerificationStatus.VERIFIED,
            "verification_status": instance.verification_status,
            "verification_mode": v_badges.get("verification_mode", "AUTOMATED_REGISTRY"),
            "verification_badges": v_badges,
            "is_aadhaar_verified": v_badges.get("aadhaar", {}).get("is_verified", False),
            "is_pan_verified": v_badges.get("pan", {}).get("is_verified", False),
            "is_gst_verified": v_badges.get("gstin", {}).get("is_verified", False),
            "is_cin_verified": v_badges.get("cin", {}).get("is_verified", False),
            "is_rera_verified": v_badges.get("rera", {}).get("is_verified", False),
            "masked_aadhar": v_badges.get("aadhaar", {}).get("masked_number", ""),
            "city": instance.city or "",
            "locality": instance.locality or "",
            "pincode": instance.pincode or "",
            "full_address": instance.full_address or "",
            "landmark": instance.landmark or "",
            "rera_number": instance.rera_number or "",
            # Subscription & Plan details
            "subscription_plan": plan_name,
            "plan_name": plan_name,
            "plan_type": instance.plan_type or (getattr(plan, "plan_type", "PAID") if plan_price > 0 else "FREE"),
            "plan_amount": plan_price,
            "plan_price": plan_price,
            "amount": plan_price,
            "price": plan_price,
            "currency": currency,
            "plan": plan_name[:-5].strip() if plan_name and plan_name.lower().endswith(" plan") and len(plan_name) > 5 else (plan_name or "Free"),
            "plan_id": plan_id,
            "plan_duration": plan_duration,
            "plan_expiry": plan_expiry_str,
            "email_notifications": bool(instance.email_notifications),
            "sms_notifications": bool(instance.sms_notifications),
            "marketing_emails": bool(instance.marketing_emails),
            "join_date": instance.registered_at.strftime("%B %Y") if instance.registered_at else "January 2024",
            "selected_plan": plan_data,
            # Multi-plan breakdown (taken plans, available plans, active subscriptions)
            "taken_plans": sub_summary.get("taken_plans", []),
            "available_plans": sub_summary.get("available_plans", []),
            "available_plans_by_type": sub_summary.get("available_plans_by_type", {}),
            "taken_plans_by_type": sub_summary.get("taken_plans_by_type", {}),
            "active_subscriptions": sub_summary.get("active_subscriptions", []),
            "pending_subscriptions": sub_summary.get("pending_subscriptions", []),
            "current_subscription_plan": sub_summary.get("current_subscription_plan"),
            "current_post_plan": sub_summary.get("current_post_plan"),
            "current_verified_tag_plan": sub_summary.get("current_verified_tag_plan"),
            "current_show_on_top_plan": sub_summary.get("current_show_on_top_plan"),
            "has_active_post_plan": sub_summary.get("has_active_post_plan", False),
            "has_active_verified_tag": sub_summary.get("has_active_verified_tag", False),
            "has_active_show_on_top": sub_summary.get("has_active_show_on_top", False),
            "has_active_plan": sub_summary.get("has_active_plan", False),
            "total_allowed_listings": sub_summary.get("total_allowed_listings", 0),
            "total_active_listings": sub_summary.get("total_active_listings", 0),
            "remaining_listings": sub_summary.get("remaining_listings", 0),
            "can_post_listing": sub_summary.get("can_post_listing", True),
            "is_listing": sub_summary.get("is_listing", sub_summary.get("can_post_listing", True)),
            "payment_status": instance.payment_status,
            "payment_link": getattr(instance, "payment_link", "") or "",
            "payment_link_id": getattr(instance, "payment_link_id", "") or "",
            "has_payment_link": bool(getattr(instance, "payment_link", None)),
            "has_pending_payment_link": bool(getattr(instance, "payment_link", None) and getattr(instance, "payment_status", None) == PaymentStatus.PENDING),
            "created_at": created_str,
            # Document URLs & KYC Info
            "pan_number": instance.pan_number or "",
            "aadhar_number": instance.aadhar_number or "",
            "pan_card": self._file_url(instance.pan_card),
            "pan_card_url": self._file_url(instance.pan_card),
            "aadhar_card": self._file_url(instance.aadhar_card),
            "aadhar_card_url": self._file_url(instance.aadhar_card),
            "electric_bill": self._file_url(instance.electric_bill),
            "electric_bill_url": self._file_url(instance.electric_bill),
            "rera_certificate": self._file_url(instance.rera_certificate),
            "rera_certificate_url": self._file_url(instance.rera_certificate),
            "trade_license": self._file_url(instance.trade_license or instance.license_file),
            "trade_license_url": self._file_url(instance.trade_license or instance.license_file),
            "gst_number": instance.gst_number or "",
            "cin_number": instance.cin_number or "",
            "gst_certificate": self._file_url(instance.gst_certificate),
            "gst_certificate_url": self._file_url(instance.gst_certificate),
            "trade": instance.trade or "",
            "license_number": instance.license_number or "",
            "professional_license": self._file_url(instance.professional_license),
            "professional_license_url": self._file_url(instance.professional_license),
            "profile_image": self._file_url(instance.profile_image),
            "profile_image_url": self._file_url(instance.profile_image),
            # Activity, Advertising & Engagement Intelligence (Admin-only)
            "activity_summary": act_summary,
            "total_listings": listings_info.get("total", 0),
            "active_listings": listings_info.get("active", 0),
            "pending_listings": listings_info.get("pending", 0),
            "sold_rented_listings": listings_info.get("sold_rented", 0),
            "builder_projects_count": listings_info.get("builder_projects", 0),
            "service_listings_count": listings_info.get("service_listings", 0),
            "active_service_listings_count": listings_info.get("active_service_listings", 0),
            "total_banner_campaigns": ads_info.get("total_campaigns", 0),
            "total_advertisements": ads_info.get("total_campaigns", 0),
            "total_ads": ads_info.get("total_campaigns", 0),
            "total_advertise_posted": ads_info.get("total_campaigns", 0),
            "total_advertisements_posted": ads_info.get("total_campaigns", 0),
            "active_banner_campaigns": ads_info.get("active_campaigns", 0),
            "active_advertisements": ads_info.get("active_campaigns", 0),
            "active_ads": ads_info.get("active_campaigns", 0),
            "pending_advertisements": ads_info.get("pending_campaigns", 0),
            "queued_banner_campaigns": ads_info.get("queued_campaigns", 0),
            "queued_advertisements": ads_info.get("queued_campaigns", 0),
            "expired_advertisements": ads_info.get("expired_campaigns", 0),
            "totalAdvertisements": ads_info.get("total_campaigns", 0),
            "totalAds": ads_info.get("total_campaigns", 0),
            "totalAdvertisePosted": ads_info.get("total_campaigns", 0),
            "activeAdvertisements": ads_info.get("active_campaigns", 0),
            "total_ad_impressions": ads_info.get("total_impressions", 0),
            "total_ad_clicks": ads_info.get("total_clicks", 0),
            "total_ad_spend": ads_info.get("total_spend", 0.0),
            "total_inquiries_received": interactions_info.get("inquiries_received", 0),
            "unique_inquirers": interactions_info.get("unique_inquirers", 0),
            "total_chats_received": interactions_info.get("chat_threads_received", 0),
            "unique_chat_buyers": interactions_info.get("unique_chat_buyers", 0),
            "site_visits_received": interactions_info.get("site_visits_received", 0),
            "wishlist_saves": interactions_info.get("wishlist_saves", 0),
            "contact_reveals_received": interactions_info.get("contact_reveals_received", 0),
            "service_bookings_received": interactions_info.get("service_bookings_received", 0),
            "unique_buyers_interacted": interactions_info.get("unique_buyers_interacted", 0),
            "inquiries_submitted": interactions_info.get("inquiries_submitted", 0),
            "chat_threads_initiated": interactions_info.get("chat_threads_initiated", 0),
            "unique_sellers_contacted": interactions_info.get("unique_sellers_contacted", 0),
            "contacts_unlocked": interactions_info.get("contacts_unlocked", 0),
            "service_bookings_made": interactions_info.get("service_bookings_made", 0),
            "properties_wishlisted": interactions_info.get("properties_wishlisted", 0),
            "unique_users_interacted": interactions_info.get("unique_users_interacted", 0),
        }

        # Itemized items & interactions (when items_map provided in context)
        items_map = self.context.get("items_map") if hasattr(self, "context") and self.context else None
        if items_map and instance.user_id in items_map:
            u_item_data = items_map[instance.user_id]
            rep["created_items"] = {
                k: v for k, v in u_item_data.items()
                if k not in ("user_id", "name", "role", "email", "mobile_number", "summary")
            }
            rep["created_items_summary"] = u_item_data.get("summary", {})

        # Attach service provider profile details (including experience) if applicable
        prof = getattr(instance, "service_provider_profile", None)
        if not prof and getattr(instance, "role", None) == UserRoles.SERVICE_PROVIDER:
            from ServiceProvider.models import ServiceProviderProfile
            prof = ServiceProviderProfile.objects.filter(user=instance).first()
        if prof:
            exp = prof.experience_years if prof.experience_years is not None else 1
            rep["experience_years"] = exp
            rep["experienceYears"] = exp
            rep["years_of_experience"] = exp
            rep["yearsOfExperience"] = exp
            rep["year_of_experience"] = exp
            rep["yearOfExperience"] = exp
            rep["years_experience"] = exp
            rep["yearsExperience"] = exp
            rep["experience"] = exp
            rep["business_name"] = prof.business_name or rep.get("name", "")
            rep["businessName"] = rep["business_name"]

        return rep


class AdminBulkSuspendSerializer(serializers.Serializer):
    user_ids = serializers.ListField(
        child=serializers.CharField(),
        min_length=1,
        help_text="List of user IDs (user_id string or integer PK) to suspend."
    )
    reason = serializers.CharField(
        required=True,
        allow_blank=False,
        help_text="Reason for suspension."
    )


class AdminAddUserNoteSerializer(serializers.Serializer):
    note = serializers.CharField(
        required=True,
        allow_blank=False,
        help_text="Content of the internal note."
    )


def format_relative_time(dt):
    if not dt:
        return "Just now"
    now = timezone.now()
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min ago" if minutes < 10 else f"{minutes} minutes ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours > 1 else ''} ago"
    days = hours // 24
    if days < 30:
        return f"{days} day{'s' if days > 1 else ''} ago"
    months = days // 30
    if months < 12:
        return f"{months} month{'s' if months > 1 else ''} ago"
    years = months // 12
    return f"{years} year{'s' if years > 1 else ''} ago"


class InAppNotificationSerializer(serializers.ModelSerializer):
    """
    Dual-key serialization matching both backend standards and frontend navbar dropdown expectations:
    - 'read' and 'is_read'
    - 'type' and 'notification_type'
    - 'time' formatted human-readable relative time (e.g. '2 hours ago')
    """
    time = serializers.SerializerMethodField()
    read = serializers.BooleanField(source="is_read")
    type = serializers.CharField(source="notification_type")

    web_push_options = serializers.SerializerMethodField()

    class Meta:
        model = InAppNotification
        fields = [
            "id",
            "title",
            "message",
            "notification_type",
            "type",
            "action_url",
            "metadata",
            "is_read",
            "read",
            "is_resolved",
            "expires_at",
            "web_push_options",
            "time",
            "created_at",
        ]

    def get_time(self, obj):
        return format_relative_time(obj.created_at)

    def get_web_push_options(self, obj):
        return {
            "title": obj.title,
            "body": obj.message,
            "icon": "/static/images/citynest-logo.png",
            "badge": "/static/images/citynest-badge.png",
            "tag": f"notif-{obj.id}",
            "data": {
                "id": obj.id,
                "url": obj.action_url or "/dashboard",
                "notification_type": obj.notification_type,
            },
        }


class InAppNotificationCreateSerializer(serializers.ModelSerializer):
    recipient_id = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="User ID (string or integer PK) or 'all_admins' or omitted to broadcast to admins."
    )

    class Meta:
        model = InAppNotification
        fields = ["recipient_id", "title", "message", "notification_type", "action_url", "expires_at"]


class UserNotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        from LoginAccess.models import UserNotificationPreference
        model = UserNotificationPreference
        fields = [
            "in_app_enabled",
            "push_enabled",
            "email_enabled",
            "sms_enabled",
            "property_alerts",
            "lead_alerts",
            "booking_alerts",
            "payment_alerts",
            "system_alerts",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]


