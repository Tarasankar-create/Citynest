from django.contrib import admin

from .models import (
    AgentAvailability,
    BusinessHoursConfig,
    DateRule,
    SlotOverrideRule,
    WeekdayRule,
)


@admin.register(BusinessHoursConfig)
class BusinessHoursConfigAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "business_start_time",
        "business_end_time",
        "slot_duration_minutes",
        "cooldown_gap_minutes",
        "payment_hold_minutes",
        "is_active",
        "updated_at",
    )
    list_editable = (
        "business_start_time",
        "business_end_time",
        "slot_duration_minutes",
        "cooldown_gap_minutes",
        "payment_hold_minutes",
        "is_active",
    )


@admin.register(WeekdayRule)
class WeekdayRuleAdmin(admin.ModelAdmin):
    list_display = ("weekday", "is_open", "custom_start_time", "custom_end_time", "updated_at")
    list_editable = ("is_open", "custom_start_time", "custom_end_time")
    list_filter = ("is_open",)


@admin.register(DateRule)
class DateRuleAdmin(admin.ModelAdmin):
    list_display = ("date", "is_open", "reason", "custom_start_time", "custom_end_time", "updated_at")
    list_editable = ("is_open", "reason")
    list_filter = ("is_open", "date")
    search_fields = ("reason",)


@admin.register(SlotOverrideRule)
class SlotOverrideRuleAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "rule_type",
        "inspector",
        "action",
        "start_time",
        "end_time",
        "date",
        "weekday",
        "reason",
        "created_at",
    )
    list_filter = ("rule_type", "action", "date", "weekday")
    search_fields = ("reason", "inspector__user_id", "inspector__name")
    raw_id_fields = ("inspector",)


@admin.register(AgentAvailability)
class AgentAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("id", "agent", "date", "availability_status", "start_time", "end_time", "created", "updated")
    list_filter = ("availability_status", "date")
    search_fields = ("agent__user_id", "agent__name")
    raw_id_fields = ("agent",)
    readonly_fields = ("created", "updated")

