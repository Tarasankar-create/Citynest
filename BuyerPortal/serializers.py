from rest_framework import serializers
from django.utils import timezone
from django.contrib.auth import get_user_model
from .models import BuyerSavedSearch, BuyerRequirement, BuyerPreferences, RecentlyViewedProperty
from Listings.models import PropertyListing
from LoginAccess.models import AgentProfile

User = get_user_model()


class BuyerPreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuyerPreferences
        fields = [
            "id",
            "default_city",
            "preferred_property_types",
            "budget_preset",
            "preferred_localities",
            "push_notifications",
            "email_notifications",
            "sms_alerts",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        alias_map = {
            "defaultCity": "default_city",
            "preferredPropertyTypes": "preferred_property_types",
            "budgetPreset": "budget_preset",
            "preferredLocalities": "preferred_localities",
            "pushNotifications": "push_notifications",
            "emailNotifications": "email_notifications",
            "smsAlerts": "sms_alerts",
        }
        for camel, snake in alias_map.items():
            if camel in data and snake not in data:
                data[snake] = data[camel]
        return super().to_internal_value(data)


class BuyerSavedSearchSerializer(serializers.ModelSerializer):
    notifications = serializers.BooleanField(source="notifications_enabled", required=False)
    date = serializers.SerializerMethodField()

    class Meta:
        model = BuyerSavedSearch
        fields = [
            "id",
            "name",
            "filters",
            "filter_summary",
            "notifications",
            "notifications_enabled",
            "date",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "filterSummary" in data and "filter_summary" not in data:
            data["filter_summary"] = data["filterSummary"]
        if "notificationsEnabled" in data and "notifications_enabled" not in data:
            data["notifications_enabled"] = data["notificationsEnabled"]
        return super().to_internal_value(data)

    def get_date(self, obj):
        return obj.created_at.strftime("%Y-%m-%d")

    def create(self, validated_data):
        # Auto-generate summary if not provided
        if not validated_data.get("filter_summary"):
            f = validated_data.get("filters", {})
            parts = []
            if f.get("locality") or f.get("city"):
                parts.append(f.get("locality") or f.get("city"))
            prop_type = f.get("property_type") or f.get("propertyType")
            if prop_type:
                parts.append(", ".join(prop_type) if isinstance(prop_type, list) else str(prop_type))
            if f.get("bhk"):
                parts.append(f.get("bhk"))
            max_price = f.get("max_price") or f.get("price_max") or f.get("maxPrice") or f.get("max_budget")
            if max_price:
                try:
                    price_val = float(max_price)
                    if price_val >= 10000000:
                        parts.append(f"Under ₹{price_val/10000000:.1f} Cr")
                    elif price_val >= 100000:
                        parts.append(f"Under ₹{price_val/100000:.0f} Lakh")
                    else:
                        parts.append(f"Under ₹{price_val:,.0f}")
                except (ValueError, TypeError):
                    parts.append(f"Under ₹{max_price}")
            validated_data["filter_summary"] = " | ".join(parts) if parts else validated_data.get("name", "Custom Search")
        return super().create(validated_data)


class BuyerRequirementSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuyerRequirement
        fields = [
            "id",
            "title",
            "property_type",
            "city",
            "preferred_localities",
            "min_budget",
            "max_budget",
            "bhk",
            "possession_timeline",
            "description",
            "status",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        alias_map = {
            "propertyType": "property_type",
            "preferredLocalities": "preferred_localities",
            "minBudget": "min_budget",
            "maxBudget": "max_budget",
            "possessionTimeline": "possession_timeline",
        }
        for camel, snake in alias_map.items():
            if camel in data and snake not in data:
                data[snake] = data[camel]
        return super().to_internal_value(data)


class RecentlyViewedPropertySerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="listing.listing_id")
    listing_id = serializers.CharField(source="listing.listing_id")
    title = serializers.CharField(source="listing.listing_title")
    price = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    type = serializers.CharField(source="listing.property_type")
    bhk = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()
    viewed_time_ago = serializers.SerializerMethodField()

    class Meta:
        model = RecentlyViewedProperty
        fields = [
            "id",
            "listing_id",
            "title",
            "price",
            "location",
            "type",
            "bhk",
            "image",
            "viewed_time_ago",
            "viewed_at",
        ]

    def get_price(self, obj):
        listing = obj.listing
        price = getattr(listing, "property_price", None)
        if price is None:
            return "Price on Request"
        try:
            val = float(price)
            if val >= 10000000:
                return f"₹{val/10000000:.2f} Cr"
            elif val >= 100000:
                return f"₹{val/100000:.1f} Lakh"
            return f"₹{val:,.0f}"
        except (ValueError, TypeError):
            return f"₹{price}"

    def get_location(self, obj):
        listing = obj.listing
        locs = [getattr(listing, "locality", ""), getattr(listing, "city", "")]
        return ", ".join([l for l in locs if l]) or "Bhubaneswar"

    def get_bhk(self, obj):
        listing = obj.listing
        bhk_val = getattr(listing, "noof_bhk", None) or getattr(listing, "bhk", None) or getattr(listing, "bedrooms", None)
        if bhk_val:
            return f"{bhk_val} BHK" if not str(bhk_val).lower().endswith("bhk") else str(bhk_val)
        return ""

    def get_image(self, obj):
        listing = obj.listing
        media = listing.media_files.first()
        if media and media.image:
            return media.image.url if hasattr(media.image, "url") else str(media.image)
        return "/prop1.jpg"

    def get_viewed_time_ago(self, obj):
        diff = timezone.now() - obj.viewed_at
        seconds = diff.total_seconds()
        if seconds < 60:
            return "Just now"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            return f"{minutes} min{'s' if minutes > 1 else ''} ago"
        elif seconds < 86400:
            hours = int(seconds // 3600)
            return f"{hours} hour{'s' if hours > 1 else ''} ago"
        else:
            days = int(seconds // 86400)
            return f"{days} day{'s' if days > 1 else ''} ago"


class AgentPropertyListingSnippetSerializer(serializers.ModelSerializer):
    """Compact property card for an agent's active listings portfolio."""
    id = serializers.CharField(source="listing_id")
    title = serializers.CharField(source="listing_title")
    price = serializers.DecimalField(source="property_price", max_digits=14, decimal_places=2)
    image = serializers.SerializerMethodField()
    bhk = serializers.CharField(source="noof_bhk", default="")
    is_verified = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = [
            "id",
            "listing_id",
            "title",
            "listing_type",
            "sale_type",
            "property_type",
            "price",
            "price_unit",
            "city",
            "locality",
            "full_address",
            "bhk",
            "carpet_area",
            "image",
            "is_verified",
            "is_featured",
            "created_at",
        ]

    def get_is_verified(self, obj):
        return str(getattr(obj, "verification_status", "")).strip().lower() == "verified"

    def get_image(self, obj):
        media = obj.media_files.first()
        if media and media.image:
            req = self.context.get("request")
            try:
                return req.build_absolute_uri(media.image.url) if req else media.image.url
            except Exception:
                return str(media.image)
        return ""


class TopPropertyAgentCardSerializer(serializers.Serializer):
    """Clean serializer for Top Property Agent cards on the Buyer Home Page."""
    id = serializers.IntegerField(source="pk")
    user_id = serializers.CharField()
    name = serializers.CharField()
    agency_name = serializers.SerializerMethodField()
    profile_image = serializers.SerializerMethodField()
    agent_initials = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    operating_localities = serializers.SerializerMethodField()
    experience_years = serializers.SerializerMethodField()
    active_listings_count = serializers.SerializerMethodField()
    is_verified = serializers.BooleanField(default=False)
    is_top_agent = serializers.SerializerMethodField()
    phone = serializers.CharField(source="mobile_number", default="")
    mobile_number = serializers.CharField(default="")
    email = serializers.EmailField(default="")
    badges = serializers.SerializerMethodField()
    about = serializers.SerializerMethodField()

    def get_agency_name(self, obj):
        profile = getattr(obj, "agent_profile", None)
        return profile.agency_name if profile and profile.agency_name else "Independent Agent"

    def get_profile_image(self, obj):
        req = self.context.get("request")
        if getattr(obj, "profile_image", None):
            try:
                return req.build_absolute_uri(obj.profile_image.url) if req else obj.profile_image.url
            except Exception:
                return str(obj.profile_image)
        return ""

    def get_agent_initials(self, obj):
        name = (getattr(obj, "name", "") or getattr(obj, "agency_name", "") or "").strip()
        if not name:
            return "AG"
        parts = name.split()
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[1][0]}".upper()
        return name[:2].upper()

    def get_city(self, obj):
        city_val = getattr(obj, "city", None)
        if city_val:
            return city_val
        addr = getattr(obj, "address", None)
        addr_city = getattr(addr, "city", None)
        if addr_city:
            return addr_city
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.operating_localities and len(profile.operating_localities) > 0:
            return profile.operating_localities[0]
        return "Bhubaneswar"

    def get_operating_localities(self, obj):
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.operating_localities:
            return profile.operating_localities
        locality_val = getattr(obj, "locality", None)
        if locality_val:
            return [locality_val]
        return []

    def get_experience_years(self, obj):
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.experience_years:
            return profile.experience_years
        return 1

    def get_active_listings_count(self, obj):
        if hasattr(obj, "active_listings_count"):
            return obj.active_listings_count
        return PropertyListing.objects.filter(
            user=obj.user_id,
            is_active=True,
            moderation_status="approved",
        ).count()

    def get_is_top_agent(self, obj):
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.is_top_agent:
            return True
        listings_cnt = self.get_active_listings_count(obj)
        deals = getattr(profile, "deals_closed", 0) if profile else 0
        return bool(listings_cnt > 0 or deals >= 2)

    def get_badges(self, obj):
        badges = []
        if getattr(obj, "is_verified", False):
            badges.append("Verified Agent")
        if self.get_is_top_agent(obj):
            badges.append("Top Agent")
        return badges

    def get_about(self, obj):
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.about:
            return profile.about
        return getattr(obj, "bio", "") or ""


class PropertyAgentDetailSerializer(TopPropertyAgentCardSerializer):
    """Deep profile detail view of a single Property Agent with active inventory."""
    full_address = serializers.SerializerMethodField()
    license_number = serializers.SerializerMethodField()
    specialization = serializers.SerializerMethodField()
    deals_closed = serializers.SerializerMethodField()
    total_listings_count = serializers.SerializerMethodField()
    properties = serializers.SerializerMethodField()

    def get_full_address(self, obj):
        full_addr = getattr(obj, "full_address", None)
        if full_addr:
            return full_addr
        addr = getattr(obj, "address", None)
        if addr:
            parts = [addr.line1, addr.line2, addr.city, addr.state, addr.pin]
            return ", ".join([p for p in parts if p])
        return ""

    def get_license_number(self, obj):
        profile = getattr(obj, "agent_profile", None)
        if profile and profile.license_number:
            return profile.license_number
        return getattr(obj, "license_number", "") or ""

    def get_specialization(self, obj):
        profile = getattr(obj, "agent_profile", None)
        return profile.specialization if profile and profile.specialization else ["Residential", "Commercial"]

    def get_deals_closed(self, obj):
        profile = getattr(obj, "agent_profile", None)
        return profile.deals_closed if profile else 0

    def get_total_listings_count(self, obj):
        return PropertyListing.objects.filter(
            user=obj.user_id,
            is_active=True,
            moderation_status="approved",
        ).count()

    def get_properties(self, obj):
        listings = PropertyListing.objects.filter(
            user=obj.user_id,
            is_active=True,
            moderation_status="approved",
        ).prefetch_related("media_files").order_by("-created_at")
        req = self.context.get("request")
        return AgentPropertyListingSnippetSerializer(listings, many=True, context={"request": req}).data


class AgentContactEnquirySerializer(serializers.Serializer):
    """Contact form serializer for buyers sending inquiries to an agent."""
    name = serializers.CharField(max_length=150, required=True)
    mobile = serializers.CharField(max_length=20, required=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    message = serializers.CharField(required=False, allow_blank=True, default="")
    enquiry_type = serializers.CharField(required=False, default="GENERAL")
    property_id = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "phoneNumber" in data and "mobile" not in data:
            data["mobile"] = data["phoneNumber"]
        elif "phone" in data and "mobile" not in data:
            data["mobile"] = data["phone"]
        elif "contactNumber" in data and "mobile" not in data:
            data["mobile"] = data["contactNumber"]
        if "fullName" in data and "name" not in data:
            data["name"] = data["fullName"]
        if "propertyId" in data and "property_id" not in data:
            data["property_id"] = data["propertyId"]
        if "enquiryType" in data and "enquiry_type" not in data:
            data["enquiry_type"] = data["enquiryType"]
        return super().to_internal_value(data)

