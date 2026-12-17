import re
from decimal import Decimal
from rest_framework import serializers

from django.db import models
from django.db.models import Q
from django.utils import timezone
from .models import (
    AgentCityAssignment,
    ListingDraft,
    PropertyDocument,
    PropertyListing,
    PropertyMedia,
    PropertyRequest,
    PropertyRequestMedia,
    PropertyRequestMonthlyCounter,
    PropertyRequestPaymentStatus,
    PropertyRequestStatus,
    PropertyVerificationChecklist,
    PropertyVerificationPhoto,
    VerificationFeeConfig,
    PropertyBoostPlan,
    ListingLifecycleConfig,
)



class PropertyMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyMedia
        fields = ["id", "image"]


class PropertyDocumentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    name = serializers.CharField(source="original_name", read_only=True)

    class Meta:
        model = PropertyDocument
        fields = ["id", "file", "name", "original_name", "url", "uploaded_at"]

    def get_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url


class AgentBriefSerializer(serializers.Serializer):
    user_id = serializers.CharField()
    name = serializers.CharField()
    mobile_number = serializers.CharField()


class PropertyVerificationPhotoSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyVerificationPhoto
        fields = ["id", "image", "image_url", "uploaded_at"]

    def get_image_url(self, obj):
        if not obj.image:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.image.url)
        return obj.image.url


class PropertyVerificationChecklistSerializer(serializers.ModelSerializer):
    verification_photos = PropertyVerificationPhotoSerializer(many=True, read_only=True)
    ownership_document_url = serializers.SerializerMethodField()
    owner_id_document_url = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_mobile = serializers.SerializerMethodField()
    owner_mobile_masked = serializers.SerializerMethodField()
    owner_email = serializers.SerializerMethodField()

    class Meta:
        model = PropertyVerificationChecklist
        fields = [
            "id",
            "ownership_doc_type",
            "ownership_document",
            "ownership_document_url",
            "ownership_verified",
            "owner_id_doc_type",
            "owner_id_document",
            "owner_id_document_url",
            "owner_id_verified",
            "photos_verified",
            "verification_photos",
            "otp_verified",
            "verified_at",
            "notes",
            "owner_name",
            "owner_mobile",
            "owner_mobile_masked",
            "owner_email",
            "created_at",
            "updated_at",
        ]

    def _get_owner(self, obj):
        from LoginAccess.models import Admin
        return Admin.objects.filter(user_id=obj.listing.user).first()

    def get_ownership_document_url(self, obj):
        if not obj.ownership_document:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.ownership_document.url)
        return obj.ownership_document.url

    def get_owner_id_document_url(self, obj):
        if not obj.owner_id_document:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.owner_id_document.url)
        return obj.owner_id_document.url

    def get_owner_name(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "name", "")

    def get_owner_mobile(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "mobile_number", "")

    def get_owner_mobile_masked(self, obj):
        owner = self._get_owner(obj)
        m = str(getattr(owner, "mobile_number", "") or "").strip()
        if len(m) >= 4:
            return f"{m[:2]}{'*' * (len(m) - 4)}{m[-2:]}"
        return m

    def get_owner_email(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "email", "")


def resolve_poster_details(listing, context=None):
    """
    Resolves comprehensive poster role and profile metadata for a PropertyListing.
    Supports O(1) lookup when 'users_map' is provided in context (batch operations).
    Returns (posted_by, posted_by_label, poster_details_dict, poster_details_camel_dict).
    """
    context = context or {}
    users_map = context.get("users_map")
    user_id = str(getattr(listing, "user", "") or "").strip()

    user_obj = None
    if users_map and user_id in users_map:
        user_obj = users_map[user_id]
    elif user_id:
        try:
            from LoginAccess.models import Admin
            user_obj = (
                Admin.objects.filter(user_id=user_id)
                .select_related("agent_profile", "builder_profile")
                .first()
            )
        except Exception:
            user_obj = None

    role_raw = getattr(user_obj, "role", "") if user_obj else ""
    role_norm = str(role_raw or "").strip().upper()

    if role_norm == "BUILDER_AGENT" or user_id.startswith("BA") or role_norm == "AGENT":
        posted_by = "BUILDER_AGENT"
        posted_by_label = "Builder Agent"
        badge = "Builder Agent"
        is_owner = False
        is_builder_agent = True
        is_builder = False
    elif role_norm == "BUILDER" or user_id.startswith("BL"):
        posted_by = "BUILDER"
        posted_by_label = "Builder"
        badge = "Direct Developer"
        is_owner = False
        is_builder_agent = False
        is_builder = True
    elif role_norm == "OWNER" or user_id.startswith("OW"):
        posted_by = "OWNER"
        posted_by_label = "Owner"
        badge = "Owner Listed"
        is_owner = True
        is_builder_agent = False
        is_builder = False
    else:
        posted_by = "OWNER"
        posted_by_label = "Owner"
        badge = "Verified Listing"
        is_owner = True
        is_builder_agent = False
        is_builder = False

    name = getattr(user_obj, "name", "") if user_obj else ""
    mobile = getattr(user_obj, "mobile_number", "") if user_obj else ""
    is_verified = getattr(user_obj, "is_verified", False) if user_obj else False
    verification_status = getattr(user_obj, "verification_status", "UNVERIFIED") if user_obj else "UNVERIFIED"

    agency_name = None
    if is_builder_agent and user_obj:
        agent_prof = getattr(user_obj, "agent_profile", None)
        if agent_prof and agent_prof.agency_name:
            agency_name = agent_prof.agency_name

    company_name = None
    if is_builder and user_obj:
        builder_prof = getattr(user_obj, "builder_profile", None)
        if builder_prof and builder_prof.company_name:
            company_name = builder_prof.company_name

    if is_builder and company_name:
        display_name = company_name
    elif is_builder_agent and agency_name and not name:
        display_name = agency_name
    elif name:
        display_name = name
    else:
        display_name = posted_by_label

    profile_image_url = ""
    if user_obj and getattr(user_obj, "profile_image", None):
        try:
            req = context.get("request")
            if req:
                profile_image_url = req.build_absolute_uri(user_obj.profile_image.url)
            else:
                profile_image_url = user_obj.profile_image.url
        except Exception:
            profile_image_url = str(user_obj.profile_image)

    share_mobile = getattr(listing, "share_mobile_number", False)
    contact_number = mobile if share_mobile else None

    contact_number_masked = ""
    if mobile and len(mobile) >= 4:
        contact_number_masked = f"{mobile[:2]}{'*' * (len(mobile) - 4)}{mobile[-2:]}"
    elif mobile:
        contact_number_masked = mobile

    is_rera_approved = bool(getattr(user_obj, "is_rera_verified", False)) if user_obj else False
    rera_badge = "RERA Approved" if is_rera_approved else None

    poster_details_snake = {
        "user_id": user_id,
        "role": posted_by,
        "role_label": posted_by_label,
        "name": name,
        "display_name": display_name,
        "agency_name": agency_name,
        "company_name": company_name,
        "badge": badge,
        "is_rera_approved": is_rera_approved,
        "rera_badge": rera_badge,
        "is_verified": is_verified,
        "verification_status": verification_status,
        "profile_image": profile_image_url,
        "is_owner": is_owner,
        "is_builder_agent": is_builder_agent,
        "is_builder": is_builder,
        "contact_number": contact_number,
        "contact_number_masked": contact_number_masked,
    }

    poster_details_camel = {
        "userId": user_id,
        "role": posted_by,
        "roleLabel": posted_by_label,
        "name": name,
        "displayName": display_name,
        "agencyName": agency_name,
        "companyName": company_name,
        "badge": badge,
        "isReraApproved": is_rera_approved,
        "reraBadge": rera_badge,
        "isVerified": is_verified,
        "verificationStatus": verification_status,
        "profileImage": profile_image_url,
        "isOwner": is_owner,
        "isBuilderAgent": is_builder_agent,
        "isBuilder": is_builder,
        "contactNumber": contact_number,
        "contactNumberMasked": contact_number_masked,
    }

    return posted_by, posted_by_label, poster_details_snake, poster_details_camel


def resolve_property_badges(obj):
    """Returns standardized UI badge chips for a listing."""
    badges = []
    status_val = getattr(obj, "availability_status", "available")
    if status_val == "sold":
        badges.append({"key": "SOLD", "label": "Sold Out", "icon": "🏷️", "color": "red"})
    elif status_val == "rented":
        badges.append({"key": "RENTED", "label": "Rented Out", "icon": "🔑", "color": "purple"})
    elif status_val == "on_hold":
        badges.append({"key": "ON_HOLD", "label": "Temporary Hold", "icon": "⏸️", "color": "amber"})

    if getattr(obj, "is_featured", False):
        badges.append({"key": "FEATURED", "label": "Featured", "icon": "⭐", "color": "gold"})
    if getattr(obj, "is_popular", False):
        badges.append({"key": "POPULAR", "label": "Popular", "icon": "🔥", "color": "orange"})
    if getattr(obj, "verification_status", "") == "verified":
        badges.append({"key": "VERIFIED", "label": "Verified", "icon": "🛡️", "color": "blue"})
    return badges


def resolve_primary_badge_text(obj):
    """Returns the single primary promotional badge text for card previews."""
    status_val = getattr(obj, "availability_status", "available")
    if status_val == "sold":
        return "Sold"
    if status_val == "rented":
        return "Rented"
    if status_val == "on_hold":
        return "Temporary Hold"
    if getattr(obj, "is_featured", False):
        return "Featured"
    if getattr(obj, "is_popular", False):
        return "Popular"
    if getattr(obj, "verification_status", "") == "verified":
        return "Verified"
    return None


