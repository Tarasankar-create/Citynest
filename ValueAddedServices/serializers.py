from decimal import Decimal
from rest_framework import serializers
from Configuration.models import RentAgreementServiceConfig
from .models import RentAgreementRequest, RentAgreementStatus, InsurancePolicy, ServiceRequest


class RentAgreementRequestSerializer(serializers.ModelSerializer):
    service_id = serializers.PrimaryKeyRelatedField(
        queryset=RentAgreementServiceConfig.objects.filter(status=True),
        source="service",
        required=False,
        allow_null=True,
        write_only=True,
    )
    service_description = serializers.CharField(source="service.description", read_only=True, default="")
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    expert_name = serializers.CharField(source="assigned_expert.name", read_only=True, default="")

    class Meta:
        model = RentAgreementRequest
        fields = [
            "id",
            "agreement_id",
            "user",
            "service",
            "service_id",
            "service_name",
            "service_description",
            "name",
            "email",
            "phone_number",
            "terms_accepted",
            "request_callback",
            "status",
            "status_display",
            "assigned_expert",
            "expert_name",
            "admin_notes",
            "agreement_pdf",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "agreement_id", "user", "created_at", "updated_at"]
        extra_kwargs = {
            "service_name": {"required": False},
            "name": {"required": False},
            "email": {"required": False},
            "phone_number": {"required": False},
        }

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))

        if "service" in data_dict and "service_id" not in data_dict:
            data_dict["service_id"] = data_dict["service"]

        if not data_dict.get("name"):
            name_val = data_dict.get("fullName") or data_dict.get("full_name") or ""
            if name_val:
                data_dict["name"] = str(name_val).strip()

        if not data_dict.get("phone_number"):
            phone_val = (
                data_dict.get("phone")
                or data_dict.get("phoneNumber")
                or data_dict.get("mobile")
                or data_dict.get("mobile_number")
                or data_dict.get("mobileNumber")
                or ""
            )
            if phone_val:
                data_dict["phone_number"] = str(phone_val).strip()

        if "terms_accepted" not in data_dict:
            for alias in ("accept_terms", "accepted_terms", "termsAccepted", "acceptTerms"):
                if alias in data_dict:
                    data_dict["terms_accepted"] = data_dict[alias]
                    break

        if "request_callback" not in data_dict:
            for alias in (
                "requestCallback",
                "isCallback",
                "is_callback",
                "request_a_callback",
                "requestACallback",
                "callback",
            ):
                if alias in data_dict:
                    data_dict["request_callback"] = data_dict[alias]
                    break

        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False) and not self.instance:
            if not data_dict.get("name"):
                data_dict["name"] = getattr(user, "name", "") or ""
            if not data_dict.get("email"):
                data_dict["email"] = getattr(user, "email", "") or ""
            if not data_dict.get("phone_number"):
                data_dict["phone_number"] = getattr(user, "mobile_number", "") or ""

        return super().to_internal_value(data_dict)

    def validate(self, attrs):
        if self.instance:
            return attrs

        service = attrs.get("service")
        if not service:
            raise serializers.ValidationError({"service": "Please select an active rent agreement service."})

        attrs["service_name"] = service.service_name

        if not attrs.get("name"):
            raise serializers.ValidationError({"name": "Name is required."})
        if not attrs.get("email"):
            raise serializers.ValidationError({"email": "Email is required."})
        if not attrs.get("phone_number"):
            raise serializers.ValidationError({"phone_number": "Phone number is required."})
        if not attrs.get("terms_accepted"):
            raise serializers.ValidationError({"terms_accepted": "You must accept the terms and conditions."})

        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False):
            if RentAgreementRequest.objects.filter(
                user=user,
                service=service,
                status=RentAgreementStatus.PENDING,
            ).exists():
                raise serializers.ValidationError(
                    {"service": "You already have a pending request for this rent agreement service."}
                )

        return attrs


class InsurancePolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = InsurancePolicy
        fields = "__all__"


