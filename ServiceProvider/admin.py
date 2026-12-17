from django.contrib import admin
from django.utils import timezone
from datetime import timedelta
from .models import (
    BookingMonthlyCounter,
    PortfolioProject,
    ProviderMedia,
    ProviderServiceListing,
    ProviderServiceListingEditMedia,
    ProviderServiceListingEditRequest,
    ProviderServiceListingMedia,
    ServiceListingEditRequestStatus,
    ServiceBooking,
    ServiceListingMonthlyCounter,
    ServiceListingStatus,
    ServiceProviderKYC,
    ServiceProviderProfile,
    ServiceProviderReview,
    VenueHallDetail,
)


class ProviderMediaInline(admin.TabularInline):
    model = ProviderMedia
    extra = 1


class PortfolioProjectInline(admin.TabularInline):
    model = PortfolioProject
    extra = 1


@admin.register(ServiceProviderProfile)
class ServiceProviderProfileAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "business_name",
        "category",
        "owner_name",
        "city",
        "phone",
        "rating",
        "is_verified",
        "is_featured",
        "featured_until",
        "featured_fee_paid",
        "is_active",
        "created_at",
    ]
    list_filter = ["category", "city", "is_verified", "is_featured", "is_active", "created_at"]
    search_fields = ["business_name", "owner_name", "city", "phone", "user__user_id", "user__phone"]
    list_editable = ["is_verified", "is_featured", "is_active"]
    readonly_fields = ["featured_fee_paid"]
    inlines = [ProviderMediaInline, PortfolioProjectInline]
    actions = [
        "verify_selected_providers",
        "unverify_selected_providers",
        "feature_selected_providers",
        "unfeature_selected_providers",
        "activate_selected_providers",
        "deactivate_selected_providers",
    ]

    @admin.action(description="Verify selected service providers")
    def verify_selected_providers(self, request, queryset):
        count = queryset.update(is_verified=True)
        self.message_user(request, f"{count} service provider(s) marked as verified.")

    @admin.action(description="Unverify selected service providers")
    def unverify_selected_providers(self, request, queryset):
        count = queryset.update(is_verified=False)
        self.message_user(request, f"{count} service provider(s) marked as unverified.")

    @admin.action(description="Mark selected as featured (30 Days)")
    def feature_selected_providers(self, request, queryset):
        now = timezone.now()
        count = queryset.update(is_featured=True, featured_until=now + timedelta(days=30), featured_at=now)
        self.message_user(request, f"{count} service provider(s) marked as featured for 30 days.")

    @admin.action(description="Remove featured status")
    def unfeature_selected_providers(self, request, queryset):
        count = queryset.update(is_featured=False, featured_until=None)
        self.message_user(request, f"{count} service provider(s) removed from featured.")

    @admin.action(description="Activate selected service providers")
    def activate_selected_providers(self, request, queryset):
        count = queryset.update(is_active=True)
        self.message_user(request, f"{count} service provider(s) activated.")

    @admin.action(description="Deactivate (Suspend) selected service providers")
    def deactivate_selected_providers(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} service provider(s) deactivated.")


@admin.register(ServiceProviderKYC)
class ServiceProviderKYCAdmin(admin.ModelAdmin):
    list_display = ["provider", "pan_number", "gst_number", "kyc_status", "verified_at"]
    list_filter = ["kyc_status", "created_at"]
    search_fields = ["provider__business_name", "pan_number", "gst_number", "aadhar_number"]
    actions = ["approve_selected_kyc", "reject_selected_kyc"]

    @admin.action(description="Approve KYC for selected providers")
    def approve_selected_kyc(self, request, queryset):
        now = timezone.now()
        for kyc in queryset:
            kyc.kyc_status = "approved"
            kyc.verified_at = now
            kyc.save(update_fields=["kyc_status", "verified_at"])
            if kyc.provider:
                kyc.provider.is_verified = True
                kyc.provider.save(update_fields=["is_verified"])
        self.message_user(request, f"{queryset.count()} provider KYC(s) approved and verified.")

    @admin.action(description="Reject KYC for selected providers")
    def reject_selected_kyc(self, request, queryset):
        for kyc in queryset:
            kyc.kyc_status = "rejected"
            kyc.save(update_fields=["kyc_status"])
            if kyc.provider:
                kyc.provider.is_verified = False
                kyc.provider.save(update_fields=["is_verified"])
        self.message_user(request, f"{queryset.count()} provider KYC(s) rejected.")


