from decimal import Decimal
from rest_framework import serializers
from .models import (
    BillingCycle,
    PlanRole,
    PlanType,
    ServiceProviderType,
    SubscriptionPlan,
    UserSubscription,
    calculate_gst_breakdown,
)

VALID_SERVICE_PROVIDER_TYPES = [choice[0] for choice in ServiceProviderType.choices]

ROLE_MAP = {
    "OWNER": PlanRole.OWNER,
    "AGENT": PlanRole.AGENT,
    "BUILDER": PlanRole.BUILDER,
    "SERVICE_PROVIDER": PlanRole.SERVICE_PROVIDER,
    "SERVICE PROVIDER": PlanRole.SERVICE_PROVIDER,
    "BUYER": PlanRole.BUYER,
}

ROLE_LABEL_MAP = {
    PlanRole.OWNER: "Owner",
    PlanRole.AGENT: "Agent",
    PlanRole.BUILDER: "Builder",
    PlanRole.SERVICE_PROVIDER: "Service Provider",
    PlanRole.BUYER: "Buyer",
}

CYCLE_MAP = {
    "MONTHLY": BillingCycle.MONTHLY,
    "QUARTERLY": BillingCycle.QUARTERLY,
    "HALF_YEARLY": BillingCycle.HALF_YEARLY,
    "HALF YEARLY": BillingCycle.HALF_YEARLY,
    "YEARLY": BillingCycle.YEARLY,
    "LIFETIME": BillingCycle.LIFETIME,
}

CYCLE_LABEL_MAP = {
    BillingCycle.MONTHLY: "Monthly",
    BillingCycle.QUARTERLY: "Quarterly",
    BillingCycle.HALF_YEARLY: "Half Yearly",
    BillingCycle.YEARLY: "Yearly",
    BillingCycle.LIFETIME: "Lifetime",
}

PLAN_TYPE_MAP = {
    "SUBSCRIPTION": PlanType.SUBSCRIPTION,
    "SUBSCRIPTION PLAN": PlanType.SUBSCRIPTION,
    "POST_PLAN": PlanType.POST_PLAN,
    "POST PLAN": PlanType.POST_PLAN,
    "SHOW_ON_TOP": PlanType.SHOW_ON_TOP,
    "SHOW ON TOP": PlanType.SHOW_ON_TOP,
    "BOOST": PlanType.SHOW_ON_TOP,
    "VERIFIED_TAG": PlanType.VERIFIED_TAG,
    "VERIFIED TAG": PlanType.VERIFIED_TAG,
    "VERIFICATION": PlanType.VERIFIED_TAG,
}

PLAN_TYPE_LABEL_MAP = {
    PlanType.SUBSCRIPTION: "Subscription Plan",
    PlanType.POST_PLAN: "Post Plan",
    PlanType.SHOW_ON_TOP: "Show on Top",
    PlanType.VERIFIED_TAG: "Verified Tag",
}

