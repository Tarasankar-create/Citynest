import logging
from datetime import date, datetime, time, timedelta
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from AvailabilityConfig.models import (
    AgentAvailability,
    AvailabilityStatus,
    BusinessHoursConfig,
)
from AvailabilityConfig.serializers import parse_single_time
from Inspection.models import InspectionSlot, InspectionStatus
from Listings.models import AgentCityAssignment, PropertyListing
from .properties import _is_citynest_field_agent_or_admin

logger = logging.getLogger(__name__)

WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class AgentAvailabilityView(APIView):
    """
    GET /api/agent-portal/availability/
    Retrieves the field agent's current working hours, territory city, today's duty status,
    and a 14-day upcoming roster with booked inspection counts.

    POST /api/agent-portal/availability/
    Updates availability through one of three actions:
      1. 'weekly_schedule': Configures recurring working days & shift hours for the next N weeks.
      2. 'today_status': Quick toggle for today's duty (present, half_day, on_leave).
      3. 'date_override': Mark a specific calendar date as leave or custom shift.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if not _is_citynest_field_agent_or_admin(user):
            return Response(
                {"detail": "Access restricted to CityNest Field Agents and Platform Admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        today = timezone.localdate()

        # 1. City / Territory Assignment
        city_assignment = AgentCityAssignment.objects.filter(agent=user).first()
        assigned_city = city_assignment.assigned_city if city_assignment else getattr(user, "city", "Bhubaneswar")

        # 2. Today's Record (No artificial defaults: None / Not Set if not configured)
        today_record = AgentAvailability.objects.filter(agent=user, date=today).first()
        if today_record:
            today_status = today_record.availability_status
            today_status_label = today_status.replace("_", " ").title()
            today_st = today_record.start_time
            today_et = today_record.end_time
            today_remarks = today_record.remarks or ""
            if today_status == AvailabilityStatus.ON_LEAVE:
                today_shift = "On Leave"
            elif today_st and today_et:
                today_shift = f"{today_st.strftime('%I:%M %p')} - {today_et.strftime('%I:%M %p')}"
            else:
                today_shift = today_status_label
        else:
            today_status = None
            today_status_label = "Not Set"
            today_st = None
            today_et = None
            today_shift = "Not Set"
            today_remarks = ""

        # 3. Next 14-Day Calendar Roster & Scheduled Inspections
        roster_days = 14
        end_date = today + timedelta(days=roster_days)

        avail_map = {
            rec.date: rec
            for rec in AgentAvailability.objects.filter(agent=user, date__gte=today, date__lt=end_date)
        }

        # Inspections already booked for this agent
        scheduled_inspections = (
            PropertyListing.objects.filter(
                assigned_agent=user,
                slot_booking_datetime__date__gte=today,
                slot_booking_datetime__date__lt=end_date,
            )
            .values("listing_id", "listing_title", "slot_booking_datetime", "verification_status")
            .order_by("slot_booking_datetime")
        )

        inspections_by_date = {}
        for insp in scheduled_inspections:
            d = insp["slot_booking_datetime"].date()
            if d not in inspections_by_date:
                inspections_by_date[d] = []
            slot_t = insp["slot_booking_datetime"].strftime("%I:%M %p") if insp["slot_booking_datetime"] else ""
            inspections_by_date[d].append({
                "listing_id": insp["listing_id"],
                "title": insp["listing_title"],
                "slot_time": slot_t,
                "verification_status": insp["verification_status"],
            })

        roster_list = []
        for i in range(roster_days):
            cur_date = today + timedelta(days=i)
            rec = avail_map.get(cur_date)

            if rec:
                cur_status = rec.availability_status
                cur_status_label = cur_status.replace("_", " ").title()
                cur_st = rec.start_time
                cur_et = rec.end_time
                if cur_status == AvailabilityStatus.ON_LEAVE:
                    shift_str = "On Leave"
                elif cur_st and cur_et:
                    shift_str = f"{cur_st.strftime('%I:%M %p')} - {cur_et.strftime('%I:%M %p')}"
                else:
                    shift_str = cur_status_label
                remarks_str = rec.remarks or ""
            else:
                cur_status = None
                cur_status_label = "Not Set"
                cur_st = None
                cur_et = None
                shift_str = "Not Set"
                remarks_str = ""

            day_inspections = inspections_by_date.get(cur_date, [])

            roster_list.append({
                "date": cur_date.isoformat(),
                "day_name": WEEKDAY_NAMES[cur_date.weekday()],
                "is_today": i == 0,
                "status": cur_status,
                "status_label": cur_status_label,
                "shift": shift_str,
                "start_time": cur_st.strftime("%H:%M") if cur_st else None,
                "end_time": cur_et.strftime("%H:%M") if cur_et else None,
                "remarks": remarks_str,
                "scheduled_inspections_count": len(day_inspections),
                "scheduled_inspections": day_inspections,
            })

        return Response({
            "agent": {
                "user_id": user.user_id,
                "name": user.name,
                "role": user.role,
                "assigned_city": assigned_city,
            },
            "today": {
                "date": today.isoformat(),
                "day_name": WEEKDAY_NAMES[today.weekday()],
                "status": today_status,
                "status_label": today_status_label,
                "shift": today_shift,
                "start_time": today_st.strftime("%H:%M") if today_st else None,
                "end_time": today_et.strftime("%H:%M") if today_et else None,
                "remarks": today_remarks,
            },
            "upcoming_roster": roster_list,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        if not _is_citynest_field_agent_or_admin(user):
            return Response(
                {"detail": "Access restricted to CityNest Field Agents and Platform Admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data
        action = data.get("action", "").lower().strip()
        today = timezone.localdate()

        city_assignment = AgentCityAssignment.objects.filter(agent=user).first()
        assigned_city = city_assignment.assigned_city if city_assignment else getattr(user, "city", "Bhubaneswar")

        # -------------------------------------------------------------
        # Action 1: Quick Today Status Toggle
        # -------------------------------------------------------------
        if action == "today_status" or (not action and "status" in data and "date" not in data):
            status_val = data.get("status", "present").lower().strip()
            if status_val not in [c.value for c in AvailabilityStatus]:
                return Response(
                    {"detail": f"Invalid status. Choose from: {[c.value for c in AvailabilityStatus]}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            st = parse_single_time(data.get("start_time"))
            et = parse_single_time(data.get("end_time"))
            remarks = data.get("remarks", "")

            # Check existing booked inspections before updating
            affected_slot_ids = list(
                InspectionSlot.objects.filter(
                    agent=user,
                    scheduled_datetime__date=today,
                    status__in=[InspectionStatus.CONFIRMED, InspectionStatus.PENDING, InspectionStatus.RESCHEDULED],
                ).values_list("id", flat=True)
            )

            with transaction.atomic():
                rec, _ = AgentAvailability.objects.update_or_create(
                    agent=user,
                    date=today,
                    defaults={
                        "availability_status": status_val,
                        "start_time": st if status_val != AvailabilityStatus.ON_LEAVE else None,
                        "end_time": et if status_val != AvailabilityStatus.ON_LEAVE else None,
                        "remarks": remarks,
                    },
                )

                impact_summary = None
                warning = None
                if affected_slot_ids and status_val in (AvailabilityStatus.ON_LEAVE, AvailabilityStatus.ABSENT):
                    from Inspection.services import reassign_absent_agent_bookings
                    reassign_absent_agent_bookings(user.pk, today)

                    unassigned_cnt = InspectionSlot.objects.filter(
                        id__in=affected_slot_ids,
                        status=InspectionStatus.UNASSIGNED_ALERT,
                    ).count()
                    reassigned_cnt = len(affected_slot_ids) - unassigned_cnt
                    impact_summary = {
                        "affected_inspections_count": len(affected_slot_ids),
                        "reassigned_count": reassigned_cnt,
                        "unassigned_alerts_count": unassigned_cnt,
                    }
                    if unassigned_cnt > 0:
                        warning = (
                            f"{unassigned_cnt} scheduled inspection visit(s) could not be automatically reassigned "
                            f"due to no other available field agents in {assigned_city}. Platform operations have been alerted."
                        )

            shift_text = (
                f"{st.strftime('%I:%M %p')} - {et.strftime('%I:%M %p')}"
                if (st and et)
                else ("On Leave" if status_val == AvailabilityStatus.ON_LEAVE else status_val.replace('_', ' ').title())
            )
            return Response({
                "message": f"Today's availability status updated to {status_val.replace('_', ' ').title()}.",
                "date": today.isoformat(),
                "status": status_val,
                "shift": shift_text,
                "impact_summary": impact_summary,
                "warning": warning,
            }, status=status.HTTP_200_OK)

        # -------------------------------------------------------------
        # Action 2: Specific Date Leave / Shift Override
        # -------------------------------------------------------------
        if action == "date_override" or (not action and "date" in data):
            date_str = data.get("date")
            if not date_str:
                return Response({"detail": "date is required for date override."}, status=status.HTTP_400_BAD_REQUEST)

            try:
                target_date = datetime.strptime(str(date_str).strip(), "%Y-%m-%d").date()
            except ValueError:
                return Response({"detail": "Invalid date format. Expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

            if target_date < today:
                return Response({"detail": "Cannot set availability for past dates."}, status=status.HTTP_400_BAD_REQUEST)

            status_val = data.get("status", "on_leave").lower().strip()
            st = parse_single_time(data.get("start_time"))
            et = parse_single_time(data.get("end_time"))
            remarks = data.get("remarks", "")

            # Check existing booked inspections before updating
            affected_slot_ids = list(
                InspectionSlot.objects.filter(
                    agent=user,
                    scheduled_datetime__date=target_date,
                    status__in=[InspectionStatus.CONFIRMED, InspectionStatus.PENDING, InspectionStatus.RESCHEDULED],
                ).values_list("id", flat=True)
            )

            with transaction.atomic():
                rec, created = AgentAvailability.objects.update_or_create(
                    agent=user,
                    date=target_date,
                    defaults={
                        "availability_status": status_val,
                        "start_time": st if status_val != AvailabilityStatus.ON_LEAVE else None,
                        "end_time": et if status_val != AvailabilityStatus.ON_LEAVE else None,
                        "remarks": remarks,
                    },
                )

                impact_summary = None
                warning = None
                if affected_slot_ids and status_val in (AvailabilityStatus.ON_LEAVE, AvailabilityStatus.ABSENT):
                    from Inspection.services import reassign_absent_agent_bookings
                    reassign_absent_agent_bookings(user.pk, target_date)

                    unassigned_cnt = InspectionSlot.objects.filter(
                        id__in=affected_slot_ids,
                        status=InspectionStatus.UNASSIGNED_ALERT,
                    ).count()
                    reassigned_cnt = len(affected_slot_ids) - unassigned_cnt
                    impact_summary = {
                        "affected_inspections_count": len(affected_slot_ids),
                        "reassigned_count": reassigned_cnt,
                        "unassigned_alerts_count": unassigned_cnt,
                    }
                    if unassigned_cnt > 0:
                        warning = (
                            f"{unassigned_cnt} scheduled inspection visit(s) could not be automatically reassigned "
                            f"due to no other available field agents in {assigned_city}. Platform operations have been alerted."
                        )

            return Response({
                "message": f"Availability for {target_date} set to {status_val.replace('_', ' ').title()}.",
                "date": target_date.isoformat(),
                "status": status_val,
                "remarks": remarks,
                "impact_summary": impact_summary,
                "warning": warning,
            }, status=status.HTTP_200_OK)

        # -------------------------------------------------------------
        # Action 3: Recurring Weekly Schedule
        # -------------------------------------------------------------
        if action == "weekly_schedule" or (not action and "working_days" in data):
            working_days_input = data.get("working_days")
            if not working_days_input:
                return Response(
                    {"detail": "working_days is required to set a weekly schedule."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            active_weekday_indices = set()

            for item in working_days_input:
                if isinstance(item, str) and item.title() in WEEKDAY_NAMES:
                    active_weekday_indices.add(WEEKDAY_NAMES.index(item.title()))
                elif isinstance(item, int) and 0 <= item <= 6:
                    active_weekday_indices.add(item)

            st = parse_single_time(data.get("start_time") or data.get("from_time"))
            et = parse_single_time(data.get("end_time") or data.get("to_time"))
            weeks_ahead = min(8, max(1, int(data.get("weeks_ahead", 4))))
            total_days = weeks_ahead * 7

            preserve_leaves = data.get("preserve_leaves", True)
            if bool(data.get("force_overwrite", False)):
                preserve_leaves = False

            # Pre-fetch existing approved leaves in this window
            existing_leaves = set(
                AgentAvailability.objects.filter(
                    agent=user,
                    date__gte=today,
                    date__lt=today + timedelta(days=total_days),
                    availability_status__in=[AvailabilityStatus.ON_LEAVE, AvailabilityStatus.ABSENT],
                ).values_list("date", flat=True)
            )

            existing_records = {
                rec.date: rec
                for rec in AgentAvailability.objects.filter(
                    agent=user,
                    date__gte=today,
                    date__lt=today + timedelta(days=total_days),
                )
            }

            created_cnt = 0
            updated_cnt = 0
            preserved_leaves_cnt = 0
            to_create = []
            to_update = []
            off_dates = []

            with transaction.atomic():
                for day_offset in range(total_days):
                    cur_date = today + timedelta(days=day_offset)
                    is_working = cur_date.weekday() in active_weekday_indices

                    # Preserve pre-approved personal leaves unless forced
                    if preserve_leaves and cur_date in existing_leaves:
                        preserved_leaves_cnt += 1
                        continue

                    cur_status = AvailabilityStatus.PRESENT if is_working else AvailabilityStatus.ON_LEAVE
                    if not is_working:
                        off_dates.append(cur_date)

                    start_t = st if is_working else None
                    end_t = et if is_working else None
                    rem = "Weekly scheduled shift" if is_working else "Weekly off"

                    if cur_date in existing_records:
                        rec = existing_records[cur_date]
                        rec.availability_status = cur_status
                        rec.start_time = start_t
                        rec.end_time = end_t
                        rec.remarks = rem
                        to_update.append(rec)
                    else:
                        to_create.append(
                            AgentAvailability(
                                agent=user,
                                date=cur_date,
                                availability_status=cur_status,
                                start_time=start_t,
                                end_time=end_t,
                                remarks=rem,
                            )
                        )

                if to_create:
                    AgentAvailability.objects.bulk_create(to_create)
                    created_cnt = len(to_create)
                if to_update:
                    AgentAvailability.objects.bulk_update(
                        to_update,
                        ["availability_status", "start_time", "end_time", "remarks"],
                    )
                    updated_cnt = len(to_update)

                # Reassign slots that clash with days now set to off
                impact_summary = None
                warning = None
                if off_dates:
                    affected_slot_ids = list(
                        InspectionSlot.objects.filter(
                            agent=user,
                            scheduled_datetime__date__in=off_dates,
                            status__in=[InspectionStatus.CONFIRMED, InspectionStatus.PENDING, InspectionStatus.RESCHEDULED],
                        ).values_list("id", flat=True)
                    )
                    if affected_slot_ids:
                        from Inspection.services import reassign_absent_agent_bookings
                        for d in off_dates:
                            reassign_absent_agent_bookings(user.pk, d)

                        unassigned_cnt = InspectionSlot.objects.filter(
                            id__in=affected_slot_ids,
                            status=InspectionStatus.UNASSIGNED_ALERT,
                        ).count()
                        reassigned_cnt = len(affected_slot_ids) - unassigned_cnt
                        impact_summary = {
                            "affected_inspections_count": len(affected_slot_ids),
                            "reassigned_count": reassigned_cnt,
                            "unassigned_alerts_count": unassigned_cnt,
                        }
                        if unassigned_cnt > 0:
                            warning = (
                                f"{unassigned_cnt} scheduled inspection visit(s) could not be automatically reassigned "
                                f"due to lack of field agent coverage in {assigned_city}. Platform operations have been alerted."
                            )

            shift_hours_display = (
                f"{st.strftime('%I:%M %p')} - {et.strftime('%I:%M %p')}"
                if (st and et)
                else "Flexible"
            )
            return Response({
                "message": f"Weekly schedule successfully applied for {weeks_ahead} weeks ahead.",
                "working_days": [WEEKDAY_NAMES[i] for i in sorted(active_weekday_indices)],
                "shift_hours": shift_hours_display,
                "records_created": created_cnt,
                "records_updated": updated_cnt,
                "preserved_leaves_count": preserved_leaves_cnt,
                "impact_summary": impact_summary,
                "warning": warning,
            }, status=status.HTTP_200_OK)

        return Response(
            {"detail": "Invalid action. Supported actions: 'weekly_schedule', 'today_status', 'date_override'."},
            status=status.HTTP_400_BAD_REQUEST,
        )
