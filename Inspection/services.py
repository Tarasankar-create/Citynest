import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional, Tuple
from django.db import models, transaction
from django.utils import timezone

from Inspection.models import InspectionSlot, InspectionStatus
from LoginAccess.models import Admin, UserRoles

logger = logging.getLogger(__name__)


def get_cooldown_timedelta() -> timedelta:
    """Returns dynamic cooldown buffer timedelta configured by admin in BusinessHoursConfig."""
    try:
        from AvailabilityConfig.models import BusinessHoursConfig
        config = BusinessHoursConfig.get_config()
        return timedelta(minutes=config.cooldown_gap_minutes)
    except Exception:
        return timedelta(minutes=30)


def get_slot_duration_timedelta() -> timedelta:
    """Returns dynamic slot duration timedelta configured by admin in BusinessHoursConfig."""
    try:
        from AvailabilityConfig.models import BusinessHoursConfig
        config = BusinessHoursConfig.get_config()
        return timedelta(minutes=config.slot_duration_minutes)
    except Exception:
        return timedelta(minutes=60)


def assign_available_agent(listing_id: str, scheduled_datetime, buffer_minutes: Optional[int] = None):
    """
    Intelligently assigns an available City Nest Field Agent to an inspection slot.
    
    Criteria & Priorities:
    1. Collision Avoidance: Agent must NOT have an active inspection (pending, confirmed, rescheduled)
       within +/- buffer_minutes of the requested scheduled_datetime.
    2. Leave / Roster Check: Agent must NOT be marked 'absent' or 'on_leave' in AgentAvailability.
    3. Dedicated Agent Priority: If the property listing already has an assigned_agent and they are
       free from clashes, assign them first.
    4. City Matching: If listing has a known city, prioritize agents assigned to that city in AgentCityAssignment.
    5. Load Balancing: Among free candidates, choose the agent with the fewest inspections booked on that date.
    
    Returns:
        Admin instance or None if no eligible agent is available.
    """
    if not scheduled_datetime:
        return None

    if timezone.is_naive(scheduled_datetime):
        scheduled_datetime = timezone.make_aware(scheduled_datetime, timezone.get_current_timezone())

    if buffer_minutes is None:
        try:
            from AvailabilityConfig.models import BusinessHoursConfig
            config = BusinessHoursConfig.get_config()
            buffer_minutes = config.cooldown_gap_minutes
        except Exception:
            buffer_minutes = 30

    slot_date = scheduled_datetime.date()
    slot_time = scheduled_datetime.time()
    slot_duration = get_slot_duration_timedelta()
    slot_end_datetime = scheduled_datetime + slot_duration
    slot_end_time = slot_end_datetime.time()
    window_start = scheduled_datetime - timedelta(minutes=buffer_minutes)
    window_end = scheduled_datetime + timedelta(minutes=buffer_minutes)

    # 0. Global Holiday Check (DateRule)
    try:
        from AvailabilityConfig.models import DateRule
        holiday = DateRule.objects.filter(date=slot_date, is_open=False).first()
        if holiday:
            logger.info("Auto-assign: Slot date %s is a declared closed holiday (%s)", slot_date, holiday.reason)
            return None
    except Exception as exc:
        logger.warning("Could not check holiday rules: %s", exc)

    # 1. Identify Busy Agents (currently in an inspection or within buffer)
    busy_agent_ids = set(
        InspectionSlot.objects.filter(
            scheduled_datetime__range=(window_start, window_end),
            status__in=[
                InspectionStatus.PENDING,
                InspectionStatus.CONFIRMED,
                InspectionStatus.IN_PROGRESS,
                InspectionStatus.RESCHEDULED,
            ],
            agent__isnull=False,
        ).values_list("agent_id", flat=True)
    )

    # 2. Identify Unavailable Agents (marked absent, on leave, outside shift hours, or blocked by inspector override)
    try:
        from AvailabilityConfig.models import (
            AgentAvailability,
            AvailabilityStatus,
            SlotOverrideAction,
            SlotOverrideRule,
            SlotOverrideType,
        )
        day_records = {
            rec.agent_id: rec
            for rec in AgentAvailability.objects.filter(date=slot_date)
        }
        unavailable_agent_ids = set()
        for ag_id, rec in day_records.items():
            if rec.availability_status in [AvailabilityStatus.ABSENT, AvailabilityStatus.ON_LEAVE]:
                unavailable_agent_ids.add(ag_id)
            elif rec.start_time and slot_time < rec.start_time:
                unavailable_agent_ids.add(ag_id)
            elif rec.end_time and slot_end_time > rec.end_time:
                unavailable_agent_ids.add(ag_id)

        # Check inspector-specific slot overrides (e.g. personal appointment block)
        blocked_inspectors = set(
            SlotOverrideRule.objects.filter(
                rule_type=SlotOverrideType.INSPECTOR,
                action=SlotOverrideAction.BLOCK,
            ).filter(
                models.Q(date=slot_date)
                | models.Q(date__isnull=True, weekday=slot_date.weekday())
                | models.Q(date__isnull=True, weekday__isnull=True)
            ).filter(
                start_time__lt=slot_end_time,
                end_time__gt=slot_time,
            ).values_list("inspector_id", flat=True)
        )
        unavailable_agent_ids.update(blocked_inspectors)
    except Exception as exc:
        logger.warning("Could not query AgentAvailability or SlotOverrideRule: %s", exc)
        day_records = {}
        unavailable_agent_ids = set()

    excluded_ids = busy_agent_ids | unavailable_agent_ids

    # 3. Base Eligible Agents Pool
    eligible_agents = Admin.objects.filter(
        role=UserRoles.CITY_NEST_AGENT,
        is_active=True,
    ).exclude(pk__in=excluded_ids)

    if not eligible_agents.exists():
        logger.info(
            "Auto-assign: No eligible agents found for listing=%s at %s (busy=%s, unavailable=%s)",
            listing_id, scheduled_datetime, busy_agent_ids, unavailable_agent_ids,
        )
        return None

    # 4. Check Property's Dedicated Agent Priority
    listing = None
    try:
        from Listings.models import PropertyListing
        listing = PropertyListing.objects.select_related("assigned_agent").filter(listing_id=listing_id).first()
    except Exception as exc:
        logger.warning("Could not query PropertyListing: %s", exc)

    if listing and listing.assigned_agent_id:
        if eligible_agents.filter(pk=listing.assigned_agent_id).exists():
            logger.info(
                "Auto-assign: Dedicated listing agent %s selected for listing=%s",
                listing.assigned_agent.user_id, listing_id
            )
            return listing.assigned_agent

    # 5. City Matching Priority & Territory Boundary
    candidate_qs = eligible_agents
    if listing and listing.city:
        try:
            from Listings.models import AgentCityAssignment
            has_assignments = AgentCityAssignment.objects.exists()
            city_agent_ids = set(
                AgentCityAssignment.objects.filter(
                    assigned_city__iexact=listing.city.strip()
                ).values_list("agent_id", flat=True)
            )
            if city_agent_ids:
                city_matched_qs = eligible_agents.filter(pk__in=city_agent_ids)
                if city_matched_qs.exists():
                    candidate_qs = city_matched_qs
                    logger.info(
                        "Auto-assign: Found %s city-matched candidate(s) for city '%s'",
                        city_matched_qs.count(), listing.city
                    )
                else:
                    logger.info("Auto-assign: All agents assigned to city '%s' are busy or on leave", listing.city)
                    return None
            elif has_assignments:
                logger.info("Auto-assign: No agents assigned to city '%s'", listing.city)
                return None
        except Exception as exc:
            logger.warning("Could not query AgentCityAssignment: %s", exc)

    # Prefer agents who are explicitly rostered with PRESENT or HALF_DAY within shift hours
    present_agent_ids = {
        ag_id for ag_id, rec in day_records.items()
        if rec.availability_status in (AvailabilityStatus.PRESENT, AvailabilityStatus.HALF_DAY)
        and (not rec.start_time or slot_time >= rec.start_time)
        and (not rec.end_time or slot_end_time <= rec.end_time)
    }
    present_candidates = candidate_qs.filter(pk__in=present_agent_ids)
    if present_candidates.exists():
        candidate_qs = present_candidates

    # 6. Load Balancing: Pick candidate with fewest inspections on that date
    candidates_annotated = candidate_qs.annotate(
        day_inspections_count=models.Count(
            "inspection_slots",
            filter=models.Q(
                inspection_slots__scheduled_datetime__date=slot_date,
                inspection_slots__status__in=[
                    InspectionStatus.PENDING,
                    InspectionStatus.CONFIRMED,
                    InspectionStatus.IN_PROGRESS,
                    InspectionStatus.RESCHEDULED,
                ],
            ),
        )
    )

    if not candidates_annotated.exists():
        return None

    min_count = candidates_annotated.aggregate(models.Min("day_inspections_count"))["day_inspections_count__min"]
    tied_candidates = list(candidates_annotated.filter(day_inspections_count=min_count))

    # Tie-break: Pick randomly among tied least-loaded agents
    import secrets
    selected_agent = secrets.choice(tied_candidates)

    logger.info(
        "Auto-assign: Selected agent %s (%s) with %s inspection(s) today (tied out of %s) for listing=%s",
        selected_agent.name, selected_agent.user_id, min_count, len(tied_candidates), listing_id
    )
    return selected_agent


