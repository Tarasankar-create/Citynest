from django.contrib import admin
from .models import (
    BrokerageConfig,
    CommissionRule,
    CommissionDeal,
    AgentPayout,
    CommissionCounter,
    AgentBankProfile,
)


@admin.register(BrokerageConfig)
class BrokerageConfigAdmin(admin.ModelAdmin):
    list_display = ["category", "enable_brokerage", "brokerage_percentage", "buyer_platform_fee", "brokerage_cap", "is_active"]
    list_filter = ["enable_brokerage", "is_active"]


@admin.register(CommissionRule)
class CommissionRuleAdmin(admin.ModelAdmin):
    list_display = [
        "rule_id",
        "name",
        "scope",
        "agent",
        "commission_type",
        "commission_rate_percentage",
        "fixed_amount",
        "effective_from",
        "effective_to",
        "is_active",
    ]
    list_filter = ["scope", "commission_type", "is_active", "category"]
    search_fields = ["rule_id", "name", "agent__name", "agent__user_id"]


@admin.register(CommissionDeal)
class CommissionDealAdmin(admin.ModelAdmin):
    list_display = ["deal_id", "agent", "category", "property_title", "deal_value", "total_commission", "agent_payout", "platform_revenue", "status", "deal_date"]
    list_filter = ["status", "category", "deal_date"]
    search_fields = ["deal_id", "property_title", "agent__name", "client_name"]


@admin.register(AgentPayout)
class AgentPayoutAdmin(admin.ModelAdmin):
    list_display = ["payout_id", "agent", "amount", "payment_method", "transaction_reference", "status", "paid_at"]
    list_filter = ["status", "payment_method", "paid_at"]
    search_fields = ["payout_id", "agent__name", "transaction_reference"]


@admin.register(CommissionCounter)
class CommissionCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]


@admin.register(AgentBankProfile)
class AgentBankProfileAdmin(admin.ModelAdmin):
    list_display = ["agent", "beneficiary_name", "bank_name", "bank_account_number", "bank_ifsc", "upi_id", "pan_number", "is_verified", "updated_at"]
    list_filter = ["is_verified", "created_at"]
    search_fields = ["agent__name", "agent__user_id", "beneficiary_name", "bank_account_number", "upi_id", "pan_number"]
