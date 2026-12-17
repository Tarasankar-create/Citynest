from django.contrib import admin
from .models import InsuranceProvider, InsuranceQuoteRequest


@admin.register(InsuranceProvider)
class InsuranceProviderAdmin(admin.ModelAdmin):
    list_display = ["name", "short_name", "type", "claim_settlement_ratio", "premium_min", "premium_max", "verified", "featured", "is_active"]
    list_filter = ["type", "verified", "featured", "is_active"]
    search_fields = ["name", "short_name", "headquarters", "phone", "email"]
    prepopulated_fields = {"slug": ("short_name",)}


@admin.register(InsuranceQuoteRequest)
class InsuranceQuoteRequestAdmin(admin.ModelAdmin):
    list_display = ["quote_id", "client_name", "client_mobile", "provider", "property_type", "request_type", "status", "created_at"]
    list_filter = ["status", "request_type", "property_type"]
    search_fields = ["quote_id", "client_name", "client_mobile", "client_email"]
    readonly_fields = ["quote_id", "created_at", "updated_at"]
