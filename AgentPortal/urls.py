from django.urls import path
from .views import (
    AgentPropertyListView,
    AgentPropertyDetailView,
    AgentStartChecklistView,
    AgentSaveChecklistView,
    AgentSendOwnerOTPView,
    AgentVerifyOwnerOTPView,
    AgentRejectVerificationView,
    AgentRecordMissedVisitView,
    AgentDeleteChecklistPhotoView,
    AgentDashboardView,
    AgentMyEnquiriesView,
    AgentEnquiryDetailView,
    AgentClaimCallbackView,
    AgentMyCommissionView,
    AgentAvailabilityView,
)

urlpatterns = [
    # 1. Central Operational Dashboard
    path("dashboard/", AgentDashboardView.as_view(), name="agent-dashboard"),

    # 2. Leads & Enquiry CRM
    path("my-enquiries/", AgentMyEnquiriesView.as_view(), name="agent-my-enquiries"),
    path("my-enquiries/<int:pk>/", AgentEnquiryDetailView.as_view(), name="agent-enquiry-detail"),
    path("callbacks/<int:pk>/claim/", AgentClaimCallbackView.as_view(), name="agent-claim-callback"),

    # 3. Availability & Working Hours Roster
    path("availability/", AgentAvailabilityView.as_view(), name="agent-availability"),

    # 4. Earnings & Commission Hub
    path("my-commission/", AgentMyCommissionView.as_view(), name="agent-my-commission"),

    # 5. Properties & Field Verification Checklist
    path("properties/", AgentPropertyListView.as_view(), name="agent-properties-list"),
    path("properties/<str:listing_id>/", AgentPropertyDetailView.as_view(), name="agent-properties-detail"),
    path("properties/<str:listing_id>/start-checklist/", AgentStartChecklistView.as_view(), name="agent-properties-start-checklist"),
    path("properties/<str:listing_id>/checklist/save/", AgentSaveChecklistView.as_view(), name="agent-properties-save-checklist"),
    path("properties/<str:listing_id>/photos/<int:photo_id>/", AgentDeleteChecklistPhotoView.as_view(), name="agent-properties-delete-photo"),
    path("properties/<str:listing_id>/send-otp/", AgentSendOwnerOTPView.as_view(), name="agent-properties-send-otp"),
    path("properties/<str:listing_id>/verify-otp/", AgentVerifyOwnerOTPView.as_view(), name="agent-properties-verify-otp"),
    path("properties/<str:listing_id>/reject-verification/", AgentRejectVerificationView.as_view(), name="agent-properties-reject-verification"),
    path("properties/<str:listing_id>/missed-visit/", AgentRecordMissedVisitView.as_view(), name="agent-properties-missed-visit"),
]