DEFAULT_DURATIONS = {
    BillingCycle.MONTHLY: 30,
    BillingCycle.QUARTERLY: 90,
    BillingCycle.HALF_YEARLY: 180,
    BillingCycle.YEARLY: 365,
    BillingCycle.LIFETIME: 3650,
}


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    """
    Dual camelCase & snake_case serializer for Subscription Plans.
    Accepts payloads from the Admin Panel React UI as well as standard REST clients.
    Outputs representation matching the frontend form & table columns.
    """

    # Optional camelCase write aliases
    planName = serializers.CharField(required=False, write_only=True)
    planType = serializers.CharField(required=False, write_only=True)
    planCategory = serializers.CharField(required=False, write_only=True)
    plan_category = serializers.CharField(required=False, write_only=True)
    roleType = serializers.CharField(required=False, write_only=True)
    role_type = serializers.CharField(required=False, allow_blank=True)
    serviceProviderType = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    billingCycle = serializers.CharField(required=False, write_only=True)
    durationDays = serializers.IntegerField(required=False, write_only=True)
    maxListings = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    contactReveals = serializers.IntegerField(required=False, write_only=True)
    listingDuration = serializers.IntegerField(required=False, write_only=True)
    displayOrder = serializers.IntegerField(required=False, write_only=True)
    popularBadge = serializers.BooleanField(required=False, write_only=True)
    status = serializers.BooleanField(required=False, write_only=True)
    targetUserId = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    target_user_id = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    userId = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    originalPrice = serializers.DecimalField(required=False, write_only=True, max_digits=10, decimal_places=2, allow_null=True)
    discountLabel = serializers.CharField(required=False, write_only=True, allow_blank=True)
    isCustom = serializers.BooleanField(required=False, write_only=True)
    singleUse = serializers.BooleanField(required=False, write_only=True)
    maxRedemptions = serializers.IntegerField(required=False, write_only=True, allow_null=True)
    offerExpiresAt = serializers.DateTimeField(required=False, write_only=True, allow_null=True)
    validUntil = serializers.DateTimeField(required=False, write_only=True, allow_null=True)
    gstPercentage = serializers.DecimalField(required=False, write_only=True, max_digits=5, decimal_places=2, allow_null=True)
    gst = serializers.DecimalField(required=False, write_only=True, max_digits=5, decimal_places=2, allow_null=True)
    gstRate = serializers.DecimalField(required=False, write_only=True, max_digits=5, decimal_places=2, allow_null=True)

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id",
            "plan_type",
            "role_type",
            "service_provider_type",
            "name",
            "code",
            "price",
            "gst_percentage",
            "currency",
            "billing_cycle",
            "duration_days",
            "trial_days",
            "max_listings",
            "max_contact_reveals",
            "listing_duration_days",
            "features",
            "display_order",
            "is_popular",
            "is_active",
            "target_user",
            "is_custom",
            "original_price",
            "discount_label",
            "single_use",
            "max_redemptions",
            "redemption_count",
            "offer_expires_at",
            "created_at",
            "updated_at",
            # Write aliases
            "planName",
            "planType",
            "planCategory",
            "plan_category",
            "roleType",
            "serviceProviderType",
            "billingCycle",
            "durationDays",
            "maxListings",
            "contactReveals",
            "listingDuration",
            "displayOrder",
            "popularBadge",
            "status",
            "targetUserId",
            "target_user_id",
            "userId",
            "originalPrice",
            "discountLabel",
            "isCustom",
            "singleUse",
            "maxRedemptions",
            "offerExpiresAt",
            "validUntil",
            "gstPercentage",
            "gst",
            "gstRate",
        ]
        read_only_fields = ["id", "code", "created_at", "updated_at", "redemption_count"]
        extra_kwargs = {
            "plan_type": {"required": False, "allow_blank": True},
            "name": {"required": False, "allow_blank": True},
            "role_type": {"required": False, "allow_blank": True},
            "service_provider_type": {"required": False, "allow_blank": True, "allow_null": True},
            "billing_cycle": {"required": False, "allow_blank": True},
            "price": {"required": False},
            "gst_percentage": {"required": False, "allow_null": True},
            "currency": {"required": False, "allow_blank": True},
            "duration_days": {"required": False, "allow_null": True},
            "trial_days": {"required": False, "allow_null": True},
            "max_listings": {"required": False, "allow_null": True},
            "max_contact_reveals": {"required": False, "allow_null": True},
            "listing_duration_days": {"required": False, "allow_null": True},
            "features": {"required": False},
            "display_order": {"required": False, "allow_null": True},
            "is_popular": {"required": False},
            "is_active": {"required": False},
            "target_user": {"required": False, "allow_null": True},
            "is_custom": {"required": False},
            "original_price": {"required": False, "allow_null": True},
            "discount_label": {"required": False, "allow_blank": True},
            "single_use": {"required": False},
            "max_redemptions": {"required": False, "allow_null": True},
            "offer_expires_at": {"required": False, "allow_null": True},
        }

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)

        # Map plan_type (Subscription Plan vs Post Plan vs Show on Top vs Verified Tag)
        raw_plan_type = (
            mutable_data.pop("plan_type", None)
            or mutable_data.pop("planCategory", None)
            or mutable_data.pop("plan_category", None)
            or mutable_data.pop("planTypeCategory", None)
        )
        if "planType" in mutable_data:
            pt_val = str(mutable_data["planType"]).strip().upper().replace(" ", "_")
            if any(k in pt_val for k in ["POST", "SUB", "TOP", "SHOW", "BOOST", "VERIF", "TAG"]):
                raw_plan_type = mutable_data.pop("planType")

        if raw_plan_type:
            clean_pt = str(raw_plan_type).strip().upper().replace(" ", "_").replace("-", "_")
            if "TOP" in clean_pt or "SHOW" in clean_pt or "BOOST" in clean_pt:
                mutable_data["plan_type"] = PlanType.SHOW_ON_TOP
            elif "VERIF" in clean_pt or "TAG" in clean_pt:
                mutable_data["plan_type"] = PlanType.VERIFIED_TAG
            elif "POST" in clean_pt:
                mutable_data["plan_type"] = PlanType.POST_PLAN
            else:
                mutable_data["plan_type"] = PlanType.SUBSCRIPTION
        elif not self.instance:
            mutable_data["plan_type"] = PlanType.SUBSCRIPTION

        # Map camelCase keys to model field names
        if "planName" in mutable_data and not mutable_data.get("name"):
            mutable_data["name"] = mutable_data.pop("planName")
        if "roleType" in mutable_data and "role_type" not in mutable_data:
            mutable_data["role_type"] = mutable_data.pop("roleType")
        elif "role" in mutable_data and "role_type" not in mutable_data:
            mutable_data["role_type"] = mutable_data.pop("role")
        elif "planType" in mutable_data and not mutable_data.get("role_type"):
            mutable_data["role_type"] = mutable_data.pop("planType")
        if "serviceProviderType" in mutable_data and "service_provider_type" not in mutable_data:
            mutable_data["service_provider_type"] = mutable_data.pop("serviceProviderType")
        if "billingCycle" in mutable_data and not mutable_data.get("billing_cycle"):
            mutable_data["billing_cycle"] = mutable_data.pop("billingCycle")
        if "durationDays" in mutable_data and "duration_days" not in mutable_data:
            mutable_data["duration_days"] = mutable_data.pop("durationDays")
        elif "boostDuration" in mutable_data and "duration_days" not in mutable_data:
            mutable_data["duration_days"] = mutable_data.pop("boostDuration")
        if "maxListings" in mutable_data and "max_listings" not in mutable_data:
            mutable_data["max_listings"] = mutable_data.pop("maxListings")
        if "max_listings" in mutable_data:
            v = mutable_data.get("max_listings")
            if v == "" or v is None:
                mutable_data["max_listings"] = None
        if "contactReveals" in mutable_data and "max_contact_reveals" not in mutable_data:
            mutable_data["max_contact_reveals"] = mutable_data.pop("contactReveals")
        if "listingDuration" in mutable_data and "listing_duration_days" not in mutable_data:
            mutable_data["listing_duration_days"] = mutable_data.pop("listingDuration")
        if "displayOrder" in mutable_data and "display_order" not in mutable_data:
            mutable_data["display_order"] = mutable_data.pop("displayOrder")
        if "popularBadge" in mutable_data and "is_popular" not in mutable_data:
            mutable_data["is_popular"] = mutable_data.pop("popularBadge")
        if "status" in mutable_data and "is_active" not in mutable_data:
            mutable_data["is_active"] = mutable_data.pop("status")

        # Map personalized/discounted targeting
        raw_target = (
            mutable_data.pop("target_user_id", None)
            or mutable_data.pop("targetUserId", None)
            or mutable_data.pop("userId", None)
            or mutable_data.pop("user_id", None)
            or mutable_data.get("target_user")
        )
        if raw_target is not None:
            if raw_target in ("", None):
                mutable_data["target_user"] = None
                mutable_data["is_custom"] = False
            else:
                from LoginAccess.models import Admin
                resolved_user = None
                if hasattr(raw_target, "pk"):
                    resolved_user = raw_target
                elif str(raw_target).isdigit():
                    resolved_user = Admin.objects.filter(pk=int(raw_target)).first()
                if not resolved_user:
                    resolved_user = Admin.objects.filter(user_id=str(raw_target).strip()).first()
                if not resolved_user:
                    raise serializers.ValidationError({"target_user_id": f"Target user with ID '{raw_target}' not found."})
                mutable_data["target_user"] = resolved_user.pk
                mutable_data["is_custom"] = True

                # Role consistency safeguard: auto-align plan role to target user's role
                if resolved_user.role:
                    target_role_norm = ROLE_MAP.get(str(resolved_user.role).strip().upper())
                    if target_role_norm and not mutable_data.get("role_type"):
                        mutable_data["role_type"] = target_role_norm

        if "originalPrice" in mutable_data and "original_price" not in mutable_data:
            mutable_data["original_price"] = mutable_data.pop("originalPrice")
        raw_gst = None
        for gst_key in ("gstPercentage", "gst", "gstRate"):
            if gst_key in mutable_data:
                val = mutable_data.pop(gst_key)
                if raw_gst is None:
                    raw_gst = val
        if raw_gst is not None and "gst_percentage" not in mutable_data:
            mutable_data["gst_percentage"] = raw_gst
        if "gst_percentage" in mutable_data and mutable_data["gst_percentage"] in ("", None):
            from Payments.invoice_utils import get_global_gst_percentage
            mutable_data["gst_percentage"] = get_global_gst_percentage()
        if "discountLabel" in mutable_data and "discount_label" not in mutable_data:
            mutable_data["discount_label"] = mutable_data.pop("discountLabel")
        if "isCustom" in mutable_data and "is_custom" not in mutable_data:
            mutable_data["is_custom"] = mutable_data.pop("isCustom")
        if "singleUse" in mutable_data and "single_use" not in mutable_data:
            mutable_data["single_use"] = mutable_data.pop("singleUse")
        if "maxRedemptions" in mutable_data and "max_redemptions" not in mutable_data:
            mutable_data["max_redemptions"] = mutable_data.pop("maxRedemptions")

        raw_exp = (
            mutable_data.pop("offerExpiresAt", None)
            or mutable_data.pop("validUntil", None)
            or mutable_data.pop("offer_expires_at", None)
        )
        if raw_exp is not None:
            mutable_data["offer_expires_at"] = raw_exp

        # Resolve effective plan_type
        effective_plan_type = mutable_data.get("plan_type") or (self.instance.plan_type if self.instance else PlanType.SUBSCRIPTION)

        # Normalize role_type (default to OWNER if omitted for new records)
        raw_role = mutable_data.get("role_type")
        if raw_role:
            normalized_role = ROLE_MAP.get(str(raw_role).strip().upper())
            if normalized_role:
                mutable_data["role_type"] = normalized_role
            else:
                mutable_data["role_type"] = PlanRole.OWNER
        elif not self.instance:
            mutable_data["role_type"] = PlanRole.OWNER

        effective_role = mutable_data.get("role_type") or (self.instance.role_type if self.instance else PlanRole.OWNER)

        # Handle VERIFIED_TAG: One-time property physical verification fee (pay once).
        # Billing cycle, listing features, display order, is_popular, and status are all
        # irrelevant — always force them to sensible defaults regardless of what client sends.
        if effective_plan_type == PlanType.VERIFIED_TAG:
            mutable_data["billing_cycle"] = BillingCycle.LIFETIME
            mutable_data["duration_days"] = 0
            mutable_data["max_listings"] = None
            mutable_data["max_contact_reveals"] = None
            mutable_data["listing_duration_days"] = None
            mutable_data["features"] = []
            mutable_data["display_order"] = 1
            mutable_data["is_popular"] = False
            # Status: always active (pay-once plans are always available)
            mutable_data["is_active"] = True
            if "name" not in mutable_data and not self.instance:
                mutable_data["name"] = f"{effective_role.capitalize()} Verified Tag"
        else:
            # Normalize billing_cycle (default to MONTHLY if omitted for new records)
            raw_cycle = mutable_data.get("billing_cycle")
            if raw_cycle:
                normalized_cycle = CYCLE_MAP.get(str(raw_cycle).strip().upper())
                if normalized_cycle:
                    mutable_data["billing_cycle"] = normalized_cycle
                else:
                    mutable_data["billing_cycle"] = BillingCycle.MONTHLY
            elif not self.instance:
                mutable_data["billing_cycle"] = BillingCycle.MONTHLY

            # Auto duration if not supplied
            if "billing_cycle" in mutable_data and not mutable_data.get("duration_days"):
                mutable_data["duration_days"] = DEFAULT_DURATIONS.get(mutable_data["billing_cycle"], 30)

        # Clear service_provider_type if role is not SERVICE_PROVIDER
        if effective_role != PlanRole.SERVICE_PROVIDER:
            mutable_data["service_provider_type"] = None

        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        # Name defaults if omitted
        name = attrs.get("name") or (self.instance.name if self.instance else "")
        if not name or not str(name).strip():
            role = attrs.get("role_type") or (self.instance.role_type if self.instance else PlanRole.OWNER)
            plan_t = attrs.get("plan_type") or (self.instance.plan_type if self.instance else PlanType.SUBSCRIPTION)
            if plan_t == PlanType.VERIFIED_TAG:
                attrs["name"] = f"{role.capitalize()} Verified Tag"
            elif plan_t == PlanType.SHOW_ON_TOP:
                attrs["name"] = f"{role.capitalize()} Boost"
            elif plan_t == PlanType.POST_PLAN:
                attrs["name"] = f"{role.capitalize()} Post Plan"
            else:
                attrs["name"] = f"{role.capitalize()} Plan"

        # Validate price
        price = attrs.get("price") if "price" in attrs else (self.instance.price if self.instance else None)
        if price is not None and price < 0:
            raise serializers.ValidationError({"price": "Price cannot be negative."})
        elif price is None and not self.instance:
            attrs["price"] = 0.00

        # Validate gst_percentage (0 to 100)
        gst_pct = attrs.get("gst_percentage") if "gst_percentage" in attrs else (self.instance.gst_percentage if self.instance else None)
        if gst_pct is not None and (gst_pct < 0 or gst_pct > 100):
            raise serializers.ValidationError({"gst_percentage": "GST percentage must be between 0 and 100."})
        elif gst_pct is None and not self.instance:
            from Payments.invoice_utils import get_global_gst_percentage
            attrs["gst_percentage"] = get_global_gst_percentage()

        # Validate max_listings (optional; 0 or None allowed)
        max_listings = attrs.get("max_listings") if "max_listings" in attrs else (self.instance.max_listings if self.instance else None)
        if max_listings is not None and max_listings < 0:
            raise serializers.ValidationError({"max_listings": "Max listings cannot be negative."})

        # Validate contact_reveals (optional)
        contact_reveals = attrs.get("max_contact_reveals") if "max_contact_reveals" in attrs else (self.instance.max_contact_reveals if self.instance else None)
        if contact_reveals is not None and contact_reveals < 0:
            raise serializers.ValidationError({"max_contact_reveals": "Contact reveals cannot be negative."})

        # Validate listing_duration_days (optional)
        listing_duration = attrs.get("listing_duration_days") if "listing_duration_days" in attrs else (self.instance.listing_duration_days if self.instance else None)
        if listing_duration is not None and listing_duration < 0:
            raise serializers.ValidationError({"listing_duration_days": "Listing duration cannot be negative."})

        # Validate display_order (optional)
        display_order = attrs.get("display_order") if "display_order" in attrs else (self.instance.display_order if self.instance else None)
        if display_order is not None and display_order < 0:
            raise serializers.ValidationError({"display_order": "Display order cannot be negative."})

        # Features (optional, default to empty list)
        features = attrs.get("features") if "features" in attrs else (self.instance.features if self.instance else None)
        if features is None:
            attrs["features"] = []

        # Service provider type (optional - null/empty means applies to all service provider types)
        role = attrs.get("role_type") or (self.instance.role_type if self.instance else "")
        if role == PlanRole.SERVICE_PROVIDER:
            raw_prov_type = attrs.get("service_provider_type")
            # If empty/blank/omitted and instance already has a category, preserve existing category
            if (raw_prov_type is None or not str(raw_prov_type).strip()) and self.instance and getattr(self.instance, "service_provider_type", None):
                prov_type = self.instance.service_provider_type
            else:
                prov_type = raw_prov_type

            if prov_type and str(prov_type).strip() and str(prov_type).strip().lower() not in ("all", "any", "none", "universal", "*"):
                c_val = str(prov_type).strip().lower().replace("_", " ").replace("-", " ")
                matched = next(
                    (
                        c for c in VALID_SERVICE_PROVIDER_TYPES
                        if c.lower() == c_val
                        or c.lower().replace(" ", "").replace("/", "") == c_val.replace(" ", "").replace("/", "")
                    ),
                    None,
                )
                if not matched:
                    raise serializers.ValidationError({"serviceProviderType": f"Invalid service provider type '{prov_type}'."})
                attrs["service_provider_type"] = matched
            else:
                attrs["service_provider_type"] = None
        else:
            attrs["service_provider_type"] = None

        # Safeguard: Prevent mutating role_type and service_provider_type if plan has existing subscribers
        if self.instance and hasattr(self.instance, "subscribers") and self.instance.subscribers.exists():
            new_role = attrs.get("role_type")
            if new_role and new_role != self.instance.role_type:
                raise serializers.ValidationError({
                    "role_type": f'Cannot change the role of plan "{self.instance.name}" from {self.instance.role_type} to {new_role} because existing subscribers are linked to it. Please create a new plan for {new_role} instead.'
                })

            if self.instance.role_type == PlanRole.SERVICE_PROVIDER:
                new_prov_type = attrs.get("service_provider_type")
                if new_prov_type and str(new_prov_type).strip().lower() != str(self.instance.service_provider_type or "").strip().lower():
                    raise serializers.ValidationError({
                        "service_provider_type": f'Cannot change the category of plan "{self.instance.name}" from {self.instance.service_provider_type} to {new_prov_type} because existing subscribers are linked to it. Please create a new plan for {new_prov_type} instead.'
                    })

        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        
        plan_type_val = getattr(instance, "plan_type", PlanType.SUBSCRIPTION)
        plan_type_display = PLAN_TYPE_LABEL_MAP.get(plan_type_val, str(plan_type_val).replace("_", " ").title())
        role_type_label = ROLE_LABEL_MAP.get(instance.role_type, instance.role_type)
        billing_cycle_label = CYCLE_LABEL_MAP.get(instance.billing_cycle, instance.billing_cycle)

        # Plan type and category
        data["plan_type"] = plan_type_val
        data["plan_category"] = plan_type_val
        data["plan_type_display"] = plan_type_display

        # Role
        data["role_type"] = instance.role_type
        data["role_type_label"] = role_type_label

        # Dual camelCase fields for frontend React Admin UI & tests
        data["planName"] = instance.name
        data["planType"] = role_type_label
        data["roleType"] = role_type_label
        data["serviceProviderType"] = instance.service_provider_type or ""
        data["billingCycle"] = billing_cycle_label
        data["maxListings"] = instance.max_listings
        data["contactReveals"] = instance.max_contact_reveals
        data["listingDuration"] = instance.listing_duration_days
        data["displayOrder"] = instance.display_order
        data["popularBadge"] = instance.is_popular
        data["status"] = instance.is_active

        # GST & Total Price Breakdown
        from Payments.invoice_utils import resolve_effective_gst_percentage
        effective_gst = resolve_effective_gst_percentage(plan=instance)
        base_p, gst_pct, gst_amt, total_p = calculate_gst_breakdown(instance.price, effective_gst)
        data["base_price"] = float(base_p)
        data["basePrice"] = float(base_p)
        data["gst_percentage"] = float(gst_pct)
        data["gstPercentage"] = float(gst_pct)
        data["gst_amount"] = float(gst_amt)
        data["gstAmount"] = float(gst_amt)
        data["total_price"] = float(total_p)
        data["totalPrice"] = float(total_p)

        # Targeted / Custom Discounted Plan Representation
        target_usr = instance.target_user
        data["target_user"] = target_usr.pk if target_usr else None
        data["target_user_id"] = target_usr.user_id if target_usr and getattr(target_usr, "user_id", None) else None
        data["target_user_name"] = target_usr.name if target_usr and getattr(target_usr, "name", None) else None
        data["is_custom"] = instance.is_custom
        data["original_price"] = float(instance.original_price) if instance.original_price is not None else None
        data["discount_label"] = instance.discount_label or ""

        orig_p = float(instance.original_price) if instance.original_price is not None else None
        curr_p = float(instance.price) if instance.price is not None else 0.0
        if orig_p and orig_p > curr_p and orig_p > 0:
            disc_pct = round(((orig_p - curr_p) / orig_p) * 100)
            data["discount_percentage"] = disc_pct
            data["has_discount"] = True
        else:
            data["discount_percentage"] = 0
            data["has_discount"] = False

        data["targetUserId"] = data["target_user_id"]
        data["targetUserName"] = data["target_user_name"]
        data["isCustom"] = instance.is_custom
        data["originalPrice"] = data["original_price"]
        if instance.original_price is not None:
            _, _, orig_gst_amt, orig_total_p = calculate_gst_breakdown(instance.original_price, effective_gst)
            data["original_gst_amount"] = float(orig_gst_amt)
            data["originalGstAmount"] = float(orig_gst_amt)
            data["original_total_price"] = float(orig_total_p)
            data["originalTotalPrice"] = float(orig_total_p)
        else:
            data["original_gst_amount"] = None
            data["originalGstAmount"] = None
            data["original_total_price"] = None
            data["originalTotalPrice"] = None
        data["discountLabel"] = data["discount_label"]
        data["discountPercentage"] = data["discount_percentage"]
        data["hasDiscount"] = data["has_discount"]

        # Offer validity, redemption lifecycle & single-use tracking
        data["single_use"] = instance.single_use
        data["singleUse"] = instance.single_use
        data["max_redemptions"] = instance.max_redemptions
        data["maxRedemptions"] = instance.max_redemptions
        data["redemption_count"] = instance.redemption_count
        data["redemptionCount"] = instance.redemption_count
        data["offer_expires_at"] = instance.offer_expires_at
        data["offerExpiresAt"] = instance.offer_expires_at
        data["is_offer_valid"] = instance.is_offer_valid
        data["isOfferValid"] = instance.is_offer_valid

        if plan_type_val == PlanType.VERIFIED_TAG:
            # VERIFIED_TAG = pay-once. Remove all recurring/subscription-specific fields.
            for inapplicable in [
                "billing_cycle",
                "duration_days",
                "trial_days",
                "max_listings",
                "max_contact_reveals",
                "listing_duration_days",
                "features",
                "display_order",
                "is_popular",
                "is_active",
            ]:
                data.pop(inapplicable, None)
            data["payment_type"] = "ONE_TIME"
            data["is_one_time"] = True
            data["pay_once"] = True

        if instance.max_listings is not None and instance.max_listings > 0:
            data["quota_policy_note"] = (
                f"Valid for posting up to {instance.max_listings} property listing(s). "
                "Each slot is consumed upon posting and is not refunded when a property is marked sold or rented."
            )

        return data

    # Alias field names that must be stripped before Model.objects.create/update
    ALIAS_FIELDS = frozenset([
        "planName", "planType", "planCategory", "plan_category", "roleType",
        "serviceProviderType", "billingCycle", "durationDays", "maxListings",
        "contactReveals", "listingDuration", "displayOrder", "popularBadge", "status",
        "targetUserId", "target_user_id", "userId", "originalPrice", "discountLabel", "isCustom",
        "targetUserName", "discountPercentage", "hasDiscount",
        "singleUse", "maxRedemptions", "offerExpiresAt", "validUntil", "isOfferValid",
        "gstPercentage", "gst", "gstRate",
    ])

    def _strip_aliases(self, validated_data):
        """Remove camelCase alias keys that are not model field names."""
        for key in self.ALIAS_FIELDS:
            validated_data.pop(key, None)
        return validated_data

    def create(self, validated_data):
        return super().create(self._strip_aliases(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self._strip_aliases(validated_data))


class SubscriptionPlanCreateUpdateSerializer(SubscriptionPlanSerializer):
    """Alias for backwards-compatibility with existing views/code."""
    pass


class UserSubscriptionSerializer(serializers.ModelSerializer):
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    user_name = serializers.CharField(source="user.name", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_mobile = serializers.CharField(source="user.mobile_number", read_only=True)
    user_role = serializers.CharField(source="user.role", read_only=True)
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    plan_role = serializers.CharField(source="plan.role_type", read_only=True)
    plan_type = serializers.CharField(source="plan.plan_type", read_only=True)
    plan_type_label = serializers.SerializerMethodField()
    plan_price = serializers.DecimalField(source="plan.price", max_digits=10, decimal_places=2, read_only=True)
    max_listings = serializers.IntegerField(source="effective_max_listings", read_only=True)
    max_contact_reveals = serializers.IntegerField(source="effective_max_contact_reveals", read_only=True)
    listing_duration_days = serializers.IntegerField(source="effective_listing_duration_days", read_only=True)
    days_remaining = serializers.IntegerField(read_only=True)
    is_valid = serializers.BooleanField(read_only=True)

    def get_plan_type_label(self, obj):
        if obj.plan and obj.plan.plan_type:
            return PLAN_TYPE_LABEL_MAP.get(obj.plan.plan_type, str(obj.plan.plan_type).replace("_", " ").title())
        return "Subscription Plan"

    class Meta:
        model = UserSubscription
        fields = [
            "id",
            "user",
            "user_id",
            "user_name",
            "user_email",
            "user_mobile",
            "user_role",
            "plan",
            "plan_name",
            "plan_role",
            "plan_type",
            "plan_type_label",
            "plan_price",
            "max_listings",
            "max_contact_reveals",
            "listing_duration_days",
            "started_at",
            "expires_at",
            "status",
            "days_remaining",
            "is_valid",
            "auto_renew",
            "razorpay_order_id",
            "razorpay_payment_id",
            "payment_link",
            "payment_link_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        plan_t = getattr(instance.plan, "plan_type", PlanType.SUBSCRIPTION) if instance.plan else PlanType.SUBSCRIPTION
        plan_label = PLAN_TYPE_LABEL_MAP.get(plan_t, str(plan_t).replace("_", " ").title())
        data["plan_type"] = plan_t
        data["plan_category"] = plan_t
        data["plan_type_label"] = plan_label
        data["plan_details"] = SubscriptionPlanSerializer(instance.plan).data if instance.plan else None
        if instance.base_price is not None and instance.total_price is not None:
            data["plan_base_price"] = float(instance.base_price)
            data["plan_gst_percentage"] = float(instance.gst_percentage or 0)
            data["plan_gst_amount"] = float(instance.gst_amount or 0)
            data["plan_total_price"] = float(instance.total_price)
        elif instance.plan:
            from Payments.invoice_utils import resolve_effective_gst_percentage
            base_p, gst_pct, gst_amt, total_p = calculate_gst_breakdown(
                instance.plan.price, resolve_effective_gst_percentage(plan=instance.plan)
            )
            data["plan_base_price"] = float(base_p)
            data["plan_gst_percentage"] = float(gst_pct)
            data["plan_gst_amount"] = float(gst_amt)
            data["plan_total_price"] = float(total_p)
        else:
            data["plan_base_price"] = 0.0
            data["plan_gst_percentage"] = 0.0
            data["plan_gst_amount"] = 0.0
            data["plan_total_price"] = 0.0
        data["payment_link"] = instance.payment_link or getattr(instance.user, "payment_link", "") or ""
        data["payment_link_id"] = instance.payment_link_id or getattr(instance.user, "payment_link_id", "") or ""

        # Attach linked Tax Invoice metadata if eligible user & transaction exists
        from Payments.invoice_utils import is_invoice_eligible_user
        invoice_info = None
        if is_invoice_eligible_user(instance.user):
            from Payments.models import PaymentTransaction, PaymentStatus
            txn = PaymentTransaction.objects.filter(subscription=instance).order_by("-created_at").first()
            if not txn and instance.razorpay_order_id:
                txn = PaymentTransaction.objects.filter(
                    user=instance.user,
                    gateway_order_id=instance.razorpay_order_id,
                ).order_by("-created_at").first()
            if txn:
                if txn.status == PaymentStatus.SUCCESS and not txn.invoice_number:
                    txn.save(update_fields=["invoice_number", "updated_at"])
                inv_no = txn.invoice_number or f"DRAFT-{txn.transaction_id}"
                inv_url = f"/api/payments/invoice/{txn.transaction_id}/"
                dl_url = f"/api/payments/invoice/{txn.transaction_id}/download/"
                invoice_info = {
                    "transaction_id": txn.transaction_id,
                    "invoice_number": inv_no,
                    "plan_type": txn.plan_type or plan_t,
                    "base_amount": float(txn.amount),
                    "gst_percentage": float(txn.gst_percentage or 0),
                    "gst_amount": float(txn.gst_amount),
                    "total_amount": float(txn.total_amount),
                    "status": txn.status,
                    "invoice_url": inv_url,
                    "download_url": dl_url,
                }
        data["invoice"] = invoice_info
        data["invoice_number"] = invoice_info["invoice_number"] if invoice_info else None
        data["invoice_url"] = invoice_info["invoice_url"] if invoice_info else None
        data["invoice_download_url"] = invoice_info["download_url"] if invoice_info else None
        return data


class InitiateSubscribeSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    planId = serializers.IntegerField(required=False, allow_null=True, write_only=True)

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "planId" in mutable_data and not mutable_data.get("plan_id"):
            mutable_data["plan_id"] = mutable_data.pop("planId")
        return super().to_internal_value(mutable_data)


class VerifyPaymentSubscribeSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    planId = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    razorpay_order_id = serializers.CharField(required=False, allow_blank=True, default="")
    razorpayOrderId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    razorpay_payment_id = serializers.CharField(required=False, allow_blank=True, default="")
    razorpayPaymentId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    razorpay_signature = serializers.CharField(required=False, allow_blank=True, default="")
    razorpaySignature = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "planId" in mutable_data and not mutable_data.get("plan_id"):
            mutable_data["plan_id"] = mutable_data.pop("planId")
        if "razorpayOrderId" in mutable_data and not mutable_data.get("razorpay_order_id"):
            mutable_data["razorpay_order_id"] = mutable_data.pop("razorpayOrderId")
        if "razorpayPaymentId" in mutable_data and not mutable_data.get("razorpay_payment_id"):
            mutable_data["razorpay_payment_id"] = mutable_data.pop("razorpayPaymentId")
        if "razorpaySignature" in mutable_data and not mutable_data.get("razorpay_signature"):
            mutable_data["razorpay_signature"] = mutable_data.pop("razorpaySignature")
        return super().to_internal_value(mutable_data)

