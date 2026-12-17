def build_new_booking_provider_payload(booking) -> dict:
    slot_info = booking.preferred_time_slot or getattr(booking, "shifting_time", "") or ""
    slot_text = f" [Shifting Time: {slot_info}]" if slot_info else ""

    # Space & date metadata for venue bookings
    space_names = []
    if hasattr(booking, "venue_spaces") and booking.venue_spaces.exists():
        space_names = [s.name for s in booking.venue_spaces.all()]
    elif getattr(booking, "venue_space", None):
        space_names = [booking.venue_space.name]

    space_text = f" [Halls: {', '.join(space_names)}]" if space_names else ""
    date_text = ""
    if booking.event_or_move_date:
        if getattr(booking, "event_end_date", None) and booking.event_end_date > booking.event_or_move_date:
            date_text = f" on {booking.event_or_move_date} to {booking.event_end_date}"
        else:
            date_text = f" on {booking.event_or_move_date}"

    msg_details = f"{space_text}{date_text}{slot_text}"
    return {
        "notification_type": "new_service_booking_provider",
        "booking_id": booking.booking_id,
        "provider_id": booking.provider.id if booking.provider else None,
        "customer_name": booking.customer_name,
        "customer_mobile": booking.customer_mobile,
        "service_type": booking.service_type,
        "shifting_time": slot_info,
        "preferred_time_slot": slot_info,
        "event_date": booking.event_or_move_date.isoformat() if booking.event_or_move_date else None,
        "event_end_date": booking.event_end_date.isoformat() if getattr(booking, "event_end_date", None) else None,
        "spaces": space_names,
        "queue_position": getattr(booking, "queue_position", 1),
        "is_waitlisted": getattr(booking, "is_waitlisted", False),
        "message": f"New quote request #{booking.booking_id} from {booking.customer_name} ({booking.customer_mobile}){msg_details}: '{booking.message[:60]}...'",
    }


def build_new_sp_registered_admin_payload(profile) -> dict:
    return {
        "notification_type": "new_service_provider_registered_admin",
        "provider_id": profile.id,
        "business_name": profile.business_name,
        "category": profile.category,
        "city": profile.city,
        "message": f"New service partner registered: {profile.business_name} ({profile.get_category_display()}) in {profile.city}.",
    }


def build_service_listing_submitted_payload(listing) -> dict:
    prov_type_display = listing.get_provider_type_display() if hasattr(listing, "get_provider_type_display") else listing.provider_type
    tier_info = f" ({listing.venue_tier.title()} Tier)" if getattr(listing, "venue_tier", None) else ""
    plan_name = getattr(listing, "selected_plan_name", "") or (listing.selected_plan.name if getattr(listing, "selected_plan", None) else "")
    plan_info = f" with plan '{plan_name}'" if plan_name else ""
    return {
        "notification_type": "service_listing_submitted",
        "listing_id": listing.listing_id,
        "id": listing.id,
        "provider_id": listing.provider.id if listing.provider else None,
        "business_name": listing.business_name,
        "provider_type": listing.provider_type,
        "venue_tier": getattr(listing, "venue_tier", "") or "",
        "city": listing.city,
        "title": listing.title,
        "selected_plan_id": getattr(listing, "selected_plan_id", None),
        "selected_plan_name": plan_name,
        "selected_plan_price": float(getattr(listing, "selected_plan_price", 0) or 0),
        "action_url": f"/admin/service-listings/{listing.listing_id}/approval",
        "message": f"New service listing '{listing.title}' ({prov_type_display}{tier_info}{plan_info}) submitted by {listing.business_name} in {listing.city} awaiting admin review.",
    }


def build_service_listing_resubmitted_payload(listing, is_reapproval: bool = False) -> dict:
    prov_type_display = listing.get_provider_type_display() if hasattr(listing, "get_provider_type_display") else listing.provider_type
    plan_name = getattr(listing, "selected_plan_name", "") or (listing.selected_plan.name if getattr(listing, "selected_plan", None) else "")
    action_desc = "requested re-approval for" if is_reapproval else "resubmitted"
    return {
        "notification_type": "service_listing_reapproval_requested" if is_reapproval else "service_listing_resubmitted",
        "listing_id": listing.listing_id,
        "id": listing.id,
        "provider_id": listing.provider.id if listing.provider else None,
        "business_name": listing.business_name,
        "provider_type": listing.provider_type,
        "city": listing.city,
        "title": listing.title,
        "selected_plan_id": getattr(listing, "selected_plan_id", None),
        "selected_plan_name": plan_name,
        "selected_plan_price": float(getattr(listing, "selected_plan_price", 0) or 0),
        "action_url": f"/admin/service-listings/{listing.listing_id}/approval",
        "message": f"Provider {action_desc} '{listing.title or listing.business_name}' ({prov_type_display}, {listing.listing_id}) for admin review.",
    }