class PropertyReadSerializer(serializers.ModelSerializer):
    media_files = PropertyMediaSerializer(many=True, read_only=True)
    document_files = PropertyDocumentSerializer(many=True, read_only=True)
    assigned_agent = AgentBriefSerializer(read_only=True)
    verification_checklist = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_mobile = serializers.SerializerMethodField()
    owner_email = serializers.SerializerMethodField()
    selected_plan = serializers.SerializerMethodField()
    user_subscription_info = serializers.SerializerMethodField()
    admin_action_type = serializers.SerializerMethodField()
    posted_by = serializers.SerializerMethodField()
    postedBy = serializers.SerializerMethodField()
    posted_by_label = serializers.SerializerMethodField()
    postedByLabel = serializers.SerializerMethodField()
    poster_details = serializers.SerializerMethodField()
    posterDetails = serializers.SerializerMethodField()
    isFeatured = serializers.BooleanField(source="is_featured", read_only=True)
    featuredUntil = serializers.DateTimeField(source="featured_until", read_only=True)
    isPopular = serializers.BooleanField(source="is_popular", read_only=True)
    badges = serializers.SerializerMethodField()
    badge_text = serializers.SerializerMethodField()
    badgeText = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="property_price", max_digits=14, decimal_places=2, read_only=True)
    bhk = serializers.CharField(source="noof_bhk", read_only=True)
    built_up_area = serializers.CharField(source="builtup_area", read_only=True)
    age_of_property = serializers.CharField(source="property_age", read_only=True)
    verified_tag_plan_id = serializers.IntegerField(source="selected_plan_id", read_only=True)
    photos = serializers.SerializerMethodField()
    active_edit_request = serializers.SerializerMethodField()
    activeEditRequest = serializers.SerializerMethodField()
    can_submit_edit_request = serializers.SerializerMethodField()
    canSubmitEditRequest = serializers.SerializerMethodField()
    has_used_edit_request = serializers.SerializerMethodField()
    hasUsedEditRequest = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = "__all__"

    def get_active_edit_request(self, obj):
        try:
            from Listings.models import ListingEditRequest, EditRequestStatus
            edit_req = obj.edit_requests.filter(
                status__in=[EditRequestStatus.PENDING, EditRequestStatus.NEEDS_REVISION]
            ).first()
            if not edit_req:
                return None
            return {
                "change_id": edit_req.change_id,
                "status": edit_req.status,
                "proposed_changes": edit_req.proposed_changes,
                "revision_notes": edit_req.revision_notes,
                "created_at": edit_req.created_at.isoformat(),
            }
        except Exception:
            return None

    def get_activeEditRequest(self, obj):
        return self.get_active_edit_request(obj)

    def get_can_submit_edit_request(self, obj):
        try:
            if getattr(obj, "moderation_status", "") != "approved":
                return False
            from Listings.models import ListingEditRequest, EditRequestStatus
            has_finalized = obj.edit_requests.filter(
                status__in=[EditRequestStatus.APPROVED, EditRequestStatus.REJECTED]
            ).exists()
            if has_finalized:
                return False
            has_pending = obj.edit_requests.filter(
                status=EditRequestStatus.PENDING
            ).exists()
            if has_pending:
                return False
            return True
        except Exception:
            return False

    def get_canSubmitEditRequest(self, obj):
        return self.get_can_submit_edit_request(obj)

    def get_has_used_edit_request(self, obj):
        try:
            return obj.edit_requests.exists()
        except Exception:
            return False

    def get_hasUsedEditRequest(self, obj):
        return self.get_has_used_edit_request(obj)

    def get_photos(self, obj):
        request = self.context.get("request")
        urls = []
        for m in obj.media_files.all():
            if m.image:
                try:
                    urls.append(request.build_absolute_uri(m.image.url) if request else m.image.url)
                except Exception:
                    urls.append(str(m.image.url))
        return urls

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v

        # Dynamic lifecycle indicators
        now = timezone.now()
        days_rem = None
        is_exp_soon = False
        if instance.expires_at:
            if instance.expires_at > now:
                days_rem = (instance.expires_at.date() - now.date()).days
                is_exp_soon = (days_rem <= 7)
            else:
                days_rem = 0
                is_exp_soon = True

        from Listings.models import ListingLifecycleConfig
        lifecycle_cfg = ListingLifecycleConfig.get_config()
        approval_val_days = getattr(lifecycle_cfg, "approval_validity_days", 14) or 14

        is_approval_expired = False
        if instance.moderation_status == "approved" and instance.requires_payment and instance.approved_at:
            from datetime import timedelta
            if now > instance.approved_at + timedelta(days=approval_val_days):
                is_approval_expired = True

        if instance.request_verified_tag and instance.verification_status != "verified":
            is_approval_expired = False

        can_act = bool(
            instance.moderation_status == "approved"
            and instance.requires_payment
            and not instance.is_active
            and not is_approval_expired
        )
        can_rnw = bool(
            instance.moderation_status == "approved"
            and instance.availability_status not in ("sold", "rented")
            and (
                ((instance.is_active or getattr(instance, "availability_status", "available") == "on_hold") and is_exp_soon)
                or (instance.expires_at and instance.expires_at <= now)
            )
        )

        ret["days_remaining"] = days_rem
        ret["daysRemaining"] = days_rem
        ret["is_expiring_soon"] = is_exp_soon
        ret["isExpiringSoon"] = is_exp_soon
        ret["is_approval_expired"] = is_approval_expired
        ret["isApprovalExpired"] = is_approval_expired
        ret["approval_validity_days"] = approval_val_days
        ret["builder_approval_status"] = getattr(instance, "builder_approval_status", "not_required")
        ret["builderApprovalStatus"] = getattr(instance, "builder_approval_status", "not_required")
        ret["builder_approval_message"] = getattr(instance, "builder_approval_message", "")
        ret["builderApprovalMessage"] = getattr(instance, "builder_approval_message", "")
        ret["builder_approved_at"] = getattr(instance, "builder_approved_at", None)
        ret["builderApprovedAt"] = getattr(instance, "builder_approved_at", None)
        ret["builder_approval_expires_at"] = getattr(instance, "builder_approval_expires_at", None)
        ret["builderApprovalExpiresAt"] = getattr(instance, "builder_approval_expires_at", None)
        ret["can_activate_plan"] = can_act

        if getattr(instance, "builder_project", None):
            bp = instance.builder_project
            proj_data = {
                "id": bp.id,
                "projectId": bp.project_id,
                "projectName": bp.project_name,
                "developerName": bp.developer_name,
                "city": bp.city,
                "locality": bp.locality,
                "fullAddress": bp.full_address,
                "reraNumber": bp.rera_number if bp.rera_approved else "",
                "reraApproved": bp.rera_approved,
                "projectStatus": bp.project_status,
                "projectType": bp.project_type,
                "openForChannelPartners": getattr(bp, "open_for_channel_partners", True),
                "launch_date": bp.launch_date.isoformat() if bp.launch_date else None,
                "lunch_date": bp.launch_date.isoformat() if bp.launch_date else None,
                "expected_possession_date": bp.expected_possession_date.isoformat() if bp.expected_possession_date else None,
                "possession_date": bp.expected_possession_date.isoformat() if bp.expected_possession_date else None,
                "price": str(bp.price) if bp.price is not None else "0.00",
                "min_price": str(bp.min_price) if bp.min_price is not None else "0.00",
                "minPrice": str(bp.min_price) if bp.min_price is not None else "0.00",
                "max_price": str(bp.max_price) if bp.max_price is not None else "0.00",
                "maxPrice": str(bp.max_price) if bp.max_price is not None else "0.00",
                "is_active": bp.is_active,
                "isActive": bp.is_active,
                "moderation_status": bp.moderation_status,
                "moderationStatus": bp.moderation_status,
                "requires_payment": bp.requires_payment,
                "requiresPayment": bp.requires_payment,
                "payment_status": bp.payment_status,
                "paymentStatus": bp.payment_status,
            }
            ret["builderProject"] = proj_data
            ret["builder_project"] = proj_data
            ret["builderProjectId"] = bp.project_id
            ret["builder_project_id"] = bp.project_id
            ret["is_parent_project_active"] = bool(bp.is_active)
            ret["isParentProjectActive"] = bool(bp.is_active)
            ret["parent_project_status"] = bp.moderation_status
            ret["parentProjectStatus"] = bp.moderation_status
        else:
            ret["builderProject"] = None
            ret["builder_project"] = None
            ret["builderProjectId"] = None
            ret["builder_project_id"] = None
            ret["is_parent_project_active"] = True
            ret["isParentProjectActive"] = True
            ret["parent_project_status"] = None
            ret["parentProjectStatus"] = None
        ret["canActivatePlan"] = can_act
        ret["can_renew"] = can_rnw
        ret["canRenew"] = can_rnw
        can_untag = bool(
            getattr(instance, "builder_project_id", None)
            and getattr(instance, "builder_approval_status", "") in ("pending", "approved")
        )
        ret["can_untag"] = can_untag
        ret["canUntag"] = can_untag

        renewal_info = None
        if can_rnw and instance.selected_plan:
            from Subscriptions.services import resolve_dynamic_single_renewal_pricing
            owner_obj = self._get_owner(instance) or instance.user
            pricing = resolve_dynamic_single_renewal_pricing(owner_obj, instance)
            if pricing.get("success"):
                p_obj = pricing["plan"]
                curr_price = pricing["renewal_price"]
                r_days = pricing["renewal_days"]
                prev_price = instance.selected_plan_price
                price_changed = bool(prev_price is not None and float(prev_price) != float(curr_price))
                renewal_info = {
                    "plan_id": p_obj.id,
                    "plan_name": p_obj.name,
                    "renewal_days": r_days,
                    "current_price": float(curr_price),
                    "previous_price": float(prev_price) if prev_price is not None else None,
                    "price_changed": price_changed,
                    "is_dynamic_unit_price": pricing.get("is_dynamic_rate", False),
                    "resolved_from_pack": pricing.get("resolved_from_pack", False),
                }
            else:
                plan = instance.selected_plan
                prev_price = instance.selected_plan_price
                current_price = plan.price
                price_changed = bool(prev_price is not None and float(prev_price) != float(current_price))
                renewal_info = {
                    "plan_id": plan.id,
                    "plan_name": plan.name,
                    "renewal_days": plan.listing_duration_days or plan.duration_days or 30,
                    "current_price": float(current_price),
                    "previous_price": float(prev_price) if prev_price is not None else None,
                    "price_changed": price_changed,
                }
        ret["renewal_info"] = renewal_info
        ret["renewalInfo"] = renewal_info

        # Action section metadata for owner listing dashboard
        action_data = {}
        mod_status = instance.moderation_status
        admin_remark = instance.admin_message or instance.rejection_reason or ""

        poster_meta = self._get_poster_meta(instance)
        is_ba = (poster_meta[0] == "BUILDER_AGENT")
        base_api_url = "/api/builder-agent/properties" if is_ba else "/api/listings/properties"
        base_web_url = "/builder-agent/properties" if is_ba else "/owner/properties"

        if mod_status == "needs_revision":
            action_data = {
                "type": "REVISION_REQUESTED",
                "status": "needs_revision",
                "label": "Action Required: Modifications Requested",
                "badge_color": "warning",
                "remark": admin_remark,
                "admin_remark": admin_remark,
                "admin_message": admin_remark,
                "feedback": instance.admin_feedback or {},
                "field_feedback": instance.admin_feedback or {},
                "can_edit": True,
                "can_resubmit": True,
                "resubmit_url": f"{base_api_url}/{instance.listing_id}/resubmit/",
                "edit_url": f"{base_web_url}/{instance.listing_id}/edit",
            }
        elif mod_status == "approved" and instance.requires_payment and is_approval_expired:
            has_ovr = bool(instance.is_plan_overridden and (instance.override_plan or instance.override_price is not None))
            can_ext = bool(not has_ovr and (getattr(instance, "approval_extensions_count", 0) or 0) < 1)
            action_data = {
                "type": "APPROVAL_EXPIRED",
                "status": "approval_expired",
                "label": "Approval Expired — Extend to Publish" if can_ext else "Approval Expired — Contact Admin",
                "badge_color": "error",
                "admin_remark": f"The {approval_val_days}-day validity window for publishing this listing after admin approval has lapsed." if can_ext else (
                    f"The {approval_val_days}-day validity window for publishing this listing has lapsed. Custom discounted listings cannot be self-extended." if has_ovr else
                    f"The {approval_val_days}-day validity window for publishing this listing has lapsed and your approval extension has already been used."
                ),
                "admin_message": f"The {approval_val_days}-day validity window for publishing this listing after admin approval has lapsed.",
                "can_edit": False,
                "is_locked": True,
                "can_activate_plan": False,
                "can_extend_approval": can_ext,
                "extend_approval_url": f"{base_api_url}/{instance.listing_id}/extend-approval/",
                "is_plan_overridden": has_ovr,
            }
        elif mod_status == "approved" and not instance.is_active and instance.request_verified_tag and instance.verification_status != "verified":
            has_override = bool(instance.is_plan_overridden and (instance.override_plan or instance.override_price is not None))
            if not instance.verification_fee_paid:
                action_data = {
                    "type": "VERIFICATION_PAYMENT_PENDING",
                    "status": "verification_payment_pending",
                    "label": "Pay Verified Tag Fee",
                    "badge_color": "warning",
                    "admin_remark": "",
                    "admin_message": "",
                    "can_edit": False,
                    "is_locked": True,
                    "can_activate_plan": False,
                    "can_cancel_verification": True,
                    "cancel_verification_url": f"/api/listings/properties/{instance.listing_id}/cancel-verification-request/",
                    "verification_fee_amount": float(instance.verification_fee_amount or 999.00),
                    "verification_payment_page_url": f"{base_api_url}/{instance.listing_id}/verification-payment-page/",
                    "initiate_payment_url": f"/api/listings/properties/{instance.listing_id}/initiate-verification-payment/",
                    "has_override": has_override,
                    "is_plan_overridden": has_override,
                }
            elif not instance.slot_booking_datetime:
                action_data = {
                    "type": "BOOK_INSPECTION_SLOT",
                    "status": "book_inspection_slot",
                    "label": "Book Inspection Slot",
                    "badge_color": "info",
                    "admin_remark": "",
                    "admin_message": "",
                    "can_edit": False,
                    "is_locked": True,
                    "can_activate_plan": False,
                    "can_cancel_verification": True,
                    "cancel_verification_url": f"/api/listings/properties/{instance.listing_id}/cancel-verification-request/",
                    "book_slot_url": f"/api/listings/properties/{instance.listing_id}/book-inspection-slot/",
                    "has_override": has_override,
                    "is_plan_overridden": has_override,
                }
            else:
                action_data = {
                    "type": "INSPECTION_SCHEDULED",
                    "status": "inspection_scheduled",
                    "label": "Field Visit Scheduled",
                    "badge_color": "info",
                    "admin_remark": "",
                    "admin_message": "",
                    "can_edit": False,
                    "is_locked": True,
                    "can_activate_plan": False,
                    "can_cancel_verification": True,
                    "cancel_verification_url": f"/api/listings/properties/{instance.listing_id}/cancel-verification-request/",
                    "slot_booking_datetime": instance.slot_booking_datetime.isoformat() if instance.slot_booking_datetime else None,
                    "assigned_agent": AgentBriefSerializer(instance.assigned_agent).data if instance.assigned_agent else None,
                    "has_override": has_override,
                    "is_plan_overridden": has_override,
                }
        elif mod_status == "approved" and instance.requires_payment and not is_approval_expired:
                from Subscriptions.services import get_user_remaining_listing_slots
                owner_obj = self._get_owner(instance)
                slot_info = get_user_remaining_listing_slots(owner_obj) if owner_obj else {"has_quota": False}
                has_override = bool(instance.is_plan_overridden and (instance.override_plan or instance.override_price is not None))
                if instance.selected_plan or has_override:
                    plan_obj = instance.selected_plan
                    if not has_override and plan_obj and plan_obj.price > Decimal("0.00") and (instance.selected_plan_price is None or instance.selected_plan_price <= Decimal("0.00")):
                        orig_price = Decimal(str(plan_obj.price))
                    else:
                        orig_price = Decimal(str(instance.selected_plan_price if instance.selected_plan_price is not None else (plan_obj.price if plan_obj else 0.0)))

                    payable_plan_obj = instance.override_plan if (has_override and instance.override_plan) else plan_obj
                    payable_price = orig_price
                    if has_override:
                        if instance.override_price is not None:
                            payable_price = Decimal(str(instance.override_price))
                        elif instance.override_plan:
                            payable_price = Decimal(str(instance.override_plan.price))

                    is_free_plan = payable_price <= Decimal("0.00")

                    from Subscriptions.models import calculate_gst_breakdown
                    orig_gst_pct = getattr(plan_obj, "gst_percentage", Decimal("0.00")) if plan_obj else Decimal("0.00")
                    orig_base, orig_gst_pct_q, orig_gst_amt, orig_total = calculate_gst_breakdown(orig_price, orig_gst_pct)
                    pay_gst_pct = (
                        instance.override_gst_percentage
                        if (has_override and instance.override_gst_percentage is not None)
                        else (getattr(payable_plan_obj, "gst_percentage", Decimal("0.00")) if payable_plan_obj else Decimal("0.00"))
                    )
                    pay_base, pay_gst_pct_q, pay_gst_amt, pay_total = calculate_gst_breakdown(payable_price, pay_gst_pct)

                    original_plan_dict = None
                    if plan_obj:
                        original_plan_dict = {
                            "id": plan_obj.id,
                            "name": instance.selected_plan_name or plan_obj.name,
                            "price": float(orig_base),
                            "base_price": float(orig_base),
                            "gst_percentage": float(orig_gst_pct_q),
                            "gst_amount": float(orig_gst_amt),
                            "total_price": float(orig_total),
                            "duration_days": plan_obj.listing_duration_days or plan_obj.duration_days or 30,
                            "features": plan_obj.features,
                            "plan_type": getattr(plan_obj, "plan_type", "POST_PLAN"),
                            "is_crossed_out": has_override,
                        }

                    payable_plan_dict = None
                    if payable_plan_obj:
                        payable_plan_dict = {
                            "id": payable_plan_obj.id,
                            "name": (instance.override_plan_name or payable_plan_obj.name) if (has_override and instance.override_plan) else (instance.selected_plan_name or payable_plan_obj.name),
                            "price": float(pay_base),
                            "base_price": float(pay_base),
                            "gst_percentage": float(pay_gst_pct_q),
                            "gst_amount": float(pay_gst_amt),
                            "total_price": float(pay_total),
                            "duration_days": payable_plan_obj.listing_duration_days or payable_plan_obj.duration_days or 30,
                            "features": payable_plan_obj.features,
                            "plan_type": getattr(payable_plan_obj, "plan_type", "POST_PLAN"),
                            "is_override": has_override,
                            "is_crossed_out": False,
                        }
                    elif has_override and original_plan_dict:
                        payable_plan_dict = dict(original_plan_dict)
                        payable_plan_dict["price"] = float(pay_base)
                        payable_plan_dict["base_price"] = float(pay_base)
                        payable_plan_dict["gst_percentage"] = float(pay_gst_pct_q)
                        payable_plan_dict["gst_amount"] = float(pay_gst_amt)
                        payable_plan_dict["total_price"] = float(pay_total)
                        payable_plan_dict["is_override"] = True
                        payable_plan_dict["is_crossed_out"] = False

                    discount_amount = round(float(max(Decimal("0.00"), orig_price - payable_price)), 2) if has_override else 0.0
                    discount_percentage = round(float(((orig_price - payable_price) / orig_price) * 100), 1) if (has_override and orig_price > Decimal("0.00") and orig_price > payable_price) else 0.0

                    action_data = {
                        "type": "MAKE_PAYMENT",
                        "status": "approved_pending_payment",
                        "label": ("Make Payment to Go Live (Special Offer)" if has_override else "Make Payment to Go Live") if not is_free_plan else "Activate Free Listing",
                        "badge_color": "success",
                        "admin_remark": "",
                        "admin_message": "",
                        "can_edit": False,
                        "is_locked": True,
                        "can_activate_plan": True,
                        "can_change_plan": False,
                        "has_override": has_override,
                        "is_plan_overridden": has_override,
                        "override_reason": instance.override_reason if has_override else "",
                        "original_plan": original_plan_dict,
                        "payable_plan": payable_plan_dict or original_plan_dict,
                        "selected_plan": payable_plan_dict or original_plan_dict,
                        "discount_amount": discount_amount,
                        "discount_percentage": discount_percentage,
                        "amount_due": float(payable_price),
                        "currency": "INR",
                        "activate_plan_url": f"{base_api_url}/{instance.listing_id}/activate-plan/",
                        "payment_page_url": f"{base_api_url}/{instance.listing_id}/payment-page/",
                        "is_verified": bool(instance.verification_status == "verified"),
                        "active_subscription_quota": {
                            "has_quota": slot_info.get("has_quota", False),
                            "slots_remaining": slot_info.get("slots_remaining", 0),
                            "plan_name": slot_info["active_subscription"].plan.name if slot_info.get("active_subscription") and slot_info["active_subscription"].plan else None,
                        },
                    }
                else:
                    action_data = {
                        "type": "CHOOSE_PLAN",
                        "status": "approved_pending_payment",
                        "label": "Choose Plan & Publish",
                        "badge_color": "success",
                        "admin_remark": "",
                        "admin_message": "",
                        "can_edit": False,
                        "is_locked": True,
                        "can_activate_plan": True,
                        "can_change_plan": False,
                        "activate_plan_url": f"{base_api_url}/{instance.listing_id}/activate-plan/",
                        "payment_page_url": f"{base_api_url}/{instance.listing_id}/payment-page/",
                        "is_verified": bool(instance.verification_status == "verified"),
                        "active_subscription_quota": {
                            "has_quota": slot_info.get("has_quota", False),
                            "slots_remaining": slot_info.get("slots_remaining", 0),
                            "plan_name": slot_info["active_subscription"].plan.name if slot_info.get("active_subscription") and slot_info["active_subscription"].plan else None,
                        },
                    }
        elif mod_status == "pending":
            action_data = {
                "type": "PENDING_APPROVAL",
                "status": "pending",
                "label": "Under Review" if not instance.resubmitted_at else "Resubmitted — Under Review",
                "badge_color": "info",
                "is_resubmitted": bool(instance.resubmitted_at),
                "admin_remark": admin_remark if instance.resubmitted_at else "",
                "admin_message": admin_remark if instance.resubmitted_at else "",
                "can_edit": True,
                "is_locked": False,
            }
        elif mod_status == "rejected":
            action_data = {
                "type": "REJECTED",
                "status": "rejected",
                "label": "Listing Rejected",
                "badge_color": "error",
                "admin_remark": admin_remark,
                "admin_message": admin_remark,
                "can_edit": True,
                "is_locked": False,
            }
        elif instance.is_active:
            action_data = {
                "type": "PUBLISHED",
                "status": "published",
                "label": "Live on Marketplace",
                "badge_color": "success",
                "can_edit": False,
                "is_locked": True,
                "can_renew": can_rnw,
                "renew_url": f"{base_api_url}/{instance.listing_id}/renew/" if can_rnw else None,
                "renewal_info": renewal_info,
            }
        else:
            action_data = {
                "type": "INACTIVE",
                "status": "inactive",
                "label": "Inactive",
                "badge_color": "secondary",
                "admin_remark": admin_remark,
                "can_edit": False if mod_status == "approved" else True,
                "is_locked": bool(mod_status == "approved"),
                "can_renew": can_rnw,
                "renew_url": f"{base_api_url}/{instance.listing_id}/renew/" if can_rnw else None,
                "renewal_info": renewal_info,
            }

        ret["action"] = action_data
        ret["action_section"] = action_data
        ret["actionSection"] = action_data
        can_edit_flag = bool(mod_status in ("pending", "needs_revision", "rejected"))
        is_locked_flag = bool(mod_status == "approved")
        ret["can_edit"] = can_edit_flag
        ret["canEdit"] = can_edit_flag
        ret["is_locked"] = is_locked_flag
        ret["isLocked"] = is_locked_flag
        ret["can_submit_edit_request"] = self.get_can_submit_edit_request(instance)
        ret["canSubmitEditRequest"] = self.get_can_submit_edit_request(instance)
        ret["has_used_edit_request"] = self.get_has_used_edit_request(instance)
        ret["hasUsedEditRequest"] = self.get_has_used_edit_request(instance)
        ret["remark"] = admin_remark
        ret["admin_remark"] = admin_remark
        ret["adminRemark"] = admin_remark
        ret["admin_message"] = instance.admin_message or ""
        ret["adminMessage"] = instance.admin_message or ""
        ret["admin_feedback"] = instance.admin_feedback or {}
        ret["adminFeedback"] = instance.admin_feedback or {}
        ret["resubmitted_at"] = instance.resubmitted_at.isoformat() if instance.resubmitted_at else None
        ret["resubmittedAt"] = instance.resubmitted_at.isoformat() if instance.resubmitted_at else None
        ret["revision_requested_at"] = instance.revision_requested_at.isoformat() if instance.revision_requested_at else None
        ret["revisionRequestedAt"] = instance.revision_requested_at.isoformat() if instance.revision_requested_at else None

        # Real-time payment_status resolution for legacy active listings
        # Guard: Never mutate or mark a listing as "paid" if it is pending moderation or requires payment!
        if instance.is_active and not instance.requires_payment:
            raw_status = ret.get("payment_status", getattr(instance, "payment_status", "pending"))
            if raw_status in ("pending", "", None):
                is_paid_plan = bool(
                    (instance.selected_plan and getattr(instance.selected_plan, "price", 0) > 0)
                    or (instance.selected_plan_price and instance.selected_plan_price > 0)
                    or (instance.user_subscription and instance.user_subscription.plan and getattr(instance.user_subscription.plan, "price", 0) > 0)
                )
                resolved_status = "paid" if is_paid_plan else "not_required"
                ret["payment_status"] = resolved_status
                ret["requires_payment"] = False
                if getattr(instance, "payment_status", None) != resolved_status:
                    try:
                        PropertyListing.objects.filter(pk=instance.pk).update(
                            payment_status=resolved_status,
                            requires_payment=False,
                        )
                        instance.payment_status = resolved_status
                        instance.requires_payment = False
                    except Exception:
                        pass

        return ret

    def get_badges(self, obj):
        return resolve_property_badges(obj)

    def get_badge_text(self, obj):
        return resolve_primary_badge_text(obj)

    def get_badgeText(self, obj):
        return resolve_primary_badge_text(obj)

    def _get_poster_meta(self, obj):
        if not hasattr(obj, "_cached_poster_meta"):
            obj._cached_poster_meta = resolve_poster_details(obj, self.context)
        return obj._cached_poster_meta

    def get_posted_by(self, obj):
        return self._get_poster_meta(obj)[0]

    def get_postedBy(self, obj):
        return self._get_poster_meta(obj)[0]

    def get_posted_by_label(self, obj):
        return self._get_poster_meta(obj)[1]

    def get_postedByLabel(self, obj):
        return self._get_poster_meta(obj)[1]

    def get_poster_details(self, obj):
        return self._get_poster_meta(obj)[2]

    def get_posterDetails(self, obj):
        return self._get_poster_meta(obj)[3]

    def get_selected_plan(self, obj):
        if obj.selected_plan:
            return {
                "id": obj.selected_plan.id,
                "name": obj.selected_plan.name,
                "price": float(obj.selected_plan.price),
                "duration_days": obj.selected_plan.duration_days,
                "max_listings": obj.selected_plan.max_listings,
            }
        return None

    def get_user_subscription_info(self, obj):
        owner = self._get_owner(obj)
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        from Listings.models import PropertyListing
        from django.db.models import Q
        now = timezone.now()
        active_sub = UserSubscription.objects.select_related("plan").filter(
            user=owner,
            status=SubscriptionStatus.ACTIVE,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).first() if owner else None
        active_count = PropertyListing.objects.filter(user=obj.user, is_active=True).count()
        if active_sub and active_sub.plan:
            max_allowed = active_sub.effective_max_listings or 0
            is_unlimited = (max_allowed == 999)
            remaining = 999 if is_unlimited else max(0, max_allowed - active_count)
            return {
                "has_active_subscription": True,
                "plan_name": active_sub.plan.name,
                "quota_used": active_count,
                "max_quota": max_allowed,
                "remaining_quota": remaining,
                "is_covered": (is_unlimited or remaining > 0 or not obj.requires_payment),
            }
        return {
            "has_active_subscription": False,
            "plan_name": None,
            "quota_used": active_count,
            "max_quota": 0,
            "remaining_quota": 0,
            "is_covered": False,
        }

    def get_admin_action_type(self, obj):
        if obj.requires_payment and obj.payment_status != "paid":
            return "APPROVE_AND_SEND_PAYMENT"
        return "APPROVE_DIRECTLY"

    def get_adminActionType(self, obj):
        return self.get_admin_action_type(obj)

    def get_verification_checklist(self, obj):
        checklist = getattr(obj, "verification_checklist", None)
        if not checklist:
            try:
                checklist = PropertyVerificationChecklist.objects.get(listing=obj)
            except PropertyVerificationChecklist.DoesNotExist:
                checklist = None
        if checklist:
            return PropertyVerificationChecklistSerializer(checklist, context=self.context).data
        return None

    def _get_owner(self, obj):
        if not obj or not getattr(obj, "user", None):
            return None
        if hasattr(obj, "_cached_owner"):
            return obj._cached_owner
        users_map = self.context.get("users_map") if self.context else None
        if users_map and obj.user in users_map:
            owner = users_map[obj.user]
        else:
            owner = getattr(obj, "user_profile", None)
            if owner is None:
                from LoginAccess.models import Admin
                owner = Admin.objects.filter(user_id=obj.user).first()
        obj._cached_owner = owner
        return owner

    def get_owner_name(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "name", "")

    def get_owner_mobile(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "mobile_number", "")

    def get_owner_email(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "email", "")


