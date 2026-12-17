import json
from decimal import Decimal
from rest_framework import serializers
from CityNest.validators import validate_mobile_number, validate_required_name
from .models import InsuranceProvider, InsuranceQuoteRequest


def safe_copy_request_data(data):
    """
    Safely create a mutable dictionary from request.data (dict, QueryDict, etc.)
    without invoking deepcopy on file descriptors or BufferedRandom objects.
    """
    if hasattr(data, "getlist"):
        # Django QueryDict / MultiValueDict: extract without deepcopying files
        result = {}
        for key in data.keys():
            val_list = data.getlist(key)
            result[key] = val_list if len(val_list) > 1 else (val_list[0] if val_list else None)
        return result
    elif hasattr(data, "copy") and type(data) is dict:
        return data.copy()
    else:
        return dict(data)


def parse_json_or_list(val):
    """
    Parses JSON strings, comma-separated strings, or native lists into a Python list.
    Handles FormData JSON.stringify outputs e.g. '["Home Insurance"]' -> ['Home Insurance'].
    """
    if val is None:
        return []
    if isinstance(val, (list, tuple)):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if not s or s.lower() in ("null", "undefined", "none", "[]"):
            return []
        if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
                elif isinstance(parsed, dict):
                    return [parsed]
            except Exception:
                pass
        if "," in s:
            return [x.strip() for x in s.split(",") if x.strip()]
        return [s]
    return [val]


class InsuranceProviderSerializer(serializers.ModelSerializer):
    # CamelCase aliases for frontend input backward-compatibility (write-only)
    shortName = serializers.CharField(source="short_name", required=False, allow_blank=True, write_only=True)
    subTypes = serializers.ListField(source="sub_types", required=False, default=list, write_only=True)
    claimSettlementRatio = serializers.DecimalField(
        source="claim_settlement_ratio", max_digits=5, decimal_places=2, required=False, write_only=True
    )
    premiumMin = serializers.DecimalField(
        source="premium_min", max_digits=12, decimal_places=2, required=False, write_only=True
    )
    premiumMax = serializers.DecimalField(
        source="premium_max", max_digits=12, decimal_places=2, required=False, write_only=True
    )
    coverageMin = serializers.DecimalField(
        source="coverage_min", max_digits=14, decimal_places=2, required=False, write_only=True
    )
    coverageMax = serializers.DecimalField(
        source="coverage_max", max_digits=14, decimal_places=2, required=False, write_only=True
    )
    longAbout = serializers.CharField(source="long_about", required=False, allow_blank=True, write_only=True)
    coverageTypes = serializers.ListField(source="coverage_types", required=False, default=list, write_only=True)

    class Meta:
        model = InsuranceProvider
        fields = [
            "id",
            "name",
            "slug",
            "short_name",
            "shortName",
            "logo",
            "type",
            "sub_types",
            "subTypes",
            "established",
            "headquarters",
            "claim_settlement_ratio",
            "claimSettlementRatio",
            "premium_min",
            "premiumMin",
            "premium_max",
            "premiumMax",
            "coverage_min",
            "coverageMin",
            "coverage_max",
            "coverageMax",
            "about",
            "long_about",
            "longAbout",
            "verified",
            "featured",
            "is_active",
            "rating",
            "phone",
            "email",
            "website",
            "highlights",
            "plans",
            "coverage_types",
            "coverageTypes",
            "exclusions",
            "awards",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]

    def to_internal_value(self, data):
        cdata = safe_copy_request_data(data)

        # Handle logo:
        # If frontend sends back an existing URL string (e.g. 'http://...', '/media/...'),
        # or literal 'undefined' / 'null' or empty string in a PATCH request,
        # strip it so DRF's ImageField does not reject it as 'not a file' and keeps the existing logo.
        if "logo" in cdata:
            logo_val = cdata["logo"]
            if isinstance(logo_val, str):
                logo_str = logo_val.strip().lower()
                if (
                    logo_val.startswith("http://")
                    or logo_val.startswith("https://")
                    or logo_val.startswith("/media/")
                    or "/insurance/providers/logos/" in logo_val
                    or logo_str in ("null", "undefined", "none")
                ):
                    del cdata["logo"]
                elif logo_str == "":
                    if getattr(self, "partial", False):
                        del cdata["logo"]
                    else:
                        cdata["logo"] = None

        # Parse JSON stringified lists sent via multipart/form-data
        for list_field in (
            "sub_types", "subTypes", "coverage_types", "coverageTypes",
            "highlights", "plans", "exclusions", "awards"
        ):
            if list_field in cdata and isinstance(cdata[list_field], str):
                cdata[list_field] = parse_json_or_list(cdata[list_field])

        # Normalize camelCase aliases to snake_case and sync
        alias_map = {
            "shortName": "short_name",
            "subTypes": "sub_types",
            "claimSettlementRatio": "claim_settlement_ratio",
            "premiumMin": "premium_min",
            "premiumMax": "premium_max",
            "coverageMin": "coverage_min",
            "coverageMax": "coverage_max",
            "longAbout": "long_about",
            "coverageTypes": "coverage_types",
        }
        for camel, snake in alias_map.items():
            if camel in cdata and snake not in cdata:
                cdata[snake] = cdata[camel]
            elif snake in cdata and camel not in cdata:
                cdata[camel] = cdata[snake]

        # Clean empty strings for optional numeric fields
        num_fields = [
            "established", "claim_settlement_ratio", "claimSettlementRatio",
            "premium_min", "premiumMin", "premium_max", "premiumMax",
            "coverage_min", "coverageMin", "coverage_max", "coverageMax", "rating"
        ]
        for nf in num_fields:
            if nf in cdata and cdata[nf] in ("", "null", "undefined"):
                cdata[nf] = None

        return super().to_internal_value(cdata)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["sub_types"] = instance.sub_types or []
        data["claim_settlement_ratio"] = float(instance.claim_settlement_ratio) if instance.claim_settlement_ratio is not None else None
        data["premium_min"] = float(instance.premium_min) if instance.premium_min is not None else None
        data["premium_max"] = float(instance.premium_max) if instance.premium_max is not None else None
        data["coverage_min"] = float(instance.coverage_min) if instance.coverage_min is not None else None
        data["coverage_max"] = float(instance.coverage_max) if instance.coverage_max is not None else None
        data["coverage_types"] = instance.coverage_types or []
        data["highlights"] = instance.highlights or []
        data["plans"] = instance.plans or []
        data["exclusions"] = instance.exclusions or []
        data["awards"] = instance.awards or []
        return data


class InsuranceQuoteRequestSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    provider_short_name = serializers.CharField(source="provider.short_name", read_only=True)

    client_name = serializers.CharField(required=False)
    clientName = serializers.CharField(source="client_name", required=False, write_only=True)
    client_mobile = serializers.CharField(required=False)
    clientMobile = serializers.CharField(source="client_mobile", required=False, write_only=True)
    client_email = serializers.EmailField(required=False, allow_blank=True)
    clientEmail = serializers.EmailField(source="client_email", required=False, allow_blank=True, write_only=True)

    property_type = serializers.CharField(required=False, allow_blank=True)
    propertyType = serializers.CharField(source="property_type", required=False, allow_blank=True, write_only=True)
    property_age = serializers.CharField(required=False, allow_blank=True)
    propertyAge = serializers.CharField(source="property_age", required=False, allow_blank=True, write_only=True)
    coverage_amount = serializers.CharField(required=False, allow_blank=True)
    coverageAmount = serializers.CharField(source="coverage_amount", required=False, allow_blank=True, write_only=True)
    plan_name = serializers.CharField(required=False, allow_blank=True)
    planName = serializers.CharField(source="plan_name", required=False, allow_blank=True, write_only=True)
    request_type = serializers.CharField(required=False)
    requestType = serializers.CharField(source="request_type", required=False, write_only=True)

    providerId = serializers.PrimaryKeyRelatedField(
        source="provider",
        queryset=InsuranceProvider.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )

    class Meta:
        model = InsuranceQuoteRequest
        fields = [
            "id",
            "quote_id",
            "provider",
            "providerId",
            "provider_name",
            "provider_short_name",
            "user",
            "client_name",
            "clientName",
            "client_mobile",
            "clientMobile",
            "client_email",
            "clientEmail",
            "property_type",
            "propertyType",
            "property_age",
            "propertyAge",
            "coverage_amount",
            "coverageAmount",
            "plan_name",
            "planName",
            "request_type",
            "requestType",
            "status",
            "description",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "quote_id", "user", "created_at", "updated_at"]

    def to_internal_value(self, data):
        cdata = safe_copy_request_data(data)
        # Normalize name
        name_val = cdata.get("client_name") or cdata.get("clientName") or cdata.get("name")
        if name_val:
            cdata["client_name"] = name_val
            cdata["clientName"] = name_val
        # Normalize mobile
        mobile_val = cdata.get("client_mobile") or cdata.get("clientMobile") or cdata.get("phone") or cdata.get("mobile")
        if mobile_val:
            cdata["client_mobile"] = mobile_val
            cdata["clientMobile"] = mobile_val
        # Normalize email
        email_val = cdata.get("client_email") or cdata.get("clientEmail") or cdata.get("email")
        if email_val:
            cdata["client_email"] = email_val
            cdata["clientEmail"] = email_val
        # Normalize propertyType
        prop_val = cdata.get("property_type") or cdata.get("propertyType")
        if prop_val:
            cdata["property_type"] = prop_val
        # Normalize propertyAge
        age_val = cdata.get("property_age") or cdata.get("propertyAge")
        if age_val:
            cdata["property_age"] = age_val
        # Normalize coverageAmount
        cov_val = cdata.get("coverage_amount") or cdata.get("coverageAmount") or cdata.get("coverage")
        if cov_val:
            cdata["coverage_amount"] = cov_val
        # Normalize planName
        plan_val = cdata.get("plan_name") or cdata.get("planName")
        if plan_val:
            cdata["plan_name"] = plan_val
        # Normalize description
        desc_val = cdata.get("description") or cdata.get("desc")
        if desc_val:
            cdata["description"] = desc_val
        # Normalize providerId
        prov_val = cdata.get("providerId") or cdata.get("provider_id") or cdata.get("provider")
        if prov_val:
            cdata["providerId"] = prov_val
            cdata["provider"] = prov_val

        return super().to_internal_value(cdata)

    def validate_client_name(self, value):
        try:
            return validate_required_name(value, field_label="Client name")
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_client_mobile(self, value):
        try:
            return validate_mobile_number(value, field_label="Mobile number")
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        if not attrs.get("client_name"):
            raise serializers.ValidationError({"client_name": "Client name is required."})
        if not attrs.get("client_mobile"):
            raise serializers.ValidationError({"client_mobile": "Mobile number is required."})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["provider_id"] = instance.provider.id if instance.provider else None
        return data
