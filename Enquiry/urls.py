from django.urls import path
from .views import (
    AdminEnquiryBulkActionView,
    AdminEnquiryDetailView,
    AdminEnquiryExportView,
    AdminEnquiryFollowUpView,
    AdminEnquiryListCreateView,
    BuyerCreditsView,
    ContactRevealView,
    EnquiryDetailView,
    EnquiryListCreateView,
    PropertyEnquiriesSummaryView,
    InstantCallbackDetailView,
    InstantCallbackListCreateView,
)

urlpatterns = [
    # Enquiries (Buyer & Public)
    path("enquiries/", EnquiryListCreateView.as_view(), name="enquiry-list-create"),
    path("enquiries/<int:pk>/", EnquiryDetailView.as_view(), name="enquiry-detail"),
    path("properties-summary/", PropertyEnquiriesSummaryView.as_view(), name="enquiry-properties-summary"),

    # Instant Callbacks
    path("callbacks/", InstantCallbackListCreateView.as_view(), name="callback-list-create"),
    path("callbacks/<int:pk>/", InstantCallbackDetailView.as_view(), name="callback-detail"),

    # Contact Reveal (Credit Gated)
    path("reveal-contact/<str:listing_id>/", ContactRevealView.as_view(), name="reveal-contact"),
    path("credits/my/", BuyerCreditsView.as_view(), name="my-credits"),

    # Admin Enquiry & Lead Management Endpoints ("View" Action, Follow-ups, Bulk Actions, Export)
    path("admin/enquiries/", AdminEnquiryListCreateView.as_view(), name="admin-enquiry-list-create"),
    path("admin/enquiries/<str:pk>/", AdminEnquiryDetailView.as_view(), name="admin-enquiry-detail"),
    path("admin/enquiries/<str:pk>/follow-ups/", AdminEnquiryFollowUpView.as_view(), name="admin-enquiry-follow-up"),
    path("admin/enquiries/bulk/action/", AdminEnquiryBulkActionView.as_view(), name="admin-enquiry-bulk-action"),
    path("admin/enquiries/export/csv/", AdminEnquiryExportView.as_view(), name="admin-enquiry-export"),
]