def execute_post_payment_assignment(slot_id: int, assigned_by=None) -> Tuple[bool, Optional[Admin], str]:
    """
    Executes automated agent assignment for a confirmed inspection slot after payment.
    Criteria:
    1. Creator inspector priority (if created by an inspector and they are free).
    2. Least loaded eligible inspector on that day in the listing's city.
    3. Random tie-break among tied candidates.
    4. Logs to InspectionAssignmentLog.
    5. Dispatches notifications.
    """
    from Inspection.models import AssignmentActionType, InspectionAssignmentLog
    from Inspection.notifications.service import dispatch_inspection_notifications
    from LoginAccess.models import Admin, InAppNotification, NotificationType, UserRoles

    with transaction.atomic():
        slot = InspectionSlot.objects.select_for_update().filter(pk=slot_id).first()
        if not slot:
            return False, None, "Inspection slot not found."

        if slot.status == InspectionStatus.CONFIRMED and slot.agent_id:
            return True, slot.agent, "Already assigned."

        slot_time = slot.slot_start or slot.scheduled_datetime

        assigned_agent = None
        reason = ""

        # 1. Check if slot has a designated/held inspector who is eligible and free
        if slot.agent_id:
            held_agent = Admin.objects.filter(pk=slot.agent_id, is_active=True).first()
            if held_agent:
                cooldown = get_cooldown_timedelta()
                slot_duration = get_slot_duration_timedelta()
                slot_end_time = slot.slot_end or (slot_time + slot_duration)
                has_collision = InspectionSlot.objects.filter(
                    agent=held_agent,
                    status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
                    slot_start__lt=slot_end_time + cooldown,
                    slot_end__gt=slot_time - cooldown,
                ).exclude(pk=slot.pk).exists()

                if not has_collision:
                    assigned_agent = held_agent
                    reason = f"Assigned to held/selected inspector ({held_agent.name})"

        # 2. Check if Creator Inspector is eligible and free
        if not assigned_agent and slot.created_by_agent_id:
            creator = Admin.objects.filter(pk=slot.created_by_agent_id, is_active=True).first()
            if creator:
                cooldown = get_cooldown_timedelta()
                slot_duration = get_slot_duration_timedelta()
                slot_end_time = slot.slot_end or (slot_time + slot_duration)
                # Check collision
                has_collision = InspectionSlot.objects.filter(
                    agent=creator,
                    status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
                    slot_start__lt=slot_end_time + cooldown,
                    slot_end__gt=slot_time - cooldown,
                ).exclude(pk=slot.pk).exists()

                if not has_collision:
                    assigned_agent = creator
                    reason = f"Assigned to booking creator ({creator.name})"

        # 3. General Auto-Assignment
        if not assigned_agent:
            assigned_agent = assign_available_agent(
                listing_id=slot.listing_id,
                scheduled_datetime=slot_time,
            )
            if assigned_agent:
                reason = f"Auto-assigned: least loaded agent today with tie-break selection"

        if assigned_agent:
            slot.agent = assigned_agent
            slot.status = InspectionStatus.CONFIRMED
            slot.save(update_fields=["agent", "status", "updated_at"])

            # Update PropertyListing if exists
            try:
                from Listings.models import PropertyListing
                PropertyListing.objects.filter(listing_id=slot.listing_id).update(
                    assigned_agent=assigned_agent,
                    verification_status="assigned",
                    slot_booking_datetime=slot_time,
                )
            except Exception as exc:
                logger.warning("Could not sync PropertyListing: %s", exc)

            # Log Assignment
            InspectionAssignmentLog.objects.create(
                slot=slot,
                assigned_agent=assigned_agent,
                assigned_by=assigned_by,
                action_type=AssignmentActionType.AUTO_ASSIGN,
                reason=reason,
                was_forced=False,
            )

            try:
                dispatch_inspection_notifications(slot.pk, ["inspection_booked"])
            except Exception as exc:
                logger.warning("Could not dispatch notifications: %s", exc)

            return True, assigned_agent, reason
        else:
            # Edge case: No agent free
            slot.status = InspectionStatus.UNASSIGNED_ALERT
            slot.save(update_fields=["status", "updated_at"])

            try:
                from LoginAccess.models import Admin, InAppNotification, NotificationType, UserRoles
                admins = Admin.objects.filter(is_active=True).filter(
                    models.Q(is_admin=True) | models.Q(is_superuser=True) | models.Q(role=UserRoles.ADMIN)
                )
                for adm in admins:
                    InAppNotification.send_notification(
                        recipient=adm,
                        title="URGENT: Inspection Paid but Unassigned",
                        message=f"No available agent found for {slot.listing_id} at {slot_time}. Please manually assign an inspector.",
                        notification_type=NotificationType.PROPERTY,
                        action_url=f"/admin/inspections/{slot.pk}",
                    )
            except Exception as exc:
                logger.warning("Admin alert failed: %s", exc)

            return False, None, "No available field agent found in this city."


