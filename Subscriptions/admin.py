from django.contrib import admin
from .models import SubscriptionPlan, UserSubscription


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "plan_type",
        "role_type",
        "service_provider_type",
        "code",
        "price",
        "gst_percentage",
        "currency",
        "billing_cycle",
        "duration_days",
        "max_listings",
        "max_contact_reveals",
        "display_order",
        "is_popular",
        "is_active",
    ]
    list_filter = ["plan_type", "role_type", "service_provider_type", "billing_cycle", "is_active", "is_popular"]
    search_fields = ["name", "code", "service_provider_type"]
    prepopulated_fields = {"code": ("name",)}


@admin.register(UserSubscription)
class UserSubscriptionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "plan",
        "status",
        "started_at",
        "expires_at",
        "auto_renew",
        "razorpay_order_id",
    ]
    list_filter = ["status", "plan__role_type"]
    search_fields = ["user__user_id", "user__name", "user__mobile_number", "razorpay_order_id"]
