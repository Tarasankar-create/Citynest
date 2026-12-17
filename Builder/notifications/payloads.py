def build_new_project_admin_payload(project) -> dict:
    creator_display = getattr(project, "developer_name", "") or getattr(project.builder, "name", "Developer")
    is_rera = bool(getattr(project, "rera_approved", False))
    return {
        "notification_type": "new_builder_project_admin",
        "project_id": project.project_id,
        "project_name": project.project_name,
        "developer_name": getattr(project, "developer_name", ""),
        "builder_id": getattr(project.builder, "user_id", ""),
        "city": project.city,
        "total_units": project.total_units,
        "project_type": project.project_type,
        "is_rera_approved": is_rera,
        "rera_badge": getattr(project, "rera_badge", None),
        "rera_number": getattr(project, "rera_number", ""),
        "request_verified_tag": bool(getattr(project, "request_verified_tag", False)),
        "message": f"New project '{project.project_name}' posted in {project.city} by {creator_display}." + (" [RERA Approved]" if is_rera else ""),
        "action_url": f"/admin/builder/projects/{project.project_id}",
    }


def build_project_verification_requested_payload(project) -> dict:
    return {
        "notification_type": "project_verification_requested",
        "project_id": project.project_id,
        "project_name": project.project_name,
        "city": project.city,
        "builder_id": getattr(project.builder, "user_id", ""),
        "message": f"Verification tag requested for project '{project.project_name}' ({project.project_id}) in {project.city}.",
        "action_url": f"/admin/builder/projects/{project.project_id}",
    }


def build_project_status_payload(project, status: str, note: str = "") -> dict:
    note = note or getattr(project, "admin_message", "") or getattr(project, "rejection_reason", "")
    prefix = "builder-agent" if getattr(getattr(project, "builder", None), "role", "") in ("BUILDER_AGENT", "AGENT") else "builder"
    action_url = f"/{prefix}/projects/{project.project_id}"

    if status == "needs_revision":
        msg = f"Modifications requested for your project '{project.project_name}'. Please review remarks and resubmit."
        action_url = f"/{prefix}/projects/{project.project_id}/resubmit"
    elif status == "approved":
        if getattr(project, "requires_payment", False) and not getattr(project, "is_active", False):
            action_url = f"/{prefix}/projects/{project.project_id}/payment"
            if getattr(project, "is_plan_overridden", False):
                plan_name = getattr(project, "override_plan_name", "") or (project.override_plan.name if getattr(project, "override_plan", None) else "Custom Plan")
                price_str = f" at ₹{project.override_price:,.2f}" if getattr(project, "override_price", None) is not None else ""
                msg = f"Your project '{project.project_name}' has been approved with a special discount ({plan_name}{price_str})! Complete payment to launch your project."
            else:
                plan_name = getattr(project, "selected_plan_name", "") or (project.selected_plan.name if getattr(project, "selected_plan", None) else "your selected plan")
                msg = f"Your project '{project.project_name}' has been approved! Complete payment for {plan_name} to launch your project."
        else:
            msg = f"Your project '{project.project_name}' has been approved and is now live on the marketplace."
    elif status == "rejected":
        msg = f"Your project '{project.project_name}' was rejected." + (f" Reason: {note}" if note else "")
    elif status == "flagged":
        msg = f"Your project '{project.project_name}' was flagged by admin." + (f" Reason: {note}" if note else "")
    elif status == "published":
        msg = f"Your project '{project.project_name}' is now live on the marketplace!"
    elif status == "renewed":
        exp_str = project.expires_at.strftime('%Y-%m-%d') if getattr(project, "expires_at", None) else "extended"
        msg = f"Your project '{project.project_name}' has been renewed successfully until {exp_str}."
        action_url = f"/{prefix}/projects/{project.project_id}"
    elif status == "resubmitted":
        msg = f"Project '{project.project_name}' has been resubmitted for admin review."
    else:
        msg = f"Your project '{project.project_name}' status is now {status}."

    return {
        "notification_type": f"project_{status}",
        "project_id": project.project_id,
        "project_name": project.project_name,
        "status": status,
        "note": note,
        "message": msg,
        "action_url": action_url,
    }


def build_new_builder_lead_payload(lead) -> dict:
    proj_id = lead.project.project_id if lead.project else ""
    proj_name = lead.project.project_name if lead.project else "Developer Profile"
    target_desc = f"for {lead.project.project_name}" if lead.project else "for developer profile"
    builder_role = getattr(getattr(lead.project, "builder", None) or getattr(lead, "builder", None), "role", "")
    action_url = f"/builder-agent/leads/proj_{lead.id}" if builder_role == "BUILDER_AGENT" else "/builder/leads"
    return {
        "notification_type": "new_project_lead",
        "lead_id": lead.id,
        "project_id": proj_id,
        "project_name": proj_name,
        "buyer_name": lead.name,
        "buyer_mobile": lead.mobile,
        "preferred_bhk": lead.preferred_bhk or "",
        "message": f"New enquiry received {target_desc} from {lead.name} ({lead.mobile}).",
        "action_url": action_url,
    }


def build_cobroking_submitted_payload(cobrok) -> dict:
    return {
        "notification_type": "cobroking_submitted_admin",
        "cobroking_id": cobrok.id,
        "project_name": cobrok.project_name,
        "company_name": cobrok.company_name,
        "city": cobrok.city,
        "commission_percentage": float(cobrok.commission_split_percentage),
        "message": f"New Co-Broking request for '{cobrok.project_name}' by {cobrok.company_name}.",
    }


def build_cobroking_status_updated_payload(cobrok) -> dict:
    return {
        "notification_type": "cobroking_status_updated",
        "cobroking_id": cobrok.id,
        "project_name": cobrok.project_name,
        "status": cobrok.status,
        "message": f"Your Co-Broking application for '{cobrok.project_name}' status is now: {cobrok.status.upper()}.",
    }
