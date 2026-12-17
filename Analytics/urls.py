from django.urls import path
from .views import (
    AdminCityPerformanceView,
    AdminDashboardOverviewView,
    AdminDataExportView,
    AdminRevenueChartView,
    AdminRevenuePageView,
    AgentDashboardAnalyticsView,
    CityNestAgentDashboardAnalyticsView,
    BuilderAgentDashboardAnalyticsView,
    BuilderDashboardAnalyticsView,
    BuyerDashboardAnalyticsView,
    OwnerDashboardAnalyticsView,
    PropertyPriceInsightsView,
)

urlpatterns = [
    # Public Property Price Insights (4-Card Market Analytics)
    path("price-insights/", PropertyPriceInsightsView.as_view(), name="property-price-insights"),

    # Admin Executive Analytics & KPIs
    path("admin/dashboard/", AdminDashboardOverviewView.as_view(), name="admin-dashboard-overview"),
    path("admin/revenue/", AdminRevenuePageView.as_view(), name="admin-revenue-page"),
    path("admin/revenue-charts/", AdminRevenueChartView.as_view(), name="admin-revenue-charts"),
    path("admin/city-performance/", AdminCityPerformanceView.as_view(), name="admin-city-performance"),
    path("admin/export/<str:report_type>/", AdminDataExportView.as_view(), name="admin-data-export"),

    # Role-Specific Dashboards
    path("owner/dashboard/", OwnerDashboardAnalyticsView.as_view(), name="owner-dashboard-analytics"),
    path("buyer/dashboard/", BuyerDashboardAnalyticsView.as_view(), name="buyer-dashboard-analytics"),
    path("agent/dashboard/", AgentDashboardAnalyticsView.as_view(), name="agent-dashboard-analytics"),
    path("city-nest-agent/dashboard/", CityNestAgentDashboardAnalyticsView.as_view(), name="citynest-agent-dashboard-analytics"),
    path("builder-agent/dashboard/", BuilderAgentDashboardAnalyticsView.as_view(), name="builder-agent-dashboard-analytics"),
    path("builder/dashboard/", BuilderDashboardAnalyticsView.as_view(), name="builder-dashboard-analytics"),
]
