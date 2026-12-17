import os
import re
import uuid
import json
import base64
from decimal import Decimal
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.db.models import Q
from rest_framework import serializers
from LoginAccess.models import Admin
from .models import (
    BuilderProfile,
    BuilderProject,
    ProjectMedia,
    ProjectUnitConfiguration,
    ProjectUnitInventory,
    CoBrokingProject,
    BuilderLead,
)


class BuilderProfileSerializer(serializers.ModelSerializer):
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    user_name = serializers.CharField(source="user.name", read_only=True)

    class Meta:
        model = BuilderProfile
        fields = "__all__"
        read_only_fields = ["id", "user", "is_verified", "created_at", "updated_at"]


class ProjectMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectMedia
        fields = ["id", "image", "caption", "is_cover", "created_at"]


class ProjectUnitConfigurationSerializer(serializers.ModelSerializer):
    floor_plan_url = serializers.SerializerMethodField()
    sub_types = serializers.SerializerMethodField()

    class Meta:
        model = ProjectUnitConfiguration
        fields = [
            "id",
            "project",
            "config_name",
            "bhk_type",
            "super_builtup_area",
            "carpet_area",
            "starting_price",
            "floor_plan_image",
            "floor_plan_url",
            "units_count",
            "units_available",
            "specs_payload",
            "sub_types",
            "created_at",
        ]
        read_only_fields = ["id", "project", "created_at"]

    def get_floor_plan_url(self, obj):
        if obj.floor_plan_image:
            request = self.context.get("request") if self.context else None
            try:
                url = obj.floor_plan_image.url
            except Exception:
                url = str(obj.floor_plan_image)
            if request and url and not url.startswith("http"):
                try:
                    return request.build_absolute_uri(url)
                except Exception:
                    pass
            return url
        return ""

    def get_sub_types(self, obj):
        specs = obj.specs_payload or {}
        sub_list = specs.get("sub_types") or specs.get("subTypes") or []
        request = self.context.get("request") if self.context else None
        cleaned = []
        for st in sub_list:
            if not isinstance(st, dict):
                continue
            plan = (
                st.get("plan_upload")
                or st.get("planUpload")
                or st.get("plan_url")
                or st.get("planUrl")
                or st.get("floor_plan")
                or ""
            )
            plan_str = ""
            if isinstance(plan, list):
                plan_str = plan[0] if plan else ""
            elif isinstance(plan, str):
                plan_str = plan
            if plan_str and request and not plan_str.startswith("http"):
                try:
                    plan_str = request.build_absolute_uri(plan_str)
                except Exception:
                    pass
            cleaned.append({
                "sub_type": str(st.get("sub_type") or st.get("subType") or "").strip(),
                "carpet_area": str(st.get("carpet_area") or st.get("carpetArea") or "").strip(),
                "built_up_area": str(st.get("built_up_area") or st.get("builtUpArea") or st.get("builduparea") or "").strip(),
                "plan_upload": plan_str,
                "plan_url": plan_str,
            })
        return cleaned


class ProjectUnitInventorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectUnitInventory
        fields = "__all__"
        read_only_fields = ["id", "project", "created_at", "updated_at"]


class BulkInventoryItemSerializer(serializers.Serializer):
    tower = serializers.CharField(default="Tower A")
    floor_number = serializers.CharField()
    unit_number = serializers.CharField()
    bhk_type = serializers.CharField()
    super_builtup_area = serializers.CharField(required=False, allow_blank=True)
    carpet_area = serializers.CharField(required=False, allow_blank=True)
    price = serializers.DecimalField(max_digits=14, decimal_places=2)
    facing_direction = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=["available", "booked", "blocked", "sold"], default="available")


def _extract_project_contact(project):
    profile = getattr(project.builder, "builder_profile", None)
    mobile = (profile.contact_mobile if profile and profile.contact_mobile else project.builder.mobile_number) or ""
    clean_digits = "".join(filter(str.isdigit, str(mobile)))
    if clean_digits.startswith("91") and len(clean_digits) > 10:
        clean_number = clean_digits
    elif len(clean_digits) == 10:
        clean_number = f"91{clean_digits}"
    else:
        clean_number = clean_digits or "919999999999"

    from urllib.parse import quote
    proj_name = project.project_name or "this project"
    wa_msg = quote(f"Hi, I am interested in {proj_name}. Please share more details.")
    return {
        "mobile": mobile,
        "whatsapp_number": mobile,
        "whatsapp_url": f"https://wa.me/{clean_number}?text={wa_msg}",
        "call_url": f"tel:{mobile}",
    }


def _extract_project_photos(project, context=None):
    request = context.get("request") if context else None
    urls = []
    for m in project.media_files.all():
        if m.image:
            try:
                urls.append(request.build_absolute_uri(m.image.url) if request else m.image.url)
            except Exception:
                urls.append(str(m.image.url))
    return urls


def _save_plan_file_to_storage(file_or_data, project_id, filename_hint=None):
    if not file_or_data:
        return ""
    # 1. UploadedFile or file-like object
    if hasattr(file_or_data, "read") or hasattr(file_or_data, "chunks"):
        orig_name = getattr(file_or_data, "name", "plan.pdf") or "plan.pdf"
        safe_name = os.path.basename(orig_name).replace(" ", "_")
        dest_path = f"projects/floor_plans/{project_id}_{uuid.uuid4().hex[:6]}_{safe_name}"
        saved_path = default_storage.save(dest_path, file_or_data)
        return default_storage.url(saved_path)

    # 2. Base64 data URI
    if isinstance(file_or_data, str) and file_or_data.startswith("data:"):
        ext = "pdf"
        try:
            if "," in file_or_data:
                header, b64_body = file_or_data.split(",", 1)
                if "pdf" in header: ext = "pdf"
                elif "png" in header: ext = "png"
                elif "jpeg" in header or "jpg" in header: ext = "jpg"
                elif "webp" in header: ext = "webp"
            else:
                b64_body = file_or_data
            decoded = base64.b64decode(b64_body)
            safe_name = f"plan_{uuid.uuid4().hex[:8]}.{ext}"
            dest_path = f"projects/floor_plans/{project_id}_{safe_name}"
            saved_path = default_storage.save(dest_path, ContentFile(decoded))
            return default_storage.url(saved_path)
        except Exception:
            return ""

    # 3. Plain URL or path string
    if isinstance(file_or_data, str) and file_or_data.strip():
        return file_or_data.strip()

    # 4. Dict containing url/path
    if isinstance(file_or_data, dict):
        url = (
            file_or_data.get("url")
            or file_or_data.get("path")
            or file_or_data.get("fileUrl")
            or file_or_data.get("preview")
            or ""
        )
        if url:
            return str(url).strip()
        for v in file_or_data.values():
            saved = _save_plan_file_to_storage(v, project_id, filename_hint)
            if saved:
                return saved

    return ""


def _extract_project_builder_units(project, context=None):
    request = context.get("request") if context else None
    units = []
    for config in project.unit_configurations.all():
        specs = config.specs_payload or {}
        unit_dict = dict(specs) if isinstance(specs, dict) else {}

        # 1. Normalize unit-level fields to pure snake_case
        if "unit_type" not in unit_dict:
            bhk = config.bhk_type
            unit_dict["unit_type"] = [x.strip() for x in bhk.split(",") if x.strip()] if bhk else []
        elif isinstance(unit_dict["unit_type"], str):
            unit_dict["unit_type"] = [x.strip() for x in unit_dict["unit_type"].split(",") if x.strip()]

        if "price" not in unit_dict:
            unit_dict["price"] = float(config.starting_price) if config.starting_price is not None else 0.0

        if "super_builtup_area" in unit_dict and "built_up_area" not in unit_dict:
            unit_dict["built_up_area"] = unit_dict.pop("super_builtup_area")
        elif "built_up_area" not in unit_dict and config.super_builtup_area:
            unit_dict["built_up_area"] = config.super_builtup_area

        if "carpet_area" not in unit_dict and config.carpet_area:
            unit_dict["carpet_area"] = config.carpet_area

        # Ensure unit floor plan URLs
        fp_url = ""
        if config.floor_plan_image:
            try:
                fp_url = config.floor_plan_image.url
            except Exception:
                fp_url = str(config.floor_plan_image)
        elif unit_dict.get("floor_plan_image") or unit_dict.get("floor_plan_url"):
            fp_url = str(unit_dict.get("floor_plan_image") or unit_dict.get("floor_plan_url"))

        if fp_url:
            if request and not fp_url.startswith("http"):
                try:
                    fp_url = request.build_absolute_uri(fp_url)
                except Exception:
                    pass
            unit_dict["floor_plan_image"] = fp_url
            unit_dict["floor_plan_url"] = fp_url
        else:
            unit_dict.setdefault("floor_plan_image", "")
            unit_dict.setdefault("floor_plan_url", "")

        # 2. Normalize sub_types strictly in snake_case
        raw_subs = unit_dict.pop("sub_types", None) or unit_dict.pop("subTypes", None) or unit_dict.pop("subtypes", None) or []
        if isinstance(raw_subs, str):
            try:
                raw_subs = json.loads(raw_subs)
            except Exception:
                raw_subs = []

        cleaned_subs = []
        if isinstance(raw_subs, list):
            for st in raw_subs:
                if not isinstance(st, dict):
                    continue
                st_name = str(st.get("sub_type") or st.get("subType") or st.get("name") or "").strip()
                c_area = str(st.get("carpet_area") or st.get("carpetArea") or "").strip()
                b_area = str(
                    st.get("built_up_area")
                    or st.get("builtUpArea")
                    or st.get("builduparea")
                    or st.get("builtup_area")
                    or ""
                ).strip()

                raw_plans = (
                    st.get("plan_upload")
                    or st.get("planUpload")
                    or st.get("plan_url")
                    or st.get("planUrl")
                    or st.get("floor_plan")
                    or st.get("floorPlan")
                    or st.get("floor_plan_image")
                    or st.get("plans")
                    or st.get("plan")
                    or []
                )
                plans_list = []
                if isinstance(raw_plans, str):
                    clean_str = raw_plans.strip()
                    if clean_str.startswith("["):
                        try:
                            parsed = json.loads(clean_str)
                            raw_plans = parsed if isinstance(parsed, list) else [clean_str]
                        except Exception:
                            raw_plans = [clean_str]
                    elif clean_str:
                        raw_plans = [clean_str]
                    else:
                        raw_plans = []
                elif not isinstance(raw_plans, list):
                    raw_plans = [raw_plans] if raw_plans else []

                for p in raw_plans:
                    p_url = ""
                    if isinstance(p, dict):
                        p_url = p.get("url") or p.get("path") or p.get("fileUrl") or p.get("preview") or ""
                    elif isinstance(p, str):
                        p_url = p.strip()
                    elif hasattr(p, "url"):
                        p_url = p.url
                    if p_url:
                        if request and not p_url.startswith("http://") and not p_url.startswith("https://"):
                            try:
                                p_url = request.build_absolute_uri(p_url)
                            except Exception:
                                pass
                        plans_list.append(p_url)

                primary_plan_url = plans_list[0] if plans_list else ""
                plan_upload_val = plans_list if len(plans_list) > 1 else (plans_list[0] if plans_list else "")

                clean_st = {
                    "sub_type": st_name,
                    "carpet_area": c_area,
                    "built_up_area": b_area,
                    "plan_upload": plan_upload_val,
                    "plan_url": primary_plan_url,
                }
                # Preserve any other custom snake_case keys
                for k, v in st.items():
                    k_snake = _to_snake_case(k)
                    if k_snake not in clean_st and k_snake not in ("subtype", "carpetarea", "builtuparea", "planupload", "planurl"):
                        clean_st[k_snake] = v

                cleaned_subs.append(clean_st)

        unit_dict["sub_types"] = cleaned_subs

        # 3. Clean up any camelCase keys from unit_dict
        for k in list(unit_dict.keys()):
            if any(c.isupper() for c in k):
                snake_k = _to_snake_case(k)
                if snake_k not in unit_dict:
                    unit_dict[snake_k] = unit_dict[k]
                del unit_dict[k]

        units.append(unit_dict)
    return units