@admin.register(VenueHallDetail)
class VenueHallDetailAdmin(admin.ModelAdmin):
    list_display = ["provider", "hall_type", "guest_capacity_max", "price_per_day", "price_per_plate_veg"]


@admin.register(ServiceBooking)
class ServiceBookingAdmin(admin.ModelAdmin):
    list_display = ["booking_id", "provider", "customer_name", "customer_mobile", "service_type", "status", "created_at"]
    list_filter = ["status", "service_type"]
    search_fields = ["booking_id", "customer_name", "customer_mobile", "provider__business_name"]


@admin.register(BookingMonthlyCounter)
class BookingMonthlyCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]


class ProviderServiceListingMediaInline(admin.TabularInline):
    model = ProviderServiceListingMedia
    extra = 1
    readonly_fields = ("media_preview", "image", "caption", "is_cover", "created_at")

    @admin.display(description="Preview")
    def media_preview(self, obj):
        from django.utils.html import format_html
        if obj.image and hasattr(obj.image, "url"):
            return format_html('<img src="{}" style="height:60px; max-width:100px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.image.url)
        return "-"


@admin.register(ProviderServiceListing)
class ProviderServiceListingAdmin(admin.ModelAdmin):
    list_display = [
        "listing_id",
        "service_image_preview",
        "business_name",
        "provider_type",
        "city",
        "price_starting",
        "status",
        "is_featured",
        "featured_until",
        "approved_at",
        "expires_at",
        "created_at",
    ]
    list_filter = ["status", "is_featured", "provider_type", "city", "created_at"]
    search_fields = ["listing_id", "business_name", "contact_person", "phone", "city"]
    list_editable = ["status", "is_featured"]
    inlines = [ProviderServiceListingMediaInline]

    @admin.display(description="Image")
    def service_image_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        if obj.business_image and hasattr(obj.business_image, "url"):
            return format_html('<img src="{}" style="width:45px; height:45px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;" />', obj.business_image.url)
        first_gallery = obj.gallery_images.first()
        if first_gallery and first_gallery.image and hasattr(first_gallery.image, "url"):
            return format_html('<img src="{}" style="width:45px; height:45px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;" />', first_gallery.image.url)
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No image</span>')
    actions = [
        "approve_selected_listings",
        "reject_selected_listings",
        "extend_listing_30_days",
        "boost_selected_listings_30_days",
        "demote_selected_boosts",
    ]

    @admin.action(description="Boost selected listings to top (30 Days)")
    def boost_selected_listings_30_days(self, request, queryset):
        now = timezone.now()
        count = queryset.update(
            is_featured=True,
            featured_until=now + timedelta(days=30),
            featured_at=now,
        )
        self.message_user(request, f"{count} service listing(s) boosted to top for 30 days.")

    @admin.action(description="Demote selected boosts (Remove from top)")
    def demote_selected_boosts(self, request, queryset):
        count = queryset.update(is_featured=False, featured_until=None)
        self.message_user(request, f"{count} service listing(s) demoted from top.")

    @admin.action(description="Approve selected service listings (Make Active)")
    def approve_selected_listings(self, request, queryset):
        now = timezone.now()
        count = 0
        for listing in queryset:
            duration = listing.listing_duration_days or 60
            listing.status = ServiceListingStatus.ACTIVE
            listing.approved_at = now
            listing.expires_at = now + timedelta(days=duration)
            listing.rejection_reason = ""
            listing.save(update_fields=["status", "approved_at", "expires_at", "rejection_reason"])
            count += 1
        self.message_user(request, f"{count} service listing(s) approved and set to Active.")

    @admin.action(description="Reject selected service listings")
    def reject_selected_listings(self, request, queryset):
        count = queryset.update(status=ServiceListingStatus.REJECTED)
        self.message_user(request, f"{count} service listing(s) marked as Rejected.")

    @admin.action(description="Extend active duration by 30 days")
    def extend_listing_30_days(self, request, queryset):
        now = timezone.now()
        count = 0
        for listing in queryset:
            base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
            listing.expires_at = base_date + timedelta(days=30)
            listing.save(update_fields=["expires_at"])
            count += 1
        self.message_user(request, f"{count} service listing(s) extended by 30 days.")


@admin.register(ServiceProviderReview)
class ServiceProviderReviewAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "provider",
        "customer",
        "rating",
        "category",
        "subcategory",
        "is_verified_consumer",
        "is_approved",
        "is_disputed",
        "dispute_status",
        "is_edited",
        "created_at",
    ]
    list_filter = [
        "category",
        "subcategory",
        "rating",
        "is_verified_consumer",
        "is_approved",
        "is_disputed",
        "dispute_status",
        "is_edited",
        "created_at",
    ]
    search_fields = ["provider__business_name", "customer__email", "customer__mobile_number", "title", "comment", "dispute_details"]
    list_editable = ["is_approved"]
    readonly_fields = ["created_at", "updated_at", "provider_replied_at", "edited_at", "disputed_at"]
    actions = ["approve_reviews", "hide_reviews", "uphold_disputes", "dismiss_disputes"]

    @admin.action(description="Approve selected reviews")
    def approve_reviews(self, request, queryset):
        count = queryset.update(is_approved=True)
        # Recalculate rating for affected providers
        provider_ids = queryset.values_list("provider_id", flat=True).distinct()
        for p in ServiceProviderProfile.objects.filter(id__in=provider_ids):
            p.recalculate_rating()
        self.message_user(request, f"{count} review(s) approved and provider ratings recalculated.")

    @admin.action(description="Hide/Reject selected reviews")
    def hide_reviews(self, request, queryset):
        count = queryset.update(is_approved=False)
        provider_ids = queryset.values_list("provider_id", flat=True).distinct()
        for p in ServiceProviderProfile.objects.filter(id__in=provider_ids):
            p.recalculate_rating()
        self.message_user(request, f"{count} review(s) hidden and provider ratings recalculated.")

    @admin.action(description="Uphold dispute (hide review)")
    def uphold_disputes(self, request, queryset):
        count = queryset.update(is_approved=False, dispute_status="upheld")
        provider_ids = queryset.values_list("provider_id", flat=True).distinct()
        for p in ServiceProviderProfile.objects.filter(id__in=provider_ids):
            p.recalculate_rating()
        self.message_user(request, f"{count} review dispute(s) upheld and reviews hidden.")

    @admin.action(description="Dismiss dispute (keep review active)")
    def dismiss_disputes(self, request, queryset):
        count = queryset.update(dispute_status="dismissed")
        self.message_user(request, f"{count} review dispute(s) dismissed.")




