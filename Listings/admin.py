from django.contrib import admin
from .models import (
    AgentCityAssignment,
    ListingDraft,
    PropertyBoostPlan,
    PropertyListing,
    PropertyMedia,
    PropertyVerificationChecklist,
    PropertyVerificationPhoto,
    VerificationFeeConfig,
    ListingLifecycleConfig,
    PropertyRequest,
    PropertyRequestMedia,
)


class PropertyRequestMediaInline(admin.TabularInline):
    model = PropertyRequestMedia
    extra = 0
    readonly_fields = ("media_preview", "file", "file_type", "document_type", "original_name", "uploaded_at")

    @admin.display(description="Preview")
    def media_preview(self, obj):
        from django.utils.html import format_html
        if obj.file and hasattr(obj.file, "url") and str(obj.file_type).lower() == "image":
            return format_html('<img src="{}" style="height:50px; max-width:90px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.file.url)
        return "-"


@admin.register(PropertyRequest)
class PropertyRequestAdmin(admin.ModelAdmin):
    list_display = (
        "request_id",
        "ad_preview",
        "submitter_name",
        "submitter_email",
        "submitter_phone",
        "user",
        "city",
        "plan_name",
        "amount_paid",
        "status",
        "payment_status",
        "is_banner_posted",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_status",
        "is_banner_posted",
        "city",
        "post_type",
    )
    search_fields = (
        "request_id",
        "submitter_name",
        "submitter_email",
        "submitter_phone",
        "user__user_id",
        "user__name",
        "city",
        "locality",
    )
    raw_id_fields = ("user", "plan", "banner_campaign")
    inlines = [PropertyRequestMediaInline]

    @admin.display(description="Ad Image")
    def ad_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        first_media = obj.media_files.filter(file_type="image").first() or obj.media_files.first()
        if first_media and first_media.file and hasattr(first_media.file, "url"):
            return format_html('<img src="{}" style="height:40px; max-width:75px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', first_media.file.url)
        if getattr(obj, "images_urls", None) and len(obj.images_urls) > 0:
            return format_html('<img src="{}" style="height:40px; max-width:75px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.images_urls[0])
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No image</span>')


class PropertyMediaInline(admin.TabularInline):
    model = PropertyMedia
    extra = 0
    readonly_fields = ("image_thumbnail",)

    @admin.display(description="Thumbnail")
    def image_thumbnail(self, obj):
        from django.utils.html import format_html
        if obj.image and hasattr(obj.image, "url"):
            return format_html('<img src="{}" style="height:60px; max-width:100px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.image.url)
        return "-"


class PropertyVerificationChecklistInline(admin.StackedInline):
    model = PropertyVerificationChecklist
    extra = 0
    readonly_fields = ("agent", "verified_at", "otp_verified", "otp", "otp_expiry", "created_at", "updated_at")


class PropertyVerificationPhotoInline(admin.TabularInline):
    model = PropertyVerificationPhoto
    extra = 0
    readonly_fields = ("image_thumbnail", "image", "uploaded_at")

    @admin.display(description="Thumbnail")
    def image_thumbnail(self, obj):
        from django.utils.html import format_html
        if obj.image and hasattr(obj.image, "url"):
            return format_html('<img src="{}" style="height:60px; max-width:100px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.image.url)
        return "-"


@admin.register(PropertyListing)
class PropertyListingAdmin(admin.ModelAdmin):
    list_display = (
        "listing_id", "photo_preview", "listing_title", "user", "property_type",
        "city", "property_price", "is_featured", "is_popular", "views_count",
        "verification_status", "moderation_status", "is_active", "created_at"
    )
    list_filter = (
        "is_featured", "is_popular", "city", "property_type",
        "listing_type", "verification_status", "moderation_status", "is_active"
    )
    list_editable = ("is_featured", "is_popular", "is_active")
    search_fields = ("listing_id", "listing_title", "user", "city", "locality")
    inlines = [PropertyMediaInline, PropertyVerificationChecklistInline]

    @admin.display(description="Photo")
    def photo_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        first_media = obj.media_files.first()
        if first_media and first_media.image and hasattr(first_media.image, "url"):
            return format_html('<img src="{}" style="width:45px; height:45px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;" />', first_media.image.url)
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No photo</span>')
    actions = [
        "mark_as_popular",
        "remove_popular",
        "mark_as_featured_30_days",
        "remove_featured",
    ]

    @admin.action(description="Mark selected as Popular (🔥)")
    def mark_as_popular(self, request, queryset):
        count = queryset.update(is_popular=True, is_popular_manual=True)
        self.message_user(request, f"{count} listing(s) marked as popular.")

    @admin.action(description="Remove Popular tag")
    def remove_popular(self, request, queryset):
        count = queryset.update(is_popular=False, is_popular_manual=False)
        self.message_user(request, f"{count} listing(s) removed from popular.")

    @admin.action(description="Mark selected as Featured (⭐ 30 Days)")
    def mark_as_featured_30_days(self, request, queryset):
        from django.utils import timezone
        from datetime import timedelta
        now = timezone.now()
        count = queryset.update(
            is_featured=True,
            featured_at=now,
            featured_until=now + timedelta(days=30),
        )
        self.message_user(request, f"{count} listing(s) marked as featured for 30 days.")

    @admin.action(description="Remove Featured status")
    def remove_featured(self, request, queryset):
        count = queryset.update(is_featured=False, featured_until=None)
        self.message_user(request, f"{count} listing(s) removed from featured.")


@admin.register(PropertyBoostPlan)
class PropertyBoostPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "duration_days", "price", "badge_text", "is_popular", "is_active", "display_order")
    list_filter = ("is_active", "is_popular")
    list_editable = ("price", "is_popular", "is_active", "display_order")


@admin.register(PropertyVerificationChecklist)
class PropertyVerificationChecklistAdmin(admin.ModelAdmin):
    list_display = (
        "listing", "agent", "ownership_doc_type", "ownership_verified",
        "owner_id_doc_type", "owner_id_verified", "photos_verified",
        "otp_verified", "verified_at"
    )
    list_filter = ("ownership_verified", "owner_id_verified", "photos_verified", "otp_verified", "ownership_doc_type", "owner_id_doc_type")
    search_fields = ("listing__listing_id", "listing__listing_title", "agent__name", "notes")
    inlines = [PropertyVerificationPhotoInline]


@admin.register(ListingDraft)
class ListingDraftAdmin(admin.ModelAdmin):
    list_display = ("user", "step", "updated_at")
    search_fields = ("user",)


@admin.register(VerificationFeeConfig)
class VerificationFeeConfigAdmin(admin.ModelAdmin):
    list_display = ("fee_amount", "updated_at")


@admin.register(AgentCityAssignment)
class AgentCityAssignmentAdmin(admin.ModelAdmin):
    list_display = ("agent", "assigned_city")


@admin.register(ListingLifecycleConfig)
class ListingLifecycleConfigAdmin(admin.ModelAdmin):
    list_display = ("require_kyc_for_listing", "enforce_one_time_free_trial", "max_free_trial_claims_per_user", "updated_at")