class ServiceRequestSerializer(serializers.ModelSerializer):
    service_type_display = serializers.CharField(source="get_service_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    expert_name = serializers.CharField(source="assigned_expert.name", read_only=True)

    # Frontend aliases (read-only)
    name = serializers.CharField(source="client_name", read_only=True)
    phone = serializers.CharField(source="client_mobile", read_only=True)
    email = serializers.CharField(source="client_email", read_only=True)
    company = serializers.CharField(source="company_name", read_only=True)
    experience = serializers.CharField(source="experience_years", read_only=True)
    message = serializers.CharField(source="description", read_only=True)
    desc = serializers.CharField(source="description", read_only=True)
    property_age = serializers.SerializerMethodField(read_only=True)
    coverage = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ServiceRequest
        fields = "__all__"
        read_only_fields = ["id", "request_id", "user", "created_at", "updated_at"]

    def get_property_age(self, obj):
        if isinstance(obj.parameters, dict):
            return obj.parameters.get("property_age") or obj.parameters.get("propertyAge") or ""
        return ""

    def get_coverage(self, obj):
        if isinstance(obj.parameters, dict):
            return obj.parameters.get("coverage") or obj.parameters.get("coverageAmount") or ""
        return ""


class ServiceRequestCreateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    phone = serializers.CharField(required=False, write_only=True)
    email = serializers.EmailField(required=False, allow_blank=True, write_only=True)
    company = serializers.CharField(required=False, allow_blank=True, write_only=True)
    partnerType = serializers.CharField(required=False, allow_blank=True, write_only=True)
    experience = serializers.CharField(required=False, allow_blank=True, write_only=True)
    message = serializers.CharField(required=False, allow_blank=True, write_only=True)
    desc = serializers.CharField(required=False, allow_blank=True, write_only=True)
    propertyType = serializers.CharField(required=False, allow_blank=True, write_only=True)
    propertyAge = serializers.CharField(required=False, allow_blank=True, write_only=True)
    coverage = serializers.CharField(required=False, allow_blank=True, write_only=True)
    providerName = serializers.CharField(required=False, allow_blank=True, write_only=True)
    providerId = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    planName = serializers.CharField(required=False, allow_blank=True, write_only=True)
    listingType = serializers.CharField(required=False, allow_blank=True, write_only=True)
    listing_type = serializers.CharField(required=False, allow_blank=True, write_only=True)
    purpose = serializers.CharField(required=False, allow_blank=True, write_only=True)
    expectedPrice = serializers.CharField(required=False, allow_blank=True, write_only=True)
    expected_price = serializers.CharField(required=False, allow_blank=True, write_only=True)
    bhk = serializers.CharField(required=False, allow_blank=True, write_only=True)
    furnishing = serializers.CharField(required=False, allow_blank=True, write_only=True)

    class Meta:
        model = ServiceRequest
        exclude = ["request_id", "user", "status", "assigned_expert", "expert_notes", "report_file"]
        extra_kwargs = {
            "client_name": {"required": False},
            "client_mobile": {"required": False},
            "service_type": {"required": False},
        }

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))

        # Map frontend field aliases to model fields
        if not data_dict.get("client_name"):
            name_val = (
                data_dict.get("name")
                or data_dict.get("fullName")
                or data_dict.get("fullname")
                or data_dict.get("full_name")
                or ""
            )
            if name_val:
                data_dict["client_name"] = str(name_val).strip()

        if not data_dict.get("client_mobile"):
            phone_val = (
                data_dict.get("phone")
                or data_dict.get("phoneNumber")
                or data_dict.get("phone_number")
                or data_dict.get("mobile")
                or data_dict.get("mobileNumber")
                or data_dict.get("mobile_number")
                or ""
            )
            if phone_val:
                data_dict["client_mobile"] = str(phone_val).strip()

        if not data_dict.get("client_email"):
            email_val = (
                data_dict.get("email")
                or data_dict.get("emailAddress")
                or data_dict.get("email_address")
                or ""
            )
            if email_val:
                data_dict["client_email"] = str(email_val).strip()

        if "company" in data_dict and not data_dict.get("company_name"):
            data_dict["company_name"] = str(data_dict["company"]).strip()

        if "partnerType" in data_dict:
            pt = str(data_dict["partnerType"]).strip()
            data_dict["partner_type"] = pt
            if not data_dict.get("sub_service_type"):
                data_dict["sub_service_type"] = pt

        if "experience" in data_dict and not data_dict.get("experience_years"):
            data_dict["experience_years"] = str(data_dict["experience"]).strip()

        if not data_dict.get("description"):
            msg_val = (
                data_dict.get("description")
                or data_dict.get("desc")
                or data_dict.get("message")
                or data_dict.get("details")
                or data_dict.get("describe_your_legal_requires")
                or data_dict.get("describeYourLegalRequires")
                or data_dict.get("legal_requirement")
                or data_dict.get("legalRequirement")
                or data_dict.get("legal_requirements")
                or data_dict.get("requirement")
                or ""
            )
            if msg_val:
                data_dict["description"] = str(msg_val).strip()

        # Property type mapping
        if not data_dict.get("property_type") and data_dict.get("propertyType"):
            data_dict["property_type"] = str(data_dict["propertyType"]).strip()

        # City default
        if not data_dict.get("city"):
            data_dict["city"] = "Bhubaneswar"

        # Listing type / purpose detection
        listing_type_val = (
            data_dict.get("listing_type")
            or data_dict.get("listingType")
            or data_dict.get("purpose")
            or ""
        )
        listing_type_clean = str(listing_type_val).strip().title() if listing_type_val else ""

        # Service type inference & normalization
        raw_st = data_dict.get("service_type")
        raw_st_str = str(raw_st or "").strip().lower().replace("-", "_").replace(" ", "_")

        if raw_st_str in ("property_listing", "property_listings", "propertylisting", "propertylistings"):
            data_dict["service_type"] = "PROPERTY_LISTING"
        elif raw_st_str in ("sell_or_rent", "sell_and_rent", "sell_rent", "sellorrent", "sell", "sale", "resale", "rent", "rental", "lease", "to_let", "to_letting"):
            data_dict["service_type"] = "SELL_OR_RENT"
            if not listing_type_clean:
                if raw_st_str in ("sell", "sale", "resale"):
                    listing_type_clean = "Sell"
                elif raw_st_str in ("rent", "rental", "lease", "to_let", "to_letting"):
                    listing_type_clean = "Rent"
                else:
                    listing_type_clean = "Sell or Rent"
        elif raw_st:
            data_dict["service_type"] = str(raw_st).strip().upper()
        elif self.context.get("is_property_listing") or "listing" in str(data_dict.get("sub_service_type", "")).lower() or listing_type_clean:
            data_dict["service_type"] = "PROPERTY_LISTING"
        elif self.context.get("is_insurance") or "insurance" in str(data_dict.get("sub_service_type", "")).lower() or "propertyAge" in data_dict or "property_age" in data_dict or "coverage" in data_dict:
            data_dict["service_type"] = "INSURANCE_QUOTE"
        elif self.context.get("is_valuation") or "valuation" in str(data_dict.get("sub_service_type", "")).lower() or "valuation" in str(data_dict.get("description", "")).lower():
            data_dict["service_type"] = "PROPERTY_VALUATION"
        elif self.context.get("is_plan_approval") or "plan" in str(data_dict.get("sub_service_type", "")).lower():
            data_dict["service_type"] = "PLAN_APPROVAL"
        elif self.context.get("is_legal"):
            data_dict["service_type"] = "LEGAL_SERVICES"
        elif "partnerType" in data_dict or "company" in data_dict or self.context.get("is_partner_for_sale"):
            data_dict["service_type"] = "PARTNER_FOR_SALE"
        elif "propertyType" in data_dict or data_dict.get("property_type"):
            data_dict["service_type"] = "PLAN_APPROVAL"
        else:
            data_dict["service_type"] = "LEGAL_SERVICES" if "legal" in str(data_dict.get("description", "")).lower() else "PARTNER_FOR_SALE"

        # Sub-service type default
        if data_dict["service_type"] in ("PROPERTY_LISTING", "SELL_OR_RENT") and not data_dict.get("sub_service_type"):
            if listing_type_clean:
                data_dict["sub_service_type"] = listing_type_clean
            else:
                data_dict["sub_service_type"] = "Sell or Rent"
        elif data_dict["service_type"] == "INSURANCE_QUOTE" and not data_dict.get("sub_service_type"):
            prov = data_dict.get("providerName") or data_dict.get("provider_name") or data_dict.get("shortName") or "Property Insurance"
            data_dict["sub_service_type"] = f"{prov} - Free Quote"
        elif data_dict["service_type"] == "LEGAL_SERVICES" and not data_dict.get("sub_service_type"):
            data_dict["sub_service_type"] = "Book a Free Consultation"
        elif data_dict["service_type"] == "PLAN_APPROVAL" and not data_dict.get("sub_service_type"):
            data_dict["sub_service_type"] = data_dict.get("property_type") or "Building Plan Approval"
        elif data_dict["service_type"] == "PROPERTY_VALUATION" and not data_dict.get("sub_service_type"):
            data_dict["sub_service_type"] = "Request a Free Valuation"

        # Budget mapping if expectedPrice is provided
        if not data_dict.get("estimated_budget"):
            exp_pr = data_dict.get("expectedPrice") or data_dict.get("expected_price") or data_dict.get("price")
            if exp_pr:
                try:
                    data_dict["estimated_budget"] = float(str(exp_pr).replace(",", "").strip())
                except (ValueError, TypeError):
                    pass

        # If parameters dictionary is present or needs augmenting
        params = data_dict.get("parameters") or {}
        if isinstance(params, str):
            import json
            try:
                params = json.loads(params)
            except Exception:
                params = {}
        for extra_key in [
            "company",
            "partnerType",
            "experience",
            "message",
            "isCallback",
            "is_callback",
            "requestCallback",
            "request_callback",
            "propertyType",
            "propertyAge",
            "property_age",
            "coverage",
            "coverageAmount",
            "desc",
            "providerName",
            "provider_name",
            "providerId",
            "provider_id",
            "planName",
            "plan_name",
            "shortName",
            "listingType",
            "listing_type",
            "purpose",
            "expectedPrice",
            "expected_price",
            "bhk",
            "furnishing",
        ]:
            if extra_key in data_dict and extra_key not in params:
                params[extra_key] = data_dict[extra_key]
        if listing_type_clean:
            params["listing_type"] = listing_type_clean
        data_dict["parameters"] = params

        return super().to_internal_value(data_dict)

    def validate(self, attrs):
        if not attrs.get("client_mobile"):
            raise serializers.ValidationError({"phone": ["Phone number is required."]})
        if not attrs.get("client_name"):
            if self.context.get("is_insurance") or attrs.get("service_type") == "INSURANCE_QUOTE":
                attrs["client_name"] = "Insurance Quote Applicant"
            elif self.context.get("is_valuation") or attrs.get("service_type") == "PROPERTY_VALUATION":
                attrs["client_name"] = "Property Valuation Applicant"
            elif self.context.get("is_plan_approval") or attrs.get("service_type") == "PLAN_APPROVAL":
                attrs["client_name"] = "Plan Approval Applicant"
            elif self.context.get("is_legal") or attrs.get("service_type") == "LEGAL_SERVICES":
                attrs["client_name"] = "Legal Consultation Applicant"
            elif attrs.get("service_type") in ("PROPERTY_LISTING", "SELL_OR_RENT"):
                attrs["client_name"] = "Property Listing Applicant"
            else:
                attrs["client_name"] = "Applicant"
        if not attrs.get("city"):
            attrs["city"] = "Bhubaneswar"
        if not attrs.get("service_type"):
            if self.context.get("is_insurance"):
                attrs["service_type"] = "INSURANCE_QUOTE"
            elif self.context.get("is_valuation"):
                attrs["service_type"] = "PROPERTY_VALUATION"
            elif self.context.get("is_plan_approval"):
                attrs["service_type"] = "PLAN_APPROVAL"
            elif self.context.get("is_legal"):
                attrs["service_type"] = "LEGAL_SERVICES"
            elif self.context.get("is_property_listing"):
                attrs["service_type"] = "PROPERTY_LISTING"
            else:
                attrs["service_type"] = "PARTNER_FOR_SALE"
        return attrs

    def create(self, validated_data):
        for field in [
            "name",
            "phone",
            "email",
            "company",
            "partnerType",
            "experience",
            "message",
            "desc",
            "propertyType",
            "propertyAge",
            "coverage",
            "providerName",
            "providerId",
            "planName",
            "requestCallback",
            "request_callback",
            "listingType",
            "listing_type",
            "purpose",
            "expectedPrice",
            "expected_price",
            "bhk",
            "furnishing",
        ]:
            validated_data.pop(field, None)
        return super().create(validated_data)


class InteriorsEstimateCalculatorSerializer(serializers.Serializer):
    bhk_type = serializers.ChoiceField(choices=["1 BHK", "2 BHK", "3 BHK", "4 BHK", "Villa"])
    carpet_area_sqft = serializers.IntegerField(default=1000)
    city_type = serializers.ChoiceField(choices=["Metro", "Tier-1", "Tier-2"], default="Tier-1")
    quality_tier = serializers.ChoiceField(choices=["Budget-Friendly", "Premium", "Luxury"], default="Premium")
    rooms_selected = serializers.ListField(child=serializers.CharField(), required=False, default=list)
