import calendar
from datetime import timedelta, time

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.models import Admin, UserRoles

from .models import AgentAvailability
from .permissions import IsAdminRole
from .serializers import (
    AgentAvailabilitySerializer,
    AgentBriefSerializer,
    BulkAvailabilityEntrySerializer,
    django_error_to_drf,
    parse_single_time,
)
from .services import get_agent_daily_status


def is_platform_admin(user):
    """Check if the requesting user has platform administrative privileges."""
    if not user or not user.is_authenticated:
        return False
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() == "ADMIN"
    )


def is_agent_user(user):
    """Check if the requesting user is an active CityNest field verification inspector."""
    if not user or not user.is_authenticated:
        return False
    return str(getattr(user, "role", "")).upper() in (
        "CITY_NEST_AGENT",
        "AGENT",
        "BUILDER_AGENT",
    )


class AgentAvailabilityListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if is_platform_admin(request.user):
            qs = AgentAvailability.objects.select_related("agent").all()
        else:
            qs = AgentAvailability.objects.select_related("agent").filter(agent=request.user)

        # Optional filters matching frontend
        agent_filter = request.query_params.get("agent") or request.query_params.get("agent_id") or request.query_params.get("agentId")
        if agent_filter and agent_filter != "All Agents":
            qs = qs.filter(agent__user_id=agent_filter)

        status_filter = request.query_params.get("status") or request.query_params.get("availability_status")
        if status_filter and status_filter != "All Status":
            from .serializers import normalize_status
            qs = qs.filter(availability_status=normalize_status(status_filter))

        date_from = request.query_params.get("date_from") or request.query_params.get("from_date")
        if date_from:
            from .serializers import normalize_date
            d_parsed = normalize_date(date_from)
            if d_parsed:
                qs = qs.filter(date__gte=d_parsed)

        date_to = request.query_params.get("date_to") or request.query_params.get("to_date")
        if date_to:
            from .serializers import normalize_date
            d_parsed = normalize_date(date_to)
            if d_parsed:
                qs = qs.filter(date__lte=d_parsed)

        search_q = request.query_params.get("search")
        if search_q:
            qs = qs.filter(agent__name__icontains=search_q) | qs.filter(agent__user_id__icontains=search_q)

        serializer = AgentAvailabilitySerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        is_admin = is_platform_admin(request.user)
        is_agent = is_agent_user(request.user)
        if not is_admin and not is_agent:
            return Response(
                {"detail": "Only agents or platform administrators can create availability schedules."},
                status=status.HTTP_403_FORBIDDEN,
            )

        raw_data = request.data

        # 1. Handle list of availability items
        if isinstance(raw_data, list):
            results = []
            with transaction.atomic():
                for item in raw_data:
                    d = item.copy() if hasattr(item, "copy") else dict(item)
                    if not is_admin:
                        d["agent"] = request.user.user_id
                    serializer = AgentAvailabilitySerializer(data=d)
                    if not serializer.is_valid():
                        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                    instance = serializer.save()
                    results.append(AgentAvailabilitySerializer(instance).data)
            return Response({
                "message": f"{len(results)} availability record(s) created successfully!",
                "count": len(results),
                "records": results,
            }, status=status.HTTP_201_CREATED)

        data = raw_data.copy() if hasattr(raw_data, "copy") else dict(raw_data)
        if not is_admin:
            data["agent"] = request.user.user_id

        # 2. Check for multi-date submission ('dates' or list in 'date')
        dates_list = data.get("dates") or (data.get("date") if isinstance(data.get("date"), list) else None)
        if dates_list and isinstance(dates_list, list):
            results = []
            agent_id = data.get("agentId") or data.get("agent_id") or data.get("agent")
            with transaction.atomic():
                for d_val in dates_list:
                    item_data = dict(data)
                    item_data["date"] = d_val
                    if agent_id:
                        item_data["agent"] = agent_id
                    serializer = AgentAvailabilitySerializer(data=item_data)
                    if not serializer.is_valid():
                        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                    instance = serializer.save()
                    results.append(AgentAvailabilitySerializer(instance).data)
            return Response({
                "message": f"{len(results)} availability record(s) created successfully!",
                "count": len(results),
                "records": results,
            }, status=status.HTTP_201_CREATED)

        # 3. Standard single record creation
        serializer = AgentAvailabilitySerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        instance = serializer.save()
        return Response(AgentAvailabilitySerializer(instance).data, status=status.HTTP_201_CREATED)


