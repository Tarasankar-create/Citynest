from django.contrib import admin
from .models import Enquiry, InstantCallback, ContactRevealCredit, RevealedContact


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "mobile", "listing_id", "enquiry_type", "status", "assigned_agent", "created_at"]
    list_filter = ["status", "enquiry_type"]
    search_fields = ["name", "mobile", "email", "listing_id"]


@admin.register(InstantCallback)
class InstantCallbackAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "mobile", "preferred_time", "status", "assigned_agent", "created_at"]
    list_filter = ["status"]
    search_fields = ["name", "mobile"]


@admin.register(ContactRevealCredit)
class ContactRevealCreditAdmin(admin.ModelAdmin):
    list_display = ["buyer", "credits_total", "credits_used", "credits_remaining", "updated_at"]
    search_fields = ["buyer__user_id", "buyer__name", "buyer__mobile_number"]


@admin.register(RevealedContact)
class RevealedContactAdmin(admin.ModelAdmin):
    list_display = ["buyer", "listing_id", "revealed_at"]
    search_fields = ["buyer__user_id", "listing_id"]
