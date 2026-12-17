from django.contrib import admin
from .models import ComparisonList, Wishlist


@admin.register(Wishlist)
class WishlistAdmin(admin.ModelAdmin):
    list_display = ["user", "listing", "created_at"]
    search_fields = ["user__name", "user__mobile_number", "user__user_id", "listing__listing_title", "listing__listing_id"]
    list_filter = ["created_at"]
    raw_id_fields = ["user", "listing"]


@admin.register(ComparisonList)
class ComparisonListAdmin(admin.ModelAdmin):
    list_display = ["user", "session_key", "share_uuid", "updated_at"]
    search_fields = ["user__name", "user__mobile_number", "share_uuid"]
    list_filter = ["updated_at"]