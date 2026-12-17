from django.contrib import admin
from .models import City, CityImage, Locality, LocalityImage


class CityImageInline(admin.TabularInline):
    model = CityImage
    extra = 1
    fields = ["image", "caption", "order"]


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "state", "latitude", "longitude", "image", "slug", "is_active", "created_at"]
    list_filter = ["is_active", "state"]
    search_fields = ["name", "state"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [CityImageInline]


class LocalityImageInline(admin.TabularInline):
    model = LocalityImage
    extra = 1
    fields = ["image", "caption", "order"]


@admin.register(Locality)
class LocalityAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "city", "pincode", "latitude", "longitude", "image", "slug", "is_active", "created_at"]
    list_filter = ["is_active", "city"]
    search_fields = ["name", "pincode", "city__name"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [LocalityImageInline]


@admin.register(CityImage)
class CityImageAdmin(admin.ModelAdmin):
    list_display = ["id", "city", "image", "caption", "order", "uploaded_at"]
    list_filter = ["city"]


@admin.register(LocalityImage)
class LocalityImageAdmin(admin.ModelAdmin):
    list_display = ["id", "locality", "image", "caption", "order", "uploaded_at"]
    list_filter = ["locality__city"]