class AgentWeeklyScheduleView(APIView):
    """
    POST /api/availability/agent-availability/weekly-schedule/
    Saves and rosters an agent's recurring weekly availability schedule.
    Matches the 'Manage availability for <Agent>' modal.
    Accepts:
    - agent_id / agentId / agent (str)
    - days: list of weekdays (e.g. ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"] or [True, True, True, True, True, False, False])
    - from_time / fromTime / start_time (e.g. "09:00")
    - to_time / toTime / end_time (e.g. "18:00")
    - weeks_ahead: int (default 4)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        is_admin = is_platform_admin(request.user)
        is_agent = is_agent_user(request.user)
        if not is_admin and not is_agent:
            return Response(
                {"detail": "Only agents or platform administrators can manage weekly schedules."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data
        agent_id = data.get("agent_id") or data.get("agentId") or data.get("agent")
        if not agent_id:
            agent_id = request.user.user_id if not is_admin else None

        if not agent_id:
            return Response({"detail": "agent_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            agent = Admin.objects.get(user_id=agent_id)
        except Admin.DoesNotExist:
            return Response({"detail": "Agent not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_admin and request.user.pk != agent.pk:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        days_input = data.get("days") or data.get("working_days") or data.get("weekly_schedule")
        if not days_input:
            return Response({"detail": "days or working_days is required."}, status=status.HTTP_400_BAD_REQUEST)
        weekdays_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

        active_weekday_indices = set()
        if isinstance(days_input, list):
            for idx, item in enumerate(days_input):
                if isinstance(item, bool) and item and idx < 7:
                    active_weekday_indices.add(idx)
                elif isinstance(item, str) and item.title() in weekdays_names:
                    active_weekday_indices.add(weekdays_names.index(item.title()))
                elif isinstance(item, int) and 0 <= item <= 6:
                    active_weekday_indices.add(item)
        elif isinstance(days_input, dict):
            for name, is_active in days_input.items():
                if is_active and name.title() in weekdays_names:
                    active_weekday_indices.add(weekdays_names.index(name.title()))

        from_t_str = data.get("from_time") or data.get("fromTime") or data.get("start_time")
        to_t_str = data.get("to_time") or data.get("toTime") or data.get("end_time")

        parsed_st = parse_single_time(from_t_str)
        parsed_et = parse_single_time(to_t_str)

        weeks_ahead = int(data.get("weeks_ahead", 4))
        today = timezone.localdate()
        total_days = weeks_ahead * 7
        end_date = today + timedelta(days=total_days - 1)

        existing_records = {
            rec.date: rec
            for rec in AgentAvailability.objects.filter(
                agent=agent,
                date__range=(today, end_date),
            )
        }

        created_count = 0
        updated_count = 0

        for day_offset in range(total_days):
            current_date = today + timedelta(days=day_offset)
            is_working = current_date.weekday() in active_weekday_indices
            status_val = "present" if is_working else "on_leave"
            st_val = parsed_st if is_working else None
            et_val = parsed_et if is_working else None
            rem_val = "Weekly scheduled shift" if is_working else "Weekly off"

            if current_date in existing_records:
                rec = existing_records[current_date]
                rec.availability_status = status_val
                rec.start_time = st_val
                rec.end_time = et_val
                rec.remarks = rem_val
                rec.save()
                updated_count += 1
            else:
                AgentAvailability.objects.create(
                    agent=agent,
                    date=current_date,
                    availability_status=status_val,
                    start_time=st_val,
                    end_time=et_val,
                    remarks=rem_val,
                )
                created_count += 1

        return Response({
            "message": f"Weekly schedule saved for {agent.name}. {created_count} records created, {updated_count} updated across {weeks_ahead} weeks.",
            "agent_id": agent.user_id,
            "agent_name": agent.name,
            "working_days": [weekdays_names[i] for i in sorted(active_weekday_indices)],
            "working_hours": f"{parsed_st.strftime('%I:%M %p')} - {parsed_et.strftime('%I:%M %p')}",
            "created": created_count,
            "updated": updated_count,
        }, status=status.HTTP_200_OK)


class AgentAvailabilityDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk):
        return AgentAvailability.objects.select_related("agent").filter(pk=pk).first()

    def _can_access(self, obj, user):
        return is_platform_admin(user) or obj.agent_id == user.pk

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Availability record not found"}, status=status.HTTP_404_NOT_FOUND)
        if not self._can_access(obj, request.user):
            return Response(
                {"detail": "You do not have access to this availability record."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(AgentAvailabilitySerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Availability record not found"}, status=status.HTTP_404_NOT_FOUND)
        if not self._can_access(obj, request.user):
            return Response(
                {"detail": "You do not have access to this availability record."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data.copy()
        if not is_platform_admin(request.user):
            data["agent"] = request.user.user_id
        serializer = AgentAvailabilitySerializer(obj, data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Availability record not found"}, status=status.HTTP_404_NOT_FOUND)
        if not self._can_access(obj, request.user):
            return Response(
                {"detail": "You do not have access to this availability record."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data.copy()
        if not is_platform_admin(request.user):
            data["agent"] = request.user.user_id
        serializer = AgentAvailabilitySerializer(obj, data=data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Availability record not found"}, status=status.HTTP_404_NOT_FOUND)
        if not self._can_access(obj, request.user):
            return Response(
                {"detail": "You do not have access to this availability record."},
                status=status.HTTP_403_FORBIDDEN,
            )
        obj.delete()
        return Response({"message": "Availability record deleted successfully."}, status=status.HTTP_200_OK)


class AgentAvailabilityStatusView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        date_param = request.query_params.get("date")
        if date_param:
            target_date = parse_date(date_param)
            if not target_date:
                return Response(
                    {"date": "Invalid date format, expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST
                )
        else:
            target_date = timezone.localdate()

        agents = Admin.objects.filter(role=UserRoles.CITY_NEST_AGENT, is_active=True).order_by("name")
        results = []
        for agent in agents:
            daily = get_agent_daily_status(agent, target_date)
            results.append({"agent": AgentBriefSerializer(agent).data, **daily})

        return Response({"date": target_date.isoformat(), "agents": results}, status=status.HTTP_200_OK)


class AgentAvailabilityBulkView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        agent_id = request.data.get("agent_id")
        entries = request.data.get("availability_entries")

        if not agent_id or not isinstance(entries, list):
            return Response(
                {"detail": "agent_id and availability_entries (list) are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            agent = Admin.objects.get(user_id=agent_id)
        except Admin.DoesNotExist:
            return Response({"detail": "Agent not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_platform_admin(request.user) and request.user.pk != agent.pk:
            return Response(
                {"detail": "You can only submit availability for your own agent_id."},
                status=status.HTTP_403_FORBIDDEN,
            )

        update_existing = bool(request.data.get("update_existing", True))
        created, updated, skipped, failed = 0, 0, 0, 0
        errors = []

        for index, entry in enumerate(entries):
            entry_serializer = BulkAvailabilityEntrySerializer(data=entry if isinstance(entry, dict) else {})
            if not entry_serializer.is_valid():
                failed += 1
                errors.append(
                    {
                        "index": index,
                        "date": entry.get("date") if isinstance(entry, dict) else None,
                        "errors": entry_serializer.errors,
                    }
                )
                continue

            data = entry_serializer.validated_data
            entry_date = data["date"]

            existing = AgentAvailability.objects.filter(agent=agent, date=entry_date).first()
            if existing:
                if not update_existing:
                    skipped += 1
                    continue
                for k, v in data.items():
                    setattr(existing, k, v)
                try:
                    existing.save()
                    updated += 1
                except DjangoValidationError as exc:
                    failed += 1
                    errors.append({"index": index, "date": str(entry_date), "errors": django_error_to_drf(exc)})
                continue

            try:
                AgentAvailability.objects.create(agent=agent, **data)
                created += 1
            except DjangoValidationError as exc:
                failed += 1
                errors.append({"index": index, "date": str(entry_date), "errors": django_error_to_drf(exc)})

        return Response(
            {"created": created, "updated": updated, "skipped": skipped, "failed": failed, "errors": errors},
            status=status.HTTP_200_OK,
        )


class AgentAvailabilityHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, agent_id):
        try:
            agent = Admin.objects.get(user_id=agent_id)
        except Admin.DoesNotExist:
            return Response({"detail": "Agent not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_platform_admin(request.user) and request.user.pk != agent.pk:
            return Response(
                {"detail": "You do not have access to this agent's availability history."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qs = AgentAvailability.objects.filter(agent=agent)

        date_from = request.query_params.get("date_from")
        if date_from:
            parsed = parse_date(date_from)
            if not parsed:
                return Response(
                    {"date_from": "Invalid date format, expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST
                )
            qs = qs.filter(date__gte=parsed)

        date_to = request.query_params.get("date_to")
        if date_to:
            parsed = parse_date(date_to)
            if not parsed:
                return Response(
                    {"date_to": "Invalid date format, expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST
                )
            qs = qs.filter(date__lte=parsed)

        serializer = AgentAvailabilitySerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AllAgentsAvailabilityView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = AgentAvailability.objects.select_related("agent").all()

        date_from_param = request.query_params.get("date_from")
        date_to_param = request.query_params.get("date_to")
        period = request.query_params.get("period")

        if date_from_param or date_to_param:
            if date_from_param:
                parsed = parse_date(date_from_param)
                if not parsed:
                    return Response(
                        {"date_from": "Invalid date format, expected YYYY-MM-DD."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                qs = qs.filter(date__gte=parsed)
            if date_to_param:
                parsed = parse_date(date_to_param)
                if not parsed:
                    return Response(
                        {"date_to": "Invalid date format, expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST
                    )
                qs = qs.filter(date__lte=parsed)
        elif period == "weekly":
            today = timezone.localdate()
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
            qs = qs.filter(date__range=(start, end))
        elif period == "monthly" or not period:
            today = timezone.localdate()
            start = today.replace(day=1)
            last_day = calendar.monthrange(today.year, today.month)[1]
            end = today.replace(day=last_day)
            qs = qs.filter(date__range=(start, end))
        else:
            return Response({"period": "Must be 'weekly' or 'monthly'."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AgentAvailabilitySerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


# ════════════════════════════════════════════════════════════════════════
# ADMIN SLOT CONFIGURATION & OVERRIDE VIEWS
# ════════════════════════════════════════════════════════════════════════

from rest_framework.permissions import AllowAny
from .models import BusinessHoursConfig, WeekdayRule, DateRule, SlotOverrideRule, Weekday
from .serializers import (
    BusinessHoursConfigSerializer,
    WeekdayRuleSerializer,
    DateRuleSerializer,
    SlotOverrideRuleSerializer,
)


class BusinessHoursConfigView(APIView):
    """
    GET:  Retrieve active platform business hours & timing configuration.
    PUT/PATCH: Admin updates business hours, slot duration, cooldown gap, hold TTL.
    """
    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH"):
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        config = BusinessHoursConfig.get_config()
        return Response(BusinessHoursConfigSerializer(config).data)

    def put(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        config = BusinessHoursConfig.get_config()
        serializer = BusinessHoursConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        return self.put(request)


class WeekdayRuleListView(APIView):
    """
    GET: List all 7 weekday rules (auto-creates default Mon-Sun if missing).
    PUT: Admin updates open/closed status or custom hours for weekdays.
    """
    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "POST"):
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        # Ensure all 7 days exist
        for w in Weekday:
            WeekdayRule.objects.get_or_create(
                weekday=w.value,
                defaults={"is_open": (w.value != Weekday.SUNDAY.value)},
            )
        rules = WeekdayRule.objects.all().order_by("weekday")
        return Response(WeekdayRuleSerializer(rules, many=True).data)

    def put(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        if isinstance(data, list):
            updated = []
            for item in data:
                w_val = item.get("weekday")
                rule = WeekdayRule.objects.filter(weekday=w_val).first()
                if rule:
                    serializer = WeekdayRuleSerializer(rule, data=item, partial=True)
                    if serializer.is_valid():
                        serializer.save()
                        updated.append(serializer.data)
            return Response(updated, status=status.HTTP_200_OK)
        else:
            w_val = data.get("weekday")
            rule = WeekdayRule.objects.filter(weekday=w_val).first()
            if not rule:
                return Response({"detail": "Weekday rule not found."}, status=status.HTTP_404_NOT_FOUND)
            serializer = WeekdayRuleSerializer(rule, data=data, partial=True)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)


class DateRuleListCreateView(APIView):
    """
    GET:  List all date-specific holiday and special opening rules.
    POST: Admin creates a date holiday or special opening.
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        qs = DateRule.objects.all().order_by("-date")
        year = request.query_params.get("year")
        if year and year.isdigit():
            qs = qs.filter(date__year=int(year))
        return Response(DateRuleSerializer(qs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        serializer = DateRuleSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        rule = serializer.save()
        return Response(DateRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class DateRuleDetailView(APIView):
    """
    GET: Retrieve a single date rule.
    PUT/PATCH: Admin updates a date rule.
    DELETE: Admin deletes a date rule.
    """
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request, pk):
        rule = DateRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(DateRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = DateRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = DateRuleSerializer(rule, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = DateRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = DateRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = DateRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response({"message": "Date rule deleted successfully."}, status=status.HTTP_200_OK)


class SlotOverrideRuleListCreateView(APIView):
    """
    GET:  List all slot overrides (filtered by inspector, rule_type, date, etc.).
    POST: Admin creates a slot override (e.g. Lunch 1-2 PM blocked for everyone or single agent).
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        qs = SlotOverrideRule.objects.select_related("inspector").all().order_by("-created_at")
        rule_type = request.query_params.get("rule_type")
        if rule_type:
            qs = qs.filter(rule_type=rule_type.upper())
        inspector_id = request.query_params.get("inspector") or request.query_params.get("inspector_id")
        if inspector_id:
            qs = qs.filter(inspector_id=inspector_id)
        return Response(SlotOverrideRuleSerializer(qs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        serializer = SlotOverrideRuleSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        rule = serializer.save()
        return Response(SlotOverrideRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class SlotOverrideRuleDetailView(APIView):
    """
    GET: Retrieve a single slot override rule.
    PUT/PATCH: Admin updates a slot override rule.
    DELETE: Admin deletes a slot override.
    """
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request, pk):
        rule = SlotOverrideRule.objects.select_related("inspector").filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SlotOverrideRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = SlotOverrideRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SlotOverrideRuleSerializer(rule, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(SlotOverrideRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = SlotOverrideRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SlotOverrideRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(SlotOverrideRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        rule = SlotOverrideRule.objects.filter(pk=pk).first()
        if not rule:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response({"message": "Slot override rule deleted successfully."}, status=status.HTTP_200_OK)


class DynamicSlotsView(APIView):
    """
    GET /api/availability/slots/
    Fully dynamic time slot generation managed by Admin configurations.
    Returns:
    - Business hours, slot duration, cooldown gap, hold TTL
    - Generated slots with real-time inspector capacity and precedence resolution
    POST /api/availability/slots/
    Admin endpoint to dynamically preview/generate slots with custom overrides without persisting.
    """
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        date_str = request.query_params.get("date")
        if not date_str:
            target_date = timezone.localdate()
        else:
            target_date = parse_date(date_str)
            if not target_date:
                return Response(
                    {"detail": "Invalid date format, expected YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        city = request.query_params.get("city")
        from .slot_engine import generate_day_slots
        slots_data = generate_day_slots(target_date=target_date, city=city)

        config = BusinessHoursConfig.get_config()

        return Response({
            "date": target_date.isoformat(),
            "city": city,
            "slot_duration_minutes": config.slot_duration_minutes,
            "cooldown_gap_minutes": config.cooldown_gap_minutes,
            "payment_hold_minutes": config.payment_hold_minutes,
            "total_slots": len(slots_data),
            "available_slots_count": len([s for s in slots_data if s.get("is_available")]),
            "slots": slots_data,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        date_str = request.data.get("date")
        if not date_str:
            target_date = timezone.localdate()
        else:
            target_date = parse_date(date_str)
            if not target_date:
                return Response(
                    {"detail": "Invalid date format, expected YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        city = request.data.get("city")
        config = BusinessHoursConfig.get_config()
        config_override = None

        slot_dur = request.data.get("slot_duration_minutes")
        cooldown_gap = request.data.get("cooldown_gap_minutes")
        start_time_in = request.data.get("business_start_time")
        end_time_in = request.data.get("business_end_time")

        if any(x is not None for x in (slot_dur, cooldown_gap, start_time_in, end_time_in)):
            config_override = BusinessHoursConfig(
                business_start_time=parse_single_time(start_time_in) or config.business_start_time,
                business_end_time=parse_single_time(end_time_in) or config.business_end_time,
                slot_duration_minutes=int(slot_dur) if slot_dur is not None else config.slot_duration_minutes,
                cooldown_gap_minutes=int(cooldown_gap) if cooldown_gap is not None else config.cooldown_gap_minutes,
                payment_hold_minutes=config.payment_hold_minutes,
                is_active=True,
            )

        from .slot_engine import generate_day_slots
        slots_data = generate_day_slots(target_date=target_date, city=city, config_override=config_override)
        active_config = config_override or config

        return Response({
            "date": target_date.isoformat(),
            "city": city,
            "slot_duration_minutes": active_config.slot_duration_minutes,
            "cooldown_gap_minutes": active_config.cooldown_gap_minutes,
            "payment_hold_minutes": active_config.payment_hold_minutes,
            "total_slots": len(slots_data),
            "available_slots_count": len([s for s in slots_data if s.get("is_available")]),
            "slots": slots_data,
        }, status=status.HTTP_200_OK)

