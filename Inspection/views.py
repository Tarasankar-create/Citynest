from django.db import models
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import InspectionSlot
from .serializers import (
    InspectionSlotCreateSerializer,
    InspectionSlotHoldSerializer,
    InspectionSlotSerializer,
    InspectionSlotUpdateSerializer,
)
from .services import assign_available_agent


def _is_admin(user):
    """Return True if user is authenticated and has Admin privileges."""
    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )
    )


class InspectionSlotListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def _owner_listing_ids(self, user):
        from Listings.models import PropertyListing
        return PropertyListing.objects.filter(
            user=user.user_id
        ).values_list("listing_id", flat=True)

    def get(self, request):
        user = request.user
        role_upper = str(user.role or "").strip().upper()
        if _is_admin(user):
            qs = InspectionSlot.objects.select_related("agent").all()
        elif role_upper == "CITY_NEST_AGENT":
            qs = InspectionSlot.objects.select_related("agent").filter(agent=user)
        elif role_upper in ("OWNER", "AGENT", "BUILDER_AGENT", "AGENT_BROKER", "BUILDER"):
            qs = InspectionSlot.objects.select_related("agent").filter(
                listing_id__in=self._owner_listing_ids(user)
            )
        elif role_upper == "BUYER":
            qs = InspectionSlot.objects.select_related("agent").filter(
                models.Q(buyer_mobile=user.mobile_number) | models.Q(buyer_name=user.name)
            )
        else:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        qs = qs.order_by("-scheduled_datetime", "-created_at")

        # Optional pagination if page or page_size/limit is supplied
        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param or page_size_param:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size_query_param = "page_size"
            if page_size_param:
                try:
                    paginator.page_size = max(1, min(int(page_size_param), 100))
                except (ValueError, TypeError):
                    paginator.page_size = 20
            else:
                paginator.page_size = 20
            paginated_qs = paginator.paginate_queryset(qs, request)
            serializer = InspectionSlotSerializer(paginated_qs, many=True)
            return paginator.get_paginated_response(serializer.data)

        return Response(InspectionSlotSerializer(qs, many=True).data)

    def post(self, request):
        role_upper = str(request.user.role or "").strip().upper()
        ALLOWED_ROLES = ("ADMIN", "OWNER", "AGENT", "BUILDER_AGENT", "AGENT_BROKER", "BUILDER", "BUYER", "CITY_NEST_AGENT")
        if role_upper not in ALLOWED_ROLES and not _is_admin(request.user):
            return Response(
                {"detail": "You do not have permission to book an inspection slot."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        # Set booking source accurately based on requester role
        if role_upper == "BUYER":
            data.setdefault("booking_source", "BUYER")
        elif not data.get("booking_source"):
            data["booking_source"] = "OWNER"

        # Verification payment check: If booking is for an OWNER verification, ensure fee is paid
        if data.get("booking_source") == "OWNER" and not _is_admin(request.user):
            listing_id = data.get("listing_id")
            if listing_id:
                from Listings.models import PropertyListing
                listing = PropertyListing.objects.filter(listing_id=listing_id).first()
                if listing and not listing.verification_fee_paid:
                    return Response(
                        {
                            "detail": "Verification fee must be paid before booking an owner verification inspection slot. Please request a verification payment link from Admin or book via /api/listings/properties/<id>/book-slot/.",
                            "code": "VERIFICATION_FEE_REQUIRED",
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        # Pre-fill buyer details if customer/buyer
        if not data.get("buyer_name") and getattr(request.user, "name", None):
            data["buyer_name"] = request.user.name
        if not data.get("buyer_mobile") and getattr(request.user, "mobile_number", None):
            data["buyer_mobile"] = request.user.mobile_number

        serializer = InspectionSlotCreateSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Auto-assign available agent if agent not specified
        validated_data = serializer.validated_data
        if not validated_data.get("agent"):
            auto_agent = assign_available_agent(
                listing_id=validated_data.get("listing_id"),
                scheduled_datetime=validated_data.get("scheduled_datetime"),
            )
            if auto_agent:
                validated_data["agent"] = auto_agent

        slot = serializer.save()
        return Response(
            InspectionSlotSerializer(slot).data,
            status=status.HTTP_201_CREATED,
        )


class InspectionSlotDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_slot(self, pk):
        return InspectionSlot.objects.select_related("agent").filter(pk=pk).first()

    def get(self, request, pk):
        slot = self._get_slot(pk)
        if not slot:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InspectionSlotSerializer(slot).data)

    def patch(self, request, pk):
        slot = self._get_slot(pk)
        if not slot:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        user = request.user
        if not _is_admin(user) and slot.agent != user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        serializer = InspectionSlotUpdateSerializer(slot, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(InspectionSlotSerializer(slot).data)

    def delete(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin only."}, status=status.HTTP_403_FORBIDDEN)
        slot = self._get_slot(pk)
        if not slot:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        slot.delete()
        return Response({"message": "Deleted successfully."}, status=status.HTTP_200_OK)


class InspectionQueueView(APIView):
    """Admin only — upcoming pending/confirmed slots."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_admin(request.user):
            return Response({"detail": "Admin only."}, status=status.HTTP_403_FORBIDDEN)
        qs = InspectionSlot.objects.select_related("agent").filter(
            scheduled_datetime__gte=timezone.now(),
            status__in=["pending", "confirmed"],
        ).order_by("scheduled_datetime")

        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param or page_size_param:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size_query_param = "page_size"
            if page_size_param:
                try:
                    paginator.page_size = max(1, min(int(page_size_param), 100))
                except (ValueError, TypeError):
                    paginator.page_size = 20
            else:
                paginator.page_size = 20
            paginated_qs = paginator.paginate_queryset(qs, request)
            serializer = InspectionSlotSerializer(paginated_qs, many=True)
            return paginator.get_paginated_response(serializer.data)

        return Response(InspectionSlotSerializer(qs, many=True).data)


class AgentInspectionSlotsView(APIView):
    """Admin or agent themselves — slots for a specific agent."""
    permission_classes = [IsAuthenticated]

    def get(self, request, agent_id):
        user = request.user
        if not _is_admin(user) and user.user_id != agent_id:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        qs = InspectionSlot.objects.select_related("agent").filter(
            agent__user_id=agent_id
        ).order_by("-scheduled_datetime", "-created_at")

        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param or page_size_param:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size_query_param = "page_size"
            if page_size_param:
                try:
                    paginator.page_size = max(1, min(int(page_size_param), 100))
                except (ValueError, TypeError):
                    paginator.page_size = 20
            else:
                paginator.page_size = 20
            paginated_qs = paginator.paginate_queryset(qs, request)
            serializer = InspectionSlotSerializer(paginated_qs, many=True)
            return paginator.get_paginated_response(serializer.data)

        return Response(InspectionSlotSerializer(qs, many=True).data)


class InspectionSlotAutoAssignView(APIView):
    """Endpoint for Admin or Property Owner to auto-assign / re-assign an available agent to an inspection slot."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        slot = InspectionSlot.objects.select_related("agent").filter(pk=pk).first()
        if not slot:
            return Response({"detail": "Inspection slot not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and slot.agent != request.user:
            from Listings.models import PropertyListing
            is_owner = PropertyListing.objects.filter(
                listing_id=slot.listing_id,
                user=request.user.user_id,
            ).exists()
            if not is_owner:
                return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        agent = assign_available_agent(slot.listing_id, slot.scheduled_datetime)
        if not agent:
            return Response(
                {
                    "detail": "No eligible agents available for this slot time.",
                    "slot": InspectionSlotSerializer(slot).data,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        slot.agent = agent
        slot.save(update_fields=["agent"])

        return Response(
            {
                "message": f'Agent "{agent.name}" ({agent.user_id}) auto-assigned successfully.',
                "slot": InspectionSlotSerializer(slot).data,
            },
            status=status.HTTP_200_OK,
        )


# ═════════════════════════════════════════════════════════════════════════
# SLOT AVAILABILITY, FIELD ACTIONS & OPERATIONS VIEWS
# ═════════════════════════════════════════════════════════════════════════

from rest_framework.permissions import AllowAny
from django.utils.dateparse import parse_date, parse_datetime
from datetime import date, timedelta
from AvailabilityConfig.slot_engine import generate_day_slots, get_month_calendar_availability
from .serializers import InspectionAssignmentLogSerializer
from .services import manual_assign_agent, reschedule_slot, get_slot_duration_timedelta


class CalendarAvailabilityView(APIView):
    """
    GET /api/inspection/calendar/?city=Bhubaneswar&month=2026-10
    Returns day-by-day availability for the requested month.
    A date is available only if at least 1 inspector is present and at least 1 slot is free.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        city = request.query_params.get("city")
        month_param = request.query_params.get("month")
        year_param = request.query_params.get("year")

        today = timezone.localdate()
        year = today.year
        month = today.month

        if month_param:
            if "-" in month_param:
                parts = month_param.split("-")
                try:
                    year = int(parts[0])
                    month = int(parts[1])
                except ValueError:
                    pass
            elif month_param.isdigit():
                month = int(month_param)
        if year_param and year_param.isdigit():
            year = int(year_param)

        if not (1 <= month <= 12):
            return Response({"detail": "Invalid month, must be 1-12."}, status=status.HTTP_400_BAD_REQUEST)

        calendar_data = get_month_calendar_availability(year=year, month=month, city=city)
        return Response({
            "year": year,
            "month": month,
            "city": city,
            "calendar": calendar_data,
        }, status=status.HTTP_200_OK)


class DaySlotsAvailabilityView(APIView):
    """
    GET /api/inspection/slots-available/?city=Bhubaneswar&date=2026-10-10
    Returns all slots for the specified day with:
    - is_available: true/false
    - free_inspectors: count of available inspectors
    - reason: why unavailable (e.g. "Lunch Break", "All inspectors booked", etc.)
    """
    permission_classes = [AllowAny]

    def get(self, request):
        city = request.query_params.get("city")
        date_param = request.query_params.get("date")

        if not date_param:
            target_date = timezone.localdate()
        else:
            parsed = parse_date(date_param)
            if not parsed:
                return Response({"detail": "Invalid date format, expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
            target_date = parsed

        slots_data = generate_day_slots(target_date=target_date, city=city)
        return Response({
            "date": target_date.isoformat(),
            "city": city,
            "total_slots": len(slots_data),
            "available_slots_count": len([s for s in slots_data if s["is_available"]]),
            "slots": slots_data,
        }, status=status.HTTP_200_OK)


class InspectionSlotCheckInView(APIView):
    """
    POST /api/inspection/slots/<pk>/check-in/
    Field inspector arrives on site and taps 'Start Visit'.
    Marks status = 'in_progress' and actual_check_in timestamp.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from datetime import timedelta
        slot = InspectionSlot.objects.filter(pk=pk).first()
        if not slot:
            return Response({"detail": "Inspection slot not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and slot.agent != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        now = timezone.now()
        slot_time = slot.slot_start or slot.scheduled_datetime
        if slot_time and timezone.is_naive(slot_time):
            slot_time = timezone.make_aware(slot_time, timezone.get_current_timezone())

        # Disallow premature check-in (more than 4 hours before scheduled slot) unless admin
        if not _is_admin(request.user) and slot_time:
            if now < (slot_time - timedelta(hours=4)):
                return Response(
                    {
                        "detail": "Check-in is not permitted more than 4 hours prior to the scheduled inspection time.",
                        "code": "PREMATURE_CHECK_IN",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        from Inspection.models import InspectionStatus
        slot.status = InspectionStatus.IN_PROGRESS
        slot.actual_check_in = now
        slot.save(update_fields=["status", "actual_check_in", "updated_at"])

        return Response({
            "message": "Inspection marked in progress (Check-in recorded).",
            "actual_check_in": slot.actual_check_in.isoformat(),
            "slot": InspectionSlotSerializer(slot).data,
        }, status=status.HTTP_200_OK)


class InspectionSlotCompleteView(APIView):
    """
    POST /api/inspection/slots/<pk>/complete/
    Field inspector finishes on site and taps 'Complete Visit'.
    Marks status = 'completed' and actual_check_out timestamp, triggering 30m cooldown.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        slot = InspectionSlot.objects.filter(pk=pk).first()
        if not slot:
            return Response({"detail": "Inspection slot not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user) and slot.agent != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        from Inspection.models import InspectionStatus
        decision = str(request.data.get("decision", "passed")).strip().lower()
        remarks = request.data.get("remarks") or request.data.get("notes") or ""
        rejection_reason = request.data.get("rejection_reason") or ""

        now = timezone.now()
        slot.status = InspectionStatus.COMPLETED
        # If check-in was never recorded, default it to scheduled start time or current time
        if not slot.actual_check_in:
            slot.actual_check_in = slot.slot_start or slot.scheduled_datetime or now
        if timezone.is_naive(slot.actual_check_in):
            slot.actual_check_in = timezone.make_aware(slot.actual_check_in, timezone.get_current_timezone())

        slot.actual_check_out = max(now, slot.actual_check_in)
        if remarks:
            slot.remarks = f"{slot.remarks}\n{remarks}".strip() if slot.remarks else remarks
        if rejection_reason and decision in ("failed", "rejected", "fail"):
            slot.remarks = f"{slot.remarks}\nRejection Reason: {rejection_reason}".strip() if slot.remarks else f"Rejection Reason: {rejection_reason}"
        slot.save(update_fields=["status", "actual_check_in", "actual_check_out", "remarks", "updated_at"])

        verification_result = None
        # Handle PropertyListing verification lifecycle
        if getattr(slot, "booking_source", "").upper() in ("OWNER", "ADMIN") and slot.listing_id:
            try:
                from Listings.models import PropertyListing, PropertyVerificationChecklist
                from LoginAccess.models import Admin, InAppNotification, NotificationType

                listing = PropertyListing.objects.filter(listing_id=slot.listing_id).first()
                if listing:
                    owner = Admin.objects.filter(user_id=listing.user).first()
                    checklist, _ = PropertyVerificationChecklist.objects.get_or_create(listing=listing)
                    checklist.agent = request.user

                    if decision in ("failed", "rejected", "fail"):
                        verification_result = "rejected"
                        listing.verification_status = "unverified"
                        listing.save(update_fields=["verification_status", "updated_at"])

                        checklist.notes = rejection_reason or remarks or "Field verification failed on-site criteria."
                        checklist.save(update_fields=["agent", "notes"])

                        if owner:
                            InAppNotification.send_notification(
                                recipient=owner,
                                title="Inspection Verification Notice",
                                message=f"Field verification for listing {listing.listing_id} could not be approved. Reason: {rejection_reason or remarks or 'Defects identified during on-site visit'}.",
                                notification_type=NotificationType.INSPECTION,
                                action_url=f"/listings/{listing.listing_id}",
                            )
                    else:
                        verification_result = "verified"
                        listing.verification_status = "verified"
                        listing.save(update_fields=["verification_status", "updated_at"])

                        checklist.photos_verified = request.data.get("photos_verified", True)
                        if "ownership_verified" in request.data:
                            checklist.ownership_verified = bool(request.data.get("ownership_verified"))
                        if "owner_id_verified" in request.data:
                            checklist.owner_id_verified = bool(request.data.get("owner_id_verified"))
                        checklist.verified_at = timezone.now()
                        if remarks:
                            checklist.notes = remarks
                        checklist.save()

                        if owner:
                            InAppNotification.send_notification(
                                recipient=owner,
                                title="Property Verified! 🏅",
                                message=f"Congratulations! Listing {listing.listing_id} has been physically inspected and earned the official Verified badge.",
                                notification_type=NotificationType.APPROVAL,
                                action_url=f"/listings/{listing.listing_id}",
                            )
            except Exception as listing_err:
                logger.warning("Error updating property verification status on inspection completion: %s", listing_err)

        msg = "Inspection marked completed and listing verified successfully." if verification_result == "verified" else (
            f"Inspection completed. Listing verification marked {verification_result}." if verification_result else "Inspection marked completed successfully."
        )

        return Response({
            "message": msg,
            "decision": verification_result or decision,
            "actual_check_out": slot.actual_check_out.isoformat(),
            "slot": InspectionSlotSerializer(slot).data,
        }, status=status.HTTP_200_OK)


class InspectionSlotAdminAssignView(APIView):
    """
    POST /api/inspection/slots/<pk>/assign/
    Admin manually assigns or changes the inspector on any booking.
    Accepts: { "agent_id": 5, "force": true, "note": "Reason" }
    Warns if the chosen inspector is busy; force=true overrides the warning.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        agent_id = request.data.get("agent_id") or request.data.get("agent")
        if not agent_id:
            return Response({"detail": "agent_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        force = str(request.data.get("force", "false")).lower() in ("true", "1", "yes")
        note = request.data.get("note", "")

        res = manual_assign_agent(
            slot_id=pk,
            agent_id=int(agent_id),
            admin_user=request.user,
            force=force,
            note=note,
        )

        status_code = status.HTTP_200_OK if res.get("success") else (
            status.HTTP_409_CONFLICT if res.get("warning") else status.HTTP_400_BAD_REQUEST
        )
        return Response(res, status=status_code)


class InspectionSlotRescheduleView(APIView):
    """
    POST /api/inspection/slots/<pk>/reschedule/
    Customer or Admin picks a new slot.
    Accepts: { "new_slot_start": "2026-10-12T10:00:00", "new_slot_end": "2026-10-12T11:00:00" }
    Keeps the same inspector if free at the new time, otherwise auto-assigns a new one.
    Rejects if nobody is free.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        slot = InspectionSlot.objects.filter(pk=pk).first()
        if not slot:
            return Response({"detail": "Inspection slot not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin(request.user):
            from Listings.models import PropertyListing
            is_owner = PropertyListing.objects.filter(
                listing_id=slot.listing_id,
                user=request.user.user_id,
            ).exists()
            is_buyer = (slot.buyer_mobile == getattr(request.user, "mobile_number", None))
            if not is_owner and not is_buyer and slot.agent != request.user:
                return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        start_str = request.data.get("new_slot_start") or request.data.get("slot_start") or request.data.get("scheduled_datetime")
        end_str = request.data.get("new_slot_end") or request.data.get("slot_end")

        if not start_str:
            return Response({"detail": "new_slot_start is required."}, status=status.HTTP_400_BAD_REQUEST)

        start_dt = parse_datetime(start_str)
        if not start_dt:
            return Response({"detail": "Invalid datetime format for new_slot_start."}, status=status.HTTP_400_BAD_REQUEST)

        if end_str:
            end_dt = parse_datetime(end_str)
        else:
            end_dt = start_dt + get_slot_duration_timedelta()

        res = reschedule_slot(
            slot_id=pk,
            new_slot_start=start_dt,
            new_slot_end=end_dt,
            requester_user=request.user,
        )

        status_code = status.HTTP_200_OK if res.get("success") else status.HTTP_400_BAD_REQUEST
        return Response(res, status=status_code)


class InspectionAssignmentLogsView(APIView):
    """
    GET /api/inspection/slots/<pk>/assignment-logs/
    Admin views audit history of assignments, overrides, and reschedules for a slot.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        from Inspection.models import InspectionAssignmentLog
        logs = InspectionAssignmentLog.objects.select_related(
            "assigned_agent", "previous_agent", "assigned_by"
        ).filter(slot_id=pk)

        return Response(InspectionAssignmentLogSerializer(logs, many=True).data)


class InspectionSlotHoldView(APIView):
    """
    POST /api/inspection/slots/hold/
    Places a temporary 15-minute checkout hold reservation on a slot.
    Locks capacity so no concurrent user can claim this slot while user reviews/pays.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = InspectionSlotHoldSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        from Inspection.services import create_slot_hold
        data = serializer.validated_data
        res = create_slot_hold(
            listing_id=data["listing_id"],
            slot_start=data["slot_start"],
            slot_end=data.get("slot_end"),
            buyer_name=data.get("buyer_name", ""),
            buyer_mobile=data.get("buyer_mobile", ""),
            user=request.user if request.user and request.user.is_authenticated else None,
        )

        status_code = status.HTTP_201_CREATED if res.get("success") else status.HTTP_400_BAD_REQUEST
        return Response(res, status=status_code)


class InspectionSlotReleaseHoldView(APIView):
    """
    POST /api/inspection/slots/<pk>/release-hold/
    Manually releases a temporary checkout hold.
    """
    permission_classes = [AllowAny]

    def post(self, request, pk):
        from Inspection.services import release_slot_hold
        res = release_slot_hold(
            hold_id=pk,
            user=request.user if request.user and request.user.is_authenticated else None,
            mobile=request.data.get("buyer_mobile") or request.query_params.get("buyer_mobile"),
        )
        status_code = status.HTTP_200_OK if res.get("success") else (
            status.HTTP_403_FORBIDDEN if res.get("forbidden") else status.HTTP_404_NOT_FOUND
        )
        return Response(res, status=status_code)


class InspectionSlotCancelView(APIView):
    """
    POST /api/inspection/slots/<pk>/cancel/
    Allows listing owner, buyer, or admin to cancel an inspection booking.
    Enforces 2-hour minimum advance notice for customers.
    Resets listing verification status so owner can rebook.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from datetime import timedelta
        from django.utils import timezone
        from Inspection.models import InspectionStatus

        slot = InspectionSlot.objects.select_related("agent").filter(pk=pk).first()
        if not slot:
            return Response({"detail": "Inspection slot not found."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_admin = _is_admin(user)

        # Check permissions
        is_owner = False
        from Listings.models import PropertyListing
        listing = PropertyListing.objects.filter(listing_id=slot.listing_id).first()
        if listing and getattr(user, "user_id", None) == listing.user:
            is_owner = True
        is_buyer = bool(getattr(user, "mobile_number", None) and slot.buyer_mobile == user.mobile_number)
        is_agent = (slot.agent == user)

        if not is_admin and not is_owner and not is_buyer and not is_agent:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if slot.status == InspectionStatus.COMPLETED:
            return Response({"detail": "Cannot cancel a completed inspection."}, status=status.HTTP_400_BAD_REQUEST)
        if slot.status == InspectionStatus.CANCELLED:
            return Response({"detail": "This inspection slot is already cancelled."}, status=status.HTTP_400_BAD_REQUEST)

        # 2-hour notice window check for non-admins
        slot_time = slot.slot_start or slot.scheduled_datetime
        if slot_time and timezone.is_naive(slot_time):
            slot_time = timezone.make_aware(slot_time, timezone.get_current_timezone())
        if not is_admin and slot_time:
            if slot_time - timezone.now() < timedelta(hours=2):
                return Response({
                    "detail": "Cancellations require at least 2 hours advance notice before the scheduled inspection time. Please contact support or admin for urgent requests.",
                    "code": "ADVANCE_NOTICE_REQUIRED",
                }, status=status.HTTP_400_BAD_REQUEST)

        reason = request.data.get("reason", "Cancelled by user")
        slot.status = InspectionStatus.CANCELLED
        slot.remarks = f"{slot.remarks or ''}\nCancellation Reason: {reason}".strip()
        slot.save(update_fields=["status", "remarks", "updated_at"])

        # Reset PropertyListing verification status if owner/admin booking
        if listing and getattr(slot, "booking_source", "").upper() in ("OWNER", "ADMIN"):
            new_verif = "pending_inspection" if listing.verification_fee_paid else "unverified"
            listing.verification_status = new_verif
            listing.assigned_agent = None
            listing.slot_booking_datetime = None
            listing.save(update_fields=["verification_status", "assigned_agent", "slot_booking_datetime", "updated_at"])

        # Dispatch cancellation notifications
        try:
            from Inspection.notifications.service import dispatch_inspection_notifications
            dispatch_inspection_notifications(slot.pk, ["inspection_status_changed"])
        except Exception:
            pass

        return Response({
            "message": "Inspection slot cancelled successfully.",
            "slot": InspectionSlotSerializer(slot).data,
        }, status=status.HTTP_200_OK)