def build_service_listing_status_payload(listing, action: str = "approved") -> dict:
    listing_title = listing.title or listing.business_name or "Service Listing"
    selected_plan_name = getattr(listing, "selected_plan_name", "") or (listing.selected_plan.name if getattr(listing, "selected_plan", None) else "")
    action_url = f"/services/dashboard/listings/{listing.listing_id}"

    if action == "approved":
        notif_type = "service_listing_approved"
        action_url = f"/services/dashboard/listings/{listing.listing_id}/payment-page"
        if getattr(listing, "is_plan_overridden", False):
            plan_name = getattr(listing, "override_plan_name", "") or "Custom Offer"
            price_str = f" at ₹{listing.override_price:,.2f}" if getattr(listing, "override_price", None) is not None else ""
            msg = f"Great news! Your listing '{listing_title}' has been approved with a special custom plan ({plan_name}{price_str}). Please complete payment to publish it live!"
        elif getattr(listing, "selected_plan_id", None):
            msg = f"Great news! Your listing '{listing_title}' has been approved by admin. Please complete payment or activate your plan to publish it live."
        else:
            msg = f"Your listing '{listing_title}' has been approved by admin! Please choose a subscription plan to activate and publish your listing."
    elif action == "override_removed":
        notif_type = "service_listing_override_removed"
        action_url = f"/services/dashboard/listings/{listing.listing_id}/payment-page"
        plan_note = f" ({selected_plan_name} at ₹{listing.selected_plan_price:,.2f})" if selected_plan_name and getattr(listing, "selected_plan_price", None) is not None else ""
        msg = f"The custom plan override on '{listing_title}' ({listing.listing_id}) has been removed. Standard plan pricing{plan_note} is restored on your payment page."
    elif action in ("active", "live"):
        notif_type = "service_listing_active"
        duration_info = f" for {listing.listing_duration_days} days" if getattr(listing, "listing_duration_days", None) else ""
        msg = f"Congratulations! Your listing '{listing_title}' is now active and LIVE on CityNest{duration_info}."
    elif action in ("needs_revision", "revision"):
        notif_type = "service_listing_needs_revision"
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit"
        feedback = getattr(listing, "admin_feedback", None)
        if isinstance(feedback, list) and feedback:
            feedback_str = "; ".join(str(f) for f in feedback)
        elif feedback:
            feedback_str = str(feedback)
        else:
            feedback_str = "Please review admin notes."
        msg = f"Admin requested changes on '{listing_title}': {feedback_str}. Please update and resubmit."
    elif action in ("quota_reset", "reset_quota"):
        notif_type = "service_listing_edit_quota_reset"
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit-request"
        msg = f"An administrator has reset your edit request quota for '{listing_title}' ({listing.listing_id}). You may now submit a new edit request."
    else:
        notif_type = "service_listing_rejected"
        reason = listing.rejection_reason or "Platform guidelines not met."
        msg = f"Your service listing '{listing_title}' was rejected: {reason}."

    return {
        "notification_type": notif_type,
        "listing_id": listing.listing_id,
        "id": listing.id,
        "status": listing.status,
        "title": listing.title,
        "business_name": listing.business_name,
        "expires_at": listing.expires_at.isoformat() if listing.expires_at else None,
        "approval_valid_until": listing.approval_valid_until.isoformat() if getattr(listing, "approval_valid_until", None) else None,
        "selected_plan_id": getattr(listing, "selected_plan_id", None),
        "selected_plan_name": selected_plan_name,
        "selected_plan_price": float(getattr(listing, "selected_plan_price", 0) or 0),
        "is_plan_overridden": bool(getattr(listing, "is_plan_overridden", False)),
        "override_plan_id": getattr(listing, "override_plan_id", None),
        "override_plan_name": getattr(listing, "override_plan_name", "") or "",
        "override_price": float(listing.override_price) if getattr(listing, "override_price", None) is not None else None,
        "override_reason": getattr(listing, "override_reason", "") or "",
        "rejection_reason": listing.rejection_reason or "",
        "admin_feedback": getattr(listing, "admin_feedback", []),
        "action_url": action_url,
        "message": msg,
    }


def build_service_listing_payment_pending_payload(listing) -> dict:
    amount_str = f"₹{listing.listing_fee_amount:,.2f}" if listing.listing_fee_amount else ""
    return {
        "notification_type": "service_listing_payment_pending",
        "listing_id": listing.listing_id,
        "id": listing.id,
        "status": listing.status,
        "payment_status": listing.payment_status,
        "title": listing.title,
        "business_name": listing.business_name,
        "venue_tier": getattr(listing, "venue_tier", "") or "",
        "amount": float(listing.listing_fee_amount or 0),
        "payment_link": listing.payment_link or "",
        "message": f"Your venue listing '{listing.title}' was reviewed & approved. Please pay listing fee {amount_str} to activate: {listing.payment_link}",
    }


