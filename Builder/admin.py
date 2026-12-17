from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from .models import (
    BuilderProfile,
    BuilderProject,
    ProjectMedia,
    ProjectUnitConfiguration,
    ProjectUnitInventory,
    CoBrokingProject,
    BuilderLead,
    ProjectMonthlyCounter,
)


class ProjectMediaInline(admin.TabularInline):
    model = ProjectMedia
    extra = 1
    readonly_fields = ("media_preview", "image", "caption", "is_cover", "created_at")

    @admin.display(description="Preview")
    def media_preview(self, obj):
        if obj.image and hasattr(obj.image, "url"):
            return format_html('<img src="{}" style="height:60px; max-width:100px; object-fit:cover; border-radius:4px; border:1px solid #e2e8f0;" />', obj.image.url)
        return "-"


class ProjectUnitConfigInline(admin.TabularInline):
    model = ProjectUnitConfiguration
    extra = 1


@admin.register(BuilderProfile)
class BuilderProfileAdmin(admin.ModelAdmin):
    list_display = ["company_name", "user", "city", "is_verified", "is_top_builder", "display_order", "created_at"]
    list_editable = ["is_top_builder", "display_order"]
    search_fields = ["company_name", "user__name", "city", "rera_number"]
    list_filter = ["is_top_builder", "is_verified", "city"]


@admin.register(BuilderProject)
class BuilderProjectAdmin(admin.ModelAdmin):
    list_display = [
        "project_id",
        "project_image_preview",
        "project_name",
        "builder",
        "city",
        "project_type",
        "project_status",
        "moderation_status",
        "has_rera_certificate",
        "is_rera_approved",
        "rera_valid_until",
        "is_active",
        "launch_date",
        "expected_possession_date",
    ]
    list_editable = ["is_rera_approved"]
    search_fields = ["project_id", "project_name", "city", "rera_number", "builder__name", "builder__email"]
    list_filter = ["project_type", "project_status", "moderation_status", "is_rera_approved", "city"]
    readonly_fields = ["project_id", "slug", "created_at", "updated_at", "rera_certificate_preview"]
    inlines = [ProjectMediaInline, ProjectUnitConfigInline]
    actions = ["approve_selected_projects", "approve_rera_certificates"]

    @admin.display(description="Cover")
    def project_image_preview(self, obj):
        from django.utils.html import format_html, mark_safe
        cover = obj.media_files.filter(is_cover=True).first() or obj.media_files.first()
        if cover and cover.image and hasattr(cover.image, "url"):
            return format_html('<img src="{}" style="width:45px; height:45px; object-fit:cover; border-radius:6px; border:1px solid #cbd5e1;" />', cover.image.url)
        return mark_safe('<span style="color:#94a3b8; font-size:11px;">No cover</span>')

    def has_rera_certificate(self, obj):
        return bool(obj.rera_certificate)
    has_rera_certificate.boolean = True
    has_rera_certificate.short_description = "RERA Uploaded"

    def rera_certificate_preview(self, obj):
        if obj.rera_certificate:
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">View / Download RERA Certificate</a>', obj.rera_certificate.url)
        return "No RERA Certificate uploaded"
    rera_certificate_preview.short_description = "RERA Certificate Document"

    def approve_selected_projects(self, request, queryset):
        now = timezone.now()
        for p in queryset:
            p.moderation_status = "approved"
            p.approved_at = now
            if p.rera_certificate:
                p.is_rera_approved = True
            if not p.requires_payment:
                p.is_active = True
            p.save()
        self.message_user(request, f"{queryset.count()} project(s) approved.")
    approve_selected_projects.short_description = "Approve selected projects (and approve RERA if document uploaded)"

    def approve_rera_certificates(self, request, queryset):
        with_cert = queryset.filter(rera_certificate__isnull=False).exclude(rera_certificate="")
        updated = with_cert.update(is_rera_approved=True)
        self.message_user(request, f"{updated} project(s) RERA certificate(s) approved.")
    approve_rera_certificates.short_description = "Approve RERA certificates for selected projects"


@admin.register(ProjectUnitInventory)
class ProjectUnitInventoryAdmin(admin.ModelAdmin):
    list_display = ["project", "tower", "unit_number", "bhk_type", "price", "status"]
    list_filter = ["status", "bhk_type", "tower"]
    search_fields = ["unit_number", "tower", "project__project_name"]


@admin.register(CoBrokingProject)
class CoBrokingProjectAdmin(admin.ModelAdmin):
    list_display = [
        "contact_person",
        "contact_email",
        "contact_mobile",
        "property_listing",
        "project_name",
        "initiator",
        "city",
        "status",
        "created_at",
    ]
    list_filter = ["status", "city"]
    search_fields = [
        "contact_person",
        "contact_email",
        "contact_mobile",
        "property_listing__listing_title",
        "project_name",
        "initiator__name",
    ]


@admin.register(BuilderLead)
class BuilderLeadAdmin(admin.ModelAdmin):
    list_display = ["name", "mobile", "project", "preferred_bhk", "status", "created_at"]
    list_filter = ["status", "preferred_bhk"]
    search_fields = ["name", "mobile", "email", "project__project_name"]


@admin.register(ProjectMonthlyCounter)
class ProjectMonthlyCounterAdmin(admin.ModelAdmin):
    list_display = ["year", "month", "last_serial", "updated_at"]
