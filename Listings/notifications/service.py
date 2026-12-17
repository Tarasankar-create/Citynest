import logging
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import (
    build_agent_verification_assigned_payload,
    build_listing_approved_payload,
    build_listing_created_payload,
    build_listing_rejected_payload,
    build_listing_published_payload,
    build_listing_verification_requested_payload,
    build_listing_verified_payload,
    build_listing_revision_payload,
    build_listing_flagged_payload,
    build_listing_unpublished_payload,
    build_listing_resubmitted_payload,
    build_property_request_message_payload,
    build_property_request_payment_payload,
    build_property_request_status_payload,
    build_edit_request_submitted_payload,
    build_edit_request_approved_payload,
    build_edit_request_rejected_payload,
    build_edit_request_revision_payload,
    build_edit_request_quota_reset_payload,
    build_edit_request_cancelled_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
    """
    Delivers one notification: resolves the in-app category and role-specific action_url first,
    then sends push (every active device of the user, or all admins when user is None) carrying
    that action_url so a tap opens the same screen as the bell entry, then creates the inbox row.
    """
    from LoginAccess.models import InAppNotification, NotificationType

    notif_type = NotificationType.PROPERTY
    action_url = ""
    try:
        event_str = str(payload.get("event") or payload.get("type") or payload.get("notification_type") or "").lower()
        category = payload.get("notification_category")
        if category:
            notif_type = category
        elif "approved" in event_str or "rejected" in event_str or "verified" in event_str:
            notif_type = NotificationType.APPROVAL
        elif "cancel" in event_str or "quota" in event_str or "reset" in event_str:
            notif_type = NotificationType.SYSTEM
        elif "message" in event_str or "lead" in event_str or "enquiry" in event_str:
            notif_type = NotificationType.LEAD
        elif "payment" in event_str:
            notif_type = NotificationType.PAYMENT
        elif "deal" in event_str:
            notif_type = NotificationType.DEAL
        elif "listing" in event_str or "property" in event_str or "edit" in event_str:
            notif_type = NotificationType.PROPERTY
        else:
            notif_type = NotificationType.PROPERTY

        action_url = payload.get("action_url") or payload.get("url") or ""
        if not action_url:
            if payload.get("listing_id"):
                if user and getattr(user, "role", "") in ("BUILDER_AGENT", "AGENT"):
                    is_project_unit = bool(payload.get("is_project_unit") or payload.get("project_id"))
                    action_url = f"/builder-agent/project-units/{payload['listing_id']}" if is_project_unit else f"/builder-agent/properties/{payload['listing_id']}"
                elif user and (getattr(user, "is_superuser", False) or getattr(user, "role", "").upper() == "ADMIN"):
                    action_url = f"/admin/listings/{payload['listing_id']}"
                elif user and getattr(user, "role", "").upper() == "BUILDER":
                    action_url = f"/builder/properties/{payload['listing_id']}"
                elif user:
                    action_url = f"/owner/properties/{payload['listing_id']}"
                else:
                    action_url = f"/admin/listings/{payload['listing_id']}"
            elif payload.get("request_id"):
                user_role = str(getattr(user, "role", "") or "").upper()
                is_approved = str(payload.get("status") or "").lower() == "approved"
                sub_path = "/payment" if is_approved else ""
                if user_role in ("BUILDER_AGENT", "AGENT"):
                    action_url = f"/builder-agent/advertise/{payload['request_id']}{sub_path}"
                elif user_role == "BUILDER":
                    action_url = f"/builder/advertise/{payload['request_id']}{sub_path}"
                elif user_role in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
                    action_url = f"/service-providers/advertise/{payload['request_id']}{sub_path}"
                elif user and (getattr(user, "is_superuser", False) or user_role == "ADMIN"):
                    action_url = f"/admin/advertise/{payload['request_id']}"
                elif user:
                    action_url = f"/advertise/{payload['request_id']}{sub_path}"
                else:
                    action_url = f"/admin/advertise/{payload['request_id']}"
    except Exception as exc:
        logger.exception("Failed resolving notification target in Listings service: %s", exc)

    push_payload = {**payload, "action_url": action_url, "type": str(notif_type)}

    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)

    try:
        if user:
            if getattr(user, "fcm_token", None) or user.device_push_tokens.filter(is_active=True).exists():
                try:
                    send_fcm_notification(getattr(user, "fcm_token", None), title, body, push_payload, user=user)
                except Exception as exc:
                    logger.exception("Push failed for user_pk=%s: %s", getattr(user, "pk", None), exc)
            InAppNotification.send_notification(
                recipient=user,
                title=title,
                message=body,
                notification_type=notif_type,
                action_url=action_url,
            )
        else:
            InAppNotification.broadcast_to_admins(
                title=title,
                message=body,
                notification_type=notif_type,
                action_url=action_url,
                send_push=True,
            )
    except Exception as exc:
        logger.exception("Failed creating InAppNotification in Listings service: %s", exc)




