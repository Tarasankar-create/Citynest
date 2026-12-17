from django.contrib import admin
from .models import (
    RentAgreementRequest,
    InsurancePolicy,
    ServiceRequest,
    RentAgreementCounter,
    ServiceRequestCounter,
)


@admin.register(RentAgreementRequest)
class RentAgreementRequestAdmin(admin.ModelAdmin):
    list_display = ["agreement_id", "service_name", "name", "email", "phone_number", "terms_accepted", "request_callback", "status", "assigned_expert", "created_at"]
    list_filter = ["status", "terms_accepted", "request_callback", "service"]
    search_fields = ["agreement_id", "service_name", "name", "email", "phone_number"]


@admin.register(InsurancePolicy)
class InsurancePolicyAdmin(admin.ModelAdmin):
    list_display = ["plan_name", "company_name", "coverage_type", "claim_settlement_ratio", "starting_annual_premium", "is_featured", "is_active"]
    list_filter = ["coverage_type", "is_featured", "is_active"]
    search_fields = ["plan_name", "company_name"]


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ["request_id", "service_type", "client_name", "client_mobile", "city", "status", "assigned_expert", "created_at"]
    list_filter = ["service_type", "status", "city"]
    search_fields = ["request_id", "client_name", "client_mobile", "city"]


@admin.register(RentAgreementCounter)
class RentAgreementCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]


@admin.register(ServiceRequestCounter)
class ServiceRequestCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]
