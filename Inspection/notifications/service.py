import logging

from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook

from .payloads import (
    build_inspection_booked_payload,
    build_inspection_status_changed_payload,
    build_inspection_reminder_payload,
)

logger = logging.getLogger(__name__)

_PAYLOAD_BUILDERS = {
    "inspection_booked": build_inspection_booked_payload,
    "inspection_status_changed": build_inspection_status_changed_payload,
    "inspection_reminder": lambda slot: build_inspection_reminder_payload(slot, "Upcoming"),
}


def _get_role_aware_content(user, ntype, payload, slot, listing=None):
    """
    Returns (title, body, action_url) tailored specifically to the recipient's role:
    Owner vs CityNest Field Agent vs Admin.
    """
    user_role = str(getattr(user, "role", "") or "").upper()
    is_agent = (user_role in ("CITY_NEST_AGENT", "AGENT") or (slot.agent and user.id == slot.agent.id))
    is_admin = (user_role == "ADMIN" or getattr(user, "is_superuser", False))

    listing_title = getattr(listing, "listing_title", "") or slot.listing_id
    dt = slot.slot_start or slot.scheduled_datetime
    time_str = dt.strftime("%d %b, %I:%M %p") if dt else "Scheduled time"

    if is_agent:
        action_url = f"/agent/properties/{slot.listing_id}"
        owner_name = getattr(listing, "contact_name", None) or slot.buyer_name or "Owner"
        owner_phone = getattr(listing, "contact_phone", None) or slot.buyer_mobile or ""
        phone_part = f" (📞 {owner_phone})" if owner_phone else ""
        addr = getattr(listing, "full_address", "") or getattr(listing, "locality", "") or ""
        city = getattr(listing, "city", "")
        loc_part = f" at {addr}, {city}" if (addr or city) else ""

        if ntype == "inspection_booked":
            title = "New Verification Assigned 📍"
            body = f"You are assigned to verify '{listing_title}' ({slot.listing_id}) on {time_str}{loc_part}. Owner: {owner_name}{phone_part}."
        elif ntype == "inspection_status_changed":
            if slot.status == "rescheduled":
                title = "Inspection Rescheduled 🕒"
                body = f"Owner rescheduled verification visit for '{listing_title}' to {time_str}. Please update your schedule."
            elif slot.status == "cancelled":
                title = "Inspection Cancelled ⚠️"
                body = f"Scheduled inspection for '{listing_title}' on {time_str} was cancelled."
            elif slot.status == "in_progress":
                title = "Inspection In Progress 📋"
                body = f"Verification checklist in progress for '{listing_title}'."
            elif slot.status == "completed":
                title = "Inspection Completed 🌟"
                body = f"Physical verification for '{listing_title}' has been successfully completed."
            else:
                title = "Inspection Status Updated"
                body = f"Inspection for '{listing_title}' is now {slot.status.upper()}."
        elif ntype == "inspection_reminder":
            timing = payload.get("timing") or "Upcoming"
            title = f"Inspection Reminder ({timing}) ⏰"
            body = f"Upcoming inspection for '{listing_title}' at {dt.strftime('%I:%M %p') if dt else time_str}. Owner: {owner_name}{phone_part}."
        else:
            title = "Inspection Update"
            body = payload.get("message", "Inspection update")

    elif not is_admin:
        # Property Owner
        if slot.status == "completed":
            action_url = f"/owner/properties/{slot.listing_id}/payment-page"
        else:
            action_url = f"/owner/properties/{slot.listing_id}"

        agent_name = slot.agent.name if slot.agent else "CityNest Field Inspector"
        agent_phone = getattr(slot.agent, "mobile_number", "") if slot.agent else ""
        phone_part = f" (📞 {agent_phone})" if agent_phone else ""

        if ntype == "inspection_booked":
            title = "Inspection Visit Scheduled 📅"
            body = f"Field Agent {agent_name}{phone_part} is confirmed for your property verification on {time_str}. Please ensure the premises are accessible."
        elif ntype == "inspection_status_changed":
            if slot.status == "rescheduled":
                title = "Inspection Rescheduled 🕒"
                body = f"Your verification appointment for '{listing_title}' has been moved to {time_str}."
            elif slot.status == "cancelled":
                title = "Inspection Appointment Cancelled ⚠️"
                reason_part = f" Reason: {slot.remarks}" if slot.remarks else ""
                body = f"The inspection appointment for '{listing_title}' has been cancelled.{reason_part}"
            elif slot.status == "in_progress":
                title = "Inspector On-Site 📍"
                body = f"Field Agent {agent_name} has arrived at your property and started the verification checklist."
            elif slot.status == "completed":
                title = "Property Verified Successfully! 🎉"
                body = f"Your property '{listing_title}' has been physically verified with the CityNest Verified Badge."
            else:
                title = "Inspection Update"
                body = f"Your inspection for '{listing_title}' status is now {slot.status.upper()}."
        elif ntype == "inspection_reminder":
            timing = payload.get("timing") or "Upcoming"
            title = f"Inspection Visit Reminder ({timing}) ⏰"
            body = f"Reminder: On-site verification inspection for '{listing_title}' is scheduled for {time_str}. Please ensure someone is present."
        else:
            title = "Inspection Update"
            body = payload.get("message", "Inspection update")

    else:
        # Admin
        action_url = "/admin/inspection/queue/"
        if ntype == "inspection_booked":
            title = "New Inspection Booked"
            agent_str = f"Assigned: {slot.agent.name}" if slot.agent else "Unassigned"
            body = f"Inspection booked for {slot.listing_id} on {time_str}. {agent_str}."
        elif ntype == "inspection_status_changed":
            title = f"Inspection {slot.status.title()}"
            body = f"Inspection #{slot.id} for {slot.listing_id} is now {slot.status.upper()}."
        else:
            title = "Inspection Update"
            body = payload.get("message", f"Inspection update for {slot.listing_id}")

    return title, body, action_url