class PublicPropertyReadSerializer(serializers.ModelSerializer):
    """Public read serializer for search and public detail pages."""
    media_files = PropertyMediaSerializer(many=True, read_only=True)
    document_files = PropertyDocumentSerializer(many=True, read_only=True)
    posted_by = serializers.SerializerMethodField()
    postedBy = serializers.SerializerMethodField()
    posted_by_label = serializers.SerializerMethodField()
    postedByLabel = serializers.SerializerMethodField()
    poster_details = serializers.SerializerMethodField()
    posterDetails = serializers.SerializerMethodField()
    isFeatured = serializers.BooleanField(source="is_featured", read_only=True)
    featuredUntil = serializers.DateTimeField(source="featured_until", read_only=True)
    isPopular = serializers.BooleanField(source="is_popular", read_only=True)
    badges = serializers.SerializerMethodField()
    badge_text = serializers.SerializerMethodField()
    badgeText = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="property_price", max_digits=14, decimal_places=2, read_only=True)
    bhk = serializers.CharField(source="noof_bhk", read_only=True)
    built_up_area = serializers.CharField(source="builtup_area", read_only=True)
    age_of_property = serializers.CharField(source="property_age", read_only=True)
    verified_tag_plan_id = serializers.IntegerField(source="selected_plan_id", read_only=True)
    photos = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        exclude = ["rejection_reason", "assigned_agent"]

    def get_photos(self, obj):
        request = self.context.get("request")
        urls = []
        for m in obj.media_files.all():
            if m.image:
                try:
                    urls.append(request.build_absolute_uri(m.image.url) if request else m.image.url)
                except Exception:
                    urls.append(str(m.image.url))
        return urls

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v

        if getattr(instance, "builder_project", None):
            bp = instance.builder_project
            proj_data = {
                "id": bp.id,
                "projectId": bp.project_id,
                "projectName": bp.project_name,
                "developerName": bp.developer_name,
                "city": bp.city,
                "locality": bp.locality,
                "fullAddress": bp.full_address,
                "reraNumber": bp.rera_number if bp.rera_approved else "",
                "reraApproved": bp.rera_approved,
                "projectStatus": bp.project_status,
                "projectType": bp.project_type,
                "openForChannelPartners": getattr(bp, "open_for_channel_partners", True),
                "launch_date": bp.launch_date.isoformat() if bp.launch_date else None,
                "lunch_date": bp.launch_date.isoformat() if bp.launch_date else None,
                "expected_possession_date": bp.expected_possession_date.isoformat() if bp.expected_possession_date else None,
                "possession_date": bp.expected_possession_date.isoformat() if bp.expected_possession_date else None,
                "price": str(bp.price) if bp.price is not None else "0.00",
                "min_price": str(bp.min_price) if bp.min_price is not None else "0.00",
                "minPrice": str(bp.min_price) if bp.min_price is not None else "0.00",
                "max_price": str(bp.max_price) if bp.max_price is not None else "0.00",
                "maxPrice": str(bp.max_price) if bp.max_price is not None else "0.00",
                "is_active": bp.is_active,
                "isActive": bp.is_active,
                "moderation_status": bp.moderation_status,
                "moderationStatus": bp.moderation_status,
                "requires_payment": bp.requires_payment,
                "requiresPayment": bp.requires_payment,
                "payment_status": bp.payment_status,
                "paymentStatus": bp.payment_status,
            }
            ret["builderProject"] = proj_data
            ret["builder_project"] = proj_data
            ret["builderProjectId"] = bp.project_id
            ret["builder_project_id"] = bp.project_id
            ret["is_parent_project_active"] = bool(bp.is_active)
            ret["isParentProjectActive"] = bool(bp.is_active)
            ret["parent_project_status"] = bp.moderation_status
            ret["parentProjectStatus"] = bp.moderation_status
        else:
            ret["builderProject"] = None
            ret["builder_project"] = None
            ret["builderProjectId"] = None
            ret["builder_project_id"] = None
            ret["is_parent_project_active"] = True
            ret["isParentProjectActive"] = True
            ret["parent_project_status"] = None
            ret["parentProjectStatus"] = None

        # Explicit Card & Action Metadata
        lt_str = str(getattr(instance, "listing_type", "") or "").strip().lower()
        is_rent = lt_str in ("rent", "lease")
        price_val = getattr(instance, "property_price", None)
        try:
            num_price = float(price_val) if price_val is not None else 0.0
        except (ValueError, TypeError):
            num_price = 0.0

        # If unit is tagged to a builder project, it ALWAYS inherits the developer's set pricing
        bp = getattr(instance, "builder_project", None)
        price_suffix = ""
        if bp:
            bp_min = float(bp.min_price or 0.0)
            bp_max = float(bp.max_price or 0.0)
            bp_p = float(bp.price or 0.0)
            if bp_min > 0.0 and bp_max > bp_min:
                price_display = f"₹{int(bp_min):,} - ₹{int(bp_max):,}"
                effective_price = bp_min
            elif bp_min > 0.0:
                price_display = f"Starting from ₹{int(bp_min):,}"
                effective_price = bp_min
            elif bp_p > 0.0:
                price_display = f"₹{int(bp_p):,}"
                effective_price = bp_p
            else:
                price_display = "Price on Request"
                effective_price = 0.0

            if effective_price > 0:
                ret["price"] = f"{effective_price:.2f}"
                ret["property_price"] = f"{effective_price:.2f}"
            ret["price_display"] = price_display
            ret["priceDisplay"] = price_display
        else:
            price_suffix = "/mo" if is_rent else ""
            price_display = f"₹{int(num_price):,}{price_suffix}" if num_price > 0 else "Price on Request"
            ret["price_display"] = price_display
            ret["priceDisplay"] = price_display

        posted_by = ret.get("posted_by") or ""
        if posted_by == "OWNER":
            cta_label = "Contact Owner"
        elif posted_by in ("BUILDER", "DEVELOPER"):
            cta_label = "Contact Builder"
        else:
            cta_label = "Contact Agent"

        listing_id = getattr(instance, "listing_id", None) or getattr(instance, "id", "")
        action_url = f"/properties/{listing_id}"

        ret["kind"] = "property"
        ret["price_suffix"] = price_suffix
        ret["priceSuffix"] = price_suffix
        ret["price_display"] = price_display
        ret["priceDisplay"] = price_display
        ret["cta_label"] = cta_label
        ret["ctaLabel"] = cta_label
        ret["cta_action"] = "INQUIRE"
        ret["ctaAction"] = "INQUIRE"
        ret["action_url"] = action_url
        ret["actionUrl"] = action_url
        can_untag = bool(
            getattr(instance, "builder_project_id", None)
            and getattr(instance, "builder_approval_status", "") in ("pending", "approved")
        )
        ret["can_untag"] = can_untag
        ret["canUntag"] = can_untag
        return ret

    def get_badges(self, obj):
        return resolve_property_badges(obj)

    def get_badge_text(self, obj):
        return resolve_primary_badge_text(obj)

    def get_badgeText(self, obj):
        return resolve_primary_badge_text(obj)

    def _get_poster_meta(self, obj):
        if not hasattr(obj, "_cached_poster_meta"):
            obj._cached_poster_meta = resolve_poster_details(obj, self.context)
        return obj._cached_poster_meta

    def get_posted_by(self, obj):
        return self._get_poster_meta(obj)[0]

    def get_postedBy(self, obj):
        return self._get_poster_meta(obj)[0]

    def get_posted_by_label(self, obj):
        return self._get_poster_meta(obj)[1]

    def get_postedByLabel(self, obj):
        return self._get_poster_meta(obj)[1]

    def get_poster_details(self, obj):
        return self._get_poster_meta(obj)[2]

    def get_posterDetails(self, obj):
        return self._get_poster_meta(obj)[3]


def _to_snake_case(name):
    if not isinstance(name, str):
        return name
    s1 = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', name)
    return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s1).lower()


def _normalize_property_payload(data, is_update=False, existing_instance=None):
    """Normalizes camelCase frontend ListingPayload into snake_case model fields."""
    data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))

    # selectedUser / user mapping
    raw_user = data_dict.get("selectedUser") or data_dict.get("userId") or data_dict.get("user")
    if raw_user and "target_user_id" not in data_dict:
        data_dict["target_user_id"] = str(raw_user).strip()

    # Title
    if "listingTitle" in data_dict and "listing_title" not in data_dict:
        data_dict["listing_title"] = data_dict["listingTitle"]
    elif "title" in data_dict and "listing_title" not in data_dict:
        data_dict["listing_title"] = data_dict["title"]

    # Listing Type (Buy -> Sale, Rent -> Rent)
    raw_lt = data_dict.get("listingType") or data_dict.get("listing_type") or ""
    if raw_lt:
        normalized_lt = "Sale" if str(raw_lt).strip().lower() in ("buy", "sale", "sell") else str(raw_lt).strip().title()
        data_dict["listing_type"] = normalized_lt
        data_dict["listingType"] = normalized_lt
    elif not is_update and "listing_type" not in data_dict:
        data_dict["listing_type"] = "Sale"

    # Sell Type (New vs ReSell)
    raw_st = data_dict.get("projectSellType") or data_dict.get("sale_type") or ""
    if raw_st:
        normalized_st = "New" if str(raw_st).strip().lower() == "new" else "Resale"
        data_dict["sale_type"] = normalized_st
    elif not is_update and "sale_type" not in data_dict:
        data_dict["sale_type"] = "Resale"

    # Property Type
    if "propertyType" in data_dict and "property_type" not in data_dict:
        data_dict["property_type"] = data_dict["propertyType"]

    # Price & Unit
    raw_price = (
        data_dict.get("price")
        or data_dict.get("property_price")
        or data_dict.get("propertyPrice")
        or data_dict.get("expected_price")
        or data_dict.get("expectedPrice")
    )
    if raw_price is not None:
        clean_p = str(raw_price).replace(",", "").replace("₹", "").strip()
        data_dict["property_price"] = clean_p or "0.00"
    if "priceUnit" in data_dict and "price_unit" not in data_dict:
        data_dict["price_unit"] = str(data_dict["priceUnit"]).strip()

    # Negotiable
    if "priceNegotiable" in data_dict and "if_negotiable" not in data_dict:
        val = data_dict["priceNegotiable"]
        data_dict["if_negotiable"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)

    # Security Deposit & Maintenance
    if "securityDeposit" in data_dict and "security_deposit" not in data_dict:
        data_dict["security_deposit"] = str(data_dict["securityDeposit"]).strip()
    if "maintenanceCharges" in data_dict and "maintenance_charges" not in data_dict:
        data_dict["maintenance_charges"] = str(data_dict["maintenanceCharges"]).strip()

    # Description & Bathrooms
    if "description" in data_dict:
        data_dict["description"] = str(data_dict["description"]).strip()
    if "bathrooms" in data_dict:
        data_dict["bathrooms"] = str(data_dict["bathrooms"]).strip()

    # Specs
    raw_bhk = data_dict.get("bhk") or data_dict.get("ownerPlotType") or data_dict.get("owner_plot_type") or data_dict.get("noof_bhk")
    if raw_bhk and "noof_bhk" not in data_dict:
        data_dict["noof_bhk"] = str(raw_bhk).strip()

    raw_carpet = data_dict.get("carpetArea") or data_dict.get("carpet_area") or data_dict.get("ownerPlotArea") or data_dict.get("owner_plot_area")
    if raw_carpet and "carpet_area" not in data_dict:
        data_dict["carpet_area"] = str(raw_carpet).strip()

    raw_bup = data_dict.get("built_up_area") or data_dict.get("builtUpArea") or data_dict.get("builtup_area")
    if raw_bup is not None and "builtup_area" not in data_dict:
        data_dict["builtup_area"] = str(raw_bup).strip()

    raw_floor = data_dict.get("floor_number") or data_dict.get("floorNumber")
    if raw_floor is not None and "floor_number" not in data_dict:
        data_dict["floor_number"] = str(raw_floor).strip()

    raw_total_floors = data_dict.get("total_floors") or data_dict.get("totalFloors")
    if raw_total_floors is not None and "total_floors" not in data_dict:
        data_dict["total_floors"] = str(raw_total_floors).strip()

    raw_age = data_dict.get("age_of_property") or data_dict.get("ageOfProperty") or data_dict.get("property_age")
    if raw_age is not None and "property_age" not in data_dict:
        data_dict["property_age"] = str(raw_age).strip()

    raw_facing = data_dict.get("facing_direction") or data_dict.get("facingDirection")
    if raw_facing is not None and "facing_direction" not in data_dict:
        data_dict["facing_direction"] = str(raw_facing).strip()

    raw_furnishing = data_dict.get("furnishing")
    if raw_furnishing is not None and "furnishing" not in data_dict:
        data_dict["furnishing"] = str(raw_furnishing).strip()

    raw_parking = data_dict.get("parking_type") or data_dict.get("parkingType")
    if raw_parking is not None and "parking_type" not in data_dict:
        data_dict["parking_type"] = str(raw_parking).strip()

    raw_possession = data_dict.get("possession_status") or data_dict.get("possessionStatus") or data_dict.get("availability")
    if raw_possession is not None and "possession_status" not in data_dict:
        data_dict["possession_status"] = str(raw_possession).strip()

    if "videoUrl" in data_dict and "video_url" not in data_dict:
        data_dict["video_url"] = str(data_dict["videoUrl"]).strip()

    if "latitude" in data_dict:
        data_dict["latitude"] = str(data_dict["latitude"]).strip()
    if "longitude" in data_dict:
        data_dict["longitude"] = str(data_dict["longitude"]).strip()

    # Boolean review toggles
    raw_req_ver = (
        data_dict.get("request_verified_tag")
        if "request_verified_tag" in data_dict
        else (
            data_dict.get("requestVerifiedTag")
            if "requestVerifiedTag" in data_dict
            else data_dict.get("request_verification")
        )
    )
    if raw_req_ver is not None and "request_verified_tag" not in data_dict:
        data_dict["request_verified_tag"] = str(raw_req_ver).lower() in ("true", "1", "yes") if isinstance(raw_req_ver, str) else bool(raw_req_ver)

    if "shareMobileNumber" in data_dict and "share_mobile_number" not in data_dict:
        val = data_dict["shareMobileNumber"]
        data_dict["share_mobile_number"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)

    if "isPopular" in data_dict and "is_popular" not in data_dict:
        val = data_dict["isPopular"]
        data_dict["is_popular"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)

    if "isFeatured" in data_dict and "is_featured" not in data_dict:
        val = data_dict["isFeatured"]
        data_dict["is_featured"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)

    # Amenities & Custom Amenities
    raw_am = (
        data.getlist("amenities")
        if hasattr(data, "getlist") and len(data.getlist("amenities")) > 1
        else (data_dict.get("amenities") or (data.getlist("amenities") if hasattr(data, "getlist") else None))
    )
    if isinstance(raw_am, str):
        try:
            import json
            data_dict["amenities"] = json.loads(raw_am)
        except Exception:
            data_dict["amenities"] = [a.strip() for a in raw_am.split(",") if a.strip()]
    elif isinstance(raw_am, list):
        cleaned_am = []
        for item in raw_am:
            if isinstance(item, str) and item.startswith("["):
                try:
                    import json
                    cleaned_am.extend(json.loads(item))
                except Exception:
                    cleaned_am.append(item)
            else:
                cleaned_am.append(item)
        data_dict["amenities"] = cleaned_am

    raw_cam = (
        (data.getlist("customAmenities") or data.getlist("custom_amenities"))
        if hasattr(data, "getlist") and (len(data.getlist("customAmenities")) > 1 or len(data.getlist("custom_amenities")) > 1)
        else (
            data_dict.get("customAmenities")
            or data_dict.get("custom_amenities")
            or (data.getlist("customAmenities") if hasattr(data, "getlist") and data.getlist("customAmenities") else None)
            or (data.getlist("custom_amenities") if hasattr(data, "getlist") and data.getlist("custom_amenities") else None)
        )
    )
    if isinstance(raw_cam, str):
        try:
            import json
            data_dict["custom_amenities"] = json.loads(raw_cam)
        except Exception:
            data_dict["custom_amenities"] = [a.strip() for a in raw_cam.split(",") if a.strip()]
    elif isinstance(raw_cam, list):
        cleaned_cam = []
        for item in raw_cam:
            if isinstance(item, str) and item.startswith("["):
                try:
                    import json
                    cleaned_cam.extend(json.loads(item))
                except Exception:
                    cleaned_cam.append(item)
            else:
                cleaned_cam.append(item)
        data_dict["custom_amenities"] = cleaned_cam

    # Master Project Reference (builder_project / builderProject / projectId / project_id)
    raw_bp = (
        data_dict.get("builder_project")
        or data_dict.get("builderProject")
        or data_dict.get("projectId")
        or data_dict.get("project_id")
    )
    if raw_bp:
        from Builder.models import BuilderProject
        bp_obj = None
        if isinstance(raw_bp, BuilderProject):
            bp_obj = raw_bp
        elif str(raw_bp).isdigit():
            bp_obj = BuilderProject.objects.filter(id=int(raw_bp), is_active=True, moderation_status="approved").first()
        if not bp_obj:
            bp_obj = BuilderProject.objects.filter(project_id=str(raw_bp).strip(), is_active=True, moderation_status="approved").first()
        if not bp_obj:
            data_dict["_invalid_builder_project_ref"] = str(raw_bp)

        if bp_obj:
            data_dict["builder_project"] = bp_obj.id
            if bp_obj.city:
                data_dict["city"] = bp_obj.city
            if bp_obj.locality:
                data_dict["locality"] = bp_obj.locality
            if not data_dict.get("full_address"):
                data_dict["full_address"] = bp_obj.full_address
            if not data_dict.get("landmark") and bp_obj.landmark:
                data_dict["landmark"] = bp_obj.landmark
            if not data_dict.get("pincode") and bp_obj.pincode:
                data_dict["pincode"] = bp_obj.pincode
            if not data_dict.get("latitude") and bp_obj.latitude:
                data_dict["latitude"] = bp_obj.latitude
            if not data_dict.get("longitude") and bp_obj.longitude:
                data_dict["longitude"] = bp_obj.longitude
            if not data_dict.get("listing_title"):
                bhk_str = f"{data_dict.get('noof_bhk')} BHK " if data_dict.get("noof_bhk") else ""
                data_dict["listing_title"] = f"{bhk_str}Unit in {bp_obj.project_name}"
            if not data_dict.get("amenities") and bp_obj.amenities:
                data_dict["amenities"] = bp_obj.amenities

    # Location full_address auto-synthesis if omitted
    if not is_update and not data_dict.get("full_address"):
        loc = str(data_dict.get("locality") or "").strip()
        lm = str(data_dict.get("landmark") or "").strip()
        ct = str(data_dict.get("city") or "").strip()
        pin = str(data_dict.get("pincode") or "").strip()
        parts = [p for p in [loc, lm, ct] if p]
        addr = ", ".join(parts)
        if pin:
            addr = f"{addr} - {pin}" if addr else pin
        data_dict["full_address"] = addr or ct or "Bhubaneswar"

    # Pack type-specific specs into specs_payload (strictly snake_case only!)
    spec_field_map = {
        "pg_room_type": ["pg_room_type", "pgRoomType"],
        "pg_food_included": ["pg_food_included", "pgFoodIncluded"],
        "pg_type": ["pg_type", "pgType"],
        "boundary_wall": ["boundary_wall", "boundaryWall"],
        "shed_height": ["shed_height", "shedHeight"],
        "approach_road_width": ["approach_road_width", "approachRoadWidth"],
        "owner_plot_type": ["owner_plot_type", "ownerPlotType"],
        "owner_plot_area": ["owner_plot_area", "ownerPlotArea"],
    }

    has_explicit_specs = "specs_payload" in data_dict
    has_spec_fields = any(cand in data_dict for candidate_keys in spec_field_map.values() for cand in candidate_keys)

    if is_update and not has_explicit_specs and not has_spec_fields:
        # Partial update did not specify any spec keys; preserve existing instance specs
        data_dict.pop("specs_payload", None)
    else:
        base_specs = {}
        if is_update and existing_instance and getattr(existing_instance, "specs_payload", None):
            base_specs = dict(existing_instance.specs_payload or {})

        raw_specs = data_dict.get("specs_payload") or {}
        if isinstance(raw_specs, dict):
            for k, v in raw_specs.items():
                base_specs[_to_snake_case(k)] = v

        for target_key, candidate_keys in spec_field_map.items():
            for cand in candidate_keys:
                if cand in data_dict and data_dict[cand] is not None:
                    base_specs[target_key] = data_dict[cand]
                    break

        data_dict["specs_payload"] = base_specs

    # Selected Plan mapping (supports camelCase and snake_case)
    raw_plan = (
        data_dict.get("selected_plan_id")
        or data_dict.get("selectedPlanId")
        or data_dict.get("verified_tag_plan_id")
        or data_dict.get("verifiedTagPlanId")
        or data_dict.get("selected_plan")
        or data_dict.get("selectedPlan")
        or data_dict.get("plan_id")
        or data_dict.get("planId")
    )
    if raw_plan:
        data_dict["selected_plan"] = raw_plan

    # Alias media/images to photos if photos not explicitly provided
    if "images" in data_dict and "photos" not in data_dict:
        data_dict["photos"] = data_dict["images"]
    if "media" in data_dict and "photos" not in data_dict and "media_images" not in data_dict:
        data_dict["photos"] = data_dict["media"]

    # Normalize photos & media_images (supports lists with empty slots, JSON strings, comma-delimited strings, and QueryDict lists)
    for field_name in ("photos", "media_images"):
        raw_val = (
            data.getlist(field_name)
            if hasattr(data, "getlist") and (len(data.getlist(field_name)) > 1 or (data.getlist(field_name) and hasattr(data.getlist(field_name)[0], "read")))
            else (data_dict.get(field_name) or (data.getlist(field_name) if hasattr(data, "getlist") else None))
        )
        if raw_val is None:
            continue

        if isinstance(raw_val, str):
            raw_val = raw_val.strip()
            if raw_val.startswith("[") or raw_val.startswith("{"):
                try:
                    import json
                    raw_val = json.loads(raw_val)
                    if isinstance(raw_val, dict):
                        raw_val = [raw_val]
                except Exception:
                    raw_val = [p.strip() for p in raw_val.split(",") if p.strip()]
            elif "," in raw_val:
                raw_val = [p.strip() for p in raw_val.split(",") if p.strip()]
            elif raw_val:
                raw_val = [raw_val]
            else:
                raw_val = []

        if isinstance(raw_val, list):
            cleaned = []
            for item in raw_val:
                if not item:
                    continue
                if hasattr(item, "read") or hasattr(item, "file") or hasattr(item, "chunks"):
                    cleaned.append(item)
                elif isinstance(item, str) and item.strip():
                    item_str = item.strip()
                    if item_str.startswith("["):
                        try:
                            import json
                            for sub in json.loads(item_str):
                                if sub and str(sub).strip():
                                    cleaned.append(str(sub).strip())
                            continue
                        except Exception:
                            pass
                    cleaned.append(item_str)
                elif isinstance(item, dict):
                    url = (
                        item.get("url")
                        or item.get("image")
                        or item.get("src")
                        or item.get("preview")
                        or item.get("uri")
                        or item.get("path")
                        or item.get("fileUrl")
                        or ""
                    )
                    if url and isinstance(url, str) and url.strip():
                        cleaned.append(url.strip())
                    else:
                        file_obj = None
                        for v in item.values():
                            if hasattr(v, "read") or hasattr(v, "file") or hasattr(v, "chunks"):
                                file_obj = v
                                break
                        if file_obj:
                            cleaned.append(file_obj)
            data_dict[field_name] = cleaned

    return data_dict


