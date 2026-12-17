import re
from datetime import date, datetime, time
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from LoginAccess.models import Admin

from .models import AgentAvailability, AvailabilityStatus


def django_error_to_drf(exc: DjangoValidationError) -> dict:
    errors = exc.message_dict if hasattr(exc, "message_dict") else {"non_field_errors": exc.messages}
    if "__all__" in errors:
        errors["non_field_errors"] = errors.pop("__all__")
    return errors


def normalize_date(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    val = str(val).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            pass
    return val


def parse_single_time(t_str):
    if not t_str:
        return None
    if isinstance(t_str, time):
        return t_str
    t_str = str(t_str).strip()
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(t_str, fmt).time()
        except ValueError:
            pass
    return None


def parse_time_range(time_str):
    if not time_str or str(time_str).strip() in ("-", "—", ""):
        return None, None
    parts = re.split(r'\s*(?:-|to)\s*', str(time_str).strip(), flags=re.IGNORECASE)
    if len(parts) == 2:
        return parse_single_time(parts[0]), parse_single_time(parts[1])
    return None, None


def normalize_status(val):
    if not val:
        return "present"
    v = str(val).strip().lower().replace(" ", "_").replace("-", "_")
    mapping = {
        "present": "present",
        "absent": "absent",
        "half_day": "half_day",
        "halfday": "half_day",
        "on_leave": "on_leave",
        "onleave": "on_leave",
        "leave": "on_leave",
    }
    return mapping.get(v, v)


def format_status_title(val):
    mapping = {
        "present": "Present",
        "absent": "Absent",
        "half_day": "Half Day",
        "on_leave": "On Leave",
    }
    return mapping.get(val, str(val).title())


def format_time_range(start_time, end_time, status):
    if status in ("absent", "on_leave"):
        return "-"
    if start_time and end_time:
        st_fmt = start_time.strftime("%I:%M %p")
        et_fmt = end_time.strftime("%I:%M %p")
        return f"{st_fmt} - {et_fmt}"
    if status == "half_day":
        return "Half Day"
    return "Not Set"


class AgentBriefSerializer(serializers.Serializer):
    user_id = serializers.CharField()
    name = serializers.CharField()
    mobile_number = serializers.CharField()

    profile_image_url = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    def _profile_image_url(self, obj):
        image = getattr(obj, "profile_image", None)
        if not image:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(image.url)
        return image.url

    def get_profile_image_url(self, obj):
        return self._profile_image_url(obj)

    def get_avatar(self, obj):
        return self._profile_image_url(obj)


class AgentAvailabilitySerializer(serializers.ModelSerializer):
    agent = serializers.SlugRelatedField(slug_field="user_id", queryset=Admin.objects.all())
    agent_detail = AgentBriefSerializer(source="agent", read_only=True)

    class Meta:
        model = AgentAvailability
        fields = [
            "id",
            "agent",
            "agent_detail",
            "date",
            "start_time",
            "end_time",
            "availability_status",
            "remarks",
            "created",
            "updated",
        ]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        internal = data.copy() if hasattr(data, "copy") else dict(data)

        # 1. Aliases: agentId / agent_id -> agent
        if "agentId" in internal and not internal.get("agent"):
            internal["agent"] = internal.get("agentId")
        elif "agent_id" in internal and not internal.get("agent"):
            internal["agent"] = internal.get("agent_id")

        # 2. Aliases: status -> availability_status (normalize "Present", "Half Day", etc.)
        if "status" in internal and not internal.get("availability_status"):
            internal["availability_status"] = internal.get("status")
        if "availability_status" in internal:
            internal["availability_status"] = normalize_status(internal["availability_status"])

        # 3. Date normalization (DD/MM/YYYY or DD-MM-YYYY -> YYYY-MM-DD)
        if "date" in internal:
            norm_d = normalize_date(internal["date"])
            if norm_d:
                internal["date"] = norm_d.isoformat() if hasattr(norm_d, "isoformat") else norm_d

        # 4. Time range parsing ("09:00 AM - 06:00 PM" -> start_time, end_time)
        t_range = internal.get("time")
        if t_range and not internal.get("start_time"):
            st, et = parse_time_range(t_range)
            if st:
                internal["start_time"] = st.strftime("%H:%M:%S")
            if et:
                internal["end_time"] = et.strftime("%H:%M:%S")

        # Defaults based on status if time not specified
        st_norm = internal.get("availability_status")
        if st_norm in ("absent", "on_leave"):
            internal["start_time"] = None
            internal["end_time"] = None
        elif not internal.get("start_time") and not internal.get("end_time"):
            if st_norm == "present":
                internal["start_time"] = "09:00:00"
                internal["end_time"] = "18:00:00"
            elif st_norm == "half_day":
                internal["start_time"] = "09:00:00"
                internal["end_time"] = "13:00:00"

        return super().to_internal_value(internal)

    def to_representation(self, instance):
        ret = super().to_representation(instance)

        st_title = format_status_title(instance.availability_status)
        formatted_t = format_time_range(instance.start_time, instance.end_time, instance.availability_status)
        agent_name = instance.agent.name if instance.agent else "Agent"

        ret["agent_id"] = instance.agent.user_id if instance.agent else None
        ret["agent_name"] = agent_name
        ret["status"] = st_title
        ret["time"] = formatted_t
        ret["formatted_date"] = instance.date.strftime("%d/%m/%Y") if instance.date else ""
        ret["submitted_at"] = instance.created.strftime("%d/%m/%Y, %H:%M") if instance.created else ""

        return ret

    def create(self, validated_data):
        agent = validated_data.get("agent")
        entry_date = validated_data.get("date")

        # Check existing to update or create
        existing = AgentAvailability.objects.filter(agent=agent, date=entry_date).first()
        if existing:
            for k, v in validated_data.items():
                setattr(existing, k, v)
            try:
                existing.save()
                return existing
            except DjangoValidationError as exc:
                raise serializers.ValidationError(django_error_to_drf(exc))

        try:
            return super().create(validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(django_error_to_drf(exc))

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(django_error_to_drf(exc))


class BulkAvailabilityEntrySerializer(serializers.Serializer):
    date = serializers.CharField()
    start_time = serializers.TimeField(required=False, allow_null=True)
    end_time = serializers.TimeField(required=False, allow_null=True)
    time = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    availability_status = serializers.CharField(required=False)
    status = serializers.CharField(required=False)
    remarks = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    def to_internal_value(self, data):
        internal = data.copy() if hasattr(data, "copy") else dict(data)
        if "status" in internal and not internal.get("availability_status"):
            internal["availability_status"] = internal["status"]
        if "availability_status" in internal:
            internal["availability_status"] = normalize_status(internal["availability_status"])
        if "date" in internal:
            norm_d = normalize_date(internal["date"])
            if norm_d:
                internal["date"] = norm_d.isoformat() if hasattr(norm_d, "isoformat") else norm_d

        t_range = internal.get("time")
        if t_range and not internal.get("start_time"):
            st, et = parse_time_range(t_range)
            if st:
                internal["start_time"] = st.strftime("%H:%M:%S")
            if et:
                internal["end_time"] = et.strftime("%H:%M:%S")

        st_norm = internal.get("availability_status")
        if st_norm in ("absent", "on_leave"):
            internal["start_time"] = None
            internal["end_time"] = None
        elif not internal.get("start_time") and not internal.get("end_time"):
            if st_norm == "present":
                internal["start_time"] = "09:00:00"
                internal["end_time"] = "18:00:00"
            elif st_norm == "half_day":
                internal["start_time"] = "09:00:00"
                internal["end_time"] = "13:00:00"

        return super().to_internal_value(internal)


# ═════════════════════════════════════════════════════════════════════════
# SLOT CONFIGURATION & OVERRIDE SERIALIZERS
# ═════════════════════════════════════════════════════════════════════════

from .models import BusinessHoursConfig, WeekdayRule, DateRule, SlotOverrideRule, Weekday


class BusinessHoursConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessHoursConfig
        fields = [
            "id",
            "business_start_time",
            "business_end_time",
            "slot_duration_minutes",
            "cooldown_gap_minutes",
            "payment_hold_minutes",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class WeekdayRuleSerializer(serializers.ModelSerializer):
    weekday_name = serializers.CharField(source="get_weekday_display", read_only=True)

    class Meta:
        model = WeekdayRule
        fields = [
            "id",
            "weekday",
            "weekday_name",
            "is_open",
            "custom_start_time",
            "custom_end_time",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("custom_start_time") or (self.instance.custom_start_time if self.instance else None)
        end = attrs.get("custom_end_time") or (self.instance.custom_end_time if self.instance else None)
        if start and end and start >= end:
            raise serializers.ValidationError({"custom_end_time": "custom_end_time must be later than custom_start_time."})
        return attrs


class DateRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = DateRule
        fields = [
            "id",
            "date",
            "is_open",
            "reason",
            "custom_start_time",
            "custom_end_time",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("custom_start_time") or (self.instance.custom_start_time if self.instance else None)
        end = attrs.get("custom_end_time") or (self.instance.custom_end_time if self.instance else None)
        if start and end and start >= end:
            raise serializers.ValidationError({"custom_end_time": "custom_end_time must be later than custom_start_time."})
        return attrs


class SlotOverrideRuleSerializer(serializers.ModelSerializer):
    inspector_name = serializers.CharField(source="inspector.name", read_only=True)
    inspector_user_id = serializers.CharField(source="inspector.user_id", read_only=True)
    weekday_name = serializers.CharField(source="get_weekday_display", read_only=True)

    class Meta:
        model = SlotOverrideRule
        fields = [
            "id",
            "rule_type",
            "inspector",
            "inspector_name",
            "inspector_user_id",
            "date",
            "weekday",
            "weekday_name",
            "start_time",
            "end_time",
            "action",
            "reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_time")
        end = attrs.get("end_time")
        if start and end and start >= end:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        rule_type = attrs.get("rule_type")
        inspector = attrs.get("inspector")
        if rule_type == "INSPECTOR" and not inspector and not getattr(self.instance, "inspector", None):
            raise serializers.ValidationError({"inspector": "Inspector is required when rule_type is INSPECTOR."})
        return attrs


