from django.contrib import admin

from .models import (
    AmenitiesConfig,
    FacingConfig,
    FurnishingConfig,
    HeroScrollImageConfig,
    ListingTypeConfig,
    ParkingTypeConfig,
    PossessionTypeConfig,
    PropertyTypeConfig,
    RentAgreementServiceConfig,
    UnitTypeConfig,
)


@admin.register(PropertyTypeConfig)
class PropertyTypeConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "property_type_name", "description", "status", "created_at", "updated_at")
    list_filter = ("status",)
    search_fields = ("property_type_name",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(UnitTypeConfig)
class UnitTypeConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "unit_value", "description", "status", "created_at", "updated_at")
    list_filter = ("status",)
    search_fields = ("unit_value",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(FurnishingConfig)
class FurnishingConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "furnishing_name", "description", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("furnishing_name",)
    readonly_fields = ("created", "updated")


@admin.register(FacingConfig)
class FacingConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "facing_name", "description", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("facing_name",)
    readonly_fields = ("created", "updated")


@admin.register(AmenitiesConfig)
class AmenitiesConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "amenity_name", "icon", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("amenity_name",)
    readonly_fields = ("created", "updated")


@admin.register(ListingTypeConfig)
class ListingTypeConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "type_name", "description", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("type_name",)
    readonly_fields = ("created", "updated")


@admin.register(PossessionTypeConfig)
class PossessionTypeConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "type_name", "description", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("type_name",)
    readonly_fields = ("created", "updated")


@admin.register(ParkingTypeConfig)
class ParkingTypeConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "type_name", "description", "status", "created", "updated")
    list_filter = ("status",)
    search_fields = ("type_name",)
    readonly_fields = ("created", "updated")


@admin.register(RentAgreementServiceConfig)
class RentAgreementServiceConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "service_name", "description", "status", "created_at", "updated_at")
    list_filter = ("status",)
    search_fields = ("service_name", "description")
    readonly_fields = ("created_at", "updated_at")


@admin.register(HeroScrollImageConfig)
class HeroScrollImageConfigAdmin(admin.ModelAdmin):
    list_display = ("id", "image_preview", "image", "status", "created_at", "updated_at")
    list_filter = ("status",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Preview")
    def image_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        if obj.image and hasattr(obj.image, "url"):
            return format_html(
                '<img src="{}" style="height:36px; max-width:90px; object-fit:cover; border-radius:4px;" />',
                obj.image.url,
            )
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No image</span>')
