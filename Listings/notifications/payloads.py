def build_listing_created_payload(listing) -> dict:
    price_str = f"₹{listing.property_price}"
    if getattr(listing, "price_unit", None):
        price_str += f" {listing.price_unit}"
    bp = getattr(listing, "builder_project", None)
    is_project_unit = bool(bp or getattr(listing, "builder_project_id", None))
    project_id = getattr(bp, "project_id", None) or getattr(listing, "builder_project_id", None)
    return {
        "notification_type": "listing_created",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "property_type": listing.property_type,
        "listing_type": getattr(listing, "listing_type", "Sale"),
        "price": str(listing.property_price),
        "price_unit": getattr(listing, "price_unit", ""),
        "city": listing.city,
        "user_id": listing.user,
        "request_verified_tag": bool(getattr(listing, "request_verified_tag", False)),
        "message": f"Your project unit '{listing.listing_title}' ({listing.listing_id}) was listed successfully." if is_project_unit else f"Your property '{listing.listing_title}' ({listing.listing_id}) was listed successfully.",
    }


def build_listing_verification_requested_payload(listing) -> dict:
    return {
        "notification_type": "listing_verification_requested",
        "listing_id": listing.listing_id,
        "title": listing.listing_title,
        "city": listing.city,
        "user_id": listing.user,
        "message": f"Verification requested for property '{listing.listing_title}' ({listing.listing_id}) in {listing.city}.",
        "action_url": f"/admin/listings/{listing.listing_id}",
    }


def build_listing_approved_payload(listing) -> dict:
    bp = getattr(listing, "builder_project", None)
    is_project_unit = bool(bp or getattr(listing, "builder_project_id", None))
    project_id = getattr(bp, "project_id", None) or getattr(listing, "builder_project_id", None)
    item_label = "project unit" if is_project_unit else "property"
    if listing.is_active:
        message = f"Great news! Your {item_label} '{listing.listing_title}' has been approved and is now live on search."
    elif getattr(listing, "request_verified_tag", False):
        message = f"Great news! Your {item_label} '{listing.listing_title}' has been approved by admin. Please complete physical verification to publish it live."
    elif getattr(listing, "is_plan_overridden", False):
        message = f"Great news! Your {item_label} '{listing.listing_title}' has been approved with a custom plan offer. Please complete payment or activate to publish it live."
    else:
        message = f"Great news! Your {item_label} '{listing.listing_title}' has been approved by admin. Please complete payment or activate your plan to publish it live."
    return {
        "notification_type": "listing_approved",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "message": message,
    }


def build_listing_published_payload(listing) -> dict:
    return {
        "notification_type": "listing_published",
        "listing_id": listing.listing_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "message": f"Congratulations! Your property '{listing.listing_title}' is now live on CityNest.",
        "action_url": f"/listings/{listing.listing_id}",
    }


def build_listing_rejected_payload(listing) -> dict:
    bp = getattr(listing, "builder_project", None)
    is_project_unit = bool(bp or getattr(listing, "builder_project_id", None))
    project_id = getattr(bp, "project_id", None) or getattr(listing, "builder_project_id", None)
    reason = listing.rejection_reason or "Does not meet listing guidelines."
    item_label = "project unit" if is_project_unit else "listing"
    return {
        "notification_type": "listing_rejected",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "reason": reason,
        "message": f"Your {item_label} '{listing.listing_title}' was rejected. Reason: {reason}",
    }


def _listing_unit_info(listing):
    bp = getattr(listing, "builder_project", None)
    is_project_unit = bool(bp or getattr(listing, "builder_project_id", None))
    project_id = getattr(bp, "project_id", None) or getattr(listing, "builder_project_id", None)
    return is_project_unit, project_id, ("project unit" if is_project_unit else "listing")


def build_listing_revision_payload(listing) -> dict:
    is_project_unit, project_id, item_label = _listing_unit_info(listing)
    remark = (getattr(listing, "admin_message", "") or "").strip() or "Please review the admin remarks and update the details."
    return {
        "notification_type": "listing_needs_revision",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "reason": remark,
        "message": f"Admin requested changes to your {item_label} '{listing.listing_title}'. Remarks: {remark}",
    }


def build_listing_flagged_payload(listing) -> dict:
    is_project_unit, project_id, item_label = _listing_unit_info(listing)
    reason = (getattr(listing, "rejection_reason", "") or getattr(listing, "admin_message", "") or "").strip() or "It needs review by our team."
    return {
        "notification_type": "listing_flagged",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "reason": reason,
        "message": f"Your {item_label} '{listing.listing_title}' was flagged by admin. Reason: {reason}",
    }


def build_listing_unpublished_payload(listing) -> dict:
    is_project_unit, project_id, item_label = _listing_unit_info(listing)
    return {
        "notification_type": "listing_unpublished",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "message": f"Your {item_label} '{listing.listing_title}' was moved back to review by admin and is not live right now.",
    }


