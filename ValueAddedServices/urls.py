from django.urls import path
from .views import (
    RentAgreementServicePublicListView,
    RentAgreementListCreateView,
    RentAgreementDetailView,
    PublicInsuranceListView,
    PublicInsuranceDetailView,
    ServiceRequestListCreateView,
    ServiceRequestDetailView,
    PartnerForSaleListCreateView,
    LegalConsultationListCreateView,
    PlanApprovalListCreateView,
    PropertyValuationListCreateView,
    PropertyInsuranceQuoteListCreateView,
    InsuranceCallRequestView,
    InteriorsEstimatorCalculateView,
    PropertyListingRequestListCreateView,
)

urlpatterns = [
    # Rent Agreements
    path("rent-agreements/services/", RentAgreementServicePublicListView.as_view(), name="rent-agreement-services-list"),
    path("rent-agreement/services/", RentAgreementServicePublicListView.as_view(), name="rent-agreement-services-list-alias"),
    path("rent-agreements/", RentAgreementListCreateView.as_view(), name="rent-agreement-list-create"),
    path("rent-agreement/", RentAgreementListCreateView.as_view(), name="rent-agreement-create-alias"),
    path("rent-agreements/<str:agreement_id>/", RentAgreementDetailView.as_view(), name="rent-agreement-detail"),
    path("rent-agreement/<str:agreement_id>/", RentAgreementDetailView.as_view(), name="rent-agreement-detail-alias"),

    # Insurance Policies Directory, Quotes & Request a Call
    path("insurance/", PublicInsuranceListView.as_view(), name="insurance-list"),
    path("insurance/<int:pk>/", PublicInsuranceDetailView.as_view(), name="insurance-detail"),
    path("insurance/quote/", PropertyInsuranceQuoteListCreateView.as_view(), name="insurance-quote"),
    path("insurance/quotes/", PropertyInsuranceQuoteListCreateView.as_view(), name="insurance-quotes-alias"),
    path("insurance/request-call/", InsuranceCallRequestView.as_view(), name="insurance-request-call"),
    path("insurance/<int:pk>/request-call/", InsuranceCallRequestView.as_view(), name="insurance-pk-request-call"),
    path("insurance/callback/", InsuranceCallRequestView.as_view(), name="insurance-callback-alias"),
    path("property-insurance/quote/", PropertyInsuranceQuoteListCreateView.as_view(), name="property-insurance-quote"),
    path("property-insurance/", PropertyInsuranceQuoteListCreateView.as_view(), name="property-insurance-alias"),
    path("property-insurance/request-call/", InsuranceCallRequestView.as_view(), name="property-insurance-request-call"),
    path("property-insurance/callback/", InsuranceCallRequestView.as_view(), name="property-insurance-callback-alias"),

    # Partner for Sale (Agent & Channel Partner Onboarding)
    path("partner-for-sale/", PartnerForSaleListCreateView.as_view(), name="vas-partner-for-sale"),
    path("partner-for-sales/", PartnerForSaleListCreateView.as_view(), name="vas-partner-for-sales-alias"),

    # Legal Services & Free Consultation
    path("legal/", LegalConsultationListCreateView.as_view(), name="vas-legal-consultation"),
    path("legal/consultation/", LegalConsultationListCreateView.as_view(), name="vas-legal-consultation-alias"),
    path("legal/book-consultation/", LegalConsultationListCreateView.as_view(), name="vas-legal-book-consultation"),
    path("legal/request-call/", LegalConsultationListCreateView.as_view(), name="vas-legal-request-call"),
    path("legal/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-legal-detail"),

    # Plan Approval Services & Sanctions
    path("plan-approval/", PlanApprovalListCreateView.as_view(), name="vas-plan-approval"),
    path("plan-approvals/", PlanApprovalListCreateView.as_view(), name="vas-plan-approvals-alias"),
    path("plan-approval/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-plan-approval-detail"),
    path("plan-approvals/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-plan-approvals-detail-alias"),

    # Property Valuation Services & 30-Min Callback
    path("property-valuation/", PropertyValuationListCreateView.as_view(), name="vas-property-valuation"),
    path("property-valuations/", PropertyValuationListCreateView.as_view(), name="vas-property-valuations-alias"),
    path("property-valuation/callback/", PropertyValuationListCreateView.as_view(), name="vas-property-valuation-callback"),
    path("property-valuation/request-call/", PropertyValuationListCreateView.as_view(), name="vas-property-valuation-request-call"),
    path("property-valuation/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-property-valuation-detail"),
    path("property-valuations/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-property-valuations-detail-alias"),

    # Unified Service Requests (Valuation, Legal, Plan Sanction, Partner For Sale, Interiors, Property Listing)
    path("requests/", ServiceRequestListCreateView.as_view(), name="vas-request-list-create"),
    path("requests/<str:request_id>/", ServiceRequestDetailView.as_view(), name="vas-request-detail"),

    # Property Listing (Sell or Rent) Requests
    path("property-listing/", PropertyListingRequestListCreateView.as_view(), name="vas-property-listing"),
    path("property-listings/", PropertyListingRequestListCreateView.as_view(), name="vas-property-listings-alias"),

    # Interiors Cost Calculator
    path("interiors-estimator/calculate/", InteriorsEstimatorCalculateView.as_view(), name="interiors-estimator-calculate"),
]