class FlexibleImageOrUrlField(serializers.Field):
    """
    Accepts:
    1. UploadedFile instances (InMemoryUploadedFile, TemporaryUploadedFile, SimpleUploadedFile, etc.)
    2. Image URLs or file paths (strings)
    3. Dictionaries containing an image URL (e.g. {'url': '...'}, {'preview': '...'}, etc.)
    """
    def to_internal_value(self, data):
        if hasattr(data, "read") or hasattr(data, "file") or hasattr(data, "chunks"):
            return data
        if isinstance(data, str) and data.strip():
            return data.strip()
        if isinstance(data, dict):
            url = (
                data.get("url")
                or data.get("image")
                or data.get("src")
                or data.get("preview")
                or data.get("uri")
                or data.get("path")
                or data.get("fileUrl")
                or ""
            )
            if url and isinstance(url, str) and url.strip():
                return url.strip()
            for v in data.values():
                if hasattr(v, "read") or hasattr(v, "file") or hasattr(v, "chunks"):
                    return v
        raise serializers.ValidationError("Must be a valid image file or URL.")


class PropertyCreateSerializer(serializers.ModelSerializer):
    request_verification = serializers.BooleanField(write_only=True, default=False)
    target_user_id = serializers.CharField(write_only=True, required=False, allow_blank=True)
    media_images = serializers.ListField(
        child=FlexibleImageOrUrlField(),
        write_only=True,
        required=False,
        default=list,
    )
    photos = serializers.ListField(
        child=FlexibleImageOrUrlField(),
        write_only=True,
        required=False,
        default=list,
    )

    class Meta:
        model = PropertyListing
        exclude = ["listing_id", "user", "assigned_agent", "verification_status", "moderation_status", "rejection_reason", "availability_hold_at", "is_active"]

    def to_internal_value(self, data):
        normalized = _normalize_property_payload(data)
        return super().to_internal_value(normalized)

    def validate(self, data):
        errors = {}
        if not data.get("listing_title"):
            errors["listingTitle"] = "This field is required."
        if not data.get("listing_type"):
            data["listing_type"] = "Sale"
        if not data.get("sale_type"):
            data["sale_type"] = "Resale"
        if not data.get("property_type"):
            errors["propertyType"] = "This field is required."
        if not data.get("city"):
            errors["city"] = "This field is required."

        # Check for invalid project reference passed by agent
        if self.initial_data and (self.initial_data.get("projectId") or self.initial_data.get("project_id") or self.initial_data.get("builder_project")) and not data.get("builder_project"):
            raw_ref = self.initial_data.get("projectId") or self.initial_data.get("project_id") or self.initial_data.get("builder_project")
            errors["projectId"] = f"Developer project '{raw_ref}' not found, or is inactive/unapproved. Only active, approved projects can be referenced."

        # Check BuilderProject authorization for Builder Agents
        bp = data.get("builder_project")
        if bp:
            request = self.context.get("request")
            user = getattr(request, "user", None)
            is_admin_user = bool(
                user
                and (
                    getattr(user, "is_admin", False)
                    or getattr(user, "is_staff", False)
                    or getattr(user, "is_superuser", False)
                    or str(getattr(user, "role", "")).upper() == "ADMIN"
                )
            )
            if user and user.is_authenticated and not is_admin_user and str(getattr(user, "role", "")).upper() in ("BUILDER_AGENT", "AGENT"):
                from Builder.models import CoBrokingProject, CoBrokingStatus
                bp_name_lower = bp.project_name.strip().lower()
                bp_rera_lower = bp.rera_number.strip().lower() if bp.rera_number else ""
                is_partner = CoBrokingProject.objects.filter(
                    initiator=user,
                    status=CoBrokingStatus.APPROVED,
                ).filter(
                    Q(project_name__iexact=bp_name_lower)
                    | (Q(rera_number__iexact=bp_rera_lower) if bp_rera_lower else Q())
                ).exists()

                if not bp.open_for_channel_partners and not is_partner:
                    errors["projectId"] = (
                        f"The developer of '{bp.project_name}' has restricted unit listings to approved channel partners only. "
                        "Please submit a Co-Broking partnership application first."
                    )

        if errors:
            raise serializers.ValidationError(errors)
        return data


class PropertyUpdateSerializer(serializers.ModelSerializer):
    media_images = serializers.ListField(
        child=FlexibleImageOrUrlField(),
        write_only=True,
        required=False,
        default=list,
    )
    photos = serializers.ListField(
        child=FlexibleImageOrUrlField(),
        write_only=True,
        required=False,
        default=list,
    )

    class Meta:
        model = PropertyListing
        exclude = [
            "listing_id", "user", "assigned_agent",
            "verification_status", "verification_fee_paid",
            "moderation_status", "rejection_reason",
            "availability_status", "sold_or_rented_at", "availability_hold_at",
            "user_subscription", "is_active",
        ]

    def to_internal_value(self, data):
        normalized = _normalize_property_payload(data, is_update=True, existing_instance=self.instance)
        return super().to_internal_value(normalized)

    def validate(self, attrs):
        instance = self.instance
        request = self.context.get("request")
        is_admin = request and request.user and (getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_superuser", False))
        initial = getattr(self, "initial_data", {}) or {}

        if instance and getattr(instance, "builder_project_id", None):
            raw_new_bp = (
                initial.get("projectId")
                or initial.get("project_id")
                or initial.get("builder_project")
                or initial.get("builderProjectId")
            )
            if raw_new_bp:
                raw_str = str(raw_new_bp).strip()
                curr_bp_pk = str(instance.builder_project_id).strip()
                curr_bp_pid = str(getattr(instance.builder_project, "project_id", "")).strip()
                if raw_str not in (curr_bp_pk, curr_bp_pid):
                    raise serializers.ValidationError({
                        "projectId": "The associated developer project cannot be changed once the unit listing is created. Please create a new listing for a different project."
                    })

        if instance and not is_admin:
            # 1. Approach B: Prevent modifying core identity fields on an approved property
            if instance.moderation_status == "approved":
                user_role_str = str(getattr(request.user, "role", "")).upper() if (request and request.user) else ""
                if user_role_str in ("BUILDER_AGENT", "AGENT"):
                    locked_identity_fields = {
                        "listing_title", "listingTitle", "title",
                        "property_type", "propertyType",
                        "listing_type", "listingType",
                        "city",
                        "locality",
                        "sub_locality", "subLocality",
                        "pincode",
                        "total_floors", "totalFloors",
                        "floor_number", "floorNumber",
                        "carpet_area", "carpetArea",
                        "super_area", "superArea",
                        "project_id", "projectId", "builder_project", "builderProjectId", "builderProject",
                    }
                    attempted_locked = [k for k in initial.keys() if k in locked_identity_fields]
                    if attempted_locked:
                        err_dict = {
                            "detail": "Approved listings cannot be modified directly. Core identity and legal fields require admin revision."
                        }
                        for k in attempted_locked:
                            err_dict[k] = f"Core property identity '{k}' cannot be changed on an approved listing. Please contact admin for revisions."
                        raise serializers.ValidationError(err_dict)
                else:
                    non_toggle_keys = [
                        k for k in initial.keys()
                        if k not in ("is_active", "isActive", "resubmit", "action")
                    ]
                    if non_toggle_keys or attrs:
                        err_dict = {
                            "detail": "Approved listings cannot be modified directly. Please contact support or admin for any changes."
                        }
                        for k in non_toggle_keys:
                            err_dict[k] = f"Property attribute '{k}' cannot be changed on an approved listing. Please contact admin for changes."
                        raise serializers.ValidationError(err_dict)

            # 2. Prevent modifying specs of a property while it is marked 'sold' or 'rented'
            if getattr(instance, "availability_status", "available") in ("sold", "rented"):
                spec_aliases = {
                    "property_price": ["property_price", "price"],
                    "listing_title": ["listing_title", "listingTitle", "title"],
                    "noof_bhk": ["noof_bhk", "bhk"],
                    "carpet_area": ["carpet_area", "carpetArea", "ownerPlotArea"],
                }
                for fld, aliases in spec_aliases.items():
                    if any(a in initial for a in aliases):
                        raise serializers.ValidationError({
                            "detail": f"This property is marked as {instance.availability_status}. You must mark it as available before modifying property specifications."
                        })

        return super().validate(attrs)


class ListingDraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = ListingDraft
        fields = ["id", "user", "step", "draft_data", "updated_at"]
        read_only_fields = ["id", "user", "updated_at"]


class PropertyModerationSerializer(serializers.Serializer):
    moderation_status = serializers.ChoiceField(
        choices=["pending", "approved", "rejected", "flagged", "needs_revision"],
        required=False,
    )
    action = serializers.CharField(required=False, allow_blank=True)
    reason = serializers.CharField(required=False, allow_blank=True)
    rejection_reason = serializers.CharField(required=False, allow_blank=True)
    admin_message = serializers.CharField(required=False, allow_blank=True)
    remark = serializers.CharField(required=False, allow_blank=True)
    remarks = serializers.CharField(required=False, allow_blank=True)
    admin_feedback = serializers.JSONField(required=False)
    field_feedback = serializers.JSONField(required=False)
    document_feedback = serializers.JSONField(required=False)
    is_active = serializers.BooleanField(required=False)
    override_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    overridePrice = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    override_plan_id = serializers.IntegerField(required=False)
    overridePlanId = serializers.IntegerField(required=False)
    override_reason = serializers.CharField(required=False, allow_blank=True)
    overrideReason = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        price = attrs.get("override_price")
        if price is None:
            price = attrs.get("overridePrice")
        if price is not None:
            if Decimal("0.00") < price < Decimal("1.00"):
                raise serializers.ValidationError(
                    {"override_price": "Override price must be either 0.00 (free waiver) or at least 1.00 INR (payment gateway minimum)."}
                )
        return attrs


class PropertyVerifySerializer(serializers.Serializer):
    verification_status = serializers.ChoiceField(choices=["verified", "unverified"])


class VerificationFeeConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = VerificationFeeConfig
        fields = ["fee_amount", "updated_at"]
        read_only_fields = ["updated_at"]


class ListingLifecycleConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = ListingLifecycleConfig
        fields = [
            "require_kyc_for_listing",
            "enforce_one_time_free_trial",
            "max_free_trial_claims_per_user",
            "renewal_reminder_days",
            "slot_expiry_alert_days",
            "default_renewal_days",
            "approval_validity_days",
            "project_quota_weight",
            "enable_dynamic_unit_renewal",
            "max_banner_slots",
            "availability_check_interval_days",
            "availability_hold_grace_days",
            "builder_agent_availability_check_interval_days",
            "builder_agent_availability_hold_grace_days",
            "builder_project_availability_check_interval_days",
            "builder_project_availability_hold_grace_days",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))
        if "maxBannerSlots" in data_dict and "max_banner_slots" not in data_dict:
            data_dict["max_banner_slots"] = data_dict["maxBannerSlots"]
        return super().to_internal_value(data_dict)

    def validate_max_banner_slots(self, value):
        if value < 1:
            raise serializers.ValidationError("max_banner_slots must be at least 1.")

        try:
            from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
            from django.utils import timezone
            today = timezone.localdate()

            # Count active running campaigns currently occupying homepage slots
            active_count = BannerCampaign.objects.filter(
                placement=BannerPlacement.HOMEPAGE_HERO,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
                end_date__gte=today,
            ).count()

            current_slots = getattr(self.instance, "max_banner_slots", 6) or 6

            # Restrict decreasing slots below the number of currently active ads
            if value < active_count:
                empty_slots = max(0, current_slots - active_count)
                if empty_slots == 0:
                    raise serializers.ValidationError(
                        f"Cannot decrease slots to {value}. All {active_count} slots are currently full with active running campaigns ({active_count}/{current_slots}). "
                        f"You cannot decrease slots when all are full. (Minimum allowed slots right now is {active_count})."
                    )
                else:
                    raise serializers.ValidationError(
                        f"Cannot decrease slots to {value}. Currently, {active_count} active ad(s) are running ({active_count}/{current_slots} occupied, {empty_slots} empty). "
                        f"You can only decrease slots based on empty slots (minimum allowed slots right now is {active_count})."
                    )
        except serializers.ValidationError:
            raise
        except Exception:
            pass

        return value

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        ret["maxBannerSlots"] = ret.get("max_banner_slots")

        try:
            from ContentManagement.models import BannerCampaign, BannerPlacement, BannerQueueStatus
            from django.utils import timezone
            today = timezone.localdate()
            active_count = BannerCampaign.objects.filter(
                placement=BannerPlacement.HOMEPAGE_HERO,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
                end_date__gte=today,
            ).count()
            max_slots = instance.max_banner_slots or 6
            empty_slots = max(0, max_slots - active_count)

            ret["occupied_banner_slots"] = active_count
            ret["occupiedBannerSlots"] = active_count
            ret["empty_banner_slots"] = empty_slots
            ret["emptyBannerSlots"] = empty_slots
            ret["min_allowed_banner_slots"] = active_count
            ret["minAllowedBannerSlots"] = active_count
            ret["can_decrease_banner_slots"] = empty_slots > 0
            ret["canDecreaseBannerSlots"] = empty_slots > 0
            ret["max_decrease_allowed"] = empty_slots
            ret["maxDecreaseAllowed"] = empty_slots
            ret["can_increase_banner_slots"] = True
            ret["canIncreaseBannerSlots"] = True
        except Exception:
            pass

        return ret


class PropertyRequestMediaSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyRequestMedia
        fields = ["id", "file", "file_type", "document_type", "original_name", "url", "uploaded_at"]

    def get_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url


class PropertyRequestSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="request_id", read_only=True)
    images = serializers.SerializerMethodField()
    documents = serializers.SerializerMethodField()
    media_files = PropertyRequestMediaSerializer(many=True, read_only=True)
    is_covered_by_subscription = serializers.BooleanField(read_only=True)
    quota_exceeded = serializers.BooleanField(read_only=True)
    requires_payment = serializers.BooleanField(read_only=True)
    payment_link = serializers.CharField(read_only=True)
    payment_link_id = serializers.CharField(read_only=True)
    user_active_ads_count = serializers.SerializerMethodField()
    plan_max_ads = serializers.SerializerMethodField()
    user_subscription_info = serializers.SerializerMethodField()
    admin_action_type = serializers.SerializerMethodField()
    banner_campaign_id = serializers.IntegerField(read_only=True)
    bannerCampaignId = serializers.IntegerField(source="banner_campaign_id", read_only=True)
    is_banner_posted = serializers.BooleanField(read_only=True)
    isBannerPosted = serializers.BooleanField(source="is_banner_posted", read_only=True)
    is_live = serializers.SerializerMethodField(read_only=True)
    isLive = serializers.SerializerMethodField(read_only=True)
    banner_campaign = serializers.SerializerMethodField()
    bannerCampaign = serializers.SerializerMethodField()
    queue_details = serializers.SerializerMethodField()
    in_queue = serializers.SerializerMethodField()
    inQueue = serializers.SerializerMethodField()
    queue_message = serializers.SerializerMethodField()
    queueMessage = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    canCancel = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    statusDisplay = serializers.SerializerMethodField()
    is_scheduled = serializers.SerializerMethodField()
    isScheduled = serializers.SerializerMethodField()
    scheduled_start_date = serializers.SerializerMethodField()
    scheduledStartDate = serializers.SerializerMethodField()
    active_edit_request = serializers.SerializerMethodField()
    activeEditRequest = serializers.SerializerMethodField()
    can_submit_edit_request = serializers.SerializerMethodField()
    canSubmitEditRequest = serializers.SerializerMethodField()
    has_used_edit_request = serializers.SerializerMethodField()
    hasUsedEditRequest = serializers.SerializerMethodField()
    plan = serializers.SerializerMethodField()
    slot_details = serializers.SerializerMethodField()

    def get_plan(self, obj):
        orig_plan = getattr(obj, "plan", None)
        orig_price = Decimal(str(orig_plan.price if orig_plan else (getattr(obj, "plan_price", None) or Decimal("0.00"))))
        if orig_plan:
            return {
                "id": orig_plan.id,
                "name": obj.plan_name or orig_plan.name,
                "price": float(orig_price),
                "duration_days": orig_plan.duration_days or 30,
                "plan_type": getattr(orig_plan, "plan_type", "POST_PLAN"),
                "role_type": getattr(orig_plan, "role_type", "ALL"),
            }
        elif getattr(obj, "plan_name", None):
            return {
                "id": getattr(obj, "plan_id", None),
                "name": obj.plan_name,
                "price": float(orig_price),
                "duration_days": 30,
            }
        return None

    def get_slot_details(self, obj):
        if not getattr(obj, "publication_date", None):
            return None
        return {
            "publication_date": str(obj.publication_date),
            "slot_status": "in_queue" if self.get_in_queue(obj) else ("scheduled" if self.get_is_scheduled(obj) else "reserved"),
            "is_scheduled": self.get_is_scheduled(obj),
            "in_queue": self.get_in_queue(obj),
        }

    def get_can_submit_edit_request(self, obj):
        try:
            from Listings.models import PropertyRequestStatus, ListingEditRequest, EditRequestStatus
            if getattr(obj, "status", "") != PropertyRequestStatus.APPROVED:
                return False
            has_finalized = obj.edit_requests.filter(
                status__in=[EditRequestStatus.APPROVED, EditRequestStatus.REJECTED]
            ).exists()
            if has_finalized:
                return False
            has_pending = obj.edit_requests.filter(
                status=EditRequestStatus.PENDING
            ).exists()
            if has_pending:
                return False
            return True
        except Exception:
            return False

    def get_canSubmitEditRequest(self, obj):
        return self.get_can_submit_edit_request(obj)

    def get_has_used_edit_request(self, obj):
        try:
            return obj.edit_requests.exists()
        except Exception:
            return False

    def get_hasUsedEditRequest(self, obj):
        return self.get_has_used_edit_request(obj)

    def get_active_edit_request(self, obj):
        try:
            from Listings.models import ListingEditRequest, EditRequestStatus
            edit_req = obj.edit_requests.filter(
                status__in=[EditRequestStatus.PENDING, EditRequestStatus.NEEDS_REVISION]
            ).first()
            if not edit_req:
                return None
            return {
                "change_id": edit_req.change_id,
                "changeId": edit_req.change_id,
                "status": edit_req.status,
                "proposed_changes": edit_req.proposed_changes,
                "proposedChanges": edit_req.proposed_changes,
                "revision_notes": edit_req.revision_notes,
                "revisionNotes": edit_req.revision_notes,
                "created_at": edit_req.created_at.isoformat(),
                "createdAt": edit_req.created_at.isoformat(),
            }
        except Exception:
            return None

    def get_activeEditRequest(self, obj):
        return self.get_active_edit_request(obj)

    def get_is_scheduled(self, obj):
        today = timezone.localdate()
        banner = getattr(obj, "banner_campaign", None)
        if banner and banner.start_date and banner.start_date > today:
            if getattr(obj, "payment_status", "") == "paid" or getattr(obj, "status", "") == "approved":
                return True
        if obj.publication_date and obj.publication_date > today and (obj.payment_status == "paid" or obj.status == "approved"):
            return True
        return False

    def get_isScheduled(self, obj):
        return self.get_is_scheduled(obj)

    def get_scheduled_start_date(self, obj):
        banner = getattr(obj, "banner_campaign", None)
        if banner and banner.start_date:
            return banner.start_date.isoformat()
        if obj.publication_date:
            return obj.publication_date.isoformat()
        return None

    def get_scheduledStartDate(self, obj):
        return self.get_scheduled_start_date(obj)

    def get_in_queue(self, obj):
        today = timezone.localdate()
        if obj.status == "expired":
            return False
        if obj.banner_campaign:
            q_status = str(obj.banner_campaign.queue_status).upper()
            if q_status == "EXPIRED" or (obj.banner_campaign.end_date and obj.banner_campaign.end_date < today):
                return False
        if obj.status == "waitlisted":
            return True
        # If the ad is already scheduled for guaranteed future dates, it is NOT in waitlist queue!
        if self.get_is_scheduled(obj):
            return False
        if obj.banner_campaign and str(obj.banner_campaign.queue_status).upper() == "QUEUED":
            return True
        return False

    def get_inQueue(self, obj):
        return self.get_in_queue(obj)

    def get_status_display(self, obj):
        today = timezone.localdate()
        if obj.status == "expired":
            return "Expired"
        if obj.banner_campaign:
            q_status = str(obj.banner_campaign.queue_status).upper()
            if q_status == "EXPIRED" or (obj.banner_campaign.end_date and obj.banner_campaign.end_date < today):
                return "Expired"
        if self.get_is_scheduled(obj):
            banner = getattr(obj, "banner_campaign", None)
            sched_d = banner.start_date if (banner and banner.start_date) else obj.publication_date
            if sched_d:
                return f"Scheduled ({sched_d.strftime('%d %b %Y')})"
            return "Scheduled"
        if self.get_in_queue(obj):
            return "In Queue"
        return obj.get_status_display()

    def get_statusDisplay(self, obj):
        return self.get_status_display(obj)

    def get_queue_message(self, obj):
        if self.get_is_scheduled(obj):
            banner = getattr(obj, "banner_campaign", None)
            sched_d = banner.start_date if (banner and banner.start_date) else obj.publication_date
            date_str = sched_d.strftime('%d %b %Y') if sched_d else "booked date"
            return f"Your ad has guaranteed dates and is scheduled to go live on {date_str}."
        if self.get_in_queue(obj):
            pos = ""
            if obj.banner_campaign:
                from ContentManagement.queue_services import calculate_banner_queue_info
                qinfo = calculate_banner_queue_info(obj.banner_campaign)
                pos_num = qinfo.get("queue_position") or qinfo.get("position")
                if pos_num:
                    pos = f" (Position #{pos_num})"
            return f"Your ad is in queue{pos}. It will go live automatically once a slot opens."
        return ""

    def get_queueMessage(self, obj):
        return self.get_queue_message(obj)

    def get_can_cancel(self, obj):
        if obj.status in ("pending", "waitlisted", "needs_revision"):
            return True
        if self.get_in_queue(obj):
            return True
        return False

    def get_canCancel(self, obj):
        return self.get_can_cancel(obj)

    def get_is_live(self, obj):
        if obj.banner_campaign:
            today = timezone.localdate()
            return bool(
                obj.banner_campaign.is_active
                and str(obj.banner_campaign.queue_status).upper() == "ACTIVE"
                and (not obj.banner_campaign.end_date or obj.banner_campaign.end_date >= today)
            )
        return False

    def get_isLive(self, obj):
        return self.get_is_live(obj)

    def get_bannerCampaign(self, obj):
        return self.get_banner_campaign(obj)

    def get_user_active_ads_count(self, obj):
        if obj.user:
            return PropertyRequest.objects.filter(user=obj.user, status__in=["approved", "pending"]).count()
        return 1

    def get_plan_max_ads(self, obj):
        if obj.plan:
            return obj.plan.max_listings or 5
        return 0

    def get_user_subscription_info(self, obj):
        user = obj.user
        if not user:
            return {
                "has_active_subscription": False,
                "plan_name": None,
                "plan_id": None,
                "quota_used": 0,
                "remaining_quota": 0,
                "max_quota": 0,
                "expires_at": None,
                "is_covered": False,
            }
        user_role = str(getattr(user, "role", "") or "").upper()
        if user_role in ("BUILDER", "BUILDER_AGENT", "AGENT"):
            from Subscriptions.services import get_builder_remaining_project_slots
            builder_slots = get_builder_remaining_project_slots(user)
            active_sub = builder_slots.get("active_subscription")
            is_paid_sub = bool(active_sub and active_sub.plan and getattr(active_sub.plan, "price", 0) > 0)
            if is_paid_sub and active_sub and getattr(active_sub, "is_valid", False):
                max_allowed = active_sub.effective_max_listings or 0
                slots_rem = builder_slots.get("slots_remaining", 0)
                raw_rem = builder_slots.get("raw_slots_remaining", 0)
                quota_used = max(0, max_allowed - raw_rem) if max_allowed != 999 else 0
                return {
                    "has_active_subscription": True,
                    "plan_name": active_sub.plan.name if active_sub.plan else "Active Plan",
                    "plan_id": active_sub.plan.pk if active_sub.plan else None,
                    "quota_used": quota_used,
                    "remaining_quota": slots_rem,
                    "raw_remaining_quota": raw_rem,
                    "max_quota": max_allowed,
                    "expires_at": active_sub.expires_at.isoformat() if active_sub.expires_at else None,
                    "is_covered": builder_slots.get("has_quota", False),
                }

        if user_role in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
            from Subscriptions.services import get_service_provider_remaining_slots
            sp_slots = get_service_provider_remaining_slots(user)
            active_sub = sp_slots.get("active_subscription")
            is_paid_sub = bool(active_sub and active_sub.plan and getattr(active_sub.plan, "price", 0) > 0)
            if is_paid_sub and active_sub and getattr(active_sub, "is_valid", False):
                max_allowed = active_sub.effective_max_listings or 0
                slots_rem = sp_slots.get("slots_remaining", 0)
                raw_rem = sp_slots.get("raw_slots_remaining", 0)
                quota_used = sp_slots.get("total_used", 0)
                return {
                    "has_active_subscription": True,
                    "plan_name": active_sub.plan.name if active_sub.plan else "Active Plan",
                    "plan_id": active_sub.plan.pk if active_sub.plan else None,
                    "quota_used": quota_used,
                    "remaining_quota": slots_rem,
                    "raw_remaining_quota": raw_rem,
                    "max_quota": max_allowed,
                    "expires_at": active_sub.expires_at.isoformat() if active_sub.expires_at else None,
                    "is_covered": sp_slots.get("has_quota", False),
                }

        from Subscriptions.services import get_or_assign_user_subscription
        from Subscriptions.models import SubscriptionStatus
        active_sub = get_or_assign_user_subscription(user)
        is_paid_sub = bool(active_sub and active_sub.plan and getattr(active_sub.plan, "price", 0) > 0)
        if is_paid_sub and active_sub and str(active_sub.status).upper() == "ACTIVE" and active_sub.is_valid:
            max_allowed = active_sub.effective_max_listings or 5
            used = PropertyRequest.objects.filter(
                user=user, status__in=["approved", "pending"]
            ).exclude(
                models.Q(banner_campaign__queue_status="EXPIRED")
                | models.Q(banner_campaign__end_date__lt=timezone.localdate())
            ).count()
            remaining = max(0, max_allowed - used) if max_allowed != 999 else 999
            return {
                "has_active_subscription": True,
                "plan_name": active_sub.plan.name if active_sub.plan else "Active Plan",
                "plan_id": active_sub.plan.pk if active_sub.plan else None,
                "quota_used": used,
                "remaining_quota": remaining,
                "max_quota": max_allowed,
                "expires_at": active_sub.expires_at.isoformat() if active_sub.expires_at else None,
                "is_covered": (max_allowed == 999 or used <= max_allowed),
            }
        return {
            "has_active_subscription": bool(is_paid_sub),
            "plan_name": active_sub.plan.name if (is_paid_sub and active_sub and active_sub.plan) else None,
            "plan_id": active_sub.plan.pk if (is_paid_sub and active_sub and active_sub.plan) else None,
            "quota_used": 0,
            "remaining_quota": 0,
            "max_quota": 0,
            "expires_at": active_sub.expires_at.isoformat() if (is_paid_sub and active_sub and active_sub.expires_at) else None,
            "is_covered": False,
        }

    def get_admin_action_type(self, obj):
        if getattr(obj, "is_banner_posted", False) or getattr(obj, "banner_campaign_id", None):
            return "BANNER_ALREADY_POSTED"
        sub_info = self.get_user_subscription_info(obj)
        if sub_info.get("is_covered") or getattr(obj, "is_covered_by_subscription", False):
            return "POST_BANNER_DIRECTLY"
        if getattr(obj, "payment_status", "") in ("paid", "not_required"):
            return "POST_BANNER"
        return "SEND_PAYMENT_LINK"

    def get_banner_campaign(self, obj):
        banner = getattr(obj, "banner_campaign", None)
        if not banner:
            return None
        request = self.context.get("request")
        banner_img_url = ""
        if banner.banner_image:
            banner_img_url = request.build_absolute_uri(banner.banner_image.url) if request else banner.banner_image.url

        from ContentManagement.queue_services import calculate_banner_queue_info, resolve_banner_plan_duration
        queue_info = calculate_banner_queue_info(banner)
        resolved_duration = resolve_banner_plan_duration(banner)
        today = timezone.localdate()
        is_live = bool(
            banner.is_active
            and str(banner.queue_status).upper() == "ACTIVE"
            and (not banner.end_date or banner.end_date >= today)
        )

        views = int(getattr(banner, "impressions_count", 0) or 0)
        clicks = int(getattr(banner, "clicks_count", 0) or 0)
        ctr = round((clicks / views * 100), 2) if views > 0 else 0.0
        ctr_str = f"{ctr:.2f}%"

        try:
            from Enquiry.models import Enquiry
            enq_count = Enquiry.objects.filter(listing_id=f"AD-{banner.id}", is_deleted=False).count()
        except Exception:
            enq_count = 0

        return {
            "id": banner.id,
            "title": banner.title,
            "placement": banner.placement,
            "placement_display": banner.get_placement_display(),
            "placementDisplay": banner.get_placement_display(),
            "banner_image_url": banner_img_url,
            "bannerImageUrl": banner_img_url,
            "target_url": banner.target_url,
            "targetUrl": banner.target_url,
            "cta_text": banner.cta_text,
            "ctaText": banner.cta_text,
            "ad_text": banner.ad_text,
            "adText": banner.ad_text,
            "target_city": banner.target_city,
            "targetCity": banner.target_city,
            "target_locality": banner.target_locality,
            "targetLocality": banner.target_locality,
            "banner_plan": getattr(banner, "banner_plan", "BASIC"),
            "bannerPlan": getattr(banner, "banner_plan", "BASIC"),
            "plan_price": float(getattr(banner, "plan_price", 0.00)),
            "planPrice": float(getattr(banner, "plan_price", 0.00)),
            "duration_days": resolved_duration,
            "durationDays": resolved_duration,
            "queue_status": getattr(banner, "queue_status", "QUEUED"),
            "queueStatus": getattr(banner, "queue_status", "QUEUED"),
            "queue_details": queue_info,
            "queueDetails": queue_info,
            "start_date": str(banner.start_date) if banner.start_date else None,
            "startDate": str(banner.start_date) if banner.start_date else None,
            "end_date": str(banner.end_date) if banner.end_date else None,
            "endDate": str(banner.end_date) if banner.end_date else None,
            "is_active": banner.is_active,
            "isActive": banner.is_active,
            "is_on": banner.is_active,
            "isOn": banner.is_active,
            "is_live": is_live,
            "isLive": is_live,
            "is_banner_posted": True,
            "isBannerPosted": True,
            "banner_campaign_id": banner.id,
            "bannerCampaignId": banner.id,
            "impressions_count": views,
            "impressionsCount": views,
            "impressions": views,
            "views_count": views,
            "viewsCount": views,
            "views": views,
            "clicks_count": clicks,
            "clicksCount": clicks,
            "clicks": clicks,
            "ctr": ctr,
            "ctr_percent": ctr_str,
            "ctrPercent": ctr_str,
            "enquiries_count": enq_count,
            "enquiriesCount": enq_count,
        }

    def get_queue_details(self, obj):
        if obj.banner_campaign:
            from ContentManagement.queue_services import calculate_banner_queue_info
            return calculate_banner_queue_info(obj.banner_campaign)
        return None

    publicationDate = serializers.DateField(source="publication_date", read_only=True)
    lockedForEdit = serializers.BooleanField(source="locked_for_edit", read_only=True)
    rejectionReason = serializers.CharField(source="rejection_reason", read_only=True)
    revisionNotes = serializers.CharField(source="revision_notes", read_only=True)
    waitlistNotes = serializers.CharField(source="waitlist_notes", read_only=True)
    approvedAt = serializers.DateTimeField(source="approved_at", read_only=True)
    approvalExpiresAt = serializers.DateTimeField(source="approval_expires_at", read_only=True)
    isApprovalExpired = serializers.BooleanField(source="is_approval_expired", read_only=True)
    refundAmount = serializers.DecimalField(source="refund_amount", max_digits=12, decimal_places=2, read_only=True)
    refundStatus = serializers.CharField(source="refund_status", read_only=True)
    cancellationReason = serializers.CharField(source="cancellation_reason", read_only=True)
    builder_project = serializers.SerializerMethodField()
    builderProject = serializers.SerializerMethodField()
    property_listing = serializers.SerializerMethodField()
    propertyListing = serializers.SerializerMethodField()
    service_listing = serializers.SerializerMethodField()
    serviceListing = serializers.SerializerMethodField()

    def get_builder_project(self, obj):
        proj = getattr(obj, "builder_project", None)
        if not proj:
            return None
        return {
            "id": proj.id,
            "project_id": proj.project_id,
            "projectId": proj.project_id,
            "project_name": proj.project_name,
            "projectName": proj.project_name,
            "developer_name": getattr(proj, "developer_name", ""),
            "slug": proj.slug,
            "city": proj.city,
            "locality": proj.locality,
        }

    def get_builderProject(self, obj):
        return self.get_builder_project(obj)

    def get_property_listing(self, obj):
        listing = getattr(obj, "property_listing", None)
        if not listing:
            return None
        return {
            "id": listing.id,
            "listing_id": listing.listing_id,
            "listingId": listing.listing_id,
            "title": listing.listing_title,
            "property_type": getattr(listing, "property_type", ""),
            "propertyType": getattr(listing, "property_type", ""),
            "listing_type": getattr(listing, "listing_type", ""),
            "city": listing.city,
            "locality": listing.locality or getattr(listing, "full_address", ""),
            "price": float(getattr(listing, "property_price", 0.0) or 0.0),
        }

    def get_propertyListing(self, obj):
        return self.get_property_listing(obj)

    def get_service_listing(self, obj):
        listing = getattr(obj, "service_listing", None)
        if not listing:
            return None
        return {
            "id": listing.id,
            "listing_id": listing.listing_id,
            "listingId": listing.listing_id,
            "title": listing.title,
            "provider_type": listing.provider_type,
            "providerType": listing.provider_type,
            "business_name": listing.business_name,
            "businessName": listing.business_name,
            "city": listing.city,
            "locality": listing.address or listing.city,
            "price_starting": float(listing.price_starting) if listing.price_starting else 0.0,
        }

    def get_serviceListing(self, obj):
        return self.get_service_listing(obj)

    def validate_publication_date(self, value):
        if value:
            today = timezone.localdate()
            if value < today:
                raise serializers.ValidationError("Publication start date cannot be in the past.")
            try:
                from ContentManagement.queue_services import validate_continuous_slot_availability
                city = getattr(self.instance, "city", "") or ""
                locality = getattr(self.instance, "locality", "") or ""
                plan_obj = getattr(self.instance, "plan", None)
                duration = plan_obj.duration_days if (plan_obj and plan_obj.duration_days) else 30
                req_id = getattr(self.instance, "request_id", None)
                val = validate_continuous_slot_availability(
                    start_date=value,
                    duration_days=duration,
                    city=city,
                    locality=locality,
                    exclude_request_id=req_id,
                )
                if not val.get("is_available"):
                    err_msg = val.get("message") or f"Publication date {value.strftime('%d %b %Y')} is not available."
                    raise serializers.ValidationError(err_msg)
            except serializers.ValidationError:
                raise
            except Exception:
                pass
        return value

    class Meta:
        model = PropertyRequest
        fields = [
            "id",
            "request_id",
            "title",
            "submitted_at",
            "post_type",
            "description",
            "publication_date",
            "publicationDate",
            "slot_details",
            "city",
            "locality",
            "builder_project",
            "builderProject",
            "property_listing",
            "propertyListing",
            "service_listing",
            "serviceListing",
            "agree_to_terms",
            "images",
            "documents",
            "media_files",
            "status",
            "payment_status",
            "amount_requested",
            "amount_paid",
            "refund_amount",
            "refundAmount",
            "refund_status",
            "refundStatus",
            "cancellation_reason",
            "cancellationReason",
            "is_covered_by_subscription",
            "quota_exceeded",
            "requires_payment",
            "payment_link",
            "payment_link_id",
            "user_active_ads_count",
            "plan_max_ads",
            "admin_note",
            "rejection_reason",
            "rejectionReason",
            "revision_notes",
            "revisionNotes",
            "waitlist_notes",
            "waitlistNotes",
            "approved_at",
            "approvedAt",
            "approval_expires_at",
            "approvalExpiresAt",
            "is_approval_expired",
            "isApprovalExpired",
            "locked_for_edit",
            "lockedForEdit",
            "messages_history",
            "payment_requests_history",
            "submitter_name",
            "submitter_email",
            "submitter_phone",
            "user",
            "plan",
            "plan_id",
            "plan_name",
            "plan_price",
            "user_subscription_info",
            "admin_action_type",
            "banner_campaign_id",
            "bannerCampaignId",
            "is_banner_posted",
            "isBannerPosted",
            "is_live",
            "isLive",
            "banner_campaign",
            "bannerCampaign",
            "queue_details",
            "in_queue",
            "inQueue",
            "queue_message",
            "queueMessage",
            "can_cancel",
            "canCancel",
            "status_display",
            "statusDisplay",
            "is_scheduled",
            "isScheduled",
            "scheduled_start_date",
            "scheduledStartDate",
            "active_edit_request",
            "activeEditRequest",
            "can_submit_edit_request",
            "canSubmitEditRequest",
            "has_used_edit_request",
            "hasUsedEditRequest",
            "is_plan_overridden",
            "override_plan",
            "override_plan_name",
            "override_price",
            "override_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "request_id", "created_at", "updated_at"]

    def get_images(self, obj):
        request = self.context.get("request")
        results = []
        if isinstance(obj.images_urls, list):
            results.extend(obj.images_urls)
        for m in obj.media_files.filter(file_type="image"):
            if m.file:
                url = request.build_absolute_uri(m.file.url) if request else m.file.url
                results.append(url)
        return results

    def get_documents(self, obj):
        request = self.context.get("request")
        results = []
        if isinstance(obj.documents_urls, list):
            results.extend(obj.documents_urls)
        for m in obj.media_files.filter(file_type="document"):
            if m.file:
                url = request.build_absolute_uri(m.file.url) if request else m.file.url
                results.append(url)
        return results

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        banner = getattr(instance, "banner_campaign", None)
        views = int(getattr(banner, "impressions_count", 0) or 0) if banner else 0
        clicks = int(getattr(banner, "clicks_count", 0) or 0) if banner else 0
        ctr = round((clicks / views * 100), 2) if views > 0 else 0.0
        ctr_str = f"{ctr:.2f}%"

        try:
            from Enquiry.models import Enquiry
            enq_count = Enquiry.objects.filter(listing_id=f"AD-{banner.id}", is_deleted=False).count() if banner else 0
        except Exception:
            enq_count = 0

        # View and click counts directly on the property request (for both user and admin views)
        ret["views_count"] = views
        ret["viewsCount"] = views
        ret["views"] = views
        ret["impressions_count"] = views
        ret["impressionsCount"] = views
        ret["impressions"] = views
        ret["clicks_count"] = clicks
        ret["clicksCount"] = clicks
        ret["clicks"] = clicks
        ret["ctr"] = ctr
        ret["ctr_percent"] = ctr_str
        ret["ctrPercent"] = ctr_str
        ret["enquiries_count"] = enq_count
        ret["enquiriesCount"] = enq_count

        has_override = bool(instance.is_plan_overridden and (instance.override_plan or instance.override_price is not None))
        orig_plan = instance.plan
        orig_price = Decimal(str(orig_plan.price if orig_plan else (instance.plan_price or Decimal("0.00"))))
        payable_plan_obj = instance.override_plan if (has_override and instance.override_plan) else orig_plan
        payable_price = orig_price
        if has_override:
            if instance.override_price is not None:
                payable_price = Decimal(str(instance.override_price))
            elif instance.override_plan:
                payable_price = Decimal(str(instance.override_plan.price))

        disc_amount = round(float(max(Decimal("0.00"), orig_price - payable_price)), 2) if has_override else 0.0
        disc_pct = round(float(((orig_price - payable_price) / orig_price) * 100), 1) if (has_override and orig_price > Decimal("0.00") and orig_price > payable_price) else 0.0

        ret["has_override"] = has_override
        ret["hasOverride"] = has_override
        ret["is_plan_overridden"] = has_override
        ret["isPlanOverridden"] = has_override
        ret["override_plan_id"] = instance.override_plan_id
        ret["overridePlanId"] = instance.override_plan_id
        ret["override_plan_name"] = instance.override_plan_name or (instance.override_plan.name if instance.override_plan else "")
        ret["overridePlanName"] = ret["override_plan_name"]
        from Subscriptions.models import calculate_gst_breakdown
        pay_gst_pct = (
            instance.override_gst_percentage
            if (has_override and instance.override_gst_percentage is not None)
            else (getattr(payable_plan_obj, "gst_percentage", Decimal("0.00")) if payable_plan_obj else Decimal("0.00"))
        )
        pay_base, pay_gst_pct_q, pay_gst_amt, pay_total = calculate_gst_breakdown(payable_price, pay_gst_pct)

        ret["override_price"] = float(instance.override_price) if instance.override_price is not None else None
        ret["overridePrice"] = ret["override_price"]
        ret["override_gst_percentage"] = float(instance.override_gst_percentage) if getattr(instance, "override_gst_percentage", None) is not None else None
        ret["overrideGstPercentage"] = ret["override_gst_percentage"]
        ret["override_reason"] = instance.override_reason or ""
        ret["overrideReason"] = ret["override_reason"]
        ret["payable_price"] = float(pay_base)
        ret["payablePrice"] = float(pay_base)
        ret["gst_percentage"] = float(pay_gst_pct_q)
        ret["gstPercentage"] = float(pay_gst_pct_q)
        ret["gst_amount"] = float(pay_gst_amt)
        ret["gstAmount"] = float(pay_gst_amt)
        ret["total_price"] = float(pay_total)
        ret["totalPrice"] = float(pay_total)
        ret["discount_amount"] = disc_amount
        ret["discountAmount"] = disc_amount
        ret["discount_percentage"] = disc_pct
        ret["discountPercentage"] = disc_pct
        p_dict = self.get_plan(instance)
        ret["plan"] = p_dict
        ret["selected_plan"] = p_dict
        ret["selectedPlan"] = p_dict
        ret["plan_id"] = instance.plan_id
        ret["plan_name"] = instance.plan_name or (orig_plan.name if orig_plan else "")
        ret["plan_price"] = float(orig_price)
        ret["slot_details"] = self.get_slot_details(instance)
        ret["publication_date"] = str(instance.publication_date) if instance.publication_date else None

        action_sec = None
        if instance.status == "approved" and instance.requires_payment and instance.payment_status != "paid":
            action_sec = {
                "type": "MAKE_PAYMENT",
                "label": "Make Payment to Go Live",
                "can_change_plan": False,
                "can_activate_plan": True,
                "amount_due": float(payable_price),
                "has_override": has_override,
                "is_override": has_override,
                "discount_amount": disc_amount,
                "discount_percentage": disc_pct,
                "selected_plan": ret.get("selected_plan"),
                "payment_url": f"/api/listings/property-requests/{instance.request_id}/payment-page/",
            }
        elif instance.status == "approved" and not instance.requires_payment:
            action_sec = {
                "type": "CONFIRMED",
                "label": "Confirmed & Scheduled",
                "can_change_plan": False,
                "can_activate_plan": False,
                "amount_due": 0.0,
                "is_covered": bool(instance.is_covered_by_subscription or instance.payment_status in ("paid", "not_required")),
            }
        ret["action_section"] = action_sec
        ret["actionSection"] = action_sec

        # Remove irrelevant null entity references so each role's response only contains its relevant linked entity
        if not instance.builder_project:
            ret.pop("builder_project", None)
            ret.pop("builderProject", None)
        if not instance.property_listing:
            ret.pop("property_listing", None)
            ret.pop("propertyListing", None)
        if not instance.service_listing:
            ret.pop("service_listing", None)
            ret.pop("serviceListing", None)

        return ret


class PropertyRequestCreateSerializer(serializers.ModelSerializer):
    title = serializers.CharField(required=False, allow_blank=True, default="")
    postType = serializers.CharField(source="post_type", required=False, write_only=True)
    name = serializers.CharField(source="submitter_name", required=False, allow_blank=True, write_only=True)
    email = serializers.EmailField(source="submitter_email", required=False, allow_blank=True, write_only=True)
    phone = serializers.CharField(source="submitter_phone", required=False, allow_blank=True, write_only=True)
    agreeToTerms = serializers.BooleanField(source="agree_to_terms", required=False, default=True, write_only=True)
    publicationDate = serializers.DateField(source="publication_date", required=False, allow_null=True, write_only=True)
    publication_date = serializers.DateField(required=False, allow_null=True)
    city = serializers.CharField(required=False, allow_blank=True, default="")
    locality = serializers.CharField(required=False, allow_blank=True, default="")
    userId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    projectId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    project_id = serializers.CharField(required=False, allow_blank=True, write_only=True)
    listingId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    listing_id = serializers.CharField(required=False, allow_blank=True, write_only=True)
    serviceListingId = serializers.CharField(required=False, allow_blank=True, write_only=True)
    service_listing_id = serializers.CharField(required=False, allow_blank=True, write_only=True)
    planId = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    plan_id = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    selectedPlanId = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    selected_plan_id = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    planName = serializers.CharField(required=False, allow_blank=True, write_only=True)
    plan_name = serializers.CharField(required=False, allow_blank=True)
    planPrice = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, write_only=True)
    plan_price = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)

    POST_TYPE_MAP = {
        "new_project": "New Project",
        "new_projects": "New Projects",
        "bank_offer": "Bank Offers",
        "bank_offers": "Bank Offers",
        "loan": "Loan Services",
        "loan_services": "Loan Services",
        "other": "Others",
        "others": "Others",
    }

    class Meta:
        model = PropertyRequest
        fields = [
            "title",
            "post_type",
            "postType",
            "description",
            "publication_date",
            "publicationDate",
            "city",
            "locality",
            "projectId",
            "project_id",
            "builder_project",
            "listingId",
            "listing_id",
            "property_listing",
            "serviceListingId",
            "service_listing_id",
            "service_listing",
            "agree_to_terms",
            "agreeToTerms",
            "submitter_name",
            "name",
            "submitter_email",
            "email",
            "submitter_phone",
            "phone",
            "userId",
            "planId",
            "plan_id",
            "selectedPlanId",
            "selected_plan_id",
            "planName",
            "plan_name",
            "planPrice",
            "plan_price",
            "images_urls",
            "documents_urls",
        ]

    def to_internal_value(self, data):
        data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))
        raw_pt = data_dict.get("postType") or data_dict.get("post_type") or ""
        if raw_pt:
            normalized_pt = self.POST_TYPE_MAP.get(str(raw_pt).strip().lower(), str(raw_pt).strip())
            data_dict["post_type"] = normalized_pt
            data_dict["postType"] = normalized_pt

        # agreeToTerms
        if "agreeToTerms" in data_dict and "agree_to_terms" not in data_dict:
            raw_agree = data_dict["agreeToTerms"]
            if isinstance(raw_agree, str):
                data_dict["agree_to_terms"] = raw_agree.lower() in ("true", "1", "yes")
            else:
                data_dict["agree_to_terms"] = bool(raw_agree)

        # publicationDate normalization
        if "publicationDate" in data_dict and "publication_date" not in data_dict:
            data_dict["publication_date"] = data_dict["publicationDate"]

        # selected_plan_id / selectedPlanId normalization
        if "selectedPlanId" in data_dict and "plan_id" not in data_dict:
            data_dict["plan_id"] = data_dict["selectedPlanId"]
        if "selected_plan_id" in data_dict and "plan_id" not in data_dict:
            data_dict["plan_id"] = data_dict["selected_plan_id"]

        # Universal plan normalization across all variants (int, dict, snake_case, camelCase)
        raw_plan = (
            data_dict.get("plan")
            or data_dict.get("plan_id")
            or data_dict.get("planId")
            or data_dict.get("selected_plan")
            or data_dict.get("selectedPlan")
            or data_dict.get("selected_plan_id")
            or data_dict.get("selectedPlanId")
            or data_dict.get("ad_plan_id")
            or data_dict.get("adPlanId")
        )
        if raw_plan is not None:
            if isinstance(raw_plan, dict):
                p_id = raw_plan.get("id") or raw_plan.get("plan_id")
                if p_id:
                    data_dict["plan_id"] = p_id
                if raw_plan.get("name") and not data_dict.get("plan_name"):
                    data_dict["plan_name"] = raw_plan["name"]
                if raw_plan.get("price") is not None and not data_dict.get("plan_price"):
                    data_dict["plan_price"] = raw_plan["price"]
            elif str(raw_plan).isdigit():
                data_dict["plan_id"] = int(raw_plan)

        if "plan" in data_dict and isinstance(data_dict["plan"], dict):
            data_dict.pop("plan", None)

        return super().to_internal_value(data_dict)

    def validate_publication_date(self, value):
        if value:
            today = timezone.localdate()
            if value < today:
                raise serializers.ValidationError("Publication start date cannot be in the past.")
            try:
                from ContentManagement.queue_services import validate_continuous_slot_availability
                city = self.initial_data.get("city") or ""
                locality = self.initial_data.get("locality") or ""

                duration = None
                raw_plan = (
                    self.initial_data.get("plan")
                    or self.initial_data.get("plan_id")
                    or self.initial_data.get("planId")
                    or self.initial_data.get("selected_plan")
                    or self.initial_data.get("selectedPlan")
                    or self.initial_data.get("selected_plan_id")
                    or self.initial_data.get("selectedPlanId")
                )
                plan_id = raw_plan.get("id") if isinstance(raw_plan, dict) else (int(raw_plan) if str(raw_plan).isdigit() else None)
                if plan_id:
                    from Subscriptions.models import SubscriptionPlan
                    plan_obj = SubscriptionPlan.objects.filter(pk=plan_id).first()
                    if plan_obj and plan_obj.duration_days:
                        duration = plan_obj.duration_days
                elif self.initial_data.get("duration_days") or self.initial_data.get("durationDays"):
                    try:
                        duration = max(1, int(self.initial_data.get("duration_days") or self.initial_data.get("durationDays")))
                    except (ValueError, TypeError):
                        pass

                val = validate_continuous_slot_availability(
                    start_date=value,
                    duration_days=duration or 30,
                    city=city,
                    locality=locality,
                )
                if not val.get("is_available"):
                    err_msg = val.get("message") or f"Publication date {value.strftime('%d %b %Y')} is not available for an uninterrupted {duration or 30}-day campaign."
                    if val.get("formatted_next_available_start_date"):
                        err_msg += f" Next available starting date is {val.get('formatted_next_available_start_date')}."
                    raise serializers.ValidationError(err_msg)
            except serializers.ValidationError:
                raise
            except Exception:
                pass
        return value

    def create(self, validated_data):
        user_id = validated_data.pop("userId", None) or self.initial_data.get("userId") or self.initial_data.get("user")
        if user_id:
            from LoginAccess.models import Admin
            admin_user = (
                Admin.objects.filter(models.Q(user_id=user_id) | models.Q(id=user_id)).first()
                if str(user_id).isdigit()
                else Admin.objects.filter(user_id=user_id).first()
            )
            if admin_user:
                validated_data["user"] = admin_user
                if not validated_data.get("submitter_name"):
                    validated_data["submitter_name"] = admin_user.name
                if not validated_data.get("submitter_email"):
                    validated_data["submitter_email"] = admin_user.email
                if not validated_data.get("submitter_phone"):
                    validated_data["submitter_phone"] = admin_user.mobile_number

        raw_plan = (
            validated_data.pop("plan_id", None)
            or validated_data.pop("selected_plan_id", None)
            or validated_data.pop("planId", None)
            or validated_data.pop("selectedPlanId", None)
            or self.initial_data.get("plan_id")
            or self.initial_data.get("plan")
            or self.initial_data.get("selected_plan")
            or self.initial_data.get("selected_plan_id")
            or self.initial_data.get("planId")
            or self.initial_data.get("selectedPlan")
            or self.initial_data.get("selectedPlanId")
            or self.initial_data.get("ad_plan_id")
            or self.initial_data.get("adPlanId")
        )
        plan_id = None
        if isinstance(raw_plan, dict):
            plan_id = raw_plan.get("id") or raw_plan.get("plan_id")
        elif raw_plan:
            try:
                plan_id = int(raw_plan)
            except (ValueError, TypeError):
                plan_id = None
        validated_data.pop("selected_plan_id", None)
        validated_data.pop("selectedPlanId", None)

        # Fallback planName / planPrice if passed without ID
        p_name = validated_data.pop("planName", None) or self.initial_data.get("planName")
        if p_name and not validated_data.get("plan_name"):
            validated_data["plan_name"] = p_name

        p_price = validated_data.pop("planPrice", None) or self.initial_data.get("planPrice")
        if p_price and not validated_data.get("plan_price"):
            validated_data["plan_price"] = p_price

        # Resolve target user from request or submitter details
        target_user = validated_data.get("user")
        if not target_user:
            request = self.context.get("request")
            if request and getattr(request, "user", None) and request.user.is_authenticated:
                target_user = request.user
                validated_data["user"] = target_user
                if not validated_data.get("submitter_name"):
                    validated_data["submitter_name"] = getattr(target_user, "name", "") or ""
                if not validated_data.get("submitter_email"):
                    validated_data["submitter_email"] = getattr(target_user, "email", "") or ""
                if not validated_data.get("submitter_phone"):
                    validated_data["submitter_phone"] = getattr(target_user, "mobile_number", "") or ""

        if not target_user and (validated_data.get("submitter_email") or validated_data.get("submitter_phone")):
            from LoginAccess.models import Admin
            q_filter = models.Q()
            if validated_data.get("submitter_email"):
                q_filter |= models.Q(email=validated_data.get("submitter_email"))
            if validated_data.get("submitter_phone"):
                q_filter |= models.Q(mobile_number=validated_data.get("submitter_phone"))
            found_user = Admin.objects.filter(q_filter).first()
            if found_user:
                target_user = found_user
                validated_data["user"] = target_user

        if plan_id:
            from Subscriptions.models import SubscriptionPlan
            sub_plan = SubscriptionPlan.objects.filter(pk=plan_id).first()
            if not sub_plan:
                raise serializers.ValidationError({"plan_id": "Selected subscription plan not found."})
            if not sub_plan.is_active:
                raise serializers.ValidationError({"plan_id": "The selected subscription plan is inactive or archived."})
            if getattr(sub_plan, "plan_type", None) and str(sub_plan.plan_type).upper() not in ("POST_PLAN", "POST"):
                raise serializers.ValidationError({"plan_id": "Only post plans (POST_PLAN) can be selected for advertisement requests."})
            if sub_plan.target_user and sub_plan.target_user != target_user:
                raise serializers.ValidationError({"plan_id": "This personalized plan is not available for your account."})
            if not sub_plan.is_offer_valid:
                raise serializers.ValidationError({"plan_id": "This personalized plan has expired or reached its maximum redemptions."})

            if target_user:
                u_role = str(getattr(target_user, "role", "") or "").upper()
                role_plan = str(getattr(sub_plan, "role_type", "") or "").upper()
                valid_roles = {"ALL"}
                if u_role in ("BUILDER", "BUILDER_AGENT", "AGENT"):
                    valid_roles.update({"BUILDER", "BUILDER_AGENT", "AGENT"})
                elif u_role in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
                    valid_roles.update({"SERVICE_PROVIDER", "SERVICE PROVIDER"})
                else:
                    valid_roles.update({"OWNER"})
                if role_plan and role_plan not in valid_roles:
                    raise serializers.ValidationError({"plan_id": f"The selected plan '{sub_plan.name}' is designated for {sub_plan.role_type} users, not {u_role}."})

            validated_data["plan"] = sub_plan
            if not validated_data.get("plan_name"):
                validated_data["plan_name"] = sub_plan.name
            if not validated_data.get("plan_price"):
                validated_data["plan_price"] = sub_plan.price
            validated_data["amount_requested"] = sub_plan.price

        # Resolve builder project if passed
        project_ref = (
            validated_data.pop("projectId", None)
            or validated_data.pop("project_id", None)
            or self.initial_data.get("projectId")
            or self.initial_data.get("project_id")
            or self.initial_data.get("builder_project")
        )
        if project_ref:
            from Builder.models import BuilderProject
            proj_obj = None
            if str(project_ref).isdigit():
                proj_obj = BuilderProject.objects.filter(pk=int(project_ref)).first()
            if not proj_obj:
                proj_obj = BuilderProject.objects.filter(
                    models.Q(project_id__iexact=str(project_ref)) | models.Q(slug__iexact=str(project_ref))
                ).first()
            if proj_obj:
                is_admin = bool(
                    getattr(target_user, "is_admin", False)
                    or getattr(target_user, "is_staff", False)
                    or getattr(target_user, "is_superuser", False)
                    or str(getattr(target_user, "role", "")).upper() == "ADMIN"
                )
                is_builder_owner = bool(target_user and proj_obj.builder == target_user)
                is_authorized_cobroker = False
                if target_user and not is_builder_owner:
                    from Builder.models import CoBrokingProject, CoBrokingStatus
                    cobrok_filter = models.Q(project_name__iexact=proj_obj.project_name)
                    if proj_obj.rera_number:
                        cobrok_filter |= models.Q(rera_number__iexact=proj_obj.rera_number)
                    is_authorized_cobroker = CoBrokingProject.objects.filter(
                        initiator=target_user,
                        status=CoBrokingStatus.APPROVED,
                    ).filter(cobrok_filter).exists()

                if target_user and not is_builder_owner and not is_authorized_cobroker and not is_admin:
                    raise serializers.ValidationError({
                        "projectId": f"Permission denied. You cannot link project '{proj_obj.project_name}' because you are neither its registered builder nor an approved co-broking partner."
                    })
                if target_user and not is_admin:
                    if getattr(proj_obj, "moderation_status", "") != "approved" or not getattr(proj_obj, "is_active", True):
                        raise serializers.ValidationError({
                            "projectId": f"Cannot advertise project '{proj_obj.project_name}' because it is not approved and active (current status: '{proj_obj.moderation_status}'). Only approved and active projects can be advertised."
                        })
                validated_data["builder_project"] = proj_obj
                if not validated_data.get("title"):
                    validated_data["title"] = proj_obj.project_name
                if not validated_data.get("city") and proj_obj.city:
                    validated_data["city"] = proj_obj.city
                if not validated_data.get("locality") and proj_obj.locality:
                    validated_data["locality"] = proj_obj.locality
                if not validated_data.get("post_type"):
                    validated_data["post_type"] = "New Project"
            elif target_user:
                from Builder.models import CoBrokingProject, CoBrokingStatus
                cobrok_q = models.Q(project_name__iexact=str(project_ref))
                if str(project_ref).isdigit():
                    cobrok_q |= models.Q(pk=int(project_ref))
                cobrok_match = CoBrokingProject.objects.filter(
                    cobrok_q,
                    initiator=target_user,
                    status=CoBrokingStatus.APPROVED,
                ).first()
                if cobrok_match:
                    proj_match = BuilderProject.objects.filter(
                        models.Q(project_name__iexact=cobrok_match.project_name)
                        | (models.Q(rera_number__iexact=cobrok_match.rera_number) & ~models.Q(rera_number=""))
                    ).first()
                    if proj_match:
                        validated_data["builder_project"] = proj_match
                    if not validated_data.get("title"):
                        validated_data["title"] = cobrok_match.project_name
                    if not validated_data.get("city") and cobrok_match.city:
                        validated_data["city"] = cobrok_match.city
                    if not validated_data.get("locality") and cobrok_match.project_location:
                        validated_data["locality"] = cobrok_match.project_location
                    if not validated_data.get("post_type"):
                        validated_data["post_type"] = "New Project"

        # Resolve property listing if passed
        listing_ref = (
            validated_data.pop("listingId", None)
            or validated_data.pop("listing_id", None)
            or validated_data.pop("property_id", None)
            or self.initial_data.get("listingId")
            or self.initial_data.get("listing_id")
            or self.initial_data.get("property_id")
            or self.initial_data.get("property_listing")
        )
        if listing_ref:
            from Listings.models import PropertyListing
            listing_obj = None
            if str(listing_ref).isdigit():
                listing_obj = PropertyListing.objects.filter(pk=int(listing_ref)).first()
            if not listing_obj:
                listing_obj = PropertyListing.objects.filter(listing_id__iexact=str(listing_ref)).first()
            if listing_obj:
                is_admin = bool(
                    getattr(target_user, "is_admin", False)
                    or getattr(target_user, "is_staff", False)
                    or getattr(target_user, "is_superuser", False)
                    or str(getattr(target_user, "role", "")).upper() == "ADMIN"
                )
                is_creator = False
                if target_user:
                    user_id_val = str(getattr(target_user, "user_id", "") or target_user.pk)
                    listing_user_val = str(getattr(listing_obj, "user", "") or "")
                    is_creator = (listing_user_val == user_id_val) or (getattr(listing_obj, "user", None) == target_user)
                if target_user and not is_creator and not is_admin:
                    raise serializers.ValidationError({
                        "listingId": f"Permission denied. You cannot link property listing '{listing_obj.listing_title}' because you are not its creator."
                    })
                validated_data["property_listing"] = listing_obj
                if not validated_data.get("title"):
                    validated_data["title"] = listing_obj.listing_title
                if not validated_data.get("city") and listing_obj.city:
                    validated_data["city"] = listing_obj.city
                if not validated_data.get("locality") and (listing_obj.locality or getattr(listing_obj, "full_address", "")):
                    validated_data["locality"] = listing_obj.locality or getattr(listing_obj, "full_address", "")
                if not validated_data.get("post_type"):
                    validated_data["post_type"] = "Property Promo"

        # Resolve service listing if passed
        service_ref = (
            validated_data.pop("serviceListingId", None)
            or validated_data.pop("service_listing_id", None)
            or self.initial_data.get("serviceListingId")
            or self.initial_data.get("service_listing_id")
            or self.initial_data.get("serviceListing")
            or self.initial_data.get("service_listing")
        )
        if service_ref:
            from ServiceProvider.models import ProviderServiceListing
            service_obj = None
            if str(service_ref).isdigit():
                service_obj = ProviderServiceListing.objects.filter(pk=int(service_ref)).first()
            if not service_obj:
                service_obj = ProviderServiceListing.objects.filter(listing_id__iexact=str(service_ref)).first()
            if service_obj:
                is_admin = bool(
                    getattr(target_user, "is_admin", False)
                    or getattr(target_user, "is_staff", False)
                    or getattr(target_user, "is_superuser", False)
                    or str(getattr(target_user, "role", "")).upper() == "ADMIN"
                )
                is_owner = False
                if target_user:
                    user_id_val = str(getattr(target_user, "user_id", "") or target_user.pk)
                    listing_user_val = str(getattr(service_obj, "user_id", "") or getattr(service_obj, "user", "") or "")
                    provider_user = getattr(service_obj.provider, "user", None) if getattr(service_obj, "provider", None) else None
                    is_owner = (
                        (listing_user_val == user_id_val)
                        or (service_obj.user == target_user)
                        or (provider_user and (provider_user == target_user or str(getattr(provider_user, "user_id", "") or provider_user.pk) == user_id_val))
                    )
                if target_user and not is_owner and not is_admin:
                    raise serializers.ValidationError({
                        "serviceListingId": f"Permission denied. You cannot link service listing '{service_obj.title}' because you are not its owner."
                    })
                status_str = str(getattr(service_obj, "status", "")).lower()
                is_active_flag = bool(getattr(service_obj, "is_active", True))
                if (status_str not in ("active", "approved")) or not is_active_flag:
                    raise serializers.ValidationError({
                        "serviceListingId": f"Cannot advertise service listing '{service_obj.title}' because it is {service_obj.status} (must be active or approved)."
                    })
                validated_data["service_listing"] = service_obj
                if not validated_data.get("title"):
                    validated_data["title"] = service_obj.title or service_obj.business_name
                if not validated_data.get("city") and service_obj.city:
                    validated_data["city"] = service_obj.city
                if not validated_data.get("locality") and (service_obj.address or service_obj.city):
                    validated_data["locality"] = service_obj.address or service_obj.city
                if not validated_data.get("post_type"):
                    validated_data["post_type"] = "Service Promo"
        elif target_user and str(getattr(target_user, "role", "")).upper() in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
            # Standalone service provider branding ad defaults
            profile = getattr(target_user, "service_provider_profile", None)
            if profile:
                if not validated_data.get("title"):
                    validated_data["title"] = f"{profile.business_name} - Service Promo"
                if not validated_data.get("city") and profile.city:
                    validated_data["city"] = profile.city
                if not validated_data.get("locality") and (profile.address or profile.city):
                    validated_data["locality"] = profile.address or profile.city
                if not validated_data.get("post_type"):
                    validated_data["post_type"] = "Service Promo"

        # Subscription and Quota Evaluation
        if target_user:
            user_role_upper = str(getattr(target_user, "role", "")).upper()
            is_builder_or_agent = user_role_upper in ("BUILDER", "BUILDER_AGENT", "AGENT")
            is_service_provider = user_role_upper in ("SERVICE_PROVIDER", "SERVICE PROVIDER")
            if is_builder_or_agent:
                from Subscriptions.services import get_builder_remaining_project_slots
                builder_slots = get_builder_remaining_project_slots(target_user)
                active_sub = builder_slots.get("active_subscription")
                is_paid_sub = bool(active_sub and active_sub.plan and getattr(active_sub.plan, "price", 0) > 0)
                if builder_slots.get("has_quota") and is_paid_sub:
                    validated_data["is_covered_by_subscription"] = True
                    validated_data["quota_exceeded"] = False
                    validated_data["requires_payment"] = False
                    if not validated_data.get("plan") and active_sub and active_sub.plan:
                        validated_data["plan"] = active_sub.plan
                        validated_data["plan_name"] = active_sub.plan.name
                        validated_data["plan_price"] = active_sub.plan.price
                else:
                    validated_data["is_covered_by_subscription"] = False
                    validated_data["quota_exceeded"] = not is_paid_sub or not builder_slots.get("has_quota")
                    validated_data["requires_payment"] = True
            elif is_service_provider:
                from Subscriptions.services import get_service_provider_remaining_slots
                sp_slots = get_service_provider_remaining_slots(target_user)
                active_sub = sp_slots.get("active_subscription")
                is_paid_sub = bool(active_sub and active_sub.plan and getattr(active_sub.plan, "price", 0) > 0)
                if sp_slots.get("has_quota") and is_paid_sub:
                    validated_data["is_covered_by_subscription"] = True
                    validated_data["quota_exceeded"] = False
                    validated_data["requires_payment"] = False
                    if not validated_data.get("plan") and active_sub and active_sub.plan:
                        validated_data["plan"] = active_sub.plan
                        validated_data["plan_name"] = active_sub.plan.name
                        validated_data["plan_price"] = active_sub.plan.price
                else:
                    validated_data["is_covered_by_subscription"] = False
                    validated_data["quota_exceeded"] = not is_paid_sub or not sp_slots.get("has_quota")
                    validated_data["requires_payment"] = True
            else:
                from Subscriptions.services import get_or_assign_user_subscription
                from Subscriptions.models import SubscriptionStatus
                active_sub = get_or_assign_user_subscription(target_user)
                is_paid_sub = bool(
                    active_sub
                    and active_sub.plan
                    and getattr(active_sub.plan, "price", 0) > 0
                )
                if is_paid_sub and active_sub.status == SubscriptionStatus.ACTIVE and active_sub.is_valid:
                    max_allowed = active_sub.effective_max_listings or 5
                    active_count = PropertyRequest.objects.filter(
                        user=target_user,
                        status__in=["approved", "pending"],
                    ).exclude(
                        models.Q(banner_campaign__queue_status="EXPIRED")
                        | models.Q(banner_campaign__end_date__lt=timezone.localdate())
                    ).count()

                    if max_allowed == 999 or active_count < max_allowed:
                        validated_data["is_covered_by_subscription"] = True
                        validated_data["quota_exceeded"] = False
                        validated_data["requires_payment"] = False
                        if not validated_data.get("plan") and active_sub.plan:
                            validated_data["plan"] = active_sub.plan
                            validated_data["plan_name"] = active_sub.plan.name
                            validated_data["plan_price"] = active_sub.plan.price
                    else:
                        validated_data["is_covered_by_subscription"] = False
                        validated_data["quota_exceeded"] = True
                        validated_data["requires_payment"] = True
                else:
                    validated_data["is_covered_by_subscription"] = False
                    validated_data["quota_exceeded"] = False
                    existing_plan = validated_data.get("plan")
                    if existing_plan and getattr(existing_plan, "price", 0) == 0:
                        validated_data["requires_payment"] = False
                    else:
                        validated_data["requires_payment"] = True

            # If admin has already generated a payment link for this user, attach it to the request
            if not validated_data.get("payment_link"):
                from Subscriptions.services import get_user_pending_payment_info
                pending_info = get_user_pending_payment_info(target_user)
                if pending_info.get("has_pending_payment") and pending_info.get("payment_link"):
                    validated_data["payment_link"] = pending_info["payment_link"]
                    validated_data["payment_link_id"] = pending_info.get("payment_link_id") or ""
        else:
            validated_data["is_covered_by_subscription"] = False
            validated_data["quota_exceeded"] = False
            validated_data["requires_payment"] = True

        for non_model_key in [
            "planId", "plan_id", "selectedPlanId", "selected_plan_id",
            "projectId", "project_id", "listingId", "listing_id",
            "serviceListingId", "service_listing_id", "userId",
            "postType", "agreeToTerms", "publicationDate",
            "name", "email", "phone", "planName", "planPrice",
        ]:
            validated_data.pop(non_model_key, None)

        return super().create(validated_data)