def _send_to_user(user, ntype, payload, slot, listing=None):
    title, body, action_url = _get_role_aware_content(user, ntype, payload, slot, listing)
    payload_with_url = {**payload, "action_url": action_url}

    if user and getattr(user, "fcm_token", None) and title and body:
        try:
            send_fcm_notification(user.fcm_token, title, body, payload_with_url)
        except Exception as exc:
            logger.exception("FCM failed ntype=%s user_pk=%s: %s", ntype, getattr(user, "pk", None), exc)
    try:
        post_webhook(payload_with_url)
    except Exception as exc:
        logger.exception("Webhook failed ntype=%s user_pk=%s: %s", ntype, getattr(user, "pk", None), exc)

    # In-App Notification Inbox bridge
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        if user and title and body:
            InAppNotification.send_notification(
                recipient=user,
                title=title,
                message=body,
                notification_type=NotificationType.INSPECTION,
                action_url=action_url,
            )
    except Exception as exc:
        logger.exception("InAppNotification failed in Inspection service: %s", exc)


def dispatch_inspection_notifications(slot_pk: int, notification_types: list) -> None:
    from Inspection.models import InspectionSlot
    from LoginAccess.models import Admin
    from Listings.models import PropertyListing

    try:
        slot = InspectionSlot.objects.select_related("agent").get(pk=slot_pk)
    except InspectionSlot.DoesNotExist:
        logger.error("dispatch_inspection_notifications: slot pk=%s not found", slot_pk)
        return

    listing = PropertyListing.objects.filter(listing_id=slot.listing_id).first()

    for ntype in notification_types:
        builder = _PAYLOAD_BUILDERS.get(ntype)
        if not builder:
            logger.warning("Unknown inspection notification type: %s", ntype)
            continue

        try:
            payload = builder(slot)
        except Exception as exc:
            logger.exception("Payload build failed ntype=%s slot_pk=%s: %s", ntype, slot_pk, exc)
            continue

        # 1. Notify Assigned Agent
        if slot.agent:
            _send_to_user(slot.agent, ntype, payload, slot, listing=listing)

        # 2. Notify Admins
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, ntype, payload, slot, listing=listing)

        # 3. Notify Property Owner
        try:
            if listing and listing.user:
                owner_user = Admin.objects.filter(user_id=listing.user).first()
                if owner_user and (not slot.agent or owner_user.id != slot.agent.id):
                    _send_to_user(owner_user, ntype, payload, slot, listing=listing)
        except Exception as exc:
            logger.warning("Could not notify listing owner for slot %s: %s", slot_pk, exc)
