import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from AvailabilityConfig.models import (
    AgentAvailability,
    AvailabilityStatus,
    BusinessHoursConfig,
    DateRule,
    SlotOverrideAction,
    SlotOverrideRule,
    SlotOverrideType,
    Weekday,
    WeekdayRule,
)
from Inspection.models import InspectionSlot, InspectionStatus
from LoginAccess.models import Admin, UserRoles

logger = logging.getLogger(__name__)


# ═════════════════════════════════════════════════════════════════════════
# 1. PRECEDENCE RESOLUTION ENGINE (Spec Point #1)
# Precedence Hierarchy:
# Tier 1: Inspector Slot Override (Highest)
# Tier 2: Global Slot Override
# Tier 3: Date Rule (Holidays / Special Openings)
# Tier 4: Weekday Rule (Open/Closed Weekday)
# Tier 5: Default Business Hours Config (Lowest fallback)
# ═════════════════════════════════════════════════════════════════════════

def resolve_slot_precedence(
    target_date: date,
    slot_start_time: time,
    slot_end_time: time,
    inspector: Optional[Admin] = None,
) -> Tuple[bool, Optional[str]]:
    """
    Evaluates whether a slot is open/available for an inspector based on the 5-tier precedence.
    Returns:
        (is_allowed: bool, reason: str or None)
    """
    # ── Tier 1: Inspector-Specific Slot Override ────────────────────────
    if inspector:
        tier1_rule = (
            SlotOverrideRule.objects.filter(
                rule_type=SlotOverrideType.INSPECTOR,
                inspector=inspector,
            )
            .filter(
                Q(date=target_date)
                | Q(date__isnull=True, weekday=target_date.weekday())
                | Q(date__isnull=True, weekday__isnull=True)
            )
            .filter(start_time__lt=slot_end_time, end_time__gt=slot_start_time)
            .annotate(
                specificity=Case(
                    When(date=target_date, then=Value(1)),
                    When(date__isnull=True, weekday=target_date.weekday(), then=Value(2)),
                    default=Value(3),
                    output_field=IntegerField(),
                )
            )
            .order_by("specificity", "-created_at")
            .first()
        )
        if tier1_rule:
            if tier1_rule.action == SlotOverrideAction.BLOCK:
                return False, f"Inspector unavailable: {tier1_rule.reason}"
            elif tier1_rule.action == SlotOverrideAction.OPEN:
                return True, "Allowed by inspector-specific open override"

    # ── Tier 2: Global Slot Override (Everyone) ─────────────────────────
    tier2_rule = (
        SlotOverrideRule.objects.filter(rule_type=SlotOverrideType.GLOBAL)
        .filter(
            Q(date=target_date)
            | Q(date__isnull=True, weekday=target_date.weekday())
            | Q(date__isnull=True, weekday__isnull=True)
        )
        .filter(start_time__lt=slot_end_time, end_time__gt=slot_start_time)
        .annotate(
            specificity=Case(
                When(date=target_date, then=Value(1)),
                When(date__isnull=True, weekday=target_date.weekday(), then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        )
        .order_by("specificity", "-created_at")
        .first()
    )
    if tier2_rule:
        if tier2_rule.action == SlotOverrideAction.BLOCK:
            return False, tier2_rule.reason
        elif tier2_rule.action == SlotOverrideAction.OPEN:
            return True, "Allowed by global open override"

    # ── Tier 3: Date-Specific Rule (Holidays / Special Days) ─────────────
    config = BusinessHoursConfig.get_config()
    date_rule = DateRule.objects.filter(date=target_date).first()
    if date_rule:
        if not date_rule.is_open:
            return False, f"Holiday / Closed: {date_rule.reason}"
        else:
            opening = date_rule.custom_start_time or config.business_start_time
            closing = date_rule.custom_end_time or config.business_end_time
            if slot_start_time < opening:
                return False, f"Outside business hours (opens at {opening.strftime('%I:%M %p')})"
            if slot_end_time > closing:
                return False, f"Outside business hours (closes at {closing.strftime('%I:%M %p')})"
            return True, f"Special open day: {date_rule.reason}"

    # ── Tier 4: Weekday Rule ─────────────────────────────────────────────
    weekday_rule = WeekdayRule.objects.filter(weekday=target_date.weekday()).first()
    if weekday_rule:
        if not weekday_rule.is_open:
            weekday_name = Weekday(target_date.weekday()).label
            return False, f"{weekday_name}s are closed"
        else:
            opening = weekday_rule.custom_start_time or config.business_start_time
            closing = weekday_rule.custom_end_time or config.business_end_time
            if slot_start_time < opening:
                return False, f"Outside business hours (opens at {opening.strftime('%I:%M %p')})"
            if slot_end_time > closing:
                return False, f"Outside business hours (closes at {closing.strftime('%I:%M %p')})"
            return True, "Weekday open"

    # ── Tier 5: Fallback to Business Hours Config ────────────────────────
    if slot_start_time < config.business_start_time:
        return False, f"Outside business hours (opens at {config.business_start_time.strftime('%I:%M %p')})"
    if slot_end_time > config.business_end_time:
        return False, f"Outside business hours (closes at {config.business_end_time.strftime('%I:%M %p')})"


    return True, "Standard business hours"


# ═════════════════════════════════════════════════════════════════════════
# 2. DAY SLOTS GENERATION & REAL-TIME AVAILABILITY (Spec Point #2)
# ═════════════════════════════════════════════════════════════════════════

def get_city_field_agents(city_name: Optional[str] = None) -> List[Admin]:
    """Retrieves active field agents, optionally filtered by assigned city."""
    qs = Admin.objects.filter(role=UserRoles.CITY_NEST_AGENT, is_active=True)
    if city_name:
        clean_city = str(city_name).strip()
        try:
            from Listings.models import AgentCityAssignment

            city_agent_ids = set(
                AgentCityAssignment.objects.filter(
                    assigned_city__iexact=clean_city
                ).values_list("agent_id", flat=True)
            )
            if city_agent_ids:
                qs = qs.filter(pk__in=city_agent_ids)
        except Exception as exc:
            logger.warning("Could not query AgentCityAssignment for city %s: %s", clean_city, exc)
    return list(qs)


def generate_day_slots(
    target_date: date,
    city: Optional[str] = None,
    prefetched_agents: Optional[List[Admin]] = None,
    prefetched_roster: Optional[Dict[int, Any]] = None,
    prefetched_date_rules: Optional[Dict[date, Any]] = None,
    prefetched_weekday_rules: Optional[Dict[int, Any]] = None,
    config_override: Optional[BusinessHoursConfig] = None,
) -> List[Dict[str, Any]]:
    """
    Generates all time slots for a given date with real-time inspector availability.
    Factors in:
    - 5-Tier Precedence rules
    - Present agents and working shift hours
    - Existing confirmed & in-progress visits
    - 30-minute cooldown buffer before and after visits
    - Active 15-minute checkout holds
    """
    now = timezone.now()
    today = timezone.localdate()
    config = config_override or BusinessHoursConfig.get_config()

    slot_minutes = max(15, config.slot_duration_minutes)
    cooldown = timedelta(minutes=config.cooldown_gap_minutes)

    # 1. Determine Day Operating Hours
    start_time = config.business_start_time
    end_time = config.business_end_time

    # Override by DateRule or WeekdayRule if present
    date_rule = (
        prefetched_date_rules.get(target_date)
        if prefetched_date_rules is not None
        else DateRule.objects.filter(date=target_date).first()
    )
    if date_rule:
        if not date_rule.is_open:
            # Whole day closed
            return [{
                "slot_start": f"{target_date}T{start_time}",
                "slot_end": f"{target_date}T{end_time}",
                "display_text": f"All Day ({target_date})",
                "is_available": False,
                "free_inspectors": 0,
                "reason": f"Closed: {date_rule.reason}",
            }]
        if date_rule.custom_start_time:
            start_time = date_rule.custom_start_time
        if date_rule.custom_end_time:
            end_time = date_rule.custom_end_time
    else:
        weekday_rule = (
            prefetched_weekday_rules.get(target_date.weekday())
            if prefetched_weekday_rules is not None
            else WeekdayRule.objects.filter(weekday=target_date.weekday()).first()
        )
        if weekday_rule:
            if not weekday_rule.is_open:
                return [{
                    "slot_start": f"{target_date}T{start_time}",
                    "slot_end": f"{target_date}T{end_time}",
                    "display_text": f"All Day ({target_date})",
                    "is_available": False,
                    "free_inspectors": 0,
                    "reason": f"Closed on {Weekday(target_date.weekday()).label}s",
                }]
            if weekday_rule.custom_start_time:
                start_time = weekday_rule.custom_start_time
            if weekday_rule.custom_end_time:
                end_time = weekday_rule.custom_end_time

    # 2. Get Eligible Agents in this City
    agents = prefetched_agents if prefetched_agents is not None else get_city_field_agents(city)
    agent_ids = [a.id for a in agents]

    # 3. Get Agent Availability Roster for target_date
    if prefetched_roster is not None:
        roster = prefetched_roster
    else:
        roster = {
            rec.agent_id: rec
            for rec in AgentAvailability.objects.filter(
                agent_id__in=agent_ids,
                date=target_date,
            )
        }

    # 4. Generate Slots
    current_dt = datetime.combine(target_date, start_time)
    end_dt = datetime.combine(target_date, end_time)
    current_dt = timezone.make_aware(current_dt, timezone.get_current_timezone())
    end_dt = timezone.make_aware(end_dt, timezone.get_current_timezone())

    slots_output = []

    while current_dt + timedelta(minutes=slot_minutes) <= end_dt:
        slot_start_dt = current_dt
        slot_end_dt = current_dt + timedelta(minutes=slot_minutes)
        current_dt = slot_end_dt

        s_time = slot_start_dt.time()
        e_time = slot_end_dt.time()

        # Display string (e.g. "09:00 AM - 10:00 AM")
        display_label = f"{slot_start_dt.strftime('%I:%M %p')} - {slot_end_dt.strftime('%I:%M %p')}"

        # Check Reason 1: Past time
        if slot_start_dt <= now:
            slots_output.append({
                "slot_start": slot_start_dt.isoformat(),
                "slot_end": slot_end_dt.isoformat(),
                "display_text": display_label,
                "is_available": False,
                "free_inspectors": 0,
                "reason": "Time has already passed",
            })
            continue

        # Check Reason 2: Global Slot Block (Precedence Tier 2)
        tier2_allowed, tier2_reason = resolve_slot_precedence(
            target_date=target_date,
            slot_start_time=s_time,
            slot_end_time=e_time,
            inspector=None,
        )
        if not tier2_allowed:
            slots_output.append({
                "slot_start": slot_start_dt.isoformat(),
                "slot_end": slot_end_dt.isoformat(),
                "display_text": display_label,
                "is_available": False,
                "free_inspectors": 0,
                "reason": tier2_reason,
            })
            continue

        # Check Reason 3: Find Free Inspectors for this slot
        free_inspectors_for_slot = []
        for agent in agents:
            rec = roster.get(agent.id)
            if not rec:
                # Agents must have an explicit availability record to receive inspection bookings
                continue

            if rec.availability_status not in (AvailabilityStatus.PRESENT, AvailabilityStatus.HALF_DAY):
                continue

            agent_st = rec.start_time
            agent_et = rec.end_time

            # Check agent's shift hours
            if agent_st and s_time < agent_st:
                continue
            if agent_et and e_time > agent_et:
                continue

            # Check Inspector-Specific Slot Block (Precedence Tier 1)
            t1_allowed, _ = resolve_slot_precedence(
                target_date=target_date,
                slot_start_time=s_time,
                slot_end_time=e_time,
                inspector=agent,
            )
            if not t1_allowed:
                continue

            # Check Collision with Existing Confirmed or In-Progress Visits (+ 30m cooldown)
            has_collision = InspectionSlot.objects.filter(
                agent=agent,
                status__in=[InspectionStatus.CONFIRMED, InspectionStatus.IN_PROGRESS],
                slot_start__lt=slot_end_dt + cooldown,
                slot_end__gt=slot_start_dt - cooldown,
            ).exists()

            if not has_collision:
                free_inspectors_for_slot.append(agent)

        # Check Reason 4: Active 15-Minute Checkout Holds for this exact slot (scoped to territory/city)
        holds_base_filter = {
            "status": InspectionStatus.HOLD,
            "slot_start__lt": slot_end_dt,
            "slot_end__gt": slot_start_dt,
            "hold_expires_at__gt": now,
        }
        if city:
            from Listings.models import PropertyListing
            city_listing_ids = set(
                PropertyListing.objects.filter(city__iexact=city.strip()).values_list("listing_id", flat=True)
            )
            active_holds_count = InspectionSlot.objects.filter(
                Q(listing_id__in=city_listing_ids) | Q(agent__in=agents),
                **holds_base_filter,
            ).count()
        else:
            active_holds_count = InspectionSlot.objects.filter(**holds_base_filter).count()

        available_capacity = max(0, len(free_inspectors_for_slot) - active_holds_count)

        if available_capacity > 0:
            slots_output.append({
                "slot_start": slot_start_dt.isoformat(),
                "slot_end": slot_end_dt.isoformat(),
                "display_text": display_label,
                "is_available": True,
                "free_inspectors": available_capacity,
                "reason": None,
            })
        else:
            if not agents:
                reason = "No field agents assigned to this city"
            elif not any(
                bool(r and r.availability_status in (AvailabilityStatus.PRESENT, AvailabilityStatus.HALF_DAY))
                for r in (roster.get(a.id) for a in agents)
            ):
                reason = "No inspectors present on this date"
            elif active_holds_count > 0 and len(free_inspectors_for_slot) <= active_holds_count:
                reason = "Slot currently reserved in checkout by another customer"
            else:
                reason = "All present inspectors are booked on site visits at this time"

            slots_output.append({
                "slot_start": slot_start_dt.isoformat(),
                "slot_end": slot_end_dt.isoformat(),
                "display_text": display_label,
                "is_available": False,
                "free_inspectors": 0,
                "reason": reason,
            })

    return slots_output


# ═════════════════════════════════════════════════════════════════════════
# 3. MONTH CALENDAR VIEW (Spec Point #2)
# Date is available ONLY if >=1 inspector present & >=1 slot is free
# ═════════════════════════════════════════════════════════════════════════

def get_month_calendar_availability(
    year: int,
    month: int,
    city: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Returns day-by-day availability for a given month with batch pre-fetching
    to eliminate N+1 database queries.
    A date is available only if:
    1. It is not completely in the past
    2. At least one inspector is present
    3. At least one slot has available capacity > 0
    """
    import calendar

    num_days = calendar.monthrange(year, month)[1]
    today = timezone.localdate()
    calendar_output = []

    # ── Batch Prefetching for the Entire Month (Fix N+1 query explosion) ──
    agents = get_city_field_agents(city)
    if not agents:
        for day in range(1, num_days + 1):
            target_date = date(year, month, day)
            calendar_output.append({
                "date": target_date.isoformat(),
                "is_available": False,
                "available_slots_count": 0,
                "reason": "Date in the past" if target_date < today else "No field agents assigned to this city",
            })
        return calendar_output

    agent_ids = [a.id for a in agents]

    # Prefetch date rules, weekday rules, and full month agent availability in 3 single queries
    date_rules_map = {
        r.date: r
        for r in DateRule.objects.filter(date__year=year, date__month=month)
    }
    weekday_rules_map = {
        r.weekday: r
        for r in WeekdayRule.objects.all()
    }
    month_roster_recs = AgentAvailability.objects.filter(
        agent_id__in=agent_ids,
        date__year=year,
        date__month=month,
    )
    roster_by_date: Dict[date, Dict[int, Any]] = {}
    for r in month_roster_recs:
        roster_by_date.setdefault(r.date, {})[r.agent_id] = r

    for day in range(1, num_days + 1):
        target_date = date(year, month, day)

        if target_date < today:
            calendar_output.append({
                "date": target_date.isoformat(),
                "is_available": False,
                "available_slots_count": 0,
                "reason": "Date in the past",
            })
            continue

        # Fast check: Date rule or Weekday rule closed?
        d_rule = date_rules_map.get(target_date)
        if d_rule and not d_rule.is_open:
            calendar_output.append({
                "date": target_date.isoformat(),
                "is_available": False,
                "available_slots_count": 0,
                "reason": f"Closed: {d_rule.reason}",
            })
            continue

        w_rule = weekday_rules_map.get(target_date.weekday())
        if not d_rule and w_rule and not w_rule.is_open:
            calendar_output.append({
                "date": target_date.isoformat(),
                "is_available": False,
                "available_slots_count": 0,
                "reason": f"Closed on {Weekday(target_date.weekday()).label}s",
            })
            continue

        # Fast check: Does any inspector have PRESENT or HALF_DAY status on this day?
        day_roster = roster_by_date.get(target_date, {})
        has_present_agent = any(
            bool(rec and rec.availability_status in (AvailabilityStatus.PRESENT, AvailabilityStatus.HALF_DAY))
            for rec in (day_roster.get(a.id) for a in agents)
        )
        if not has_present_agent:
            calendar_output.append({
                "date": target_date.isoformat(),
                "is_available": False,
                "available_slots_count": 0,
                "reason": "No inspectors present on this date",
            })
            continue

        # Generate day slots using prefetched collections
        day_slots = generate_day_slots(
            target_date=target_date,
            city=city,
            prefetched_agents=agents,
            prefetched_roster=day_roster,
            prefetched_date_rules=date_rules_map,
            prefetched_weekday_rules=weekday_rules_map,
        )
        free_slots = [s for s in day_slots if s["is_available"]]

        calendar_output.append({
            "date": target_date.isoformat(),
            "is_available": len(free_slots) > 0,
            "available_slots_count": len(free_slots),
            "reason": None if len(free_slots) > 0 else (day_slots[0]["reason"] if day_slots else "No slots available"),
        })

    return calendar_output
