from django.contrib import admin
from .models import InspectionSlot, InspectionReminder, InspectionAssignmentLog


@admin.register(InspectionSlot)
class InspectionSlotAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "listing_id",
        "agent",
        "buyer_name",
        "slot_start",
        "slot_end",
        "status",
        "booking_source",
        "actual_check_in",
        "actual_check_out",
    ]
    list_filter = ["status", "booking_source"]
    search_fields = ["listing_id", "buyer_name", "buyer_mobile", "agent__user_id", "agent__name"]
    raw_id_fields = ["agent", "created_by_agent"]


@admin.register(InspectionAssignmentLog)
class InspectionAssignmentLogAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "slot",
        "assigned_agent",
        "previous_agent",
        "assigned_by",
        "action_type",
        "was_forced",
        "created_at",
    ]
    list_filter = ["action_type", "was_forced"]
    search_fields = ["slot__listing_id", "assigned_agent__user_id", "reason"]
    raw_id_fields = ["slot", "assigned_agent", "previous_agent", "assigned_by"]
    readonly_fields = ["created_at"]


@admin.register(InspectionReminder)
class InspectionReminderAdmin(admin.ModelAdmin):
    list_display = ["slot", "reminder_type", "sent_at"]