class SendMessageSerializer(serializers.Serializer):
    message = serializers.CharField(required=True, allow_blank=False, min_length=1)
    sender_name = serializers.CharField(required=False, default="Admin", allow_blank=True)


class SendPaymentRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=0, default=None)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    plan_id = serializers.IntegerField(required=False, allow_null=True, default=None)


class PropertyRequestStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=["approved", "rejected", "pending", "needs_revision", "waitlisted", "cancelled"],
        required=False,
    )
    action = serializers.ChoiceField(
        choices=["APPROVE", "REJECT", "WAITLIST", "REQUEST_REVISION", "CANCEL"],
        required=False,
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")
    remark = serializers.CharField(required=False, allow_blank=True, default="")
    rejection_reason = serializers.CharField(required=False, allow_blank=True, default="")
    revision_notes = serializers.CharField(required=False, allow_blank=True, default="")
    waitlist_notes = serializers.CharField(required=False, allow_blank=True, default="")
    city = serializers.CharField(required=False, allow_blank=True, default="")
    locality = serializers.CharField(required=False, allow_blank=True, default="")
    override_plan_id = serializers.IntegerField(required=False, allow_null=True)
    overridePlanId = serializers.IntegerField(required=False, allow_null=True)
    override_price = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0.00"))
    overridePrice = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0.00"))
    override_reason = serializers.CharField(required=False, allow_blank=True, default="")
    overrideReason = serializers.CharField(required=False, allow_blank=True, default="")


# Clean modern aliases for AdvertisementRequest serializers
AdvertisementRequestCreateSerializer = PropertyRequestCreateSerializer
AdvertisementRequestStatusUpdateSerializer = PropertyRequestStatusUpdateSerializer
AdvertisementRequestSerializer = PropertyRequestSerializer
AdvertisementRequestMediaSerializer = PropertyRequestMediaSerializer


# ==============================================================================
# AGENT MOBILE SUITE: PROPERTIES & VERIFICATION CHECKLIST SERIALIZERS
# ==============================================================================

def format_inr(val):
    if not val:
        return "₹0"
    try:
        n = float(val)
        if n >= 10000000:
            return f"₹{n/10000000:.2f} Cr"
        elif n >= 100000:
            return f"₹{n/100000:.2f} L"
        else:
            return f"₹{n:,.0f}"
    except (ValueError, TypeError):
        return f"₹{val}"


def format_relative_time(dt):
    if not dt:
        return ""
    from django.utils import timezone
    diff = timezone.now() - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days == 1:
        return "Yesterday"
    if days < 30:
        return f"{days}d ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    return f"{days // 365}y ago"


class AgentPropertyCardSerializer(serializers.ModelSerializer):
    """
    Mobile-first property card serializer for Agent Properties tab.
    """
    title = serializers.CharField(source="listing_title", read_only=True)
    formatted_price = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    photos_count = serializers.SerializerMethodField()
    is_assigned_to_me = serializers.SerializerMethodField()
    relationship = serializers.SerializerMethodField()
    created_relative = serializers.SerializerMethodField()
    verification_status_label = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    owner_phone = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="property_price", max_digits=14, decimal_places=2, read_only=True)
    bhk = serializers.CharField(source="noof_bhk", read_only=True)
    built_up_area = serializers.CharField(source="builtup_area", read_only=True)
    age_of_property = serializers.CharField(source="property_age", read_only=True)
    photos = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = [
            "id",
            "listing_id",
            "listing_title",
            "title",
            "property_price",
            "price",
            "formatted_price",
            "listing_type",
            "sale_type",
            "property_type",
            "noof_bhk",
            "bhk",
            "carpet_area",
            "builtup_area",
            "built_up_area",
            "age_of_property",
            "full_address",
            "city",
            "locality",
            "pincode",
            "cover_image",
            "photos_count",
            "photos",
            "verification_status",
            "verification_status_label",
            "moderation_status",
            "is_active",
            "is_assigned_to_me",
            "relationship",
            "owner_name",
            "owner_phone",
            "created_at",
            "created_relative",
        ]

    def get_photos(self, obj):
        request = self.context.get("request")
        urls = []
        for m in obj.media_files.all():
            if m.image:
                try:
                    urls.append(request.build_absolute_uri(m.image.url) if request else m.image.url)
                except Exception:
                    urls.append(str(m.image.url))
        return urls

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v
        return ret

    def _get_owner(self, obj):
        if not obj or not getattr(obj, "user", None):
            return None
        if hasattr(obj, "_cached_owner"):
            return obj._cached_owner
        users_map = self.context.get("users_map") if self.context else None
        if users_map and obj.user in users_map:
            owner = users_map[obj.user]
        else:
            owner = getattr(obj, "user_profile", None)
            if owner is None:
                from LoginAccess.models import Admin
                owner = Admin.objects.filter(user_id=obj.user).first()
        obj._cached_owner = owner
        return owner

    def get_formatted_price(self, obj):
        p = format_inr(obj.property_price)
        if str(obj.listing_type).lower() == "rent":
            return f"{p}/mo"
        return p

    def get_cover_image(self, obj):
        first_media = obj.media_files.first()
        if first_media and first_media.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(first_media.image.url)
            return first_media.image.url
        return ""

    def get_photos_count(self, obj):
        return obj.media_files.count()

    def get_is_assigned_to_me(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return obj.assigned_agent_id == request.user.pk
        return False

    def get_relationship(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            if obj.assigned_agent_id == request.user.pk:
                return "assigned"
            if obj.user == getattr(request.user, "user_id", ""):
                return "created"
        return "assigned"

    def get_created_relative(self, obj):
        return format_relative_time(obj.created_at)

    def get_verification_status_label(self, obj):
        status_map = {
            "pending": "Pending Verification",
            "in_progress": "In Progress",
            "verified": "Verified",
            "unverified": "Unverified",
        }
        return status_map.get(obj.verification_status, str(obj.verification_status).title())

    def get_owner_name(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "name", "")

    def get_owner_phone(self, obj):
        owner = self._get_owner(obj)
        return getattr(owner, "mobile_number", "")


class AgentPropertyDetailSerializer(AgentPropertyCardSerializer):
    """
    Comprehensive property details view for mobile app, including specs, media,
    owner contact card, and verification checklist state.
    """
    media_files = PropertyMediaSerializer(many=True, read_only=True)
    document_files = PropertyDocumentSerializer(many=True, read_only=True)
    video_url = serializers.SerializerMethodField()
    checklist = serializers.SerializerMethodField()
    owner_contact = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()

    class Meta(AgentPropertyCardSerializer.Meta):
        fields = AgentPropertyCardSerializer.Meta.fields + [
            "floor_number",
            "total_floors",
            "property_age",
            "facing_direction",
            "furnishing",
            "parking_type",
            "possession_status",
            "if_negotiable",
            "maintenance_charges",
            "security_deposit",
            "description",
            "price_unit",
            "bathrooms",
            "latitude",
            "longitude",
            "amenities",
            "custom_amenities",
            "share_mobile_number",
            "request_verified_tag",
            "specs_payload",
            "documents_urls",
            "document_files",
            "media_files",
            "video_url",
            "rejection_reason",
            "checklist",
            "owner_contact",
            "actions",
        ]

    def get_video_url(self, obj):
        if getattr(obj, "video_url", ""):
            return obj.video_url
        if obj.video:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.video.url)
            return obj.video.url
        return ""

    def get_checklist(self, obj):
        checklist = getattr(obj, "verification_checklist", None)
        if not checklist:
            try:
                checklist = PropertyVerificationChecklist.objects.get(listing=obj)
            except PropertyVerificationChecklist.DoesNotExist:
                checklist = None
        if checklist:
            return PropertyVerificationChecklistSerializer(checklist, context=self.context).data
        return None

    def get_owner_contact(self, obj):
        owner = None
        if hasattr(obj, "_cached_owner"):
            owner = obj._cached_owner
        elif self.context and self.context.get("users_map") and obj.user in self.context["users_map"]:
            owner = self.context["users_map"][obj.user]
        else:
            owner = getattr(obj, "user_profile", None)
            if owner is None:
                from LoginAccess.models import Admin
                owner = Admin.objects.filter(user_id=obj.user).first()
        obj._cached_owner = owner
        if not owner:
            return {
                "user_id": obj.user,
                "name": "Property Owner",
                "mobile_number": "",
                "email": "",
                "role": "Owner",
                "avatar": "",
            }

        request = self.context.get("request")
        avatar_url = ""
        if owner.profile_image:
            avatar_url = request.build_absolute_uri(owner.profile_image.url) if request else owner.profile_image.url

        return {
            "user_id": owner.user_id,
            "name": owner.name,
            "mobile_number": owner.mobile_number,
            "email": owner.email,
            "role": owner.role,
            "avatar": avatar_url,
            "city": getattr(owner, "city", ""),
        }

    def get_actions(self, obj):
        status = obj.verification_status
        return {
            "can_start_checklist": status == "pending",
            "is_in_progress": status == "in_progress",
            "is_verified": status == "verified",
            "can_send_otp": status in ("in_progress", "pending"),
        }


class PropertyBoostPlanSerializer(serializers.ModelSerializer):
    base_price = serializers.SerializerMethodField()
    basePrice = serializers.SerializerMethodField()
    gst_percentage = serializers.SerializerMethodField()
    gstPercentage = serializers.SerializerMethodField()
    gst_amount = serializers.SerializerMethodField()
    gstAmount = serializers.SerializerMethodField()
    total_price = serializers.SerializerMethodField()
    totalPrice = serializers.SerializerMethodField()

    class Meta:
        model = PropertyBoostPlan
        fields = [
            "id",
            "name",
            "duration_days",
            "price",
            "base_price",
            "basePrice",
            "gst_percentage",
            "gstPercentage",
            "gst_amount",
            "gstAmount",
            "total_price",
            "totalPrice",
            "badge_text",
            "features",
            "is_popular",
            "is_active",
            "display_order",
        ]

    def get_base_price(self, obj):
        return float(obj.price or 0)

    def get_basePrice(self, obj):
        return float(obj.price or 0)

    def get_gst_percentage(self, obj):
        return 0.0

    def get_gstPercentage(self, obj):
        return 0.0

    def get_gst_amount(self, obj):
        return 0.0

    def get_gstAmount(self, obj):
        return 0.0

    def get_total_price(self, obj):
        return float(obj.price or 0)

    def get_totalPrice(self, obj):
        return float(obj.price or 0)


class PropertyBoostInitiateSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    planId = serializers.IntegerField(required=False, allow_null=True)
    duration_days = serializers.IntegerField(required=False, min_value=1, default=None)
    durationDays = serializers.IntegerField(required=False, min_value=1)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=None)


class PropertyBoostVerifySerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(required=False, allow_blank=True)
    razorpayOrderId = serializers.CharField(required=False, allow_blank=True)
    razorpay_payment_id = serializers.CharField(required=False, allow_blank=True)
    razorpayPaymentId = serializers.CharField(required=False, allow_blank=True)
    razorpay_signature = serializers.CharField(required=False, allow_blank=True)
    razorpaySignature = serializers.CharField(required=False, allow_blank=True)
    plan_id = serializers.IntegerField(required=False, allow_null=True)
    duration_days = serializers.IntegerField(required=False, default=7)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=None)


class AdminGenerateVerificationPaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=None)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class BookInspectionSlotSerializer(serializers.Serializer):
    scheduled_datetime = serializers.DateTimeField(required=False)
    scheduledDatetime = serializers.DateTimeField(required=False)
    slot_start = serializers.DateTimeField(required=False)
    slot_end = serializers.DateTimeField(required=False)
    remarks = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "scheduledDatetime" in mutable_data and "scheduled_datetime" not in mutable_data:
            mutable_data["scheduled_datetime"] = mutable_data.pop("scheduledDatetime")
        if "slot_start" in mutable_data and not mutable_data.get("scheduled_datetime"):
            mutable_data["scheduled_datetime"] = mutable_data.get("slot_start")
        if not mutable_data.get("scheduled_datetime"):
            raise serializers.ValidationError({"scheduled_datetime": "scheduled_datetime or slot_start is required."})
        return super().to_internal_value(mutable_data)



class RescheduleInspectionSlotSerializer(serializers.Serializer):
    scheduled_datetime = serializers.DateTimeField(required=True)
    scheduledDatetime = serializers.DateTimeField(required=False)
    remarks = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "scheduledDatetime" in mutable_data and "scheduled_datetime" not in mutable_data:
            mutable_data["scheduled_datetime"] = mutable_data.pop("scheduledDatetime")
        return super().to_internal_value(mutable_data)


