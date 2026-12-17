from django.urls import path
from .views import (
    # Admin: Provider Management
    AdminInsuranceProviderListCreateView,
    AdminInsuranceProviderDetailView,
    AdminInsuranceProviderToggleActiveView,
    AdminInsuranceProviderStatusView,
    # Admin: Quote & Callback Management (all records)
    AdminInsuranceQuoteListView,
    AdminInsuranceQuoteDetailView,
    AdminInsuranceQuoteStatusView,
    # Admin: Unified Manage Status
    AdminInsuranceManageStatusView,
    # Public: Provider Directory
    PublicInsuranceProviderListView,
    PublicInsuranceProviderDetailView,
    # User: Role-Scoped Quotes & Callbacks
    InsuranceQuoteListCreateView,
    InsuranceQuoteDetailView,
    InsuranceInstantCallbackView,
)

urlpatterns = [
    # ── Public: Root Provider Directory ───────────────────────────────────────
    path("",                        PublicInsuranceProviderListView.as_view(),      name="public-insurance-provider-list-root"),

    # ── Admin: Provider Management ────────────────────────────────────────────
    path("admin/providers/",        AdminInsuranceProviderListCreateView.as_view(), name="admin-insurance-provider-list-create"),
    path("admin/providers/<int:pk>/", AdminInsuranceProviderDetailView.as_view(),   name="admin-insurance-provider-detail"),
    path("admin/providers/<str:identifier>/", AdminInsuranceProviderDetailView.as_view(), name="admin-insurance-provider-detail-str"),
    path("admin/providers/<int:pk>/toggle-active/", AdminInsuranceProviderToggleActiveView.as_view(), name="admin-insurance-provider-toggle-active"),
    path("admin/providers/<str:identifier>/toggle-active/", AdminInsuranceProviderToggleActiveView.as_view(), name="admin-insurance-provider-toggle-active-str"),
    path("admin/providers/<int:pk>/status/", AdminInsuranceProviderStatusView.as_view(), name="admin-insurance-provider-status-pk"),
    path("admin/providers/<str:identifier>/status/", AdminInsuranceProviderStatusView.as_view(), name="admin-insurance-provider-status"),

    # Aliases for /api/admin/insurance/ (single 'admin' in path)
    path("providers/<int:pk>/status/", AdminInsuranceProviderStatusView.as_view(), name="admin-insurance-provider-status-alias-pk"),
    path("providers/<str:identifier>/status/", AdminInsuranceProviderStatusView.as_view(), name="admin-insurance-provider-status-alias"),

    # ── Admin: Quote & Callback Management (all records) ──────────────────────
    path("admin/quotes/",           AdminInsuranceQuoteListView.as_view(),          name="admin-insurance-quote-list"),
    path("admin/quotes/<int:pk>/",  AdminInsuranceQuoteDetailView.as_view(),        name="admin-insurance-quote-detail"),
    path("admin/quotes/<str:pk>/",  AdminInsuranceQuoteDetailView.as_view(),        name="admin-insurance-quote-detail-str"),
    path("admin/quotes/<int:pk>/status/", AdminInsuranceQuoteStatusView.as_view(),  name="admin-insurance-quote-status-pk"),
    path("admin/quotes/<str:identifier>/status/", AdminInsuranceQuoteStatusView.as_view(), name="admin-insurance-quote-status"),

    # Aliases for /api/admin/insurance/ (single 'admin' in path)
    path("quotes/<int:pk>/status/", AdminInsuranceQuoteStatusView.as_view(),        name="admin-insurance-quote-status-alias-pk"),
    path("quotes/<str:identifier>/status/", AdminInsuranceQuoteStatusView.as_view(), name="admin-insurance-quote-status-alias"),

    # ── Admin: Manage Status Unified Routes ───────────────────────────────────
    path("admin/manage/<str:identifier>/status/", AdminInsuranceManageStatusView.as_view(), name="admin-insurance-manage-status"),
    path("admin/manage/<int:identifier>/status/", AdminInsuranceManageStatusView.as_view(), name="admin-insurance-manage-status-pk"),
    path("manage/<str:identifier>/status/", AdminInsuranceManageStatusView.as_view(), name="insurance-manage-status-alias"),
    path("manage/<int:identifier>/status/", AdminInsuranceManageStatusView.as_view(), name="insurance-manage-status-alias-pk"),
    path("admin/manage/providers/<str:identifier>/status/", AdminInsuranceProviderStatusView.as_view(), name="admin-insurance-manage-provider-status"),
    path("admin/manage/quotes/<str:identifier>/status/", AdminInsuranceQuoteStatusView.as_view(), name="admin-insurance-manage-quote-status"),

    # ── Public: Provider Directory & Comparison ───────────────────────────────
    path("providers/",              PublicInsuranceProviderListView.as_view(),      name="public-insurance-provider-list"),
    path("providers/<str:identifier>/", PublicInsuranceProviderDetailView.as_view(), name="public-insurance-provider-detail"),
    path("<int:identifier>/",       PublicInsuranceProviderDetailView.as_view(),    name="public-insurance-provider-detail-id-root"),

    # ── User: Quote Requests (role-scoped GET) ────────────────────────────────
    path("quotes/",                 InsuranceQuoteListCreateView.as_view(),         name="insurance-quote-list-create"),
    path("quotes/<int:pk>/",        InsuranceQuoteDetailView.as_view(),             name="insurance-quote-detail"),
    path("quotes/<str:pk>/",        InsuranceQuoteDetailView.as_view(),             name="insurance-quote-detail-str"),
    path("quotes/<str:identifier>/status/", AdminInsuranceQuoteStatusView.as_view(), name="insurance-user-quote-status"),
    path("quote/",                  InsuranceQuoteListCreateView.as_view(),         name="insurance-quote-alias"),

    # ── User: 30-Minute Callback ──────────────────────────────────────────────
    path("request-callback/",       InsuranceInstantCallbackView.as_view(),         name="insurance-instant-callback"),
    path("callback/",               InsuranceInstantCallbackView.as_view(),         name="insurance-callback-alias"),
]
