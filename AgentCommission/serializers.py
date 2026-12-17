import datetime
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import serializers

from .models import (
    BrokerageConfig,
    CommissionDeal,
    CommissionRule,
    CommissionType,
    DealCategory,
    DealStatus,
    PayoutStatus,
    RuleScope,
    AgentPayout,
)

User = get_user_model()


def parse_flexible_date(value):
    """Parses date string supporting ISO-8601 (with time), dd/mm/yyyy, dd-mm-yyyy, and YYYY-MM-DD."""
    if not value or str(value).strip() in ("", "null", "None"):
        return None
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value if isinstance(value, datetime.date) else value.date()
    val_str = str(value).strip()
    dt = parse_datetime(val_str)
    if dt:
        return dt.date()
    parsed = parse_date(val_str)
    if parsed:
        return parsed
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(val_str, fmt).date()
        except ValueError:
            continue
    raise serializers.ValidationError(f"Invalid date format: '{value}'. Expected dd/mm/yyyy or YYYY-MM-DD.")


_CATEGORY_ALIASES = {
    # slug / snake_case / upper aliases -> canonical display value
    "residential_sale": "Residential Sale",
    "residentialsale": "Residential Sale",
    "residential-sale": "Residential Sale",
    "residential sale": "Residential Sale",
    "residential_rent": "Residential Rent",
    "residentialrent": "Residential Rent",
    "residential-rent": "Residential Rent",
    "residential rent": "Residential Rent",
    "commercial_sale": "Commercial Sale",
    "commercialsale": "Commercial Sale",
    "commercial-sale": "Commercial Sale",
    "commercial sale": "Commercial Sale",
    "commercial_rent": "Commercial Rent",
    "commercialrent": "Commercial Rent",
    "commercial-rent": "Commercial Rent",
    "commercial rent": "Commercial Rent",
    "co_broking": "Co-Broking",
    "cobroking": "Co-Broking",
    "co-broking": "Co-Broking",
    "co broking": "Co-Broking",
    "cobrokingprojects": "Co-Broking",
    "co-broking new projects": "Co-Broking",
    "inspection": "Inspection",
    "inspections": "Inspection",
}

_VALID_CATEGORIES = {
    "Residential Sale", "Residential Rent", "Commercial Sale", "Commercial Rent", "Co-Broking", "Inspection"
}


def normalize_deal_category(value):
    """Normalize category input to canonical DealCategory display value.
    Accepts exact strings, uppercase, lowercase, snake_case, hyphenated variants."""
    if not value:
        return value
    # Try exact match first (canonical form)
    if value in _VALID_CATEGORIES:
        return value
    # Try case-insensitive exact match
    for canonical in _VALID_CATEGORIES:
        if value.lower() == canonical.lower():
            return canonical
    # Try alias mapping
    return _CATEGORY_ALIASES.get(str(value).lower().strip(), value)



class BrokerageConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrokerageConfig
        fields = "__all__"