class ListingEditRequestSerializer(serializers.ModelSerializer):
    changeId = serializers.CharField(source="change_id", read_only=True)
    targetType = serializers.CharField(source="target_type", read_only=True)
    listingId = serializers.SerializerMethodField()
    requestId = serializers.SerializerMethodField()
    projectId = serializers.SerializerMethodField()
    targetTitle = serializers.SerializerMethodField()
    submitterName = serializers.SerializerMethodField()
    submitterEmail = serializers.SerializerMethodField()
    diff = serializers.SerializerMethodField()
    proposedChanges = serializers.JSONField(source="proposed_changes", read_only=True)
    currentSnapshot = serializers.JSONField(source="current_snapshot", read_only=True)
    proposedPhotos = serializers.JSONField(source="proposed_photos", read_only=True)
    proposedDocuments = serializers.JSONField(source="proposed_documents", read_only=True)
    ownerNotes = serializers.CharField(source="owner_notes", read_only=True)
    adminNotes = serializers.CharField(source="admin_notes", read_only=True)
    revisionNotes = serializers.CharField(source="revision_notes", read_only=True)
    reviewedBy = serializers.SerializerMethodField()
    reviewedAt = serializers.DateTimeField(source="reviewed_at", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        from Listings.models import ListingEditRequest
        model = ListingEditRequest
        fields = [
            "id",
            "change_id",
            "changeId",
            "target_type",
            "targetType",
            "property_listing",
            "property_request",
            "builder_project",
            "listingId",
            "requestId",
            "projectId",
            "targetTitle",
            "user",
            "submitterName",
            "submitterEmail",
            "status",
            "proposed_changes",
            "proposedChanges",
            "current_snapshot",
            "currentSnapshot",
            "proposed_photos",
            "proposedPhotos",
            "proposed_documents",
            "proposedDocuments",
            "diff",
            "owner_notes",
            "ownerNotes",
            "admin_notes",
            "adminNotes",
            "revision_notes",
            "revisionNotes",
            "reviewed_by",
            "reviewedBy",
            "reviewed_at",
            "reviewedAt",
            "created_at",
            "createdAt",
            "updated_at",
        ]
        read_only_fields = ["id", "change_id", "created_at", "updated_at"]

    def get_listingId(self, obj):
        return obj.property_listing.listing_id if obj.property_listing else None

    def get_requestId(self, obj):
        return obj.property_request.request_id if obj.property_request else None

    def get_projectId(self, obj):
        return obj.builder_project.project_id if obj.builder_project else None

    def get_targetTitle(self, obj):
        if obj.property_listing:
            return obj.property_listing.listing_title
        if obj.property_request:
            return obj.property_request.title or obj.property_request.post_type
        if obj.builder_project:
            return obj.builder_project.project_name
        return ""

    def get_submitterName(self, obj):
        return getattr(obj.user, "name", "") or str(obj.user)

    def get_submitterEmail(self, obj):
        return getattr(obj.user, "email", "") or ""

    def get_reviewedBy(self, obj):
        if not obj.reviewed_by:
            return None
        return getattr(obj.reviewed_by, "name", "") or obj.reviewed_by.email

    def get_diff(self, obj):
        cur = obj.current_snapshot or {}
        prop = obj.proposed_changes or {}
        diff_dict = {}
        for k, new_v in prop.items():
            old_v = cur.get(k)
            is_diff = False
            try:
                if old_v is not None and new_v is not None:
                    # If both can be parsed as float, compare numerically
                    is_diff = (float(str(old_v).replace(",", "")) != float(str(new_v).replace(",", "")))
                else:
                    is_diff = (old_v != new_v)
            except (ValueError, TypeError):
                is_diff = (str(old_v).strip() != str(new_v).strip())
            diff_dict[k] = {
                "field": k,
                "current": old_v,
                "proposed": new_v,
                "is_changed": is_diff,
            }
        return diff_dict


class ListingEditRequestActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["APPROVE", "REJECT", "REQUEST_REVISION", "RESET_QUOTA"])
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    revision_notes = serializers.CharField(required=False, allow_blank=True, default="")