class ProviderServiceListingEditMediaInline(admin.TabularInline):
    model = ProviderServiceListingEditMedia
    extra = 0
    readonly_fields = ["image", "caption", "created_at"]


@admin.register(ProviderServiceListingEditRequest)
class ProviderServiceListingEditRequestAdmin(admin.ModelAdmin):
    inlines = [ProviderServiceListingEditMediaInline]
    list_display = [
        "id",
        "listing",
        "provider",
        "status",
        "reviewed_by",
        "reviewed_at",
        "created_at",
    ]
    list_filter = ["status", "created_at", "reviewed_at"]
    search_fields = [
        "listing__listing_id",
        "listing__business_name",
        "listing__title",
        "provider__business_name",
        "user__user_id",
        "user__phone",
    ]
    readonly_fields = [
        "listing",
        "provider",
        "user",
        "requested_changes",
        "proposed_business_image",
        "provider_notes",
        "reviewed_by",
        "reviewed_at",
        "created_at",
        "updated_at",
    ]
    actions = ["approve_selected_edit_requests", "reject_selected_edit_requests"]

    @admin.action(description="Approve selected edit requests (apply changes to live listing)")
    def approve_selected_edit_requests(self, request, queryset):
        count = 0
        for edit_req in queryset.filter(status=ServiceListingEditRequestStatus.PENDING):
            edit_req.apply_to_listing(admin_user=request.user, remarks="Approved via Django Admin")
            count += 1
        self.message_user(request, f"{count} edit request(s) approved and applied to live listings.")

    @admin.action(description="Reject selected edit requests (mark as rejected)")
    def reject_selected_edit_requests(self, request, queryset):
        count = 0
        for edit_req in queryset.filter(status=ServiceListingEditRequestStatus.PENDING):
            edit_req.reject(admin_user=request.user, remarks="Rejected via Django Admin")
            count += 1
        self.message_user(request, f"{count} edit request(s) marked as rejected.")
