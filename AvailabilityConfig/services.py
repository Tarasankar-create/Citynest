from .models import AgentAvailability, AvailabilityStatus


def is_agent_available(agent, date, start_time=None, end_time=None) -> bool:
    """True if the agent has a 'present' or 'half_day' record for the date, and — if a
    start/end window is given — that window fits inside the agent's configured
    working hours."""
    record = AgentAvailability.objects.filter(agent=agent, date=date).first()
    if not record or record.availability_status not in (
        AvailabilityStatus.PRESENT,
        AvailabilityStatus.HALF_DAY,
    ):
        return False
    if start_time and end_time:
        if record.start_time and start_time < record.start_time:
            return False
        if record.end_time and end_time > record.end_time:
            return False
    return True


def get_agent_daily_status(agent, date) -> dict:
    """Availability snapshot for a single agent on a single date. No record for
    the date means the agent is treated as unavailable."""
    record = AgentAvailability.objects.filter(agent=agent, date=date).first()
    is_free = bool(
        record
        and record.availability_status in (AvailabilityStatus.PRESENT, AvailabilityStatus.HALF_DAY)
    )
    return {
        "availability_status": record.availability_status if record else None,
        "start_time": record.start_time if record else None,
        "end_time": record.end_time if record else None,
        "is_busy": not is_free,
        "is_free": is_free,
    }


def apply_leave_approval(agent, date, remarks="Approved leave"):
    """Hook for a future leave-management module: approving a leave request for
    a given agent/date should create or update the matching availability record
    as on_leave with no working hours. Not called by anything in this codebase
    yet — exposed for other modules to import."""
    obj, _ = AgentAvailability.objects.update_or_create(
        agent=agent,
        date=date,
        defaults={
            "availability_status": AvailabilityStatus.ON_LEAVE,
            "start_time": None,
            "end_time": None,
            "remarks": remarks,
        },
    )
    return obj