def _extract_project_lifecycle_metadata(project, context=None):
    from datetime import timedelta
    from django.utils import timezone
    now = timezone.now()

    approval_val_days = 14
    try:
        from Listings.models import ListingLifecycleConfig
        approval_val_days = ListingLifecycleConfig.get_config().approval_validity_days
    except Exception:
        approval_val_days = 14

    days_rem = None
    is_exp_soon = False
    if project.expires_at:
        diff = project.expires_at - now
        days_rem = max(0, diff.days)
        if 0 <= days_rem <= 7 and (
            project.is_active or getattr(project, "availability_status", "available") == "on_hold"
        ):
            is_exp_soon = True

    is_approval_expired = False
    if project.moderation_status == "approved" and project.approved_at and project.requires_payment and not project.is_active:
        if now > project.approved_at + timedelta(days=approval_val_days):
            is_approval_expired = True

    can_act = bool(
        project.moderation_status == "approved"
        and project.requires_payment
        and not project.is_active
        and not is_approval_expired
    )
    can_rnw = bool(
        project.moderation_status == "approved"
        and project.project_status != "Completed"
        and getattr(project, "availability_status", "available") != "sold_out"
        and (
            ((project.is_active or getattr(project, "availability_status", "available") == "on_hold") and is_exp_soon)
            or (project.expires_at and project.expires_at <= now)
        )
    )

    mod_status = project.moderation_status
    admin_remark = project.admin_message or project.rejection_reason or ""
    action_data = {}
    def _build_project_renewal_info(p_inst, can_renew_flag):
        if not (can_renew_flag and p_inst.selected_plan):
            return None
        from Subscriptions.services import resolve_dynamic_single_renewal_pricing
        pricing = resolve_dynamic_single_renewal_pricing(p_inst.builder, p_inst)
        if pricing.get("success"):
            p_obj = pricing["plan"]
            curr_price = pricing["renewal_price"]
            r_days = pricing["renewal_days"]
            prev_p = p_inst.selected_plan_price
            p_changed = bool(prev_p is not None and float(prev_p) != float(curr_price))
            return {
                "plan_id": p_obj.id,
                "plan_name": p_obj.name,
                "renewal_days": r_days,
                "current_price": float(curr_price),
                "previous_price": float(prev_p) if prev_p is not None else None,
                "price_changed": p_changed,
                "is_dynamic_unit_price": pricing.get("is_dynamic_rate", False),
                "resolved_from_pack": pricing.get("resolved_from_pack", False),
            }
        plan_obj = p_inst.selected_plan
        prev_p = p_inst.selected_plan_price
        curr_p = plan_obj.price
        p_changed = bool(prev_p is not None and float(prev_p) != float(curr_p))
        return {
            "plan_id": plan_obj.id,
            "plan_name": plan_obj.name,
            "renewal_days": plan_obj.listing_duration_days or plan_obj.duration_days or 30,
            "current_price": float(curr_p),
            "previous_price": float(prev_p) if prev_p is not None else None,
            "price_changed": p_changed,
        }

    if mod_status == "needs_revision":
        action_data = {
            "type": "REVISION_REQUESTED",
            "status": "needs_revision",
            "label": "Action Required: Modifications Requested",
            "badge_color": "warning",
            "remark": admin_remark,
            "admin_remark": admin_remark,
            "admin_message": admin_remark,
            "feedback": project.admin_feedback or {},
            "field_feedback": project.admin_feedback or {},
            "can_edit": True,
            "can_resubmit": True,
            "resubmit_url": f"/api/builder/projects/{project.project_id}/resubmit/",
            "edit_url": f"/builder/projects/{project.project_id}/edit",
        }
    elif mod_status == "approved" and project.requires_payment and not is_approval_expired:
        from Subscriptions.services import get_builder_remaining_project_slots
        slot_info = get_builder_remaining_project_slots(project.builder) if project.builder else {"has_quota": False}
        active_sub = slot_info.get("active_subscription")
        has_locked_plan = bool(project.selected_plan or project.override_plan)
        action_data = {
            "type": "MAKE_PAYMENT" if has_locked_plan else "CHOOSE_PLAN",
            "status": "approved_pending_payment",
            "label": "Make Payment to Go Live" if has_locked_plan else "Choose Plan & Publish",
            "badge_color": "success",
            "admin_remark": "",
            "admin_message": "",
            "can_edit": False,
            "is_locked": True,
            "can_change_plan": not has_locked_plan,
            "canChangePlan": not has_locked_plan,
            "can_activate_plan": True,
            "activate_plan_url": f"/api/builder/projects/{project.project_id}/activate-plan/",
            "payment_page_url": f"/api/builder/projects/{project.project_id}/payment-page/",
            "is_plan_overridden": getattr(project, "is_plan_overridden", False),
            "override_price": float(project.override_price) if getattr(project, "override_price", None) is not None else None,
            "override_reason": getattr(project, "override_reason", ""),
            "override_plan_name": getattr(project, "override_plan_name", ""),
            "active_subscription_quota": {
                "has_quota": slot_info.get("has_quota", False),
                "slots_remaining": slot_info.get("slots_remaining", 0),
                "plan_name": active_sub.plan.name if active_sub and active_sub.plan else None,
            },
        }
    elif mod_status == "approved" and project.requires_payment and is_approval_expired:
        can_extend = bool(
            not getattr(project, "is_plan_overridden", False)
            and getattr(project, "approval_extensions_count", 0) < 1
        )
        if not can_extend:
            if getattr(project, "is_plan_overridden", False):
                remark_msg = "Approval validity expired for this custom discounted offer. Please contact admin to re-review and approve your project terms."
            else:
                remark_msg = "Approval validity has expired and reached the maximum extension limit. Please contact admin to re-approve your project."
        else:
            remark_msg = "Approval validity expired. You can extend approval validity once to complete payment."

        action_data = {
            "type": "EXPIRED_APPROVAL",
            "status": "expired_approval",
            "label": "Approval Expired",
            "badge_color": "error",
            "admin_remark": remark_msg,
            "admin_message": remark_msg,
            "can_edit": False,
            "is_locked": True,
            "can_activate_plan": False,
            "can_extend_approval": can_extend,
            "extend_approval_url": f"/api/builder/projects/{project.project_id}/extend-approval/" if can_extend else None,
        }
    elif mod_status == "pending":
        action_data = {
            "type": "PENDING_APPROVAL",
            "status": "pending",
            "label": "Under Review" if not project.resubmitted_at else "Resubmitted — Under Review",
            "badge_color": "info",
            "is_resubmitted": bool(project.resubmitted_at),
            "admin_remark": admin_remark if project.resubmitted_at else "",
            "admin_message": admin_remark if project.resubmitted_at else "",
            "can_edit": True,
            "is_locked": False,
        }
    elif mod_status == "rejected":
        action_data = {
            "type": "REJECTED",
            "status": "rejected",
            "label": "Project Rejected",
            "badge_color": "error",
            "admin_remark": admin_remark,
            "admin_message": admin_remark,
            "can_edit": True,
            "is_locked": False,
        }
    elif project.is_active:
        renewal_info = _build_project_renewal_info(project, can_rnw)
        action_data = {
            "type": "PUBLISHED",
            "status": "published",
            "label": "Live on Marketplace",
            "badge_color": "success",
            "can_edit": False,
            "is_locked": True,
            "can_renew": can_rnw,
            "renew_url": f"/api/builder/projects/{project.project_id}/renew/" if can_rnw else None,
            "renewal_info": renewal_info,
        }
    else:
        renewal_info = _build_project_renewal_info(project, can_rnw)
        avail_status = getattr(project, "availability_status", "available")
        if avail_status == "sold_out":
            inactive_type, inactive_status, inactive_label, inactive_color = ("SOLD_OUT", "sold_out", "Sold Out", "error")
        elif avail_status == "on_hold":
            inactive_type, inactive_status, inactive_label, inactive_color = ("ON_HOLD", "on_hold", "Temporary Hold", "warning")
        elif project.expires_at and project.expires_at <= now:
            inactive_type, inactive_status, inactive_label, inactive_color = ("EXPIRED", "expired", "Expired", "secondary")
        else:
            inactive_type, inactive_status, inactive_label, inactive_color = ("INACTIVE", "inactive", "Inactive", "secondary")

        action_data = {
            "type": inactive_type,
            "status": inactive_status,
            "label": inactive_label,
            "badge_color": inactive_color,
            "admin_remark": admin_remark,
            "can_edit": False if mod_status == "approved" else True,
            "is_locked": bool(mod_status == "approved"),
            "can_renew": can_rnw,
            "renew_url": f"/api/builder/projects/{project.project_id}/renew/" if can_rnw else None,
            "renewal_info": renewal_info,
        }

    can_edit_flag = bool(mod_status in ("pending", "needs_revision", "rejected"))
    is_locked_flag = bool(mod_status == "approved")

    # Overall project renewal info
    project_renewal_info = _build_project_renewal_info(project, can_rnw)

    return {
        "days_remaining": days_rem,
        "daysRemaining": days_rem,
        "is_expiring_soon": is_exp_soon,
        "isExpiringSoon": is_exp_soon,
        "is_approval_expired": is_approval_expired,
        "isApprovalExpired": is_approval_expired,
        "approval_validity_days": approval_val_days,
        "can_activate_plan": can_act,
        "canActivatePlan": can_act,
        "can_renew": can_rnw,
        "canRenew": can_rnw,
        "renewal_info": project_renewal_info,
        "renewalInfo": project_renewal_info,
        "can_edit": can_edit_flag,
        "canEdit": can_edit_flag,
        "is_locked": is_locked_flag,
        "isLocked": is_locked_flag,
        "action": action_data,
        "action_section": action_data,
        "actionSection": action_data,
        "remark": admin_remark,
        "admin_remark": admin_remark,
        "adminRemark": admin_remark,
        "admin_message": project.admin_message or "",
        "adminMessage": project.admin_message or "",
        "admin_feedback": project.admin_feedback or {},
        "adminFeedback": project.admin_feedback or {},
        "rejection_reason": project.rejection_reason or "",
        "rejectionReason": project.rejection_reason or "",
        "revision_requested_at": project.revision_requested_at.isoformat() if project.revision_requested_at else None,
        "revisionRequestedAt": project.revision_requested_at.isoformat() if project.revision_requested_at else None,
        "resubmitted_at": project.resubmitted_at.isoformat() if project.resubmitted_at else None,
        "resubmittedAt": project.resubmitted_at.isoformat() if project.resubmitted_at else None,
        "approved_at": project.approved_at.isoformat() if project.approved_at else None,
        "approvedAt": project.approved_at.isoformat() if project.approved_at else None,
        "expires_at": project.expires_at.isoformat() if project.expires_at else None,
        "expiresAt": project.expires_at.isoformat() if project.expires_at else None,
        "requires_payment": project.requires_payment,
        "requiresPayment": project.requires_payment,
        "payment_status": project.payment_status or "unpaid",
        "paymentStatus": project.payment_status or "unpaid",
        "selected_plan_name": project.selected_plan_name or (project.selected_plan.name if project.selected_plan else ""),
        "selectedPlanName": project.selected_plan_name or (project.selected_plan.name if project.selected_plan else ""),
        "selected_plan_price": float(
            project.selected_plan.price
            if (
                not getattr(project, "is_plan_overridden", False)
                and project.selected_plan
                and project.selected_plan.price > Decimal("0.00")
                and (project.selected_plan_price is None or project.selected_plan_price <= Decimal("0.00"))
            )
            else (project.selected_plan_price if project.selected_plan_price is not None else (project.selected_plan.price if project.selected_plan else 0.0))
        ) if (project.selected_plan_price is not None or project.selected_plan) else None,
        "selectedPlanPrice": float(
            project.selected_plan.price
            if (
                not getattr(project, "is_plan_overridden", False)
                and project.selected_plan
                and project.selected_plan.price > Decimal("0.00")
                and (project.selected_plan_price is None or project.selected_plan_price <= Decimal("0.00"))
            )
            else (project.selected_plan_price if project.selected_plan_price is not None else (project.selected_plan.price if project.selected_plan else 0.0))
        ) if (project.selected_plan_price is not None or project.selected_plan) else None,
        "is_plan_overridden": getattr(project, "is_plan_overridden", False),
        "isPlanOverridden": getattr(project, "is_plan_overridden", False),
        "override_price": float(project.override_price) if getattr(project, "override_price", None) is not None else None,
        "overridePrice": float(project.override_price) if getattr(project, "override_price", None) is not None else None,
        "override_gst_percentage": float(project.override_gst_percentage) if getattr(project, "override_gst_percentage", None) is not None else None,
        "overrideGstPercentage": float(project.override_gst_percentage) if getattr(project, "override_gst_percentage", None) is not None else None,
        "override_reason": getattr(project, "override_reason", ""),
        "overrideReason": getattr(project, "override_reason", ""),
        "override_plan_name": getattr(project, "override_plan_name", ""),
        "overridePlanName": getattr(project, "override_plan_name", ""),
        "is_project_active": bool(project.is_active),
        "isProjectActive": bool(project.is_active),
        "request_verified_tag": False,
        "requestVerifiedTag": False,
    }