def build_listing_resubmitted_payload(listing) -> dict:
    """Admin-facing: owner resubmitted after revision / rejection."""
    is_project_unit, project_id, item_label = _listing_unit_info(listing)
    return {
        "notification_type": "listing_resubmitted",
        "listing_id": listing.listing_id,
        "is_project_unit": is_project_unit,
        "project_id": project_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "message": f"The {item_label} '{listing.listing_title}' ({listing.listing_id}) was resubmitted for review.",
        "action_url": f"/admin/listings/{listing.listing_id}",
    }


def build_listing_verified_payload(listing) -> dict:
    return {
        "notification_type": "listing_verified",
        "listing_id": listing.listing_id,
        "title": listing.listing_title,
        "user_id": listing.user,
        "message": f"Congratulations! Property '{listing.listing_title}' has received the Verified Badge.",
    }


def build_agent_verification_assigned_payload(listing) -> dict:
    agent = listing.assigned_agent
    slot = listing.slot_booking_datetime.strftime("%d %b %Y, %I:%M %p") if listing.slot_booking_datetime else "TBD"
    return {
        "notification_type": "agent_verification_assigned",
        "listing_id": listing.listing_id,
        "agent_id": getattr(agent, "user_id", ""),
        "slot_time": slot,
        "city": listing.city,
        "address": listing.full_address,
        "message": f"You have been assigned to verify property '{listing.listing_title}' on {slot}.",
    }


def build_property_request_message_payload(req, message: str, sender_name: str = "Admin") -> dict:
    return {
        "notification_type": "property_request_message",
        "request_id": req.request_id,
        "sender_name": sender_name,
        "message": message,
        "title": f"New message on Advertisement {req.request_id}",
        "post_type": req.post_type,
        "submitter_name": req.submitter_name,
        "submitter_email": req.submitter_email,
    }


def build_property_request_payment_payload(req, amount, note: str = "", transaction_id: str = "") -> dict:
    return {
        "notification_type": "property_request_payment",
        "request_id": req.request_id,
        "amount": str(amount),
        "note": note,
        "transaction_id": transaction_id,
        "title": f"Payment Request: ₹{amount} for Advertisement {req.request_id}",
        "message": f"Payment request of ₹{amount} generated for your advertisement {req.request_id}." + (f" Note: {note}" if note else ""),
        "post_type": req.post_type,
        "submitter_name": req.submitter_name,
        "submitter_email": req.submitter_email,
    }


def build_property_request_status_payload(req, status: str, note: str = "") -> dict:
    status_lower = str(status).lower()
    if status_lower in ("submitted", "pending", "received"):
        title = f"Advertisement {req.request_id} Submitted 📋"
        msg = f"Your advertisement {req.request_id} has been submitted successfully." + (f" Note: {note}" if note else "")
    elif status_lower == "waitlisted":
        title = f"Ad Request {req.request_id} In Queue ⏳"
        msg = f"Your advertisement {req.request_id} is in the priority queue." + (f" Note: {note}" if note else "")
    elif status_lower == "needs_revision":
        title = f"Action Required: Revision on Ad {req.request_id} ⚠️"
        msg = f"Please review and update your advertisement {req.request_id}." + (f" Details: {note}" if note else "")
    elif status_lower == "approved":
        title = f"Advertisement {req.request_id} Approved! 🎉"
        msg = f"Your advertisement {req.request_id} has been approved! Please select an advertising plan to complete publication." + (f" Note: {note}" if note else "")
    elif status_lower == "cancelled":
        title = f"Advertisement {req.request_id} Cancelled"
        msg = f"Your advertisement {req.request_id} has been cancelled." + (f" Reason: {note}" if note else "")
    elif status_lower == "rejected":
        title = f"Advertisement {req.request_id} Rejected"
        msg = f"Your advertisement {req.request_id} was rejected." + (f" Reason: {note}" if note else "")
    else:
        title = f"Advertisement {req.request_id} {status.title()}"
        msg = f"Your advertisement {req.request_id} has been {status}." + (f" Note: {note}" if note else "")

    return {
        "notification_type": "property_request_status",
        "request_id": req.request_id,
        "status": status,
        "note": note,
        "title": title,
        "message": msg,
        "post_type": req.post_type,
        "submitter_name": req.submitter_name,
        "submitter_email": req.submitter_email,
    }


