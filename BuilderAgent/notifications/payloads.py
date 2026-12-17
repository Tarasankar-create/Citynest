def build_lead_notification_payload(lead, lead_type: str = "PROPERTY") -> dict:
    """Builds a contextualized lead notification payload for Builder Agents."""
    if lead_type == "PROPERTY":
        return {
            "notification_type": "new_property_lead",
            "lead_id": f"prop_{lead.id}",
            "raw_id": lead.id,
            "source_id": getattr(lead, "listing_id", ""),
            "buyer_name": getattr(lead, "name", "Buyer"),
            "buyer_mobile": getattr(lead, "mobile", ""),
            "message": f"New buyer inquiry from {getattr(lead, 'name', 'Buyer')} for property {getattr(lead, 'listing_id', '')}.",
            "action_url": f"/builder-agent/leads/prop_{lead.id}",
        }
    else:
        proj_name = lead.project.project_name if getattr(lead, "project", None) else "Project"
        return {
            "notification_type": "new_project_lead",
            "lead_id": f"proj_{lead.id}",
            "raw_id": lead.id,
            "source_id": lead.project.project_id if getattr(lead, "project", None) else "",
            "buyer_name": getattr(lead, "name", "Buyer"),
            "buyer_mobile": getattr(lead, "mobile", ""),
            "message": f"New buyer lead from {getattr(lead, 'name', 'Buyer')} for project {proj_name}.",
            "action_url": f"/builder-agent/leads/proj_{lead.id}",
        }


def build_moderation_notification_payload(item, item_type: str, status: str, note: str = "") -> dict:
    """Builds a contextualized moderation status payload for Builder Agents."""
    is_project_unit = (item_type == "PROPERTY" and bool(getattr(item, "builder_project", None)))

    if is_project_unit:
        title = getattr(item, "listing_title", "Project Unit")
        item_id = getattr(item, "listing_id", getattr(item, "id", ""))
        action_url = f"/builder-agent/project-units/{item_id}"
        if status == "needs_revision":
            action_url = f"/builder-agent/project-units/{item_id}/edit"
        item_label = "project unit"
        output_item_type = "PROJECT_UNIT"
    elif item_type == "PROPERTY":
        title = getattr(item, "listing_title", "Property")
        item_id = getattr(item, "listing_id", getattr(item, "id", ""))
        action_url = f"/builder-agent/properties/{item_id}"
        if status == "needs_revision":
            action_url = f"/builder-agent/properties/{item_id}/edit"
        item_label = "property"
        output_item_type = "PROPERTY"
    else:
        title = getattr(item, "project_name", "Project")
        item_id = getattr(item, "project_id", getattr(item, "id", ""))
        action_url = f"/builder-agent/projects/{item_id}"
        if status == "needs_revision":
            action_url = f"/builder-agent/projects/{item_id}/edit"
        item_label = "project"
        output_item_type = item_type

    msg = f"Your {item_label} '{title}' status is now {status.upper()}."
    if status == "approved":
        if is_project_unit or getattr(item, "is_active", False):
            msg = f"Great news! Your {item_label} '{title}' has been approved and is now live on the platform."
        elif getattr(item, "is_plan_overridden", False):
            msg = f"Great news! Your {item_label} '{title}' has been approved with a custom plan offer by admin. Please complete payment or activate your plan to publish it live."
        else:
            msg = f"Great news! Your {item_label} '{title}' has been approved. Please complete payment or activate your plan to publish it live."
    elif status == "needs_revision":
        msg = f"Modifications requested for your {item_label} '{title}'. Reason: {note or 'Review required'}."
    elif status == "rejected":
        msg = f"Your {item_label} '{title}' was rejected. Reason: {note or 'Guidelines violation'}."

    notif_type = f"project_unit_{status}" if is_project_unit else f"{item_type.lower()}_{status}"

    return {
        "notification_type": notif_type,
        "item_type": output_item_type,
        "item_id": item_id,
        "title": title,
        "status": status,
        "note": note,
        "message": msg,
        "action_url": action_url,
    }
