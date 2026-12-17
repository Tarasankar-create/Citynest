from rest_framework import serializers
from .models import InspectionSlot, InspectionReminder, InspectionAssignmentLog
from LoginAccess.models import Admin, UserRoles



class InspectionSlotSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="agent.name", read_only=True)
    agent_id = serializers.CharField(source="agent.user_id", read_only=True)

    class Meta:
        model = InspectionSlot
        fields = [
            "id", "listing_id", "agent", "agent_id", "agent_name",
            "buyer_name", "buyer_mobile", "scheduled_datetime",
            "slot_start", "slot_end", "booking_source",
            "actual_check_in", "actual_check_out",
            "status", "remarks", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class InspectionAssignmentLogSerializer(serializers.ModelSerializer):
    assigned_agent_name = serializers.CharField(source="assigned_agent.name", read_only=True)
    assigned_agent_id = serializers.CharField(source="assigned_agent.user_id", read_only=True)
    previous_agent_name = serializers.CharField(source="previous_agent.name", read_only=True)
    assigned_by_name = serializers.CharField(source="assigned_by.name", read_only=True)

    class Meta:
        model = InspectionAssignmentLog
        fields = [
            "id",
            "slot",
            "assigned_agent",
            "assigned_agent_id",
            "assigned_agent_name",
            "previous_agent",
            "previous_agent_name",
            "assigned_by",
            "assigned_by_name",
            "action_type",
            "reason",
            "was_forced",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class InspectionSlotCreateSerializer(serializers.ModelSerializer):
    agent = serializers.PrimaryKeyRelatedField(
        queryset=Admin.objects.filter(role=UserRoles.CITY_NEST_AGENT),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = InspectionSlot
        fields = [
            "listing_id", "agent", "buyer_name",
            "buyer_mobile", "scheduled_datetime",
            "slot_start", "slot_end", "booking_source", "remarks",
        ]
        extra_kwargs = {
            "remarks": {"required": False, "allow_blank": True, "allow_null": True},
            "scheduled_datetime": {"required": False},
        }

    def validate(self, attrs):
        from django.utils import timezone
        start = attrs.get("slot_start") or attrs.get("scheduled_datetime")
        end = attrs.get("slot_end")
        if start and start <= timezone.now():
            raise serializers.ValidationError({"scheduled_datetime": "Scheduled datetime must be in the future."})
        if start and end and end <= start:
            raise serializers.ValidationError({"slot_end": "Slot end time must be after slot start time."})
        return attrs


class InspectionSlotUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = InspectionSlot
        fields = [
            "status", "remarks", "scheduled_datetime",
            "slot_start", "slot_end", "agent",
            "actual_check_in", "actual_check_out",
        ]


class InspectionSlotHoldSerializer(serializers.Serializer):
    listing_id = serializers.CharField(max_length=50)
    slot_start = serializers.DateTimeField()
    slot_end = serializers.DateTimeField(required=False)
    buyer_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    buyer_mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate(self, attrs):
        from django.utils import timezone
        start = attrs.get("slot_start")
        end = attrs.get("slot_end")
        if start <= timezone.now():
            raise serializers.ValidationError({"slot_start": "Slot start time must be in the future."})
        if end and end <= start:
            raise serializers.ValidationError({"slot_end": "Slot end time must be after slot start time."})
        return attrs