def _is_admin_or_owner_request(context, instance):
    req = context.get("request") if isinstance(context, dict) else None
    if not req:
        return False
    path = getattr(req, "path", "")
    if "/admin/" in path:
        return True
    user = getattr(req, "user", None)
    if not user or not user.is_authenticated:
        return False
    role = str(getattr(user, "role", "")).upper()
    if user.is_superuser or user.is_staff or role in ("ADMIN", "STAFF", "SUPERADMIN"):
        return True
    builder_id = getattr(instance, "builder_id", None)
    if builder_id is not None and builder_id == user.id:
        return True
    return getattr(instance, "builder", None) == user


class BuilderProjectListSerializer(serializers.ModelSerializer):
    """List serializer for public project search and dashboard cards."""
    media_files = ProjectMediaSerializer(many=True, read_only=True)
    builder_name = serializers.CharField(source="builder.name", read_only=True)
    builder_company = serializers.SerializerMethodField()
    contact_mobile = serializers.SerializerMethodField()
    contactMobile = serializers.SerializerMethodField()
    builder_phone = serializers.SerializerMethodField()
    builderPhone = serializers.SerializerMethodField()
    whatsapp_number = serializers.SerializerMethodField()
    whatsappNumber = serializers.SerializerMethodField()
    whatsapp_url = serializers.SerializerMethodField()
    whatsappUrl = serializers.SerializerMethodField()
    call_url = serializers.SerializerMethodField()
    callUrl = serializers.SerializerMethodField()
    is_rera_approved = serializers.SerializerMethodField()
    isReraApproved = serializers.SerializerMethodField()
    rera_approved = serializers.SerializerMethodField()
    rera_badge = serializers.SerializerMethodField()
    reraBadge = serializers.SerializerMethodField()
    tags = serializers.SerializerMethodField()
    rera_certificate_url = serializers.SerializerMethodField()
    project_area = serializers.CharField(source="total_land_area", read_only=True)
    number_of_towers = serializers.IntegerField(source="total_towers", read_only=True)
    photos = serializers.SerializerMethodField()
    builder_units = serializers.SerializerMethodField()

    class Meta:
        model = BuilderProject
        fields = [
            "id", "project_id", "project_name", "slug", "project_type", "project_status",
            "developer_name", "project_sell_type", "price", "price_negotiable",
            "rera_number", "is_rera_approved", "isReraApproved", "rera_approved",
            "rera_badge", "reraBadge", "tags", "rera_certificate_url",
            "rera_valid_until",
            "min_price", "max_price", "total_land_area", "project_area", "total_towers", "number_of_towers",
            "total_units", "available_units", "launch_date", "expected_possession_date",
            "city", "locality", "landmark", "full_address", "pincode", "latitude", "longitude",
            "description", "amenities", "video_url", "request_verified_tag", "custom_amenities", "specs_payload",
            "moderation_status", "is_featured", "is_active", "availability_status", "sold_out_at", "availability_hold_at", "builder_name", "builder_company",
            "media_files", "photos", "builder_units", "contact_mobile", "contactMobile", "builder_phone", "builderPhone",
            "whatsapp_number", "whatsappNumber", "whatsapp_url", "whatsappUrl",
            "call_url", "callUrl", "created_at",
            "admin_message", "admin_feedback", "rejection_reason",
            "revision_requested_at", "resubmitted_at", "approved_at", "expires_at",
            "requires_payment", "payment_status", "selected_plan_name", "selected_plan_price",
        ]

    def get_photos(self, obj):
        return _extract_project_photos(obj, self.context)

    def get_builder_units(self, obj):
        return _extract_project_builder_units(obj, self.context)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v
        ret.update(_extract_project_lifecycle_metadata(instance, self.context))
        ret["request_verified_tag"] = False
        ret["requestVerifiedTag"] = False
        is_ba = getattr(instance.builder, "role", "") == "BUILDER_AGENT"
        ret["posted_by"] = "BUILDER_AGENT" if is_ba else "BUILDER"
        ret["posted_by_label"] = "Builder Agent / Channel Partner" if is_ba else "Direct Developer"
        agent_prof = getattr(instance.builder, "agent_profile", None)
        ret["broker_license"] = agent_prof.license_number if (is_ba and agent_prof) else ""
        ret["agency_name"] = agent_prof.agency_name if (is_ba and agent_prof) else ""
        ret["open_for_channel_partners"] = bool(getattr(instance, "open_for_channel_partners", True))
        ret["openForChannelPartners"] = bool(getattr(instance, "open_for_channel_partners", True))
        l_date = ret.get("launch_date")
        ret["lunch_date"] = l_date
        p_date = ret.get("expected_possession_date")
        ret["possession_date"] = p_date

        # Channel Partner / Tagged Agent Units
        active_partner_listings = instance.property_listings.filter(
            is_active=True,
            moderation_status="approved",
            builder_approval_status="approved",
        )
        ret["channel_partner_units_count"] = active_partner_listings.count()
        ret["channelPartnerUnitsCount"] = ret["channel_partner_units_count"]
        ret["channel_partner_units_url"] = f"/api/listings/properties/public/?project_id={instance.project_id}"
        ret["channelPartnerUnitsUrl"] = f"/api/listings/properties/public/?project_id={instance.project_id}"

        ret["rera_status"] = instance.rera_status
        ret["reraStatus"] = instance.rera_status
        ret["rera_valid_until"] = instance.rera_valid_until.isoformat() if instance.rera_valid_until else None
        ret["reraValidUntil"] = ret["rera_valid_until"]

        is_admin_or_owner = _is_admin_or_owner_request(self.context, instance)

        if is_admin_or_owner:
            # Admins verifying projects and builders viewing their own projects MUST see submitted RERA data
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None

            ret["is_rera_approved"] = bool(instance.rera_approved)
            ret["isReraApproved"] = bool(instance.rera_approved)
            ret["rera_approved"] = bool(instance.rera_approved)
            ret["rera_badge"] = "RERA Approved" if instance.rera_approved else None
            ret["reraBadge"] = "RERA Approved" if instance.rera_approved else None
            if instance.rera_number and not instance.rera_certificate:
                ret["rera_help_note"] = "An approved RERA certificate document is required to display your RERA number and verified badge on public listings."
            else:
                ret["rera_help_note"] = None
        elif not instance.rera_approved:
            # Public / marketplace view when RERA is not approved or not uploaded: hide all RERA details
            ret["rera_number"] = ""
            ret["reraNumber"] = ""
            ret["rera_certificate_url"] = None
            ret["reraCertificateUrl"] = None
            ret["rera_badge"] = None
            ret["reraBadge"] = None
            ret["is_rera_approved"] = False
            ret["isReraApproved"] = False
            ret["rera_approved"] = False
            ret["rera_help_note"] = None
        else:
            # Public / marketplace view when RERA IS approved
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None
            ret["is_rera_approved"] = True
            ret["isReraApproved"] = True
            ret["rera_approved"] = True
            ret["rera_badge"] = "RERA Approved"
            ret["reraBadge"] = "RERA Approved"
            ret["rera_help_note"] = None
        return ret

    def get_is_rera_approved(self, obj):
        return bool(obj.rera_approved)

    def get_isReraApproved(self, obj):
        return bool(obj.rera_approved)

    def get_rera_approved(self, obj):
        return bool(obj.rera_approved)

    def get_rera_badge(self, obj):
        return obj.rera_badge

    def get_reraBadge(self, obj):
        return obj.rera_badge

    def get_tags(self, obj):
        tags = []
        if obj.rera_approved:
            tags.append("RERA Approved")
        if getattr(obj, "is_featured", False):
            tags.append("Featured")
        return tags

    def get_rera_certificate_url(self, obj):
        cert = getattr(obj, "rera_certificate", None)
        if cert:
            if obj.rera_approved or _is_admin_or_owner_request(self.context, obj):
                req = self.context.get("request")
                try:
                    return req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    return str(cert)
        return None

    def get_builder_company(self, obj):
        profile = getattr(obj.builder, "builder_profile", None)
        if profile and profile.company_name:
            return profile.company_name
        agent_prof = getattr(obj.builder, "agent_profile", None)
        if agent_prof and agent_prof.agency_name:
            return agent_prof.agency_name
        return obj.builder.name

    def get_contact_mobile(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_contactMobile(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_builder_phone(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_builderPhone(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_whatsapp_number(self, obj):
        return _extract_project_contact(obj)["whatsapp_number"]

    def get_whatsappNumber(self, obj):
        return _extract_project_contact(obj)["whatsapp_number"]

    def get_whatsapp_url(self, obj):
        return _extract_project_contact(obj)["whatsapp_url"]

    def get_whatsappUrl(self, obj):
        return _extract_project_contact(obj)["whatsapp_url"]

    def get_call_url(self, obj):
        return _extract_project_contact(obj)["call_url"]

    def get_callUrl(self, obj):
        return _extract_project_contact(obj)["call_url"]


class BuilderProjectDetailSerializer(serializers.ModelSerializer):
    """Deep detail serializer with unit configurations and developer profile."""
    media_files = ProjectMediaSerializer(many=True, read_only=True)
    unit_configurations = ProjectUnitConfigurationSerializer(many=True, read_only=True)
    builder_profile = serializers.SerializerMethodField()
    contact_mobile = serializers.SerializerMethodField()
    contactMobile = serializers.SerializerMethodField()
    builder_phone = serializers.SerializerMethodField()
    builderPhone = serializers.SerializerMethodField()
    whatsapp_number = serializers.SerializerMethodField()
    whatsappNumber = serializers.SerializerMethodField()
    whatsapp_url = serializers.SerializerMethodField()
    whatsappUrl = serializers.SerializerMethodField()
    call_url = serializers.SerializerMethodField()
    callUrl = serializers.SerializerMethodField()
    is_rera_approved = serializers.SerializerMethodField()
    isReraApproved = serializers.SerializerMethodField()
    rera_approved = serializers.SerializerMethodField()
    rera_badge = serializers.SerializerMethodField()
    reraBadge = serializers.SerializerMethodField()
    tags = serializers.SerializerMethodField()
    rera_certificate_url = serializers.SerializerMethodField()
    project_area = serializers.CharField(source="total_land_area", read_only=True)
    number_of_towers = serializers.IntegerField(source="total_towers", read_only=True)
    photos = serializers.SerializerMethodField()
    builder_units = serializers.SerializerMethodField()

    class Meta:
        model = BuilderProject
        fields = "__all__"

    def get_photos(self, obj):
        return _extract_project_photos(obj, self.context)

    def get_builder_units(self, obj):
        return _extract_project_builder_units(obj, self.context)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if isinstance(getattr(instance, "specs_payload", None), dict):
            for k, v in instance.specs_payload.items():
                if k not in ret or ret[k] is None:
                    ret[k] = v
        ret.update(_extract_project_lifecycle_metadata(instance, self.context))
        ret["request_verified_tag"] = False
        ret["requestVerifiedTag"] = False
        is_ba = getattr(instance.builder, "role", "") == "BUILDER_AGENT"
        ret["posted_by"] = "BUILDER_AGENT" if is_ba else "BUILDER"
        ret["posted_by_label"] = "Builder Agent / Channel Partner" if is_ba else "Direct Developer"
        agent_prof = getattr(instance.builder, "agent_profile", None)
        ret["broker_license"] = agent_prof.license_number if (is_ba and agent_prof) else ""
        ret["agency_name"] = agent_prof.agency_name if (is_ba and agent_prof) else ""
        ret["open_for_channel_partners"] = bool(getattr(instance, "open_for_channel_partners", True))
        ret["openForChannelPartners"] = bool(getattr(instance, "open_for_channel_partners", True))
        l_date = ret.get("launch_date")
        ret["lunch_date"] = l_date
        p_date = ret.get("expected_possession_date")
        ret["possession_date"] = p_date

        # Channel Partner / Tagged Agent Units
        active_partner_listings = instance.property_listings.filter(
            is_active=True,
            moderation_status="approved",
            builder_approval_status="approved",
        )
        ret["channel_partner_units_count"] = active_partner_listings.count()
        ret["channelPartnerUnitsCount"] = ret["channel_partner_units_count"]
        ret["channel_partner_units_url"] = f"/api/listings/properties/public/?project_id={instance.project_id}"
        ret["channelPartnerUnitsUrl"] = f"/api/listings/properties/public/?project_id={instance.project_id}"

        ret["rera_status"] = instance.rera_status
        ret["reraStatus"] = instance.rera_status
        ret["rera_valid_until"] = instance.rera_valid_until.isoformat() if instance.rera_valid_until else None
        ret["reraValidUntil"] = ret["rera_valid_until"]

        is_admin_or_owner = _is_admin_or_owner_request(self.context, instance)

        if is_admin_or_owner:
            # Admins verifying projects and builders viewing their own projects MUST see submitted RERA data
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None

            ret["is_rera_approved"] = bool(instance.rera_approved)
            ret["isReraApproved"] = bool(instance.rera_approved)
            ret["rera_approved"] = bool(instance.rera_approved)
            ret["rera_badge"] = "RERA Approved" if instance.rera_approved else None
            ret["reraBadge"] = "RERA Approved" if instance.rera_approved else None
            if instance.rera_number and not instance.rera_certificate:
                ret["rera_help_note"] = "An approved RERA certificate document is required to display your RERA number and verified badge on public listings."
            else:
                ret["rera_help_note"] = None
        elif not instance.rera_approved:
            # Public / marketplace view when RERA is not approved or not uploaded: hide all RERA details
            ret["rera_number"] = ""
            ret["reraNumber"] = ""
            ret["rera_certificate_url"] = None
            ret["reraCertificateUrl"] = None
            ret["rera_badge"] = None
            ret["reraBadge"] = None
            ret["is_rera_approved"] = False
            ret["isReraApproved"] = False
            ret["rera_approved"] = False
            ret["rera_help_note"] = None
        else:
            # Public / marketplace view when RERA IS approved
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None
            ret["is_rera_approved"] = True
            ret["isReraApproved"] = True
            ret["rera_approved"] = True
            ret["rera_badge"] = "RERA Approved"
            ret["reraBadge"] = "RERA Approved"
            ret["rera_help_note"] = None
        return ret

    def get_is_rera_approved(self, obj):
        return bool(obj.rera_approved)

    def get_isReraApproved(self, obj):
        return bool(obj.rera_approved)

    def get_rera_approved(self, obj):
        return bool(obj.rera_approved)

    def get_rera_badge(self, obj):
        return obj.rera_badge

    def get_reraBadge(self, obj):
        return obj.rera_badge

    def get_tags(self, obj):
        tags = []
        if obj.rera_approved:
            tags.append("RERA Approved")
        if getattr(obj, "is_featured", False):
            tags.append("Featured")
        return tags

    def get_rera_certificate_url(self, obj):
        cert = getattr(obj, "rera_certificate", None)
        if cert:
            if obj.rera_approved or _is_admin_or_owner_request(self.context, obj):
                req = self.context.get("request")
                try:
                    return req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    return str(cert)
        return None

    def get_builder_profile(self, obj):
        profile = getattr(obj.builder, "builder_profile", None)
        if profile:
            return BuilderProfileSerializer(profile).data

        agent_prof = getattr(obj.builder, "agent_profile", None)
        if agent_prof or getattr(obj.builder, "role", "") == "BUILDER_AGENT":
            agency_name = agent_prof.agency_name if agent_prof else ""
            lic_no = agent_prof.license_number if agent_prof else ""
            exp_yrs = agent_prof.experience_years if agent_prof else 0
            return {
                "user_id": obj.builder.user_id,
                "role": "BUILDER_AGENT",
                "role_label": "Independent Commercial Broker / Channel Partner",
                "company_name": agency_name or obj.builder.name,
                "agency_name": agency_name,
                "agent_name": obj.builder.name,
                "contact_mobile": obj.builder.mobile_number,
                "contact_email": obj.builder.email,
                "license_number": lic_no,
                "broker_license": lic_no,
                "experience_years": exp_yrs,
                "specialization": agent_prof.specialization if agent_prof else [],
                "operating_localities": agent_prof.operating_localities if agent_prof else [],
                "is_verified": getattr(obj.builder, "is_verified", False),
            }

        return {
            "user_id": obj.builder.user_id,
            "company_name": obj.builder.name,
            "contact_mobile": obj.builder.mobile_number,
            "contact_email": obj.builder.email,
        }

    def get_contact_mobile(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_contactMobile(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_builder_phone(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_builderPhone(self, obj):
        return _extract_project_contact(obj)["mobile"]

    def get_whatsapp_number(self, obj):
        return _extract_project_contact(obj)["whatsapp_number"]

    def get_whatsappNumber(self, obj):
        return _extract_project_contact(obj)["whatsapp_number"]

    def get_whatsapp_url(self, obj):
        return _extract_project_contact(obj)["whatsapp_url"]

    def get_whatsappUrl(self, obj):
        return _extract_project_contact(obj)["whatsapp_url"]

    def get_call_url(self, obj):
        return _extract_project_contact(obj)["call_url"]

    def get_callUrl(self, obj):
        return _extract_project_contact(obj)["call_url"]


def _to_snake_case(name):
    if not isinstance(name, str):
        return name
    s1 = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', name)
    return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s1).lower()


def _normalize_builder_project_payload(data, is_update=False, existing_instance=None):
    data_dict = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))

    # Preserve file/item lists for photos & media_images when using MultiValueDict/QueryDict
    if hasattr(data, "getlist"):
        p_list = data.getlist("photos")
        if p_list:
            data_dict["photos"] = p_list
        m_list = data.getlist("media_images")
        if m_list:
            data_dict["media_images"] = m_list

    # Handle stringified lists for photos and media_images
    for mkey in ("photos", "media_images"):
        raw_m = data_dict.get(mkey)
        if isinstance(raw_m, str):
            trimmed = raw_m.strip()
            if trimmed.startswith("["):
                try:
                    import json
                    data_dict[mkey] = json.loads(trimmed)
                except Exception:
                    data_dict[mkey] = [trimmed]
            elif trimmed:
                data_dict[mkey] = [p.strip() for p in trimmed.split(",") if p.strip()]

    # Basic Info
    if "projectName" in data_dict and "project_name" not in data_dict:
        data_dict["project_name"] = str(data_dict["projectName"]).strip()
    if "developerName" in data_dict and "developer_name" not in data_dict:
        data_dict["developer_name"] = str(data_dict["developerName"]).strip()
    if "projectSellType" in data_dict and "project_sell_type" not in data_dict:
        data_dict["project_sell_type"] = str(data_dict["projectSellType"]).strip()

    # Project Type resolution and canonicalization across all possible frontend aliases
    raw_pt = (
        data_dict.get("project_type")
        or data_dict.get("projectType")
        or data_dict.get("property_type")
        or data_dict.get("propertyType")
        or data_dict.get("project_category")
        or data_dict.get("projectCategory")
        or data_dict.get("category")
        or data_dict.get("type")
    )
    if raw_pt:
        pt_clean = str(raw_pt).strip().lower().replace("-", " ").replace("_", " ")
        pt_clean = " ".join(pt_clean.split())
        project_type_map = {
            # Office Space
            "office space": "Office Space",
            "office": "Office Space",
            "offices": "Office Space",
            "office spaces": "Office Space",
            "commercial office": "Office Space",
            "commercial office space": "Office Space",
            "bare shell office": "Office Space",
            "it park": "Office Space",
            "coworking": "Office Space",
            "co working": "Office Space",
            # Commercial
            "commercial": "Commercial",
            "commercials": "Commercial",
            "commercial space": "Commercial",
            "commercial property": "Commercial",
            # Shop
            "shop": "Shop",
            "shops": "Shop",
            "retail": "Shop",
            "retail shop": "Shop",
            "retail shops": "Shop",
            "showroom": "Shop",
            "showrooms": "Shop",
            "commercial shop": "Shop",
            # Warehouse
            "warehouse": "Warehouse",
            "warehouses": "Warehouse",
            "warehousing space": "Warehouse",
            "warehousing spac": "Warehouse",
            "godown": "Warehouse",
            "godowns": "Warehouse",
            "storage": "Warehouse",
            "industrial shed": "Warehouse",
            # Apartment
            "apartment": "Apartment",
            "apartments": "Apartment",
            "flat": "Apartment",
            "flats": "Apartment",
            "multistorey apartment": "Apartment",
            # Villa
            "villa": "Villa",
            "villas": "Villa",
            "bungalow": "Villa",
            "bungalows": "Villa",
            "row house": "Villa",
            "row houses": "Villa",
            # Plotted Scheme
            "plotted scheme": "Plotted Scheme",
            "plotted": "Plotted Scheme",
            "plot": "Plotted Scheme",
            "plots": "Plotted Scheme",
            "residential plot": "Plotted Scheme",
            "residential plots": "Plotted Scheme",
            # Land
            "land": "Land",
            "lands": "Land",
            "commercial plot": "Land",
            "commercial land": "Land",
            "agricultural land": "Land",
            "agriculture land": "Land",
            "farm land": "Land",
            "farmland": "Land",
            "industrial plot": "Land",
            "industrial land": "Land",
            # Mixed Use
            "mixed use": "Mixed Use",
            "mixed": "Mixed Use",
            "mixed use development": "Mixed Use",
            # Township
            "township": "Township",
            "townships": "Township",
            "mega township": "Township",
            "integrated township": "Township",
            # Residential
            "residential": "Residential",
            "house": "Residential",
            "houses": "Residential",
            "independent house": "Residential",
        }
        if pt_clean in project_type_map:
            data_dict["project_type"] = project_type_map[pt_clean]
        else:
            from Builder.models import ProjectType
            matched = False
            for val in ProjectType.values:
                if val.lower() == pt_clean:
                    data_dict["project_type"] = val
                    matched = True
                    break
            if not matched:
                data_dict["project_type"] = str(raw_pt).strip()
    elif not is_update:
        data_dict.setdefault("project_type", "Residential")
    if "reraNumber" in data_dict and "rera_number" not in data_dict:
        data_dict["rera_number"] = str(data_dict["reraNumber"]).strip()
    if "reraCertificate" in data_dict and "rera_certificate" not in data_dict:
        data_dict["rera_certificate"] = data_dict["reraCertificate"]
    if "reraValidUntil" in data_dict and "rera_valid_until" not in data_dict:
        data_dict["rera_valid_until"] = data_dict["reraValidUntil"]
    if "rera_valid_until" in data_dict and isinstance(data_dict["rera_valid_until"], str):
        if data_dict["rera_valid_until"].strip().lower() in ("", "null", "none"):
            data_dict["rera_valid_until"] = None
    if "isReraApproved" in data_dict and "is_rera_approved" not in data_dict:
        val = data_dict["isReraApproved"]
        data_dict["is_rera_approved"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)
    if "rera_certificate" in data_dict and isinstance(data_dict["rera_certificate"], str):
        if data_dict["rera_certificate"].strip().lower() in ("", "null", "none"):
            data_dict["rera_certificate"] = None

    # Launch date normalization (strictly snake_case: launch_date, lunch_date)
    raw_launch = data_dict.get("launch_date") if "launch_date" in data_dict else data_dict.get("lunch_date")
    if raw_launch is not None:
        if isinstance(raw_launch, str):
            clean_launch = raw_launch.strip()
            if not clean_launch or clean_launch.lower() in ("null", "none", "undefined", ""):
                data_dict["launch_date"] = None
            else:
                data_dict["launch_date"] = clean_launch
        elif not raw_launch:
            data_dict["launch_date"] = None
        else:
            data_dict["launch_date"] = raw_launch

    # Possession date normalization (strictly snake_case: expected_possession_date, possession_date)
    raw_poss = data_dict.get("expected_possession_date") if "expected_possession_date" in data_dict else data_dict.get("possession_date")
    if raw_poss is not None:
        if isinstance(raw_poss, str):
            clean_poss = raw_poss.strip()
            if not clean_poss or clean_poss.lower() in ("null", "none", "undefined", ""):
                data_dict["expected_possession_date"] = None
            else:
                data_dict["expected_possession_date"] = clean_poss
        elif not raw_poss:
            data_dict["expected_possession_date"] = None
        else:
            data_dict["expected_possession_date"] = raw_poss

    # Project Status
    raw_status = data_dict.get("projectStatus") or data_dict.get("project_status") or ""
    if raw_status:
        data_dict["project_status"] = str(raw_status).strip()
    elif "project_status" not in data_dict:
        data_dict["project_status"] = "Under Construction"

    # Units and Area
    raw_units = data_dict.get("totalUnits") or data_dict.get("total_units")
    if raw_units is not None:
        try:
            data_dict["total_units"] = int(str(raw_units).strip())
        except (ValueError, TypeError):
            data_dict["total_units"] = 0

    raw_area = data_dict.get("project_area") or data_dict.get("projectArea") or data_dict.get("total_land_area")
    if raw_area is not None and "total_land_area" not in data_dict:
        data_dict["total_land_area"] = str(raw_area).strip()

    raw_towers = data_dict.get("number_of_towers") or data_dict.get("numberOfTowers") or data_dict.get("total_towers")
    if raw_towers is not None:
        try:
            data_dict["total_towers"] = int(str(raw_towers).strip())
        except (ValueError, TypeError):
            data_dict["total_towers"] = 1

    # Price
    raw_price = data_dict.get("price")
    if raw_price is not None:
        clean_p = str(raw_price).replace(",", "").replace("₹", "").strip()
        try:
            p_val = float(clean_p)
            data_dict["price"] = p_val
            if not data_dict.get("min_price") or float(data_dict.get("min_price", 0)) == 0:
                data_dict["min_price"] = p_val
        except (ValueError, TypeError):
            pass

    if "priceNegotiable" in data_dict and "price_negotiable" not in data_dict:
        val = data_dict["priceNegotiable"]
        data_dict["price_negotiable"] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)

    if "videoUrl" in data_dict and "video_url" not in data_dict:
        data_dict["video_url"] = str(data_dict["videoUrl"]).strip()

    if "latitude" in data_dict:
        data_dict["latitude"] = str(data_dict["latitude"]).strip()
    if "longitude" in data_dict:
        data_dict["longitude"] = str(data_dict["longitude"]).strip()

    # Channel partner toggle normalization
    raw_cp = (
        data_dict.get("openForChannelPartners")
        if "openForChannelPartners" in data_dict
        else data_dict.get("open_for_channel_partners")
    )
    if raw_cp is not None:
        data_dict["open_for_channel_partners"] = str(raw_cp).lower() in ("true", "1", "yes") if isinstance(raw_cp, str) else bool(raw_cp)

    # Strictly disable verified tag for builder projects (no physical on-site field visits/OTPs)
    data_dict["request_verified_tag"] = False

    # Amenities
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

    # Location
    if not data_dict.get("full_address"):
        loc = str(data_dict.get("locality") or "").strip()
        lm = str(data_dict.get("landmark") or "").strip()
        ct = str(data_dict.get("city") or "").strip()
        pin = str(data_dict.get("pincode") or "").strip()
        parts = [p for p in [loc, lm, ct] if p]
        addr = ", ".join(parts)
        if pin:
            addr = f"{addr} - {pin}" if addr else pin
        data_dict["full_address"] = addr or ct or "Bhubaneswar"

    # Pack project-type specific fields into specs_payload (strictly snake_case only!)
    spec_field_map = {
        "plot_size": ["plot_size", "plotSize"],
        "plot_size_min": ["plot_size_min", "plotSizeMin"],
        "plot_size_max": ["plot_size_max", "plotSizeMax"],
        "internal_road_width": ["internal_road_width", "internalRoadWidth"],
        "approach_road_width": ["approach_road_width", "approachRoadWidth"],
        "plot_price_per_sqft": ["plot_price_per_sqft", "plotPricePerSqft"],
        "unit_price_per_sqft": ["unit_price_per_sqft", "unitPricePerSqft"],
        "unit_size_min": ["unit_size_min", "unitSizeMin"],
        "unit_size_max": ["unit_size_max", "unitSizeMax"],
        "unit_carpet_area_min": ["unit_carpet_area_min", "unitCarpetAreaMin"],
        "unit_carpet_area_max": ["unit_carpet_area_max", "unitCarpetAreaMax"],
        "has_pent_house": ["has_pent_house", "hasPentHouse"],
        "pent_house_size": ["pent_house_size", "pentHouseSize"],
        "shed_height": ["shed_height", "shedHeight"],
        "facing_direction": ["facing_direction", "facingDirection"],
        "furnishing": ["furnishing"],
        "parking_type": ["parking_type", "parkingType"],
        "age_of_property": ["age_of_property", "ageOfProperty"],
        "bhk": ["bhk"],
        "carpet_area": ["carpet_area", "carpetArea"],
        "built_up_area": ["built_up_area", "builtUpArea"],
        "floor_number": ["floor_number", "floorNumber"],
        "total_floors": ["total_floors", "totalFloors"],
    }

    has_explicit_specs = "specs_payload" in data_dict
    has_spec_fields = any(cand in data_dict for candidate_keys in spec_field_map.values() for cand in candidate_keys)

    if is_update and not has_explicit_specs and not has_spec_fields:
        # Partial update did not provide any spec keys; keep existing instance specs intact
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
                    val = data_dict[cand]
                    if target_key == "has_pent_house":
                        base_specs[target_key] = str(val).lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)
                    else:
                        base_specs[target_key] = val
                    break

        data_dict["specs_payload"] = base_specs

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


class BuilderProjectCreateUpdateSerializer(serializers.ModelSerializer):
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
        model = BuilderProject
        exclude = [
            "project_id",
            "builder",
            "slug",
            "moderation_status",
            "rejection_reason",
            "admin_message",
            "admin_feedback",
            "revision_requested_at",
            "resubmitted_at",
            "approved_at",
            "expires_at",
            "requires_payment",
            "payment_status",
            "selected_plan",
            "selected_plan_name",
            "selected_plan_price",
            "user_subscription",
            "is_active",
            "availability_status",
            "sold_out_at",
            "availability_hold_at",
            "last_availability_check_at",
            "unanswered_availability_checks",
            "request_verified_tag",
        ]

    def to_internal_value(self, data):
        is_update = bool(self.instance)
        normalized = _normalize_builder_project_payload(data, is_update=is_update, existing_instance=self.instance)

        # Builders cannot self-approve RERA; only admin can set is_rera_approved
        request = self.context.get("request")
        user = getattr(request, "user", None)
        user_role = str(getattr(user, "role", "")).upper() if user else ""
        is_admin_user = bool(user and (user.is_superuser or user.is_staff or user_role in ("ADMIN", "STAFF", "SUPERADMIN")))
        if not is_admin_user:
            normalized.pop("is_rera_approved", None)
            normalized.pop("isReraApproved", None)
            # If builder updates rera_certificate, reset approval so admin must re-verify
            if self.instance and "rera_certificate" in normalized:
                new_cert = normalized["rera_certificate"]
                if new_cert != self.instance.rera_certificate:
                    normalized["is_rera_approved"] = False

        # Detect if builder_units was explicitly provided
        has_units = (
            "builder_units" in data
            or "builderUnits" in data
            or "builder_units" in normalized
            or "builderUnits" in normalized
        )
        if has_units:
            raw_units = (
                normalized.get("builder_units")
                or normalized.get("builderUnits")
                or (data.get("builder_units") if hasattr(data, "get") else None)
                or (data.get("builderUnits") if hasattr(data, "get") else None)
            )
            if isinstance(raw_units, str):
                try:
                    import json
                    raw_units = json.loads(raw_units)
                except Exception:
                    raw_units = []
            self._raw_builder_units = raw_units if isinstance(raw_units, list) else []
        else:
            self._raw_builder_units = None

        return super().to_internal_value(normalized)

    def validate_rera_certificate(self, value):
        if not value:
            return value
        if hasattr(value, "size"):
            max_size = 5 * 1024 * 1024  # 5MB limit
            if value.size > max_size:
                raise serializers.ValidationError("RERA certificate file size cannot exceed 5MB.")
            allowed_exts = (".pdf", ".jpg", ".jpeg", ".png", ".webp")
            fname = getattr(value, "name", "").lower()
            if not any(fname.endswith(ext) for ext in allowed_exts):
                raise serializers.ValidationError(
                    "Only PDF, JPG, JPEG, PNG, and WebP files are allowed for RERA certificate."
                )
        return value

    def validate(self, data):
        errors = {}
        if not self.partial:
            if not data.get("project_name"):
                errors["project_name"] = "This field is required."
            if not data.get("city"):
                errors["city"] = "This field is required."

        min_p = data.get("min_price", getattr(self.instance, "min_price", None))
        max_p = data.get("max_price", getattr(self.instance, "max_price", None))
        if min_p is not None and max_p is not None and min_p and max_p and min_p > max_p:
            errors["max_price"] = "Maximum price cannot be less than minimum price."

        l_date = data.get("launch_date", getattr(self.instance, "launch_date", None))
        p_date = data.get("expected_possession_date", getattr(self.instance, "expected_possession_date", None))
        if l_date and p_date and l_date > p_date:
            errors["expected_possession_date"] = "Expected possession date cannot be earlier than launch date."

        t_units = data.get("total_units", getattr(self.instance, "total_units", None))
        a_units = data.get("available_units", getattr(self.instance, "available_units", None))
        if t_units is not None and a_units is not None and t_units and a_units and a_units > t_units:
            errors["available_units"] = "Available units cannot exceed total units."

        if errors:
            raise serializers.ValidationError(errors)
        return data

    def _create_unit_configurations(self, project, unit_list):
        if not unit_list:
            return
        request = getattr(self, "context", {}).get("request") if getattr(self, "context", None) else None
        files = getattr(request, "FILES", None)

        # Collect any sequential plan files uploaded in request.FILES
        seq_plan_files = []
        if files:
            for k in ("plan_upload", "planUpload", "floor_plans", "floor_plan", "plans"):
                seq_plan_files.extend(files.getlist(k))

        seq_idx = 0

        for unit_idx, unit in enumerate(unit_list):
            if not isinstance(unit, dict):
                continue

            # Normalize unit dict to pure snake_case for specs_payload
            normalized_unit = {}
            for k, v in unit.items():
                normalized_unit[_to_snake_case(k)] = v

            # Unit-level floor plan file / URL
            unit_fp = None
            if files:
                for k in (
                    f"builder_units_{unit_idx}_floor_plan_image",
                    f"builder_units_{unit_idx}_floor_plan",
                    f"builder_units[{unit_idx}][floor_plan_image]",
                    f"builder_units[{unit_idx}][floor_plan]",
                    f"floor_plan_image_{unit_idx}",
                    f"floor_plan_{unit_idx}",
                ):
                    if files.get(k):
                        unit_fp = files.get(k)
                        break

            if not unit_fp:
                raw_fp = normalized_unit.get("floor_plan_image") or normalized_unit.get("floor_plan")
                if raw_fp:
                    if hasattr(raw_fp, "read") or hasattr(raw_fp, "chunks"):
                        unit_fp = raw_fp
                    elif isinstance(raw_fp, str) and (raw_fp.startswith("data:") or raw_fp.startswith("http://") or raw_fp.startswith("https://") or raw_fp.startswith("/")):
                        saved_url = _save_plan_file_to_storage(raw_fp, project.project_id)
                        if saved_url:
                            normalized_unit["floor_plan_image"] = saved_url
                            normalized_unit["floor_plan_url"] = saved_url

            # Normalize sub_types strictly in snake_case
            raw_subs = normalized_unit.get("sub_types") or normalized_unit.get("subtypes") or []
            if isinstance(raw_subs, str):
                try:
                    raw_subs = json.loads(raw_subs)
                except Exception:
                    raw_subs = []

            cleaned_subs = []
            if isinstance(raw_subs, list):
                for sub_idx, sub in enumerate(raw_subs):
                    if not isinstance(sub, dict):
                        continue
                    st_name = str(sub.get("sub_type") or sub.get("subType") or sub.get("name") or "").strip()
                    c_area = str(sub.get("carpet_area") or sub.get("carpetArea") or "").strip()
                    b_area = str(
                        sub.get("built_up_area")
                        or sub.get("builtUpArea")
                        or sub.get("builduparea")
                        or sub.get("builtup_area")
                        or ""
                    ).strip()

                    # Find plan file in request.FILES for this subtype
                    matched_file = None
                    if files:
                        for k in (
                            f"builder_units_{unit_idx}_sub_types_{sub_idx}_plan_upload",
                            f"builder_units_{unit_idx}_sub_types_{sub_idx}_planUpload",
                            f"builder_units_{unit_idx}_sub_types_{sub_idx}_plan",
                            f"builder_units[{unit_idx}][sub_types][{sub_idx}][plan_upload]",
                            f"builder_units[{unit_idx}][sub_types][{sub_idx}][planUpload]",
                            f"builder_units[{unit_idx}][sub_types][{sub_idx}][plan]",
                            f"plan_upload_{unit_idx}_{sub_idx}",
                            f"planUpload_{unit_idx}_{sub_idx}",
                            f"plan_{unit_idx}_{sub_idx}",
                            f"sub_types_{sub_idx}_plan_upload",
                        ):
                            if files.get(k):
                                matched_file = files.get(k)
                                break

                    raw_p = (
                        sub.get("plan_upload")
                        or sub.get("planUpload")
                        or sub.get("plan_url")
                        or sub.get("planUrl")
                        or sub.get("floor_plan")
                        or sub.get("floorPlan")
                        or sub.get("plans")
                        or sub.get("plan")
                    )

                    plan_url_res = ""
                    if matched_file:
                        plan_url_res = _save_plan_file_to_storage(matched_file, project.project_id)
                    elif raw_p:
                        if isinstance(raw_p, list) and raw_p:
                            urls = []
                            for item in raw_p:
                                u = _save_plan_file_to_storage(item, project.project_id)
                                if u:
                                    urls.append(u)
                            plan_url_res = urls if len(urls) > 1 else (urls[0] if urls else "")
                        else:
                            plan_url_res = _save_plan_file_to_storage(raw_p, project.project_id)
                    elif seq_idx < len(seq_plan_files):
                        plan_url_res = _save_plan_file_to_storage(seq_plan_files[seq_idx], project.project_id)
                        seq_idx += 1

                    primary_url = plan_url_res if isinstance(plan_url_res, str) else (plan_url_res[0] if plan_url_res else "")

                    clean_st = {
                        "sub_type": st_name,
                        "carpet_area": c_area,
                        "built_up_area": b_area,
                        "plan_upload": plan_url_res,
                        "plan_url": primary_url,
                    }
                    for sk, sv in sub.items():
                        sk_snake = _to_snake_case(sk)
                        if sk_snake not in clean_st and sk_snake not in ("subtype", "carpetarea", "builtuparea", "planupload", "planurl"):
                            clean_st[sk_snake] = sv
                    cleaned_subs.append(clean_st)

            normalized_unit["sub_types"] = cleaned_subs
            # Purge any camelCase keys from normalized_unit
            for k in list(normalized_unit.keys()):
                if any(c.isupper() for c in k):
                    del normalized_unit[k]

            u_types = normalized_unit.get("unit_type") or []
            if isinstance(u_types, list):
                bhk_str = ", ".join(str(x) for x in u_types if x)
            else:
                bhk_str = str(u_types)

            c_min = str(normalized_unit.get("carpet_area_min") or "").strip()
            c_max = str(normalized_unit.get("carpet_area_max") or "").strip()
            carpet_str = f"{c_min} - {c_max} sqft" if (c_min and c_max) else (c_min or c_max or str(normalized_unit.get("carpet_area") or ""))

            b_min = str(normalized_unit.get("built_up_area_min") or "").strip()
            b_max = str(normalized_unit.get("built_up_area_max") or "").strip()
            built_str = f"{b_min} - {b_max} sqft" if (b_min and b_max) else (b_min or b_max or str(normalized_unit.get("built_up_area") or ""))

            price_val = 0.00
            try:
                raw_p = str(
                    normalized_unit.get("price")
                    or normalized_unit.get("price_per_sqft")
                    or 0
                ).replace(",", "").replace("₹", "").strip()
                price_val = float(raw_p)
            except (ValueError, TypeError):
                price_val = 0.00

            floor_val = str(normalized_unit.get("floor_number") or "1").strip()
            config_name = f"{bhk_str or 'Unit Config'} - Floor {floor_val}".strip(" -")

            config_kwargs = {
                "project": project,
                "config_name": config_name,
                "bhk_type": bhk_str or "Standard",
                "super_builtup_area": built_str,
                "carpet_area": carpet_str,
                "starting_price": price_val,
                "specs_payload": normalized_unit,
            }
            if unit_fp and (hasattr(unit_fp, "read") or hasattr(unit_fp, "chunks")):
                config_kwargs["floor_plan_image"] = unit_fp

            ProjectUnitConfiguration.objects.create(**config_kwargs)

    def create(self, validated_data):
        validated_data.pop("media_images", None)
        validated_data.pop("photos", None)
        project = super().create(validated_data)

        # Automatically create ProjectUnitConfiguration records from builder_units array
        if getattr(self, "_raw_builder_units", None):
            self._create_unit_configurations(project, self._raw_builder_units)

        return project

    def update(self, instance, validated_data):
        validated_data.pop("media_images", None)
        validated_data.pop("photos", None)
        project = super().update(instance, validated_data)

        # Update ProjectUnitConfiguration records if builder_units was explicitly provided
        if getattr(self, "_raw_builder_units", None) is not None:
            ProjectUnitConfiguration.objects.filter(project=project).delete()
            self._create_unit_configurations(project, self._raw_builder_units)

        return project


def get_cobroking_eligible_projects(user):
    """Return BuilderProjects created by the user or tagged with an approved BuilderAgent unit."""
    if not user or not getattr(user, "is_authenticated", False):
        return BuilderProject.objects.none()
    q = Q(builder=user)
    user_id = getattr(user, "user_id", None)
    if user_id:
        q |= Q(
            property_listings__user=user_id,
            property_listings__builder_approval_status="approved",
        )
    return BuilderProject.objects.filter(q).distinct().order_by("-created_at")


def get_cobroking_eligible_properties(user):
    """Return available PropertyListings created by the user (excluding sold/rented)."""
    from Listings.models import PropertyAvailabilityStatus, PropertyListing

    if not user or not getattr(user, "is_authenticated", False):
        return PropertyListing.objects.none()
    user_id = getattr(user, "user_id", None)
    if not user_id:
        return PropertyListing.objects.none()
    return (
        PropertyListing.objects.filter(user=user_id)
        .exclude(
            availability_status__in=[
                PropertyAvailabilityStatus.SOLD,
                PropertyAvailabilityStatus.RENTED,
            ]
        )
        .order_by("-created_at")
    )


class CoBrokingProjectSerializer(serializers.ModelSerializer):
    initiator_name = serializers.CharField(source="initiator.name", read_only=True)
    initiator_role = serializers.CharField(source="initiator.role", read_only=True)
    name = serializers.CharField(source="contact_person", read_only=True)
    email = serializers.EmailField(source="contact_email", read_only=True)
    mobile_number = serializers.CharField(source="contact_mobile", read_only=True)
    selection_type = serializers.SerializerMethodField()
    builder_project_name = serializers.CharField(source="builder_project.project_name", read_only=True)
    builder_project_code = serializers.CharField(source="builder_project.project_id", read_only=True)
    property_listing_title = serializers.CharField(source="property_listing.listing_title", read_only=True)
    property_listing_code = serializers.CharField(source="property_listing.listing_id", read_only=True)

    class Meta:
        model = CoBrokingProject
        fields = "__all__"
        read_only_fields = [
            "id",
            "initiator",
            "status",
            "admin_notes",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "contact_person": {"required": True, "allow_blank": False},
            "contact_email": {"required": True, "allow_blank": False},
            "contact_mobile": {"required": True, "allow_blank": False},
            "project_name": {"required": False, "allow_blank": True},
            "city": {"required": False, "allow_blank": True},
        }

    def get_selection_type(self, obj):
        if obj.builder_project_id:
            return "project"
        if obj.property_listing_id:
            return "property"
        return None

    def to_internal_value(self, data):
        data = dict(data)

        # Normalize simplified form field aliases
        if not data.get("contact_person"):
            if data.get("name"):
                data["contact_person"] = data["name"]
            elif data.get("fullName"):
                data["contact_person"] = data["fullName"]

        if not data.get("contact_email") and data.get("email"):
            data["contact_email"] = data["email"]

        if not data.get("contact_mobile"):
            for key in ("mobile_number", "mobileNumber", "mobile", "phone"):
                if data.get(key):
                    data["contact_mobile"] = data[key]
                    break

        # Normalize unified select value: "property:<id>", numeric id, or {"type": "property", "id": ...}
        selection = data.get("selection") or data.get("target") or data.get("item")
        if selection and not data.get("property_listing") and not data.get("builder_project"):
            if isinstance(selection, dict):
                sel_type = str(selection.get("type") or "property").strip().lower()
                sel_id = selection.get("id")
                if sel_type == "project" and sel_id is not None:
                    data["builder_project"] = sel_id
                elif sel_id is not None:
                    data["property_listing"] = sel_id
            elif isinstance(selection, str) and ":" in selection:
                sel_type, sel_id = selection.split(":", 1)
                sel_type = sel_type.strip().lower()
                sel_id = sel_id.strip()
                if sel_type == "project" and sel_id:
                    data["builder_project"] = sel_id
                elif sel_type == "property" and sel_id:
                    data["property_listing"] = sel_id
            elif str(selection).strip().isdigit():
                data["property_listing"] = str(selection).strip()

        # Support camelCase foreign key aliases
        if not data.get("builder_project") and data.get("builderProject"):
            data["builder_project"] = data["builderProject"]
        if not data.get("property_listing") and data.get("propertyListing"):
            data["property_listing"] = data["propertyListing"]

        return super().to_internal_value(data)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        bp = attrs.get("builder_project")
        prop = attrs.get("property_listing")

        if bp:
            raise serializers.ValidationError(
                {"selection": "Only existing properties created by you can be selected for co-broking."}
            )
        if not prop:
            raise serializers.ValidationError(
                {"selection": "Please select an existing property."}
            )

        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        if not user or not user.is_authenticated:
            raise serializers.ValidationError("Authentication is required.")

        if not get_cobroking_eligible_properties(user).filter(pk=prop.pk).exists():
            raise serializers.ValidationError(
                {"property_listing": "You can only select properties created by you."}
            )
        dup_qs = CoBrokingProject.objects.filter(
            initiator=user,
            property_listing=prop,
            status__in=["pending", "under_review", "approved"],
        )
        if dup_qs.exists():
            raise serializers.ValidationError(
                {"property_listing": "You already have an active or approved co-broking request for this property."}
            )
        attrs["project_name"] = prop.listing_title
        attrs["city"] = prop.city or ""

        if not attrs.get("company_name"):
            attrs["company_name"] = attrs.get("contact_person", "")

        return attrs


class CoBrokingStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["pending", "under_review", "approved", "rejected", "withdrawn"])
    admin_notes = serializers.CharField(required=False, allow_blank=True)


class BuilderLeadSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.project_name", read_only=True)
    project_id = serializers.CharField(source="project.project_id", read_only=True)
    builder_name = serializers.CharField(source="builder.name", read_only=True)
    builder_id = serializers.CharField(source="builder.user_id", read_only=True)

    class Meta:
        model = BuilderLead
        fields = "__all__"
        read_only_fields = ["id", "buyer", "created_at", "updated_at"]


class BuilderLeadCreateSerializer(serializers.ModelSerializer):
    builder = serializers.PrimaryKeyRelatedField(queryset=Admin.objects.all(), required=False, allow_null=True)
    builderId = serializers.CharField(required=False, write_only=True)
    builder_id = serializers.CharField(required=False, write_only=True)
    developer_id = serializers.CharField(required=False, write_only=True)
    projectId = serializers.CharField(required=False, write_only=True)
    project_id = serializers.CharField(required=False, write_only=True)
    fullName = serializers.CharField(required=False, write_only=True)
    buyerName = serializers.CharField(required=False, write_only=True)
    phone = serializers.CharField(required=False, write_only=True)
    phoneNumber = serializers.CharField(required=False, write_only=True)
    contactNumber = serializers.CharField(required=False, write_only=True)
    preferredBhk = serializers.CharField(required=False, write_only=True)
    bhk = serializers.CharField(required=False, write_only=True)
    unitConfig = serializers.CharField(required=False, write_only=True)
    unitConfigId = serializers.CharField(required=False, write_only=True)
    contactType = serializers.CharField(required=False, write_only=True)
    contact_type = serializers.CharField(required=False, write_only=True)
    source = serializers.CharField(required=False, write_only=True)
    leadSource = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = BuilderLead
        fields = [
            "builder", "project", "unit_config", "name", "mobile", "email",
            "preferred_bhk", "budget", "message",
            # Write aliases
            "builderId", "builder_id", "developer_id",
            "projectId", "project_id", "fullName", "buyerName",
            "phone", "phoneNumber", "contactNumber",
            "preferredBhk", "bhk", "unitConfig", "unitConfigId",
            "contactType", "contact_type", "source", "leadSource",
        ]
        extra_kwargs = {
            "name": {"required": False},
            "mobile": {"required": False},
            "builder": {"required": False, "allow_null": True},
            "project": {"required": False, "allow_null": True},
            "unit_config": {"required": False, "allow_null": True},
            "email": {"required": False, "allow_blank": True},
            "preferred_bhk": {"required": False, "allow_blank": True},
            "budget": {"required": False, "allow_null": True},
            "message": {"required": False, "allow_blank": True},
        }

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)

        # 1. Map project
        raw_proj = (
            mutable_data.get("project")
            or mutable_data.get("projectId")
            or mutable_data.get("project_id")
            or mutable_data.get("listing_id")
            or mutable_data.get("listingId")
        )
        if raw_proj:
            proj_obj = None
            if isinstance(raw_proj, BuilderProject):
                proj_obj = raw_proj
            elif str(raw_proj).isdigit():
                proj_obj = BuilderProject.objects.filter(pk=int(raw_proj)).first()
            if not proj_obj:
                proj_obj = BuilderProject.objects.filter(project_id__iexact=str(raw_proj).strip()).first()
            if not proj_obj:
                proj_obj = BuilderProject.objects.filter(slug__iexact=str(raw_proj).strip()).first()
            if not proj_obj:
                proj_obj = BuilderProject.objects.filter(project_name__iexact=str(raw_proj).strip()).first()
            if proj_obj:
                mutable_data["project"] = proj_obj.id
                mutable_data["builder"] = proj_obj.builder_id
            else:
                raise serializers.ValidationError({"project": "Project not found or invalid."})

        # 2. Map direct builder if no project or direct developer inquiry
        if not mutable_data.get("builder"):
            raw_b = (
                mutable_data.get("builder")
                or mutable_data.get("builder_id")
                or mutable_data.get("builderId")
                or mutable_data.get("developer_id")
                or mutable_data.get("developer")
            )
            if raw_b:
                b_user = None
                if isinstance(raw_b, Admin):
                    b_user = raw_b
                elif str(raw_b).isdigit():
                    b_user = Admin.objects.filter(pk=int(raw_b)).first()
                if not b_user:
                    b_user = Admin.objects.filter(user_id__iexact=str(raw_b).strip()).first()
                if not b_user:
                    b_user = Admin.objects.filter(email__iexact=str(raw_b).strip()).first()
                if b_user:
                    mutable_data["builder"] = b_user.id

        # 3. Map unit config
        raw_config = mutable_data.get("unit_config") or mutable_data.get("unitConfig") or mutable_data.get("unitConfigId")
        if raw_config:
            if str(raw_config).isdigit():
                mutable_data["unit_config"] = int(raw_config)
            else:
                config_obj = ProjectUnitConfiguration.objects.filter(bhk_type=str(raw_config)).first()
                if config_obj:
                    mutable_data["unit_config"] = config_obj.id

        # 4. Map name
        raw_name = mutable_data.get("name") or mutable_data.get("fullName") or mutable_data.get("buyerName")
        req = self.context.get("request")
        if not raw_name and req and req.user and req.user.is_authenticated:
            raw_name = getattr(req.user, "name", None) or "Prospective Buyer"
        mutable_data["name"] = raw_name or "Interested Buyer"

        # 5. Map mobile
        raw_mobile = (
            mutable_data.get("mobile")
            or mutable_data.get("phone")
            or mutable_data.get("phoneNumber")
            or mutable_data.get("contactNumber")
        )
        if not raw_mobile and req and req.user and req.user.is_authenticated:
            raw_mobile = getattr(req.user, "mobile_number", None)
        if raw_mobile:
            mutable_data["mobile"] = str(raw_mobile).strip().replace(" ", "").replace("-", "")
        else:
            mutable_data["mobile"] = "9999999999"

        # 6. Map preferred BHK
        raw_bhk = mutable_data.get("preferred_bhk") or mutable_data.get("preferredBhk") or mutable_data.get("bhk")
        if raw_bhk:
            mutable_data["preferred_bhk"] = raw_bhk

        # 7. Default message if empty
        if not mutable_data.get("message"):
            mutable_data["message"] = "I am interested in this project and would like more information."

        # 8. Map contactType / source into notes
        raw_contact_type = (
            mutable_data.get("contact_type")
            or mutable_data.get("contactType")
            or mutable_data.get("source")
            or mutable_data.get("leadSource")
        )
        if raw_contact_type:
            prefix = f"[Contact via {str(raw_contact_type).upper()}]"
            existing_notes = mutable_data.get("notes", "")
            mutable_data["notes"] = f"{prefix} {existing_notes}".strip()

        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        proj = attrs.get("project")
        if proj:
            if not attrs.get("builder"):
                attrs["builder"] = proj.builder
            req = self.context.get("request")
            user = req.user if req and req.user and req.user.is_authenticated else None
            is_privileged = user and ((user.role == "ADMIN") or (proj.builder == user))
            if not is_privileged:
                proj_avail = getattr(proj, "availability_status", "available")
                if proj_avail == "sold_out":
                    raise serializers.ValidationError({"project": "This project has been marked as sold out. Inquiries are closed."})
                if proj_avail == "on_hold":
                    raise serializers.ValidationError({"project": "Inquiries are temporarily paused as this project is on temporary hold."})
                if not getattr(proj, "is_active", False) or getattr(proj, "moderation_status", "pending") != "approved":
                    raise serializers.ValidationError({"project": "Inquiries are closed as this project is pending approval or inactive."})
        return attrs

    def create(self, validated_data):
        valid_fields = {f.name for f in BuilderLead._meta.get_fields()}
        clean_data = {k: v for k, v in validated_data.items() if k in valid_fields}
        return super().create(clean_data)


class BuilderLeadUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuilderLead
        fields = ["status", "assigned_agent", "notes"]


class BuilderProjectSnippetSerializer(serializers.ModelSerializer):
    """
    Compact project card for a developer's portfolio on the showcase page.
    Strictly excludes: rera_number, rating, reviews_count.
    """
    id = serializers.CharField(source="project_id")
    title = serializers.CharField(source="project_name")
    cover_image = serializers.SerializerMethodField()
    price_display = serializers.SerializerMethodField()
    is_rera_approved = serializers.SerializerMethodField()
    rera_badge = serializers.SerializerMethodField()
    tags = serializers.SerializerMethodField()

    class Meta:
        model = BuilderProject
        fields = [
            "id",
            "project_id",
            "title",
            "project_name",
            "slug",
            "project_type",
            "project_status",
            "price",
            "min_price",
            "max_price",
            "price_display",
            "is_rera_approved",
            "rera_badge",
            "tags",
            "city",
            "locality",
            "full_address",
            "total_land_area",
            "total_units",
            "available_units",
            "launch_date",
            "expected_possession_date",
            "cover_image",
            "is_featured",
            "created_at",
        ]

    def get_is_rera_approved(self, obj):
        return bool(obj.rera_approved)

    def get_rera_badge(self, obj):
        return obj.rera_badge

    def get_tags(self, obj):
        tags = []
        if obj.rera_approved:
            tags.append("RERA Approved")
        if getattr(obj, "is_featured", False):
            tags.append("Featured")
        return tags

    def get_cover_image(self, obj):
        media = obj.media_files.filter(is_cover=True).first() or obj.media_files.first()
        if media and media.image:
            req = self.context.get("request")
            try:
                return req.build_absolute_uri(media.image.url) if req else media.image.url
            except Exception:
                return str(media.image)
        return ""

    def get_price_display(self, obj):
        min_p = float(obj.min_price or obj.price or 0)
        max_p = float(obj.max_price or 0)
        def fmt(num):
            if num >= 10000000:
                return f"₹{num/10000000:.2f} Cr"
            elif num >= 100000:
                return f"₹{num/100000:.1f} Lakh"
            elif num > 0:
                return f"₹{num:,.0f}"
            return ""

        if min_p > 0 and max_p > min_p:
            return f"{fmt(min_p)} - {fmt(max_p)}"
        elif min_p > 0:
            return f"From {fmt(min_p)}"
        return "Price on Request"

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        l_date = ret.get("launch_date")
        ret["lunch_date"] = l_date
        p_date = ret.get("expected_possession_date")
        ret["possession_date"] = p_date

        # Channel Partner / Tagged Agent Units
        active_partner_listings = instance.property_listings.filter(
            is_active=True,
            moderation_status="approved",
            builder_approval_status="approved",
        )
        ret["channel_partner_units_count"] = active_partner_listings.count()
        ret["channelPartnerUnitsCount"] = ret["channel_partner_units_count"]
        ret["channel_partner_units_url"] = f"/api/listings/properties/public/?project_id={instance.project_id}"
        ret["channelPartnerUnitsUrl"] = f"/api/listings/properties/public/?project_id={instance.project_id}"

        ret["rera_status"] = instance.rera_status
        ret["reraStatus"] = instance.rera_status
        ret["rera_valid_until"] = instance.rera_valid_until.isoformat() if instance.rera_valid_until else None
        ret["reraValidUntil"] = ret["rera_valid_until"]

        is_admin_or_owner = _is_admin_or_owner_request(self.context, instance)

        if is_admin_or_owner:
            # Admins verifying projects and builders viewing their own projects MUST see submitted RERA data
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None

            ret["is_rera_approved"] = bool(instance.rera_approved)
            ret["isReraApproved"] = bool(instance.rera_approved)
            ret["rera_approved"] = bool(instance.rera_approved)
            ret["rera_badge"] = "RERA Approved" if instance.rera_approved else None
            ret["reraBadge"] = "RERA Approved" if instance.rera_approved else None
            if instance.rera_number and not instance.rera_certificate:
                ret["rera_help_note"] = "An approved RERA certificate document is required to display your RERA number and verified badge on public listings."
            else:
                ret["rera_help_note"] = None
        elif not instance.rera_approved:
            # Public / marketplace view when RERA is not approved or not uploaded: hide all RERA details
            ret["rera_number"] = ""
            ret["reraNumber"] = ""
            ret["rera_certificate_url"] = None
            ret["reraCertificateUrl"] = None
            ret["rera_badge"] = None
            ret["reraBadge"] = None
            ret["is_rera_approved"] = False
            ret["isReraApproved"] = False
            ret["rera_approved"] = False
            ret["rera_help_note"] = None
        else:
            # Public / marketplace view when RERA IS approved
            ret["rera_number"] = instance.rera_number or ""
            ret["reraNumber"] = instance.rera_number or ""
            cert = getattr(instance, "rera_certificate", None)
            if cert:
                req = self.context.get("request")
                try:
                    cert_url = req.build_absolute_uri(cert.url) if req else cert.url
                except Exception:
                    cert_url = str(cert)
                ret["rera_certificate_url"] = cert_url
                ret["reraCertificateUrl"] = cert_url
            else:
                ret["rera_certificate_url"] = None
                ret["reraCertificateUrl"] = None
            ret["is_rera_approved"] = True
            ret["isReraApproved"] = True
            ret["rera_approved"] = True
            ret["rera_badge"] = "RERA Approved"
            ret["reraBadge"] = "RERA Approved"
            ret["rera_help_note"] = None
        return ret