class CommissionRuleSerializer(serializers.ModelSerializer):
    """
    Full dual-support serializer for Commission Rules (Global & Agent).
    Accepts both camelCase (from React UI) and snake_case payloads.
    Outputs rich representation matching the Admin Panel tables and modals.
    """
    # Write-only aliases for React modal compatibility
    ruleId = serializers.CharField(required=False, write_only=True)
    commissionType = serializers.CharField(required=False, write_only=True)
    percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, write_only=True)
    fixedAmount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, write_only=True, allow_null=True)
    effectiveFrom = serializers.CharField(required=False, write_only=True, allow_blank=True)
    effectiveTo = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    isActive = serializers.BooleanField(required=False, write_only=True)
    agentId = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)

    class Meta:
        model = CommissionRule
        fields = [
            "id",
            "rule_id",
            "scope",
            "name",
            "agent",
            "category",
            "commission_type",
            "commission_rate_percentage",
            "fixed_amount",
            "agent_split_percentage",
            "platform_split_percentage",
            "min_deal_value",
            "max_cap_amount",
            "effective_from",
            "effective_to",
            "is_active",
            "created_at",
            "updated_at",
            # React camelCase write aliases
            "ruleId",
            "commissionType",
            "percent",
            "fixedAmount",
            "effectiveFrom",
            "effectiveTo",
            "isActive",
            "agentId",
        ]
        extra_kwargs = {
            "name": {"required": False, "allow_blank": True},
            "category": {"required": False, "allow_blank": True},
            "rule_id": {"required": False, "allow_blank": True},
            "commission_type": {"required": False},
            "commission_rate_percentage": {"required": False},
            "agent_split_percentage": {"required": False},
            "platform_split_percentage": {"required": False},
            "effective_from": {"required": False},
            "agent": {"required": False, "allow_null": True},
        }

    def validate(self, attrs):
        # 1. Resolve agent from agentId or agent_id if provided
        agent_id_input = self.initial_data.get("agentId") or self.initial_data.get("agent_id")
        if agent_id_input and not attrs.get("agent"):
            agent_obj = (
                User.objects.filter(user_id=agent_id_input).first()
                or User.objects.filter(id=agent_id_input if str(agent_id_input).isdigit() else -1).first()
                or User.objects.filter(email__iexact=agent_id_input).first()
            )
            if not agent_obj:
                raise serializers.ValidationError({"agent_id": f"Agent with identifier '{agent_id_input}' not found."})
            attrs["agent"] = agent_obj
            attrs["scope"] = RuleScope.AGENT
        elif attrs.get("agent"):
            attrs["scope"] = RuleScope.AGENT
        else:
            scope_val = attrs.get("scope") or self.initial_data.get("scope")
            if scope_val == "agent":
                raise serializers.ValidationError({"agent_id": "Please select an agent for agent-specific rule."})
            attrs["scope"] = RuleScope.GLOBAL
            attrs["agent"] = None

        # 2. Commission Type & Amount / Percentage
        comm_type = (
            self.initial_data.get("commissionType")
            or attrs.get("commission_type")
            or CommissionType.PERCENT
        )
        if comm_type in ("fixed", "Fixed Amount", "FIXED"):
            attrs["commission_type"] = CommissionType.FIXED
            fixed_val = self.initial_data.get("fixedAmount") or attrs.get("fixed_amount")
            if fixed_val is None or fixed_val == "":
                raise serializers.ValidationError({"fixed_amount": "Please enter a fixed commission amount."})
            try:
                attrs["fixed_amount"] = Decimal(str(fixed_val))
            except Exception:
                raise serializers.ValidationError({"fixed_amount": "Invalid fixed amount number."})
            # Default rate percentage if needed
            attrs["commission_rate_percentage"] = Decimal("0.00")
        else:
            attrs["commission_type"] = CommissionType.PERCENT
            percent_val = (
                self.initial_data.get("percent")
                or self.initial_data.get("commission_rate_percentage")
                or attrs.get("commission_rate_percentage")
            )
            if percent_val is None or percent_val == "":
                raise serializers.ValidationError({"percent": "Please enter commission percentage."})
            try:
                attrs["commission_rate_percentage"] = Decimal(str(percent_val))
            except Exception:
                raise serializers.ValidationError({"percent": "Invalid percentage number."})
            attrs["fixed_amount"] = None

        # 3. Flexible Date Parsing
        eff_from_raw = self.initial_data.get("effectiveFrom") or attrs.get("effective_from")
        if eff_from_raw:
            attrs["effective_from"] = parse_flexible_date(eff_from_raw)

        eff_to_raw = self.initial_data.get("effectiveTo") or attrs.get("effective_to")
        if eff_to_raw:
            attrs["effective_to"] = parse_flexible_date(eff_to_raw)
        elif "effectiveTo" in self.initial_data or "effective_to" in self.initial_data:
            attrs["effective_to"] = None

        # 4. Status
        is_active_raw = self.initial_data.get("isActive")
        if is_active_raw is not None:
            attrs["is_active"] = bool(is_active_raw)

        # 5. Fallback Defaults
        if not attrs.get("category"):
            attrs["category"] = DealCategory.RESIDENTIAL_SALE

        return attrs

    def create(self, validated_data):
        for field in ["ruleId", "commissionType", "percent", "fixedAmount", "effectiveFrom", "effectiveTo", "isActive", "agentId"]:
            validated_data.pop(field, None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        for field in ["ruleId", "commissionType", "percent", "fixedAmount", "effectiveFrom", "effectiveTo", "isActive", "agentId"]:
            validated_data.pop(field, None)
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Add React UI compatibility fields
        ret["scope"] = str(instance.scope)
        ret["ruleId"] = instance.rule_id
        ret["commissionType"] = str(instance.commission_type)
        ret["percent"] = float(instance.commission_rate_percentage) if instance.commission_rate_percentage else 0.0
        ret["fixedAmount"] = float(instance.fixed_amount) if instance.fixed_amount is not None else None
        ret["effectiveFrom"] = instance.effective_from.strftime("%d/%m/%Y") if instance.effective_from else ""
        ret["effectiveTo"] = instance.effective_to.strftime("%d/%m/%Y") if instance.effective_to else None
        ret["isActive"] = instance.is_active

        if instance.agent:
            ret["agentId"] = instance.agent.user_id
            ret["agentName"] = instance.agent.name or instance.agent.user_id
        else:
            ret["agentId"] = None
            ret["agentName"] = None

        ret["createdAt"] = instance.created_at.strftime("%d/%m/%Y, %H:%M") if instance.created_at else ""
        return ret


class CommissionAgentDropdownSerializer(serializers.ModelSerializer):
    """Serializes active agents for the 'Select Agent' dropdown in Agent Rule modal."""
    phone_number = serializers.CharField(source="mobile_number", read_only=True)
    role_display = serializers.SerializerMethodField()
    is_field_agent = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "user_id",
            "name",
            "email",
            "mobile_number",
            "phone_number",
            "role",
            "role_display",
            "is_field_agent",
        ]

    def get_role_display(self, obj):
        role_map = {
            "CITY_NEST_AGENT": "CityNest Field Agent",
            "BUILDER_AGENT": "Commercial Broker / Partner",
            "AGENT": "Commercial Broker / Partner",
            "AGENT_BROKER": "Broker Agent",
            "ADMIN": "Platform Admin",
        }
        return role_map.get(getattr(obj, "role", ""), getattr(obj, "role", ""))

    def get_is_field_agent(self, obj):
        return getattr(obj, "role", "") == "CITY_NEST_AGENT"


