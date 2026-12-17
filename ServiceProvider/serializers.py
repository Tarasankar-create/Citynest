from rest_framework import serializers
from decimal import Decimal
from django.utils import timezone
from Insurance.serializers import parse_json_or_list, safe_copy_request_data
from .models import (
    BookingMonthlyCounter,
    BookingStatus,
    ListingPaymentStatus,
    PortfolioProject,
    ProviderMedia,
    ProviderServiceListing,
    ProviderServiceListingEditMedia,
    ProviderServiceListingEditRequest,
    ProviderServiceListingMedia,
    ServiceBooking,
    ServiceCategory,
    ServiceListingEditRequestStatus,
    ServiceListingStatus,
    ServiceProviderKYC,
    ServiceProviderProfile,
    ServiceProviderReview,
    VenueHallDetail,
    VenueHallSpace,
    VenueTier,
)
from .utils import (
    calculate_venue_space_price,
    do_shifts_collide,
    format_shift_time_short,
    format_working_hours,
    generate_time_slots,
    get_shift_alias,
    get_shift_datetimes,
    is_shift_match,
    normalize_space_time_slots,
    parse_date_value,
    parse_shift_time_range,
    parse_time_value,
    STANDARD_VENUE_SHIFT_PRESETS,
)


class VenueHallSpaceSerializer(serializers.ModelSerializer):
    start_time = serializers.TimeField(format="%H:%M", input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"], required=False, allow_null=True)
    end_time = serializers.TimeField(format="%H:%M", input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"], required=False, allow_null=True)
    time_slots = serializers.ListField(child=serializers.CharField(), required=False)
    time_slots_formatted = serializers.SerializerMethodField()
    available_shifts = serializers.SerializerMethodField()
    shifting_time = serializers.SerializerMethodField()
    shift_time_short = serializers.SerializerMethodField()

    class Meta:
        model = VenueHallSpace
        fields = [
            "id",
            "name",
            "space_type",
            "area_sqft",
            "price",
            "time_slot",
            "time_slots",
            "time_slots_formatted",
            "available_shifts",
            "start_time",
            "end_time",
            "shifting_time",
            "shift_time_short",
            "turnaround_buffer_minutes",
            "guest_capacity_min",
            "guest_capacity_max",
            "is_active",
        ]

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)
        if "spaceType" in data and "space_type" not in data:
            data["space_type"] = data.pop("spaceType")
        if "areaSqft" in data and "area_sqft" not in data:
            data["area_sqft"] = data.pop("areaSqft")
        if "timeSlots" in data and "time_slots" not in data:
            data["time_slots"] = data.pop("timeSlots")
        if "timeSlot" in data and "time_slot" not in data:
            data["time_slot"] = data.pop("timeSlot")
        if "startTime" in data and "start_time" not in data:
            data["start_time"] = data.pop("startTime")
        if "endTime" in data and "end_time" not in data:
            data["end_time"] = data.pop("endTime")
        if "guestCapacityMin" in data and "guest_capacity_min" not in data:
            data["guest_capacity_min"] = data.pop("guestCapacityMin")
        if "guestCapacityMax" in data and "guest_capacity_max" not in data:
            data["guest_capacity_max"] = data.pop("guestCapacityMax")
        for bk in ("turnaroundBufferMinutes", "turnaround_buffer_minutes", "buffer_minutes", "bufferMinutes"):
            if bk in data and "turnaround_buffer_minutes" not in data:
                data["turnaround_buffer_minutes"] = data.pop(bk)

        shift_val = (
            data.get("shifting_time")
            or data.get("shiftingTime")
            or data.get("shift_time")
            or data.get("shiftTime")
        )
        if shift_val and "time_slot" not in data and "time_slots" not in data:
            data["time_slot"] = shift_val

        # Normalize time_slots and time_slot
        raw_ts = data.get("time_slots")
        legacy_ts = data.get("time_slot")
        if raw_ts is not None or legacy_ts is not None:
            aliases, formatted, _ = normalize_space_time_slots(raw_ts, legacy_slot=legacy_ts)
            data["time_slots"] = aliases
            if aliases and not legacy_ts:
                data["time_slot"] = ", ".join(aliases)

        return super().to_internal_value(data)

    def get_time_slots_formatted(self, obj) -> list:
        raw_slots = obj.time_slots or (obj.time_slot.split(",") if obj.time_slot else [])
        _, formatted, _ = normalize_space_time_slots(raw_slots, legacy_slot=obj.time_slot)
        return formatted

    def get_available_shifts(self, obj) -> list:
        raw_slots = obj.time_slots or (obj.time_slot.split(",") if obj.time_slot else [])
        _, _, shift_objs = normalize_space_time_slots(raw_slots, legacy_slot=obj.time_slot)
        for s in shift_objs:
            if "price" not in s and obj.price:
                s["price"] = float(obj.price)
        return shift_objs

    def get_shifting_time(self, obj) -> str:
        return format_shift_time_short(obj.start_time, obj.end_time, default=obj.time_slot or "10am-1pm")

    def get_shift_time_short(self, obj) -> str:
        return self.get_shifting_time(obj)

    def validate(self, data):
        min_cap = data.get("guest_capacity_min")
        max_cap = data.get("guest_capacity_max")
        if min_cap is not None and max_cap is not None and min_cap > max_cap:
            raise serializers.ValidationError({
                "guest_capacity_min": "guest_capacity_min cannot be greater than guest_capacity_max."
            })
        if "area_sqft" in data and data["area_sqft"] is not None and data["area_sqft"] <= 0:
            raise serializers.ValidationError({
                "area_sqft": "area_sqft must be greater than 0."
            })
        if "price" in data and data["price"] is not None and data["price"] < 0:
            raise serializers.ValidationError({
                "price": "price cannot be negative."
            })
        return data


class ProviderMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderMedia
        fields = ["id", "image", "caption", "is_cover", "created_at"]


class VenueHallDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = VenueHallDetail
        fields = "__all__"
        read_only_fields = ["id", "provider"]


class PortfolioProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioProject
        fields = "__all__"
        read_only_fields = ["id", "provider", "created_at"]


class ServiceProviderKYCSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceProviderKYC
        fields = "__all__"
        read_only_fields = ["id", "provider", "kyc_status", "verified_at", "created_at"]


class ServiceProviderProfileListSerializer(serializers.ModelSerializer):
    """List serializer for public directory cards (Architects, Contractors, Packers, Halls)."""
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    hall_details = VenueHallDetailSerializer(read_only=True)
    media_files = ProviderMediaSerializer(many=True, read_only=True)
    business_start_time = serializers.TimeField(format="%H:%M", read_only=True)
    business_end_time = serializers.TimeField(format="%H:%M", read_only=True)
    time_slots_short = serializers.SerializerMethodField()
    time_slots = serializers.SerializerMethodField()

    # Show on Top / Boost fields
    isFeatured = serializers.BooleanField(source="is_featured", read_only=True)
    featuredUntil = serializers.DateTimeField(source="featured_until", read_only=True)
    featuredAt = serializers.DateTimeField(source="featured_at", read_only=True)
    featuredFeePaid = serializers.DecimalField(source="featured_fee_paid", max_digits=12, decimal_places=2, read_only=True)
    badge_text = serializers.SerializerMethodField()
    weighted_rating = serializers.FloatField(read_only=True)
    weightedRating = serializers.FloatField(source="weighted_rating", read_only=True)

    class Meta:
        model = ServiceProviderProfile
        fields = [
            "id", "user_id", "category", "business_name", "owner_name", "phone", "email",
            "city", "state", "address", "pincode", "experience_years", "team_size",
            "projects_completed", "rating", "reviews_count", "weighted_rating", "weightedRating",
            "price_starting", "price_unit",
            "about", "working_hours", "business_start_time",
            "business_end_time", "time_slots_short", "time_slots", "logo", "cover_image",
            "is_verified", "is_featured", "featured_until", "featured_at", "featured_fee_paid",
            "isFeatured", "featuredUntil", "featuredAt", "featuredFeePaid", "badge_text",
            "is_active", "hall_details", "media_files",
        ]

    def get_badge_text(self, obj):
        if obj.is_featured:
            return "Featured Provider"
        if obj.is_verified:
            return "Verified"
        return ""

    def get_time_slots_short(self, obj):
        return generate_time_slots(obj.business_start_time, obj.business_end_time)["time_slots_short"]

    def get_time_slots(self, obj):
        return generate_time_slots(obj.business_start_time, obj.business_end_time)["time_slots"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        exp = instance.experience_years if instance.experience_years is not None else 1
        data["experience_years"] = exp
        data["experienceYears"] = exp
        data["years_of_experience"] = exp
        data["yearsOfExperience"] = exp
        data["year_of_experience"] = exp
        data["yearOfExperience"] = exp
        data["years_experience"] = exp
        data["yearsExperience"] = exp
        data["experience"] = exp
        if data.get("category") == "general":
            cat_info = resolve_provider_dynamic_categories(instance)
            data["category"] = cat_info["category"]
            data["category_display"] = cat_info["category_display"]
            data["categories"] = cat_info["categories"]
        VENUE_CATS = (
            "VENUE_HALL", "venue_rental", "mandap", "banquet", "banquet_hall",
            "convention", "convention_hall", "party_hall", "open_lawn", "marriage_hall", "wedding_hall"
        )
        has_venue = bool(
            getattr(instance, "hall_details", None) is not None
            or getattr(instance, "category", "") in VENUE_CATS
            or instance.service_listings.filter(provider_type__in=VENUE_CATS).exists()
        )
        if not has_venue:
            data["hall_details"] = None
        return data


class ServiceProviderProfileDetailSerializer(serializers.ModelSerializer):
    """Deep profile detail serializer including portfolio and hall details."""
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    kyc_details = ServiceProviderKYCSerializer(read_only=True)
    hall_details = VenueHallDetailSerializer(read_only=True)
    portfolio_projects = PortfolioProjectSerializer(many=True, read_only=True)
    media_files = ProviderMediaSerializer(many=True, read_only=True)
    weighted_rating = serializers.FloatField(read_only=True)
    weightedRating = serializers.FloatField(source="weighted_rating", read_only=True)

    business_start_time = serializers.TimeField(format="%H:%M", required=False, allow_null=True)
    business_end_time = serializers.TimeField(format="%H:%M", required=False, allow_null=True)
    time_slots = serializers.SerializerMethodField()
    time_slots_short = serializers.SerializerMethodField()
    available_time_slots = serializers.SerializerMethodField()

    pan_number = serializers.SerializerMethodField()
    aadhar_number = serializers.SerializerMethodField()
    gst_number = serializers.SerializerMethodField()
    cin_number = serializers.SerializerMethodField()
    pan_card = serializers.SerializerMethodField()
    aadhar_card = serializers.SerializerMethodField()

    class Meta:
        model = ServiceProviderProfile
        fields = "__all__"

    def _file_url(self, file_field):
        if file_field:
            try:
                request = self.context.get("request")
                if request:
                    return request.build_absolute_uri(file_field.url)
                return file_field.url
            except Exception:
                return str(file_field)
        return ""

    def get_time_slots(self, obj):
        return generate_time_slots(obj.business_start_time, obj.business_end_time)["time_slots"]

    def get_time_slots_short(self, obj):
        return generate_time_slots(obj.business_start_time, obj.business_end_time)["time_slots_short"]

    def get_available_time_slots(self, obj):
        request = self.context.get("request")
        date_param = request.query_params.get("date") if request and hasattr(request, "query_params") else None
        return generate_time_slots(
            obj.business_start_time,
            obj.business_end_time,
            provider_id=obj.id,
            date=date_param,
        )["available_time_slots"]

    def get_pan_number(self, obj):
        kyc = getattr(obj, "kyc_details", None)
        if kyc and kyc.pan_number:
            return kyc.pan_number
        return (obj.user.pan_number if obj.user else "") or ""

    def get_aadhar_number(self, obj):
        kyc = getattr(obj, "kyc_details", None)
        if kyc and kyc.aadhar_number:
            return kyc.aadhar_number
        return (obj.user.aadhar_number if obj.user else "") or ""

    def get_gst_number(self, obj):
        kyc = getattr(obj, "kyc_details", None)
        if kyc and kyc.gst_number:
            return kyc.gst_number
        return (obj.user.gst_number if obj.user else "") or ""

    def get_cin_number(self, obj):
        kyc = getattr(obj, "kyc_details", None)
        if kyc and kyc.cin_number:
            return kyc.cin_number
        return (obj.user.cin_number if obj.user else "") or ""

    def get_pan_card(self, obj):
        return self._file_url(obj.user.pan_card if obj.user else None)

    def get_aadhar_card(self, obj):
        return self._file_url(obj.user.aadhar_card if obj.user else None)

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)

        # Handle services_offered and custom_services_offered
        services = data.get("services_offered") or data.get("servicesOffered") or data.get("services")
        if services is not None:
            if isinstance(services, str):
                services = parse_json_or_list(services)
            elif not isinstance(services, list):
                services = [services]
        else:
            services = list(self.instance.services_offered) if self.instance and self.instance.services_offered else []

        custom_list = (
            data.get("custom_services_offered")
            or data.get("customServicesOffered")
            or data.get("custom_services")
            or data.get("customServices")
        )
        if custom_list is not None:
            if isinstance(custom_list, str):
                custom_list = parse_json_or_list(custom_list)
            elif not isinstance(custom_list, list):
                custom_list = [custom_list]
        else:
            custom_list = []

        single_custom = (
            data.get("custom_service")
            or data.get("customService")
            or data.get("custom_service_offered")
            or data.get("customServiceOffered")
        )
        if single_custom and str(single_custom).strip():
            custom_list.append(str(single_custom).strip())

        if services or custom_list:
            combined = []
            for s in (services + custom_list):
                item = str(s).strip()
                if item and item not in combined:
                    combined.append(item)
            data["services_offered"] = combined

        for k in (
            "servicesOffered", "custom_services", "customServices",
            "custom_services_offered", "customServicesOffered",
            "custom_service", "customService", "custom_service_offered",
            "customServiceOffered", "services"
        ):
            if k in data:
                del data[k]

        if "businessName" in data and "business_name" not in data:
            data["business_name"] = data["businessName"]
        if "ownerName" in data and "owner_name" not in data:
            data["owner_name"] = data["ownerName"]

        # Map experience aliases
        exp_input = (
            data.get("experience_years")
            or data.get("experienceYears")
            or data.get("years_of_experience")
            or data.get("yearsOfExperience")
            or data.get("year_of_experience")
            or data.get("yearOfExperience")
            or data.get("years_experience")
            or data.get("yearsExperience")
            or data.get("experience")
        )
        if exp_input is not None:
            try:
                data["experience_years"] = max(0, int(exp_input))
            except (ValueError, TypeError):
                pass

        # Handle Business Hours & Working Days aliases
        start_val = data.get("businessStartTime") or data.get("business_start_time") or data.get("startTime") or data.get("start_time")
        if start_val is not None:
            data["business_start_time"] = parse_time_value(start_val, is_end=False, default_hour=9)

        end_val = data.get("businessEndTime") or data.get("business_end_time") or data.get("endTime") or data.get("end_time")
        if end_val is not None:
            data["business_end_time"] = parse_time_value(end_val, is_end=True, default_hour=17)

        if "workingHours" in data and "working_hours" not in data:
            data["working_hours"] = data["workingHours"]

        # Automatically synchronize working_hours if start or end changed
        if ("business_start_time" in data or "business_end_time" in data) and "working_hours" not in data:
            s_t = data.get("business_start_time") or (self.instance.business_start_time if self.instance else None)
            e_t = data.get("business_end_time") or (self.instance.business_end_time if self.instance else None)
            if s_t and e_t:
                data["working_hours"] = format_working_hours(s_t, e_t)

        for ak in (
            "businessStartTime", "businessEndTime", "startTime", "endTime", "workingDays", "workingHours", "slotDurationMinutes",
            "cin_number", "cinNumber", "cinnumber", "CIN", "gst_number", "gstNumber", "gstnumber",
            "pan_number", "aadhar_number", "panCard", "aadharCard"
        ):
            if ak in data:
                del data[ak]

        return super().to_internal_value(data)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        exp = instance.experience_years if instance.experience_years is not None else 1
        ret["experience_years"] = exp
        ret["experienceYears"] = exp
        ret["years_of_experience"] = exp
        ret["yearsOfExperience"] = exp
        ret["year_of_experience"] = exp
        ret["yearOfExperience"] = exp
        ret["years_experience"] = exp
        ret["yearsExperience"] = exp
        ret["experience"] = exp
        # Completely remove primary service categorization & offerings from business profile representation
        ret.pop("category", None)
        ret.pop("category_display", None)
        ret.pop("provider_type", None)
        ret.pop("providerType", None)
        ret.pop("services_offered", None)
        ret.pop("servicesOffered", None)
        ret.pop("custom_services_offered", None)
        ret.pop("customServicesOffered", None)
        ret.pop("custom_services", None)
        ret.pop("customServices", None)
        VENUE_CATS = (
            "VENUE_HALL", "venue_rental", "mandap", "banquet", "banquet_hall",
            "convention", "convention_hall", "party_hall", "open_lawn", "marriage_hall", "wedding_hall"
        )
        has_venue = bool(
            getattr(instance, "hall_details", None) is not None
            or getattr(instance, "category", "") in VENUE_CATS
            or instance.service_listings.filter(provider_type__in=VENUE_CATS).exists()
        )
        if not has_venue:
            ret["hall_details"] = None
        if instance.user:
            from LoginAccess.serializers import resolve_user_subscription_info
            info = resolve_user_subscription_info(instance.user)
            for k, v in info.items():
                ret[k] = v
        return ret

    def update(self, instance, validated_data):
        # Allow updating notification preferences on user model via service provider profile
        if hasattr(self, "initial_data") and instance.user:
            user = instance.user
            user_update_fields = []
            for ek in ["emailNotifications", "email_notifications"]:
                if ek in self.initial_data:
                    val = self.initial_data[ek]
                    user.email_notifications = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                    user_update_fields.append("email_notifications")
                    break
            for sk in ["smsNotifications", "sms_notifications"]:
                if sk in self.initial_data:
                    val = self.initial_data[sk]
                    user.sms_notifications = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                    user_update_fields.append("sms_notifications")
                    break
            for mk in ["marketingEmails", "marketing_emails"]:
                if mk in self.initial_data:
                    val = self.initial_data[mk]
                    user.marketing_emails = val if isinstance(val, bool) else str(val).lower() in ("true", "1", "yes")
                    user_update_fields.append("marketing_emails")
                    break
            if user_update_fields:
                user.save(update_fields=list(set(user_update_fields)))

        return super().update(instance, validated_data)


class ServiceProviderRegisterSerializer(serializers.Serializer):
    """Simplified Multi-Section Onboarding Serializer with KYC & document verification focus."""
    # Step 1: Basic Profile Details (Business identity & contact)
    business_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    owner_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=10, required=False, allow_blank=True)
    experience_years = serializers.IntegerField(required=False, default=1)
    experienceYears = serializers.IntegerField(required=False)
    years_of_experience = serializers.IntegerField(required=False)
    yearsOfExperience = serializers.IntegerField(required=False)
    year_of_experience = serializers.IntegerField(required=False)
    yearOfExperience = serializers.IntegerField(required=False)
    years_experience = serializers.IntegerField(required=False)
    yearsExperience = serializers.IntegerField(required=False)
    experience = serializers.IntegerField(required=False)
    price_starting = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    about = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)

    # Operational Business Hours (Opening & Closing Times)
    business_start_time = serializers.CharField(required=False, allow_blank=True, default="09:00")
    business_end_time = serializers.CharField(required=False, allow_blank=True, default="18:00")
    businessStartTime = serializers.CharField(required=False, allow_blank=True)
    businessEndTime = serializers.CharField(required=False, allow_blank=True)
    startTime = serializers.CharField(required=False, allow_blank=True)
    endTime = serializers.CharField(required=False, allow_blank=True)
    start_time = serializers.CharField(required=False, allow_blank=True)
    end_time = serializers.CharField(required=False, allow_blank=True)
    opening_time = serializers.CharField(required=False, allow_blank=True)
    closing_time = serializers.CharField(required=False, allow_blank=True)

    # Aliases for contact & business details
    businessName = serializers.CharField(max_length=255, required=False, allow_blank=True)
    officeName = serializers.CharField(max_length=255, required=False, allow_blank=True)
    office_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    phoneNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)
    pin_code = serializers.CharField(max_length=10, required=False, allow_blank=True)
    pinCode = serializers.CharField(max_length=10, required=False, allow_blank=True)
    category = serializers.CharField(max_length=50, required=False, default="general", allow_blank=True)
    provider_type = serializers.CharField(max_length=50, required=False, default="general", allow_blank=True)
    providerType = serializers.CharField(max_length=50, required=False, default="general", allow_blank=True)
    pesticide_license = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pesticideLicense = serializers.CharField(max_length=100, required=False, allow_blank=True)

    # Step 2: KYC & Legal
    pan_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    panNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    aadhar_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    aadharNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    adharNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    adhar_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    gst_number = serializers.CharField(max_length=25, required=False, allow_blank=True)
    certificate_number = serializers.CharField(max_length=100, required=False, allow_blank=True)
    liquor_license_number = serializers.CharField(max_length=100, required=False, allow_blank=True)
    trade_license = serializers.CharField(max_length=100, required=False, allow_blank=True)
    tradeLicense = serializers.CharField(max_length=100, required=False, allow_blank=True)
    fssai_license = serializers.CharField(max_length=100, required=False, allow_blank=True)
    fssaiLicense = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pollution_control = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pollutionControl = serializers.CharField(max_length=100, required=False, allow_blank=True)
    liquor_license = serializers.CharField(max_length=100, required=False, allow_blank=True)
    liquorLicense = serializers.CharField(max_length=100, required=False, allow_blank=True)

    # Step 3: Venue/Hall Details (Conditional - only for venue rentals)
    venue_type = serializers.CharField(required=False, allow_blank=True)
    venueType = serializers.CharField(required=False, allow_blank=True)
    hall_type = serializers.CharField(required=False, allow_blank=True)
    hallType = serializers.CharField(required=False, allow_blank=True)
    hall_capacity = serializers.IntegerField(required=False, allow_null=True, default=None)
    hallCapacity = serializers.IntegerField(required=False, allow_null=True, default=None)
    hall_size = serializers.IntegerField(required=False, allow_null=True, default=None)
    hallSize = serializers.IntegerField(required=False, allow_null=True, default=None)
    guest_capacity_min = serializers.IntegerField(required=False, allow_null=True, default=None)
    guest_capacity_max = serializers.IntegerField(required=False, allow_null=True, default=None)
    hall_size_sqft = serializers.IntegerField(required=False, allow_null=True, default=None)
    price_per_day = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    pricePerDay = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    price_per_hour = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    pricePerHour = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    advance_payment = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    advancePayment = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, default=None)
    cancellation_policy = serializers.CharField(required=False, allow_blank=True)
    cancellationPolicy = serializers.CharField(required=False, allow_blank=True)
    price_per_plate_veg = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, allow_null=True, default=None)
    price_per_plate_non_veg = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, allow_null=True, default=None)
    hall_amenities = serializers.ListField(child=serializers.CharField(), required=False, default=list)

    # Amenity boolean aliases
    parkingAvailable = serializers.BooleanField(required=False, default=False)
    acAvailable = serializers.BooleanField(required=False, default=False)
    cateringAvailable = serializers.BooleanField(required=False, default=False)
    decorationAvailable = serializers.BooleanField(required=False, default=False)
    soundSystem = serializers.BooleanField(required=False, default=False)
    projectorAvailable = serializers.BooleanField(required=False, default=False)
    stageAvailable = serializers.BooleanField(required=False, default=False)
    changingRooms = serializers.BooleanField(required=False, default=False)
    hasKitchen = serializers.BooleanField(required=False, default=False)

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)

        # 1. Map business name
        if "officeName" in data and "business_name" not in data:
            data["business_name"] = data["officeName"]
        elif "office_name" in data and "business_name" not in data:
            data["business_name"] = data["office_name"]
        elif "businessName" in data and "business_name" not in data:
            data["business_name"] = data["businessName"]

        # 2. Map phone number
        if "phoneNumber" in data and "phone" not in data:
            data["phone"] = data["phoneNumber"]
        elif "phone_number" in data and "phone" not in data:
            data["phone"] = data["phone_number"]
        elif "mobile" in data and "phone" not in data:
            data["phone"] = data["mobile"]

        # 3. Map pin code
        if "pinCode" in data and "pincode" not in data:
            data["pincode"] = data["pinCode"]
        elif "pin_code" in data and "pincode" not in data:
            data["pincode"] = data["pin_code"]

        # 4. Map description / about
        if "description" in data and "about" not in data:
            data["about"] = data["description"]
        elif "desc" in data and "about" not in data:
            data["about"] = data["desc"]

        # 4b. Map operational business hours
        for sk in ("businessStartTime", "startTime", "start_time", "opening_time"):
            if sk in data and "business_start_time" not in data:
                data["business_start_time"] = data[sk]
        for ek in ("businessEndTime", "endTime", "end_time", "closing_time"):
            if ek in data and "business_end_time" not in data:
                data["business_end_time"] = data[ek]

        # 5. Map category and normalize all provider types (including pest_control)
        raw_cat = data.get("category") or data.get("providerType") or data.get("provider_type") or data.get("serviceCategory")
        if raw_cat:
            c = str(raw_cat).strip().lower().replace(" ", "_").replace("-", "_")
            if c in ("architect", "architects", "architecture", "architect_&_interior_designer", "architect_and_interior_designer"):
                data["category"] = "architect"
            elif c in ("contractor", "contractors", "building_contractor", "general_contractor"):
                data["category"] = "contractor"
            elif c in ("interior", "interior_designer", "interiors", "home_interior"):
                data["category"] = "interior"
            elif c in ("paint", "painter", "painting", "painting_service"):
                data["category"] = "paint"
            elif c in ("civil", "civil_contractor", "construction"):
                data["category"] = "civil"
            elif c in ("plumbing", "plumber", "plumbing_service"):
                data["category"] = "plumbing"
            elif c in ("electrical", "electrician", "electrical_service"):
                data["category"] = "electrical"
            elif c in ("venue_rental", "venue_hall", "hall", "banquet", "banquet_hall", "wedding_hall", "convention_center", "party_hall", "marriage_hall", "mandap", "venue___hall_rental"):
                data["category"] = "venue_rental"
            elif c in ("pest_control", "pest", "pestcontrol", "paste_control", "pastecontrol", "pest_control_service", "pest_control_services"):
                data["category"] = "pest_control"
            elif c in ("packers_movers", "packers_and_movers", "packers and movers", "packers", "movers", "packers_&_movers"):
                data["category"] = "PACKERS_MOVERS"
            else:
                data["category"] = raw_cat
        else:
            data["category"] = "general"

        if not data.get("business_name"):
            req_u = getattr(self.context.get("request"), "user", None)
            data["business_name"] = (getattr(req_u, "name", "") if req_u else "") or "Service Provider"

        if not data.get("phone"):
            req_u = getattr(self.context.get("request"), "user", None)
            data["phone"] = (getattr(req_u, "mobile_number", "") if req_u else "") or ""

        if "city" not in data:
            data["city"] = ""

        # 6. Map experience
        exp_input = (
            data.get("experience_years")
            or data.get("experienceYears")
            or data.get("years_of_experience")
            or data.get("yearsOfExperience")
            or data.get("year_of_experience")
            or data.get("yearOfExperience")
            or data.get("years_experience")
            or data.get("yearsExperience")
            or data.get("experience")
        )
        if exp_input is not None:
            try:
                data["experience_years"] = max(0, int(exp_input))
            except (ValueError, TypeError):
                data["experience_years"] = 1

        # Clean out any services_offered or custom_services if sent
        for k in (
            "services_offered", "servicesOffered", "custom_services", "customServices",
            "custom_services_offered", "customServicesOffered",
            "custom_service", "customService", "custom_service_offered",
            "customServiceOffered", "services"
        ):
            if k in data:
                del data[k]

        # 8. Map owner_name with user fallback
        if not data.get("owner_name"):
            user = None
            req = self.context.get("request")
            if req and hasattr(req, "user") and req.user.is_authenticated:
                user = req.user
            data["owner_name"] = (
                data.get("ownerName")
                or data.get("fullName")
                or data.get("full_name")
                or data.get("name")
                or (getattr(user, "name", "") if user else "")
                or "Service Partner"
            )

        # 9. Map email
        if "userEmail" in data and "email" not in data:
            data["email"] = data["userEmail"]

        # 10. Map venue fields (only for venue rental or when explicit positive value provided)
        is_venue_category = bool(data.get("category") in ("VENUE_HALL", "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn"))
        if "venueType" in data and str(data["venueType"]).strip():
            data["venue_type"] = data["venueType"]
            if "hall_type" not in data:
                data["hall_type"] = data["venueType"]
        if "hallCapacity" in data:
            val = data["hallCapacity"]
            if val is not None and str(val).strip() != "" and str(val).strip().isdigit() and int(str(val).strip()) > 0:
                int_val = int(str(val).strip())
                data["hall_capacity"] = int_val
                if "guest_capacity_max" not in data:
                    data["guest_capacity_max"] = int_val
            elif is_venue_category:
                data["hall_capacity"] = 500
                if "guest_capacity_max" not in data:
                    data["guest_capacity_max"] = 500
            else:
                data["hall_capacity"] = None
        if "hallSize" in data:
            val = data["hallSize"]
            if val is not None and str(val).strip() != "" and str(val).strip().isdigit() and int(str(val).strip()) > 0:
                int_val = int(str(val).strip())
                data["hall_size"] = int_val
                if "hall_size_sqft" not in data:
                    data["hall_size_sqft"] = int_val
            elif is_venue_category:
                data["hall_size"] = 2500
                if "hall_size_sqft" not in data:
                    data["hall_size_sqft"] = 2500
            else:
                data["hall_size"] = None
        if "pricePerDay" in data and "price_per_day" not in data:
            data["price_per_day"] = data["pricePerDay"] or 0.00
        if "pricePerHour" in data and "price_per_hour" not in data:
            data["price_per_hour"] = data["pricePerHour"] or 0.00
        if "advancePayment" in data and "advance_payment" not in data:
            data["advance_payment"] = data["advancePayment"] or 0.00
        if "cancellationPolicy" in data and "cancellation_policy" not in data:
            data["cancellation_policy"] = data["cancellationPolicy"]

        for ak in ("businessStartTime", "businessEndTime", "startTime", "endTime", "workingDays", "workingHours", "slotDurationMinutes", "working_hours"):
            if ak in data:
                del data[ak]

        return super().to_internal_value(data)


