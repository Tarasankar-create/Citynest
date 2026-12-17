import logging

from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from Listings.models import PropertyListing

from .payloads import (
    build_new_enquiry_owner_payload,
    build_new_enquiry_builder_payload,
    build_new_enquiry_admin_payload,
    build_lead_assigned_agent_payload,
    build_instant_callback_admin_payload,
    build_enquiry_status_updated_buyer_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", user.pk, exc)
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed for user_pk=%s: %s", user.pk, exc)

    # In-App Notification (Navbar Bell Dropdown)
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        role = getattr(user, "role", "")
        if role == "BUILDER_AGENT" and payload.get("enquiry_id"):
            action_url = f"/builder-agent/leads/prop_{payload.get('enquiry_id')}"
        elif role in ("OWNER", "BUILDER") and payload.get("enquiry_id"):
            action_url = f"/owner/leads?enquiry_id={payload.get('enquiry_id')}"
        elif role == "BUYER" and payload.get("listing_id"):
            action_url = f"/properties/{payload.get('listing_id')}"
        elif payload.get("enquiry_id"):
            action_url = f"/enquiries/{payload.get('enquiry_id')}"
        elif payload.get("callback_id") and role in ("OWNER", "BUILDER"):
            action_url = "/owner/leads"
        else:
            action_url = "/admin/leads"
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.LEAD,
            action_url=action_url,
        )
    except Exception as exc:
        logger.warning("InAppNotification failed in Enquiry service for user_pk=%s: %s", getattr(user, "pk", None), exc)


def dispatch_enquiry_notifications(enquiry_pk: int, notification_types: list) -> None:
    from Enquiry.models import Enquiry

    try:
        enquiry = Enquiry.objects.select_related("assigned_agent", "buyer").get(pk=enquiry_pk)
    except Enquiry.DoesNotExist:
        logger.error("dispatch_enquiry_notifications: Enquiry pk=%s not found", enquiry_pk)
        return

    is_call = (str(getattr(enquiry, "enquiry_type", "")).upper() == "CALL" or str(getattr(enquiry, "contact_type", "")).lower() == "call")

    # 1. Notify Admins
    if "new_enquiry_admin" in notification_types:
        admin_payload = build_new_enquiry_admin_payload(enquiry)
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        admin_title = "New Call Request Received" if is_call else "New Lead Received"
        admin_body = (
            f"Call request from {enquiry.name} ({enquiry.mobile}) for {enquiry.listing_id or 'General'}"
            if is_call else
            f"Lead from {enquiry.name} for {enquiry.listing_id or 'General'}"
        )
        for admin_user in admins.iterator():
            _send_to_user(
                admin_user,
                admin_title,
                admin_body,
                admin_payload,
            )

    # 2. Notify Assigned Agent (if assigned)
    if "lead_assigned_agent" in notification_types and enquiry.assigned_agent:
        agent_payload = build_lead_assigned_agent_payload(enquiry)
        agent_title = "New Call Request Assigned" if is_call else "New Lead Assigned"
        agent_body = (
            f"You have been assigned a call request for {enquiry.listing_id or 'General'}: {enquiry.name} ({enquiry.mobile})"
            if is_call else
            f"You have been assigned a lead for {enquiry.listing_id or 'General'}"
        )
        _send_to_user(
            enquiry.assigned_agent,
            agent_title,
            agent_body,
            agent_payload,
        )

    # 3. Notify Property Owner or Builder / Builder Agent (if listing_id exists)
    if "new_enquiry_owner" in notification_types and enquiry.listing_id:
        listing = PropertyListing.objects.filter(listing_id=enquiry.listing_id).first()
        if listing:
            owner = Admin.objects.filter(user_id=listing.user).first()
            if not owner and str(listing.user).isdigit():
                owner = Admin.objects.filter(pk=int(listing.user)).first()
            if owner:
                owner_payload = build_new_enquiry_owner_payload(enquiry, listing)
                owner_title = "New Call Request on Your Property" if is_call else "New Enquiry on Your Property"
                owner_body = (
                    f"{enquiry.name} ({enquiry.mobile}) requested a phone callback for {listing.listing_title}"
                    if is_call else
                    f"{enquiry.name} enquired about {listing.listing_title}"
                )
                _send_to_user(
                    owner,
                    owner_title,
                    owner_body,
                    owner_payload,
                )
        else:
            # Check if listing_id belongs to a BuilderProject
            from Builder.models import BuilderProject
            proj = BuilderProject.objects.filter(project_id=enquiry.listing_id).first()
            if not proj and str(enquiry.listing_id).isdigit():
                proj = BuilderProject.objects.filter(pk=int(enquiry.listing_id)).first()
            if proj and proj.builder:
                builder_payload = build_new_enquiry_builder_payload(enquiry, proj)
                builder_title = "New Call Request on Your Project" if is_call else "New Lead on Your Project"
                builder_body = (
                    f"{enquiry.name} ({enquiry.mobile}) requested a phone callback for {proj.project_name}"
                    if is_call else
                    f"{enquiry.name} enquired about {proj.project_name}"
                )
                _send_to_user(
                    proj.builder,
                    builder_title,
                    builder_body,
                    builder_payload,
                )

    # 4. Notify Prospective Buyer confirming their enquiry or call request
    if enquiry.buyer:
        target_name = enquiry.listing_id or "Property"
        if is_call:
            buyer_title = "Call Request Sent"
            buyer_body = f"Your call request for {target_name} has been sent to the owner/agent. They will contact you shortly."
        else:
            buyer_title = "Enquiry Submitted"
            buyer_body = f"Your enquiry for {target_name} has been submitted successfully."
        _send_to_user(
            enquiry.buyer,
            buyer_title,
            buyer_body,
            {
                "notification_type": "call_request_submitted" if is_call else "enquiry_submitted",
                "enquiry_id": enquiry.id,
                "listing_id": enquiry.listing_id,
            },
        )


