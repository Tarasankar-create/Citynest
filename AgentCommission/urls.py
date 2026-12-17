from django.urls import path
from .views import (
    BrokerageConfigListCreateView,
    BrokerageConfigDetailView,
    CommissionRuleListCreateView,
    CommissionRuleDetailView,
    AdminCommissionAgentsView,
    CommissionSummaryKPIView,
    CommissionReportView,
    CalculateCommissionPreviewView,
    CommissionDealListCreateView,
    CommissionDealDetailView,
    CommissionDealExportCSVView,
    CommissionDealInvoiceView,
    AgentPayoutListCreateView,
    AgentPayoutDetailView,
    AgentPayoutReverseView,
    AgentPayoutExportCSVView,
    AgentBankProfileView,
    AgentMyEarningsView,
    PlatformRevenueSummaryView,
)

urlpatterns = [
    # Manage Brokerage Configurations
    path("brokerage-configs/", BrokerageConfigListCreateView.as_view(), name="brokerage-config-list"),
    path("brokerage-configs/<int:pk>/", BrokerageConfigDetailView.as_view(), name="brokerage-config-detail"),

    # Commission Rules (Global & Agent)
    path("rules/", CommissionRuleListCreateView.as_view(), name="commission-rule-list"),
    path("rules/<str:pk>/", CommissionRuleDetailView.as_view(), name="commission-rule-detail"),

    # Helper & Admin Endpoints for Commission UI
    path("agents/", AdminCommissionAgentsView.as_view(), name="commission-agents"),
    path("summary/", CommissionSummaryKPIView.as_view(), name="commission-summary"),
    path("reports/", CommissionReportView.as_view(), name="commission-reports"),

    # Deal Ledger, Export, Split Calculator, and Invoices
    path("deals/calculate-preview/", CalculateCommissionPreviewView.as_view(), name="commission-calculate-preview"),
    path("deals/export/", CommissionDealExportCSVView.as_view(), name="commission-deal-export"),
    path("deals/", CommissionDealListCreateView.as_view(), name="commission-deal-list"),
    path("deals/<str:deal_id>/invoice/", CommissionDealInvoiceView.as_view(), name="commission-deal-invoice"),
    path("deals/<str:deal_id>/", CommissionDealDetailView.as_view(), name="commission-deal-detail"),

    # Agent Payouts, Export, Reverse & Earnings
    path("payouts/export/", AgentPayoutExportCSVView.as_view(), name="agent-payout-export"),
    path("payouts/", AgentPayoutListCreateView.as_view(), name="agent-payout-list"),
    path("payouts/<str:pk>/reverse/", AgentPayoutReverseView.as_view(), name="agent-payout-reverse"),
    path("payouts/<str:pk>/", AgentPayoutDetailView.as_view(), name="agent-payout-detail"),
    path("agent/banking-profile/", AgentBankProfileView.as_view(), name="agent-banking-profile"),
    path("agent/my-earnings/", AgentMyEarningsView.as_view(), name="agent-my-earnings"),

    # Platform Revenue Analytics
    path("revenue/summary/", PlatformRevenueSummaryView.as_view(), name="platform-revenue-summary"),
]