def manual_assign_agent(
    slot_id: int,
    agent_id: int,
    admin_user: Admin,
    force: bool = False,
    note: str = "",
) -> Dict[str, Any]:
    """
    Allows Admin to manually assign or change the inspector on any booking.
    Warns if the chosen inspector is busy, and allows forcing the assignment with force=True.
    Notifies both old and new inspectors.
    """
    from Inspection.models import AssignmentActionType, InspectionAssignmentLog
    from Inspection.notifications.service import dispatch_inspection_notifications
    from LoginAccess.models import InAppNotification, NotificationType

    slot = InspectionSlot.objects.filter(pk=slot_id).first()
    if not slot:
        return {"success": False, "detail": "Inspection slot not found."}

    new_agent = Admin.objects.filter(pk=agent_id, is_active=True).first()
    if not new_agent:
        return {"success": False, "detail": "Selected agent not found or inactive."}

    slot_time = slot.slot_start or slot.scheduled_datetime
    cooldown = get_cooldown_timedelta()
    slot_duration = get_slot_duration_timedelta()
    slot_end_time = slot.slot_end or (slot_time + slot_duration)

    # Check Collision
    clashing_slots = InspectionSlot.objects.filter(
        agent=new_agent,
        status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
        slot_start__lt=slot_end_time + cooldown,
        slot_end__gt=slot_time - cooldown,
    ).exclude(pk=slot.pk)

    if clashing_slots.exists() and not force:
        clash = clashing_slots.first()
        return {
            "success": False,
            "is_busy": True,
            "warning": True,
            "detail": f"Inspector {new_agent.name} is already booked on another visit ({clash.listing_id} at {clash.slot_start.strftime('%I:%M %p')}). Send force=true to override.",
        }

    old_agent = slot.agent
    slot.agent = new_agent
    slot.status = InspectionStatus.CONFIRMED
    slot.save(update_fields=["agent", "status", "updated_at"])

    # Update Listing
    try:
        from Listings.models import PropertyListing
        PropertyListing.objects.filter(listing_id=slot.listing_id).update(
            assigned_agent=new_agent,
            verification_status="assigned",
        )
    except Exception:
        pass

    # Log
    log_reason = f"Admin override by {admin_user.name or admin_user.user_id}."
    if force and clashing_slots.exists():
        log_reason += " (Forced despite existing booking conflict)."
    if note:
        log_reason += f" Note: {note}"

    InspectionAssignmentLog.objects.create(
        slot=slot,
        assigned_agent=new_agent,
        previous_agent=old_agent,
        assigned_by=admin_user,
        action_type=AssignmentActionType.ADMIN_FORCE if force else AssignmentActionType.ADMIN_MANUAL,
        reason=log_reason,
        was_forced=bool(force and clashing_slots.exists()),
    )

    # Notify old agent if reassigned
    if old_agent and old_agent.pk != new_agent.pk:
        try:
            InAppNotification.send_notification(
                recipient=old_agent,
                title="Inspection Reassigned Away",
                message=f"Inspection for {slot.listing_id} at {slot_time.strftime('%d %b, %I:%M %p')} has been reassigned to another agent.",
                notification_type=NotificationType.PROPERTY,
                action_url=f"/agent/inspections",
            )
        except Exception:
            pass

    # Notify new agent & admin
    try:
        dispatch_inspection_notifications(slot.pk, ["inspection_booked"])
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Successfully assigned {new_agent.name} to {slot.listing_id}.",
        "assigned_agent_id": new_agent.pk,
        "was_forced": bool(force and clashing_slots.exists()),
    }


