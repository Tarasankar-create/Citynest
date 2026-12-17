import logging
import re
from urllib.parse import quote
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.core.paginator import Paginator
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from Enquiry.models import Enquiry, InstantCallback
from Listings.models import PropertyListing
from Builder.models import BuilderProject
from AgentPortal.serializers import format_inr, format_relative_time
from .properties import _is_citynest_field_agent_or_admin

logger = logging.getLogger(__name__)


class AgentMyEnquiriesView(APIView):
    """
    GET /api/agent-portal/my-enquiries/
    Tailored Lead Management CRM for CityNest Field Agents.
    Query Parameters:
      - ?filter=all (default) | new | today_follow_ups | contacted | closed | callbacks
      - ?search=<keyword> (matches name, mobile, email, property ID, notes)
      - ?page=<int>&page_size=<int> (optional pagination)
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
        base_qs = Enquiry.objects.filter(assigned_agent=user)

        # -------------------------------------------------------------
        # Tab Counters
        # -------------------------------------------------------------
        all_count = base_qs.count()
        new_count = base_qs.filter(status="new").count()
        today_follow_ups_count = base_qs.filter(
            follow_up_date__date__lte=today
        ).exclude(status="closed").count()
        contacted_count = base_qs.filter(status="contacted").count()
        closed_count = base_qs.filter(status="closed").count()

        callbacks_qs = InstantCallback.objects.filter(
            Q(assigned_agent=user) | Q(assigned_agent__isnull=True, status="pending")
        )
        callbacks_count = callbacks_qs.count()

        tab_counts = {
            "all": all_count,
            "new": new_count,
            "today_follow_ups": today_follow_ups_count,
            "contacted": contacted_count,
            "closed": closed_count,
            "callbacks": callbacks_count,
        }

        # -------------------------------------------------------------
        # Filtering & Search
        # -------------------------------------------------------------
        filter_mode = request.query_params.get("filter", "all").lower().strip()
        search_kw = request.query_params.get("search", "").strip()

        if filter_mode == "callbacks":
            cb_qs = callbacks_qs.order_by("-created_at")
            if search_kw:
                cb_qs = cb_qs.filter(
                    Q(name__icontains=search_kw) | Q(mobile__icontains=search_kw)
                )

            callbacks_list = []
            for cb in cb_qs:
                is_mine = (cb.assigned_agent == user)
                callbacks_list.append({
                    "id": cb.id,
                    "name": cb.name,
                    "mobile": cb.mobile,
                    "preferred_time": cb.preferred_time,
                    "status": cb.status,
                    "assigned_agent_id": cb.assigned_agent.user_id if cb.assigned_agent else None,
                    "is_assigned_to_me": is_mine,
                    "can_claim": cb.assigned_agent is None and cb.status == "pending",
                    "created_at": cb.created_at.isoformat() if cb.created_at else None,
                    "relative_time": format_relative_time(cb.created_at),
                })

            return Response({
                "tab_counts": tab_counts,
                "filter": "callbacks",
                "total_items": len(callbacks_list),
                "callbacks": callbacks_list,
                "enquiries": [],
            }, status=status.HTTP_200_OK)

        # Handle lead filtering
        enquiries_qs = base_qs
        if filter_mode == "new":
            enquiries_qs = enquiries_qs.filter(status="new")
        elif filter_mode == "today_follow_ups":
            enquiries_qs = enquiries_qs.filter(
                follow_up_date__date__lte=today
            ).exclude(status="closed")
        elif filter_mode == "contacted":
            enquiries_qs = enquiries_qs.filter(status="contacted")
        elif filter_mode == "closed":
            enquiries_qs = enquiries_qs.filter(status="closed")

        if search_kw:
            enquiries_qs = enquiries_qs.filter(
                Q(name__icontains=search_kw)
                | Q(mobile__icontains=search_kw)
                | Q(email__icontains=search_kw)
                | Q(listing_id__icontains=search_kw)
                | Q(notes__icontains=search_kw)
                | Q(message__icontains=search_kw)
            )

        enquiries_qs = enquiries_qs.order_by("-created_at")

        # Optional pagination support
        page = request.query_params.get("page")
        paginator_meta = None
        if page:
            try:
                page_num = max(1, int(page))
                page_size = max(1, min(100, int(request.query_params.get("page_size", 20))))
                paginator = Paginator(enquiries_qs, page_size)
                page_obj = paginator.get_page(page_num)
                enquiries_qs = page_obj.object_list
                paginator_meta = {
                    "total_pages": paginator.num_pages,
                    "current_page": page_num,
                    "page_size": page_size,
                    "has_next": page_obj.has_next(),
                    "has_previous": page_obj.has_previous(),
                }
            except (ValueError, TypeError):
                pass

        # Gather property preview batch
        listing_ids = list(enquiries_qs.values_list("listing_id", flat=True).distinct()) if hasattr(enquiries_qs, "values_list") else list({e.listing_id for e in enquiries_qs if e.listing_id})
        props_map = {
            p.listing_id: p
            for p in PropertyListing.objects.filter(listing_id__in=listing_ids).prefetch_related("media_files")
        }
        projects_map = {
            prj.project_id: prj
            for prj in BuilderProject.objects.filter(project_id__in=listing_ids).prefetch_related("media_files")
        }

        STATUS_LABELS = {
            "new": "Inquiry Sent",
            "read": "Viewed by Agent",
            "contacted": "Contacted",
            "closed": "Closed",
        }

        results = []
        for e in enquiries_qs:
            target_prop = props_map.get(e.listing_id)
            target_proj = projects_map.get(e.listing_id)

            prop_data = None
            if target_prop:
                media = target_prop.media_files.first()
                img = media.image.url if (media and getattr(media, "image", None)) else None
                prop_data = {
                    "listing_id": target_prop.listing_id,
                    "title": target_prop.listing_title,
                    "property_type": target_prop.property_type,
                    "city": target_prop.city,
                    "price": str(target_prop.property_price) if target_prop.property_price else None,
                    "thumbnail_image": img,
                    "is_project": False,
                }
            elif target_proj:
                media = target_proj.media_files.first()
                img = media.image.url if (media and getattr(media, "image", None)) else None
                prj_price = getattr(target_proj, "price", None) or getattr(target_proj, "min_price", None)
                prop_data = {
                    "listing_id": target_proj.project_id,
                    "title": target_proj.project_name,
                    "property_type": target_proj.project_type,
                    "city": target_proj.city,
                    "price": str(prj_price) if prj_price else None,
                    "thumbnail_image": img,
                    "is_project": True,
                }

            is_due = bool(
                e.follow_up_date
                and e.follow_up_date.date() <= today
                and e.status != "closed"
            )

            results.append({
                "id": e.id,
                "name": e.name,
                "mobile": e.mobile,
                "email": e.email,
                "message": e.message,
                "enquiry_type": e.enquiry_type,
                "status": e.status,
                "buyer_status_label": STATUS_LABELS.get(e.status, e.status.title()),
                "property": prop_data,
                "follow_up_date": e.follow_up_date.isoformat() if e.follow_up_date else None,
                "follow_up_time_formatted": e.follow_up_date.strftime("%d %b, %I:%M %p") if e.follow_up_date else None,
                "is_follow_up_due": is_due,
                "notes": e.notes,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "relative_time": format_relative_time(e.created_at),
            })

        resp = {
            "tab_counts": tab_counts,
            "filter": filter_mode,
            "total_items": len(results),
            "enquiries": results,
            "callbacks": [],
        }
        if paginator_meta:
            resp["pagination"] = paginator_meta
        return Response(resp, status=status.HTTP_200_OK)


class AgentEnquiryDetailView(APIView):
    """
    PATCH /api/agent-portal/my-enquiries/<int:pk>/
    Allows the assigned agent or admin to update an enquiry's status, notes, or follow-up schedule.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        user = request.user
        if not _is_citynest_field_agent_or_admin(user):
            return Response(
                {"detail": "Access restricted to CityNest Field Agents and Platform Admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        enquiry = Enquiry.objects.filter(pk=pk).first()
        if not enquiry:
            return Response({"detail": "Enquiry not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = getattr(user, "is_admin", False) or getattr(user, "role", "") == "ADMIN"
        if not is_admin and enquiry.assigned_agent_id != user.id:
            return Response({"detail": "This enquiry is not assigned to you."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        update_fields = ["updated_at"]

        if "status" in data:
            valid_statuses = ("new", "read", "contacted", "closed")
            new_status = str(data["status"]).lower().strip()
            if new_status not in valid_statuses:
                return Response(
                    {"detail": f"Invalid status '{new_status}'. Choose from {valid_statuses}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            enquiry.status = new_status
            update_fields.append("status")

        if "notes" in data:
            enquiry.notes = str(data["notes"]).strip()
            update_fields.append("notes")

        if "follow_up_date" in data or "followUpDate" in data:
            val = data.get("follow_up_date") or data.get("followUpDate")
            if not val or str(val).strip() in ("", "null", "None"):
                enquiry.follow_up_date = None
            else:
                dt = parse_datetime(str(val).strip())
                if dt:
                    enquiry.follow_up_date = dt
                else:
                    d = parse_date(str(val).strip())
                    if d:
                        enquiry.follow_up_date = timezone.make_aware(
                            timezone.datetime.combine(d, timezone.datetime.min.time().replace(hour=10))
                        )
                    else:
                        return Response({"detail": "Invalid follow_up_date format. Expected ISO-8601 or YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
            update_fields.append("follow_up_date")

        enquiry.save(update_fields=update_fields)

        return Response({
            "success": True,
            "message": "Enquiry updated successfully.",
            "enquiry": {
                "id": enquiry.id,
                "status": enquiry.status,
                "notes": enquiry.notes,
                "follow_up_date": enquiry.follow_up_date.isoformat() if enquiry.follow_up_date else None,
            }
        }, status=status.HTTP_200_OK)


class AgentClaimCallbackView(APIView):
    """
    POST /api/agent-portal/callbacks/<int:pk>/claim/
    Allows an authenticated CityNest Agent to claim an unclaimed callback request with atomic concurrency locking.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user
        if not _is_citynest_field_agent_or_admin(user):
            return Response(
                {"detail": "Access restricted to CityNest Field Agents and Platform Admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            callback = InstantCallback.objects.select_for_update().filter(pk=pk).first()
            if not callback:
                return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)

            if callback.assigned_agent and callback.assigned_agent != user:
                return Response(
                    {"detail": f"This callback has already been claimed by Agent {callback.assigned_agent.name}."},
                    status=status.HTTP_409_CONFLICT,
                )

            callback.assigned_agent = user
            if request.data.get("mark_called"):
                callback.status = "called"
            callback.save(update_fields=["assigned_agent", "status", "updated_at"])

            return Response({
                "message": "Callback successfully claimed.",
                "callback_id": callback.id,
                "assigned_agent": user.name,
                "status": callback.status,
            }, status=status.HTTP_200_OK)