class CommissionSummaryKPISerializer(serializers.Serializer):
    """Serializer for top KPI cards on the Commission Management screen."""
    global_rules_count = serializers.IntegerField()
    agent_rules_count = serializers.IntegerField()
    total_commission = serializers.DecimalField(max_digits=14, decimal_places=2)
    active_rules_count = serializers.IntegerField()


class CommissionDealSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="agent.name", read_only=True)
    agent_user_id = serializers.CharField(source="agent.user_id", read_only=True)

    # Write-only aliases for React modal compatibility
    agentId = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    dealValue = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    commissionRate = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, write_only=True)
    totalCommission = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    agentPayout = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    platformRevenue = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    propertyTitle = serializers.CharField(required=False, write_only=True, allow_blank=True)
    clientName = serializers.CharField(required=False, write_only=True, allow_blank=True)
    clientMobile = serializers.CharField(required=False, write_only=True, allow_blank=True)
    sellerName = serializers.CharField(required=False, write_only=True, allow_blank=True)
    listingId = serializers.CharField(required=False, write_only=True, allow_blank=True)
    dealDate = serializers.CharField(required=False, write_only=True, allow_blank=True)
    invoiceNumber = serializers.CharField(required=False, write_only=True, allow_blank=True)

    class Meta:
        model = CommissionDeal
        fields = [
            "id",
            "deal_id",
            "agent",
            "category",
            "listing_id",
            "property_title",
            "city",
            "client_name",
            "client_mobile",
            "seller_name",
            "deal_value",
            "commission_rate",
            "total_commission",
            "agent_payout",
            "platform_revenue",
            "deal_date",
            "status",
            "invoice_number",
            "notes",
            "created_at",
            "updated_at",
            "agent_name",
            "agent_user_id",
            # React camelCase write aliases
            "agentId",
            "dealValue",
            "commissionRate",
            "totalCommission",
            "agentPayout",
            "platformRevenue",
            "propertyTitle",
            "clientName",
            "clientMobile",
            "sellerName",
            "listingId",
            "dealDate",
            "invoiceNumber",
        ]
        read_only_fields = ["id", "deal_id", "invoice_number", "created_at", "updated_at"]
        extra_kwargs = {
            "property_title": {"required": False},
            "client_name": {"required": False},
            "client_mobile": {"required": False},
            "deal_value": {"required": False},
            "commission_rate": {"required": False},
            "total_commission": {"required": False},
            "agent_payout": {"required": False},
            "platform_revenue": {"required": False},
            "agent": {"required": False},
        }

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)

        # Normalize category to canonical form before validation
        if "category" in ret:
            ret["category"] = normalize_deal_category(ret["category"])

        # Map camelCase to snake_case
        mapping = {
            "dealValue": "deal_value",
            "commissionRate": "commission_rate",
            "totalCommission": "total_commission",
            "agentPayout": "agent_payout",
            "platformRevenue": "platform_revenue",
            "propertyTitle": "property_title",
            "clientName": "client_name",
            "clientMobile": "client_mobile",
            "sellerName": "seller_name",
            "listingId": "listing_id",
            "invoiceNumber": "invoice_number",
        }
        for camel, snake in mapping.items():
            if camel in ret and not ret.get(snake):
                ret[snake] = ret[camel]

        if "dealDate" in ret and not ret.get("deal_date"):
            parsed_d = parse_flexible_date(ret["dealDate"])
            if parsed_d:
                ret["deal_date"] = parsed_d
            else:
                ret.pop("deal_date", None)
        elif "deal_date" in ret:
            parsed_d = parse_flexible_date(ret["deal_date"])
            if parsed_d:
                ret["deal_date"] = parsed_d
            else:
                ret.pop("deal_date", None)

        # Resolve agent
        agent_input = ret.get("agentId") or ret.get("agent_id")
        if agent_input and not ret.get("agent"):
            agent_obj = (
                User.objects.filter(user_id=agent_input).first()
                or User.objects.filter(id=agent_input if str(agent_input).isdigit() else -1).first()
                or User.objects.filter(email__iexact=agent_input).first()
            )
            if agent_obj:
                ret["agent"] = agent_obj.id

        return super().to_internal_value(ret)

    def validate(self, attrs):
        instance = getattr(self, "instance", None)
        deal_value = attrs.get("deal_value") if "deal_value" in attrs else getattr(instance, "deal_value", None)
        total_commission = attrs.get("total_commission") if "total_commission" in attrs else getattr(instance, "total_commission", None)
        agent_payout = attrs.get("agent_payout") if "agent_payout" in attrs else getattr(instance, "agent_payout", None)
        platform_revenue = attrs.get("platform_revenue") if "platform_revenue" in attrs else getattr(instance, "platform_revenue", None)
        commission_rate = attrs.get("commission_rate") if "commission_rate" in attrs else getattr(instance, "commission_rate", None)

        # 1. Deal value must be positive
        if deal_value is not None and deal_value <= Decimal("0.00"):
            raise serializers.ValidationError({"deal_value": "Deal value must be a positive number greater than zero."})

        # 2. Auto-derive commission_rate if total_commission is given without it
        if total_commission is not None and commission_rate is None and deal_value and deal_value > Decimal("0.00"):
            attrs["commission_rate"] = ((Decimal(str(total_commission)) / Decimal(str(deal_value))) * Decimal("100")).quantize(Decimal("0.01"))

        # 3. If total_commission was updated on an existing deal without passing new splits, recalculate splits proportionally
        if instance and "total_commission" in attrs and ("agent_payout" not in attrs or "platform_revenue" not in attrs):
            if instance.total_commission and instance.total_commission > Decimal("0.00"):
                agent_ratio = Decimal(str(instance.agent_payout)) / Decimal(str(instance.total_commission))
            else:
                agent_ratio = Decimal("0.70")
            new_total = Decimal(str(attrs["total_commission"]))
            new_agent_payout = (new_total * agent_ratio).quantize(Decimal("0.01"))
            new_platform_revenue = (new_total - new_agent_payout).quantize(Decimal("0.01"))
            attrs["agent_payout"] = new_agent_payout
            attrs["platform_revenue"] = new_platform_revenue
            agent_payout = new_agent_payout
            platform_revenue = new_platform_revenue

        # 4. Validate split reconciliation: agent_payout + platform_revenue == total_commission
        if total_commission is not None and agent_payout is not None and platform_revenue is not None:
            discrepancy = abs((Decimal(str(agent_payout)) + Decimal(str(platform_revenue))) - Decimal(str(total_commission)))
            if discrepancy > Decimal("0.01"):
                raise serializers.ValidationError(
                    {"agent_payout": f"Agent payout + platform revenue (={agent_payout + platform_revenue}) must equal total commission (={total_commission}). Discrepancy: {discrepancy}."}
                )

        # 5. Ensure non-negative financials
        for field, val in [("total_commission", total_commission), ("agent_payout", agent_payout), ("platform_revenue", platform_revenue)]:
            if val is not None and val < Decimal("0.00"):
                raise serializers.ValidationError({field: f"{field} cannot be negative."})

        return attrs

    def create(self, validated_data):
        for field in [
            "agentId", "dealValue", "commissionRate", "totalCommission", "agentPayout",
            "platformRevenue", "propertyTitle", "clientName", "clientMobile", "sellerName",
            "listingId", "dealDate", "invoiceNumber",
        ]:
            validated_data.pop(field, None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        for field in [
            "agentId", "dealValue", "commissionRate", "totalCommission", "agentPayout",
            "platformRevenue", "propertyTitle", "clientName", "clientMobile", "sellerName",
            "listingId", "dealDate", "invoiceNumber",
        ]:
            validated_data.pop(field, None)
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Dual camelCase representation for React frontend
        ret["dealId"] = instance.deal_id
        ret["agentId"] = instance.agent.user_id if instance.agent else None
        ret["agentName"] = instance.agent.name if instance.agent else None
        ret["propertyTitle"] = instance.property_title
        ret["clientName"] = instance.client_name
        ret["clientMobile"] = instance.client_mobile
        ret["sellerName"] = instance.seller_name
        ret["dealValue"] = float(instance.deal_value) if instance.deal_value is not None else 0.0
        ret["commissionRate"] = float(instance.commission_rate) if instance.commission_rate is not None else 0.0
        ret["totalCommission"] = float(instance.total_commission) if instance.total_commission is not None else 0.0
        ret["agentPayout"] = float(instance.agent_payout) if instance.agent_payout is not None else 0.0
        ret["platformRevenue"] = float(instance.platform_revenue) if instance.platform_revenue is not None else 0.0
        ret["dealDate"] = instance.deal_date.strftime("%d/%m/%Y") if instance.deal_date else ""
        ret["invoiceNumber"] = instance.invoice_number
        ret["gstRate"] = float(instance.gst_rate) if instance.gst_rate is not None else 18.0
        ret["gstAmount"] = float(instance.gst_amount) if instance.gst_amount is not None else 0.0
        ret["totalReceivable"] = float(instance.total_receivable) if instance.total_receivable is not None else float(instance.total_commission)
        ret["createdAt"] = instance.created_at.strftime("%d/%m/%Y, %H:%M") if instance.created_at else ""
        return ret


class CommissionCalculatePreviewSerializer(serializers.Serializer):
    category = serializers.CharField()
    deal_value = serializers.DecimalField(max_digits=14, decimal_places=2)
    agent_id = serializers.CharField(required=False, allow_blank=True)

    def validate_category(self, value):
        normalized = normalize_deal_category(value)
        if normalized not in _VALID_CATEGORIES:
            raise serializers.ValidationError(
                f'"{value}" is not a valid category. Must be one of: {sorted(_VALID_CATEGORIES)}.'
            )
        return normalized

    def validate_deal_value(self, value):
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Deal value must be a positive number greater than zero.")
        return value


class AgentPayoutSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="agent.name", read_only=True)
    agent_user_id = serializers.CharField(source="agent.user_id", read_only=True)

    # Write-only aliases for frontend camelCase compatibility
    agentId = serializers.CharField(required=False, write_only=True, allow_blank=True, allow_null=True)
    grossAmount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    tdsPercentage = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, write_only=True)
    tdsAmount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    netAmount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, write_only=True)
    beneficiaryName = serializers.CharField(required=False, write_only=True, allow_blank=True)
    bankAccountNumber = serializers.CharField(required=False, write_only=True, allow_blank=True)
    bankIfsc = serializers.CharField(required=False, write_only=True, allow_blank=True)
    upiId = serializers.CharField(required=False, write_only=True, allow_blank=True)
    paymentMethod = serializers.CharField(required=False, write_only=True, allow_blank=True)
    transactionReference = serializers.CharField(required=False, write_only=True, allow_blank=True)

    class Meta:
        model = AgentPayout
        fields = "__all__"
        read_only_fields = ["id", "payout_id", "created_at", "updated_at"]
        extra_kwargs = {
            "amount": {"required": False},
        }

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)

        mapping = {
            "grossAmount": "gross_amount",
            "tdsPercentage": "tds_percentage",
            "tdsAmount": "tds_amount",
            "netAmount": "net_amount",
            "beneficiaryName": "beneficiary_name",
            "bankAccountNumber": "bank_account_number",
            "bankIfsc": "bank_ifsc",
            "upiId": "upi_id",
            "paymentMethod": "payment_method",
            "transactionReference": "transaction_reference",
        }
        for camel, snake in mapping.items():
            if camel in ret and not ret.get(snake):
                ret[snake] = ret[camel]

        agent_input = ret.get("agentId") or ret.get("agent_id")
        if agent_input and not ret.get("agent"):
            agent_obj = (
                User.objects.filter(user_id=agent_input).first()
                or User.objects.filter(id=agent_input if str(agent_input).isdigit() else -1).first()
                or User.objects.filter(email__iexact=agent_input).first()
            )
            if agent_obj:
                ret["agent"] = agent_obj.id

        return super().to_internal_value(ret)

    def validate(self, attrs):
        agent = attrs.get("agent") or (self.instance.agent if self.instance else None)
        deals = attrs.get("deals")

        # When creating a payout or modifying deals
        if deals is not None:
            # 1. Double Payout Guard & Deal Status Verification
            for deal in deals:
                if deal.status == DealStatus.PAID:
                    raise serializers.ValidationError(
                        f"Deal '{deal.deal_id}' has already been paid out and cannot be included in a new payout."
                    )
                if deal.status != DealStatus.APPROVED:
                    raise serializers.ValidationError(
                        f"Deal '{deal.deal_id}' is currently '{deal.status}'. Only 'approved' deals can be disbursed."
                    )
                if agent and deal.agent_id != agent.id:
                    raise serializers.ValidationError(
                        f"Deal '{deal.deal_id}' belongs to agent '{deal.agent.name}', not '{agent.name}'."
                    )
                # Check if deal is in another active payout
                existing_payouts = deal.payout_records.filter(
                    status__in=[PayoutStatus.PROCESSING, PayoutStatus.COMPLETED]
                )
                if self.instance:
                    existing_payouts = existing_payouts.exclude(pk=self.instance.pk)
                if existing_payouts.exists():
                    raise serializers.ValidationError(
                        f"Deal '{deal.deal_id}' is already included in active payout '{existing_payouts.first().payout_id}'."
                    )

            # Auto-calculate gross_amount if not provided
            if not attrs.get("gross_amount") and deals:
                attrs["gross_amount"] = sum(d.agent_payout for d in deals)

        # Autofill banking info from agent's saved AgentBankProfile if not provided
        if agent and not attrs.get("bank_account_number"):
            bank_prof = getattr(agent, "commission_bank_profile", None)
            if bank_prof:
                if not attrs.get("beneficiary_name"):
                    attrs["beneficiary_name"] = bank_prof.beneficiary_name
                if not attrs.get("bank_account_number"):
                    attrs["bank_account_number"] = bank_prof.bank_account_number
                if not attrs.get("bank_ifsc"):
                    attrs["bank_ifsc"] = bank_prof.bank_ifsc
                if not attrs.get("upi_id"):
                    attrs["upi_id"] = bank_prof.upi_id

        # Tax calculation
        gross = attrs.get("gross_amount") or (self.instance.gross_amount if self.instance else attrs.get("amount"))
        if gross is not None:
            tds_pct = attrs.get("tds_percentage") or (self.instance.tds_percentage if self.instance else Decimal("5.00"))
            tds_amt = (Decimal(str(gross)) * (Decimal(str(tds_pct)) / Decimal("100"))).quantize(Decimal("0.01"))
            net_amt = (Decimal(str(gross)) - tds_amt).quantize(Decimal("0.01"))
            attrs["gross_amount"] = gross
            attrs["tds_percentage"] = tds_pct
            attrs["tds_amount"] = tds_amt
            attrs["net_amount"] = net_amt
            if not attrs.get("amount"):
                attrs["amount"] = net_amt

        return attrs

    def create(self, validated_data):
        for field in [
            "agentId", "grossAmount", "tdsPercentage", "tdsAmount", "netAmount",
            "beneficiaryName", "bankAccountNumber", "bankIfsc", "upiId",
            "paymentMethod", "transactionReference",
        ]:
            validated_data.pop(field, None)
        instance = super().create(validated_data)
        # Auto-upsert AgentBankProfile so future payouts don't require re-entry
        if instance.agent and instance.bank_account_number:
            from AgentCommission.models import AgentBankProfile
            AgentBankProfile.objects.update_or_create(
                agent=instance.agent,
                defaults={
                    "beneficiary_name": instance.beneficiary_name or instance.agent.name,
                    "bank_account_number": instance.bank_account_number,
                    "bank_ifsc": instance.bank_ifsc or "",
                    "upi_id": instance.upi_id or "",
                },
            )
        return instance

    def update(self, instance, validated_data):
        for field in [
            "agentId", "grossAmount", "tdsPercentage", "tdsAmount", "netAmount",
            "beneficiaryName", "bankAccountNumber", "bankIfsc", "upiId",
            "paymentMethod", "transactionReference",
        ]:
            validated_data.pop(field, None)
        instance = super().update(instance, validated_data)
        if instance.agent and instance.bank_account_number:
            from AgentCommission.models import AgentBankProfile
            AgentBankProfile.objects.update_or_create(
                agent=instance.agent,
                defaults={
                    "beneficiary_name": instance.beneficiary_name or instance.agent.name,
                    "bank_account_number": instance.bank_account_number,
                    "bank_ifsc": instance.bank_ifsc or "",
                    "upi_id": instance.upi_id or "",
                },
            )
        return instance

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Dual camelCase representation for React frontend
        ret["payoutId"] = instance.payout_id
        ret["agentId"] = instance.agent.user_id if instance.agent else None
        ret["agentName"] = instance.agent.name if instance.agent else None
        ret["grossAmount"] = float(instance.gross_amount) if instance.gross_amount is not None else float(instance.amount)
        ret["tdsPercentage"] = float(instance.tds_percentage) if instance.tds_percentage is not None else 0.0
        ret["tdsAmount"] = float(instance.tds_amount) if instance.tds_amount is not None else 0.0
        ret["netAmount"] = float(instance.net_amount) if instance.net_amount is not None else float(instance.amount)
        ret["beneficiaryName"] = instance.beneficiary_name
        ret["bankAccountNumber"] = instance.bank_account_number
        ret["bankIfsc"] = instance.bank_ifsc
        ret["upiId"] = instance.upi_id
        ret["paymentMethod"] = instance.payment_method
        ret["transactionReference"] = instance.transaction_reference
        ret["paidAt"] = instance.paid_at.strftime("%d/%m/%Y, %H:%M") if instance.paid_at else ""
        ret["createdAt"] = instance.created_at.strftime("%d/%m/%Y, %H:%M") if instance.created_at else ""
        return ret


class AgentBankProfileSerializer(serializers.ModelSerializer):
    agentId = serializers.CharField(source="agent.user_id", read_only=True)
    agentName = serializers.CharField(source="agent.name", read_only=True)

    beneficiaryName = serializers.CharField(source="beneficiary_name", required=True)
    bankAccountNumber = serializers.CharField(source="bank_account_number", required=True)
    bankIfsc = serializers.CharField(source="bank_ifsc", required=True)
    bankName = serializers.CharField(source="bank_name", required=False, allow_blank=True)
    upiId = serializers.CharField(source="upi_id", required=False, allow_blank=True)
    panNumber = serializers.CharField(source="pan_number", required=False, allow_blank=True)
    isVerified = serializers.BooleanField(source="is_verified", read_only=True)

    class Meta:
        from AgentCommission.models import AgentBankProfile
        model = AgentBankProfile
        fields = [
            "id", "agentId", "agentName", "beneficiaryName", "bankAccountNumber",
            "bankIfsc", "bankName", "upiId", "panNumber", "isVerified",
            "created_at", "updated_at"
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
