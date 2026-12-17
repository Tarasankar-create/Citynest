from django.contrib import admin
from django.utils import timezone
from .models import (
    DailyAnalyticsSnapshot,
    CityMarketInsight,
    CityPriceTrendSnapshot,
    GovtRegistrationBenchmark,
)


@admin.register(DailyAnalyticsSnapshot)
class DailyAnalyticsSnapshotAdmin(admin.ModelAdmin):
    list_display = ["date", "total_users_count", "total_listings_count", "revenue_today", "deals_closed_today"]
    list_filter = ["date"]


@admin.register(CityMarketInsight)
class CityMarketInsightAdmin(admin.ModelAdmin):
    list_display = [
        "city_name",
        "state_name",
        "median_asking_price_per_sqft",
        "active_listings_count",
        "last_synced_at",
        "updated_at",
    ]
    search_fields = ["city_name", "state_name"]
    readonly_fields = ["last_synced_at", "created_at", "updated_at"]
    actions = ["sync_selected_cities"]

    @admin.action(description="Sync selected cities with live marketplace data now")
    def sync_selected_cities(self, request, queryset):
        from .reef_insights_svc import sync_city_market_insight
        count = 0
        for item in queryset:
            sync_city_market_insight(item.city_name)
            count += 1
        self.message_user(request, f"Successfully refreshed market insights for {count} cities.")


@admin.register(CityPriceTrendSnapshot)
class CityPriceTrendSnapshotAdmin(admin.ModelAdmin):
    list_display = [
        "city_name",
        "quarter_label",
        "snapshot_date",
        "median_price_per_sqft",
        "avg_price_per_sqft",
        "active_listings_count",
        "govt_registered_rate_per_sqft",
    ]
    list_filter = ["city_name", "quarter_label", "snapshot_date"]
    search_fields = ["city_name", "quarter_label"]
    readonly_fields = ["created_at"]


@admin.register(GovtRegistrationBenchmark)
class GovtRegistrationBenchmarkAdmin(admin.ModelAdmin):
    list_display = [
        "city_name",
        "period_label",
        "sales_transactions_count",
        "gross_sales_value_cr",
        "avg_registered_rate_per_sqft",
        "auto_calculate",
        "last_verified_by_admin_at",
        "updated_at",
    ]
    list_filter = ["auto_calculate"]
    search_fields = ["city_name", "source_gazette_reference"]
    readonly_fields = ["created_at", "updated_at"]
    actions = ["recalculate_dynamic_benchmarks", "mark_as_verified"]
    fieldsets = (
        ("City Information", {
            "fields": ("city", "city_name")
        }),
        ("Calculation Mode", {
            "fields": ("auto_calculate", "circle_to_market_ratio")
        }),
        ("Government Registration Metrics", {
            "fields": (
                "period_label",
                "sales_transactions_count",
                "gross_sales_value_cr",
                "avg_registered_rate_per_sqft",
                "headline_text",
            )
        }),
        ("Audit Trail & Compliance", {
            "fields": (
                "source_gazette_reference",
                "last_verified_by_admin_at",
                "notes",
                "created_at",
                "updated_at",
            )
        }),
    )

    @admin.action(description="Recalculate dynamic benchmark values for selected cities")
    def recalculate_dynamic_benchmarks(self, request, queryset):
        count = 0
        for item in queryset:
            insight = CityMarketInsight.objects.filter(city_name__iexact=item.city_name).first()
            median_asking = insight.median_asking_price_per_sqft if insight else None
            item.calculate_dynamic_values(median_asking_price=median_asking)
            item.save()
            count += 1
        self.message_user(request, f"Recalculated dynamic values for {count} cities.")

    @admin.action(description="Mark selected benchmarks as verified by Admin today")
    def mark_as_verified(self, request, queryset):
        updated = queryset.update(last_verified_by_admin_at=timezone.now())
        self.message_user(request, f"Marked {updated} city benchmarks as verified.")