def _resolve_edit_request_target_info(edit_req):
    user = getattr(edit_req, "user", None)
    if not user and getattr(edit_req, "property_request", None):
        user = edit_req.property_request.user
    elif not user and getattr(edit_req, "builder_project", None):
        user = getattr(edit_req.builder_project, "builder", None)

    role = str(getattr(user, "role", "") or "").upper()
    is_agent = role in ("BUILDER_AGENT", "AGENT")
    is_builder = role == "BUILDER"
    is_sp = role in ("SERVICE_PROVIDER", "SERVICE PROVIDER") or bool(getattr(edit_req.property_request, "service_listing", None) if getattr(edit_req, "property_request", None) else False)

    if getattr(edit_req, "property_listing", None):
        listing = edit_req.property_listing
        title = listing.listing_title
        tid = listing.listing_id
        is_project_unit = bool(getattr(listing, "builder_project_id", None))
        if is_agent:
            base = "/builder-agent/project-units" if is_project_unit else "/builder-agent/properties"
        elif is_builder:
            base = "/builder/properties"
        else:
            base = "/owner/properties"
        owner_view_url = f"{base}/{tid}"
        owner_edit_url = f"{base}/{tid}/edit-request"
    elif getattr(edit_req, "property_request", None):
        title = edit_req.property_request.title or f"Ad #{edit_req.property_request.request_id}"
        tid = edit_req.property_request.request_id
        if is_agent:
            base = "/builder-agent/advertise"
        elif is_builder:
            base = "/builder/advertise"
        elif is_sp:
            base = "/service-providers/advertise"
        else:
            base = "/owner/advertise"
        owner_view_url = f"{base}/{tid}"
        owner_edit_url = f"{base}/{tid}/edit-request"
    elif getattr(edit_req, "builder_project", None):
        title = edit_req.builder_project.project_name
        tid = edit_req.builder_project.project_id
        base = "/builder-agent/projects" if is_agent else "/builder/projects"
        owner_view_url = f"{base}/{tid}"
        owner_edit_url = f"{base}/{tid}/edit-request"
    else:
        title = "Item"
        tid = ""
        owner_view_url = ""
        owner_edit_url = ""
    return title, tid, owner_view_url, owner_edit_url


def build_edit_request_submitted_payload(edit_req) -> dict:
    target_title, target_id, owner_view_url, _ = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    return {
        "notification_type": "edit_request_submitted",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "title": f"Edit Request Submitted for {target_title}",
        "message": f"Change request {edit_req.change_id} for '{target_title}' has been submitted for admin review. Live version remains active.",
        "user_id": user_id,
        "action_url": f"/admin/edit-requests/{edit_req.change_id}",
        "owner_view_url": owner_view_url,
    }


def build_edit_request_approved_payload(edit_req) -> dict:
    target_title, target_id, owner_view_url, _ = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    return {
        "notification_type": "edit_request_approved",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "title": "Changes Approved & Published! 🎉",
        "message": f"Your proposed changes for '{target_title}' have been approved by admin and are now LIVE on the platform under your existing plan.",
        "user_id": user_id,
        "action_url": owner_view_url,
    }


def build_edit_request_rejected_payload(edit_req, reason: str = "") -> dict:
    target_title, target_id, owner_view_url, _ = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    reason_str = reason or edit_req.admin_notes or "Proposed changes did not meet platform guidelines."
    return {
        "notification_type": "edit_request_rejected",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "reason": reason_str,
        "title": "Changes Request Not Approved",
        "message": f"Your proposed changes for '{target_title}' were not approved: {reason_str}. Your original approved listing continues to remain live as usual.",
        "user_id": user_id,
        "action_url": owner_view_url,
    }


def build_edit_request_revision_payload(edit_req, revision_notes: str = "") -> dict:
    target_title, target_id, _, owner_edit_url = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    notes_str = revision_notes or edit_req.revision_notes or "Please review and correct the proposed modifications."
    return {
        "notification_type": "edit_request_revision",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "revision_notes": notes_str,
        "title": "Revision Requested on Your Edit",
        "message": f"Admin requested revisions on your change request for '{target_title}': {notes_str}. Please update your edit request. Your original live listing remains active.",
        "user_id": user_id,
        "action_url": owner_edit_url,
    }


def build_edit_request_quota_reset_payload(edit_req, reason: str = "") -> dict:
    target_title, target_id, _, owner_edit_url = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    return {
        "notification_type": "edit_request_quota_reset",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "reason": reason or edit_req.admin_notes or "Admin reset edit request quota.",
        "title": "Edit Request Quota Reset",
        "message": f"An administrator has reset the edit request quota for '{target_title}'. You may now submit a new change request.",
        "user_id": user_id,
        "action_url": owner_edit_url,
    }


def build_edit_request_cancelled_payload(edit_req) -> dict:
    target_title, target_id, _, _ = _resolve_edit_request_target_info(edit_req)
    user_id = getattr(edit_req.user, "user_id", None) or getattr(edit_req.user, "pk", None)
    return {
        "notification_type": "edit_request_cancelled",
        "change_id": edit_req.change_id,
        "target_type": edit_req.target_type,
        "target_id": target_id,
        "title": "Edit Request Cancelled",
        "message": f"Change request {edit_req.change_id} for '{target_title}' has been cancelled.",
        "user_id": user_id,
        "action_url": "",
    }