def dispatch_callback_notifications(callback_pk: int) -> None:
    from Enquiry.models import InstantCallback
    import re
    from Listings.models import PropertyListing
    from Builder.models import BuilderProject

    try:
        callback = InstantCallback.objects.get(pk=callback_pk)
    except InstantCallback.DoesNotExist:
        logger.error("dispatch_callback_notifications: Callback pk=%s not found", callback_pk)
        return

    payload = build_instant_callback_admin_payload(callback)
    admins = Admin.objects.filter(role="ADMIN", is_active=True)
    for admin_user in admins.iterator():
        _send_to_user(
            admin_user,
            "Instant Callback Request",
            f"Callback requested by {callback.name} ({callback.mobile})",
            payload,
        )

    # Resolve property & owner if callback has reference in notes
    item_id = None
    if callback.notes:
        match = re.search(r"Interested in (?:Project/Listing|Property|Listing|Project):\s*([A-Za-z0-9_\-]+)", callback.notes)
        if match:
            item_id = match.group(1).strip()

    target_prop = None
    target_owner = None
    if item_id:
        listing = PropertyListing.objects.filter(listing_id=item_id).first()
        if listing:
            target_prop = listing.listing_title
            target_owner = Admin.objects.filter(user_id=listing.user).first()
            if not target_owner and str(listing.user).isdigit():
                target_owner = Admin.objects.filter(pk=int(listing.user)).first()
        else:
            proj = BuilderProject.objects.filter(project_id=item_id).first()
            if not proj and item_id.isdigit():
                proj = BuilderProject.objects.filter(pk=int(item_id)).first()
            if proj:
                target_prop = proj.project_name
                target_owner = proj.builder

    # Notify Property Owner / Builder
    if target_owner:
        owner_payload = {
            "notification_type": "instant_callback_owner",
            "callback_id": callback.id,
            "listing_id": item_id or "",
            "buyer_name": callback.name,
            "buyer_mobile": callback.mobile,
            "preferred_time": callback.preferred_time,
            "message": f"Instant callback requested by {callback.name} ({callback.mobile}) for {target_prop or item_id}. Preferred: {callback.preferred_time}.",
        }
        _send_to_user(
            target_owner,
            "Instant Callback Request",
            f"{callback.name} ({callback.mobile}) requested a callback for {target_prop or item_id}. Preferred: {callback.preferred_time}.",
            owner_payload,
        )

    # Notify Buyer if registered
    buyer_user = None
    if callback.mobile:
        short_m = callback.mobile[-10:] if len(callback.mobile) >= 10 else callback.mobile
        buyer_user = Admin.objects.filter(mobile_number__endswith=short_m).first()
    if buyer_user:
        buyer_payload = {
            "notification_type": "instant_callback_buyer",
            "callback_id": callback.id,
            "preferred_time": callback.preferred_time,
            "message": f"Your callback request ({callback.preferred_time}) has been registered.",
        }
        _send_to_user(
            buyer_user,
            "Callback Request Confirmed",
            f"Your instant callback request ({callback.preferred_time}) was received. Our team / property owner will call you shortly.",
            buyer_payload,
        )