class TopBuilderCardSerializer(serializers.Serializer):
    """
    Lightweight, high-impact card for India's Top Real Estate Builders on the Buyer Home Page.
    Strictly excludes: rating, reviews_count, rera_number.
    """
    id = serializers.IntegerField(source="pk")
    user_id = serializers.CharField(source="user.user_id", default="")
    company_name = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    experience_years = serializers.IntegerField(default=0)
    established_year = serializers.IntegerField(default=None, allow_null=True)
    city = serializers.SerializerMethodField()
    state = serializers.CharField(default="")
    operating_cities = serializers.SerializerMethodField()
    total_projects = serializers.SerializerMethodField()
    ongoing_projects = serializers.SerializerMethodField()
    completed_projects = serializers.SerializerMethodField()
    starting_price = serializers.SerializerMethodField()
    is_verified = serializers.SerializerMethodField()
    is_top_builder = serializers.SerializerMethodField()
    badges = serializers.SerializerMethodField()
    company_initials = serializers.SerializerMethodField()
    about = serializers.CharField(default="")

    def get_company_initials(self, obj):
        name = self.get_company_name(obj) or "Developer"
        parts = [p[0].upper() for p in name.split() if p]
        return "".join(parts[:2]) or "BL" 

    def get_company_name(self, obj):
        return obj.company_name or getattr(obj.user, "name", "") or "Developer"

    def get_city(self, obj):
        return obj.city or getattr(obj.user, "city", "") or ""

    def get_is_verified(self, obj):
        return bool(obj.is_verified or getattr(obj.user, "is_verified", False))

    def _check_is_top_builder(self, obj):
        if getattr(obj, "is_top_builder", False):
            return True
        # Dynamic qualification: has active approved projects or buyer interactions
        live_count = getattr(obj, "live_projects_count", None)
        if live_count is None:
            live_count = BuilderProject.objects.filter(
                builder=obj.user, is_active=True, moderation_status="approved"
            ).count()
        if live_count > 0:
            return True
        inquiries = getattr(obj, "inquiries_count", None)
        if inquiries is not None and inquiries >= 2:
            return True
        track_record = (getattr(obj, "total_projects_completed", 0) or 0) + (getattr(obj, "ongoing_projects_count", 0) or 0)
        return track_record >= 3

    def get_is_top_builder(self, obj):
        return self._check_is_top_builder(obj)

    def get_logo(self, obj):
        req = self.context.get("request")
        if obj.logo:
            try:
                return req.build_absolute_uri(obj.logo.url) if req else obj.logo.url
            except Exception:
                return str(obj.logo)
        return ""

    def get_cover_image(self, obj):
        req = self.context.get("request")
        if obj.cover_image:
            try:
                return req.build_absolute_uri(obj.cover_image.url) if req else obj.cover_image.url
            except Exception:
                return str(obj.cover_image)
        return ""

    def get_operating_cities(self, obj):
        if obj.operating_cities and isinstance(obj.operating_cities, list):
            return obj.operating_cities
        cities = []
        if obj.city:
            cities.append(obj.city)
        proj_cities = list(BuilderProject.objects.filter(builder=obj.user, is_active=True).values_list("city", flat=True).distinct())
        for c in proj_cities:
            if c and c not in cities:
                cities.append(c)
        return cities or ["Bhubaneswar"]

    def get_total_projects(self, obj):
        live_count = getattr(obj, "live_projects_count", None)
        if live_count is not None:
            return max(live_count, (obj.total_projects_completed or 0) + (obj.ongoing_projects_count or 0))
        live_count = BuilderProject.objects.filter(builder=obj.user, is_active=True, moderation_status="approved").count()
        return max(live_count, (obj.total_projects_completed or 0) + (obj.ongoing_projects_count or 0))

    def get_ongoing_projects(self, obj):
        count = getattr(obj, "ongoing_projects_count_annotated", None)
        if count is not None:
            return count or (obj.ongoing_projects_count or 0)
        count = BuilderProject.objects.filter(
            builder=obj.user,
            is_active=True,
            moderation_status="approved",
            project_status__in=["Under Construction", "Upcoming", "New Launch", "Under Construction / Ongoing", "Upcoming / New Launch"]
        ).count()
        return count or (obj.ongoing_projects_count or 0)

    def get_completed_projects(self, obj):
        count = getattr(obj, "completed_projects_count_annotated", None)
        if count is not None:
            return count or (obj.total_projects_completed or 0)
        count = BuilderProject.objects.filter(
            builder=obj.user,
            is_active=True,
            moderation_status="approved",
            project_status__in=["Ready to Move", "Completed"]
        ).count()
        return count or (obj.total_projects_completed or 0)

    def get_starting_price(self, obj):
        p = getattr(obj, "lowest_min_price", None) or getattr(obj, "lowest_price", None)
        if p is not None and p > 0:
            num = float(p)
            if num >= 10000000:
                return f"\u20b9{num/10000000:.2f} Cr".encode().decode('unicode_escape')
            elif num >= 100000:
                return f"\u20b9{num/100000:.1f} Lakh".encode().decode('unicode_escape')
            return f"\u20b9{num:,.0f}".encode().decode('unicode_escape')

        lowest = BuilderProject.objects.filter(
            builder=obj.user,
            is_active=True,
            moderation_status="approved",
            min_price__gt=0
        ).order_by("min_price").first()

        if lowest and lowest.min_price:
            num = float(lowest.min_price)
            if num >= 10000000:
                return f"\u20b9{num/10000000:.2f} Cr".encode().decode('unicode_escape')
            elif num >= 100000:
                return f"\u20b9{num/100000:.1f} Lakh".encode().decode('unicode_escape')
            return f"\u20b9{num:,.0f}".encode().decode('unicode_escape')

        lowest_p = BuilderProject.objects.filter(
            builder=obj.user,
            is_active=True,
            moderation_status="approved",
            price__gt=0
        ).order_by("price").first()

        if lowest_p and lowest_p.price:
            num = float(lowest_p.price)
            if num >= 10000000:
                return f"\u20b9{num/10000000:.2f} Cr".encode().decode('unicode_escape')
            elif num >= 100000:
                return f"\u20b9{num/100000:.1f} Lakh".encode().decode('unicode_escape')
            return f"\u20b9{num:,.0f}".encode().decode('unicode_escape')

        return "Price on Request"


    def get_badges(self, obj):
        badges = []
        if obj.is_verified or getattr(obj.user, "is_verified", False):
            badges.append("Verified Developer")
        if self._check_is_top_builder(obj):
            badges.append("Top Builder")
        return badges