def build_new_review_provider_payload(review) -> dict:
    cust_name = getattr(review.customer, "name", "") or getattr(review.customer, "username", "A verified client")
    subcat = review.subcategory or review.category or "services"
    return {
        "notification_type": "service_provider_new_review",
        "review_id": review.id,
        "provider_id": review.provider_id,
        "customer_id": review.customer_id,
        "customer_name": cust_name,
        "rating": float(review.rating),
        "category": review.category,
        "subcategory": review.subcategory,
        "service_type": review.service_type,
        "title": review.title,
        "comment": review.comment,
        "message": f"{cust_name} gave you a {review.rating}★ review for {subcat}: \"{review.title or review.comment[:40]}\"",
    }


def build_review_reply_customer_payload(review) -> dict:
    return {
        "notification_type": "service_provider_review_reply",
        "review_id": review.id,
        "provider_id": review.provider_id,
        "provider_name": review.provider.business_name,
        "reply": review.provider_reply,
        "message": f"{review.provider.business_name} responded: \"{review.provider_reply[:60]}...\"",
    }


def build_review_dispute_admin_payload(review) -> dict:
    cust_name = getattr(review.customer, "name", "") or review.customer.email
    return {
        "notification_type": "service_provider_review_dispute",
        "review_id": review.id,
        "provider_id": review.provider_id,
        "provider_name": review.provider.business_name,
        "dispute_reason": review.dispute_reason,
        "dispute_details": review.dispute_details,
        "dispute_status": review.dispute_status,
        "message": f"{review.provider.business_name} disputed a {review.rating}★ review by {cust_name}. Reason: {review.dispute_reason}.",
    }


def build_booking_completed_review_prompt_payload(booking) -> dict:
    prov_name = booking.provider.business_name if booking.provider else "your service provider"
    return {
        "notification_type": "service_booking_completed_review_prompt",
        "booking_id": booking.booking_id,
        "provider_id": booking.provider_id,
        "provider_name": prov_name,
        "service_type": booking.service_type,
        "action_url": f"/services/reviews/new?booking_id={booking.booking_id}",
        "message": f"Your service booking for {booking.service_type} has been marked completed. Share your feedback and rate your experience!",
    }



def build_edit_request_submitted_payload(edit_req) -> dict:
    listing = edit_req.listing
    listing_title = listing.title or listing.business_name or "Service Listing"
    return {
        "notification_type": "service_listing_edit_requested",
        "edit_request_id": edit_req.id,
        "listing_id": listing.listing_id,
        "provider_id": edit_req.provider_id,
        "business_name": edit_req.provider.business_name if edit_req.provider else listing.business_name,
        "action_url": f"/admin/service-listings/edit-requests/{edit_req.id}",
        "message": f"Provider has requested changes for listing '{listing_title}' ({listing.listing_id}). Review and approve/reject.",
    }


def build_edit_request_status_payload(edit_req, event: str = "approved") -> dict:
    listing = edit_req.listing
    listing_title = listing.title or listing.business_name or "Service Listing"
    action_url = f"/services/dashboard/listings/{listing.listing_id}"
    if event in ("approved", "approve"):
        notif_type = "service_listing_edit_approved"
        remarks_str = f" Admin note: {edit_req.admin_remarks}" if edit_req.admin_remarks else ""
        msg = f"Your requested edits for '{listing_title}' ({listing.listing_id}) have been approved by Admin and are now live!{remarks_str}"
    elif event in ("rejected", "reject"):
        notif_type = "service_listing_edit_rejected"
        remarks_str = f" Reason: {edit_req.admin_remarks}" if edit_req.admin_remarks else ""
        msg = f"Your requested edits for '{listing_title}' ({listing.listing_id}) were rejected by Admin.{remarks_str}"
    elif event in ("needs_revision", "revision"):
        notif_type = "service_listing_edit_revision"
        rev_str = getattr(edit_req, "revision_notes", "") or edit_req.admin_remarks or "Please review and update proposed modifications."
        msg = f"Admin requested revisions on your edit request for '{listing_title}' ({listing.listing_id}): {rev_str}"
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit-request"
    elif event in ("quota_reset", "reset_quota"):
        notif_type = "service_listing_edit_quota_reset"
        msg = f"An administrator has reset your edit request quota for '{listing_title}' ({listing.listing_id}). You may now submit a new edit request."
        action_url = f"/services/dashboard/listings/{listing.listing_id}/edit-request"
    elif event in ("cancelled", "cancel"):
        notif_type = "service_listing_edit_cancelled"
        msg = f"Your edit request for '{listing_title}' ({listing.listing_id}) was cancelled."
    else:
        notif_type = "service_listing_edit_updated"
        msg = f"Edit request for '{listing_title}' has been updated ({event})."

    return {
        "notification_type": notif_type,
        "edit_request_id": edit_req.id,
        "listing_id": listing.listing_id,
        "status": edit_req.status,
        "admin_remarks": edit_req.admin_remarks,
        "revision_notes": getattr(edit_req, "revision_notes", ""),
        "action_url": action_url,
        "message": msg,
    }
