import logging
from decimal import Decimal
from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from AgentCommission.models import CommissionDeal, AgentPayout, AgentBankProfile, DealCategory
from Listings.models import PropertyListing
from AgentPortal.serializers import format_inr, format_relative_time
from .properties import _is_citynest_field_agent_or_admin

logger = logging.getLogger(__name__)


def _mask_account(acc):
    if not acc:
        return ""
    clean = str(acc).strip()
    if len(clean) <= 4:
        return clean
    return f"**** **** {clean[-4:]}"


def _mask_pan(pan):
    if not pan:
        return ""
    clean = str(pan).strip().upper()
    if len(clean) >= 10:
        return f"{clean[:5]}****{clean[-1]}"
    return clean


class AgentMyCommissionView(APIView):
    """
    GET /api/agent-portal/my-commission/
    Dedicated financial commission & payout hub for CityNest Field Agents.
    Returns:
      1. Summary Earnings (Lifetime, MTD, Paid, Pending Payout).
      2. Dual-Stream Breakdown (Verified Inspections vs Property Deals).
      3. Bank Profile status for payouts.
      4. Recent Deals Ledger.
      5. Payout Disbursements History.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role_upper = str(getattr(user, "role", "")).upper()
        ALLOWED_ROLES = ("CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT", "ADMIN")

        if not _is_citynest_field_agent_or_admin(user) and role_upper not in ALLOWED_ROLES:
            return Response(
                {"detail": "Access restricted to certified CityNest agents and admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        today = timezone.localdate()
        deals_qs = CommissionDeal.objects.filter(agent=user)
        payouts_qs = AgentPayout.objects.filter(agent=user)

        # -------------------------------------------------------------
        # 1. Financial KPI Summary
        # -------------------------------------------------------------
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
        # 2. Dual Stream Breakdown
        # -------------------------------------------------------------
        # Stream A: Deal Brokerage Splits (Sales, Rentals, Co-Broking)
        deal_splits = deals_qs.exclude(category="Inspection")
        deal_splits_count = deal_splits.count()
        deal_splits_vol = deal_splits.aggregate(s=Sum("deal_value"))["s"] or Decimal("0.00")
        deal_splits_earned = deal_splits.filter(
            status__in=["approved", "paid"]
        ).aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")

        # Stream B: Physical Inspection Incentives
        inspections_deals = deals_qs.filter(category="Inspection")
        inspections_count = inspections_deals.count()
        inspections_earned = inspections_deals.filter(
            status__in=["approved", "paid"]
        ).aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")

        # Also get physical listings verified by this agent
        verified_listings_count = PropertyListing.objects.filter(
            assigned_agent=user, verification_status="verified"
        ).count()

        # -------------------------------------------------------------
        # 3. Bank & Payout Profile
        # -------------------------------------------------------------
        bank_profile = AgentBankProfile.objects.filter(agent=user).first()
        profile_data = {
            "has_profile": bool(bank_profile),
            "beneficiary_name": bank_profile.beneficiary_name if bank_profile else "",
            "bank_name": bank_profile.bank_name if bank_profile else "",
            "bank_account_masked": _mask_account(bank_profile.bank_account_number) if bank_profile else "",
            "bank_ifsc": bank_profile.bank_ifsc if bank_profile else "",
            "upi_id": bank_profile.upi_id if bank_profile else "",
            "pan_number_masked": _mask_pan(bank_profile.pan_number) if bank_profile else "",
            "is_verified": bank_profile.is_verified if bank_profile else False,
            "profile_url": "/api/commission/agent/banking-profile/",
        }

        # -------------------------------------------------------------
        # 4. Deals Ledger (Latest 20)
        # -------------------------------------------------------------
        recent_deals = deals_qs.order_by("-deal_date", "-created_at")[:20]
        deals_list = []
        for d in recent_deals:
            deals_list.append({
                "deal_id": d.deal_id,
                "category": d.category,
                "property_title": d.property_title,
                "city": d.city,
                "client_name": d.client_name,
                "deal_value": str(d.deal_value),
                "formatted_deal_value": format_inr(d.deal_value),
                "commission_rate": float(d.commission_rate),
                "agent_payout": str(d.agent_payout),
                "formatted_agent_payout": format_inr(d.agent_payout),
                "status": d.status,
                "deal_date": d.deal_date.isoformat() if d.deal_date else None,
                "invoice_number": d.invoice_number,
                "invoice_url": f"/api/commission/deals/{d.deal_id}/invoice/",
            })

        # -------------------------------------------------------------
        # 5. Payout Disbursements (Latest 20)
        # -------------------------------------------------------------
        recent_payouts = payouts_qs.order_by("-paid_at", "-created_at")[:20]
        payouts_list = []
        for p in recent_payouts:
            payouts_list.append({
                "payout_id": p.payout_id,
                "amount": str(p.amount),
                "formatted_amount": format_inr(p.amount),
                "gross_amount": str(p.gross_amount) if p.gross_amount else str(p.amount),
                "tds_amount": str(p.tds_amount) if p.tds_amount else "0.00",
                "payment_method": p.payment_method,
                "transaction_reference": p.transaction_reference,
                "status": p.status,
                "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                "relative_time": format_relative_time(p.paid_at),
            })

        return Response({
            "agent": {
                "user_id": user.user_id,
                "name": user.name,
                "role": user.role,
            },
            "summary": {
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
            "streams_breakdown": {
                "deal_brokerage": {
                    "label": "Property Deal Commission",
                    "deals_count": deal_splits_count,
                    "volume": str(deal_splits_vol),
                    "formatted_volume": format_inr(deal_splits_vol),
                    "earnings": str(deal_splits_earned),
                    "formatted_earnings": format_inr(deal_splits_earned),
                },
                "verified_inspections": {
                    "label": "Verified Tag Inspections",
                    "inspections_deals_count": inspections_count,
                    "verified_properties_total": verified_listings_count,
                    "earnings": str(inspections_earned),
                    "formatted_earnings": format_inr(inspections_earned),
                },
            },
            "banking_profile": profile_data,
            "deals": deals_list,
            "payouts": payouts_list,
        }, status=status.HTTP_200_OK)