def reschedule_slot(
    slot_id: int,
    new_slot_start: datetime,
    new_slot_end: datetime,
    requester_user: Optional[Admin] = None,
) -> Dict[str, Any]:
    """
    Reschedules an inspection slot.
    Keeps the same inspector if they are free at the new time; otherwise auto-assigns a new one.
    If nobody is free, rejects the reschedule and keeps the existing slot.
    Enforces a minimum 2-hour advance notice window for non-admin users.
    """
    from Inspection.models import AssignmentActionType, InspectionAssignmentLog
    from Inspection.notifications.service import dispatch_inspection_notifications

    with transaction.atomic():
        slot = InspectionSlot.objects.select_for_update().filter(pk=slot_id).first()
        if not slot:
            return {"success": False, "detail": "Inspection slot not found."}

        if slot.status in [InspectionStatus.COMPLETED, InspectionStatus.IN_PROGRESS, InspectionStatus.CANCELLED]:
            return {
                "success": False,
                "detail": f"Cannot reschedule an inspection slot that is already {slot.get_status_display().lower()} (status: {slot.status}).",
                "code": "CANNOT_RESCHEDULE_FINAL_STATUS",
            }

        if timezone.is_naive(new_slot_start):
            new_slot_start = timezone.make_aware(new_slot_start, timezone.get_current_timezone())
        if timezone.is_naive(new_slot_end):
            new_slot_end = timezone.make_aware(new_slot_end, timezone.get_current_timezone())

        # Advance notice check for non-admin users (minimum 2 hours notice)
        is_admin = False
        if requester_user:
            is_admin = bool(
                getattr(requester_user, "is_admin", False)
                or getattr(requester_user, "is_staff", False)
                or getattr(requester_user, "is_superuser", False)
                or str(getattr(requester_user, "role", "")).upper() == "ADMIN"
            )

        current_slot_time = slot.slot_start or slot.scheduled_datetime
        if current_slot_time and timezone.is_naive(current_slot_time):
            current_slot_time = timezone.make_aware(current_slot_time, timezone.get_current_timezone())

        if not is_admin and current_slot_time:
            if current_slot_time - timezone.now() < timedelta(hours=2):
                return {
                    "success": False,
                    "detail": "Rescheduling requires at least 2 hours advance notice before the scheduled inspection time. Please contact support or an admin for urgent assistance.",
                    "code": "ADVANCE_NOTICE_REQUIRED",
                }

        if new_slot_start <= timezone.now() + timedelta(minutes=30):
            return {"success": False, "detail": "New slot time must be at least 30 minutes in the future."}

    current_agent = slot.agent
    chosen_agent = None
    reason = ""

    # 1. Check if Current Agent is free at the new time
    if current_agent:
        # Check roster presence
        from AvailabilityConfig.models import AgentAvailability, AvailabilityStatus
        is_absent = AgentAvailability.objects.filter(
            agent=current_agent,
            date=new_slot_start.date(),
            availability_status__in=[AvailabilityStatus.ABSENT, AvailabilityStatus.ON_LEAVE],
        ).exists()

        if not is_absent:
            cooldown = get_cooldown_timedelta()
            # Check collision
            has_clash = InspectionSlot.objects.filter(
                agent=current_agent,
                status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
                slot_start__lt=new_slot_end + cooldown,
                slot_end__gt=new_slot_start - cooldown,
            ).exclude(pk=slot.pk).exists()

            if not has_clash:
                chosen_agent = current_agent
                reason = f"Retained same inspector ({current_agent.name}) for rescheduled visit"

    # 2. If current agent not free, auto-assign another free candidate
    if not chosen_agent:
        chosen_agent = assign_available_agent(
            listing_id=slot.listing_id,
            scheduled_datetime=new_slot_start,
        )
        if chosen_agent:
            reason = f"Original inspector was busy; auto-assigned {chosen_agent.name}"

    # 3. If nobody is free, REJECT reschedule and preserve existing slot!
    if not chosen_agent:
        return {
            "success": False,
            "detail": "No inspectors are available at the requested new time. Existing booking preserved.",
        }

    old_agent = slot.agent
    slot.slot_start = new_slot_start
    slot.slot_end = new_slot_end
    slot.scheduled_datetime = new_slot_start
    slot.agent = chosen_agent
    slot.status = InspectionStatus.CONFIRMED
    slot.save()

    # Update Listing
    try:
        from Listings.models import PropertyListing
        PropertyListing.objects.filter(listing_id=slot.listing_id).update(
            assigned_agent=chosen_agent,
            slot_booking_datetime=new_slot_start,
        )
    except Exception:
        pass

    # Log
    InspectionAssignmentLog.objects.create(
        slot=slot,
        assigned_agent=chosen_agent,
        previous_agent=old_agent,
        assigned_by=requester_user,
        action_type=AssignmentActionType.RESCHEDULE,
        reason=reason,
    )

    try:
        dispatch_inspection_notifications(slot.pk, ["inspection_status_changed"])
    except Exception:
        pass

    return {
        "success": True,
        "message": "Inspection rescheduled successfully.",
        "assigned_agent": chosen_agent.name,
        "slot_start": new_slot_start.isoformat(),
        "slot_end": new_slot_end.isoformat(),
    }