def dispatch_listing_notifications(listing_pk: int, event_types: list) -> None:
    from Listings.models import PropertyListing

    try:
        listing = PropertyListing.objects.select_related("assigned_agent").get(pk=listing_pk)
    except PropertyListing.DoesNotExist:
        logger.error("dispatch_listing_notifications: Listing pk=%s not found", listing_pk)
        return

    creator_user = Admin.objects.filter(user_id=listing.user).first()

    # 1. Listing Created
    if "listing_created" in event_types:
        payload = build_listing_created_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing Created!", payload["message"], payload)
        # Notify Admins of new property pending review
        admin_payload = {**payload, "action_url": f"/admin/listings/{listing.listing_id}"}
        _send_to_user(None, "New Listing Submitted", f"New property '{listing.listing_title}' ({listing.listing_id}) submitted in {listing.city}.", admin_payload)

    # 2. Verification Badge Requested
    if "verification_requested" in event_types:
        verif_payload = build_listing_verification_requested_payload(listing)
        _send_to_user(None, "Verification Badge Requested", verif_payload["message"], verif_payload)

    # 2. Listing Approved
    if "listing_approved" in event_types:
        payload = build_listing_approved_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing Approved!", payload["message"], payload)

    # 3. Listing Rejected
    if "listing_rejected" in event_types:
        payload = build_listing_rejected_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing Update", payload["message"], payload)

    # 3b. Admin requested modifications
    if "listing_needs_revision" in event_types:
        payload = build_listing_revision_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Action Required: Listing Changes Requested", payload["message"], payload)

    # 3c. Admin flagged the listing
    if "listing_flagged" in event_types:
        payload = build_listing_flagged_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing Flagged", payload["message"], payload)

    # 3d. Admin moved an approved listing back to review
    if "listing_unpublished" in event_types:
        payload = build_listing_unpublished_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing Moved Back to Review", payload["message"], payload)

    # 3e. Owner resubmitted after revision / rejection -> admins
    if "listing_resubmitted" in event_types:
        payload = build_listing_resubmitted_payload(listing)
        _send_to_user(None, "Listing Resubmitted for Review", payload["message"], payload)

    # 4. Listing Verified
    if "listing_verified" in event_types:
        payload = build_listing_verified_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Property Verified!", payload["message"], payload)

    # 5. Field Agent Assigned
    if "agent_verification_assigned" in event_types and listing.assigned_agent:
        payload = build_agent_verification_assigned_payload(listing)
        _send_to_user(listing.assigned_agent, "New Verification Assigned", payload["message"], payload)

    # 6. Listing Published Live
    if "listing_published" in event_types:
        payload = build_listing_published_payload(listing)
        if creator_user:
            _send_to_user(creator_user, "Listing is Live! 🚀", payload["message"], payload)


def dispatch_property_request_notification(request_pk: int, event_type: str, extra_data: dict = None) -> None:
    from Listings.models import PropertyRequest
    from django.db.models import Q

    try:
        req = PropertyRequest.objects.select_related("user").get(pk=request_pk)
    except PropertyRequest.DoesNotExist:
        logger.error("dispatch_property_request_notification: Request pk=%s not found", request_pk)
        return

    user = req.user
    if not user and (req.submitter_email or req.submitter_phone):
        q_filter = Q()
        if req.submitter_email:
            q_filter |= Q(email=req.submitter_email)
        if req.submitter_phone:
            q_filter |= Q(mobile_number=req.submitter_phone)
        user = Admin.objects.filter(q_filter).first()
    if not user and getattr(req, "service_listing", None):
        srv = req.service_listing
        user = getattr(srv, "user", None) or (getattr(srv.provider, "user", None) if getattr(srv, "provider", None) else None)
    if not user and getattr(req, "builder_project", None):
        user = getattr(req.builder_project, "builder", None)

    extra_data = extra_data or {}
    payload = None
    title = ""
    body = ""

    if event_type == "message":
        msg_text = extra_data.get("message", "")
        sender = extra_data.get("sender_name", "Admin")
        payload = build_property_request_message_payload(req, msg_text, sender)
        title = payload["title"]
        body = payload["message"]
    elif event_type == "payment":
        amount = extra_data.get("amount", "0")
        note = extra_data.get("note", "")
        txn_id = extra_data.get("transaction_id", "")
        payload = build_property_request_payment_payload(req, amount, note, txn_id)
        title = payload["title"]
        body = payload["message"]
    elif event_type == "status":
        status_val = extra_data.get("status", req.status)
        note = extra_data.get("note", req.admin_note)
        payload = build_property_request_status_payload(req, status_val, note)
        title = payload["title"]
        body = payload["message"]

    if payload:
        _send_to_user(user, title, body, payload)