def dispatch_enquiry_status_updated_notification(enquiry_pk: int, new_status: str, notes: str = "") -> None:
    from Enquiry.models import Enquiry

    try:
        enquiry = Enquiry.objects.select_related("buyer").get(pk=enquiry_pk)
    except Enquiry.DoesNotExist:
        return

    payload = build_enquiry_status_updated_buyer_payload(enquiry, new_status, notes)

    # 1. Notify prospective buyer (push / in-app for registered accounts)
    if enquiry.buyer:
        _send_to_user(
            enquiry.buyer,
            f"Inquiry Update: {payload['status_label']}",
            payload["message"],
            payload,
        )
    elif enquiry.email:
        # Fallback email notification for guest buyers without an account
        try:
            from LoginAccess.notifications.service import send_notification_email
            target_title = enquiry.listing_id or "CityNest Property"
            send_notification_email(
                recipient_email=enquiry.email,
                subject=f"CityNest Update: {payload['status_label']}",
                title=f"Update on your inquiry ({target_title})",
                message=payload["message"],
                action_url=f"/properties/{enquiry.listing_id}" if enquiry.listing_id else "",
                action_text="View Property",
            )
        except Exception as exc:
            logger.warning("Guest buyer notification email failed: %s", exc)

    # 2. If status is 'closed', also notify the property owner or builder agent
    if new_status == "closed" and enquiry.listing_id:
        try:
            from Listings.models import PropertyListing
            from Builder.models import BuilderProject
            prop = PropertyListing.objects.filter(listing_id=enquiry.listing_id).first()
            if prop:
                owner = Admin.objects.filter(user_id=prop.user).first()
                if owner:
                    _send_to_user(
                        owner,
                        f"Enquiry Closed: {prop.listing_title}",
                        f"The inquiry from {enquiry.name} has been marked as closed.",
                        {"notification_type": "enquiry_closed", "enquiry_id": enquiry.pk, "listing_id": prop.listing_id},
                    )
            else:
                proj = BuilderProject.objects.filter(project_id=enquiry.listing_id).first()
                if not proj and str(enquiry.listing_id).isdigit():
                    proj = BuilderProject.objects.filter(pk=int(enquiry.listing_id)).first()
                if proj and proj.builder:
                    _send_to_user(
                        proj.builder,
                        f"Enquiry Closed: {proj.project_name}",
                        f"The lead from {enquiry.name} has been marked as closed.",
                        {"notification_type": "enquiry_closed", "enquiry_id": enquiry.pk, "listing_id": proj.project_id},
                    )
        except Exception as exc:
            logger.warning("Owner notification on enquiry closed failed: %s", exc)

