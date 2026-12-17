from django.urls import path
from .views import (
    AdminBankListingListCreateView,
    AdminBankListingDetailView,
    PublicBankPartnerListView,
    PublicBankPartnerDetailView,
    EMICalculatorView,
    HomeLoanEligibilityView,
    HomeLoanApplicationListCreateView,
    HomeLoanApplicationDetailView,
    InstantCallbackRequestView,
    LoanTransferListCreateView,
    LoanAgainstPropertyListCreateView,
)

urlpatterns = [
    # Admin Custom Bank Listings (CityNest Admin Portal)
    path("admin/banks/", AdminBankListingListCreateView.as_view(), name="admin-bank-listing-list-create"),
    path("admin/banks/<int:pk>/", AdminBankListingDetailView.as_view(), name="admin-bank-listing-detail"),

    # Public Bank Offers & Directory
    path("banks/", PublicBankPartnerListView.as_view(), name="bank-partner-list"),
    path("offers/", PublicBankPartnerListView.as_view(), name="bank-partner-offers"),
    path("banks/<str:identifier>/", PublicBankPartnerDetailView.as_view(), name="bank-partner-detail"),
    path("bank-listing/", AdminBankListingListCreateView.as_view(), name="public-bank-listing-list"),
    path("bank-listing/<int:pk>/", AdminBankListingDetailView.as_view(), name="public-bank-listing-detail"),
    path("bank-listings/", AdminBankListingListCreateView.as_view(), name="public-bank-listings-list"),
    path("bank-listings/<int:pk>/", AdminBankListingDetailView.as_view(), name="public-bank-listings-detail"),

    # Interactive EMI Calculator Engine
    path("calculator/calculate/", EMICalculatorView.as_view(), name="emi-calculator"),

    # Home Loan Eligibility Evaluation Engine
    path("eligibility/", HomeLoanEligibilityView.as_view(), name="home-loan-eligibility"),
    path("check-eligibility/", HomeLoanEligibilityView.as_view(), name="home-loan-check-eligibility"),

    # 30-Minute Instant Callback Request (/request-callback)
    path("request-callback/", InstantCallbackRequestView.as_view(), name="home-loan-instant-callback"),
    path("request-callback/<int:pk>/", InstantCallbackRequestView.as_view(), name="home-loan-instant-callback-detail"),
    path("callback/", InstantCallbackRequestView.as_view(), name="home-loan-callback-alias"),
    path("callback/<int:pk>/", InstantCallbackRequestView.as_view(), name="home-loan-callback-detail-alias"),

    # Loan Transfer (Home Loan Balance Transfer)
    path("loan-transfer/", LoanTransferListCreateView.as_view(), name="home-loan-transfer"),
    path("transfer/", LoanTransferListCreateView.as_view(), name="home-loan-transfer-alias"),

    # Loan Against Property (LAP)
    path("loan-against-property/", LoanAgainstPropertyListCreateView.as_view(), name="home-loan-against-property"),
    path("lap/", LoanAgainstPropertyListCreateView.as_view(), name="home-loan-lap-alias"),

    # Loan Applications CRM
    path("applications/", HomeLoanApplicationListCreateView.as_view(), name="loan-application-list-create"),
    path("apply/", HomeLoanApplicationListCreateView.as_view(), name="loan-application-apply"),
    path("applications/<str:application_id>/", HomeLoanApplicationDetailView.as_view(), name="loan-application-detail"),
]

