from django.urls import path
from .views import (
    AgentInspectionSlotsView,
    CalendarAvailabilityView,
    DaySlotsAvailabilityView,
    InspectionAssignmentLogsView,
    InspectionQueueView,
    InspectionSlotAdminAssignView,
    InspectionSlotAutoAssignView,
    InspectionSlotCheckInView,
    InspectionSlotCompleteView,
    InspectionSlotDetailView,
    InspectionSlotHoldView,
    InspectionSlotListCreateView,
    InspectionSlotReleaseHoldView,
    InspectionSlotRescheduleView,
    InspectionSlotCancelView,
)

urlpatterns = [
    # ── Slot Discovery & Temporary Hold (Public & Customers) ──
    path("calendar/", CalendarAvailabilityView.as_view(), name="inspection-calendar"),
    path("slots-available/", DaySlotsAvailabilityView.as_view(), name="inspection-slots-available"),
    path("slots/hold/", InspectionSlotHoldView.as_view(), name="inspection-slot-hold"),
    path("slots/<int:pk>/release-hold/", InspectionSlotReleaseHoldView.as_view(), name="inspection-slot-release-hold"),

    # ── Slots CRUD & Queues ───────────────────────────────────
    path("slots/", InspectionSlotListCreateView.as_view(), name="inspection-list-create"),
    path("slots/<int:pk>/", InspectionSlotDetailView.as_view(), name="inspection-detail"),
    path("slots/<int:pk>/auto-assign/", InspectionSlotAutoAssignView.as_view(), name="inspection-auto-assign"),
    path("queue/", InspectionQueueView.as_view(), name="inspection-queue"),
    path("agent/<str:agent_id>/slots/", AgentInspectionSlotsView.as_view(), name="agent-slots"),

    # ── Field Actions & Operations ────────────────────────────
    path("slots/<int:pk>/check-in/", InspectionSlotCheckInView.as_view(), name="inspection-slot-check-in"),
    path("slots/<int:pk>/complete/", InspectionSlotCompleteView.as_view(), name="inspection-slot-complete"),
    path("slots/<int:pk>/assign/", InspectionSlotAdminAssignView.as_view(), name="inspection-slot-admin-assign"),
    path("slots/<int:pk>/reschedule/", InspectionSlotRescheduleView.as_view(), name="inspection-slot-reschedule"),
    path("slots/<int:pk>/cancel/", InspectionSlotCancelView.as_view(), name="inspection-slot-cancel"),
    path("slots/<int:pk>/assignment-logs/", InspectionAssignmentLogsView.as_view(), name="inspection-slot-assignment-logs"),
]

