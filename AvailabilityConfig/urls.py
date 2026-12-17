from django.urls import path

from .views import (
    AgentAvailabilityBulkView,
    AgentAvailabilityDetailView,
    AgentAvailabilityHistoryView,
    AgentAvailabilityListCreateView,
    AgentAvailabilityStatusView,
    AgentWeeklyScheduleView,
    AllAgentsAvailabilityView,
    BusinessHoursConfigView,
    DateRuleDetailView,
    DateRuleListCreateView,
    SlotOverrideRuleDetailView,
    SlotOverrideRuleListCreateView,
    WeekdayRuleListView,
    DynamicSlotsView,
)

urlpatterns = [
    # ── Dynamic Slot Engine Managed by Admin ───────────────────
    path("slots/", DynamicSlotsView.as_view(), name="dynamic-slots"),

    # ── Agent Daily Roster ──────────────────────────────────────
    path("agent-availability/", AgentAvailabilityListCreateView.as_view(), name="agent-availability-list-create"),
    path("agent-availability/<int:pk>/", AgentAvailabilityDetailView.as_view(), name="agent-availability-detail"),
    path("agent-availability/status/", AgentAvailabilityStatusView.as_view(), name="agent-availability-status"),
    path("agent-availability/bulk/", AgentAvailabilityBulkView.as_view(), name="agent-availability-bulk"),
    path("agent-availability/weekly-schedule/", AgentWeeklyScheduleView.as_view(), name="agent-availability-weekly-schedule"),
    path(
        "agent-availability/agents/<str:agent_id>/history/",
        AgentAvailabilityHistoryView.as_view(),
        name="agent-availability-history",
    ),
    path("agent-availability/all/", AllAgentsAvailabilityView.as_view(), name="agent-availability-all"),

    # ── Slot Management & Precedence Configuration ─────────────
    path("business-hours/", BusinessHoursConfigView.as_view(), name="business-hours-config"),
    path("weekday-rules/", WeekdayRuleListView.as_view(), name="weekday-rules-list"),
    path("date-rules/", DateRuleListCreateView.as_view(), name="date-rules-list-create"),
    path("date-rules/<int:pk>/", DateRuleDetailView.as_view(), name="date-rules-detail"),
    path("slot-overrides/", SlotOverrideRuleListCreateView.as_view(), name="slot-overrides-list-create"),
    path("slot-overrides/<int:pk>/", SlotOverrideRuleDetailView.as_view(), name="slot-overrides-detail"),
]