def reassign_absent_agent_bookings(agent_id: int, absent_date: date) -> int:
    """
    Cascaded reassignment when an inspector marks leave/absence.
    Finds all confirmed or in-progress visits on that date and reassigns them.
    If any cannot be reassigned, alerts platform admins.
    """
    from Inspection.models import AssignmentActionType, InspectionAssignmentLog
    from Inspection.notifications.service import dispatch_inspection_notifications
    from LoginAccess.models import InAppNotification, NotificationType

    affected_slots = InspectionSlot.objects.filter(
        agent_id=agent_id,
        scheduled_datetime__date=absent_date,
        status__in=[InspectionStatus.CONFIRMED, InspectionStatus.PENDING, InspectionStatus.RESCHEDULED],
    )

    reassigned_count = 0
    unassigned_slots = []

    for slot in affected_slots:
        replacement = assign_available_agent(
            listing_id=slot.listing_id,
            scheduled_datetime=slot.slot_start or slot.scheduled_datetime,
            buffer_minutes=30,
        )
        if replacement and replacement.pk != agent_id:
            old_agent = slot.agent
            slot.agent = replacement
            slot.status = InspectionStatus.CONFIRMED
            slot.save(update_fields=["agent", "status", "updated_at"])

            # Update Listing
            try:
                from Listings.models import PropertyListing
                PropertyListing.objects.filter(listing_id=slot.listing_id).update(
                    assigned_agent=replacement
                )
            except Exception:
                pass

            InspectionAssignmentLog.objects.create(
                slot=slot,
                assigned_agent=replacement,
                previous_agent=old_agent,
                action_type=AssignmentActionType.ABSENCE_REASSIGN,
                reason=f"Reassigned automatically because agent {old_agent.name or agent_id} marked absent.",
            )
            reassigned_count += 1
            try:
                dispatch_inspection_notifications(slot.pk, ["inspection_booked"])
            except Exception:
                pass
        else:
            # Cannot find replacement! Alert Admin and unassign absent inspector from slot and listing
            slot.status = InspectionStatus.UNASSIGNED_ALERT
            slot.agent = None
            slot.save(update_fields=["agent", "status", "updated_at"])
            unassigned_slots.append(slot)

            try:
                from Listings.models import PropertyListing
                PropertyListing.objects.filter(listing_id=slot.listing_id).update(
                    assigned_agent=None,
                    verification_status="unassigned_alert",
                )
            except Exception:
                pass

            # Fix 4: Immediately notify the customer / property owner
            try:
                from LoginAccess.models import Admin, InAppNotification, NotificationType
                from Listings.models import PropertyListing
                from LoginAccess.notifications.fcm import send_fcm_notification

                owner_user = None
                listing = PropertyListing.objects.filter(listing_id=slot.listing_id).first()
                if listing and listing.user:
                    owner_user = Admin.objects.filter(user_id=listing.user).first()

                if not owner_user and slot.buyer_mobile:
                    owner_user = Admin.objects.filter(mobile_number=slot.buyer_mobile).first()

                if owner_user:
                    slot_fmt = (slot.slot_start or slot.scheduled_datetime).strftime("%d %b at %I:%M %p")
                    msg = (
                        f"Your assigned field inspector is unexpectedly unavailable for the inspection scheduled on {slot_fmt} "
                        f"for Listing #{slot.listing_id}. Our team is working to assign a replacement, or you may reschedule to a preferred time."
                    )
                    InAppNotification.send_notification(
                        recipient=owner_user,
                        title="Inspection Visit Schedule Update",
                        message=msg,
                        notification_type=NotificationType.PROPERTY,
                        action_url=f"/listings/{slot.listing_id}/reschedule-slot",
                    )
                    if getattr(owner_user, "fcm_token", None):
                        try:
                            send_fcm_notification(
                                owner_user.fcm_token,
                                "Inspection Visit Schedule Update",
                                msg,
                                {"slot_id": slot.pk, "listing_id": slot.listing_id, "action": "reschedule"}
                            )
                        except Exception:
                            pass
            except Exception as owner_notif_err:
                logger.warning("Failed to notify owner on absence unassigned alert: %s", owner_notif_err)

    # Alert admins if any bookings could not be reassigned
    if unassigned_slots:
        try:
            from LoginAccess.models import Admin, UserRoles
            admins = Admin.objects.filter(is_active=True).filter(
                models.Q(is_admin=True) | models.Q(is_superuser=True) | models.Q(role=UserRoles.ADMIN)
            )
            for adm in admins:
                InAppNotification.send_notification(
                    recipient=adm,
                    title="URGENT: Unassigned Inspections Due to Agent Absence",
                    message=f"Agent #{agent_id} marked absent on {absent_date}. {len(unassigned_slots)} visit(s) could not be automatically reassigned!",
                    notification_type=NotificationType.PROPERTY,
                    action_url=f"/admin/inspections",
                )
        except Exception:
            pass

    return reassigned_count