class BuilderDetailSerializer(TopBuilderCardSerializer):
    """
    Deep profile detail view of a single Developer with live project inventory.
    Strictly excludes: rating, reviews_count, rera_number.
    """
    address = serializers.CharField(default="")
    website = serializers.CharField(default="")
    contact_person = serializers.CharField(default="")
    contact_email = serializers.EmailField(default="")
    contact_mobile = serializers.CharField(default="")
    projects_summary = serializers.SerializerMethodField()
    projects = serializers.SerializerMethodField()

    def get_projects_summary(self, obj):
        qs = BuilderProject.objects.filter(builder=obj.user, is_active=True, moderation_status="approved")
        return {
            "all": qs.count(),
            "ongoing": qs.filter(project_status__in=["Under Construction", "Under Construction / Ongoing"]).count(),
            "upcoming": qs.filter(project_status__in=["Upcoming", "New Launch", "Upcoming / New Launch"]).count(),
            "ready_to_move": qs.filter(project_status__in=["Ready to Move"]).count(),
            "completed": qs.filter(project_status__in=["Completed"]).count(),
        }

    def get_projects(self, obj):
        qs = BuilderProject.objects.filter(
            builder=obj.user,
            is_active=True,
            moderation_status="approved"
        ).prefetch_related("media_files").order_by("-is_featured", "-created_at")
        req = self.context.get("request")
        return BuilderProjectSnippetSerializer(qs, many=True, context={"request": req}).data


class BuilderDirectContactSerializer(serializers.Serializer):
    """Lead inquiry serializer for contacting a builder directly."""
    name = serializers.CharField(max_length=150, required=True)
    mobile = serializers.CharField(max_length=20, required=True)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    message = serializers.CharField(required=False, allow_blank=True, default="")
    preferred_bhk = serializers.CharField(required=False, allow_blank=True, default="")
    budget = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    project_id = serializers.CharField(required=False, allow_blank=True, default="")
    contact_type = serializers.CharField(required=False, default="message")

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "phone" in data and "mobile" not in data:
            data["mobile"] = data["phone"]
        if "phoneNumber" in data and "mobile" not in data:
            data["mobile"] = data["phoneNumber"]
        if "contactNumber" in data and "mobile" not in data:
            data["mobile"] = data["contactNumber"]
        if "fullName" in data and "name" not in data:
            data["name"] = data["fullName"]
        if "projectId" in data and "project_id" not in data:
            data["project_id"] = data["projectId"]
        if "preferredBhk" in data and "preferred_bhk" not in data:
            data["preferred_bhk"] = data["preferredBhk"]
        return super().to_internal_value(data)
