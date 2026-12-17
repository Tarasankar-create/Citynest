def build_inspection_booked_payload(slot) -> dict:
    agent = slot.agent
    dt = slot.slot_start or slot.scheduled_datetime
    dt_str = dt.strftime('%d %b %Y, %I:%M %p') if dt else "Scheduled time"
    return {
        "notification_type": "inspection_booked",
        "slot_id": slot.id,
        "listing_id": slot.listing_id,
        "buyer_name": slot.buyer_name,
        "buyer_mobile": slot.buyer_mobile,
        "scheduled_datetime": (
            slot.scheduled_datetime.isoformat() if slot.scheduled_datetime else None
        ),
        "slot_start": slot.slot_start.isoformat() if slot.slot_start else None,
        "slot_end": slot.slot_end.isoformat() if slot.slot_end else None,
        "status": slot.status,
        "agent_user_id": agent.user_id if agent else None,
        "agent_name": agent.name if agent else None,
        "remarks": slot.remarks,
        "message": (
            f"New inspection booked for Listing {slot.listing_id} on {dt_str} by {slot.buyer_name}."
        ),
    }


def build_inspection_status_changed_payload(slot) -> dict:
    return {
        "notification_type": "inspection_status_changed",
        "slot_id": slot.id,
        "listing_id": slot.listing_id,
        "buyer_name": slot.buyer_name,
        "slot_start": slot.slot_start.isoformat() if slot.slot_start else None,
        "slot_end": slot.slot_end.isoformat() if slot.slot_end else None,
        "status": slot.status,
        "remarks": slot.remarks,
        "message": (
            f"Inspection slot #{slot.id} for Listing {slot.listing_id} "
            f"status changed to '{slot.status.upper()}'."
        ),
    }


def build_inspection_reminder_payload(slot, timing_label: str) -> dict:
    dt = slot.slot_start or slot.scheduled_datetime
    dt_str = dt.strftime('%d %b %Y, %I:%M %p') if dt else "Scheduled time"
    return {
        "notification_type": "inspection_reminder",
        "timing": timing_label,
        "slot_id": slot.id,
        "listing_id": slot.listing_id,
        "buyer_name": slot.buyer_name,
        "buyer_mobile": slot.buyer_mobile,
        "scheduled_datetime": (
            slot.scheduled_datetime.isoformat() if slot.scheduled_datetime else None
        ),
        "slot_start": slot.slot_start.isoformat() if slot.slot_start else None,
        "slot_end": slot.slot_end.isoformat() if slot.slot_end else None,
        "status": slot.status,
        "message": (
            f"Reminder ({timing_label}): Inspection for listing {slot.listing_id} with "
            f"{slot.buyer_name} is scheduled at {dt_str}."
        ),
    }
