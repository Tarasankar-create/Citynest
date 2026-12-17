import logging
from decimal import Decimal
from django.db.models import Sum, Q, Count
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from Listings.models import PropertyListing
from Enquiry.models import Enquiry, InstantCallback
from AgentCommission.models import CommissionDeal
from AgentPortal.serializers import format_inr, format_relative_time
from .properties import _is_citynest_field_agent_or_admin

logger = logging.getLogger(__name__)


class AgentDashboardView(APIView):
    """
    GET /api/agent-portal/dashboard/
    Comprehensive operational dashboard for CityNest Field Agents.
    Returns:
      1. KPIs: Inspections, Leads/Inquiries, Callbacks, and Earnings.
      2. Today's Schedule: Today's physical inspections & due follow-up calls.
      3. Recent Activity Stream: Latest assigned leads, completed inspections, and credited deals.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if not _is_citynest_field_agent_or_admin(user):
            return Response(
                {"detail": "Access restricted to CityNest Field Agents and Platform Admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        now = timezone.now()
        today = timezone.localdate()

        # -------------------------------------------------------------
        # 1. PROPERTY INSPECTIONS (Verified Tag)
        # -------------------------------------------------------------
        inspections_qs = PropertyListing.objects.filter(assigned_agent=user)
        inspections_total = inspections_qs.count()
        inspections_pending = inspections_qs.filter(verification_status="pending").count()
        inspections_in_progress = inspections_qs.filter(verification_status="in_progress").count()
        inspections_verified = inspections_qs.filter(verification_status="verified").count()

        # -------------------------------------------------------------
        # 2. BUYER LEADS & INQUIRIES
        # -------------------------------------------------------------
        leads_qs = Enquiry.objects.filter(assigned_agent=user)
        leads_total = leads_qs.count()
        leads_new = leads_qs.filter(status="new").count()
        leads_read = leads_qs.filter(status="read").count()
        leads_contacted = leads_qs.filter(status="contacted").count()
        leads_closed = leads_qs.filter(status="closed").count()

        # Follow-ups due today and overdue
        follow_ups_today_cnt = leads_qs.filter(
            follow_up_date__date=today
        ).exclude(status="closed").count()

        follow_ups_overdue_cnt = leads_qs.filter(
            follow_up_date__date__lt=today
        ).exclude(status="closed").count()

        # -------------------------------------------------------------
        # 3. INSTANT CALLBACKS
        # -------------------------------------------------------------
        callbacks_assigned_cnt = InstantCallback.objects.filter(assigned_agent=user).count()
        callbacks_unclaimed_cnt = InstantCallback.objects.filter(
            assigned_agent__isnull=True, status="pending"
        ).count()

        # -------------------------------------------------------------
        # 4. COMMISSION & INCENTIVES
        # -------------------------------------------------------------
        deals_qs = CommissionDeal.objects.filter(agent=user)
        total_deals_count = deals_qs.count()
        total_sales_volume = deals_qs.aggregate(s=Sum("deal_value"))["s"] or Decimal("0.00")

        lifetime_earnings = deals_qs.filter(
            status__in=["approved", "paid"]
        ).aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")

        mtd_earnings = deals_qs.filter(
            status__in=["approved", "paid"],
            deal_date__year=today.year,
            deal_date__month=today.month,
        ).aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")

        paid_earnings = deals_qs.filter(status="paid").aggregate(
            s=Sum("agent_payout")
        )["s"] or Decimal("0.00")

        pending_payout = max(Decimal("0.00"), lifetime_earnings - paid_earnings)

        # -------------------------------------------------------------
        # 5. TODAY'S ACTION SCHEDULE
        # -------------------------------------------------------------
        # Today's Property Inspections
        today_inspections = (
            inspections_qs.filter(slot_booking_datetime__date=today)
            .select_related("assigned_agent")
            .order_by("slot_booking_datetime")
        )
        today_inspections_data = []
        for p in today_inspections:
            media = p.media_files.first()
            img_url = media.image.url if (media and getattr(media, "image", None)) else None
            slot_time = p.slot_booking_datetime.strftime("%I:%M %p") if p.slot_booking_datetime else ""

            today_inspections_data.append({
                "listing_id": p.listing_id,
                "title": p.listing_title,
                "property_type": p.property_type,
                "verification_status": p.verification_status,
                "slot_time": slot_time,
                "slot_datetime": p.slot_booking_datetime.isoformat() if p.slot_booking_datetime else None,
                "full_address": p.full_address,
                "city": p.city,
                "thumbnail_image": img_url,
                "checklist_url": f"/agent-portal/properties/{p.listing_id}/start-checklist/",
            })

        # Today's Follow-up Calls
        today_leads = (
            leads_qs.filter(follow_up_date__date=today)
            .exclude(status="closed")
            .order_by("follow_up_date")
        )
        today_leads_data = []
        for l in today_leads:
            today_leads_data.append({
                "id": l.id,
                "name": l.name,
                "mobile": l.mobile,
                "email": l.email,
                "listing_id": l.listing_id,
                "status": l.status,
                "notes": l.notes,
                "follow_up_time": l.follow_up_date.strftime("%I:%M %p") if l.follow_up_date else "",
            })

        # -------------------------------------------------------------
        # 6. RECENT ACTIVITY FEED
        # -------------------------------------------------------------
        # Latest 5 leads
        recent_leads = leads_qs.order_by("-created_at")[:5]
        recent_leads_data = []
        for l in recent_leads:
            recent_leads_data.append({
                "id": l.id,
                "name": l.name,
                "mobile": l.mobile,
                "listing_id": l.listing_id,
                "status": l.status,
                "created_at": l.created_at.isoformat() if l.created_at else None,
                "relative_time": format_relative_time(l.created_at),
            })

        # Latest 5 verified listings
        recent_inspections = inspections_qs.order_by("-updated_at")[:5]
        recent_inspections_data = []
        for p in recent_inspections:
            recent_inspections_data.append({
                "listing_id": p.listing_id,
                "title": p.listing_title,
                "verification_status": p.verification_status,
                "city": p.city,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
                "relative_time": format_relative_time(p.updated_at),
            })

        # Latest 5 commission deals credited
        recent_deals = deals_qs.order_by("-deal_date", "-created_at")[:5]
        recent_deals_data = []
        for d in recent_deals:
            recent_deals_data.append({
                "deal_id": d.deal_id,
                "property_title": d.property_title,
                "deal_value": str(d.deal_value),
                "formatted_deal_value": format_inr(d.deal_value),
                "agent_payout": str(d.agent_payout),
                "formatted_agent_payout": format_inr(d.agent_payout),
                "status": d.status,
                "deal_date": d.deal_date.isoformat() if d.deal_date else None,
            })

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(user)

        return Response({
            "agent": {
                "user_id": user.user_id,
                "name": user.name,
                "role": user.role,
                "city": getattr(user, "city", "Bhubaneswar"),
            },
            "kpis": {
                "advertisements": {
                    "total": ads_metrics["total_advertisements"],
                    "active": ads_metrics["active_advertisements"],
                    "pending": ads_metrics["pending_advertisements"],
                },
                "total_advertisements": ads_metrics["total_advertisements"],
                "active_advertisements": ads_metrics["active_advertisements"],
                "total_ads": ads_metrics["total_advertisements"],
                "active_ads": ads_metrics["active_advertisements"],
                "total_advertise_posted": ads_metrics["total_advertisements"],
                "totalAdvertisements": ads_metrics["total_advertisements"],
                "totalAds": ads_metrics["total_advertisements"],
                "totalAdvertisePosted": ads_metrics["total_advertisements"],
                "inspections": {
                    "total": inspections_total,
                    "pending": inspections_pending,
                    "in_progress": inspections_in_progress,
                    "verified": inspections_verified,
                },
                "leads": {
                    "total": leads_total,
                    "new": leads_new,
                    "read": leads_read,
                    "contacted": leads_contacted,
                    "closed": leads_closed,
                    "follow_ups_today": follow_ups_today_cnt,
                    "follow_ups_overdue": follow_ups_overdue_cnt,
                },
                "callbacks": {
                    "assigned": callbacks_assigned_cnt,
                    "unclaimed_pool": callbacks_unclaimed_cnt,
                },
                "commission": {
                    "total_deals_closed": total_deals_count,
                    "total_sales_volume": str(total_sales_volume),
                    "formatted_sales_volume": format_inr(total_sales_volume),
                    "lifetime_earnings": str(lifetime_earnings),
                    "formatted_lifetime_earnings": format_inr(lifetime_earnings),
                    "month_to_date_earnings": str(mtd_earnings),
                    "formatted_mtd_earnings": format_inr(mtd_earnings),
                    "paid_earnings": str(paid_earnings),
                    "formatted_paid_earnings": format_inr(paid_earnings),
                    "pending_payout": str(pending_payout),
                    "formatted_pending_payout": format_inr(pending_payout),
                },
            },
            "today_schedule": {
                "date": today.isoformat(),
                "inspections_count": len(today_inspections_data),
                "inspections": today_inspections_data,
                "follow_ups_count": len(today_leads_data),
                "follow_ups": today_leads_data,
            },
            "recent_activity": {
                "latest_leads": recent_leads_data,
                "latest_inspections": recent_inspections_data,
                "latest_deals": recent_deals_data,
            },
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
        }, status=status.HTTP_200_OK)