class ServiceProviderRegistrationResponseSerializer(serializers.ModelSerializer):
    """Clean, focused serializer for Service Provider Onboarding registration response."""
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    business_start_time = serializers.TimeField(format="%H:%M", read_only=True)
    business_end_time = serializers.TimeField(format="%H:%M", read_only=True)
    logo = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()

    class Meta:
        model = ServiceProviderProfile
        fields = [
            "id",
            "user_id",
            "business_name",
            "owner_name",
            "phone",
            "email",
            "city",
            "state",
            "address",
            "pincode",
            "experience_years",
            "about",
            "business_start_time",
            "business_end_time",
            "working_hours",
            "logo",
            "cover_image",
            "is_verified",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def _file_url(self, file_field):
        if file_field:
            try:
                request = self.context.get("request")
                if request:
                    return request.build_absolute_uri(file_field.url)
                return file_field.url
            except Exception:
                return str(file_field)
        return None

    def get_logo(self, obj):
        return self._file_url(obj.logo)

    def get_cover_image(self, obj):
        return self._file_url(obj.cover_image)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        exp = instance.experience_years if instance.experience_years is not None else 1
        ret["experience_years"] = exp
        ret["experienceYears"] = exp
        ret["years_of_experience"] = exp
        ret["yearsOfExperience"] = exp
        ret["year_of_experience"] = exp
        ret["yearOfExperience"] = exp
        ret["years_experience"] = exp
        ret["yearsExperience"] = exp
        ret["experience"] = exp
        return ret


class ServiceProviderSubmitVerificationSerializer(serializers.Serializer):
    """
    Dedicated KYC Document Verification Submission Serializer.
    Accepts mandatory PAN card & Aadhaar card files and numbers,
    plus operating business hours, optional trade license, and GST certificate.
    """
    pan_number = serializers.CharField(max_length=20, required=True)
    pan_card = serializers.FileField(required=False, allow_null=True)
    aadhar_number = serializers.CharField(max_length=20, required=True)
    aadhar_card = serializers.FileField(required=False, allow_null=True)

    # Documents
    trade_license = serializers.CharField(max_length=100, required=False, allow_blank=True)
    trade_license_file = serializers.FileField(required=False, allow_null=True)
    gst_number = serializers.CharField(max_length=25, required=True)
    gst_certificate = serializers.FileField(required=False, allow_null=True)
    cin_number = serializers.CharField(max_length=25, required=False, allow_blank=True)
    cinNumber = serializers.CharField(max_length=25, required=False, allow_blank=True)

    # Aliases
    panNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    panCard = serializers.FileField(required=False, allow_null=True)
    aadharNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    aadharCard = serializers.FileField(required=False, allow_null=True)
    adharNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    adharCard = serializers.FileField(required=False, allow_null=True)
    adharcard = serializers.FileField(required=False, allow_null=True)
    tradeLicense = serializers.CharField(max_length=100, required=False, allow_blank=True)
    tradeLicenseFile = serializers.FileField(required=False, allow_null=True)
    gstNumber = serializers.CharField(max_length=25, required=False, allow_blank=True)
    gstCertificate = serializers.FileField(required=False, allow_null=True)

    # Basic Business Information (Auto-filled & fillable if missing)
    business_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    businessName = serializers.CharField(max_length=255, required=False, allow_blank=True)
    officeName = serializers.CharField(max_length=255, required=False, allow_blank=True)
    office_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    owner_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    ownerName = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    phoneNumber = serializers.CharField(max_length=20, required=False, allow_blank=True)
    mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    userEmail = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=10, required=False, allow_blank=True)
    pinCode = serializers.CharField(max_length=10, required=False, allow_blank=True)
    pin_code = serializers.CharField(max_length=10, required=False, allow_blank=True)
    experience_years = serializers.IntegerField(required=False)
    experienceYears = serializers.IntegerField(required=False)
    years_of_experience = serializers.IntegerField(required=False)
    yearsOfExperience = serializers.IntegerField(required=False)
    year_of_experience = serializers.IntegerField(required=False)
    yearOfExperience = serializers.IntegerField(required=False)
    years_experience = serializers.IntegerField(required=False)
    yearsExperience = serializers.IntegerField(required=False)
    experience = serializers.IntegerField(required=False)

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)

        # Basic Info mapping
        for bk in ("businessName", "officeName", "office_name"):
            if bk in data and "business_name" not in data:
                data["business_name"] = data[bk]
        if "ownerName" in data and "owner_name" not in data:
            data["owner_name"] = data["ownerName"]
        for pk in ("phoneNumber", "mobile", "phone_number"):
            if pk in data and "phone" not in data:
                data["phone"] = data[pk]
        if "userEmail" in data and "email" not in data:
            data["email"] = data["userEmail"]
        for pink in ("pinCode", "pin_code"):
            if pink in data and "pincode" not in data:
                data["pincode"] = data[pink]

        # Experience mapping
        exp_input = (
            data.get("experience_years")
            or data.get("experienceYears")
            or data.get("years_of_experience")
            or data.get("yearsOfExperience")
            or data.get("year_of_experience")
            or data.get("yearOfExperience")
            or data.get("years_experience")
            or data.get("yearsExperience")
            or data.get("experience")
        )
        if exp_input is not None:
            try:
                data["experience_years"] = max(0, int(exp_input))
            except (ValueError, TypeError):
                pass

        # PAN mapping
        if "panNumber" in data and "pan_number" not in data:
            data["pan_number"] = data["panNumber"]
        if "panCard" in data and "pan_card" not in data:
            data["pan_card"] = data["panCard"]
        elif "pancard" in data and "pan_card" not in data:
            data["pan_card"] = data["pancard"]

        # Aadhaar mapping
        for ak in ("aadharNumber", "adharNumber", "adhar_number", "adhaarNumber", "adhaar_number"):
            if ak in data and "aadhar_number" not in data:
                data["aadhar_number"] = data[ak]
        for afk in ("aadharCard", "adharCard", "adharcard", "adhaarCard", "adhaar_card"):
            if afk in data and "aadhar_card" not in data:
                data["aadhar_card"] = data[afk]

        # Trade license mapping
        if "tradeLicense" in data and "trade_license" not in data:
            data["trade_license"] = data["tradeLicense"]
        if "tradeLicenseFile" in data and "trade_license_file" not in data:
            data["trade_license_file"] = data["tradeLicenseFile"]
        elif "trade_license" in data and hasattr(data["trade_license"], "read"):
            data["trade_license_file"] = data["trade_license"]

        # GST mapping
        if "gstNumber" in data and "gst_number" not in data:
            data["gst_number"] = data["gstNumber"]
        if "gstCertificate" in data and "gst_certificate" not in data:
            data["gst_certificate"] = data["gstCertificate"]

        # CIN mapping
        for ck in ("cinNumber", "cinnumber", "cin_number", "CIN"):
            if ck in data and "cin_number" not in data:
                data["cin_number"] = data[ck]

        return super().to_internal_value(data)


class ServiceBookingCreateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(write_only=True, required=False)
    mobile = serializers.CharField(write_only=True, required=False)
    phone = serializers.CharField(write_only=True, required=False)
    email = serializers.EmailField(write_only=True, required=False)
    description = serializers.CharField(write_only=True, required=False)
    desc = serializers.CharField(write_only=True, required=False)
    address = serializers.CharField(write_only=True, required=False)
    mover_id = serializers.CharField(write_only=True, required=False)
    moverId = serializers.CharField(write_only=True, required=False)
    packer_id = serializers.CharField(write_only=True, required=False)
    packerId = serializers.CharField(write_only=True, required=False)
    packers_id = serializers.CharField(write_only=True, required=False)
    packersId = serializers.CharField(write_only=True, required=False)
    packer_name = serializers.CharField(write_only=True, required=False)
    packerName = serializers.CharField(write_only=True, required=False)
    packers_name = serializers.CharField(write_only=True, required=False)
    packersName = serializers.CharField(write_only=True, required=False)
    mover_name = serializers.CharField(write_only=True, required=False)
    moverName = serializers.CharField(write_only=True, required=False)
    company_name = serializers.CharField(write_only=True, required=False)
    # Contractor & Booking Aliases
    projectType = serializers.CharField(write_only=True, required=False)
    project_type = serializers.CharField(write_only=True, required=False)
    contractor_id = serializers.CharField(write_only=True, required=False)
    contractorId = serializers.CharField(write_only=True, required=False)
    contractor_name = serializers.CharField(write_only=True, required=False)
    contractorName = serializers.CharField(write_only=True, required=False)

    # Architect Consultation Aliases
    architect_id = serializers.CharField(write_only=True, required=False)
    architectId = serializers.CharField(write_only=True, required=False)
    architect_name = serializers.CharField(write_only=True, required=False)
    architectName = serializers.CharField(write_only=True, required=False)

    # Mandap, Hall & Venue Booking Aliases
    hall_id = serializers.CharField(write_only=True, required=False)
    hallId = serializers.CharField(write_only=True, required=False)
    mandap_id = serializers.CharField(write_only=True, required=False)
    mandapId = serializers.CharField(write_only=True, required=False)
    convention_hall_id = serializers.CharField(write_only=True, required=False)
    conventionHallId = serializers.CharField(write_only=True, required=False)
    banquet_hall_id = serializers.CharField(write_only=True, required=False)
    banquetHallId = serializers.CharField(write_only=True, required=False)
    party_hall_id = serializers.CharField(write_only=True, required=False)
    partyHallId = serializers.CharField(write_only=True, required=False)
    pirty_hall_id = serializers.CharField(write_only=True, required=False)
    pirtyHallId = serializers.CharField(write_only=True, required=False)
    open_lawn_id = serializers.CharField(write_only=True, required=False)
    openLawnId = serializers.CharField(write_only=True, required=False)
    lawn_id = serializers.CharField(write_only=True, required=False)
    lawnId = serializers.CharField(write_only=True, required=False)
    venue_id = serializers.CharField(write_only=True, required=False)
    venueId = serializers.CharField(write_only=True, required=False)
    hall_name = serializers.CharField(write_only=True, required=False)
    hallName = serializers.CharField(write_only=True, required=False)
    mandap_name = serializers.CharField(write_only=True, required=False)
    mandapName = serializers.CharField(write_only=True, required=False)
    convention_hall_name = serializers.CharField(write_only=True, required=False)
    conventionHallName = serializers.CharField(write_only=True, required=False)
    banquet_hall_name = serializers.CharField(write_only=True, required=False)
    banquetHallName = serializers.CharField(write_only=True, required=False)
    party_hall_name = serializers.CharField(write_only=True, required=False)
    partyHallName = serializers.CharField(write_only=True, required=False)
    pirty_hall_name = serializers.CharField(write_only=True, required=False)
    pirtyHallName = serializers.CharField(write_only=True, required=False)
    open_lawn_name = serializers.CharField(write_only=True, required=False)
    openLawnName = serializers.CharField(write_only=True, required=False)
    lawn_name = serializers.CharField(write_only=True, required=False)
    lawnName = serializers.CharField(write_only=True, required=False)
    venue_name = serializers.CharField(write_only=True, required=False)
    venueName = serializers.CharField(write_only=True, required=False)
    venue_type = serializers.CharField(write_only=True, required=False)
    venueType = serializers.CharField(write_only=True, required=False)
    hall_type = serializers.CharField(write_only=True, required=False)
    hallType = serializers.CharField(write_only=True, required=False)
    event_date = serializers.CharField(write_only=True, required=False)
    eventDate = serializers.CharField(write_only=True, required=False)
    booking_date = serializers.CharField(write_only=True, required=False)
    bookingDate = serializers.CharField(write_only=True, required=False)
    guests = serializers.IntegerField(write_only=True, required=False)
    guestCount = serializers.IntegerField(write_only=True, required=False)
    capacity = serializers.IntegerField(write_only=True, required=False)
    terms = serializers.BooleanField(write_only=True, required=False)
    terms_accepted = serializers.BooleanField(write_only=True, required=False)
    termsAccepted = serializers.BooleanField(write_only=True, required=False)

    # Customer Details Aliases
    fullName = serializers.CharField(write_only=True, required=False)
    full_name = serializers.CharField(write_only=True, required=False)
    customerName = serializers.CharField(write_only=True, required=False)
    mobileNumber = serializers.CharField(write_only=True, required=False)
    mobile_number = serializers.CharField(write_only=True, required=False)
    phoneNumber = serializers.CharField(write_only=True, required=False)
    phone_number = serializers.CharField(write_only=True, required=False)
    contactNumber = serializers.CharField(write_only=True, required=False)
    contact_number = serializers.CharField(write_only=True, required=False)
    customerMobile = serializers.CharField(write_only=True, required=False)
    customerEmail = serializers.CharField(write_only=True, required=False)

    # Schedule a Visit Aliases
    date = serializers.CharField(write_only=True, required=False)
    visitDate = serializers.CharField(write_only=True, required=False)
    visit_date = serializers.CharField(write_only=True, required=False)
    preferredDate = serializers.CharField(write_only=True, required=False)
    preferred_date = serializers.CharField(write_only=True, required=False)
    timeSlot = serializers.CharField(write_only=True, required=False)
    time_slot = serializers.CharField(write_only=True, required=False)
    preferredTimeSlot = serializers.CharField(write_only=True, required=False)
    projectDetails = serializers.CharField(write_only=True, required=False)
    project_details = serializers.CharField(write_only=True, required=False)
    serviceId = serializers.CharField(write_only=True, required=False)
    service_id = serializers.CharField(write_only=True, required=False)
    agent = serializers.CharField(write_only=True, required=False)
    agent_name = serializers.CharField(write_only=True, required=False)
    subtype = serializers.CharField(write_only=True, required=False)

    preferred_time_slot = serializers.CharField(required=False, allow_blank=True)
    preferred_date = serializers.DateField(required=False, allow_null=True)
    service_listing = serializers.PrimaryKeyRelatedField(
        queryset=ProviderServiceListing.objects.all(),
        required=False,
        allow_null=True,
    )

    provider = serializers.PrimaryKeyRelatedField(
        queryset=ServiceProviderProfile.objects.all(),
        required=False,
    )
    customer_name = serializers.CharField(required=False)
    customer_mobile = serializers.CharField(required=False)
    customer_email = serializers.EmailField(required=False, allow_blank=True)
    service_type = serializers.CharField(required=False, default="Home Interior")
    message = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = ServiceBooking
        fields = [
            "provider", "service_listing", "preferred_time_slot", "preferred_date",
            "customer_name", "customer_mobile", "customer_email",
            "service_type", "event_or_move_date", "guest_count",
            "from_location", "to_location", "budget", "message",
            "name", "mobile", "phone", "email", "description", "desc", "address",
            "fullName", "full_name", "customerName",
            "mobileNumber", "mobile_number", "phoneNumber", "phone_number",
            "contactNumber", "contact_number", "customerMobile", "customerEmail",
            "mover_id", "moverId", "packer_id", "packerId", "packers_id", "packersId",
            "packer_name", "packerName", "packers_name", "packersName", "mover_name", "moverName",
            "company_name", "projectType", "project_type",
            "contractor_id", "contractorId", "contractor_name", "contractorName",
            "architect_id", "architectId", "architect_name", "architectName",
            "hall_id", "hallId", "mandap_id", "mandapId", "venue_id", "venueId",
            "convention_hall_id", "conventionHallId", "banquet_hall_id", "banquetHallId",
            "party_hall_id", "partyHallId", "pirty_hall_id", "pirtyHallId",
            "open_lawn_id", "openLawnId", "lawn_id", "lawnId",
            "hall_name", "hallName", "mandap_name", "mandapName", "venue_name", "venueName",
            "convention_hall_name", "conventionHallName", "banquet_hall_name", "banquetHallName",
            "party_hall_name", "partyHallName", "pirty_hall_name", "pirtyHallName",
            "open_lawn_name", "openLawnName", "lawn_name", "lawnName",
            "venue_type", "venueType", "hall_type", "hallType",
            "event_date", "eventDate", "booking_date", "bookingDate",
            "guests", "guestCount", "capacity", "terms", "terms_accepted", "termsAccepted",
            "date", "visitDate", "visit_date", "preferredDate",
            "timeSlot", "time_slot", "preferredTimeSlot", "projectDetails", "project_details",
            "serviceId", "service_id", "agent", "agent_name", "subtype",
        ]

    def to_internal_value(self, data):
        data = dict(data)
        # Customer name mapping with role aliases (Owner, Builder, Agent, Service Provider)
        c_name = (
            data.get("customer_name")
            or data.get("customerName")
            or data.get("name")
            or data.get("fullName")
            or data.get("full_name")
            or data.get("contact_person")
            or data.get("contactPerson")
            or data.get("contact_person_name")
            or data.get("owner_name")
            or data.get("ownerName")
            or data.get("builder_name")
            or data.get("builderName")
            or data.get("agent_name")
            or data.get("agentName")
        )
        if c_name:
            data["customer_name"] = str(c_name).strip()

        # Customer mobile mapping with role aliases
        c_mobile = (
            data.get("customer_mobile")
            or data.get("customerMobile")
            or data.get("mobile")
            or data.get("phone")
            or data.get("mobileNumber")
            or data.get("mobile_number")
            or data.get("phoneNumber")
            or data.get("phone_number")
            or data.get("contactNumber")
            or data.get("contact_number")
            or data.get("contact_mobile")
            or data.get("contactMobile")
            or data.get("builder_mobile")
            or data.get("agent_mobile")
            or data.get("agent_phone")
        )
        if c_mobile:
            data["customer_mobile"] = str(c_mobile).strip()

        # Customer email mapping with role aliases
        c_email = (
            data.get("customer_email")
            or data.get("customerEmail")
            or data.get("email")
            or data.get("contact_email")
            or data.get("contactEmail")
            or data.get("builder_email")
            or data.get("agent_email")
        )
        if c_email:
            data["customer_email"] = str(c_email).strip()

        # Autofill missing customer fields from authenticated request.user across roles
        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user:
            if not data.get("customer_name"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_name = getattr(user, "name", "")
                if bp and getattr(bp, "contact_person", ""):
                    u_name = bp.contact_person
                elif sp and getattr(sp, "owner_name", ""):
                    u_name = sp.owner_name
                data["customer_name"] = u_name or getattr(user, "username", "") or "Customer"

            if not data.get("customer_mobile"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_mobile = getattr(user, "mobile_number", "")
                if bp and getattr(bp, "contact_mobile", ""):
                    u_mobile = bp.contact_mobile
                elif sp and getattr(sp, "phone", ""):
                    u_mobile = sp.phone
                data["customer_mobile"] = u_mobile or "9876500000"

            if not data.get("customer_email"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_email = getattr(user, "email", "")
                if bp and getattr(bp, "contact_email", ""):
                    u_email = bp.contact_email
                elif sp and getattr(sp, "email", ""):
                    u_email = sp.email
                data["customer_email"] = u_email or ""

        # Date mapping (Visit / Event / Booking)
        v_date = (
            data.get("preferred_date")
            or data.get("preferredDate")
            or data.get("event_or_move_date")
            or data.get("eventDate")
            or data.get("event_date")
            or data.get("bookingDate")
            or data.get("booking_date")
            or data.get("visitDate")
            or data.get("visit_date")
            or data.get("date")
        )
        if v_date:
            v_date_str = str(v_date).strip()
            if not data.get("event_or_move_date"):
                data["event_or_move_date"] = v_date_str

            import datetime as dt_mod
            if isinstance(v_date, (dt_mod.date, dt_mod.datetime)):
                data["preferred_date"] = v_date.date() if isinstance(v_date, dt_mod.datetime) else v_date
            else:
                for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                    try:
                        data["preferred_date"] = dt_mod.datetime.strptime(v_date_str, fmt).date()
                        break
                    except (ValueError, TypeError):
                        pass

        # Guest count mapping for Hall / Mandap bookings
        guests = data.get("guest_count") or data.get("guests") or data.get("guestCount") or data.get("capacity")
        if guests and not data.get("guest_count"):
            try:
                data["guest_count"] = int(guests)
            except (ValueError, TypeError):
                pass

        # Time slot and project details mapping
        time_slot = (
            data.get("preferred_time_slot")
            or data.get("preferredTimeSlot")
            or data.get("shifting_time")
            or data.get("shiftingTime")
            or data.get("shift_time")
            or data.get("shiftTime")
            or data.get("timeSlot")
            or data.get("time_slot")
            or data.get("slot")
        )
        if time_slot:
            data["preferred_time_slot"] = str(time_slot).strip()

        proj_details = (
            data.get("projectDetails")
            or data.get("project_details")
            or data.get("desc")
            or data.get("description")
            or data.get("message")
            or ""
        )

        if time_slot:
            if proj_details:
                data["message"] = f"Preferred Time Slot: {time_slot} | Project Details: {proj_details}"
            else:
                data["message"] = f"Preferred Time Slot: {time_slot}"
        elif proj_details:
            data["message"] = str(proj_details).strip()

        if "address" in data and not data.get("from_location"):
            data["from_location"] = data["address"]

        # Resolve service_listing if provided
        sl_val = (
            data.get("service_listing")
            or data.get("service_listing_id")
            or data.get("serviceListingId")
            or data.get("serviceId")
            or data.get("service_id")
            or data.get("listing_id")
            or data.get("listingId")
        )
        if sl_val:
            l_obj = None
            if str(sl_val).isdigit():
                l_obj = ProviderServiceListing.objects.filter(id=int(sl_val)).first()
            if not l_obj:
                l_obj = ProviderServiceListing.objects.filter(listing_id__iexact=str(sl_val)).first()
            if l_obj:
                data["service_listing"] = l_obj.id
                # Explicitly align provider with service listing owner to prevent mismatch
                if l_obj.provider_id:
                    data["provider"] = l_obj.provider_id
                elif l_obj.user and hasattr(l_obj.user, "service_provider_profile"):
                    data["provider"] = l_obj.user.service_provider_profile.id

        # Service / project type detection
        subtype = data.get("subtype") or ""
        v_type = data.get("venueType") or data.get("venue_type") or data.get("hallType") or data.get("hall_type") or ""
        if v_type and not data.get("service_type"):
            data["service_type"] = f"{str(v_type).replace('-', ' ').title()} Booking"
        elif subtype in ["mandap", "convention-hall", "convension-hall", "banquet-hall", "party-hall", "pirty-hall", "open-lawn"]:
            s_name = "Party Hall" if subtype in ["party-hall", "pirty-hall"] else ("Convention Hall" if subtype == "convension-hall" else subtype.replace('-', ' ').title())
            data["service_type"] = f"{s_name} Booking"
        elif subtype in ["packers", "packers-movers", "packers-and-movers", "movers"] or "packer" in subtype or "mover" in subtype:
            data["service_type"] = "Packers & Movers Booking"
        elif subtype and not data.get("service_type"):
            data["service_type"] = f"Home {subtype.capitalize()}" if subtype == "interior" else subtype.title()
        elif "projectType" in data and not data.get("service_type"):
            data["service_type"] = str(data["projectType"]).strip()
        elif not data.get("service_type"):
            data["service_type"] = "Home Interior"

        # Resolve provider if missing
        if not data.get("provider"):
            provider_id = (
                data.get("provider_id")
                or data.get("providerId")
                or data.get("architect_id")
                or data.get("architectId")
                or data.get("contractor_id")
                or data.get("contractorId")
                or data.get("mover_id")
                or data.get("moverId")
                or data.get("packer_id")
                or data.get("packerId")
                or data.get("packers_id")
                or data.get("packersId")
                or data.get("hall_id")
                or data.get("hallId")
                or data.get("mandap_id")
                or data.get("mandapId")
                or data.get("venue_id")
                or data.get("venueId")
                or data.get("convention_hall_id")
                or data.get("conventionHallId")
                or data.get("banquet_hall_id")
                or data.get("banquetHallId")
                or data.get("party_hall_id")
                or data.get("partyHallId")
                or data.get("pirty_hall_id")
                or data.get("pirtyHallId")
                or data.get("open_lawn_id")
                or data.get("openLawnId")
                or data.get("lawn_id")
                or data.get("lawnId")
            )
            if provider_id:
                p = ServiceProviderProfile.objects.filter(id=provider_id).first()
                if p:
                    data["provider"] = p.id

            if not data.get("provider"):
                # Use ONLY dedicated provider/venue name fields to avoid confusing customer company/agent with provider
                p_name = (
                    data.get("provider_name")
                    or data.get("providerName")
                    or data.get("service_provider_name")
                    or data.get("serviceProviderName")
                    or data.get("vendor_name")
                    or data.get("vendorName")
                    or data.get("architect_name")
                    or data.get("architectName")
                    or data.get("contractor_name")
                    or data.get("contractorName")
                    or data.get("packer_name")
                    or data.get("packerName")
                    or data.get("packers_name")
                    or data.get("packersName")
                    or data.get("mover_name")
                    or data.get("moverName")
                    or data.get("hall_name")
                    or data.get("hallName")
                    or data.get("mandap_name")
                    or data.get("mandapName")
                    or data.get("convention_hall_name")
                    or data.get("conventionHallName")
                    or data.get("banquet_hall_name")
                    or data.get("banquetHallName")
                    or data.get("party_hall_name")
                    or data.get("partyHallName")
                    or data.get("pirty_hall_name")
                    or data.get("pirtyHallName")
                    or data.get("open_lawn_name")
                    or data.get("openLawnName")
                    or data.get("lawn_name")
                    or data.get("lawnName")
                    or data.get("venue_name")
                    or data.get("venueName")
                )
                if p_name:
                    from django.db.models import Q
                    p = ServiceProviderProfile.objects.filter(
                        Q(business_name__icontains=p_name) | Q(owner_name__icontains=p_name)
                    ).first()
                    if p:
                        data["provider"] = p.id

            if not data.get("provider"):
                st_lower = str(data.get("service_type", "")).lower()
                sub_lower = str(subtype).lower()
                if any(k in st_lower or k in sub_lower for k in ["mandap", "convention", "convension", "banquet", "party", "pirty", "hall", "venue", "lawn"]):
                    p = ServiceProviderProfile.objects.filter(category__in=["VENUE_HALL", "venue_rental"]).first()
                    if p:
                        data["provider"] = p.id
                elif "architect" in st_lower or "architect" in sub_lower:
                    p = ServiceProviderProfile.objects.filter(category="ARCHITECT").first()
                    if p:
                        data["provider"] = p.id
                elif sub_lower == "interior" or "interior" in st_lower:
                    p = ServiceProviderProfile.objects.filter(category="interior").first()
                    if p:
                        data["provider"] = p.id
                elif any(k in st_lower or k in sub_lower for k in ["packer", "mover", "shifting"]):
                    p = ServiceProviderProfile.objects.filter(category__in=["PACKERS_MOVERS", "packers_movers"]).first()
                    if p:
                        data["provider"] = p.id

        return super().to_internal_value(data)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        sl = attrs.get("service_listing")
        prov = attrs.get("provider")

        # Synchronize provider and service_listing to prevent data mismatch
        if sl:
            if not sl.is_live:
                status_display = getattr(sl, "status", "inactive")
                raise serializers.ValidationError({
                    "service_listing": f"This service listing is currently {status_display} and cannot accept new bookings or quote requests."
                })
            if not prov and sl.provider:
                attrs["provider"] = sl.provider
                prov = sl.provider
            elif prov and sl.provider and prov.id != sl.provider.id:
                attrs["provider"] = sl.provider
                prov = sl.provider

        # Enforce Self-Booking Guard: Service provider cannot book their own service/listing
        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user:
            is_self_provider = bool(prov and getattr(prov, "user_id", None) == user.id)
            is_self_listing = bool(sl and getattr(sl, "user_id", None) == user.id)
            if is_self_provider or is_self_listing:
                raise serializers.ValidationError({
                    "provider": "You cannot book your own service."
                })

        return attrs

    def create(self, validated_data):
        for key in [
            "name", "mobile", "phone", "email", "description", "desc", "address",
            "fullName", "full_name", "customerName",
            "mobileNumber", "mobile_number", "phoneNumber", "phone_number",
            "contactNumber", "contact_number", "customerMobile", "customerEmail",
            "mover_id", "moverId", "packer_id", "packerId", "packers_id", "packersId",
            "packer_name", "packerName", "packers_name", "packersName", "mover_name", "moverName",
            "company_name", "projectType", "project_type",
            "contractor_id", "contractorId", "contractor_name", "contractorName",
            "architect_id", "architectId", "architect_name", "architectName",
            "hall_id", "hallId", "mandap_id", "mandapId", "venue_id", "venueId",
            "convention_hall_id", "conventionHallId", "banquet_hall_id", "banquetHallId",
            "party_hall_id", "partyHallId", "pirty_hall_id", "pirtyHallId",
            "open_lawn_id", "openLawnId", "lawn_id", "lawnId",
            "hall_name", "hallName", "mandap_name", "mandapName", "venue_name", "venueName",
            "convention_hall_name", "conventionHallName", "banquet_hall_name", "banquetHallName",
            "party_hall_name", "partyHallName", "pirty_hall_name", "pirtyHallName",
            "open_lawn_name", "openLawnName", "lawn_name", "lawnName",
            "venue_type", "venueType", "hall_type", "hallType",
            "event_date", "eventDate", "booking_date", "bookingDate",
            "guests", "guestCount", "capacity", "terms", "terms_accepted", "termsAccepted",
            "date", "visitDate", "visit_date", "preferredDate",
            "timeSlot", "time_slot", "preferredTimeSlot", "projectDetails", "project_details",
            "serviceId", "service_id", "agent", "agent_name", "subtype",
        ]:
            validated_data.pop(key, None)
        return super().create(validated_data)


class ServiceBookingSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.business_name", read_only=True)
    provider_category = serializers.CharField(source="provider.category", read_only=True)
    provider_phone = serializers.CharField(source="provider.phone", read_only=True, default="")
    provider_email = serializers.CharField(source="provider.email", read_only=True, default="")
    customer_role = serializers.CharField(source="customer.role", read_only=True, default=None)
    customer_user_id = serializers.CharField(source="customer.user_id", read_only=True, default=None)
    shifting_time = serializers.CharField(source="preferred_time_slot", read_only=True)
    service_listing_title = serializers.CharField(source="service_listing.title", read_only=True)
    service_listing_id = serializers.IntegerField(source="service_listing.id", read_only=True)
    spaces_details = serializers.SerializerMethodField()
    space_names = serializers.SerializerMethodField()

    class Meta:
        model = ServiceBooking
        fields = "__all__"
        read_only_fields = ["id", "booking_id", "customer", "created_at", "updated_at"]

    def get_spaces_details(self, obj):
        spaces = list(obj.venue_spaces.all())
        if not spaces and obj.venue_space:
            spaces = [obj.venue_space]
        return [
            {
                "id": s.id,
                "name": s.name,
                "space_type": s.space_type,
                "area_sqft": s.area_sqft,
                "price": float(s.price),
                "time_slot": s.time_slot,
                "time_slots": s.time_slots,
                "turnaround_buffer_minutes": s.turnaround_buffer_minutes,
            }
            for s in spaces
        ]

    def get_space_names(self, obj):
        spaces = list(obj.venue_spaces.all())
        if not spaces and obj.venue_space:
            spaces = [obj.venue_space]
        return ", ".join(s.name for s in spaces)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        service_type_lower = str(instance.service_type or "").lower()
        provider_cat = (getattr(instance.provider, "category", "") or "").lower() if instance.provider else ""
        listing_type = (getattr(instance.service_listing, "provider_type", "") or "").lower() if instance.service_listing else ""

        is_venue = bool(
            instance.venue_space_id
            or (hasattr(instance, "venue_spaces") and instance.venue_spaces.exists())
            or provider_cat in ("venue_hall", "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn")
            or listing_type in ("venue_hall", "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn")
            or any(k in service_type_lower for k in ["mandap", "banquet", "convention", "party hall", "venue", "open lawn", "wedding hall", "marriage hall"])
        )
        if not is_venue:
            data["event_type"] = None
            data["catering_preference"] = None
            data["guest_count"] = None
            data["venue_space"] = None
            data["venue_spaces"] = []
            data["spaces_details"] = []
            data["space_names"] = ""
            data["visit_date"] = None
            data["visit_time_slot"] = ""
            data["event_end_date"] = None
            data["is_overnight"] = False

        if not data.get("customer_name") and instance.customer:
            data["customer_name"] = instance.customer.name
        if not data.get("customer_mobile") and instance.customer:
            data["customer_mobile"] = instance.customer.mobile_number
        if not data.get("customer_email") and instance.customer:
            data["customer_email"] = instance.customer.email

        # Explicit client aliases and direction flags to disambiguate provider view vs customer view
        data["client_name"] = data.get("customer_name")
        data["client_mobile"] = data.get("customer_mobile")
        data["client_email"] = data.get("customer_email")

        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user:
            is_incoming = bool(instance.provider and instance.provider.user_id == user.id)
            is_placed = bool(instance.customer_id == user.id)
            data["is_incoming_lead"] = is_incoming
            data["is_my_booking"] = is_placed
            data["booking_direction"] = "received" if is_incoming else "placed"

        return data


class ServiceBookingUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceBooking
        fields = ["status", "notes"]


class VenueVisitScheduleCreateSerializer(serializers.ModelSerializer):
    """
    Buyer schedules a free physical venue walkthrough / visit and requests a custom quote.
    Supports single or multiple spaces (halls/lawns), multi-day date ranges,
    overnight midnight-crossing shifts, and interval-based turnaround buffer checks.
    """
    listing_id = serializers.CharField(required=False, write_only=True)
    space_id = serializers.IntegerField(required=False, write_only=True, allow_null=True)
    space_ids = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    spaces = serializers.ListField(required=False, write_only=True)
    event_date = serializers.DateField(required=False, write_only=True)
    event_end_date = serializers.DateField(required=False, allow_null=True)
    shifting_time = serializers.CharField(required=False, allow_blank=True, write_only=True)
    message = serializers.CharField(required=False, allow_blank=True, default="")
    service_type = serializers.CharField(required=False, allow_blank=True, default="banquet")
    customer_name = serializers.CharField(required=False, allow_blank=True)
    customer_mobile = serializers.CharField(required=False, allow_blank=True)
    customer_email = serializers.EmailField(required=False, allow_blank=True)
    provider = serializers.PrimaryKeyRelatedField(required=False, allow_null=True, queryset=ServiceProviderProfile.objects.all())
    service_listing = serializers.PrimaryKeyRelatedField(required=False, allow_null=True, queryset=ProviderServiceListing.objects.all())
    venue_space = serializers.PrimaryKeyRelatedField(required=False, allow_null=True, queryset=VenueHallSpace.objects.all())

    class Meta:
        model = ServiceBooking
        fields = [
            "id",
            "booking_id",
            "listing_id",
            "space_id",
            "space_ids",
            "spaces",
            "provider",
            "service_listing",
            "venue_space",
            "venue_spaces",
            "service_type",
            "event_date",
            "event_or_move_date",
            "event_end_date",
            "is_overnight",
            "event_type",
            "guest_count",
            "shifting_time",
            "preferred_time_slot",
            "catering_preference",
            "queue_position",
            "is_waitlisted",
            "visit_date",
            "visit_time_slot",
            "customer_name",
            "customer_mobile",
            "customer_email",
            "message",
            "notes",
            "status",
        ]
        read_only_fields = ["id", "booking_id", "status", "queue_position", "is_waitlisted", "is_overnight"]

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)

        # Aliases
        if "listingId" in data and "listing_id" not in data:
            data["listing_id"] = data["listingId"]
        if "spaceId" in data and "space_id" not in data:
            data["space_id"] = data["spaceId"]
        if "spaceIds" in data and "space_ids" not in data:
            data["space_ids"] = data["spaceIds"]
        if "eventDate" in data and "event_date" not in data:
            data["event_date"] = data["eventDate"]
        if "eventEndDate" in data and "event_end_date" not in data:
            data["event_end_date"] = data["eventEndDate"]
        elif "endDate" in data and "event_end_date" not in data:
            data["event_end_date"] = data["endDate"]
        elif "end_date" in data and "event_end_date" not in data:
            data["event_end_date"] = data["end_date"]
        if "eventType" in data and "event_type" not in data:
            data["event_type"] = data["eventType"]
        if "guestCount" in data and "guest_count" not in data:
            data["guest_count"] = data["guestCount"]
        if "shiftingTime" in data and "shifting_time" not in data:
            data["shifting_time"] = data["shiftingTime"]
        elif "shiftTime" in data and "shifting_time" not in data:
            data["shifting_time"] = data["shiftTime"]
        if "visitDate" in data and "visit_date" not in data:
            data["visit_date"] = data["visitDate"]
        if "visitTimeSlot" in data and "visit_time_slot" not in data:
            data["visit_time_slot"] = data["visitTimeSlot"]
        if "cateringPreference" in data and "catering_preference" not in data:
            data["catering_preference"] = data["cateringPreference"]
        if "customerName" in data and "customer_name" not in data:
            data["customer_name"] = data["customerName"]
        elif "name" in data and "customer_name" not in data:
            data["customer_name"] = data["name"]
        elif "contact_person" in data and "customer_name" not in data:
            data["customer_name"] = data["contact_person"]
        elif "contact_person_name" in data and "customer_name" not in data:
            data["customer_name"] = data["contact_person_name"]
        elif "owner_name" in data and "customer_name" not in data:
            data["customer_name"] = data["owner_name"]
        elif "builder_name" in data and "customer_name" not in data:
            data["customer_name"] = data["builder_name"]
        elif "agent_name" in data and "customer_name" not in data:
            data["customer_name"] = data["agent_name"]

        if "customerMobile" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["customerMobile"]
        elif "mobile" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["mobile"]
        elif "phone" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["phone"]
        elif "contact_mobile" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["contact_mobile"]
        elif "builder_mobile" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["builder_mobile"]
        elif "agent_mobile" in data and "customer_mobile" not in data:
            data["customer_mobile"] = data["agent_mobile"]

        if "customerEmail" in data and "customer_email" not in data:
            data["customer_email"] = data["customerEmail"]
        elif "email" in data and "customer_email" not in data:
            data["customer_email"] = data["email"]
        elif "contact_email" in data and "customer_email" not in data:
            data["customer_email"] = data["contact_email"]
        elif "builder_email" in data and "customer_email" not in data:
            data["customer_email"] = data["builder_email"]
        elif "agent_email" in data and "customer_email" not in data:
            data["customer_email"] = data["agent_email"]

        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user:
            if not data.get("customer_name"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_name = getattr(user, "name", "")
                if bp and getattr(bp, "contact_person", ""):
                    u_name = bp.contact_person
                elif sp and getattr(sp, "owner_name", ""):
                    u_name = sp.owner_name
                data["customer_name"] = u_name or getattr(user, "username", "") or "Event Host"
            if not data.get("customer_mobile"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_mobile = getattr(user, "mobile_number", "")
                if bp and getattr(bp, "contact_mobile", ""):
                    u_mobile = bp.contact_mobile
                elif sp and getattr(sp, "phone", ""):
                    u_mobile = sp.phone
                data["customer_mobile"] = u_mobile or "9876500000"
            if not data.get("customer_email"):
                bp = getattr(user, "builder_profile", None)
                sp = getattr(user, "service_provider_profile", None)
                u_email = getattr(user, "email", "")
                if bp and getattr(bp, "contact_email", ""):
                    u_email = bp.contact_email
                elif sp and getattr(sp, "email", ""):
                    u_email = sp.email
                data["customer_email"] = u_email or ""
        else:
            if not data.get("customer_name"):
                data["customer_name"] = "Event Host"
            if not data.get("customer_mobile"):
                data["customer_mobile"] = "9876500000"

        # Date mapping
        if "event_date" in data and "event_or_move_date" not in data:
            data["event_or_move_date"] = data["event_date"]
        if "event_or_move_date" in data and "preferred_date" not in data:
            data["preferred_date"] = data["event_or_move_date"]

        # Shifting time normalization
        shift_raw = data.get("shifting_time") or data.get("preferred_time_slot") or "10am-1pm"
        data["preferred_time_slot"] = format_shift_time_short(shift_raw, default="10am-1pm")

        # Default message if missing
        if not data.get("message"):
            data["message"] = data.get("notes") or "Walkthrough appointment and custom quote request."

        # Pre-resolve listing and provider for field validation
        listing_val = data.get("listing_id") or data.get("listingId")
        if listing_val:
            from .models import ProviderServiceListing
            from django.db.models import Q
            q = Q(id=listing_val if str(listing_val).isdigit() else None) | Q(listing_id__iexact=str(listing_val))
            listing_obj = ProviderServiceListing.objects.filter(q).first()
            if listing_obj:
                data["service_listing"] = listing_obj.id
                if listing_obj.provider_id:
                    data["provider"] = listing_obj.provider_id
                elif listing_obj.user and hasattr(listing_obj.user, "service_provider_profile"):
                    data["provider"] = listing_obj.user.service_provider_profile.id
                if not data.get("service_type"):
                    data["service_type"] = listing_obj.provider_type or "banquet"

        # Multi-space resolution
        raw_spaces = data.get("space_ids") or data.get("spaces")
        parsed_space_ids = []
        if raw_spaces:
            if isinstance(raw_spaces, str):
                raw_spaces = parse_json_or_list(raw_spaces)
            if isinstance(raw_spaces, list):
                for item in raw_spaces:
                    if isinstance(item, dict) and "id" in item:
                        parsed_space_ids.append(int(item["id"]))
                    elif str(item).isdigit():
                        parsed_space_ids.append(int(item))

        space_val = data.get("space_id") or data.get("spaceId")
        if space_val and str(space_val).isdigit() and int(space_val) not in parsed_space_ids:
            parsed_space_ids.append(int(space_val))

        if parsed_space_ids:
            data["space_ids"] = parsed_space_ids
            if "venue_space" not in data:
                data["venue_space"] = parsed_space_ids[0]

        return super().to_internal_value(data)

    def validate(self, attrs):
        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None

        # Auto-fill customer info if logged in
        if user:
            if not attrs.get("customer_name"):
                attrs["customer_name"] = getattr(user, "name", "") or getattr(user, "username", "") or "Guest"
            if not attrs.get("customer_mobile"):
                attrs["customer_mobile"] = getattr(user, "mobile_number", "") or getattr(user, "phone", "") or ""
            if not attrs.get("customer_email"):
                attrs["customer_email"] = getattr(user, "email", "") or ""

        if not attrs.get("customer_name"):
            attrs["customer_name"] = "Event Host"
        if not attrs.get("customer_mobile"):
            attrs["customer_mobile"] = "9876500000"

        # Resolve listing
        listing = attrs.get("service_listing")
        listing_id = self.initial_data.get("listing_id") or self.initial_data.get("listingId")
        if not listing and listing_id:
            from .models import ProviderServiceListing
            from django.db.models import Q
            q = Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id__iexact=str(listing_id))
            listing = ProviderServiceListing.objects.filter(q).first()
            if not listing:
                raise serializers.ValidationError({"listing_id": "Venue listing not found."})
            attrs["service_listing"] = listing

        if listing:
            attrs["provider"] = listing.provider or getattr(listing.user, "service_provider_profile", None)
            attrs["service_type"] = listing.provider_type or "banquet"

        # Resolve single or multiple spaces
        selected_space_ids = self.initial_data.get("space_ids") or []
        if not selected_space_ids and attrs.get("venue_space"):
            selected_space_ids = [attrs["venue_space"].id]
        elif not selected_space_ids:
            sp_id = self.initial_data.get("space_id") or self.initial_data.get("spaceId")
            if sp_id and str(sp_id).isdigit():
                selected_space_ids = [int(sp_id)]

        spaces_objs = []
        if selected_space_ids:
            from .models import VenueHallSpace
            spaces_objs = list(VenueHallSpace.objects.filter(id__in=selected_space_ids))
            if len(spaces_objs) != len(selected_space_ids):
                raise serializers.ValidationError({"space_ids": "One or more selected halls/spaces could not be found."})
            if listing:
                for sp in spaces_objs:
                    if sp.listing_id != listing.id:
                        raise serializers.ValidationError({"space_ids": f"Space '{sp.name}' does not belong to this venue listing."})
            attrs["venue_space"] = spaces_objs[0]
            attrs["_resolved_spaces"] = spaces_objs
        elif attrs.get("venue_space"):
            spaces_objs = [attrs["venue_space"]]
            attrs["_resolved_spaces"] = spaces_objs

        # Multi-day event validation
        e_date = attrs.get("event_or_move_date")
        e_end_date = attrs.get("event_end_date")
        if e_end_date and e_date:
            if e_end_date < e_date:
                raise serializers.ValidationError({"event_end_date": "Event end date cannot be earlier than event start date."})

        # Overnight shift detection
        e_shift = attrs.get("preferred_time_slot")
        if e_date and e_shift:
            _, _, is_overnight = get_shift_datetimes(e_date, e_shift, end_date=e_end_date)
            attrs["is_overnight"] = is_overnight
        else:
            attrs["is_overnight"] = False

        # Interval-based Collision Check & Waitlist Priority Ranking
        if spaces_objs and e_date and e_shift:
            from .models import ServiceBooking
            from django.db.models import Q

            max_inquiries = 0
            for sp in spaces_objs:
                buffer_mins = getattr(sp, "turnaround_buffer_minutes", 30) or 30
                existing_bookings = list(
                    ServiceBooking.objects.filter(
                        Q(venue_space=sp) | Q(venue_spaces=sp)
                    ).exclude(status__in=["cancelled", "completed"]).distinct()
                )

                colliding_bookings = [
                    b for b in existing_bookings
                    if do_shifts_collide(
                        date1=b.event_or_move_date,
                        slot1=b.preferred_time_slot,
                        date2=e_date,
                        slot2=e_shift,
                        end_date1=b.event_end_date,
                        end_date2=e_end_date,
                        buffer_minutes=buffer_mins,
                    )
                ]

                already_confirmed = any(b.status == "confirmed" for b in colliding_bookings)
                if already_confirmed:
                    date_display = f"{e_date} to {e_end_date}" if e_end_date and e_end_date > e_date else str(e_date)
                    raise serializers.ValidationError({
                        "shifting_time": f"The {sp.name} is already confirmed and booked for {date_display} ({e_shift}). Please select another shift, date, or space."
                    })

                inq_count = len(colliding_bookings)
                if inq_count > max_inquiries:
                    max_inquiries = inq_count

            attrs["queue_position"] = max_inquiries + 1
            attrs["is_waitlisted"] = (max_inquiries > 0)
        else:
            attrs["queue_position"] = 1
            attrs["is_waitlisted"] = False

        # Format descriptive message if empty
        if not attrs.get("message"):
            v_date = attrs.get("visit_date") or "Soon"
            v_time = attrs.get("visit_time_slot") or "11:00 AM"
            e_date_display = f"{e_date} to {e_end_date}" if e_end_date and e_end_date > e_date else (str(e_date) if e_date else "TBD")
            e_shift_display = attrs.get("preferred_time_slot") or "10am-1pm"
            guests = attrs.get("guest_count") or 100
            names_display = ", ".join(s.name for s in spaces_objs) if spaces_objs else "Venue"
            wait_info = f" [Waitlist #{attrs['queue_position'] - 1}]" if attrs["is_waitlisted"] else ""
            attrs["message"] = (
                f"Walkthrough scheduled for {names_display} on {v_date} at {v_time}. "
                f"Event: {attrs.get('event_type', 'Wedding')} on {e_date_display} [{e_shift_display}, {guests} Guests]{wait_info}."
            )

        # Enforce Self-Booking Guard: Service provider cannot book their own venue/service
        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user:
            prov = attrs.get("provider")
            sl = attrs.get("service_listing") or listing
            is_self_provider = bool(prov and getattr(prov, "user_id", None) == user.id)
            is_self_listing = bool(sl and getattr(sl, "user_id", None) == user.id)
            if is_self_provider or is_self_listing:
                raise serializers.ValidationError({
                    "provider": "You cannot book your own service."
                })

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        user = request.user if request and hasattr(request, "user") and request.user.is_authenticated else None
        if user and not validated_data.get("customer"):
            validated_data["customer"] = user

        # Remove write_only non-model fields
        resolved_spaces = validated_data.pop("_resolved_spaces", None)
        validated_data.pop("listing_id", None)
        validated_data.pop("space_id", None)
        validated_data.pop("space_ids", None)
        validated_data.pop("spaces", None)
        validated_data.pop("event_date", None)
        validated_data.pop("shifting_time", None)

        booking = super().create(validated_data)
        if resolved_spaces:
            booking.venue_spaces.set(resolved_spaces)
        elif booking.venue_space:
            booking.venue_spaces.set([booking.venue_space])
        return booking


class VenueVisitBookingPassSerializer(serializers.ModelSerializer):
    """
    Returns the complete digital appointment pass for the buyer upon scheduling a visit.
    Includes venue address, direct manager phone, map link, hall specs, and appointment timing.
    """
    venue = serializers.SerializerMethodField()
    space = serializers.SerializerMethodField()
    queue = serializers.SerializerMethodField()
    appointment = serializers.SerializerMethodField()
    event = serializers.SerializerMethodField()
    customer = serializers.SerializerMethodField()
    map_link = serializers.SerializerMethodField()

    class Meta:
        model = ServiceBooking
        fields = [
            "id",
            "booking_id",
            "status",
            "queue",
            "venue",
            "space",
            "appointment",
            "event",
            "customer",
            "map_link",
            "created_at",
        ]

    def get_queue(self, obj):
        q_pos = getattr(obj, "queue_position", 1) or 1
        is_wait = bool(getattr(obj, "is_waitlisted", False) or q_pos > 1)
        ahead = max(0, q_pos - 1)
        if not is_wait:
            msg = "Primary inquiry (First in line for this date & shift)"
            badge = "First in Line"
        else:
            msg = f"Waitlist Position #{ahead} ({ahead} inquiry ahead of you for this shift)"
            badge = f"Waitlist #{ahead}"

        return {
            "queue_position": q_pos,
            "is_waitlisted": is_wait,
            "inquiries_ahead": ahead,
            "queue_badge": badge,
            "message": msg,
        }

    def get_venue(self, obj):
        listing = obj.service_listing
        provider = obj.provider
        if not listing and not provider:
            return {}
        title = listing.title if listing else (provider.business_name if provider else "")
        city = listing.city if listing else (provider.city if provider else "")
        address = listing.address if listing else (provider.address if provider else "")
        phone = listing.phone if listing else (provider.phone if provider else "")
        contact_person = listing.contact_person if listing else (provider.owner_name if provider else "")
        tier = getattr(listing, "venue_tier", "") if listing else ""
        cover_image = ""
        if listing:
            cover = listing.gallery_images.filter(is_cover=True).first() or listing.gallery_images.first()
            if cover and cover.image:
                cover_image = cover.image.url
            elif listing.business_image:
                cover_image = listing.business_image.url

        return {
            "id": listing.id if listing else None,
            "listing_id": listing.listing_id if listing else None,
            "title": title,
            "business_name": (listing.business_name if listing else "") or (provider.business_name if provider else ""),
            "venue_tier": tier,
            "city": city,
            "address": address,
            "manager_name": contact_person or "Venue Manager",
            "manager_phone": phone,
            "cover_image": cover_image,
        }

    def get_space(self, obj):
        sp = obj.venue_space
        spaces_list = list(obj.venue_spaces.all())
        if not spaces_list and sp:
            spaces_list = [sp]
        if not sp and spaces_list:
            sp = spaces_list[0]
        if not sp:
            return None
        return {
            "id": sp.id,
            "name": sp.name,
            "space_type": sp.space_type,
            "area_sqft": sp.area_sqft,
            "price": float(sp.price),
            "shifting_time": sp.shifting_time,
            "turnaround_buffer_minutes": sp.turnaround_buffer_minutes,
            "guest_capacity_min": sp.guest_capacity_min,
            "guest_capacity_max": sp.guest_capacity_max,
            "spaces_count": len(spaces_list),
            "space_names": ", ".join(s.name for s in spaces_list),
            "spaces": [
                {
                    "id": s.id,
                    "name": s.name,
                    "space_type": s.space_type,
                    "area_sqft": s.area_sqft,
                    "price": float(s.price),
                    "turnaround_buffer_minutes": s.turnaround_buffer_minutes,
                }
                for s in spaces_list
            ],
        }

    def get_appointment(self, obj):
        return {
            "visit_date": obj.visit_date,
            "visit_time_slot": obj.visit_time_slot or "11:00 AM",
            "status": obj.status,
            "notes": obj.notes or "",
        }

    def get_event(self, obj):
        q_pos = getattr(obj, "queue_position", 1) or 1
        is_wait = bool(getattr(obj, "is_waitlisted", False) or q_pos > 1)
        ahead = max(0, q_pos - 1)
        e_start = obj.event_or_move_date or obj.preferred_date
        e_end = obj.event_end_date or e_start
        is_multi = bool(e_end and e_start and e_end > e_start)
        days = (e_end - e_start).days + 1 if (is_multi and hasattr(e_end - e_start, "days")) else 1
        return {
            "event_date": e_start,
            "event_end_date": e_end,
            "is_multi_day": is_multi,
            "days_count": days,
            "is_overnight": bool(getattr(obj, "is_overnight", False)),
            "shifting_time": obj.preferred_time_slot or "10am-1pm",
            "event_type": obj.event_type or "",
            "guest_count": obj.guest_count,
            "catering_preference": obj.catering_preference or "",
            "queue_position": q_pos,
            "is_waitlisted": is_wait,
            "inquiries_ahead": ahead,
            "demand_status": "high_demand" if is_wait else "standard",
        }

    def get_customer(self, obj):
        name = obj.customer_name or (obj.customer.name if obj.customer else "")
        mobile = obj.customer_mobile or (obj.customer.mobile_number if obj.customer else "")
        email = obj.customer_email or (obj.customer.email if obj.customer else "")
        role = obj.customer.role if obj.customer else None
        user_id = obj.customer.user_id if obj.customer else None
        return {
            "name": name,
            "mobile": mobile,
            "email": email,
            "role": role,
            "user_id": user_id,
        }

    def get_map_link(self, obj):
        listing = obj.service_listing
        city = listing.city if listing else (obj.provider.city if obj.provider else "")
        address = listing.address if listing else (obj.provider.address if obj.provider else "")
        title = listing.title if listing else (obj.provider.business_name if obj.provider else "")
        query = "+".join(filter(None, [title, address, city]))
        return f"https://www.google.com/maps/search/?api=1&query={query}"


def resolve_provider_dynamic_categories(instance):
    """
    Dynamically resolve category information for a ServiceProviderProfile from its service listings.
    Never returns 'general'. If no listings exist, returns 'no listing yet'.
    """
    cat_map = dict(ServiceCategory.choices) if "ServiceCategory" in globals() else {}
    listings = []
    if hasattr(instance, "service_listings"):
        try:
            listings = [
                l for l in instance.service_listings.all()
                if getattr(l, "status", None) != ServiceListingStatus.REJECTED
            ]
            if not listings:
                listings = list(instance.service_listings.all())
        except Exception:
            listings = []

    unique_cats = []
    for l in listings:
        pt = getattr(l, "provider_type", "")
        if pt and str(pt).strip().lower() != "general" and pt not in unique_cats:
            unique_cats.append(pt)

    if not unique_cats and instance.category and str(instance.category).strip().lower() != "general":
        unique_cats.append(instance.category)

    if unique_cats:
        cat_val = unique_cats[0] if len(unique_cats) == 1 else ", ".join(unique_cats)
        cat_disp = (
            cat_map.get(unique_cats[0], unique_cats[0].replace("_", " ").title())
            if len(unique_cats) == 1
            else ", ".join([cat_map.get(c, c.replace("_", " ").title()) for c in unique_cats])
        )
        cats = unique_cats
        cats_disp = [cat_map.get(c, c.replace("_", " ").title()) for c in unique_cats]
    else:
        cat_val = "no listing yet"
        cat_disp = "No listings yet"
        cats = []
        cats_disp = []

    return {
        "category": cat_val,
        "category_display": cat_disp,
        "categories": cats,
        "categories_display": cats_disp,
        "total_listings": len(listings),
        "unique_cats": unique_cats,
    }


class AdminServiceProviderListSerializer(serializers.ModelSerializer):
    """Admin table summary serializer with dual camelCase & snake_case support."""
    user_id = serializers.CharField(source="user.user_id", read_only=True)

    class Meta:
        model = ServiceProviderProfile
        fields = [
            "id", "user_id", "business_name",
            "category", "owner_name",
            "phone", "email", "city", "state", "experience_years",
            "rating", "reviews_count", "is_verified",
            "is_active", "created_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        exp = instance.experience_years if instance.experience_years is not None else 1
        data["experience_years"] = exp
        data["experienceYears"] = exp
        data["years_of_experience"] = exp
        data["yearsOfExperience"] = exp
        data["year_of_experience"] = exp
        data["yearOfExperience"] = exp
        data["years_experience"] = exp
        data["yearsExperience"] = exp
        data["experience"] = exp
        # Add formatted display ID
        display_id = f"SP-{instance.id:04d}"
        data["display_id"] = display_id
        data["displayId"] = display_id
        
        # Attach KYC status and venue summary if exists
        kyc = getattr(instance, "kyc_details", None)
        data["kyc_status"] = kyc.kyc_status if kyc else "pending"
        data["kycStatus"] = data["kyc_status"]

        # Dynamically resolve category from service listings (never "general", fallback to "no listing yet")
        cat_info = resolve_provider_dynamic_categories(instance)
        data["category"] = cat_info["category"]
        data["category_display"] = cat_info["category_display"]
        data["categoryDisplay"] = cat_info["category_display"]
        data["categories"] = cat_info["categories"]
        data["categories_display"] = cat_info["categories_display"]
        data["categoriesDisplay"] = cat_info["categories_display"]
        data["total_listings"] = cat_info["total_listings"]
        data["totalListings"] = cat_info["total_listings"]

        unique_cats = cat_info["unique_cats"]
        is_venue = ("venue_rental" in unique_cats) or (instance.category == "venue_rental")
        if is_venue and hasattr(instance, "hall_details"):
            hall = instance.hall_details
            if hall:
                data["venue_type"] = hall.venue_type or hall.hall_type
                data["venueType"] = data["venue_type"]
                data["hall_capacity"] = hall.hall_capacity or hall.guest_capacity_max
                data["hallCapacity"] = data["hall_capacity"]
                data["price_per_day"] = float(hall.price_per_day) if hall.price_per_day is not None else 0.0
                data["pricePerDay"] = data["price_per_day"]

        data["verification_status"] = getattr(instance, "verification_status", "pending")
        data["verificationStatus"] = data["verification_status"]
        data["admin_remarks"] = getattr(instance, "admin_remarks", "") or ""
        data["adminRemarks"] = data["admin_remarks"]
        data["rejection_reason"] = getattr(instance, "rejection_reason", "") or ""
        data["rejectionReason"] = data["rejection_reason"]
        v_at = getattr(instance, "verified_at", None)
        data["verified_at"] = v_at.isoformat() if v_at else None
        data["verifiedAt"] = data["verified_at"]

        # Total bookings count
        data["total_bookings"] = instance.bookings.count()
        data["totalBookings"] = data["total_bookings"]
        return data


class AdminServiceProviderSerializer(serializers.Serializer):
    """
    Comprehensive Admin & Onboarding Serializer supporting all 6 provider types
    with dual camelCase and snake_case contract parity.
    """
    # Identification / Association
    id = serializers.IntegerField(read_only=True)
    user_id = serializers.CharField(read_only=True)
    userId = serializers.CharField(read_only=True)
    userEmail = serializers.EmailField(required=False, allow_blank=True)
    user_email = serializers.EmailField(required=False, allow_blank=True)

    # Provider Type & Core Info
    providerType = serializers.CharField(required=False, allow_blank=True)
    category = serializers.CharField(required=False, allow_blank=True)
    officeName = serializers.CharField(required=False, allow_blank=True)
    business_name = serializers.CharField(required=False, allow_blank=True)
    ownerName = serializers.CharField(required=False, allow_blank=True)
    owner_name = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    
    # Address
    address = serializers.CharField(required=False, allow_blank=True)
    city = serializers.CharField(max_length=100)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=10, required=False, allow_blank=True)

    # Experience & Scope
    yearsExperience = serializers.IntegerField(required=False, default=1)
    experience_years = serializers.IntegerField(required=False, default=1)
    experienceYears = serializers.IntegerField(required=False)
    years_of_experience = serializers.IntegerField(required=False)
    yearsOfExperience = serializers.IntegerField(required=False)
    year_of_experience = serializers.IntegerField(required=False)
    yearOfExperience = serializers.IntegerField(required=False)
    years_experience = serializers.IntegerField(required=False)
    experience = serializers.IntegerField(required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    about = serializers.CharField(required=False, allow_blank=True)
    services = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    services_offered = serializers.ListField(child=serializers.CharField(), required=False, default=list)

    # KYC & Legal
    panNumber = serializers.CharField(required=False, allow_blank=True)
    pan_number = serializers.CharField(required=False, allow_blank=True)
    aadharNumber = serializers.CharField(required=False, allow_blank=True)
    aadhar_number = serializers.CharField(required=False, allow_blank=True)
    tradeLicense = serializers.CharField(required=False, allow_blank=True)
    trade_license = serializers.CharField(required=False, allow_blank=True)
    fssaiLicense = serializers.CharField(required=False, allow_blank=True)
    fssai_license = serializers.CharField(required=False, allow_blank=True)
    pollutionControl = serializers.CharField(required=False, allow_blank=True)
    pollution_control = serializers.CharField(required=False, allow_blank=True)
    liquorLicense = serializers.CharField(required=False, allow_blank=True)
    liquor_license = serializers.CharField(required=False, allow_blank=True)
    gst_number = serializers.CharField(required=False, allow_blank=True)
    certificate_number = serializers.CharField(required=False, allow_blank=True)

    # Venue Details (Active for venue_rental)
    venueType = serializers.CharField(required=False, allow_blank=True)
    venue_type = serializers.CharField(required=False, allow_blank=True)
    hallCapacity = serializers.IntegerField(required=False, default=500)
    hall_capacity = serializers.IntegerField(required=False, default=500)
    hallSize = serializers.IntegerField(required=False, default=2500)
    hall_size = serializers.IntegerField(required=False, default=2500)

    # Venue Amenities (Checkboxes)
    parkingAvailable = serializers.BooleanField(required=False, default=False)
    parking_available = serializers.BooleanField(required=False, default=False)
    acAvailable = serializers.BooleanField(required=False, default=False)
    ac_available = serializers.BooleanField(required=False, default=False)
    cateringAvailable = serializers.BooleanField(required=False, default=False)
    catering_available = serializers.BooleanField(required=False, default=False)
    decorationAvailable = serializers.BooleanField(required=False, default=False)
    decoration_available = serializers.BooleanField(required=False, default=False)
    soundSystem = serializers.BooleanField(required=False, default=False)
    sound_system = serializers.BooleanField(required=False, default=False)
    projectorAvailable = serializers.BooleanField(required=False, default=False)
    projector_available = serializers.BooleanField(required=False, default=False)
    stageAvailable = serializers.BooleanField(required=False, default=False)
    stage_available = serializers.BooleanField(required=False, default=False)
    changingRooms = serializers.BooleanField(required=False, default=False)
    changing_rooms = serializers.BooleanField(required=False, default=False)
    hasKitchen = serializers.BooleanField(required=False, default=False)
    has_kitchen = serializers.BooleanField(required=False, default=False)

    # Pricing & Policies
    pricePerDay = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    price_per_day = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    pricePerHour = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    price_per_hour = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    advancePayment = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    advance_payment = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0.00)
    cancellationPolicy = serializers.CharField(required=False, allow_blank=True)
    cancellation_policy = serializers.CharField(required=False, allow_blank=True)
    price_per_plate_veg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    pricePerPlateVeg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    price_per_plate_non_veg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    pricePerPlateNonVeg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    veg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    vegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    non_veg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    nonVegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    nonveg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    nonvegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)

    # Status & Flags
    isVerified = serializers.BooleanField(required=False, default=False)
    is_verified = serializers.BooleanField(required=False, default=False)
    isActive = serializers.BooleanField(required=False, default=True)
    is_active = serializers.BooleanField(required=False, default=True)
    kycStatus = serializers.CharField(required=False, default="pending")
    kyc_status = serializers.CharField(required=False, default="pending")

    # Business Hours & Working Schedule
    businessStartTime = serializers.CharField(required=False, allow_blank=True)
    business_start_time = serializers.CharField(required=False, allow_blank=True)
    businessEndTime = serializers.CharField(required=False, allow_blank=True)
    business_end_time = serializers.CharField(required=False, allow_blank=True)
    workingHours = serializers.CharField(required=False, allow_blank=True)
    working_hours = serializers.CharField(required=False, allow_blank=True)

    def _normalize_data(self, data):
        """Map dual camelCase and snake_case fields into a unified canonical dictionary."""
        provider_type = (
            data.get("providerType") or data.get("category") or data.get("provider_type") or "interior"
        ).lower()

        business_name = (
            data.get("officeName") or data.get("business_name") or data.get("office_name") or "Service Provider"
        )
        owner_name = data.get("ownerName") or data.get("owner_name") or business_name
        email = data.get("userEmail") or data.get("user_email") or data.get("email") or ""
        phone = data.get("phone", "")
        city = data.get("city", "")
        state = data.get("state", "")
        address = data.get("address", "")
        pincode = data.get("pincode", "")
        exp_val = (
            data.get("experience_years")
            or data.get("experienceYears")
            or data.get("years_of_experience")
            or data.get("yearsOfExperience")
            or data.get("year_of_experience")
            or data.get("yearOfExperience")
            or data.get("yearsExperience")
            or data.get("years_experience")
            or data.get("experience")
        )
        try:
            exp = max(0, int(exp_val)) if exp_val is not None else 1
        except (ValueError, TypeError):
            exp = 1
        about = data.get("description") or data.get("about") or ""
        services = data.get("services") or data.get("services_offered") or []

        # KYC fields
        pan = data.get("panNumber") or data.get("pan_number") or ""
        aadhar = data.get("aadharNumber") or data.get("aadhar_number") or ""
        trade_lic = data.get("tradeLicense") or data.get("trade_license") or ""
        fssai_lic = data.get("fssaiLicense") or data.get("fssai_license") or ""
        poll_lic = data.get("pollutionControl") or data.get("pollution_control") or ""
        liq_lic = data.get("liquorLicense") or data.get("liquor_license") or data.get("liquor_license_number") or ""

        # Venue fields
        venue_type = data.get("venueType") or data.get("venue_type") or "banquet_hall"
        hall_cap = data.get("hallCapacity") if "hallCapacity" in data else data.get("hall_capacity", 500)
        hall_sz = data.get("hallSize") if "hallSize" in data else data.get("hall_size", 2500)
        price_day = data.get("pricePerDay") if "pricePerDay" in data else data.get("price_per_day", 0.00)
        price_hr = data.get("pricePerHour") if "pricePerHour" in data else data.get("price_per_hour", 0.00)
        adv_pay = data.get("advancePayment") if "advancePayment" in data else data.get("advance_payment", 0.00)
        cancel_pol = data.get("cancellationPolicy") or data.get("cancellation_policy") or ""
        veg_plate = (
            data.get("price_per_plate_veg") or data.get("pricePerPlateVeg")
            or data.get("veg_price_per_plate") or data.get("vegPricePerPlate")
        )
        nonveg_plate = (
            data.get("price_per_plate_non_veg") or data.get("pricePerPlateNonVeg")
            or data.get("non_veg_price_per_plate") or data.get("nonVegPricePerPlate")
            or data.get("nonveg_price_per_plate") or data.get("nonvegPricePerPlate")
        )
        try:
            veg_plate = Decimal(str(veg_plate)) if veg_plate is not None and str(veg_plate).strip() != "" else None
        except Exception:
            veg_plate = None
        try:
            nonveg_plate = Decimal(str(nonveg_plate)) if nonveg_plate is not None and str(nonveg_plate).strip() != "" else None
        except Exception:
            nonveg_plate = None

        # Amenity booleans
        amenities = {
            "parking_available": bool(data.get("parkingAvailable", data.get("parking_available", False))),
            "ac_available": bool(data.get("acAvailable", data.get("ac_available", False))),
            "catering_available": bool(data.get("cateringAvailable", data.get("catering_available", False))),
            "decoration_available": bool(data.get("decorationAvailable", data.get("decoration_available", False))),
            "sound_system": bool(data.get("soundSystem", data.get("sound_system", False))),
            "projector_available": bool(data.get("projectorAvailable", data.get("projector_available", False))),
            "stage_available": bool(data.get("stageAvailable", data.get("stage_available", False))),
            "changing_rooms": bool(data.get("changingRooms", data.get("changing_rooms", False))),
            "has_kitchen": bool(data.get("hasKitchen", data.get("has_kitchen", False))),
        }

        # Status
        is_ver = bool(data.get("isVerified", data.get("is_verified", False)))
        is_act = bool(data.get("isActive", data.get("is_active", True)))
        kyc_st = data.get("kycStatus") or data.get("kyc_status") or "pending"

        # Business hours
        st_val = data.get("businessStartTime") or data.get("business_start_time") or data.get("startTime") or data.get("start_time")
        et_val = data.get("businessEndTime") or data.get("business_end_time") or data.get("endTime") or data.get("end_time")
        business_start = parse_time_value(st_val, is_end=False, default_hour=9) if st_val is not None and st_val != "" else None
        business_end = parse_time_value(et_val, is_end=True, default_hour=17) if et_val is not None and et_val != "" else None

        working_hours = data.get("workingHours") or data.get("working_hours") or ""

        if (business_start or business_end) and not working_hours:
            s_t = business_start or parse_time_value("09:00", is_end=False)
            e_t = business_end or parse_time_value("17:00", is_end=True)
            working_hours = format_working_hours(s_t, e_t)

        return {
            "category": provider_type,
            "business_name": business_name,
            "owner_name": owner_name,
            "phone": phone,
            "email": email,
            "city": city,
            "state": state,
            "address": address,
            "pincode": pincode,
            "experience_years": exp,
            "about": about,
            "services_offered": services,
            "pan_number": pan,
            "aadhar_number": aadhar,
            "trade_license": trade_lic,
            "fssai_license": fssai_lic,
            "pollution_control": poll_lic,
            "liquor_license": liq_lic,
            "venue_type": venue_type,
            "hall_capacity": hall_cap,
            "hall_size": hall_sz,
            "price_per_day": price_day,
            "price_per_hour": price_hr,
            "advance_payment": adv_pay,
            "cancellation_policy": cancel_pol,
            "price_per_plate_veg": veg_plate,
            "price_per_plate_non_veg": nonveg_plate,
            "amenities": amenities,
            "is_verified": is_ver,
            "is_active": is_act,
            "kyc_status": kyc_st,
            "business_start_time": business_start,
            "business_end_time": business_end,
            "working_hours": working_hours,
        }

    def create(self, validated_data):
        from django.contrib.auth import get_user_model
        from LoginAccess.models import UserRoles
        from django.db import transaction

        User = get_user_model()
        norm = self._normalize_data(validated_data)

        with transaction.atomic():
            # Find or create linked service provider user
            email = norm["email"]
            phone = norm["phone"]
            user = None

            if email:
                user = User.objects.filter(email__iexact=email).first()
            if not user and phone:
                user = User.objects.filter(mobile_number=phone).first()

            if not user:
                user = User.objects.create_user(
                    name=norm["owner_name"] or norm["business_name"],
                    email=email or f"sp_{phone or 'auto'}@citynest.com",
                    mobile_number=phone or None,
                    role=UserRoles.SERVICE_PROVIDER,
                )
            elif user.role != UserRoles.SERVICE_PROVIDER and user.role != UserRoles.ADMIN:
                user.role = UserRoles.SERVICE_PROVIDER
                user.save(update_fields=["role"])

            # Create or update profile
            profile, _ = ServiceProviderProfile.objects.update_or_create(
                user=user,
                defaults={
                    "category": norm["category"],
                    "business_name": norm["business_name"],
                    "owner_name": norm["owner_name"],
                    "phone": norm["phone"],
                    "email": norm["email"],
                    "city": norm["city"],
                    "state": norm["state"],
                    "address": norm["address"],
                    "pincode": norm["pincode"],
                    "experience_years": norm["experience_years"],
                    "about": norm["about"],
                    "services_offered": norm["services_offered"],
                    "is_verified": norm["is_verified"],
                    "is_active": norm["is_active"],
                    "business_start_time": norm["business_start_time"] or parse_time_value("09:00", is_end=False),
                    "business_end_time": norm["business_end_time"] or parse_time_value("17:00", is_end=True),
                    "working_hours": norm["working_hours"] or "09:00 AM - 05:00 PM",
                },
            )

            # Create or update KYC details
            ServiceProviderKYC.objects.update_or_create(
                provider=profile,
                defaults={
                    "pan_number": norm["pan_number"],
                    "aadhar_number": norm["aadhar_number"],
                    "trade_license": norm["trade_license"],
                    "fssai_license": norm["fssai_license"],
                    "pollution_control": norm["pollution_control"],
                    "liquor_license": norm["liquor_license"],
                    "certificate_number": norm["trade_license"],
                    "liquor_license_number": norm["liquor_license"],
                    "kyc_status": norm["kyc_status"],
                },
            )

            # If venue_rental, create or update VenueHallDetail
            if norm["category"] == "venue_rental":
                amenities_data = norm["amenities"]
                amenity_list = [k.replace("_", " ").title() for k, v in amenities_data.items() if v]

                VenueHallDetail.objects.update_or_create(
                    provider=profile,
                    defaults={
                        "venue_type": norm["venue_type"],
                        "hall_type": norm["venue_type"].replace("_", " ").title(),
                        "hall_capacity": norm["hall_capacity"],
                        "hall_size": norm["hall_size"],
                        "guest_capacity_max": norm["hall_capacity"],
                        "hall_size_sqft": norm["hall_size"],
                        "price_per_day": norm["price_per_day"],
                        "price_per_hour": norm["price_per_hour"],
                        "advance_payment": norm["advance_payment"],
                        "cancellation_policy": norm["cancellation_policy"],
                        "price_per_plate_veg": norm["price_per_plate_veg"] if norm["price_per_plate_veg"] is not None else 550.00,
                        "price_per_plate_non_veg": norm["price_per_plate_non_veg"] if norm["price_per_plate_non_veg"] is not None else 750.00,
                        "amenities": amenity_list,
                        **amenities_data,
                    },
                )

        return profile

    def update(self, instance, validated_data):
        from django.db import transaction

        norm = self._normalize_data(validated_data)

        with transaction.atomic():
            instance.category = norm["category"]
            instance.business_name = norm["business_name"]
            instance.owner_name = norm["owner_name"]
            instance.phone = norm["phone"]
            instance.email = norm["email"]
            instance.city = norm["city"]
            instance.state = norm["state"]
            instance.address = norm["address"]
            instance.pincode = norm["pincode"]
            instance.experience_years = norm["experience_years"]
            instance.about = norm["about"]
            instance.services_offered = norm["services_offered"]
            instance.is_verified = norm["is_verified"]
            instance.is_active = norm["is_active"]
            if norm["business_start_time"]:
                instance.business_start_time = norm["business_start_time"]
            if norm["business_end_time"]:
                instance.business_end_time = norm["business_end_time"]
            if norm["working_hours"]:
                instance.working_hours = norm["working_hours"]
            instance.save()

            kyc, _ = ServiceProviderKYC.objects.get_or_create(provider=instance)
            kyc.pan_number = norm["pan_number"]
            kyc.aadhar_number = norm["aadhar_number"]
            kyc.trade_license = norm["trade_license"]
            kyc.fssai_license = norm["fssai_license"]
            kyc.pollution_control = norm["pollution_control"]
            kyc.liquor_license = norm["liquor_license"]
            kyc.certificate_number = norm["trade_license"]
            kyc.liquor_license_number = norm["liquor_license"]
            kyc.kyc_status = norm["kyc_status"]
            kyc.save()

            if norm["category"] == "venue_rental":
                amenities_data = norm["amenities"]
                amenity_list = [k.replace("_", " ").title() for k, v in amenities_data.items() if v]

                hall, _ = VenueHallDetail.objects.get_or_create(provider=instance)
                hall.venue_type = norm["venue_type"]
                hall.hall_type = norm["venue_type"].replace("_", " ").title()
                hall.hall_capacity = norm["hall_capacity"]
                hall.hall_size = norm["hall_size"]
                hall.guest_capacity_max = norm["hall_capacity"]
                hall.hall_size_sqft = norm["hall_size"]
                hall.price_per_day = norm["price_per_day"]
                hall.price_per_hour = norm["price_per_hour"]
                hall.advance_payment = norm["advance_payment"]
                hall.cancellation_policy = norm["cancellation_policy"]
                if norm["price_per_plate_veg"] is not None:
                    hall.price_per_plate_veg = norm["price_per_plate_veg"]
                if norm["price_per_plate_non_veg"] is not None:
                    hall.price_per_plate_non_veg = norm["price_per_plate_non_veg"]
                hall.amenities = amenity_list
                for k, v in amenities_data.items():
                    setattr(hall, k, v)
                hall.save()

        return instance

    def _file_url(self, file_field):
        if file_field:
            try:
                request = self.context.get("request")
                if request:
                    return request.build_absolute_uri(file_field.url)
                return file_field.url
            except Exception:
                return str(file_field)
        return ""

    def to_representation(self, instance):
        """Format full detailed representation providing both camelCase and snake_case keys."""
        kyc = getattr(instance, "kyc_details", None)
        hall = getattr(instance, "hall_details", None)
        media = instance.media_files.all()

        media_urls = []
        for m in media:
            if m.image:
                try:
                    media_urls.append(m.image.url)
                except Exception:
                    media_urls.append(str(m.image))

        user = instance.user
        pan_num = (kyc.pan_number if kyc and kyc.pan_number else (user.pan_number if user else "")) or ""
        aadhar_num = (kyc.aadhar_number if kyc and kyc.aadhar_number else (user.aadhar_number if user else "")) or ""
        pan_card_url = self._file_url(user.pan_card if user else None)
        aadhar_card_url = self._file_url(user.aadhar_card if user else None)

        badges = {}
        if user:
            from LoginAccess.digio_service import build_user_verification_badges
            badges = build_user_verification_badges(user)

        cat_info = resolve_provider_dynamic_categories(instance)

        data = {
            # Identity
            "id": instance.id,
            "display_id": f"SP-{instance.id:04d}",
            "displayId": f"SP-{instance.id:04d}",
            "user_id": instance.user.user_id if instance.user else "",
            "userId": instance.user.user_id if instance.user else "",
            "user_email": instance.email or (instance.user.email if instance.user else ""),
            "verification_badges": badges,
            "is_aadhaar_verified": badges.get("aadhaar", {}).get("is_verified", False),
            "is_pan_verified": badges.get("pan", {}).get("is_verified", False),
            "is_gst_verified": badges.get("gstin", {}).get("is_verified", False),
            "masked_aadhar": badges.get("aadhaar", {}).get("masked_number", ""),
            "verification_mode": badges.get("verification_mode", "AUTOMATED_REGISTRY"),
            
            # Profile Information
            "business_name": instance.business_name,
            "owner_name": instance.owner_name,
            "phone": instance.phone,
            "email": instance.email,
            "address": instance.address,
            "city": instance.city,
            "state": instance.state,
            "pincode": instance.pincode,
            "experience_years": instance.experience_years if instance.experience_years is not None else 1,
            "experienceYears": instance.experience_years if instance.experience_years is not None else 1,
            "years_of_experience": instance.experience_years if instance.experience_years is not None else 1,
            "yearsOfExperience": instance.experience_years if instance.experience_years is not None else 1,
            "year_of_experience": instance.experience_years if instance.experience_years is not None else 1,
            "yearOfExperience": instance.experience_years if instance.experience_years is not None else 1,
            "years_experience": instance.experience_years if instance.experience_years is not None else 1,
            "yearsExperience": instance.experience_years if instance.experience_years is not None else 1,
            "experience": instance.experience_years if instance.experience_years is not None else 1,
            "about": instance.about,
            "category": cat_info["category"],
            "category_display": cat_info["category_display"],
            "categoryDisplay": cat_info["category_display"],
            "categories": cat_info["categories"],
            "categories_display": cat_info["categories_display"],
            "categoriesDisplay": cat_info["categories_display"],
            "total_listings": cat_info["total_listings"],
            "totalListings": cat_info["total_listings"],
            "services_offered": instance.services_offered,

            # Business Hours & Dynamic Slots
            "business_start_time": instance.business_start_time.strftime("%H:%M") if instance.business_start_time else "09:00",
            "business_end_time": instance.business_end_time.strftime("%H:%M") if instance.business_end_time else "17:00",
            "working_hours": instance.working_hours or "09:00 AM - 05:00 PM",
            "time_slots_short": generate_time_slots(instance.business_start_time, instance.business_end_time)["time_slots_short"],
            "time_slots": generate_time_slots(instance.business_start_time, instance.business_end_time)["time_slots"],
            "available_time_slots": generate_time_slots(instance.business_start_time, instance.business_end_time, provider_id=instance.id)["available_time_slots"],

            # KYC Information
            "pan_number": pan_num,
            "aadhar_number": aadhar_num,
            "pan_card": pan_card_url,
            "aadhar_card": aadhar_card_url,
            "trade_license": kyc.trade_license if kyc else "",
            "fssai_license": kyc.fssai_license if kyc else "",
            "pollution_control": kyc.pollution_control if kyc else "",
            "liquor_license": kyc.liquor_license if kyc else "",
            "kyc_status": kyc.kyc_status if kyc else "pending",

            # Venue Details
            "venue_type": hall.venue_type if hall else "",
            "hall_capacity": hall.hall_capacity if hall else 0,
            "hall_size": hall.hall_size if hall else 0,
            "price_per_day": float(hall.price_per_day) if hall else 0.0,
            "price_per_hour": float(hall.price_per_hour or 0.0) if hall else 0.0,
            "advance_payment": float(hall.advance_payment or 0.0) if hall else 0.0,
            "cancellation_policy": hall.cancellation_policy if hall else "",
            "price_per_plate_veg": float(hall.price_per_plate_veg) if (hall and hall.price_per_plate_veg is not None) else None,
            "pricePerPlateVeg": float(hall.price_per_plate_veg) if (hall and hall.price_per_plate_veg is not None) else None,
            "price_per_plate_non_veg": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,
            "pricePerPlateNonVeg": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,
            "veg_price_per_plate": float(hall.price_per_plate_veg) if (hall and hall.price_per_plate_veg is not None) else None,
            "vegPricePerPlate": float(hall.price_per_plate_veg) if (hall and hall.price_per_plate_veg is not None) else None,
            "non_veg_price_per_plate": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,
            "nonVegPricePerPlate": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,
            "nonveg_price_per_plate": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,
            "nonvegPricePerPlate": float(hall.price_per_plate_non_veg) if (hall and hall.price_per_plate_non_veg is not None) else None,

            # Amenity Checkboxes
            "parking_available": hall.parking_available if hall else False,
            "ac_available": hall.ac_available if hall else False,
            "catering_available": hall.catering_available if hall else False,
            "decoration_available": hall.decoration_available if hall else False,
            "sound_system": hall.sound_system if hall else False,
            "projector_available": hall.projector_available if hall else False,
            "stage_available": hall.stage_available if hall else False,
            "changing_rooms": hall.changing_rooms if hall else False,
            "has_kitchen": hall.has_kitchen if hall else False,

            # Media & Images
            "images": media_urls,
            "media_files": ProviderMediaSerializer(media, many=True).data,

            # Status Flags & Metrics
            "is_verified": instance.is_verified,
            "verification_status": getattr(instance, "verification_status", "pending"),
            "verificationStatus": getattr(instance, "verification_status", "pending"),
            "admin_remarks": getattr(instance, "admin_remarks", "") or "",
            "adminRemarks": getattr(instance, "admin_remarks", "") or "",
            "rejection_reason": getattr(instance, "rejection_reason", "") or "",
            "rejectionReason": getattr(instance, "rejection_reason", "") or "",
            "verified_at": instance.verified_at.isoformat() if getattr(instance, "verified_at", None) else None,
            "verifiedAt": instance.verified_at.isoformat() if getattr(instance, "verified_at", None) else None,
            "is_active": instance.is_active,
            "rating": float(instance.rating),
            "reviews_count": instance.reviews_count,
            "created_at": instance.created_at.isoformat() if instance.created_at else None,
            "updated_at": instance.updated_at.isoformat() if instance.updated_at else None,
        }
        return data





class ProviderServiceListingMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderServiceListingMedia
        fields = ["id", "image", "caption", "is_cover", "created_at"]


class ProviderServiceListingEditRequestSerializer(serializers.ModelSerializer):
    listing_id = serializers.CharField(source="listing.listing_id", read_only=True)
    listing_title = serializers.CharField(source="listing.title", read_only=True)
    provider_id = serializers.IntegerField(source="provider.id", read_only=True)
    provider_business_name = serializers.CharField(source="provider.business_name", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    change_id = serializers.SerializerMethodField()
    reviewed_by_name = serializers.SerializerMethodField()
    differences = serializers.SerializerMethodField()
    staged_gallery_images = serializers.SerializerMethodField()
    has_conflict = serializers.SerializerMethodField()
    hasConflict = serializers.SerializerMethodField()
    conflict_warning = serializers.SerializerMethodField()
    conflictWarning = serializers.SerializerMethodField()
    revisionNotes = serializers.CharField(source="revision_notes", read_only=True)

    class Meta:
        model = ProviderServiceListingEditRequest
        fields = [
            "id",
            "change_id",
            "listing",
            "listing_id",
            "listing_title",
            "provider",
            "provider_id",
            "provider_business_name",
            "user",
            "requested_changes",
            "proposed_business_image",
            "staged_gallery_images",
            "provider_notes",
            "status",
            "status_display",
            "admin_remarks",
            "revision_notes",
            "revisionNotes",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
            "differences",
            "has_conflict",
            "hasConflict",
            "conflict_warning",
            "conflictWarning",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "listing", "provider", "user", "status", "admin_remarks",
            "revision_notes", "reviewed_by", "reviewed_at", "created_at", "updated_at",
        ]

    def get_change_id(self, obj):
        return f"SRV-CHG-{obj.id:05d}" if obj.id else ""

    def get_reviewed_by_name(self, obj):
        if obj.reviewed_by:
            return getattr(obj.reviewed_by, "full_name", "") or getattr(obj.reviewed_by, "name", "") or getattr(obj.reviewed_by, "phone", "") or str(obj.reviewed_by)
        return None

    def get_staged_gallery_images(self, obj):
        return [
            {
                "id": img.id,
                "image": img.image.url if img.image else None,
                "caption": img.caption,
            }
            for img in obj.staged_gallery_images.all()
        ]

    def get_has_conflict(self, obj):
        if obj.status in (ServiceListingEditRequestStatus.PENDING, ServiceListingEditRequestStatus.NEEDS_REVISION) and obj.listing.updated_at:
            baseline_dt = obj.updated_at or obj.created_at
            return bool(baseline_dt and obj.listing.updated_at > baseline_dt)
        return False

    def get_hasConflict(self, obj):
        return self.get_has_conflict(obj)

    def get_conflict_warning(self, obj):
        if self.get_has_conflict(obj):
            dt_str = obj.listing.updated_at.strftime("%Y-%m-%d %H:%M")
            return f"Warning: Live listing was modified on {dt_str} after this edit request was submitted."
        return ""

    def get_conflictWarning(self, obj):
        return self.get_conflict_warning(obj)

    def get_differences(self, obj):
        listing = obj.listing
        diff = {}
        changes = obj.requested_changes or {}
        for field, proposed_val in changes.items():
            if field in ("spaces", "halls", "deleted_space_ids", "deleted_gallery_image_ids"):
                continue
            if hasattr(listing, field):
                current_val = getattr(listing, field)
                if hasattr(current_val, "isoformat"):
                    current_val = current_val.isoformat()
                elif isinstance(current_val, (int, float, str, list, dict, bool)) or current_val is None:
                    pass
                else:
                    current_val = str(current_val)
                diff[field] = {
                    "current": current_val,
                    "proposed": proposed_val,
                }
        if obj.proposed_business_image:
            diff["business_image"] = {
                "current": listing.business_image.url if listing.business_image else None,
                "proposed": obj.proposed_business_image.url if obj.proposed_business_image else None,
            }

        # Venue Spaces diff
        spaces_data = changes.get("spaces") or changes.get("halls")
        if spaces_data:
            current_spaces = list(listing.spaces.values("id", "name", "space_type", "price", "area_sqft"))
            diff["spaces"] = {
                "current": current_spaces,
                "proposed": spaces_data,
            }
        if changes.get("deleted_space_ids"):
            diff["deleted_space_ids"] = changes.get("deleted_space_ids")

        # Gallery Images diff
        staged_imgs = [img.image.url for img in obj.staged_gallery_images.all() if img.image]
        if staged_imgs:
            diff["staged_gallery_images"] = staged_imgs
        if changes.get("deleted_gallery_image_ids"):
            diff["deleted_gallery_image_ids"] = changes.get("deleted_gallery_image_ids")

        return diff


class ProviderServiceListingSerializer(serializers.ModelSerializer):
    gallery_images = ProviderServiceListingMediaSerializer(many=True, read_only=True)
    spaces = VenueHallSpaceSerializer(many=True, read_only=True)
    provider_id = serializers.IntegerField(source="provider.id", read_only=True)
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    is_live = serializers.BooleanField(read_only=True)
    category_display = serializers.CharField(source="get_provider_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    # Venues & Celebrations Specific Fields
    spaces_count = serializers.SerializerMethodField()
    total_spaces_area_sqft = serializers.SerializerMethodField()

    # Show on Top / Boost fields
    isFeatured = serializers.BooleanField(source="is_featured", read_only=True)
    featuredUntil = serializers.DateTimeField(source="featured_until", read_only=True)
    featuredAt = serializers.DateTimeField(source="featured_at", read_only=True)
    featuredFeePaid = serializers.DecimalField(source="featured_fee_paid", max_digits=12, decimal_places=2, read_only=True)
    badge_text = serializers.SerializerMethodField()

    # Business Hours & Dynamic Slots
    business_start_time = serializers.TimeField(format="%H:%M", read_only=True)
    business_end_time = serializers.TimeField(format="%H:%M", read_only=True)
    working_hours = serializers.SerializerMethodField()
    time_slots = serializers.SerializerMethodField()
    time_slots_short = serializers.SerializerMethodField()
    available_time_slots = serializers.SerializerMethodField()

    # Lifecycle, Plans & Moderation Aliases
    adminFeedback = serializers.JSONField(source="admin_feedback", read_only=True)
    resubmittedAt = serializers.DateTimeField(source="resubmitted_at", read_only=True)
    revisionRequestedAt = serializers.DateTimeField(source="revision_requested_at", read_only=True)
    selectedPlan = serializers.IntegerField(source="selected_plan_id", read_only=True)
    selectedPlanName = serializers.CharField(source="selected_plan_name", read_only=True)
    selectedPlanPrice = serializers.DecimalField(source="selected_plan_price", max_digits=12, decimal_places=2, read_only=True)
    requiresPayment = serializers.BooleanField(source="requires_payment", read_only=True)
    renewedAt = serializers.DateTimeField(source="renewed_at", read_only=True)
    renewalCount = serializers.IntegerField(source="renewal_count", read_only=True)
    can_renew = serializers.SerializerMethodField()
    canRenew = serializers.SerializerMethodField()
    days_until_expiry = serializers.SerializerMethodField()
    daysUntilExpiry = serializers.SerializerMethodField()
    is_approval_expired = serializers.BooleanField(read_only=True)
    approval_validity_remaining_seconds = serializers.IntegerField(read_only=True)
    approval_validity_remaining_hours = serializers.FloatField(read_only=True)
    can_extend_approval = serializers.BooleanField(read_only=True)
    can_revert_override_to_extend = serializers.BooleanField(read_only=True)
    action_section = serializers.SerializerMethodField()
    can_submit_edit_request = serializers.SerializerMethodField()

    # Post-Approval Edit Request Fields
    has_pending_edit = serializers.SerializerMethodField()
    hasPendingEdit = serializers.SerializerMethodField()
    pending_edit_request = serializers.SerializerMethodField()
    pendingEditRequest = serializers.SerializerMethodField()
    has_needs_revision_edit = serializers.SerializerMethodField()
    needs_revision_edit_request = serializers.SerializerMethodField()
    latest_edit_request = serializers.SerializerMethodField()
    latestEditRequest = serializers.SerializerMethodField()

    # Customer-Facing Venue Detail Aliases
    advanceBookingPercentage = serializers.DecimalField(source="advance_booking_percentage", max_digits=5, decimal_places=2, read_only=True)
    cancellationPolicy = serializers.CharField(source="cancellation_policy", read_only=True)
    guestCapacityMin = serializers.IntegerField(source="guest_capacity_min", read_only=True)
    guestCapacityMax = serializers.IntegerField(source="guest_capacity_max", read_only=True)

    # Plate pricing fields & aliases
    price_per_plate_veg = serializers.SerializerMethodField()
    pricePerPlateVeg = serializers.SerializerMethodField()
    price_per_plate_non_veg = serializers.SerializerMethodField()
    pricePerPlateNonVeg = serializers.SerializerMethodField()
    veg_price_per_plate = serializers.SerializerMethodField()
    vegPricePerPlate = serializers.SerializerMethodField()
    non_veg_price_per_plate = serializers.SerializerMethodField()
    nonVegPricePerPlate = serializers.SerializerMethodField()
    nonveg_price_per_plate = serializers.SerializerMethodField()
    nonvegPricePerPlate = serializers.SerializerMethodField()

    # Experience & Aliases
    experience_years = serializers.SerializerMethodField()
    experienceYears = serializers.SerializerMethodField()
    years_of_experience = serializers.SerializerMethodField()
    yearsOfExperience = serializers.SerializerMethodField()
    year_of_experience = serializers.SerializerMethodField()
    yearOfExperience = serializers.SerializerMethodField()
    years_experience = serializers.SerializerMethodField()
    yearsExperience = serializers.SerializerMethodField()
    experience = serializers.SerializerMethodField()

    class Meta:
        model = ProviderServiceListing
        fields = [
            "id",
            "listing_id",
            "provider_id",
            "user_id",
            "title",
            "provider_type",
            "category_display",
            "venue_tier",
            "payment_status",
            "payment_link",
            "payment_link_id",
            "listing_fee_amount",
            "spaces",
            "spaces_count",
            "total_spaces_area_sqft",
            "business_name",
            "contact_person",
            "phone",
            "email",
            "city",
            "state",
            "address",
            "pincode",
            "experience_years",
            "experienceYears",
            "years_of_experience",
            "yearsOfExperience",
            "year_of_experience",
            "yearOfExperience",
            "years_experience",
            "yearsExperience",
            "experience",
            "services_offered",
            "description",
            "price_starting",
            "price_unit",
            "advance_booking_percentage",
            "advanceBookingPercentage",
            "amenities",
            "cancellation_policy",
            "cancellationPolicy",
            "guest_capacity_min",
            "guestCapacityMin",
            "guest_capacity_max",
            "guestCapacityMax",
            "price_per_plate_veg",
            "pricePerPlateVeg",
            "price_per_plate_non_veg",
            "pricePerPlateNonVeg",
            "veg_price_per_plate",
            "vegPricePerPlate",
            "non_veg_price_per_plate",
            "nonVegPricePerPlate",
            "nonveg_price_per_plate",
            "nonvegPricePerPlate",
            "business_image",
            "gallery_images",
            "status",
            "status_display",
            "is_active",
            "is_live",
            "is_featured",
            "isFeatured",
            "featured_until",
            "featuredUntil",
            "featured_at",
            "featuredAt",
            "featured_fee_paid",
            "featuredFeePaid",
            "badge_text",
            "rejection_reason",
            "admin_notes",
            "admin_feedback",
            "adminFeedback",
            "resubmitted_at",
            "resubmittedAt",
            "revision_requested_at",
            "revisionRequestedAt",
            "listing_duration_days",
            "approved_at",
            "expires_at",
            "selected_plan",
            "selectedPlan",
            "selected_plan_name",
            "selectedPlanName",
            "selected_plan_price",
            "selectedPlanPrice",
            "is_plan_overridden",
            "override_plan",
            "override_plan_name",
            "override_price",
            "override_reason",
            "override_created_at",
            "approval_valid_until",
            "approval_extensions_count",
            "edit_quota_reset_at",
            "is_approval_expired",
            "approval_validity_remaining_seconds",
            "approval_validity_remaining_hours",
            "can_extend_approval",
            "can_revert_override_to_extend",
            "action_section",
            "can_submit_edit_request",
            "requires_payment",
            "requiresPayment",
            "renewed_at",
            "renewedAt",
            "renewal_count",
            "renewalCount",
            "can_renew",
            "canRenew",
            "days_until_expiry",
            "daysUntilExpiry",
            "working_hours",
            "business_start_time",
            "business_end_time",
            "time_slots",
            "time_slots_short",
            "available_time_slots",
            "has_pending_edit",
            "hasPendingEdit",
            "pending_edit_request",
            "pendingEditRequest",
            "has_needs_revision_edit",
            "needs_revision_edit_request",
            "latest_edit_request",
            "latestEditRequest",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "listing_id", "status", "approved_at", "expires_at",
            "rejection_reason", "admin_notes", "created_at", "updated_at",
            "payment_status", "payment_link", "payment_link_id", "listing_fee_amount",
            "is_featured", "featured_until", "featured_at", "featured_fee_paid",
            "is_active", "admin_feedback", "resubmitted_at", "revision_requested_at",
            "selected_plan", "selected_plan_name", "selected_plan_price",
            "is_plan_overridden", "override_plan", "override_plan_name",
            "override_price", "override_gst_percentage", "override_reason", "override_created_at",
            "approval_valid_until", "approval_extensions_count", "edit_quota_reset_at",
            "requires_payment", "renewed_at", "renewal_count"
        ]

    def _build_plan_dict(self, plan_obj, name_override=None, price_override=None, gst_percentage_override=None, is_override=False, is_crossed_out=False):
        if not plan_obj and price_override is None:
            return None
        from Subscriptions.models import calculate_gst_breakdown
        resolved_price = price_override if price_override is not None else (plan_obj.price if plan_obj else Decimal("0.00"))
        resolved_gst_pct = gst_percentage_override if gst_percentage_override is not None else (getattr(plan_obj, "gst_percentage", Decimal("0.00")) if plan_obj else Decimal("0.00"))
        base_p, gst_pct_q, gst_amt, total_p = calculate_gst_breakdown(resolved_price, resolved_gst_pct)
        return {
            "id": plan_obj.id if plan_obj else None,
            "name": name_override or (plan_obj.name if plan_obj else "Custom Offer"),
            "price": float(base_p),
            "base_price": float(base_p),
            "gst_percentage": float(gst_pct_q),
            "gst_amount": float(gst_amt),
            "total_price": float(total_p),
            "duration_days": (plan_obj.listing_duration_days or plan_obj.duration_days or 60) if plan_obj else 60,
            "features": plan_obj.features if plan_obj else [],
            "plan_type": getattr(plan_obj, "plan_type", "SUBSCRIPTION") if plan_obj else "CUSTOM",
            "is_override": bool(is_override),
            "is_crossed_out": bool(is_crossed_out),
        }

    def get_can_submit_edit_request(self, obj):
        if obj.status not in (ServiceListingStatus.APPROVED, ServiceListingStatus.ACTIVE):
            return False
        candidates = [dt for dt in (obj.approved_at, obj.renewed_at, getattr(obj, "edit_quota_reset_at", None), obj.created_at) if dt]
        cycle_start = max(candidates) if candidates else None
        qs = obj.edit_requests.filter(status__in=[ServiceListingEditRequestStatus.APPROVED, ServiceListingEditRequestStatus.REJECTED])
        if cycle_start:
            qs = qs.filter(created_at__gte=cycle_start)
        if qs.exists():
            return False
        return not obj.edit_requests.filter(status=ServiceListingEditRequestStatus.PENDING).exists()

    def get_action_section(self, obj):
        is_venue = bool(obj.provider_type in ("venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn") or obj.venue_tier)
        base_api_url = "/api/service-providers/venues" if is_venue else "/api/service-providers/service-listings"
        l_status = obj.status
        admin_remark = obj.admin_notes or obj.rejection_reason or ""
        if isinstance(obj.admin_feedback, list) and obj.admin_feedback and not admin_remark:
            admin_remark = "; ".join(str(x) for x in obj.admin_feedback)

        has_override = bool(obj.is_plan_overridden and (obj.override_plan_id or obj.override_price is not None))

        if l_status == ServiceListingStatus.NEEDS_REVISION:
            return {
                "type": "NEEDS_REVISION",
                "status": "needs_revision",
                "label": "Resubmit with Corrections",
                "badge_color": "warning",
                "admin_remark": admin_remark,
                "can_edit": True,
                "is_locked": False,
                "resubmit_url": f"{base_api_url}/{obj.listing_id}/resubmit/",
            }
        if l_status == ServiceListingStatus.PENDING_APPROVAL:
            return {
                "type": "PENDING_APPROVAL",
                "status": "pending_approval",
                "label": "Under Admin Review" if not obj.resubmitted_at else "Resubmitted — Under Review",
                "badge_color": "info",
                "is_resubmitted": bool(obj.resubmitted_at),
                "admin_remark": admin_remark if obj.resubmitted_at else "",
                "can_edit": True,
                "is_locked": False,
            }
        if l_status == ServiceListingStatus.REJECTED:
            return {
                "type": "REJECTED",
                "status": "rejected",
                "label": "Listing Rejected",
                "badge_color": "error",
                "admin_remark": admin_remark,
                "can_edit": False,
                "is_locked": True,
            }
        if l_status == ServiceListingStatus.APPROVED and not obj.is_active:
            if obj.is_approval_expired:
                return {
                    "type": "PAYMENT_EXPIRED",
                    "status": "payment_expired",
                    "label": "Approval Validity Expired",
                    "badge_color": "error",
                    "can_edit": False,
                    "is_locked": True,
                    "can_activate_plan": False,
                    "can_extend_approval": obj.can_extend_approval,
                    "can_revert_override_to_extend": obj.can_revert_override_to_extend,
                    "extend_approval_url": f"{base_api_url}/{obj.listing_id}/extend-approval/",
                    "is_plan_overridden": has_override,
                }

            orig_plan = obj.selected_plan
            orig_price = Decimal(str(obj.selected_plan_price if obj.selected_plan_price is not None else (orig_plan.price if orig_plan else 0.0)))
            payable_plan = obj.override_plan if (has_override and obj.override_plan) else orig_plan
            payable_price = orig_price
            if has_override:
                if obj.override_price is not None:
                    payable_price = Decimal(str(obj.override_price))
                elif obj.override_plan:
                    payable_price = Decimal(str(obj.override_plan.price))

            original_plan_dict = self._build_plan_dict(
                orig_plan,
                name_override=obj.selected_plan_name or (orig_plan.name if orig_plan else None),
                price_override=orig_price if orig_plan else None,
                is_override=False,
                is_crossed_out=has_override,
            ) if orig_plan else None

            payable_plan_dict = self._build_plan_dict(
                payable_plan or orig_plan,
                name_override=(obj.override_plan_name or (payable_plan.name if payable_plan else None)) if has_override else (obj.selected_plan_name or (payable_plan.name if payable_plan else None)),
                price_override=payable_price,
                gst_percentage_override=obj.override_gst_percentage if (has_override and obj.override_gst_percentage is not None) else None,
                is_override=has_override,
                is_crossed_out=False,
            ) if (payable_plan or orig_plan or has_override) else None

            discount_amount = round(float(max(Decimal("0.00"), orig_price - payable_price)), 2) if (has_override and orig_plan) else 0.0
            discount_percentage = round(float(((orig_price - payable_price) / orig_price) * 100), 1) if (has_override and orig_plan and orig_price > Decimal("0.00") and orig_price > payable_price) else 0.0

            has_spaces = obj.spaces.exists()
            pending_edit = self.get_has_pending_edit(obj)
            rev_edit = self.get_has_needs_revision_edit(obj)
            if orig_plan or has_override:
                res_dict = {
                    "type": "MAKE_PAYMENT",
                    "status": "approved_pending_payment",
                    "label": ("Make Payment to Go Live (Special Offer)" if has_override else "Make Payment to Go Live") if payable_price > Decimal("0.00") else "Activate Free Listing",
                    "badge_color": "success",
                    "can_edit": False,
                    "is_locked": True,
                    "can_activate_plan": True,
                    "can_change_plan": False,
                    "has_override": has_override,
                    "is_plan_overridden": has_override,
                    "override_reason": obj.override_reason if has_override else "",
                    "original_plan": original_plan_dict,
                    "payable_plan": payable_plan_dict or original_plan_dict,
                    "selected_plan": payable_plan_dict or original_plan_dict,
                    "discount_amount": discount_amount,
                    "discount_percentage": discount_percentage,
                    "amount_due": float(payable_price),
                    "currency": "INR",
                    "activate_plan_url": f"{base_api_url}/{obj.listing_id}/activate-plan/",
                    "payment_page_url": f"{base_api_url}/{obj.listing_id}/payment-page/",
                    "approval_expires_at": obj.effective_approval_expires_at.isoformat() if obj.effective_approval_expires_at else None,
                    "approval_validity_remaining_seconds": obj.approval_validity_remaining_seconds,
                    "approval_validity_remaining_hours": obj.approval_validity_remaining_hours,
                    "has_pending_edit_request": pending_edit,
                    "has_needs_revision_edit_request": rev_edit,
                }
                if is_venue:
                    res_dict["has_configured_spaces"] = has_spaces
                    if not has_spaces:
                        res_dict["spaces_warning"] = "No halls/spaces configured yet. Add at least one hall/space before publishing."
                return res_dict
            res_dict = {
                "type": "CHOOSE_PLAN",
                "status": "approved_pending_payment",
                "label": "Choose Plan & Publish",
                "badge_color": "success",
                "can_edit": False,
                "is_locked": True,
                "can_activate_plan": True,
                "can_change_plan": False,
                "activate_plan_url": f"{base_api_url}/{obj.listing_id}/activate-plan/",
                "payment_page_url": f"{base_api_url}/{obj.listing_id}/payment-page/",
                "has_pending_edit_request": pending_edit,
                "has_needs_revision_edit_request": rev_edit,
            }
            if is_venue:
                res_dict["has_configured_spaces"] = has_spaces
                if not has_spaces:
                    res_dict["spaces_warning"] = "No halls/spaces configured yet. Add at least one hall/space before publishing."
            return res_dict
        if l_status == ServiceListingStatus.ACTIVE and obj.is_active:
            can_rnw = self.get_can_renew(obj)
            pending_edit = self.get_has_pending_edit(obj)
            rev_req = self._get_needs_revision_edit_obj(obj)
            rev_edit = bool(rev_req)
            edit_status = (
                ServiceListingEditRequestStatus.NEEDS_REVISION if rev_edit
                else (ServiceListingEditRequestStatus.PENDING if pending_edit else None)
            )
            return {
                "type": "PUBLISHED",
                "status": "published",
                "label": "Live on Marketplace",
                "badge_color": "success",
                "can_edit": False,
                "is_locked": True,
                "can_submit_edit_request": self.get_can_submit_edit_request(obj),
                "edit_request_url": f"{base_api_url}/{obj.listing_id}/edit-request/",
                "has_pending_edit_request": pending_edit,
                "has_needs_revision_edit_request": rev_edit,
                "edit_request_status": edit_status,
                "needs_revision_notes": (getattr(rev_req, "revision_notes", "") or getattr(rev_req, "admin_remarks", "")) if rev_req else "",
                "can_renew": can_rnw,
                "renew_url": f"{base_api_url}/{obj.listing_id}/renew/" if can_rnw else None,
            }
        can_rnw = self.get_can_renew(obj)
        return {
            "type": "INACTIVE" if l_status != ServiceListingStatus.EXPIRED else "EXPIRED",
            "status": l_status,
            "label": "Expired — Renew to Restore" if l_status == ServiceListingStatus.EXPIRED else "Paused / Inactive",
            "badge_color": "secondary",
            "can_edit": False,
            "is_locked": True,
            "can_renew": can_rnw,
            "renew_url": f"{base_api_url}/{obj.listing_id}/renew/" if can_rnw else None,
        }

    def get_badge_text(self, obj):
        if getattr(obj, "is_featured", False):
            return "Featured"
        return ""

    def get_can_renew(self, obj):
        if not obj.expires_at:
            return False
        if obj.status in ("rejected", "pending_approval", "draft", "needs_revision"):
            return False
        now = timezone.now()
        if obj.expires_at <= now:
            return True
        days_rem = (obj.expires_at.date() - now.date()).days
        return days_rem <= 7

    def get_canRenew(self, obj):
        return self.get_can_renew(obj)

    def get_days_until_expiry(self, obj):
        if not obj.expires_at:
            return None
        now = timezone.now()
        days_rem = (obj.expires_at.date() - now.date()).days
        return max(days_rem, 0)

    def get_daysUntilExpiry(self, obj):
        return self.get_days_until_expiry(obj)

    def get_has_pending_edit(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "edit_requests" in obj._prefetched_objects_cache:
            return any(r.status == ServiceListingEditRequestStatus.PENDING for r in obj.edit_requests.all())
        return obj.edit_requests.filter(status=ServiceListingEditRequestStatus.PENDING).exists()

    def get_hasPendingEdit(self, obj):
        return self.get_has_pending_edit(obj)

    def get_pending_edit_request(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "edit_requests" in obj._prefetched_objects_cache:
            req = next((r for r in obj.edit_requests.all() if r.status == ServiceListingEditRequestStatus.PENDING), None)
        else:
            req = obj.edit_requests.filter(status=ServiceListingEditRequestStatus.PENDING).first()
        if not req:
            return None
        return ProviderServiceListingEditRequestSerializer(req, context=self.context).data

    def get_pendingEditRequest(self, obj):
        return self.get_pending_edit_request(obj)

    def _get_needs_revision_edit_obj(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "edit_requests" in obj._prefetched_objects_cache:
            return next((r for r in obj.edit_requests.all() if r.status == ServiceListingEditRequestStatus.NEEDS_REVISION), None)
        return obj.edit_requests.filter(status=ServiceListingEditRequestStatus.NEEDS_REVISION).first()

    def get_has_needs_revision_edit(self, obj):
        return bool(self._get_needs_revision_edit_obj(obj))

    def get_needs_revision_edit_request(self, obj):
        req = self._get_needs_revision_edit_obj(obj)
        if not req:
            return None
        return ProviderServiceListingEditRequestSerializer(req, context=self.context).data

    def get_latest_edit_request(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "edit_requests" in obj._prefetched_objects_cache:
            all_reqs = sorted(obj.edit_requests.all(), key=lambda r: r.created_at, reverse=True)
            req = all_reqs[0] if all_reqs else None
        else:
            req = obj.edit_requests.first()
        if not req:
            return None
        return ProviderServiceListingEditRequestSerializer(req, context=self.context).data

    def get_latestEditRequest(self, obj):
        return self.get_latest_edit_request(obj)

    def get_price_per_plate_veg(self, obj):
        val = getattr(obj, "price_per_plate_veg", None)
        if val is not None:
            return float(val)
        if hasattr(obj, "provider") and hasattr(obj.provider, "hall_details") and obj.provider.hall_details:
            h_val = getattr(obj.provider.hall_details, "price_per_plate_veg", None)
            if h_val is not None:
                return float(h_val)
        return None

    def get_price_per_plate_non_veg(self, obj):
        val = getattr(obj, "price_per_plate_non_veg", None)
        if val is not None:
            return float(val)
        if hasattr(obj, "provider") and hasattr(obj.provider, "hall_details") and obj.provider.hall_details:
            h_val = getattr(obj.provider.hall_details, "price_per_plate_non_veg", None)
            if h_val is not None:
                return float(h_val)
        return None

    def get_pricePerPlateVeg(self, obj):
        return self.get_price_per_plate_veg(obj)

    def get_pricePerPlateNonVeg(self, obj):
        return self.get_price_per_plate_non_veg(obj)

    def get_veg_price_per_plate(self, obj):
        return self.get_price_per_plate_veg(obj)

    def get_vegPricePerPlate(self, obj):
        return self.get_price_per_plate_veg(obj)

    def get_non_veg_price_per_plate(self, obj):
        return self.get_price_per_plate_non_veg(obj)

    def get_nonVegPricePerPlate(self, obj):
        return self.get_price_per_plate_non_veg(obj)

    def get_nonveg_price_per_plate(self, obj):
        return self.get_price_per_plate_non_veg(obj)

    def get_nonvegPricePerPlate(self, obj):
        return self.get_price_per_plate_non_veg(obj)



    def _get_start_and_end(self, obj):
        s_time = obj.business_start_time or (obj.provider.business_start_time if obj.provider else None)
        e_time = obj.business_end_time or (obj.provider.business_end_time if obj.provider else None)
        return s_time, e_time

    def get_working_hours(self, obj):
        if obj.working_hours:
            return obj.working_hours
        s_time, e_time = self._get_start_and_end(obj)
        if s_time and e_time:
            return format_working_hours(s_time, e_time)
        if obj.provider and obj.provider.working_hours:
            return obj.provider.working_hours
        return "09:00 AM - 05:00 PM"

    def get_time_slots(self, obj):
        s_time, e_time = self._get_start_and_end(obj)
        return generate_time_slots(s_time, e_time)["time_slots"]

    def get_time_slots_short(self, obj):
        s_time, e_time = self._get_start_and_end(obj)
        return generate_time_slots(s_time, e_time)["time_slots_short"]

    def get_available_time_slots(self, obj):
        s_time, e_time = self._get_start_and_end(obj)
        prov_id = obj.provider.id if obj.provider else None
        request = self.context.get("request")
        date_param = request.query_params.get("date") if request and hasattr(request, "query_params") else None
        return generate_time_slots(s_time, e_time, provider_id=prov_id, date=date_param)["available_time_slots"]

    def get_spaces_count(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "spaces" in obj._prefetched_objects_cache:
            return len(obj.spaces.all())
        return obj.spaces.count()

    def get_total_spaces_area_sqft(self, obj):
        if hasattr(obj, "_prefetched_objects_cache") and "spaces" in obj._prefetched_objects_cache:
            return float(sum(float(s.area_sqft or 0) for s in obj.spaces.all()))
        return float(sum(float(s.area_sqft or 0) for s in obj.spaces.all()))

    def _resolve_experience(self, obj):
        if hasattr(obj, "provider") and obj.provider and obj.provider.experience_years is not None:
            return obj.provider.experience_years
        user = getattr(obj, "user", None)
        if user:
            prof = getattr(user, "service_provider_profile", None)
            if prof and prof.experience_years is not None:
                return prof.experience_years
        return 1

    def get_experience_years(self, obj):
        return self._resolve_experience(obj)

    def get_experienceYears(self, obj):
        return self._resolve_experience(obj)

    def get_years_of_experience(self, obj):
        return self._resolve_experience(obj)

    def get_yearsOfExperience(self, obj):
        return self._resolve_experience(obj)

    def get_year_of_experience(self, obj):
        return self._resolve_experience(obj)

    def get_yearOfExperience(self, obj):
        return self._resolve_experience(obj)

    def get_years_experience(self, obj):
        return self._resolve_experience(obj)

    def get_yearsExperience(self, obj):
        return self._resolve_experience(obj)

    def get_experience(self, obj):
        return self._resolve_experience(obj)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        exp = self._resolve_experience(instance)
        ret["experience_years"] = exp
        ret["experienceYears"] = exp
        ret["years_of_experience"] = exp
        ret["yearsOfExperience"] = exp
        ret["year_of_experience"] = exp
        ret["yearOfExperience"] = exp
        ret["years_experience"] = exp
        ret["yearsExperience"] = exp
        ret["experience"] = exp
        return ret


class ProviderServiceListingCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating and updating service listings.
    Auto-populates business profile information if omitted by the provider.
    """
    # Write alias fields
    action = serializers.CharField(required=False, write_only=True, allow_blank=True)
    status = serializers.CharField(required=False, write_only=True, allow_blank=True)
    providerType = serializers.CharField(required=False, write_only=True)
    businessName = serializers.CharField(required=False, write_only=True)
    contactPerson = serializers.CharField(required=False, write_only=True)
    ownerName = serializers.CharField(required=False, write_only=True)
    servicesOffered = serializers.JSONField(required=False, write_only=True)
    services = serializers.JSONField(required=False, write_only=True)
    custom_services_offered = serializers.JSONField(required=False, write_only=True)
    customServicesOffered = serializers.JSONField(required=False, write_only=True)
    custom_services = serializers.JSONField(required=False, write_only=True)
    customServices = serializers.JSONField(required=False, write_only=True)
    custom_service = serializers.CharField(required=False, write_only=True, allow_blank=True)
    customService = serializers.CharField(required=False, write_only=True, allow_blank=True)
    priceStarting = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, write_only=True)
    priceUnit = serializers.CharField(required=False, write_only=True)
    businessImage = serializers.ImageField(required=False, write_only=True)
    image_upload = serializers.ImageField(required=False, write_only=True)

    # Show on Top / Boost fields
    is_featured = serializers.BooleanField(required=False)
    isFeatured = serializers.BooleanField(required=False, write_only=True)

    # Venues & Celebrations Fields
    venue_tier = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    venueTier = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    spaces = serializers.JSONField(required=False, write_only=True)
    halls = serializers.JSONField(required=False, write_only=True)
    advance_booking_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.0"), max_value=Decimal("100.0"), required=False)
    advanceBookingPercentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.0"), max_value=Decimal("100.0"), required=False, write_only=True)
    amenities = serializers.JSONField(required=False)
    cancellation_policy = serializers.CharField(required=False, allow_blank=True)
    cancellationPolicy = serializers.CharField(required=False, write_only=True, allow_blank=True)
    guest_capacity_min = serializers.IntegerField(required=False)
    guestCapacityMin = serializers.IntegerField(required=False, write_only=True)
    guest_capacity_max = serializers.IntegerField(required=False)
    guestCapacityMax = serializers.IntegerField(required=False, write_only=True)

    # Customer-facing venue plate prices
    price_per_plate_veg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    pricePerPlateVeg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    price_per_plate_non_veg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    pricePerPlateNonVeg = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    veg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    vegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    non_veg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    nonVegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    nonveg_price_per_plate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)
    nonvegPricePerPlate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, write_only=True)

    # Business Hours & Working Schedule
    business_start_time = serializers.TimeField(
        format="%H:%M",
        input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"],
        required=False,
        allow_null=True,
    )
    businessStartTime = serializers.TimeField(
        format="%H:%M",
        input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"],
        required=False,
        allow_null=True,
        write_only=True,
    )
    business_end_time = serializers.TimeField(
        format="%H:%M",
        input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"],
        required=False,
        allow_null=True,
    )
    businessEndTime = serializers.TimeField(
        format="%H:%M",
        input_formats=["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"],
        required=False,
        allow_null=True,
        write_only=True,
    )
    startTime = serializers.CharField(required=False, write_only=True, allow_blank=True)
    endTime = serializers.CharField(required=False, write_only=True, allow_blank=True)
    working_hours = serializers.CharField(required=False, write_only=True, allow_blank=True)
    workingHours = serializers.CharField(required=False, write_only=True, allow_blank=True)

    class Meta:
        model = ProviderServiceListing
        fields = [
            "action",
            "status",
            "title",
            "provider_type",
            "providerType",
            "venue_tier",
            "venueTier",
            "spaces",
            "halls",
            "business_name",
            "businessName",
            "contact_person",
            "contactPerson",
            "ownerName",
            "phone",
            "email",
            "city",
            "state",
            "address",
            "pincode",
            "services_offered",
            "servicesOffered",
            "services",
            "custom_services_offered",
            "customServicesOffered",
            "custom_services",
            "customServices",
            "custom_service",
            "customService",
            "description",
            "price_starting",
            "priceStarting",
            "price_unit",
            "priceUnit",
            "advance_booking_percentage",
            "advanceBookingPercentage",
            "amenities",
            "cancellation_policy",
            "cancellationPolicy",
            "guest_capacity_min",
            "guestCapacityMin",
            "guest_capacity_max",
            "guestCapacityMax",
            "price_per_plate_veg",
            "pricePerPlateVeg",
            "price_per_plate_non_veg",
            "pricePerPlateNonVeg",
            "veg_price_per_plate",
            "vegPricePerPlate",
            "non_veg_price_per_plate",
            "nonVegPricePerPlate",
            "nonveg_price_per_plate",
            "nonvegPricePerPlate",
            "business_image",
            "businessImage",
            "image_upload",
            "is_featured",
            "isFeatured",
            "business_start_time",
            "businessStartTime",
            "business_end_time",
            "businessEndTime",
            "startTime",
            "endTime",
            "working_hours",
            "workingHours",
        ]
        extra_kwargs = {
            "business_name": {"required": False},
            "contact_person": {"required": False},
            "phone": {"required": False},
            "city": {"required": False},
            "provider_type": {"required": False},
            "services_offered": {"required": False},
            "venue_tier": {"required": False},
        }

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)

        # 1. Aliases mapping
        if "action" in data:
            self._action = data.pop("action")
        if "status" in data:
            self._status_input = data.pop("status")

        if "providerType" in data and "provider_type" not in data:
            data["provider_type"] = data.pop("providerType")
        if "provider_type" in data and data["provider_type"]:
            pt_clean = str(data["provider_type"]).strip().lower().replace(" ", "_").replace("-", "_")
            if pt_clean in ("architect", "architects", "architecture", "architect_&_interior_designer", "architect_and_interior_designer"):
                data["provider_type"] = "architect"
            elif pt_clean in ("contractor", "contractors", "building_contractor", "civil_contractor"):
                data["provider_type"] = "contractor"
            elif pt_clean in ("interior", "interiors", "interior_designer"):
                data["provider_type"] = "interior"
            elif pt_clean in ("paint", "painter", "painting"):
                data["provider_type"] = "paint"
            elif pt_clean in ("civil", "construction"):
                data["provider_type"] = "civil"
            elif pt_clean in ("plumbing", "plumber"):
                data["provider_type"] = "plumbing"
            elif pt_clean in ("electrical", "electrician"):
                data["provider_type"] = "electrical"
            elif pt_clean in ("pest_control", "pest", "pestcontrol"):
                data["provider_type"] = "pest_control"
            elif pt_clean in ("packers_movers", "packers_and_movers", "packers", "movers", "packers_&_movers"):
                data["provider_type"] = "packers_movers"
            else:
                data["provider_type"] = pt_clean
        if "venueTier" in data and "venue_tier" not in data:
            data["venue_tier"] = data.pop("venueTier")
        if "isFeatured" in data and "is_featured" not in data:
            data["is_featured"] = data.pop("isFeatured")

        # Map plate price aliases
        veg_plate = (
            data.pop("price_per_plate_veg", None)
            or data.pop("pricePerPlateVeg", None)
            or data.pop("veg_price_per_plate", None)
            or data.pop("vegPricePerPlate", None)
        )
        nonveg_plate = (
            data.pop("price_per_plate_non_veg", None)
            or data.pop("pricePerPlateNonVeg", None)
            or data.pop("non_veg_price_per_plate", None)
            or data.pop("nonVegPricePerPlate", None)
            or data.pop("nonveg_price_per_plate", None)
            or data.pop("nonvegPricePerPlate", None)
        )
        if veg_plate is not None and str(veg_plate).strip() != "":
            try:
                data["price_per_plate_veg"] = Decimal(str(veg_plate))
            except Exception:
                pass
        if nonveg_plate is not None and str(nonveg_plate).strip() != "":
            try:
                data["price_per_plate_non_veg"] = Decimal(str(nonveg_plate))
            except Exception:
                pass

        # Customer-facing venue-wide pricing & specification aliases
        if "advanceBookingPercentage" in data and "advance_booking_percentage" not in data:
            data["advance_booking_percentage"] = data.pop("advanceBookingPercentage")
        if "cancellationPolicy" in data and "cancellation_policy" not in data:
            data["cancellation_policy"] = data.pop("cancellationPolicy")
        if "guestCapacityMin" in data and "guest_capacity_min" not in data:
            data["guest_capacity_min"] = data.pop("guestCapacityMin")
        if "guestCapacityMax" in data and "guest_capacity_max" not in data:
            data["guest_capacity_max"] = data.pop("guestCapacityMax")
        if "amenities" in data:
            raw_amenities = data.get("amenities")
            if isinstance(raw_amenities, str):
                data["amenities"] = parse_json_or_list(raw_amenities)
            elif not isinstance(raw_amenities, list):
                data["amenities"] = [raw_amenities] if raw_amenities else []

        # Map and parse venue spaces only if explicitly provided in request data
        if "spaces" in data or "halls" in data:
            spaces_raw = data.get("spaces") if "spaces" in data else data.get("halls")
            if isinstance(spaces_raw, str):
                spaces_raw = parse_json_or_list(spaces_raw)
            elif not isinstance(spaces_raw, list):
                spaces_raw = [spaces_raw] if spaces_raw else []

            tier_for_calc = data.get("venue_tier") or (getattr(self.instance, "venue_tier", None) if self.instance else None) or "premium"
            parsed_spaces = []
            for idx, sp in enumerate(spaces_raw):
                if not isinstance(sp, dict):
                    continue
                sqft = int(sp.get("area_sqft") or sp.get("areaSqft") or sp.get("sqft") or sp.get("hall_size") or 0)
                custom_p = sp.get("price") or sp.get("price_per_day") or sp.get("pricePerDay") or sp.get("rent")
                if custom_p is not None and str(custom_p).strip() != "" and Decimal(str(custom_p)) >= 0:
                    p = Decimal(str(custom_p))
                else:
                    p = Decimal("0.00")

                space_id = sp.get("id") or sp.get("space_id") or sp.get("spaceId")

                # Parse shifting time & slots
                shift_input = (
                    sp.get("shifting_time")
                    or sp.get("shiftingTime")
                    or sp.get("shift_time")
                    or sp.get("shiftTime")
                )
                raw_slot = sp.get("time_slot") or sp.get("timeSlot") or sp.get("timing") or ""
                raw_slots = sp.get("time_slots") or sp.get("timeSlots")
                st_raw = sp.get("start_time") or sp.get("startTime")
                et_raw = sp.get("end_time") or sp.get("endTime")

                aliases, formatted_labels, shift_objs = normalize_space_time_slots(
                    raw_slots,
                    legacy_slot=(shift_input or raw_slot or None),
                )

                if (st_raw or et_raw) and not aliases:
                    s_t, e_t, s_short, _ = parse_shift_time_range(
                        None,
                        start_time=st_raw,
                        end_time=et_raw,
                        default_short="10am-1pm",
                    )
                    alias = get_shift_alias(s_t, e_t) or s_short
                    aliases = [alias]
                    final_slot = s_short
                elif aliases:
                    if shift_objs and (not st_raw or not et_raw):
                        s_t = parse_time_value(shift_objs[0].get("start_time"), is_end=False) if not st_raw else parse_time_value(st_raw, is_end=False)
                        e_t = parse_time_value(shift_objs[0].get("end_time"), is_end=True) if not et_raw else parse_time_value(et_raw, is_end=True)
                    else:
                        s_t = parse_time_value(st_raw, is_end=False) if st_raw else None
                        e_t = parse_time_value(et_raw, is_end=True) if et_raw else None
                    final_slot = ", ".join(aliases) if raw_slots else (raw_slot or shift_input or ", ".join(aliases))
                else:
                    s_t, e_t = None, None
                    final_slot = ""

                sp_min = int(sp.get("guest_capacity_min") or sp.get("guestCapacityMin") or 50)
                sp_max = int(sp.get("guest_capacity_max") or sp.get("guestCapacityMax") or 500)
                if sp_min > sp_max:
                    sp_min, sp_max = sp_max, sp_min

                parsed_item = {
                    "name": sp.get("name") or sp.get("hall_name") or sp.get("hallName") or f"Hall {idx+1}",
                    "space_type": sp.get("space_type") or sp.get("spaceType") or sp.get("hall_type") or "banquet",
                    "area_sqft": sqft,
                    "price": p,
                    "time_slot": final_slot,
                    "time_slots": aliases,
                    "start_time": s_t,
                    "end_time": e_t,
                    "guest_capacity_min": sp_min,
                    "guest_capacity_max": sp_max,
                }

                if space_id and str(space_id).isdigit():
                    parsed_item["id"] = int(space_id)
                parsed_spaces.append(parsed_item)
            self._parsed_spaces = parsed_spaces
            if "spaces" in data:
                del data["spaces"]
            if "halls" in data:
                del data["halls"]
        else:
            self._parsed_spaces = None

        if "businessName" in data and "business_name" not in data:
            data["business_name"] = data.pop("businessName")
        if "contactPerson" in data and "contact_person" not in data:
            data["contact_person"] = data.pop("contactPerson")
        elif "ownerName" in data and "contact_person" not in data:
            data["contact_person"] = data.pop("ownerName")
        if "priceStarting" in data and "price_starting" not in data:
            data["price_starting"] = data.pop("priceStarting")
        if "priceUnit" in data and "price_unit" not in data:
            data["price_unit"] = data.pop("priceUnit")
        if "businessImage" in data and "business_image" not in data:
            data["business_image"] = data.pop("businessImage")
        elif "image_upload" in data and "business_image" not in data:
            data["business_image"] = data.pop("image_upload")

        # 2. Map & merge services_offered and custom_services
        services = data.get("services_offered") or data.get("servicesOffered") or data.get("services") or []
        if isinstance(services, str):
            services = parse_json_or_list(services)
        elif not isinstance(services, list):
            services = [services] if services else []

        custom_list = (
            data.get("custom_services_offered")
            or data.get("customServicesOffered")
            or data.get("custom_services")
            or data.get("customServices")
            or []
        )
        if isinstance(custom_list, str):
            custom_list = parse_json_or_list(custom_list)
        elif not isinstance(custom_list, list):
            custom_list = [custom_list] if custom_list else []

        single_custom = (
            data.get("custom_service")
            or data.get("customService")
        )
        if single_custom and str(single_custom).strip():
            custom_list.append(str(single_custom).strip())

        combined_services = []
        for s in (services + custom_list):
            item = str(s).strip()
            if item and item not in combined_services:
                combined_services.append(item)

        data["services_offered"] = combined_services

        # 3. Map business hours & schedule
        st_val = data.get("businessStartTime") or data.get("business_start_time") or data.get("startTime") or data.get("start_time")
        if st_val is not None and st_val != "":
            data["business_start_time"] = parse_time_value(st_val, is_end=False, default_hour=9)
        et_val = data.get("businessEndTime") or data.get("business_end_time") or data.get("endTime") or data.get("end_time")
        if et_val is not None and et_val != "":
            data["business_end_time"] = parse_time_value(et_val, is_end=True, default_hour=17)
        if "workingHours" in data and "working_hours" not in data:
            data["working_hours"] = data["workingHours"]

        if ("business_start_time" in data or "business_end_time" in data) and "working_hours" not in data:
            st = data.get("business_start_time") or parse_time_value("09:00", is_end=False)
            et = data.get("business_end_time") or parse_time_value("17:00", is_end=True)
            data["working_hours"] = format_working_hours(st, et)

        for ak in ("businessStartTime", "businessEndTime", "startTime", "endTime", "workingHours"):
            if ak in data:
                del data[ak]

        for k in (
            "servicesOffered", "custom_services", "customServices",
            "custom_services_offered", "customServicesOffered",
            "custom_service", "customService", "services"
        ):
            if k in data:
                del data[k]

        return super().to_internal_value(data)

    def validate(self, attrs):
        user = self.context["request"].user if "request" in self.context else None
        profile = getattr(user, "service_provider_profile", None) if user else None
        inst = getattr(self, "instance", None)

        def _needs_default(field_name):
            if field_name in attrs and attrs.get(field_name) not in (None, "", []):
                return False
            if inst is not None and getattr(inst, field_name, None) not in (None, "", []):
                return False
            return True

        # Auto-fill from profile if missing on creation or truly empty on existing instance
        if profile:
            if _needs_default("business_name") and profile.business_name:
                attrs["business_name"] = profile.business_name
            if _needs_default("contact_person"):
                attrs["contact_person"] = profile.owner_name or (user.name if user else "")
            if _needs_default("phone"):
                attrs["phone"] = profile.phone or (user.phone if user else "")
            if _needs_default("email"):
                attrs["email"] = profile.email or (user.email if user else "")
            if _needs_default("city") and profile.city:
                attrs["city"] = profile.city
            if _needs_default("state") and profile.state:
                attrs["state"] = profile.state
            if _needs_default("address") and profile.address:
                attrs["address"] = profile.address
            if _needs_default("pincode") and profile.pincode:
                attrs["pincode"] = profile.pincode
            if _needs_default("provider_type") and profile.category:
                cat_norm = str(profile.category).strip().lower()
                if cat_norm in ("architect", "contractor", "interior", "paint", "civil", "plumbing", "electrical", "pest_control", "venue_rental", "packers_movers"):
                    attrs["provider_type"] = cat_norm
                elif cat_norm in ("packers_and_movers", "packers", "movers", "packers_&_movers"):
                    attrs["provider_type"] = "packers_movers"
                else:
                    attrs["provider_type"] = profile.category
            if _needs_default("services_offered") and profile.services_offered:
                attrs["services_offered"] = profile.services_offered
            if _needs_default("price_starting") and profile.price_starting:
                attrs["price_starting"] = profile.price_starting
            if _needs_default("price_unit") and profile.price_unit:
                attrs["price_unit"] = profile.price_unit
            if _needs_default("description") and profile.about:
                attrs["description"] = profile.about
            if _needs_default("business_start_time") and profile.business_start_time:
                attrs["business_start_time"] = profile.business_start_time
            if _needs_default("business_end_time") and profile.business_end_time:
                attrs["business_end_time"] = profile.business_end_time
            if _needs_default("working_hours") and profile.working_hours:
                attrs["working_hours"] = profile.working_hours

        # Fallback defaults
        if _needs_default("business_name"):
            attrs["business_name"] = getattr(user, "name", "") or "Service Partner"
        if _needs_default("contact_person"):
            attrs["contact_person"] = getattr(user, "name", "") or "Partner"
        if _needs_default("phone"):
            attrs["phone"] = getattr(user, "phone", "") or ""
        if _needs_default("city"):
            attrs["city"] = getattr(profile, "city", "") or "Bhubaneswar"
        if _needs_default("provider_type"):
            raw_pt = str(profile.category).strip().lower() if profile and profile.category else ServiceCategory.GENERAL
            if raw_pt in ("packers_movers", "packers_and_movers", "packers", "movers", "packers_&_movers"):
                attrs["provider_type"] = "packers_movers"
            else:
                attrs["provider_type"] = raw_pt

        # Boundary check on guest capacity and advance booking %
        min_cap = attrs.get("guest_capacity_min")
        max_cap = attrs.get("guest_capacity_max")
        if min_cap is not None and max_cap is not None and min_cap > max_cap:
            raise serializers.ValidationError({
                "guest_capacity_min": "guest_capacity_min cannot be greater than guest_capacity_max."
            })
        adv_pct = attrs.get("advance_booking_percentage")
        if adv_pct is not None and (adv_pct < 0 or adv_pct > 100):
            raise serializers.ValidationError({
                "advance_booking_percentage": "Advance booking percentage must be between 0% and 100%."
            })

        # Enforce Hall Inventory Lock: Paid listings cannot add extra halls beyond approved allowance
        if self.instance and self.instance.pk:
            is_paid = (
                self.instance.payment_status == ListingPaymentStatus.PAID
                or self.instance.status == ServiceListingStatus.ACTIVE
            )
            spaces_data = getattr(self, "_parsed_spaces", None)
            if is_paid and spaces_data is not None:
                existing_count = self.instance.spaces.count()
                req_user = self.context.get("request").user if (self.context.get("request") and hasattr(self.context.get("request"), "user")) else None
                is_admin = bool(
                    req_user
                    and (
                        req_user.is_superuser
                        or req_user.is_staff
                        or getattr(req_user, "is_admin", False)
                        or getattr(req_user, "role", "") == "ADMIN"
                    )
                )
                if not is_admin and existing_count > 0 and len(spaces_data) > existing_count:
                    raise serializers.ValidationError({
                        "spaces": f"Cannot add additional halls to an active paid listing (paid inventory allowance: {existing_count} halls). Please contact Admin to upgrade your venue package."
                    })

        return attrs

    def create(self, validated_data):
        spaces_data = getattr(self, "_parsed_spaces", None)
        listing = super().create(validated_data)
        if spaces_data:
            created_spaces = []
            total_sqft = 0
            for s in spaces_data:
                s_copy = dict(s)
                s_copy.pop("id", None)
                total_sqft += int(s_copy.get("area_sqft") or 0)
                sp_obj = VenueHallSpace.objects.create(listing=listing, **s_copy)
                created_spaces.append(sp_obj)

            if (not listing.price_starting or listing.price_starting == 0) and created_spaces:
                non_zero = [s.price for s in created_spaces if s.price and s.price > 0]
                if non_zero:
                    listing.price_starting = min(non_zero)
                    listing.save(update_fields=["price_starting"])
        elif listing.provider_type in ("mandap", "convention_hall", "event_space") or listing.venue_tier:
            # Auto-initialize default primary space for venue/mandap listing if omitted by creator
            tier = listing.venue_tier or "premium"
            default_sqft = 3000
            default_price = listing.price_starting if (listing.price_starting and listing.price_starting > 0) else Decimal("50000.00")
            name = "Main Mandap" if listing.provider_type == "mandap" else "Main Hall"
            VenueHallSpace.objects.create(
                listing=listing,
                name=name,
                space_type="mandap" if listing.provider_type == "mandap" else "banquet",
                area_sqft=default_sqft,
                price=default_price,
                time_slot="10-1, 6-11",
                time_slots=["10-1", "6-11"],
                guest_capacity_min=50,
                guest_capacity_max=500,
            )
            if not listing.price_starting or listing.price_starting == 0:
                listing.price_starting = default_price
                listing.save(update_fields=["price_starting"])
        return listing

    def update(self, instance, validated_data):
        spaces_data = getattr(self, "_parsed_spaces", None)
        listing = super().update(instance, validated_data)
        if spaces_data is not None:
            existing_spaces = list(instance.spaces.all().order_by("id"))
            updated_spaces = []
            for idx, s in enumerate(spaces_data):
                s_copy = dict(s)
                s_id = s_copy.pop("id", None)
                matched_obj = None
                if s_id:
                    matched_obj = next((sp for sp in existing_spaces if sp.id == s_id), None)
                elif idx < len(existing_spaces):
                    matched_obj = existing_spaces[idx]

                if matched_obj:
                    for k, v in s_copy.items():
                        setattr(matched_obj, k, v)
                    matched_obj.save()
                    updated_spaces.append(matched_obj)
                else:
                    new_sp = VenueHallSpace.objects.create(listing=instance, **s_copy)
                    updated_spaces.append(new_sp)

            # Clean up any removed spaces if fewer sent
            if len(spaces_data) < len(existing_spaces):
                kept_ids = {sp.id for sp in updated_spaces}
                omitted_spaces = instance.spaces.exclude(id__in=kept_ids)
                for sp in omitted_spaces:
                    if sp.bookings.exists() or sp.multi_space_bookings.exists():
                        sp.is_active = False
                        sp.save(update_fields=["is_active"])
                    else:
                        sp.delete()

            if updated_spaces:
                non_zero = [s.price for s in updated_spaces if s.price and s.price > 0]
                if non_zero:
                    listing.price_starting = min(non_zero)
                    listing.save(update_fields=["price_starting"])
        return listing


class AdminServiceListingApprovalSerializer(serializers.Serializer):
    """Admin approval, plan override, rejection, or revision request of a service listing."""
    action = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True)
    rejection_reason = serializers.CharField(required=False, allow_blank=True)
    admin_notes = serializers.CharField(required=False, allow_blank=True)
    admin_feedback = serializers.JSONField(required=False)
    listing_duration_days = serializers.IntegerField(required=False)
    override_plan_id = serializers.IntegerField(required=False, allow_null=True)
    override_plan_name = serializers.CharField(required=False, allow_blank=True)
    override_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False, allow_null=True)
    override_reason = serializers.CharField(required=False, allow_blank=True)
    override_duration_days = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    remove_override = serializers.BooleanField(required=False, default=False)

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)
        if "rejectionReason" in data and "rejection_reason" not in data:
            data["rejection_reason"] = data.pop("rejectionReason")
        if "adminNotes" in data and "admin_notes" not in data:
            data["admin_notes"] = data.pop("adminNotes")
        if "adminFeedback" in data and "admin_feedback" not in data:
            data["admin_feedback"] = data.pop("adminFeedback")
        elif "feedback" in data and "admin_feedback" not in data:
            data["admin_feedback"] = data.pop("feedback")
        elif "remarks" in data and "admin_feedback" not in data:
            data["admin_feedback"] = data.pop("remarks")
        if "listingDurationDays" in data and "listing_duration_days" not in data:
            data["listing_duration_days"] = data.pop("listingDurationDays")
        if "overridePlanId" in data and "override_plan_id" not in data:
            data["override_plan_id"] = data.pop("overridePlanId")
        elif "override_plan" in data and "override_plan_id" not in data:
            data["override_plan_id"] = data.pop("override_plan")
        if "overridePlanName" in data and "override_plan_name" not in data:
            data["override_plan_name"] = data.pop("overridePlanName")
        if "overridePrice" in data and "override_price" not in data:
            data["override_price"] = data.pop("overridePrice")
        if "overrideReason" in data and "override_reason" not in data:
            data["override_reason"] = data.pop("overrideReason")
        if "overrideDurationDays" in data and "override_duration_days" not in data:
            data["override_duration_days"] = data.pop("overrideDurationDays")
        if "removeOverride" in data and "remove_override" not in data:
            data["remove_override"] = data.pop("removeOverride")
        return super().to_internal_value(data)


class AdminVenueListingGeneratePaymentSerializer(serializers.Serializer):
    """Admin generates custom payment link for a venue listing."""
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=True)
    listing_duration_days = serializers.IntegerField(required=False, default=60)
    note = serializers.CharField(required=False, allow_blank=True)

    def to_internal_value(self, data):
        data = safe_copy_request_data(data)
        if "listing_fee_amount" in data and "amount" not in data:
            data["amount"] = data["listing_fee_amount"]
        elif "listingFeeAmount" in data and "amount" not in data:
            data["amount"] = data["listingFeeAmount"]
        if "listingDurationDays" in data and "listing_duration_days" not in data:
            data["listing_duration_days"] = data.pop("listingDurationDays")
        if "notes" in data and "note" not in data:
            data["note"] = data.pop("notes")
        return super().to_internal_value(data)


class ServiceBoostPlanSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    plan_id = serializers.IntegerField(required=False)
    name = serializers.CharField()
    duration_days = serializers.IntegerField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    badge_text = serializers.CharField(default="Featured")
    features = serializers.ListField(child=serializers.CharField(), default=list)
    is_popular = serializers.BooleanField(default=False)
    is_active = serializers.BooleanField(default=True)
    display_order = serializers.IntegerField(default=1)
    role_type = serializers.CharField(default="SERVICE_PROVIDER")


class ServiceBoostInitiateSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    planId = serializers.IntegerField(required=False, allow_null=True)
    duration_days = serializers.IntegerField(required=False, min_value=1, default=None)
    durationDays = serializers.IntegerField(required=False, min_value=1)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=None)


class ServiceBoostVerifySerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(required=False, allow_blank=True)
    razorpayOrderId = serializers.CharField(required=False, allow_blank=True)
    razorpay_payment_id = serializers.CharField(required=False, allow_blank=True)
    razorpayPaymentId = serializers.CharField(required=False, allow_blank=True)
    razorpay_signature = serializers.CharField(required=False, allow_blank=True)
    razorpaySignature = serializers.CharField(required=False, allow_blank=True)
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    duration_days = serializers.IntegerField(required=False, default=7)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=None)


class ServiceProviderReviewSerializer(serializers.ModelSerializer):
    """Public representation of a verified service provider review."""
    providerId = serializers.IntegerField(source="provider.id", read_only=True)
    providerName = serializers.CharField(source="provider.business_name", read_only=True)
    customerId = serializers.IntegerField(source="customer.id", read_only=True)
    customerName = serializers.SerializerMethodField()
    customerRole = serializers.SerializerMethodField()
    bookingId = serializers.SerializerMethodField()
    venueSpaceId = serializers.IntegerField(source="venue_space.id", read_only=True, allow_null=True)
    venueSpaceName = serializers.CharField(source="venue_space.name", read_only=True, allow_null=True)
    serviceListingId = serializers.IntegerField(source="service_listing.id", read_only=True, allow_null=True)
    qualityRating = serializers.IntegerField(source="quality_rating", read_only=True)
    punctualityRating = serializers.IntegerField(source="punctuality_rating", read_only=True)
    pricingRating = serializers.IntegerField(source="pricing_rating", read_only=True)
    isVerifiedConsumer = serializers.BooleanField(source="is_verified_consumer", read_only=True)
    isApproved = serializers.BooleanField(source="is_approved", read_only=True)
    isEdited = serializers.BooleanField(source="is_edited", read_only=True)
    editedAt = serializers.DateTimeField(source="edited_at", read_only=True)
    isDisputed = serializers.BooleanField(source="is_disputed", read_only=True)
    disputeStatus = serializers.CharField(source="dispute_status", read_only=True)
    disputeReason = serializers.CharField(source="dispute_reason", read_only=True)
    disputeDetails = serializers.CharField(source="dispute_details", read_only=True)
    disputedAt = serializers.DateTimeField(source="disputed_at", read_only=True)
    providerReply = serializers.CharField(source="provider_reply", read_only=True)
    providerRepliedAt = serializers.DateTimeField(source="provider_replied_at", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = ServiceProviderReview
        fields = [
            "id",
            "providerId",
            "providerName",
            "customerId",
            "customerName",
            "customerRole",
            "bookingId",
            "venueSpaceId",
            "venueSpaceName",
            "serviceListingId",
            "category",
            "subcategory",
            "service_type",
            "rating",
            "qualityRating",
            "punctualityRating",
            "pricingRating",
            "title",
            "comment",
            "images",
            "isVerifiedConsumer",
            "isApproved",
            "isEdited",
            "editedAt",
            "isDisputed",
            "disputeStatus",
            "disputeReason",
            "disputeDetails",
            "disputedAt",
            "providerReply",
            "providerRepliedAt",
            "createdAt",
        ]

    def get_customerName(self, obj):
        name = getattr(obj.customer, "name", "") or getattr(obj.customer, "username", "") or "Verified Client"
        return name

    def get_customerRole(self, obj):
        return getattr(obj.customer, "role", "BUYER")

    def get_bookingId(self, obj):
        return obj.booking.booking_id if obj.booking else None


class ServiceProviderReviewCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for submitting a review by a verified customer who booked a service.
    Accepts booking_id / bookingId, rating (1.0 - 5.0), sub-ratings, title, comment, images.
    """
    bookingId = serializers.CharField(required=False, write_only=True, allow_blank=True)
    booking_id = serializers.CharField(required=False, write_only=True, allow_blank=True)
    rating = serializers.DecimalField(max_digits=2, decimal_places=1, min_value=Decimal("1.0"), max_value=Decimal("5.0"))
    qualityRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)
    punctualityRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)
    pricingRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)

    class Meta:
        model = ServiceProviderReview
        fields = [
            "bookingId",
            "booking_id",
            "rating",
            "qualityRating",
            "punctualityRating",
            "pricingRating",
            "quality_rating",
            "punctuality_rating",
            "pricing_rating",
            "title",
            "comment",
            "images",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            raise serializers.ValidationError({"detail": "Authentication required to submit a review."})

        # 1. Staff Guard: CITY_NEST_AGENT and ADMIN are excluded from leaving customer reviews
        user_role = str(getattr(user, "role", "")).upper()
        if user_role in ("CITY_NEST_AGENT", "CITYNESTAGENT", "FIELD_AGENT"):
            raise serializers.ValidationError({
                "detail": "CityNest Agents are internal platform staff and cannot submit customer reviews."
            })
        if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False) or user_role == "ADMIN":
            raise serializers.ValidationError({
                "detail": "Administrators cannot post customer reviews."
            })

        provider = self.context.get("provider")
        if not provider:
            raise serializers.ValidationError({"detail": "Service provider not specified."})

        # 2. Self-Review Guard: Provider cannot review their own profile
        if provider.user_id == user.id:
            raise serializers.ValidationError({
                "detail": "You cannot review your own service provider profile."
            })

        # 3. Find and validate qualifying completed/confirmed booking
        b_identifier = attrs.pop("bookingId", None) or attrs.pop("booking_id", None)
        booking = None
        if b_identifier:
            if str(b_identifier).isdigit():
                booking = ServiceBooking.objects.filter(pk=int(b_identifier)).first()
            if not booking:
                booking = ServiceBooking.objects.filter(booking_id=str(b_identifier).strip()).first()
            if not booking:
                raise serializers.ValidationError({"bookingId": f"Service booking '{b_identifier}' not found."})
            if booking.customer_id != user.id:
                raise serializers.ValidationError({"bookingId": "This booking does not belong to your account."})
            if booking.provider_id != provider.id:
                raise serializers.ValidationError({"bookingId": "This booking is for a different service provider."})
        else:
            # Auto-resolve customer's latest eligible booking for this provider
            booking = ServiceBooking.objects.filter(
                customer=user,
                provider=provider,
                status__in=[BookingStatus.COMPLETED, BookingStatus.CONFIRMED],
                review__isnull=True,
            ).order_by("-created_at").first()

        if not booking:
            raise serializers.ValidationError({
                "detail": "Only customers who have booked and completed a service with this provider can leave a review."
            })

        # Verify booking status is completed or confirmed
        if booking.status not in (BookingStatus.COMPLETED, BookingStatus.CONFIRMED):
            raise serializers.ValidationError({
                "detail": f"You can only review services that have been confirmed or completed (current booking status: '{booking.get_status_display()}')."
            })

        # Check for duplicate review
        if hasattr(booking, "review") and booking.review is not None:
            raise serializers.ValidationError({
                "detail": f"This service booking ({booking.booking_id}) has already been reviewed."
            })

        attrs["booking"] = booking
        attrs["provider"] = provider
        attrs["customer"] = user

        # Map camelCase sub-ratings if provided
        if "qualityRating" in attrs and "quality_rating" not in attrs:
            attrs["quality_rating"] = attrs.pop("qualityRating")
        if "punctualityRating" in attrs and "punctuality_rating" not in attrs:
            attrs["punctuality_rating"] = attrs.pop("punctualityRating")
        if "pricingRating" in attrs and "pricing_rating" not in attrs:
            attrs["pricing_rating"] = attrs.pop("pricingRating")

        # Auto-populate Category & Sub-category from booking
        attrs["service_listing"] = booking.service_listing
        attrs["venue_space"] = booking.venue_space

        # Determine category
        cat = booking.provider.category or "general"
        if booking.service_listing and booking.service_listing.provider_type:
            cat = booking.service_listing.provider_type
        attrs["category"] = cat

        # Determine subcategory
        subcat = ""
        if booking.venue_space and booking.venue_space.space_type:
            subcat = booking.venue_space.space_type
        elif booking.service_listing and booking.service_listing.provider_type:
            subcat = booking.service_listing.provider_type
        elif cat in ("venue_rental", "VENUE_HALL"):
            subcat = "banquet"
        else:
            subcat = cat
        attrs["subcategory"] = subcat

        # Service type readable title
        attrs["service_type"] = booking.service_type or (booking.service_listing.title if booking.service_listing else (booking.provider.get_category_display() if hasattr(booking.provider, "get_category_display") else cat))

        return attrs

    def create(self, validated_data):
        review = ServiceProviderReview.objects.create(**validated_data)
        # Recalculate provider profile aggregate rating
        review.provider.recalculate_rating()
        return review


class ServiceProviderReviewUpdateSerializer(serializers.ModelSerializer):
    """Customer update serializer for their own review."""
    rating = serializers.DecimalField(max_digits=2, decimal_places=1, min_value=Decimal("1.0"), max_value=Decimal("5.0"), required=False)
    qualityRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)
    punctualityRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)
    pricingRating = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=5, write_only=True)

    class Meta:
        model = ServiceProviderReview
        fields = [
            "rating",
            "qualityRating",
            "punctualityRating",
            "pricingRating",
            "quality_rating",
            "punctuality_rating",
            "pricing_rating",
            "title",
            "comment",
            "images",
        ]

    def update(self, instance, validated_data):
        if "qualityRating" in validated_data and "quality_rating" not in validated_data:
            validated_data["quality_rating"] = validated_data.pop("qualityRating")
        if "punctualityRating" in validated_data and "punctuality_rating" not in validated_data:
            validated_data["punctuality_rating"] = validated_data.pop("punctualityRating")
        if "pricingRating" in validated_data and "pricing_rating" not in validated_data:
            validated_data["pricing_rating"] = validated_data.pop("pricingRating")

        review = super().update(instance, validated_data)
        review.provider.recalculate_rating()
        return review


class ServiceProviderReviewReplySerializer(serializers.Serializer):
    """Provider response to a customer review."""
    reply = serializers.CharField(required=True, min_length=2)


class ServiceProviderReviewDisputeSerializer(serializers.Serializer):
    """Provider dispute / flagging of an unfair or fraudulent review."""
    reason = serializers.ChoiceField(
        choices=[
            ("inappropriate_language", "Abusive or Inappropriate Language"),
            ("fake_customer", "Did Not Take / Receive This Service"),
            ("extortion_or_blackmail", "Extortion or Malicious Blackmail"),
            ("unrelated_service", "Review Unrelated to the Provided Service"),
            ("other", "Other Policy Violation"),
        ],
        required=True,
    )
    details = serializers.CharField(
        required=True,
        min_length=10,
        max_length=1000,
        help_text="Detailed explanation and context why this review is disputed",
    )


class ProviderReviewSummarySerializer(serializers.Serializer):
    """Review metrics, star distribution, and per-subcategory breakdown."""
    averageRating = serializers.FloatField()
    weightedRating = serializers.FloatField(required=False)
    totalReviews = serializers.IntegerField()
    ratingBreakdown = serializers.DictField()
    subcategoryBreakdown = serializers.DictField()








class ProviderServiceListingEditRequestCreateSerializer(serializers.Serializer):
    """
    Serializer to accept and validate proposed changes for an edit request on an approved/active listing.
    """
    provider_notes = serializers.CharField(required=False, allow_blank=True)
    providerNotes = serializers.CharField(required=False, allow_blank=True)
    proposed_business_image = serializers.ImageField(required=False, allow_null=True)
    business_image = serializers.ImageField(required=False, allow_null=True)
    businessImage = serializers.ImageField(required=False, allow_null=True)

    # Category guardrail
    provider_type = serializers.CharField(required=False, allow_blank=True)
    providerType = serializers.CharField(required=False, allow_blank=True)

    # Editable listing fields
    title = serializers.CharField(required=False, allow_blank=True, max_length=255)
    business_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    businessName = serializers.CharField(required=False, allow_blank=True, max_length=255)
    contact_person = serializers.CharField(required=False, allow_blank=True, max_length=150)
    contactPerson = serializers.CharField(required=False, allow_blank=True, max_length=150)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    city = serializers.CharField(required=False, allow_blank=True, max_length=100)
    state = serializers.CharField(required=False, allow_blank=True, max_length=100)
    address = serializers.CharField(required=False, allow_blank=True, max_length=500)
    pincode = serializers.CharField(required=False, allow_blank=True, max_length=10)
    services_offered = serializers.JSONField(required=False)
    servicesOffered = serializers.JSONField(required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    price_starting = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    priceStarting = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    price_unit = serializers.CharField(required=False, allow_blank=True, max_length=50)
    priceUnit = serializers.CharField(required=False, allow_blank=True, max_length=50)
    business_start_time = serializers.TimeField(required=False, allow_null=True)
    businessStartTime = serializers.TimeField(required=False, allow_null=True)
    business_end_time = serializers.TimeField(required=False, allow_null=True)
    businessEndTime = serializers.TimeField(required=False, allow_null=True)
    working_hours = serializers.CharField(required=False, allow_blank=True, max_length=100)
    workingHours = serializers.CharField(required=False, allow_blank=True, max_length=100)
    venue_tier = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=20)
    venueTier = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=20)
    amenities = serializers.JSONField(required=False)
    cancellation_policy = serializers.CharField(required=False, allow_blank=True)
    cancellationPolicy = serializers.CharField(required=False, allow_blank=True)
    guest_capacity_min = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    guestCapacityMin = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    guest_capacity_max = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    guestCapacityMax = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    advance_booking_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"), max_value=Decimal("100.00"), required=False)
    advanceBookingPercentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"), max_value=Decimal("100.00"), required=False)

    # Venue Hall Spaces & Media changes
    spaces = serializers.JSONField(required=False)
    halls = serializers.JSONField(required=False)
    deleted_space_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    deletedSpaceIds = serializers.ListField(child=serializers.IntegerField(), required=False)
    deleted_gallery_image_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    deletedGalleryImageIds = serializers.ListField(child=serializers.IntegerField(), required=False)
    clear_staged_gallery_images = serializers.BooleanField(required=False, default=False)
    clearStagedGalleryImages = serializers.BooleanField(required=False, default=False)
    deleted_staged_gallery_image_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    deletedStagedGalleryImageIds = serializers.ListField(child=serializers.IntegerField(), required=False)

    def validate(self, attrs):
        data = safe_copy_request_data(self.initial_data) if hasattr(self, "initial_data") else attrs
        # Guardrail: category cannot be changed via edit request
        if "provider_type" in data or "providerType" in data:
            raise serializers.ValidationError({
                "provider_type": "Category (provider_type) cannot be changed via edit request. Please create a new listing for a different category."
            })
        tier = data.get("venue_tier") or data.get("venueTier")
        if tier and tier not in [c[0] for c in VenueTier.choices]:
            valid_tiers = ", ".join([c[0] for c in VenueTier.choices])
            raise serializers.ValidationError({"venue_tier": f"Invalid venue tier '{tier}'. Valid choices: {valid_tiers}"})

        # Validate guest capacities on listing
        cap_min = attrs.get("guest_capacity_min") if attrs.get("guest_capacity_min") is not None else attrs.get("guestCapacityMin")
        cap_max = attrs.get("guest_capacity_max") if attrs.get("guest_capacity_max") is not None else attrs.get("guestCapacityMax")
        if cap_min is not None and cap_max is not None and cap_min > cap_max:
            raise serializers.ValidationError({"guest_capacity_min": "Minimum guest capacity cannot exceed maximum guest capacity."})

        # Validate hall spaces payload upfront so approve() cannot crash later
        spaces_val = attrs.get("spaces") if attrs.get("spaces") is not None else attrs.get("halls")
        if spaces_val is not None:
            if not isinstance(spaces_val, list):
                raise serializers.ValidationError({"spaces": "Spaces must be a list of hall objects."})
            for idx, item in enumerate(spaces_val):
                if not isinstance(item, dict):
                    raise serializers.ValidationError({"spaces": f"Space entry at index {idx} must be an object."})
                if "price" in item and item["price"] is not None:
                    try:
                        if Decimal(str(item["price"])) < Decimal("0.00"):
                            raise serializers.ValidationError({"spaces": f"Hall price at index {idx} cannot be negative."})
                    except Exception as exc:
                        if isinstance(exc, serializers.ValidationError):
                            raise
                        raise serializers.ValidationError({"spaces": f"Invalid price value at index {idx}."})
                if "area_sqft" in item and item["area_sqft"] is not None:
                    try:
                        if int(item["area_sqft"]) < 0:
                            raise serializers.ValidationError({"spaces": f"Hall area_sqft at index {idx} cannot be negative."})
                    except (ValueError, TypeError):
                        raise serializers.ValidationError({"spaces": f"Invalid area_sqft at index {idx}."})
                s_min = item.get("guest_capacity_min")
                s_max = item.get("guest_capacity_max")
                if s_min is not None and s_max is not None:
                    try:
                        if int(s_min) < 0 or int(s_max) < 0 or int(s_min) > int(s_max):
                            raise serializers.ValidationError({"spaces": f"Invalid guest capacity range at index {idx}."})
                    except (ValueError, TypeError):
                        raise serializers.ValidationError({"spaces": f"Invalid guest capacity integers at index {idx}."})

        return attrs

    def extract_requested_changes(self):
        """Extracts cleaned dictionary of changes, proposed image, and notes."""
        data = dict(self.validated_data)
        notes = data.pop("provider_notes", "") or data.pop("providerNotes", "")
        proposed_image = (
            data.pop("proposed_business_image", None)
            or data.pop("business_image", None)
            or data.pop("businessImage", None)
        )
        clear_staged = bool(data.pop("clear_staged_gallery_images", False) or data.pop("clearStagedGalleryImages", False))
        deleted_staged_ids = (
            data.pop("deleted_staged_gallery_image_ids", None)
            or data.pop("deletedStagedGalleryImageIds", None)
            or []
        )
        self._media_cleanup = {
            "clear_staged_gallery_images": clear_staged,
            "deleted_staged_gallery_image_ids": deleted_staged_ids,
        }

        field_mapping = {
            "businessName": "business_name",
            "contactPerson": "contact_person",
            "servicesOffered": "services_offered",
            "priceStarting": "price_starting",
            "priceUnit": "price_unit",
            "businessStartTime": "business_start_time",
            "businessEndTime": "business_end_time",
            "workingHours": "working_hours",
            "venueTier": "venue_tier",
            "cancellationPolicy": "cancellation_policy",
            "guestCapacityMin": "guest_capacity_min",
            "guestCapacityMax": "guest_capacity_max",
            "advanceBookingPercentage": "advance_booking_percentage",
            "halls": "spaces",
            "deletedSpaceIds": "deleted_space_ids",
            "deletedGalleryImageIds": "deleted_gallery_image_ids",
        }

        changes = {}
        for k, v in data.items():
            if v is not None:
                std_key = field_mapping.get(k, k)
                if std_key not in ("provider_notes", "providerNotes", "proposed_business_image", "business_image", "businessImage", "provider_type", "providerType"):
                    if hasattr(v, "isoformat"):
                        v = v.isoformat()
                    elif isinstance(v, Decimal):
                        v = str(v)
                    changes[std_key] = v

        return changes, proposed_image, notes


class AdminServiceListingEditReviewSerializer(serializers.Serializer):
    """Admin review (approve, reject, needs_revision, or reset_quota) of a service listing edit request."""
    action = serializers.ChoiceField(
        choices=[
            "approve", "approved", "accept", "accepted",
            "reject", "rejected",
            "needs_revision", "request_revision", "revision",
            "reset_quota", "reset", "restore_quota",
        ]
    )
    admin_remarks = serializers.CharField(required=False, allow_blank=True)
    adminRemarks = serializers.CharField(required=False, allow_blank=True)
    remarks = serializers.CharField(required=False, allow_blank=True)
    revision_notes = serializers.CharField(required=False, allow_blank=True)
    revisionNotes = serializers.CharField(required=False, allow_blank=True)
    approved_changes = serializers.JSONField(required=False)
    approvedChanges = serializers.JSONField(required=False)
    force = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        action = attrs.get("action", "").lower()
        remarks = (
            attrs.get("admin_remarks")
            or attrs.get("adminRemarks")
            or attrs.get("remarks")
            or attrs.get("revision_notes")
            or attrs.get("revisionNotes")
            or ""
        )
        attrs["admin_remarks"] = remarks.strip()
        attrs["revision_notes"] = (attrs.get("revision_notes") or attrs.get("revisionNotes") or remarks).strip()
        if action in ("reject", "rejected") and not attrs["admin_remarks"]:
            raise serializers.ValidationError({
                "admin_remarks": "Admin remark/reason is required when rejecting an edit request."
            })
        if action in ("needs_revision", "request_revision", "revision") and not attrs["revision_notes"]:
            raise serializers.ValidationError({
                "revision_notes": "Revision notes are required when requesting revisions on an edit request."
            })
        return attrs
