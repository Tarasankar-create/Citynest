from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html, mark_safe

from .models import Admin, RolePlan, TemporaryUpdate, UserIdMonthlyCounter, InAppNotification, UserNotificationPreference, AgentProfile
from .services import batch_get_users_activity_summary, get_user_activity_summary


@admin.register(Admin)
class AdminUserAdmin(UserAdmin):
    model = Admin
    list_display = (
        "user_id",
        "name",
        "mobile_number",
        "email",
        "role",
        "activity_listings",
        "activity_ads",
        "activity_interactions",
        "verification_status",
        "payment_status",
        "is_active",
    )
    list_filter = ("role", "verification_status", "payment_status", "is_active", "is_admin")
    search_fields = ("user_id", "name", "mobile_number", "email", "pan_number", "aadhar_number", "rera_number")
    ordering = ("-registered_at",)
    readonly_fields = ("user_id", "registered_at", "verified_at", "last_login", "activity_overview_card")

    fieldsets = (
        (None, {"fields": ("user_id", "name", "email", "mobile_number", "password", "profile_image")}),
        (
            "Platform Activity & Interactions 360° (Admin Only)",
            {
                "fields": ("activity_overview_card",),
                "description": "Real-time summary of listings, advertising campaigns, buyer inquiries, and chat interactions.",
            },
        ),
        ("Role & Status", {"fields": ("role", "is_active", "is_verified", "verification_status", "verified_by", "verified_at", "rejection_reason")}),
        ("Plan & Payment", {"fields": ("plan_type", "payment_status", "plan_started_at", "trial_ends_at", "subscription_ends_at", "listings_deactivate_at", "razorpay_order_id", "razorpay_payment_id")}),
        ("Documents", {"fields": ("pan_number", "aadhar_number", "gst_number", "rera_number", "trade", "license_number", "electric_bill", "rera_certificate", "license_file", "gst_certificate", "pan_card", "aadhar_card", "professional_license")}),
        ("Permissions", {"fields": ("is_admin", "is_superuser", "groups", "user_permissions")}),
        ("OTP", {"fields": ("otp", "email_otp", "verification_expiry", "can_reset_password")}),
        ("Important dates", {"fields": ("last_login", "registered_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("name", "email", "mobile_number", "role", "password1", "password2", "is_active", "is_admin"),
            },
        ),
    )

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        if hasattr(response, "context_data") and "cl" in response.context_data:
            cl = response.context_data["cl"]
            try:
                self._activity_cache = batch_get_users_activity_summary(cl.result_list)
            except Exception:
                self._activity_cache = {}
        return response

    def _get_activity(self, obj):
        cache = getattr(self, "_activity_cache", {})
        if obj.user_id in cache:
            return cache[obj.user_id]
        return get_user_activity_summary(obj)

    @admin.display(description="Listings")
    def activity_listings(self, obj):
        act = self._get_activity(obj)
        listings = act.get("listings", {})
        total = listings.get("total", 0)
        active = listings.get("active", 0)
        pending = listings.get("pending", 0)
        builder_prjs = listings.get("builder_projects", 0)
        service_lists = listings.get("service_listings", 0)

        parts = []
        if total > 0:
            badge_color = "#16a34a" if active > 0 else "#64748b"
            link = f"/admin/Listings/propertylisting/?user={obj.user_id}"
            parts.append(
                f'<a href="{link}" style="text-decoration:none;" title="Click to view all property listings">'
                f'<span style="background:{badge_color}; color:#fff; padding:2px 8px; border-radius:10px; font-weight:600; font-size:11px;">'
                f'{active} live / {total} total</span></a>'
            )
            if pending > 0:
                parts.append(f'<span style="color:#d97706; font-size:11px; margin-left:4px;" title="Pending Moderation">({pending} pend)</span>')
        if builder_prjs > 0:
            parts.append(f'<span style="color:#2563eb; font-size:11px; margin-left:4px;" title="Builder Projects">{builder_prjs} prj</span>')
        if service_lists > 0:
            parts.append(f'<span style="color:#7c3aed; font-size:11px; margin-left:4px;" title="Service Listings">{service_lists} svc</span>')

        if not parts:
            return mark_safe('<span style="color:#94a3b8; font-size:12px;">0 listings</span>')
        return mark_safe(" ".join(parts))

    @admin.display(description="Advertise With Us")
    def activity_ads(self, obj):
        act = self._get_activity(obj)
        ads = act.get("advertising", {})
        total = ads.get("total_campaigns", 0)
        active = ads.get("active_campaigns", 0)
        queued = ads.get("queued_campaigns", 0)

        if total == 0:
            return mark_safe('<span style="color:#94a3b8; font-size:12px;">No ads</span>')

        from ContentManagement.models import BannerCampaign
        has_bc = BannerCampaign.objects.filter(user_id=obj.pk).exists()
        if has_bc:
            link = f"/admin/ContentManagement/bannercampaign/?user={obj.pk}"
        else:
            link = f"/admin/Listings/propertyrequest/?user={obj.pk}"

        badge_color = "#2563eb" if active > 0 else ("#d97706" if queued > 0 else "#64748b")
        status_label = f"{active} active" if active > 0 else (f"{queued} queued" if queued > 0 else f"{total} campaigns")
        return format_html(
            '<a href="{}" style="text-decoration:none;" title="Total campaigns: {}, Active: {}, Queued: {}">'
            '<span style="background:{}; color:#fff; padding:2px 8px; border-radius:10px; font-weight:600; font-size:11px;">{}</span></a>',
            link, total, active, queued, badge_color, status_label
        )

    @admin.display(description="Interactions (Buy & Sell)")
    def activity_interactions(self, obj):
        act = self._get_activity(obj)
        inter = act.get("interactions", {})
        inq_rcvd = inter.get("inquiries_received", 0)
        chats_rcvd = inter.get("chat_threads_received", 0)
        reveals_rcvd = inter.get("contact_reveals_received", 0)
        service_rcvd = inter.get("service_bookings_received", 0)
        wish_saves = inter.get("wishlist_saves", 0)
        unique_buyers = inter.get("unique_buyers_interacted", 0)

        inq_sub = inter.get("inquiries_submitted", 0)
        chats_init = inter.get("chat_threads_initiated", 0)
        unlocked = inter.get("contacts_unlocked", 0)
        service_made = inter.get("service_bookings_made", 0)
        wish_by_user = inter.get("properties_wishlisted", 0)
        unique_sellers = inter.get("unique_sellers_contacted", 0)
        unique_all = inter.get("unique_users_interacted", 0)

        has_selling = unique_buyers > 0 or inq_rcvd > 0 or chats_rcvd > 0 or reveals_rcvd > 0 or service_rcvd > 0 or wish_saves > 0
        has_buying = unique_sellers > 0 or inq_sub > 0 or chats_init > 0 or unlocked > 0 or service_made > 0 or wish_by_user > 0

        if not has_selling and not has_buying and unique_all == 0:
            return mark_safe('<span style="color:#94a3b8; font-size:12px;">No interactions</span>')

        lines = []
        if has_selling:
            selling_details = []
            if inq_rcvd > 0:
                selling_details.append(f"{inq_rcvd} leads")
            if chats_rcvd > 0:
                selling_details.append(f"{chats_rcvd} chats")
            if reveals_rcvd > 0:
                selling_details.append(f"{reveals_rcvd} reveals")
            if service_rcvd > 0:
                selling_details.append(f"{service_rcvd} orders")
            if wish_saves > 0:
                selling_details.append(f"{wish_saves} likes/saved")
            det_str = f" ({', '.join(selling_details)})" if selling_details else ""
            lines.append(
                f'<div style="margin-bottom:2px;"><span style="background:#dcfce7; color:#15803d; padding:1px 6px; border-radius:6px; font-weight:600; font-size:11px;" title="Interactions received as seller/lister">'
                f'🟢 {unique_buyers} buyer{"s" if unique_buyers != 1 else ""}</span>'
                f'<span style="color:#64748b; font-size:11px; margin-left:3px;">{det_str}</span></div>'
            )

        if has_buying:
            buying_details = []
            if inq_sub > 0:
                buying_details.append(f"{inq_sub} inq")
            if chats_init > 0:
                buying_details.append(f"{chats_init} chats")
            if unlocked > 0:
                buying_details.append(f"{unlocked} unlocked")
            if service_made > 0:
                buying_details.append(f"{service_made} booked")
            if wish_by_user > 0:
                buying_details.append(f"{wish_by_user} liked/saved")
            bdet_str = f" ({', '.join(buying_details)})" if buying_details else ""
            lines.append(
                f'<div><span style="background:#e0f2fe; color:#0369a1; padding:1px 6px; border-radius:6px; font-weight:600; font-size:11px;" title="Interactions initiated as buyer/seeker">'
                f'🔵 {unique_sellers} seller{"s" if unique_sellers != 1 else ""}</span>'
                f'<span style="color:#64748b; font-size:11px; margin-left:3px;">{bdet_str}</span></div>'
            )

        return mark_safe("".join(lines))

    @admin.display(description="Platform Activity & Engagement 360°")
    def activity_overview_card(self, obj):
        if not obj or not obj.pk:
            return "Save user first to view platform activity."

        act = self._get_activity(obj)
        listings = act.get("listings", {})
        ads = act.get("advertising", {})
        inter = act.get("interactions", {})

        l_total = listings.get("total", 0)
        l_active = listings.get("active", 0)
        l_pending = listings.get("pending", 0)
        l_sold = listings.get("sold_rented", 0)
        l_prj = listings.get("builder_projects", 0)
        l_svc = listings.get("service_listings", 0)

        ad_total = ads.get("total_campaigns", 0)
        ad_active = ads.get("active_campaigns", 0)
        ad_queued = ads.get("queued_campaigns", 0)
        ad_impressions = ads.get("total_impressions", 0)
        ad_clicks = ads.get("total_clicks", 0)
        ad_spend = ads.get("total_spend", 0.0)

        inq_rcvd = inter.get("inquiries_received", 0)
        unique_inq = inter.get("unique_inquirers", 0)
        chats_rcvd = inter.get("chat_threads_received", 0)
        unique_chat = inter.get("unique_chat_buyers", 0)
        visits = inter.get("site_visits_received", 0)
        wish_saves = inter.get("wishlist_saves", 0)
        reveals_rcvd = inter.get("contact_reveals_received", 0)
        service_rcvd = inter.get("service_bookings_received", 0)
        unique_buyers = inter.get("unique_buyers_interacted", 0)

        inq_sub = inter.get("inquiries_submitted", 0)
        chats_init = inter.get("chat_threads_initiated", 0)
        wish_by_user = inter.get("properties_wishlisted", 0)
        unlocked = inter.get("contacts_unlocked", 0)
        service_made = inter.get("service_bookings_made", 0)
        unique_sellers = inter.get("unique_sellers_contacted", 0)
        unique_all = inter.get("unique_users_interacted", 0)

        html = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin: 12px 0;">
            <!-- Box 1: Listings & Projects -->
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #f1f5f9; padding-bottom: 8px; margin-bottom: 12px;">
                    <span style="font-weight: 700; font-size: 14px; color: #0f172a;">🏠 Property & Project Listings</span>
                    <a href="/admin/Listings/propertylisting/?user={obj.user_id}" style="font-size: 12px; color: #0284c7; text-decoration: none; font-weight: 600;">View in Admin &rarr;</a>
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px;">
                    <div><span style="color: #64748b;">Total Listings:</span> <strong style="color: #0f172a;">{l_total}</strong></div>
                    <div><span style="color: #64748b;">Active / Live:</span> <strong style="color: #16a34a;">{l_active}</strong></div>
                    <div><span style="color: #64748b;">Pending Review:</span> <strong style="color: #d97706;">{l_pending}</strong></div>
                    <div><span style="color: #64748b;">Sold / Rented:</span> <strong style="color: #64748b;">{l_sold}</strong></div>
                    {f'<div><span style="color: #64748b;">Builder Projects:</span> <strong style="color: #2563eb;">{l_prj}</strong></div>' if l_prj else ''}
                    {f'<div><span style="color: #64748b;">Service Offerings:</span> <strong style="color: #7c3aed;">{l_svc}</strong></div>' if l_svc else ''}
                </div>
            </div>

            <!-- Box 2: Advertise With Us -->
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #f1f5f9; padding-bottom: 8px; margin-bottom: 12px;">
                    <span style="font-weight: 700; font-size: 14px; color: #0f172a;">📢 Advertise With Us (Banners)</span>
                    <a href="/admin/ContentManagement/bannercampaign/?user={obj.pk}" style="font-size: 12px; color: #0284c7; text-decoration: none; font-weight: 600;">View Campaigns &rarr;</a>
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px;">
                    <div><span style="color: #64748b;">Total Ads:</span> <strong style="color: #0f172a;">{ad_total}</strong></div>
                    <div><span style="color: #64748b;">Active in Top Slots:</span> <strong style="color: #16a34a;">{ad_active}</strong></div>
                    <div><span style="color: #64748b;">Queued in Queue:</span> <strong style="color: #d97706;">{ad_queued}</strong></div>
                    <div><span style="color: #64748b;">Total Spend:</span> <strong style="color: #0f172a;">₹{ad_spend:,.2f}</strong></div>
                    <div><span style="color: #64748b;">Impressions:</span> <strong style="color: #2563eb;">{ad_impressions:,}</strong></div>
                    <div><span style="color: #64748b;">Ad Clicks:</span> <strong style="color: #2563eb;">{ad_clicks:,}</strong></div>
                </div>
            </div>

            <!-- Box 3: Inbound Leads & Selling Interactions -->
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #f1f5f9; padding-bottom: 8px; margin-bottom: 12px;">
                    <span style="font-weight: 700; font-size: 14px; color: #0f172a;">💬 Selling Activity & Inbound Buyers</span>
                    <a href="/admin/Enquiry/enquiry/" style="font-size: 12px; color: #0284c7; text-decoration: none; font-weight: 600;">View Leads &rarr;</a>
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px;">
                    <div><span style="color: #64748b;">Inquiries Received:</span> <strong style="color: #0f172a;">{inq_rcvd}</strong></div>
                    <div><span style="color: #64748b;">Unique Inquirers:</span> <strong style="color: #16a34a;">{unique_inq} buyers</strong></div>
                    <div><span style="color: #64748b;">Chat Threads:</span> <strong style="color: #2563eb;">{chats_rcvd}</strong></div>
                    <div><span style="color: #64748b;">Unique Chat Buyers:</span> <strong style="color: #2563eb;">{unique_chat}</strong></div>
                    <div><span style="color: #64748b;">Phone Reveals Received:</span> <strong style="color: #0d9488;">{reveals_rcvd}</strong></div>
                    <div><span style="color: #64748b;">Site Visits Requested:</span> <strong style="color: #d97706;">{visits}</strong></div>
                    {f'<div><span style="color: #64748b;">Service Bookings:</span> <strong style="color: #7c3aed;">{service_rcvd}</strong></div>' if service_rcvd else ''}
                    <div><span style="color: #64748b;">Wishlist Saves:</span> <strong style="color: #e11d48;">{wish_saves} times</strong></div>
                </div>
                <div style="margin-top: 10px; padding-top: 8px; border-top: 1px dashed #e2e8f0; font-size: 12px; color: #475569;">
                    👥 <strong>Distinct Buyers Contacted Seller:</strong> <span style="background: #ecfdf5; color: #047857; padding: 2px 8px; border-radius: 6px; font-weight: 700;">{unique_buyers} buyers</span>
                </div>
            </div>

            <!-- Box 4: Outbound Activity & Buying Engagement -->
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #f1f5f9; padding-bottom: 8px; margin-bottom: 12px;">
                    <span style="font-weight: 700; font-size: 14px; color: #0f172a;">🔍 Buying Activity & Outbound Sellers</span>
                    <span style="font-size: 11px; background: #f1f5f9; color: #475569; padding: 2px 6px; border-radius: 4px;">Buyer Engagement</span>
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px;">
                    <div><span style="color: #64748b;">Inquiries Sent:</span> <strong style="color: #0f172a;">{inq_sub}</strong></div>
                    <div><span style="color: #64748b;">Chats Initiated:</span> <strong style="color: #0284c7;">{chats_init}</strong></div>
                    <div><span style="color: #64748b;">Phone Numbers Unlocked:</span> <strong style="color: #0d9488;">{unlocked}</strong></div>
                    {f'<div><span style="color: #64748b;">Services Booked:</span> <strong style="color: #7c3aed;">{service_made}</strong></div>' if service_made else ''}
                    <div><span style="color: #64748b;">Saved in Wishlist:</span> <strong style="color: #e11d48;">{wish_by_user}</strong></div>
                </div>
                <div style="margin-top: 10px; padding-top: 8px; border-top: 1px dashed #e2e8f0; font-size: 12px; color: #475569;">
                    👥 <strong>Distinct Sellers / Listers Contacted:</strong> <span style="background: #eff6ff; color: #1d4ed8; padding: 2px 8px; border-radius: 6px; font-weight: 700;">{unique_sellers} sellers</span>
                </div>
            </div>
        </div>
        <div style="margin-top: 4px; padding: 6px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 12px; color: #475569; display: flex; justify-content: space-between; align-items: center;">
            <span>🤝 <strong>Total De-duplicated Counterparties (Combined Buy & Sell):</strong></span>
            <span style="background: #3b82f6; color: #ffffff; padding: 2px 8px; border-radius: 10px; font-weight: 700;">{unique_all} users</span>
        </div>
        """
        return mark_safe(html)



@admin.register(RolePlan)
class RolePlanAdmin(admin.ModelAdmin):
    list_display = ("role", "plan_type", "amount", "currency", "duration_days", "trial_days", "is_active")
    list_filter = ("role", "plan_type", "is_active")
    search_fields = ("role", "plan_type")


@admin.register(InAppNotification)
class InAppNotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "notification_type", "title", "is_read", "is_resolved", "expires_at", "created_at")
    list_filter = ("notification_type", "is_read", "is_resolved")
    search_fields = ("title", "message", "recipient__user_id", "recipient__email")


@admin.register(UserNotificationPreference)
class UserNotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "in_app_enabled", "push_enabled", "email_enabled", "sms_enabled", "updated_at")
    list_filter = ("in_app_enabled", "push_enabled", "email_enabled", "sms_enabled")
    search_fields = ("user__user_id", "user__email", "user__name")


admin.site.register(TemporaryUpdate)
admin.site.register(UserIdMonthlyCounter)


@admin.register(AgentProfile)
class AgentProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'agency_name', 'experience_years', 'deals_closed', 'is_top_agent', 'display_order', 'is_active')
    list_editable = ('is_top_agent', 'display_order', 'is_active')
    list_filter = ('is_top_agent', 'is_active', 'experience_years')
    search_fields = ('user__name', 'user__email', 'user__mobile_number', 'agency_name')
    ordering = ('-is_top_agent', 'display_order', '-created_at')