# ═════════════════════════════════════════════════════════════════════════
# 7. TEMPORARY 15-MINUTE SLOT HOLD LOCK (Fix 5)
# ═════════════════════════════════════════════════════════════════════════

def create_slot_hold(
    listing_id: str,
    slot_start: datetime,
    slot_end: Optional[datetime] = None,
    buyer_name: str = "",
    buyer_mobile: str = "",
    user: Optional[Admin] = None,
) -> Dict[str, Any]:
    """
    Creates a temporary 15-minute checkout hold reservation on a slot.
    Locks capacity so no concurrent user can claim this slot while user reviews/pays.
    """
    from AvailabilityConfig.models import BusinessHoursConfig
    from AvailabilityConfig.slot_engine import generate_day_slots

    now = timezone.now()
    if timezone.is_naive(slot_start):
        slot_start = timezone.make_aware(slot_start, timezone.get_current_timezone())

    config = BusinessHoursConfig.get_config()
    slot_duration = timedelta(minutes=config.slot_duration_minutes)
    if not slot_end:
        slot_end = slot_start + slot_duration
    elif timezone.is_naive(slot_end):
        slot_end = timezone.make_aware(slot_end, timezone.get_current_timezone())

    if slot_start <= now:
        return {"success": False, "detail": "Slot time must be in the future."}

    # Query listing and city
    city = None
    try:
        from Listings.models import PropertyListing
        listing = PropertyListing.objects.filter(listing_id=listing_id).first()
        if not listing:
            return {
                "success": False,
                "detail": f"Property listing '{listing_id}' does not exist.",
                "code": "LISTING_NOT_FOUND",
            }
        city = listing.city
    except Exception as exc:
        logger.warning("Error checking listing for slot hold: %s", exc)

    with transaction.atomic():
        # First, purge any expired holds for this slot time or listing to free dead capacity
        InspectionSlot.objects.filter(
            status=InspectionStatus.HOLD,
            hold_expires_at__lte=now,
        ).delete()

        # Row-lock all active holds on this slot window to serialize concurrent requests and eliminate race conditions
        active_holds_qs = InspectionSlot.objects.select_for_update().filter(
            slot_start=slot_start,
            status=InspectionStatus.HOLD,
            hold_expires_at__gt=now,
        )
        existing_holds_count = active_holds_qs.count()

        # Check current available capacity for this slot
        day_slots = generate_day_slots(slot_start.date(), city=city)
        matching_slot = None
        for s in day_slots:
            s_start = datetime.fromisoformat(s["slot_start"]) if isinstance(s["slot_start"], str) else s["slot_start"]
            if abs((s_start - slot_start).total_seconds()) < 60:
                matching_slot = s
                break

        if not matching_slot or not matching_slot.get("is_available") or matching_slot.get("free_inspectors", 0) <= 0:
            reason = matching_slot.get("reason") if matching_slot else "No inspector capacity available."
            return {
                "success": False,
                "detail": f"Slot is unavailable: {reason}",
                "is_available": False,
            }

        hold_duration = timedelta(minutes=config.payment_hold_minutes)
        hold_expires_at = now + hold_duration

        hold_slot = InspectionSlot.objects.create(
            listing_id=listing_id,
            buyer_name=buyer_name or (user.name if user else "Prospective Buyer"),
            buyer_mobile=buyer_mobile or (user.mobile_number if user else "9876543210"),
            scheduled_datetime=slot_start,
            slot_start=slot_start,
            slot_end=slot_end,
            status=InspectionStatus.HOLD,
            booking_source="CUSTOMER",
            hold_expires_at=hold_expires_at,
        )

        return {
            "success": True,
            "hold_id": hold_slot.pk,
            "slot_start": slot_start.isoformat(),
            "slot_end": slot_end.isoformat(),
            "hold_expires_at": hold_expires_at.isoformat(),
            "expires_in_seconds": int(hold_duration.total_seconds()),
            "message": f"Slot successfully reserved for {config.payment_hold_minutes} minutes.",
        }


