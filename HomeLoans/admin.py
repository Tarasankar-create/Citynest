from django.contrib import admin
from .models import BankPartner, BankListing, LoanProduct, HomeLoanApplication, LoanCounter


class LoanProductInline(admin.TabularInline):
    model = LoanProduct
    extra = 1


@admin.register(BankPartner)
class BankPartnerAdmin(admin.ModelAdmin):
    list_display = ["bank_name", "bank_code", "interest_rate_min", "interest_rate_max", "max_tenure_years", "is_featured", "is_active"]
    list_filter = ["is_featured", "is_active"]
    search_fields = ["bank_name", "bank_code"]
    inlines = [LoanProductInline]


@admin.register(BankListing)
class BankListingAdmin(admin.ModelAdmin):
    list_display = ["bank_name", "sub_loan_type", "interest_rate", "contact_person", "mobile_number", "email", "is_active", "created_at"]
    list_filter = ["sub_loan_type", "is_active"]
    search_fields = ["bank_name", "contact_person", "mobile_number", "email"]


@admin.register(HomeLoanApplication)
class HomeLoanApplicationAdmin(admin.ModelAdmin):
    list_display = ["application_id", "applicant_name", "mobile", "bank", "loan_amount_required", "status", "assigned_agent", "created_at"]
    list_filter = ["status", "loan_type", "employment_type"]
    search_fields = ["application_id", "applicant_name", "mobile", "city"]


@admin.register(LoanCounter)
class LoanCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]

