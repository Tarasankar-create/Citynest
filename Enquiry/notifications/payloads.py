def build_new_enquiry_owner_payload(enquiry, listing=None) -> dict:
    is_call = (str(getattr(enquiry, "enquiry_type", "")).upper() == "CALL" or str(getattr(enquiry, "contact_type", "")).lower() == "call")
    if is_call:
        msg = f"New call request on your property {enquiry.listing_id} from {enquiry.name} ({enquiry.mobile})."
    else:
        msg = (
            f"New enquiry on your property {enquiry.listing_id} from {enquiry.name} ({enquiry.mobile}): "
            f'"{enquiry.message}"'
        )
    return {
        "notification_type": "new_call_request_owner" if is_call else "new_enquiry_owner",
        "enquiry_id": enquiry.id,
        "listing_id": enquiry.listing_id,
        "buyer_name": enquiry.name,
        "buyer_mobile": enquiry.mobile,
        "buyer_email": enquiry.email or "",
        "message_body": enquiry.message,
        "enquiry_type": enquiry.enquiry_type,
        "contact_type": getattr(enquiry, "contact_type", "message"),
        "is_call_request": is_call,
        "message": msg,
    }


def build_new_enquiry_admin_payload(enquiry) -> dict:
    is_call = (str(getattr(enquiry, "enquiry_type", "")).upper() == "CALL" or str(getattr(enquiry, "contact_type", "")).lower() == "call")
    if is_call:
        msg = f"New call request received for {enquiry.listing_id or 'General'} from {enquiry.name} ({enquiry.mobile})."
    else:
        msg = f"New lead received for {enquiry.listing_id or 'General'} from {enquiry.name} ({enquiry.mobile})."
    return {
        "notification_type": "new_call_request_admin" if is_call else "new_enquiry_admin",
        "enquiry_id": enquiry.id,
        "listing_id": enquiry.listing_id or "General",
        "buyer_name": enquiry.name,
        "buyer_mobile": enquiry.mobile,
        "buyer_email": enquiry.email or "",
        "enquiry_type": enquiry.enquiry_type,
        "contact_type": getattr(enquiry, "contact_type", "message"),
        "status": enquiry.status,
        "is_call_request": is_call,
        "message": msg,
    }


def build_lead_assigned_agent_payload(enquiry) -> dict:
    return {
        "notification_type": "lead_assigned_agent",
        "enquiry_id": enquiry.id,
        "listing_id": enquiry.listing_id or "General",
        "buyer_name": enquiry.name,
        "buyer_mobile": enquiry.mobile,
        "enquiry_type": enquiry.enquiry_type,
        "status": enquiry.status,
        "message": (
            f"You have been assigned a new lead for {enquiry.listing_id or 'General'}: "
            f"{enquiry.name} ({enquiry.mobile})."
        ),
    }


def build_instant_callback_admin_payload(callback) -> dict:
    return {
        "notification_type": "instant_callback_admin",
        "callback_id": callback.id,
        "name": callback.name,
        "mobile": callback.mobile,
        "preferred_time": callback.preferred_time,
        "status": callback.status,
        "message": (
            f"Instant callback requested by {callback.name} ({callback.mobile}) — Preferred: {callback.preferred_time}."
        ),
    }


def build_new_enquiry_builder_payload(enquiry, project=None) -> dict:
    project_name = getattr(project, "project_name", enquiry.listing_id)
    is_call = (str(getattr(enquiry, "enquiry_type", "")).upper() == "CALL" or str(getattr(enquiry, "contact_type", "")).lower() == "call")
    if is_call:
        msg = f"New call request on your project {project_name} from {enquiry.name} ({enquiry.mobile})."
    else:
        msg = (
            f"New lead on your project {project_name} from {enquiry.name} ({enquiry.mobile}): "
            f'"{enquiry.message}"'
        )
    return {
        "notification_type": "new_call_request_builder" if is_call else "new_enquiry_builder",
        "enquiry_id": enquiry.id,
        "listing_id": enquiry.listing_id,
        "project_name": project_name,
        "buyer_name": enquiry.name,
        "buyer_mobile": enquiry.mobile,
        "buyer_email": enquiry.email or "",
        "message_body": enquiry.message,
        "enquiry_type": enquiry.enquiry_type,
        "contact_type": getattr(enquiry, "contact_type", "message"),
        "is_call_request": is_call,
        "message": msg,
    }


def build_enquiry_status_updated_buyer_payload(enquiry, new_status: str, notes: str = "") -> dict:
    status_label_map = {
        "read": "Viewed by Owner",
        "contacted": "Contacted by Owner",
        "closed": "Closed",
    }
    label = status_label_map.get(new_status, new_status.title())
    note_extra = f" Note: {notes}" if notes else ""
    return {
        "notification_type": "enquiry_status_updated_buyer",
        "enquiry_id": enquiry.id,
        "listing_id": enquiry.listing_id or "",
        "status": new_status,
        "status_label": label,
        "message": f"Your enquiry for {enquiry.listing_id or 'property'} has been updated to: {label}.{note_extra}",
    }