def release_slot_hold(
    hold_id: int,
    user: Optional[Admin] = None,
    mobile: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Releases a temporary checkout hold so other users can book the slot immediately.
    Includes IDOR authorization check against the hold owner or admin.
    """
    slot = InspectionSlot.objects.filter(pk=hold_id, status=InspectionStatus.HOLD).first()
    if not slot:
        return {"success": False, "detail": "Active hold reservation not found."}

    # IDOR Protection: Validate requester
    is_admin = False
    if user:
        is_admin = bool(
            getattr(user, "is_admin", False)
            or getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )

    is_authorized = False
    if is_admin:
        is_authorized = True
    elif user and user.is_authenticated:
        user_mob = str(getattr(user, "mobile_number", "")).strip()
        user_name = str(getattr(user, "name", "")).strip().lower()
        slot_mob = str(slot.buyer_mobile or "").strip()
        slot_name = str(slot.buyer_name or "").strip().lower()

        if user_mob and (user_mob in slot_mob or slot_mob in user_mob):
            is_authorized = True
        elif user_name and user_name == slot_name:
            is_authorized = True
        else:
            try:
                from Listings.models import PropertyListing
                if PropertyListing.objects.filter(listing_id=slot.listing_id, user=user.user_id).exists():
                    is_authorized = True
            except Exception:
                pass
    elif mobile and str(mobile).strip() in str(slot.buyer_mobile or ""):
        is_authorized = True

    if not is_authorized:
        return {
            "success": False,
            "forbidden": True,
            "detail": "You do not have permission to release this hold reservation.",
        }

    slot.delete()
    return {"success": True, "message": "Slot reservation released successfully."}


def purge_expired_slot_holds() -> int:
    """Purges all expired HOLD reservation slots from the database."""
    deleted_count, _ = InspectionSlot.objects.filter(
        status=InspectionStatus.HOLD,
        hold_expires_at__lte=timezone.now(),
    ).delete()
    return deleted_count

