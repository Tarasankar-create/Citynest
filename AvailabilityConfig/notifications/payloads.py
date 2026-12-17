def build_agent_absent_admin_payload(availability) -> dict:
    agent = availability.agent
    status_label = "ON LEAVE" if availability.availability_status == "on_leave" else "ABSENT"
    return {
        "notification_type": "agent_absent",
        "agent_user_id": agent.user_id,
        "agent_name": agent.name,
        "date": availability.date.isoformat(),
        "status": availability.availability_status,
        "remarks": availability.remarks,
        "message": (
            f"Agent {agent.user_id} ({agent.name}) has been marked {status_label} on {availability.date}."
        ),
    }

