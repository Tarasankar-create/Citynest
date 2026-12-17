from django.contrib import admin
from .models import PaymentTransaction, PlatformGSTConfig


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = [
        "transaction_id",
        "user",
        "purpose",
        "total_amount",
        "status",
        "invoice_number",
        "created_at",
    ]
    list_filter = ["purpose", "status", "payment_method", "created_at"]
    search_fields = ["transaction_id", "user__user_id", "user__name", "invoice_number", "gateway_order_id"]
    readonly_fields = ["transaction_id", "invoice_number", "created_at", "updated_at"]


@admin.register(PlatformGSTConfig)
class PlatformGSTConfigAdmin(admin.ModelAdmin):
    list_display = ["gst_percentage", "apply_to_all_plans", "seller_company_name", "seller_gstin", "updated_at"]
    readonly_fields = ["updated_at"]
