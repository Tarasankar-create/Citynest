from django.contrib import admin
from .models import (
    BannerCampaign,
    CityMarketOverview,
    LocalityPriceTrend,
    NewsArticle,
    NewsletterSubscriber,
    PriceAlertSubscription,
    PropertyGuidance,
    TermsAndCondition,
)


@admin.register(NewsArticle)
class NewsArticleAdmin(admin.ModelAdmin):
    list_display = ["title", "description_preview", "news_link", "status", "is_published", "published_at"]
    list_filter = ["status", "is_published"]
    search_fields = ["title", "description", "news_link"]
    fields = ["title", "description", "news_link", "status", "is_published"]

    def description_preview(self, obj):
        desc = obj.description or obj.excerpt or ""
        return (desc[:80] + "...") if len(desc) > 80 else desc
    description_preview.short_description = "Description"


@admin.register(LocalityPriceTrend)
class LocalityPriceTrendAdmin(admin.ModelAdmin):
    list_display = ["locality_name", "city_name", "property_category", "avg_price_per_sqft", "price_change_yoy_percentage", "trend_direction", "rank"]
    list_filter = ["city_name", "property_category", "trend_direction"]
    search_fields = ["locality_name", "city_name"]


@admin.register(CityMarketOverview)
class CityMarketOverviewAdmin(admin.ModelAdmin):
    list_display = ["city_name", "avg_residential_price", "residential_change_yoy", "market_growth_percentage", "updated_at"]


@admin.register(PriceAlertSubscription)
class PriceAlertSubscriptionAdmin(admin.ModelAdmin):
    list_display = ["email", "city_name", "locality_name", "target_price_per_sqft", "created_at"]


@admin.register(BannerCampaign)
class BannerCampaignAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "banner_preview",
        "title",
        "advertiser_name",
        "banner_plan",
        "plan_price",
        "queue_status",
        "placement",
        "target_city",
        "start_date",
        "end_date",
        "is_active",
        "impressions_count",
        "clicks_count",
    ]
    list_filter = ["queue_status", "banner_plan", "placement", "is_active", "target_city"]
    search_fields = ["title", "advertiser_name", "advertiser_email", "target_city"]

    @admin.display(description="Banner")
    def banner_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        if obj.banner_image and hasattr(obj.banner_image, "url"):
            return format_html('<img src="{}" style="height:36px; max-width:85px; object-fit:contain; border-radius:4px; border:1px solid #e2e8f0;" />', obj.banner_image.url)
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No image</span>')


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ["email", "is_active", "subscribed_at"]
    search_fields = ["email"]


@admin.register(TermsAndCondition)
class TermsAndConditionAdmin(admin.ModelAdmin):
    list_display = ["id", "heading", "is_active", "display_order", "updated_at"]
    list_filter = ["is_active"]
    search_fields = ["heading", "description"]


@admin.register(PropertyGuidance)
class PropertyGuidanceAdmin(admin.ModelAdmin):
    list_display = ["id", "title", "slug", "is_active", "display_order", "updated_at"]
    list_filter = ["is_active"]
    search_fields = ["title", "subtitle", "points_heading"]