def _send_email_to_user(user, subject: str, body: str, action_url: str = ""):
    recipient_email = getattr(user, "email", None)
    if recipient_email:
        try:
            from django.core.mail import send_mail
            from django.conf import settings
            sender = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in")
            full_body = f"{body}\n\nView details: {action_url}" if action_url else body
            send_mail(
                subject=f"[CityNest] {subject}",
                message=full_body,
                from_email=sender,
                recipient_list=[recipient_email],
                fail_silently=True,
            )
        except Exception as mail_err:
            logger.debug("Email notification skipped: %s", mail_err)


def dispatch_edit_request_notification(edit_req_pk: int, event_type: str, extra_data: dict = None) -> None:
    from Listings.models import ListingEditRequest
    from LoginAccess.models import InAppNotification, NotificationType

    try:
        edit_req = ListingEditRequest.objects.select_related(
            "property_listing", "property_request", "builder_project", "user"
        ).get(pk=edit_req_pk)
    except ListingEditRequest.DoesNotExist:
        logger.error("dispatch_edit_request_notification: Edit request pk=%s not found", edit_req_pk)
        return

    extra_data = extra_data or {}
    user = edit_req.user
    if not user and edit_req.property_request:
        user = edit_req.property_request.user
        if not user and getattr(edit_req.property_request, "service_listing", None):
            srv = edit_req.property_request.service_listing
            user = getattr(srv, "user", None) or (getattr(srv.provider, "user", None) if getattr(srv, "provider", None) else None)
    elif not user and edit_req.builder_project:
        user = edit_req.builder_project.builder

    payload = None
    title = ""
    body = ""

    if event_type == "submitted":
        payload = build_edit_request_submitted_payload(edit_req)
        title = payload["title"]
        body = payload["message"]

        # 1. Alert admin team
        try:
            InAppNotification.broadcast_to_admins(
                title=title,
                message=body,
                notification_type=NotificationType.PROPERTY,
                action_url=payload.get("action_url", ""),
                send_push=True,
            )
        except Exception as exc:
            logger.warning("Admin broadcast failed for edit request submission: %s", exc)

        try:
            post_webhook(payload)
        except Exception as exc:
            logger.warning("Webhook failed for edit request submission: %s", exc)

        # 2. Acknowledge owner / submitter
        if user:
            owner_title = "Edit Request Submitted 📋"
            owner_body = f"Your change request {edit_req.change_id} has been submitted for admin review. Your listing remains active."
            owner_view_url = payload.get("owner_view_url") or ""
            submitter_payload = {**payload, "action_url": owner_view_url}
            _send_to_user(user, owner_title, owner_body, submitter_payload)
            _send_email_to_user(user, owner_title, owner_body, owner_view_url)
        return

    elif event_type == "approved":
        payload = build_edit_request_approved_payload(edit_req)
        title = payload["title"]
        body = payload["message"]

    elif event_type == "rejected":
        reason = extra_data.get("reason", "")
        payload = build_edit_request_rejected_payload(edit_req, reason=reason)
        title = payload["title"]
        body = payload["message"]

    elif event_type == "needs_revision":
        rev_notes = extra_data.get("revision_notes", "")
        payload = build_edit_request_revision_payload(edit_req, revision_notes=rev_notes)
        title = payload["title"]
        body = payload["message"]

    elif event_type == "reset_quota":
        reason = extra_data.get("reason", "")
        payload = build_edit_request_quota_reset_payload(edit_req, reason=reason)
        title = payload["title"]
        body = payload["message"]

    elif event_type == "cancelled":
        payload = build_edit_request_cancelled_payload(edit_req)
        title = payload["title"]
        body = payload["message"]

    if payload and user:
        _send_to_user(user, title, body, payload)
        _send_email_to_user(user, title, body, payload.get("action_url", ""))


