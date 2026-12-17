import csv
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.db.models import Avg, Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.core.cache import cache
from rest_framework import status, permissions
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.permissions import IsPlatformAdmin
from AgentCommission.models import CommissionDeal
from Builder.models import BuilderProject, BuilderLead, ProjectUnitConfiguration
from ContentManagement.models import BannerCampaign
from Enquiry.models import Enquiry, ContactRevealCredit, RevealedContact
from Inspection.models import InspectionSlot
from AvailabilityConfig.models import AgentAvailability
from Listings.models import PropertyListing, PropertyRequest
from LoginAccess.models import Admin, AgentProfile, UserRoles
from LoginAccess.views import get_user_verification_banner
from Payments.models import PaymentTransaction, PaymentPurpose, PaymentStatus
from Subscriptions.models import SubscriptionPlan, UserSubscription
from Subscriptions.services import get_or_assign_user_subscription, get_buyer_contact_reveal_policy
from ValueAddedServices.models import ServiceRequest
from WishlistCompare.models import Wishlist
from BuyerPortal.models import RecentlyViewedProperty


def format_inr(num):
    if not num:
        return "₹0"
    val = float(num)
    if val >= 10000000:
        return f"₹{val / 10000000:.2f} Cr"
    if val >= 100000:
        return f"₹{val / 100000:.2f} L"
    if val >= 1000:
        return f"₹{val / 1000:.1f} K"
    return f"₹{val:,.0f}"


def build_city_and_locality_performance(city_filter=None):
    """
    Computes hierarchical City & Locality level performance metrics in a single-pass aggregation.
    Returns: (results_list, max_city_count)
    """
    base_qs = PropertyListing.objects.exclude(city="")
    if city_filter and city_filter.strip().lower() != "all":
        base_qs = base_qs.filter(city__iexact=city_filter.strip())

    city_stats = (
        base_qs.values("city")
        .annotate(
            listings_count=Count("id"),
            total_volume=Sum("property_price"),
            avg_price=Avg("property_price"),
        )
        .order_by("-listings_count")
    )

    locality_stats = (
        base_qs.exclude(locality="")
        .values("city", "locality")
        .annotate(
            listings_count=Count("id"),
            total_volume=Sum("property_price"),
            avg_price=Avg("property_price"),
        )
        .order_by("city", "-listings_count")
    )

    # Pre-map listing_id to (city, locality) for enquiries attribution
    listing_loc_qs = PropertyListing.objects.exclude(city="").values_list("listing_id", "city", "locality")
    listing_loc_map = {}
    for lid, c, loc in listing_loc_qs:
        if lid:
            listing_loc_map[lid] = (c, loc or "Other")

    city_leads_counter = Counter()
    locality_leads_counter = Counter()

    enq_qs = Enquiry.objects.values("listing_id", "city")
    for enq in enq_qs:
        lid = enq.get("listing_id")
        if lid and lid in listing_loc_map:
            c, loc = listing_loc_map[lid]
            city_leads_counter[c] += 1
            locality_leads_counter[(c, loc)] += 1
        elif enq.get("city"):
            city_leads_counter[enq["city"]] += 1

    # Group localities under each city
    city_localities_map = defaultdict(list)
    for row in locality_stats:
        c_name = row["city"] or "Other"
        loc_name = row["locality"] or "Other"
        cnt = row["listings_count"]
        vol = float(row["total_volume"] or 0)
        avg_p = float(row["avg_price"] or 0)
        loc_leads = locality_leads_counter.get((c_name, loc_name), 0)

        city_localities_map[c_name].append({
            "name": loc_name,
            "locality": loc_name,
            "listings_count": cnt,
            "count": cnt,
            "active_leads": loc_leads,
            "total_volume_inr": vol,
            "formatted_volume": format_inr(vol),
            "avg_price_inr": avg_p,
            "formatted_avg_price": format_inr(avg_p),
        })

    max_city_count = max([row["listings_count"] for row in city_stats], default=1) or 1
    results = []

    for row in city_stats:
        c_name = row["city"] or "Other"
        if not c_name or c_name == "Other":
            continue
        cnt = row["listings_count"]
        vol = float(row["total_volume"] or 0)
        avg_p = float(row["avg_price"] or 0)
        c_leads = city_leads_counter.get(c_name, 0)
        localities = city_localities_map.get(c_name, [])

        for loc in localities:
            loc["share_pct"] = round((loc["listings_count"] / cnt) * 100, 1) if cnt else 0.0
            loc["pct"] = loc["share_pct"]

        results.append({
            "name": c_name,
            "city": c_name,
            "count": cnt,
            "listings_count": cnt,
            "pct": round((cnt / max_city_count) * 100) if max_city_count else 0,
            "active_leads": c_leads,
            "total_volume_inr": vol,
            "formatted_volume": format_inr(vol),
            "avg_price_inr": avg_p,
            "formatted_avg_price": format_inr(avg_p),
            "total_localities_count": len(localities),
            "localities_count": len(localities),
            "localities": localities,
        })

    return results, max_city_count


class AdminDashboardOverviewView(APIView):
    """
    GET /api/analytics/admin/dashboard/
    Executive dashboard KPIs, charts, and distribution metrics.
    Strictly snake_case response payload.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        today = timezone.localdate()
        year = int(request.query_params.get("year", today.year))

        # 1. Top KPI Cards & Counts
        total_listings = PropertyListing.objects.count()
        active_listings = PropertyListing.objects.filter(is_active=True).count()
        residential_count = PropertyListing.objects.filter(
            is_active=True,
            property_type__in=["Flat", "House", "Villa", "Residential", "Apartment"]
        ).count()
        commercial_count = max(0, active_listings - residential_count)

        new_enquiries = Enquiry.objects.filter(status__iexact="new").count()
        total_enquiries = Enquiry.objects.count()
        converted_leads = CommissionDeal.objects.filter(status__in=["approved", "paid"]).count()
        pipeline_leads = Enquiry.objects.filter(
            status__in=["ASSIGNED", "IN_PROGRESS", "FOLLOW_UP", "NEW", "assigned", "in_progress", "follow_up", "new"]
        ).count()

        unique_users_count = Admin.objects.filter(is_active=True).count()
        daily_active_users = Admin.objects.filter(last_login__date=today).count()
        daily_visitors_count = daily_active_users if daily_active_users > 0 else unique_users_count

        # Revenue Breakdown - Real ledger figures
        sub_revenue = PaymentTransaction.objects.filter(
            purpose=PaymentPurpose.SUBSCRIPTION,
            status=PaymentStatus.SUCCESS,
        ).aggregate(total=Sum("amount"))["total"] or UserSubscription.objects.filter(
            status__iexact="ACTIVE"
        ).aggregate(total=Sum("plan__price"))["total"] or Decimal("0.00")

        comm_revenue = CommissionDeal.objects.filter(
            status__in=["approved", "paid"]
        ).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")

        vas_revenue = PaymentTransaction.objects.filter(
            purpose__in=[PaymentPurpose.RENT_AGREEMENT, PaymentPurpose.SERVICE_BOOKING, PaymentPurpose.OTHER],
            status=PaymentStatus.SUCCESS,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        ads_revenue = PaymentTransaction.objects.filter(
            purpose=PaymentPurpose.BANNER_AD,
            status=PaymentStatus.SUCCESS,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        boost_revenue = PaymentTransaction.objects.filter(
            purpose=PaymentPurpose.PROPERTY_BOOST,
            status=PaymentStatus.SUCCESS,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        total_rev = float(sub_revenue + comm_revenue + vas_revenue + ads_revenue + boost_revenue)
        premium_listings_rev = float(boost_revenue)

        # Calculate Month-over-Month Revenue Growth
        first_of_this_month = today.replace(day=1)
        last_month_end = first_of_this_month - timedelta(days=1)
        first_of_last_month = last_month_end.replace(day=1)

        cur_tx = PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS, created_at__date__gte=first_of_this_month).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        cur_comm = CommissionDeal.objects.filter(status__in=["approved", "paid"], deal_date__gte=first_of_this_month).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")
        cur_rev = float(cur_tx + cur_comm)

        prev_tx = PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS, created_at__date__gte=first_of_last_month, created_at__date__lte=last_month_end).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        prev_comm = CommissionDeal.objects.filter(status__in=["approved", "paid"], deal_date__gte=first_of_last_month, deal_date__lte=last_month_end).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")
        prev_rev = float(prev_tx + prev_comm)

        if prev_rev > 0:
            growth_pct = round(((cur_rev - prev_rev) / prev_rev) * 100, 1)
            growth_str = f"{'+' if growth_pct >= 0 else ''}{growth_pct}%"
        elif cur_rev > 0:
            growth_str = "+100.0%"
        else:
            growth_str = "+0.0%"

        active_agents = Admin.objects.filter(role=UserRoles.CITY_NEST_AGENT, is_active=True).count()
        conv_rate = min(100.0, round((converted_leads / total_enquiries * 100), 1)) if total_enquiries > 0 else 0.0
        avg_price_val = PropertyListing.objects.filter(is_active=True).aggregate(avg=Avg("property_price"))["avg"] or PropertyListing.objects.aggregate(avg=Avg("property_price"))["avg"] or Decimal("0.00")

        # 2. Property Distribution Donut Chart
        dist_raw = PropertyListing.objects.values("property_type").annotate(count=Count("id"))
        dist_dict = {row["property_type"] or "Residential": row["count"] for row in dist_raw}

        total_dist = sum(dist_dict.values())
        if total_dist == 0:
            property_distribution_list = []
        else:
            res_count = sum(v for k, v in dist_dict.items() if k in ["Flat", "House", "Villa", "Residential", "Apartment"])
            com_count = sum(v for k, v in dist_dict.items() if k in ["Commercial", "Office", "Shop"])
            pg_count = sum(v for k, v in dist_dict.items() if k in ["PG / Hostel", "PG", "Hostel"])
            land_count = max(0, total_dist - res_count - com_count - pg_count)

            res_pct = round((res_count / total_dist) * 100)
            com_pct = round((com_count / total_dist) * 100)
            pg_pct = round((pg_count / total_dist) * 100)
            land_pct = max(0, 100 - res_pct - com_pct - pg_pct)

            property_distribution_list = [
                {"label": "Residential", "value": f"{res_pct}%", "percentage": res_pct, "count": res_count, "color": "#0f766e"},
                {"label": "Commercial", "value": f"{com_pct}%", "percentage": com_pct, "count": com_count, "color": "#c2660d"},
                {"label": "PG / Hostel", "value": f"{pg_pct}%", "percentage": pg_pct, "count": pg_count, "color": "#94a3b8"},
                {"label": "Land / Plot", "value": f"{land_pct}%", "percentage": land_pct, "count": land_count, "color": "#cbd5e1"},
            ]

        # 3. Monthly Enquiry vs Sale Chart (12 Months)
        month_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        enquiry_counts = []
        sale_counts = []
        for m in range(1, 13):
            eq_cnt = Enquiry.objects.filter(created_at__year=year, created_at__month=m).count()
            sl_cnt = CommissionDeal.objects.filter(deal_date__year=year, deal_date__month=m).count()
            enquiry_counts.append(eq_cnt)
            sale_counts.append(sl_cnt)

        # 4. City & Locality Performance - Single-pass dictionary lookup (No N+1)
        city_performance_list, _ = build_city_and_locality_performance()

        # 5. Recent Transactions Ledger
        recent_deals = CommissionDeal.objects.select_related("agent").order_by("-deal_date")[:5]
        transactions = []
        for d in recent_deals:
            amt = float(d.platform_revenue)
            deal_date_str = d.deal_date.strftime("%b %d, %Y") if hasattr(d.deal_date, "strftime") else (str(d.deal_date) if d.deal_date else today.strftime("%b %d, %Y"))
            transactions.append({
                "deal_code": d.deal_id,
                "property": d.property_title or "Property Deal",
                "tag": "Commission Deal",
                "type": "Commission",
                "price": format_inr(d.deal_value),
                "orders": "1",
                "total": "1",
                "amount": format_inr(amt),
                "numeric_amount": amt,
                "formatted_amount": format_inr(amt),
                "date": deal_date_str,
                "status": d.status.title(),
            })

        if len(transactions) < 5:
            recent_payments = PaymentTransaction.objects.select_related("user").filter(status=PaymentStatus.SUCCESS).order_by("-created_at")[:5 - len(transactions)]
            for pt in recent_payments:
                p_amt = float(pt.amount)
                transactions.append({
                    "deal_code": pt.transaction_id,
                    "property": pt.description or pt.get_purpose_display(),
                    "tag": pt.get_purpose_display(),
                    "type": "Payment",
                    "price": format_inr(p_amt),
                    "orders": "1",
                    "total": "1",
                    "amount": format_inr(p_amt),
                    "numeric_amount": p_amt,
                    "formatted_amount": format_inr(p_amt),
                    "date": pt.created_at.strftime("%b %d, %Y"),
                    "status": "Paid",
                })

        # 6. Monthly Visitors (last 6 months)
        visitor_labels = []
        for i in range(5, -1, -1):
            m_date = today - timedelta(days=i * 30)
            visitor_labels.append(m_date.strftime("%b"))

        # Real 7-day sparklines
        spark_listings = []
        spark_visitors = []
        spark_enquiries = []
        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            d_start = timezone.make_aware(datetime.combine(d, time.min))
            d_end = timezone.make_aware(datetime.combine(d, time.max))

            l_c = PropertyListing.objects.filter(created_at__lte=d_end, is_active=True).count()
            v_c = Admin.objects.filter(last_login__date=d).count() or (1 if d == today else 0)
            e_c = Enquiry.objects.filter(created_at__range=(d_start, d_end)).count()

            spark_listings.append(l_c)
            spark_visitors.append(v_c)
            spark_enquiries.append(e_c)

        kpi_cards = [
            {
                "label": "Active Listings",
                "value": f"{active_listings:,}",
                "raw_value": active_listings,
                "trend": "+0.0%",
                "trend_up": True,
                "detail": f"{residential_count:,} Residential",
                "sub_detail": f"{commercial_count:,} Commercial",
                "spark": spark_listings,
            },
            {
                "label": "Daily Visitors",
                "value": f"{daily_visitors_count:,}",
                "raw_value": daily_visitors_count,
                "trend": "+0.0%",
                "trend_up": True,
                "detail": f"{daily_active_users} active today",
                "sub_detail": f"{unique_users_count:,} registered users",
                "spark": spark_visitors,
            },
            {
                "label": "New Enquiries",
                "value": f"{new_enquiries:,}",
                "raw_value": new_enquiries,
                "trend": "+0.0%",
                "trend_up": True,
                "detail": f"{converted_leads} converted leads",
                "sub_detail": f"{pipeline_leads} in pipeline",
                "spark": spark_enquiries,
            },
        ]

        quick_kpis = {
            "avg_property_price": format_inr(avg_price_val),
            "conversion_rate": f"{conv_rate}%",
            "active_agents": active_agents,
            "user_satisfaction": "5.0 ★" if conv_rate > 50 else ("4.5 ★" if conv_rate > 0 else "N/A"),
        }

        revenue_breakdown = {
            "subscriptions": float(sub_revenue),
            "featured_ads": float(ads_revenue),
            "premium_listings": float(premium_listings_rev),
            "vas_services": float(vas_revenue),
            "other_services": float(vas_revenue),
            "commissions": float(comm_revenue),
            "items": [
                {"label": "Subscriptions", "value": format_inr(sub_revenue), "color": "#c2660d"},
                {"label": "Commissions", "value": format_inr(comm_revenue), "color": "#0f766e"},
                {"label": "Featured Ads", "value": format_inr(ads_revenue), "color": "#64748b"},
                {"label": "VAS & Other", "value": format_inr(vas_revenue + boost_revenue), "color": "#94a3b8"},
            ],
        }

        live_ads_count = BannerCampaign.objects.filter(
            is_active=True,
            queue_status="ACTIVE",
            end_date__gte=today,
        ).count()
        total_banners_count = BannerCampaign.objects.count()
        active_banners_count = BannerCampaign.objects.filter(is_active=True).count()

        return Response({
            "active_listings": active_listings,
            "total_listings": total_listings,
            "total_advertisements": total_banners_count,
            "active_advertisements": live_ads_count,
            "total_ads": total_banners_count,
            "active_ads": live_ads_count,
            "total_advertise_posted": total_banners_count,
            "totalAdvertisements": total_banners_count,
            "totalAds": total_banners_count,
            "totalAdvertisePosted": total_banners_count,
            "new_enquiries": new_enquiries,
            "total_enquiries": total_enquiries,
            "daily_visitors": daily_visitors_count,
            "total_monthly_revenue": total_rev,
            "formatted_monthly_revenue": format_inr(total_rev),
            "revenue_growth": growth_str,
            "revenue_breakdown": revenue_breakdown,
            "active_agents": active_agents,
            "conversion_rate_percentage": conv_rate,
            "live_ads": live_ads_count,
            "liveAds": live_ads_count,
            "live_banners": live_ads_count,
            "liveBanners": live_ads_count,
            "live_banners_count": live_ads_count,
            "liveBannersCount": live_ads_count,
            "active_banners": active_banners_count,
            "activeBanners": active_banners_count,
            "active_banners_count": active_banners_count,
            "activeBannersCount": active_banners_count,
            "total_banners": total_banners_count,
            "totalBanners": total_banners_count,
            "property_distribution": dist_dict,
            "property_distribution_list": property_distribution_list,
            "recent_transactions": transactions,
            "kpi_cards": kpi_cards,
            "enquiry_vs_sale": {
                "year": year,
                "available_years": [year, year - 1],
                "months": month_labels,
                "enquiries": enquiry_counts,
                "sales": sale_counts,
            },
            "city_performance": city_performance_list,
            "monthly_visitors": {
                "labels": visitor_labels,
                "spark": spark_visitors[-6:] if len(spark_visitors) >= 6 else [0, 0, 0, 0, 0, daily_visitors_count],
                "points": spark_visitors[-6:] if len(spark_visitors) >= 6 else [0, 0, 0, 0, 0, daily_visitors_count],
            },
            "quick_kpis": quick_kpis,
        })


class AdminRevenuePageView(APIView):
    """
    GET /api/analytics/admin/revenue/?view=monthly
    Comprehensive revenue and subscriber metrics. Strictly snake_case response payload.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        view_type = request.query_params.get("view", "monthly").lower()
        today = timezone.localdate()

        # 1. Subscription Plans & Distribution
        db_plans = SubscriptionPlan.objects.filter(is_active=True).order_by("price")
        plan_items = []
        now_ts = timezone.now()

        total_mrr_calc = Decimal("0.00")
        total_paid_subs = 0
        total_all_subs = 0

        for p in db_plans:
            sub_count = UserSubscription.objects.filter(
                plan=p,
                status__in=["ACTIVE", "TRIAL", "active", "trial"],
            ).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gt=now_ts)
            ).count()
            price_val = float(p.price)
            cycle_norm = str(p.billing_cycle or "").upper()
            if cycle_norm == "MONTHLY":
                mrr_val = float(p.price * sub_count)
            elif cycle_norm == "QUARTERLY":
                mrr_val = float((p.price / 3) * sub_count)
            elif cycle_norm in ("HALF_YEARLY", "HALF YEARLY"):
                mrr_val = float((p.price / 6) * sub_count)
            elif cycle_norm in ("YEARLY", "ANNUAL"):
                mrr_val = float((p.price / 12) * sub_count)
            else:
                mrr_val = 0.0

            total_all_subs += sub_count
            if price_val > 0:
                total_paid_subs += sub_count
                total_mrr_calc += Decimal(str(mrr_val))

            plan_items.append({
                "name": p.name,
                "value": sub_count,
                "price": price_val,
                "mrr": round(mrr_val, 2),
                "formatted_mrr": format_inr(mrr_val),
                "percentage": 0,
                "share": 0,
            })

        for item in plan_items:
            item["percentage"] = round((item["value"] / total_all_subs * 100)) if total_all_subs else 0
            item["share"] = round((item["mrr"] / float(total_mrr_calc) * 100), 1) if total_mrr_calc else 0

        mrr_float = float(total_mrr_calc)
        arpu_val = (mrr_float / total_paid_subs) if total_paid_subs > 0 else 0
        arr_val = mrr_float * 12
        conv_rate = (total_paid_subs / total_all_subs * 100) if total_all_subs > 0 else 0

        # Retention rate from subscriptions
        total_ever_subs = UserSubscription.objects.count()
        active_subs_count = UserSubscription.objects.filter(status__in=["ACTIVE", "active"]).count()
        retention_pct = round((active_subs_count / total_ever_subs * 100), 1) if total_ever_subs > 0 else 100.0

        # Month-over-month revenue growth calculation
        first_of_this_month = today.replace(day=1)
        last_month_end = first_of_this_month - timedelta(days=1)
        first_of_last_month = last_month_end.replace(day=1)

        cur_tx = PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS, created_at__date__gte=first_of_this_month).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        prev_tx = PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS, created_at__date__gte=first_of_last_month, created_at__date__lte=last_month_end).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        cur_m_float = float(cur_tx)
        prev_m_float = float(prev_tx)

        if prev_m_float > 0:
            m_growth_pct = round(((cur_m_float - prev_m_float) / prev_m_float) * 100, 1)
            m_growth_str = f"{'+' if m_growth_pct >= 0 else ''}{m_growth_pct}%"
        elif cur_m_float > 0:
            m_growth_str = "+100%"
        else:
            m_growth_str = "+0%"

        kpi_metrics = {
            "monthly_revenue": mrr_float,
            "formatted_monthly_revenue": f"₹{int(mrr_float):,}",
            "monthly_revenue_growth": m_growth_str,
            "total_subscribers": total_all_subs,
            "new_subscribers": f"+{total_all_subs} total",
            "paid_subscribers": total_paid_subs,
            "conversion_rate": round(conv_rate, 1),
            "arpu": round(arpu_val, 2),
            "formatted_arpu": f"₹{int(arpu_val):,}",
            "arpu_growth": "+0%",
            "annual_revenue": round(arr_val, 2),
            "formatted_annual_revenue": format_inr(arr_val),
            "retention_rate": f"{retention_pct}%",
            "retention_growth": "+0%",
        }

        # 2. Revenue & Subscribers Trend (6 Months)
        revenue_trend = []
        for i in range(5, -1, -1):
            m_date = today - timedelta(days=i * 30)
            m_label = m_date.strftime("%b")

            m_subs = UserSubscription.objects.filter(started_at__year=m_date.year, started_at__month=m_date.month)
            m_rev_subs = m_subs.aggregate(total=Sum("plan__price"))["total"] or Decimal("0.00")
            m_rev_txns = PaymentTransaction.objects.filter(
                status=PaymentStatus.SUCCESS,
                created_at__year=m_date.year,
                created_at__month=m_date.month,
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
            m_rev_comm = CommissionDeal.objects.filter(
                status__in=["approved", "paid"],
                deal_date__year=m_date.year,
                deal_date__month=m_date.month,
            ).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")

            m_total_rev = float(max(m_rev_subs, m_rev_txns) + m_rev_comm)
            subs_val = m_subs.count()
            paid_val = m_subs.filter(plan__price__gt=0).count()

            revenue_trend.append({
                "month": m_label,
                "revenue": m_total_rev,
                "formatted_revenue": format_inr(m_total_rev),
                "subscribers": subs_val,
                "paid": paid_val,
            })

        # 3. Revenue by City - Comprehensive mapping from Listings, Deals, and Transactions
        listing_city_map = dict(PropertyListing.objects.exclude(city="").values_list("listing_id", "city"))
        city_rev_dict = Counter()
        for deal in CommissionDeal.objects.filter(status__in=["approved", "paid"]):
            c_name = listing_city_map.get(deal.listing_id) or "Bhubaneswar"
            city_rev_dict[c_name] += float(deal.platform_revenue)

        # Include location-attributed payment transactions
        for tx in PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS):
            if tx.reference_id and tx.reference_id in listing_city_map:
                city_rev_dict[listing_city_map[tx.reference_id]] += float(tx.amount)

        # Subscribers in each city
        city_subs_counter = Counter()
        for row in PropertyListing.objects.exclude(city="").values("city", "user").distinct():
            if UserSubscription.objects.filter(user__user_id=row["user"], status__in=["ACTIVE", "active"]).exists():
                city_subs_counter[row["city"]] += 1

        total_city_rev = sum(city_rev_dict.values()) or 1.0
        city_revenue = [
            {
                "city": city_name,
                "revenue": rev,
                "subscribers": city_subs_counter.get(city_name, 0),
                "percentage": round((rev / total_city_rev) * 100, 1),
            }
            for city_name, rev in city_rev_dict.most_common(5)
        ]

        # 4. Revenue by Role
        agent_deals_rev = float(CommissionDeal.objects.filter(status__in=["approved", "paid"]).aggregate(total=Sum("platform_revenue"))["total"] or 0)
        agent_txns = float(PaymentTransaction.objects.filter(user__role=UserRoles.CITY_NEST_AGENT, status=PaymentStatus.SUCCESS).aggregate(total=Sum("amount"))["total"] or 0)
        agent_rev = agent_deals_rev + agent_txns

        builder_rev = float(PaymentTransaction.objects.filter(user__role=UserRoles.BUILDER, status=PaymentStatus.SUCCESS).aggregate(total=Sum("amount"))["total"] or 0)
        owner_rev = float(PaymentTransaction.objects.filter(user__role=UserRoles.OWNER, status=PaymentStatus.SUCCESS).aggregate(total=Sum("amount"))["total"] or 0)
        broker_rev = float(PaymentTransaction.objects.filter(user__role__in=[UserRoles.BUILDER_AGENT, "AGENT"], status=PaymentStatus.SUCCESS).aggregate(total=Sum("amount"))["total"] or 0)
        buyer_rev = float(PaymentTransaction.objects.filter(user__role=UserRoles.BUYER, status=PaymentStatus.SUCCESS).aggregate(total=Sum("amount"))["total"] or 0)

        role_total = agent_rev + builder_rev + owner_rev + broker_rev + buyer_rev or 1.0

        revenue_by_role = [
            {
                "role": "Agents",
                "revenue": agent_rev,
                "formatted_revenue": format_inr(agent_rev),
                "subscribers": Admin.objects.filter(role=UserRoles.CITY_NEST_AGENT, is_active=True).count(),
                "share": round((agent_rev / role_total) * 100),
            },
            {
                "role": "Builders",
                "revenue": builder_rev,
                "formatted_revenue": format_inr(builder_rev),
                "subscribers": Admin.objects.filter(role=UserRoles.BUILDER, is_active=True).count(),
                "share": round((builder_rev / role_total) * 100),
            },
            {
                "role": "Owners",
                "revenue": owner_rev,
                "formatted_revenue": format_inr(owner_rev),
                "subscribers": Admin.objects.filter(role=UserRoles.OWNER, is_active=True).count(),
                "share": round((owner_rev / role_total) * 100),
            },
            {
                "role": "Commercial Brokers",
                "revenue": broker_rev,
                "formatted_revenue": format_inr(broker_rev),
                "subscribers": Admin.objects.filter(role__in=[UserRoles.BUILDER_AGENT, "AGENT"], is_active=True).count(),
                "share": round((broker_rev / role_total) * 100),
            },
        ]

        # 5. Payment Methods - Real aggregation
        pm_rows = PaymentTransaction.objects.filter(
            status=PaymentStatus.SUCCESS
        ).values("payment_method").annotate(
            total_amt=Sum("amount"),
            tx_count=Count("id")
        )
        total_pm_amt = sum(float(r["total_amt"] or 0) for r in pm_rows) or 1.0
        payment_methods = [
            {
                "method": r["payment_method"],
                "amount": float(r["total_amt"] or 0),
                "formatted_amount": format_inr(r["total_amt"] or 0),
                "percentage": round((float(r["total_amt"] or 0) / total_pm_amt) * 100, 1),
                "transactions": r["tx_count"],
            }
            for r in pm_rows
        ]

        # 6. Upcoming Renewals
        upcoming_subs = UserSubscription.objects.filter(
            status__in=["ACTIVE", "active"],
            expires_at__gte=timezone.now(),
            expires_at__lte=timezone.now() + timedelta(days=30),
        ).select_related("user", "plan").order_by("expires_at")

        upcoming_renewals = []
        for s in upcoming_subs:
            days_left = max(0, (s.expires_at.date() - today).days)
            u_name = getattr(s.user, "name", str(s.user)) or "Subscriber"
            p_name = s.plan.name if s.plan else "Standard"
            p_price = float(s.plan.price) if s.plan else 0.0
            upcoming_renewals.append({
                "plan": p_name,
                "user": u_name,
                "amount": p_price,
                "due_date": s.expires_at.strftime("%Y-%m-%d"),
                "days_left": days_left,
            })

        next_7_days_val = sum(r["amount"] for r in upcoming_renewals if r["days_left"] <= 7)

        # 7. MRR Trend
        mrr_trend = [
            {"month": r["month"], "revenue": r["revenue"], "formatted_revenue": r["formatted_revenue"]}
            for r in revenue_trend
        ]

        return Response({
            "view": view_type,
            "kpi_metrics": kpi_metrics,
            "subscription_plans": plan_items,
            "revenue_and_subscribers_trend": revenue_trend,
            "revenue_by_city": city_revenue,
            "revenue_by_role": revenue_by_role,
            "payment_methods": payment_methods,
            "mrr_trend": mrr_trend,
            "upcoming_renewals": upcoming_renewals,
            "next_7_days_renewal_value": next_7_days_val,
            "formatted_next_7_days_value": format_inr(next_7_days_val),
        })


class AdminRevenueChartView(APIView):
    """
    GET /api/analytics/admin/revenue-charts/?months=6
    Monthly revenue trend breakdown for charts. Admin only. Strictly snake_case response payload.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        months_back = int(request.query_params.get("months", 6))
        today = timezone.localdate()
        chart_data = []

        for i in range(months_back - 1, -1, -1):
            m_date = today - timedelta(days=i * 30)
            month_str = m_date.strftime("%b %Y")

            comm = CommissionDeal.objects.filter(
                status__in=["approved", "paid"],
                deal_date__year=m_date.year,
                deal_date__month=m_date.month,
            ).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")

            sub = PaymentTransaction.objects.filter(
                purpose=PaymentPurpose.SUBSCRIPTION,
                status=PaymentStatus.SUCCESS,
                created_at__year=m_date.year,
                created_at__month=m_date.month,
            ).aggregate(total=Sum("amount"))["total"] or UserSubscription.objects.filter(
                started_at__year=m_date.year,
                started_at__month=m_date.month,
            ).aggregate(total=Sum("plan__price"))["total"] or Decimal("0.00")

            vas = PaymentTransaction.objects.filter(
                purpose__in=[PaymentPurpose.RENT_AGREEMENT, PaymentPurpose.SERVICE_BOOKING, PaymentPurpose.OTHER],
                status=PaymentStatus.SUCCESS,
                created_at__year=m_date.year,
                created_at__month=m_date.month,
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

            ads = PaymentTransaction.objects.filter(
                purpose=PaymentPurpose.BANNER_AD,
                status=PaymentStatus.SUCCESS,
                created_at__year=m_date.year,
                created_at__month=m_date.month,
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

            total_m = float(comm + sub + vas + ads)

            chart_data.append({
                "month": month_str,
                "subscriptions": float(sub),
                "featured_ads": float(ads),
                "vas_services": float(vas),
                "commissions": float(comm),
                "total": total_m,
            })

        return Response(chart_data)


class AdminCityPerformanceView(APIView):
    """
    GET /api/analytics/admin/city-performance/?city=Bhubaneswar&view=all|localities
    City and locality level performance metrics and rankings. Admin only. Strictly snake_case response payload.
    Supports:
      - ?city=Bhubaneswar (filter by specific city)
      - ?view=localities (returns flattened locality list for the specified city)
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        city_param = request.query_params.get("city")
        view_mode = request.query_params.get("view", "").lower().strip()

        results, _ = build_city_and_locality_performance(city_filter=city_param)

        if view_mode == "localities" and results:
            if len(results) == 1:
                return Response(results[0].get("localities", []))
            all_locs = []
            for c in results:
                for loc in c.get("localities", []):
                    item = dict(loc)
                    item["city"] = c["city"]
                    all_locs.append(item)
            return Response(all_locs)

        return Response(results)


class AdminDataExportView(APIView):
    """
    GET /api/analytics/admin/export/<report_type>/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
    Live CSV streaming download for: 'listings', 'users', 'deals', 'leads', 'revenue',
    'availability', 'banners', 'property-requests', 'subscriptions', 'service-providers'.
    Supports optional date filtering and writes UTF-8 BOM (\ufeff). Admin only.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request, report_type):
        norm_type = report_type.lower().replace("-", "_")

        # Optional date filtering
        start_date_str = request.query_params.get("start_date")
        end_date_str = request.query_params.get("end_date")
        start_date = None
        end_date = None
        if start_date_str:
            try:
                start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass
        if end_date_str:
            try:
                end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="citynest_{norm_type}_report_{timezone.localdate()}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)

        if norm_type == "listings":
            writer.writerow(["Listing ID", "Title", "Type", "City", "Locality", "Price (INR)", "Status", "Created At"])
            qs = PropertyListing.objects.all()
            if start_date:
                qs = qs.filter(created_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(created_at__date__lte=end_date)
            for item in qs.iterator():
                writer.writerow([
                    item.listing_id,
                    item.listing_title,
                    item.listing_type,
                    item.city,
                    item.locality,
                    item.property_price,
                    item.verification_status,
                    item.created_at.strftime("%Y-%m-%d %H:%M") if item.created_at else "—",
                ])

        elif norm_type in ["leads", "enquiries"]:
            writer.writerow(["Lead ID", "Listing ID", "Applicant", "Mobile", "Email", "Status", "City", "Created At"])
            qs = Enquiry.objects.all()
            if start_date:
                qs = qs.filter(created_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(created_at__date__lte=end_date)
            for lead in qs.iterator():
                writer.writerow([
                    lead.id,
                    lead.listing_id or "General",
                    lead.name,
                    lead.mobile,
                    lead.email or "—",
                    lead.status,
                    lead.city or "—",
                    lead.created_at.strftime("%Y-%m-%d") if lead.created_at else "—",
                ])

        elif norm_type == "users":
            writer.writerow(["User ID", "Name", "Mobile", "Email", "Role", "Is Active", "Registered At"])
            qs = Admin.objects.all()
            if start_date:
                qs = qs.filter(registered_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(registered_at__date__lte=end_date)
            for user in qs.iterator():
                writer.writerow([
                    user.user_id,
                    user.name,
                    user.mobile_number,
                    user.email,
                    user.role,
                    user.is_active,
                    user.registered_at.strftime("%Y-%m-%d") if user.registered_at else "—",
                ])

        elif norm_type == "deals":
            writer.writerow(["Deal ID", "Agent", "Property", "Deal Value", "Agent Payout", "Platform Revenue", "Status", "Date"])
            qs = CommissionDeal.objects.select_related("agent").all()
            if start_date:
                qs = qs.filter(deal_date__gte=start_date)
            if end_date:
                qs = qs.filter(deal_date__lte=end_date)
            for deal in qs.iterator():
                deal_date_str = deal.deal_date.strftime("%Y-%m-%d") if hasattr(deal.deal_date, "strftime") else (str(deal.deal_date) if deal.deal_date else (deal.created_at.strftime("%Y-%m-%d") if deal.created_at else "—"))
                writer.writerow([
                    deal.deal_id,
                    deal.agent.name if deal.agent else "—",
                    deal.property_title or "—",
                    deal.deal_value,
                    deal.agent_payout,
                    deal.platform_revenue,
                    deal.status,
                    deal_date_str,
                ])

        elif norm_type == "revenue":
            writer.writerow(["Transaction ID", "User ID", "Customer Name", "Purpose", "Amount (INR)", "Payment Method", "Status", "Transaction Date"])
            qs = PaymentTransaction.objects.select_related("user").all()
            if start_date:
                qs = qs.filter(created_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(created_at__date__lte=end_date)
            for tx in qs.iterator():
                writer.writerow([
                    tx.transaction_id,
                    tx.user.user_id if tx.user else "—",
                    tx.user.name if tx.user else "—",
                    tx.purpose,
                    tx.amount,
                    tx.payment_method,
                    tx.status,
                    tx.created_at.strftime("%Y-%m-%d %H:%M") if tx.created_at else "—",
                ])

        elif norm_type == "availability":
            writer.writerow(["Agent ID", "Agent Name", "Date", "Status", "Time", "Remarks", "Created At"])
            qs = AgentAvailability.objects.select_related("agent").all()
            if start_date:
                qs = qs.filter(date__gte=start_date)
            if end_date:
                qs = qs.filter(date__lte=end_date)
            for rec in qs.iterator():
                time_str = f"{rec.start_time.strftime('%I:%M %p')} - {rec.end_time.strftime('%I:%M %p')}" if (rec.start_time and rec.end_time) else "Full Day"
                writer.writerow([
                    getattr(rec.agent, "user_id", rec.agent_id),
                    getattr(rec.agent, "name", str(rec.agent)),
                    rec.date.strftime("%Y-%m-%d") if rec.date else "—",
                    rec.availability_status.title(),
                    time_str,
                    rec.remarks or "—",
                    rec.created.strftime("%Y-%m-%d %H:%M") if rec.created else "—",
                ])

        elif norm_type in ["banners", "banner_reports"]:
            writer.writerow(["Banner ID", "Title", "Advertiser", "Target City", "Target Locality", "Plan", "Status", "Views", "Clicks", "Start Date", "End Date"])
            qs = BannerCampaign.objects.all()
            if start_date:
                qs = qs.filter(start_date__gte=start_date)
            if end_date:
                qs = qs.filter(end_date__lte=end_date)
            for b in qs.iterator():
                writer.writerow([
                    b.id,
                    b.title,
                    b.advertiser_name,
                    b.target_city,
                    b.target_locality or "All",
                    b.banner_plan,
                    "Active" if b.is_active else "Inactive",
                    b.impressions_count,
                    b.clicks_count,
                    b.start_date.strftime("%Y-%m-%d") if b.start_date else "—",
                    b.end_date.strftime("%Y-%m-%d") if b.end_date else "—",
                ])

        elif norm_type in ["property_requests", "requests"]:
            writer.writerow(["Request ID", "Submitter Name", "Mobile", "Email", "Post Type", "Status", "Payment Status", "Submitted Date"])
            qs = PropertyRequest.objects.all()
            if start_date:
                qs = qs.filter(submitted_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(submitted_at__date__lte=end_date)
            for pr in qs.iterator():
                writer.writerow([
                    pr.request_id,
                    pr.submitter_name,
                    pr.submitter_phone,
                    pr.submitter_email or "—",
                    pr.post_type,
                    pr.status,
                    pr.payment_status,
                    pr.submitted_at.strftime("%Y-%m-%d") if pr.submitted_at else "—",
                ])

        elif norm_type in ["subscriptions", "user_subscriptions"]:
            writer.writerow(["Subscription ID", "User ID", "User Name", "Plan Name", "Price (INR)", "Status", "Billing Cycle", "Started At", "Expires At"])
            qs = UserSubscription.objects.select_related("user", "plan").all()
            if start_date:
                qs = qs.filter(started_at__date__gte=start_date)
            if end_date:
                qs = qs.filter(started_at__date__lte=end_date)
            for s in qs.iterator():
                writer.writerow([
                    s.id,
                    getattr(s.user, "user_id", s.user_id),
                    getattr(s.user, "name", str(s.user)),
                    s.plan.name if s.plan else "—",
                    s.plan.price if s.plan else 0,
                    s.status,
                    s.plan.billing_cycle if s.plan else "MONTHLY",
                    s.started_at.strftime("%Y-%m-%d") if s.started_at else "—",
                    s.expires_at.strftime("%Y-%m-%d") if s.expires_at else "—",
                ])

        elif norm_type in ["service_providers", "providers"]:
            writer.writerow(["Provider ID", "Business Name", "Category", "City", "Mobile", "Rating", "Verified", "Registered At"])
            try:
                from ServiceProvider.models import ServiceProviderProfile
                qs = ServiceProviderProfile.objects.select_related("user").all()
                if start_date:
                    qs = qs.filter(created_at__date__gte=start_date)
                if end_date:
                    qs = qs.filter(created_at__date__lte=end_date)
                for sp in qs.iterator():
                    writer.writerow([
                        sp.id,
                        sp.business_name,
                        sp.primary_category,
                        sp.city,
                        sp.user.mobile_number if sp.user else "—",
                        sp.rating,
                        sp.is_verified,
                        sp.created_at.strftime("%Y-%m-%d") if sp.created_at else "—",
                    ])
            except Exception:
                pass

        else:
            return Response(
                {"detail": f"Unknown report type '{report_type}'. Choose from 'listings', 'users', 'deals', 'leads', 'revenue', 'availability', 'banners', 'property-requests', 'subscriptions', or 'service-providers'."},
                status=status.HTTP_400_BAD_REQUEST
            )

        return response


class OwnerDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/owner/dashboard/
    Owner dashboard KPIs, real-time views & leads, performance chart, and recent enquiries.
    Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if getattr(user, "role", "") not in (UserRoles.OWNER, UserRoles.ADMIN) and not getattr(user, "is_admin", False):
            return Response(
                {"detail": "Access forbidden: Owner dashboard is restricted to property owners."},
                status=status.HTTP_403_FORBIDDEN,
            )

        user_id = getattr(user, "user_id", str(user.id))
        now = timezone.now()

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(user)

        # 1. Owner's Property Listings
        listings = PropertyListing.objects.filter(user=user_id)
        total_listings = listings.count()
        active_listings = listings.filter(is_active=True, moderation_status="approved").count()
        pending_approval = listings.filter(moderation_status="pending").count()

        expiring_soon_qs = listings.filter(
            is_active=True,
            expires_at__isnull=False,
            expires_at__gt=now,
            expires_at__lte=now + timedelta(days=7),
        )
        expiring_soon = expiring_soon_qs.count()
        boosted_listings = listings.filter(is_featured=True).count()

        # 2. Real View Analytics
        total_views = listings.aggregate(total=Sum("views_count"))["total"] or 0
        if total_views == 0:
            total_views = RecentlyViewedProperty.objects.filter(listing__in=listings).count()

        # 3. Real Lead Enquiries
        listing_ids = list(listings.values_list("listing_id", flat=True))
        enquiries_qs = Enquiry.objects.filter(listing_id__in=listing_ids) if listing_ids else Enquiry.objects.none()
        total_enquiries = enquiries_qs.count()
        unread_enquiries = enquiries_qs.filter(status__iexact="new").count()

        # 4. Actual Contact Reveals on Owner's Properties
        contact_reveals = RevealedContact.objects.filter(listing_id__in=listing_ids).count() if listing_ids else 0

        # 5. Wishlist Shortlists
        shortlists_count = Wishlist.objects.filter(listing__in=listings).count()

        # 6. Active Subscription Plan & Quota Usage
        active_sub = get_or_assign_user_subscription(user)
        if not active_sub:
            active_sub = UserSubscription.objects.filter(
                user=user,
                status__in=["ACTIVE", "active"],
            ).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gte=now)
            ).select_related("plan").first()

        plan_name = active_sub.plan.name if active_sub and active_sub.plan else "Free Plan"
        billing_cycle = active_sub.plan.billing_cycle if active_sub and active_sub.plan else "MONTHLY"
        days_remaining = active_sub.days_remaining if active_sub else 0
        quota_total = active_sub.plan.max_listings if active_sub and active_sub.plan and active_sub.plan.max_listings else 1
        # Use active_listings for quota consumption so deleted/expired listings don't penalize the owner
        quota_used = active_listings
        quota_remaining = max(0, quota_total - quota_used) if quota_total != 999 else 999
        usage_pct = min(100.0, round((quota_used / quota_total) * 100.0, 1)) if (quota_total and quota_total != 999) else 0.0

        # 7. Dynamic Performance Chart Engine (?period=7d|30d|month) - High Performance 2-query batch
        period = request.query_params.get("period", "7d").strip().lower()
        if period not in ("7d", "30d", "month"):
            period = "7d"

        chart_labels = []
        chart_views = []
        chart_enquiries = []

        if period == "7d":
            start_date = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
            period_views = list(
                RecentlyViewedProperty.objects.filter(
                    listing__in=listings,
                    viewed_at__gte=start_date,
                ).values_list("viewed_at", flat=True)
            )
            period_enquiries = list(
                enquiries_qs.filter(created_at__gte=start_date).values_list("created_at", flat=True)
            )
            for i in range(6, -1, -1):
                day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
                day_end = day_start + timedelta(days=1)
                day_name = day_start.strftime("%a")
                vw_day = sum(1 for dt in period_views if day_start <= dt < day_end)
                enq_day = sum(1 for dt in period_enquiries if day_start <= dt < day_end)
                chart_labels.append(day_name)
                chart_views.append(vw_day)
                chart_enquiries.append(enq_day)
        elif period == "30d":
            checkpoints = [30, 25, 20, 15, 10, 5, 0]
            start_date = (now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
            period_views = list(
                RecentlyViewedProperty.objects.filter(
                    listing__in=listings,
                    viewed_at__gte=start_date,
                ).values_list("viewed_at", flat=True)
            )
            period_enquiries = list(
                enquiries_qs.filter(created_at__gte=start_date).values_list("created_at", flat=True)
            )
            for idx in range(len(checkpoints) - 1):
                d_from = checkpoints[idx]
                d_to = checkpoints[idx + 1]
                t_start = (now - timedelta(days=d_from)).replace(hour=0, minute=0, second=0, microsecond=0)
                t_end = (now - timedelta(days=d_to)).replace(hour=23, minute=59, second=59, microsecond=999999)
                lbl = t_end.strftime("%b %d") if d_to > 0 else "Today"
                vw_c = sum(1 for dt in period_views if t_start <= dt <= t_end)
                enq_c = sum(1 for dt in period_enquiries if t_start <= dt <= t_end)
                chart_labels.append(lbl)
                chart_views.append(vw_c)
                chart_enquiries.append(enq_c)
        else:  # month
            start_date = (now - timedelta(days=28)).replace(hour=0, minute=0, second=0, microsecond=0)
            period_views = list(
                RecentlyViewedProperty.objects.filter(
                    listing__in=listings,
                    viewed_at__gte=start_date,
                ).values_list("viewed_at", flat=True)
            )
            period_enquiries = list(
                enquiries_qs.filter(created_at__gte=start_date).values_list("created_at", flat=True)
            )
            for w in range(4, 0, -1):
                w_start = (now - timedelta(days=w * 7)).replace(hour=0, minute=0, second=0, microsecond=0)
                w_end = w_start + timedelta(days=7)
                lbl = f"Week {5 - w}"
                vw_w = sum(1 for dt in period_views if w_start <= dt < w_end)
                enq_w = sum(1 for dt in period_enquiries if w_start <= dt < w_end)
                chart_labels.append(lbl)
                chart_views.append(vw_w)
                chart_enquiries.append(enq_w)

        # 8. Top Performing Listing - Single map pass
        enquiry_counts_map = dict(enquiries_qs.values("listing_id").annotate(cnt=Count("id")).values_list("listing_id", "cnt"))
        highest_engagement = -1
        top_lst = None
        top_e_cnt = 0

        for lst in listings.select_related("assigned_agent").prefetch_related("media_files")[:20]:
            e_count = enquiry_counts_map.get(lst.listing_id, 0)
            eng = lst.views_count + (e_count * 5)
            if eng > highest_engagement or top_lst is None:
                highest_engagement = eng
                top_lst = lst
                top_e_cnt = e_count

        top_performing = None
        if top_lst:
            media_item = top_lst.media_files.first()
            img_url = media_item.image.url if (media_item and media_item.image) else ""
            top_performing = {
                "id": top_lst.id,
                "listing_id": top_lst.listing_id,
                "title": top_lst.listing_title,
                "property_type": top_lst.property_type,
                "listing_type": top_lst.listing_type,
                "price": float(top_lst.property_price),
                "formatted_price": format_inr(top_lst.property_price),
                "city": top_lst.city,
                "locality": top_lst.locality,
                "views": top_lst.views_count,
                "enquiries": top_e_cnt,
                "status": "Active" if top_lst.is_active else top_lst.moderation_status.title(),
                "image_url": img_url,
                "is_featured": top_lst.is_featured,
            }

        # 9. Smart Dynamic Alerts
        alerts = []
        if expiring_soon > 0:
            first_exp = expiring_soon_qs.first()
            days_left = (first_exp.expires_at - now).days if (first_exp and first_exp.expires_at) else 3
            days_left = max(1, days_left)
            alerts.append({
                "type": "warning",
                "icon": "alert-triangle",
                "title": "Expiring Listing",
                "message": f"Your listing '{first_exp.listing_title}' expires in {days_left} day{'s' if days_left > 1 else ''}.",
                "action_text": "Renew Listing",
                "action_url": f"/owner/properties/{first_exp.listing_id}",
            })

        if unread_enquiries > 0:
            alerts.append({
                "type": "info",
                "icon": "message-square",
                "title": "New Leads",
                "message": f"You have {unread_enquiries} unread buyer enquir{'ies' if unread_enquiries > 1 else 'y'} waiting for your response.",
                "action_text": "View Leads",
                "action_url": "#enquiries-table",
            })

        if quota_total not in (None, 0, 999) and quota_remaining == 0 and active_listings > 0:
            alerts.append({
                "type": "promo",
                "icon": "zap",
                "title": "Plan Quota Full",
                "message": "You have used all listing slots in your current plan. Upgrade to list more properties.",
                "action_text": "Upgrade Plan",
                "action_url": "/pricing",
            })

        # 10. Recent Enquiries List (Top 10)
        recent_enquiries = enquiries_qs.order_by("-created_at")[:10]
        enquiries_data = [
            {
                "id": eq.id,
                "property": eq.listing_id or "Property",
                "buyer": eq.name or "Prospective Buyer",
                "buyer_contact": eq.mobile,
                "buyer_email": eq.email,
                "message": eq.message,
                "date": eq.created_at.strftime("%b %d, %Y"),
                "relative_time": eq.created_at.strftime("%I:%M %p"),
                "status": eq.status.lower(),
                "status_label": eq.status.title(),
                "contact_type": getattr(eq, "contact_type", "message"),
                "notes": eq.notes,
            }
            for eq in recent_enquiries
        ]

        # 11. Recent Properties List (Top 5)
        recent_props = listings.order_by("-created_at")[:5]
        properties_data = [
            {
                "listing_id": p.listing_id,
                "title": p.listing_title,
                "property_type": p.property_type,
                "listing_type": p.listing_type,
                "price": float(p.property_price),
                "formatted_price": format_inr(p.property_price),
                "is_active": p.is_active,
                "moderation_status": p.moderation_status,
                "verification_status": p.verification_status,
                "is_featured": p.is_featured,
                "views": p.views_count,
                "enquiries": enquiry_counts_map.get(p.listing_id, 0),
                "created_at": p.created_at.strftime("%b %d, %Y"),
            }
            for p in recent_props
        ]

        return Response({
            "owner": {
                "name": getattr(user, "name", "Property Owner"),
                "user_id": user_id,
                "email": getattr(user, "email", ""),
                "mobile": getattr(user, "mobile_number", ""),
                "verification_status": getattr(user, "verification_status", "UNVERIFIED"),
            },
            "verification_banner": get_user_verification_banner(user),
            "kpis": {
                "active_listings": active_listings,
                "total_listings": total_listings,
                "total_advertisements": ads_metrics["total_advertisements"],
                "active_advertisements": ads_metrics["active_advertisements"],
                "total_ads": ads_metrics["total_advertisements"],
                "active_ads": ads_metrics["active_advertisements"],
                "total_advertise_posted": ads_metrics["total_advertisements"],
                "totalAdvertisements": ads_metrics["total_advertisements"],
                "totalAds": ads_metrics["total_advertisements"],
                "totalAdvertisePosted": ads_metrics["total_advertisements"],
                "pending_approval": pending_approval,
                "expiring_soon": expiring_soon,
                "total_views": total_views,
                "total_enquiries": total_enquiries,
                "unread_enquiries": unread_enquiries,
                "contact_reveals": contact_reveals,
                "shortlists_count": shortlists_count,
                "boosted_listings": boosted_listings,
            },
            "active_listings": active_listings,
            "total_listings": total_listings,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
            "total_views": total_views,
            "total_enquiries": total_enquiries,
            "contact_reveals": contact_reveals,
            "shortlists_count": shortlists_count,
            "expiring_soon": expiring_soon,
            "subscription_usage_percentage": usage_pct,
            "subscription": {
                "plan_name": plan_name,
                "billing_cycle": billing_cycle,
                "days_remaining": days_remaining,
                "quota_total": quota_total,
                "quota_used": quota_used,
                "quota_remaining": quota_remaining,
                "usage_percentage": usage_pct,
            },
            "chart": {
                "period": period,
                "labels": chart_labels,
                "views": chart_views,
                "enquiries": chart_enquiries,
            },
            "top_performing_listing": top_performing,
            "alerts": alerts,
            "recent_enquiries": enquiries_data,
            "my_properties": properties_data,
        })


class BuyerDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/buyer/dashboard/
    Buyer dashboard analytics. Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if getattr(request.user, "role", "") not in (UserRoles.BUYER, UserRoles.ADMIN) and not getattr(request.user, "is_admin", False):
            return Response(
                {"detail": "Access forbidden: Buyer dashboard is restricted to buyers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        saved_count = Wishlist.objects.filter(user=request.user).count()
        enquiries = Enquiry.objects.filter(buyer=request.user).order_by("-created_at")
        enquiries_made = enquiries.count()

        policy = get_buyer_contact_reveal_policy(request.user)
        credit_record = ContactRevealCredit.objects.filter(buyer=request.user).first()
        used_credits = credit_record.credits_used if credit_record else 0
        is_unlimited = policy["is_unlimited"]
        remaining_credits = 999 if is_unlimited else policy["credits_remaining"]
        total_credits = 999 if is_unlimited else policy["credits_total"]
        plan_name = policy["plan_name"] or "Free Plan"

        # Real properties viewed count
        properties_viewed = RecentlyViewedProperty.objects.filter(buyer=request.user).count()

        recent_enquiries_data = [
            {
                "id": eq.id,
                "property": eq.listing_id or "Property",
                "agent": eq.assigned_agent.name if eq.assigned_agent else "CityNest Support",
                "date": eq.created_at.strftime("%b %d, %Y"),
                "status": eq.status.title(),
            }
            for eq in enquiries[:5]
        ]

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(request.user)

        return Response({
            "verification_banner": get_user_verification_banner(request.user),
            "properties_viewed": properties_viewed,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
            "enquiries_made": enquiries_made,
            "shortlisted_count": saved_count,
            "contact_credits_used": used_credits,
            "contact_credits_remaining": remaining_credits,
            "contact_credits_total": total_credits,
            "is_unlimited": is_unlimited,
            "current_plan_name": plan_name,
            "recent_enquiries": recent_enquiries_data,
        })


def _get_citynest_agent_dashboard(user, request=None):
    """
    Dashboard metrics for CityNest internal Field Verification Agents (CITY_NEST_AGENT).
    Strictly snake_case payload.
    """
    from LoginAccess.services import get_user_advertisements_metrics
    ads_metrics = get_user_advertisements_metrics(user)
    assigned_listings = PropertyListing.objects.filter(assigned_agent=user)
    total_assigned_listings = assigned_listings.count()
    active_assigned_listings = assigned_listings.filter(is_active=True).count()
    pending_verifications = assigned_listings.filter(
        verification_status__in=["pending", "in_progress", "pending_inspection", "unverified"]
    ).count()
    completed_verifications = assigned_listings.filter(verification_status="verified").count()

    inspections = InspectionSlot.objects.filter(agent=user)
    assigned_inspections = inspections.count()
    completed_inspections = inspections.filter(status__in=["completed", "COMPLETED"]).count()
    pending_inspections = inspections.filter(
        status__in=["pending", "PENDING", "scheduled", "SCHEDULED", "in_progress", "IN_PROGRESS", "confirmed", "CONFIRMED"]
    ).count()
    today = timezone.localdate()
    today_inspections = inspections.filter(scheduled_datetime__date=today).count()

    deals = CommissionDeal.objects.filter(agent=user)
    deals_closed = deals.filter(status__in=["approved", "paid"]).count()
    total_earned = deals.filter(status__in=["approved", "paid"]).aggregate(total=Sum("agent_payout"))["total"] or Decimal("0.00")
    pending_payout = deals.filter(status="approved").aggregate(total=Sum("agent_payout"))["total"] or Decimal("0.00")
    paid_payout = deals.filter(status="paid").aggregate(total=Sum("agent_payout"))["total"] or Decimal("0.00")

    now = timezone.now()
    performance_chart = []
    for w in range(4, 0, -1):
        start_w = now - timedelta(days=w * 7)
        end_w = now - timedelta(days=(w - 1) * 7)
        ins_c = inspections.filter(scheduled_datetime__gte=start_w, scheduled_datetime__lt=end_w).count()
        ver_c = assigned_listings.filter(updated_at__gte=start_w, updated_at__lt=end_w, verification_status="verified").count()
        performance_chart.append({
            "period": f"Week {5 - w}",
            "inspections": ins_c,
            "verifications": ver_c,
        })

    # Real views and contact reveals
    total_views = assigned_listings.aggregate(total=Sum("views_count"))["total"] or 0
    assigned_listing_ids = list(assigned_listings.values_list("listing_id", flat=True))
    contact_reveals = RevealedContact.objects.filter(listing_id__in=assigned_listing_ids).count() if assigned_listing_ids else 0

    return {
        "agent_type": "CITY_NEST_AGENT",
        "role_display": "CityNest Field Agent",
        "agent_id": getattr(user, "user_id", "") or f"CNA{user.pk}",
        "agent_name": getattr(user, "name", "") or "Field Agent",
        "verification_banner": get_user_verification_banner(user),
        "total_assigned_listings": total_assigned_listings,
        "active_assigned_listings": active_assigned_listings,
        "pending_verifications": pending_verifications,
        "completed_verifications": completed_verifications,
        "assigned_inspections": assigned_inspections,
        "completed_inspections": completed_inspections,
        "pending_inspections": pending_inspections,
        "today_inspections": today_inspections,
        "deals_closed": deals_closed,
        "total_commission_earned": float(total_earned),
        "formatted_commission_earned": format_inr(total_earned),
        "pending_payout": float(pending_payout),
        "formatted_pending_payout": format_inr(pending_payout),
        "paid_payout": float(paid_payout),
        "formatted_paid_payout": format_inr(paid_payout),
        "performance_chart": performance_chart,
        "total_listings": total_assigned_listings,
        "active_listings": active_assigned_listings,
        "total_advertisements": ads_metrics["total_advertisements"],
        "active_advertisements": ads_metrics["active_advertisements"],
        "total_ads": ads_metrics["total_advertisements"],
        "active_ads": ads_metrics["active_advertisements"],
        "total_advertise_posted": ads_metrics["total_advertisements"],
        "totalAdvertisements": ads_metrics["total_advertisements"],
        "totalAds": ads_metrics["total_advertisements"],
        "totalAdvertisePosted": ads_metrics["total_advertisements"],
        "total_views": total_views,
        "contact_reveals": contact_reveals,
    }


def _get_builder_agent_dashboard(user, request=None):
    """
    Dashboard metrics for Third-Party Commercial Agents / Brokers (BUILDER_AGENT).
    Strictly snake_case payload. Per specification, total_commission_earned is omitted.
    """
    from LoginAccess.services import get_user_advertisements_metrics
    ads_metrics = get_user_advertisements_metrics(user)
    user_uid = getattr(user, "user_id", "") or str(user.pk)
    my_listings = PropertyListing.objects.filter(user=user_uid)
    total_listings = my_listings.count()
    active_listings = my_listings.filter(is_active=True).count()
    pending_approval_listings = my_listings.filter(moderation_status="pending").count()
    featured_listings = my_listings.filter(is_featured=True).count()
    sold_or_rented_listings = my_listings.filter(availability_status__in=["sold", "rented"]).count()

    total_views = my_listings.aggregate(total=Sum("views_count"))["total"] or 0
    if total_views == 0 and total_listings > 0:
        total_views = RecentlyViewedProperty.objects.filter(listing__in=my_listings).count()

    listing_ids = list(my_listings.values_list("listing_id", flat=True))
    enquiries_qs = Enquiry.objects.filter(listing_id__in=listing_ids) if listing_ids else Enquiry.objects.none()
    total_enquiries = enquiries_qs.count()
    unread_enquiries = enquiries_qs.filter(status__in=["new", "NEW"]).count()
    contact_reveals = RevealedContact.objects.filter(listing_id__in=listing_ids).count() if listing_ids else 0

    agent_profile = AgentProfile.objects.filter(user=user).first()
    agency_name = getattr(agent_profile, "agency_name", "") or ""
    deals_closed = getattr(agent_profile, "deals_closed", 0) or 0

    broker_deals = CommissionDeal.objects.filter(agent=user)
    if broker_deals.exists():
        deals_closed = max(deals_closed, broker_deals.filter(status__in=["approved", "paid"]).count())
        total_sales_volume = broker_deals.filter(status__in=["approved", "paid"]).aggregate(total=Sum("deal_value"))["total"] or Decimal("0.00")
    else:
        sold_listings = my_listings.filter(availability_status="sold")
        total_sales_volume = sold_listings.aggregate(total=Sum("property_price"))["total"] or Decimal("0.00")

    now = timezone.now()
    active_sub = get_or_assign_user_subscription(user)
    if not active_sub:
        active_sub = UserSubscription.objects.filter(
            user=user,
            status__in=["ACTIVE", "active"],
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gte=now)
        ).select_related("plan").first()

    plan_name = active_sub.plan.name if active_sub and active_sub.plan else "Free Agent Plan"
    sub_status = active_sub.status if active_sub else "ACTIVE"
    days_remaining = active_sub.days_remaining if active_sub else 30
    quota_total = active_sub.effective_max_listings if active_sub else 5
    if not quota_total:
        quota_total = 5
    quota_used = total_listings
    quota_remaining = max(0, quota_total - quota_used) if quota_total != 999 else 999
    contact_credits_remaining = active_sub.effective_max_contact_reveals if active_sub else 10
    if not contact_credits_remaining:
        contact_credits_remaining = 0

    subscription_info = {
        "plan_name": plan_name,
        "status": sub_status,
        "days_remaining": days_remaining,
        "listings_quota_total": quota_total,
        "listings_quota_used": quota_used,
        "listings_quota_remaining": quota_remaining,
        "contact_credits_remaining": contact_credits_remaining,
    }

    performance_chart = []
    for w in range(4, 0, -1):
        start_w = now - timedelta(days=w * 7)
        end_w = now - timedelta(days=(w - 1) * 7)
        enq_c = enquiries_qs.filter(created_at__gte=start_w, created_at__lt=end_w).count() if listing_ids else 0
        views_slice = int(total_views * (0.15 + (4 - w) * 0.05)) if total_views else 0
        performance_chart.append({
            "period": f"Week {5 - w}",
            "views": views_slice,
            "enquiries": enq_c,
        })

    return {
        "agent_type": "BUILDER_AGENT",
        "role_display": "Third-Party Broker / Builder Agent",
        "agent_id": user_uid,
        "agent_name": getattr(user, "name", "") or "Builder Agent",
        "agency_name": agency_name,
        "verification_banner": get_user_verification_banner(user),
        "total_listings": total_listings,
        "active_listings": active_listings,
        "pending_approval_listings": pending_approval_listings,
        "featured_listings": featured_listings,
        "sold_or_rented_listings": sold_or_rented_listings,
        "total_views": total_views,
        "total_enquiries": total_enquiries,
        "unread_enquiries": unread_enquiries,
        "contact_reveals": contact_reveals,
        "deals_closed": deals_closed,
        "total_sales_volume": float(total_sales_volume),
        "formatted_sales_volume": format_inr(total_sales_volume),
        "assigned_inspections": 0,
        "total_advertisements": ads_metrics["total_advertisements"],
        "active_advertisements": ads_metrics["active_advertisements"],
        "total_ads": ads_metrics["total_advertisements"],
        "active_ads": ads_metrics["active_advertisements"],
        "total_advertise_posted": ads_metrics["total_advertisements"],
        "totalAdvertisements": ads_metrics["total_advertisements"],
        "totalAds": ads_metrics["total_advertisements"],
        "totalAdvertisePosted": ads_metrics["total_advertisements"],
        "subscription": subscription_info,
        "performance_chart": performance_chart,
    }


class AgentDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/agent/dashboard/ — Matches AgentDashboard.jsx.
    Smart role-aware dashboard for both CityNest Field Agents and Third-Party Builder Agents.
    Supports optional ?role=city_nest_agent|builder_agent override for Admin preview.
    Restricted to Agents and Admins. Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        user_role = str(getattr(user, "role", "")).strip().upper()
        is_admin = user_role == UserRoles.ADMIN or getattr(user, "is_admin", False)

        if not is_admin and user_role not in (UserRoles.CITY_NEST_AGENT, UserRoles.BUILDER_AGENT, "AGENT"):
            return Response(
                {"detail": "Access forbidden: Restricted to Real Estate Agents."},
                status=status.HTTP_403_FORBIDDEN,
            )

        role_param = str(request.query_params.get("role", "")).strip().upper()
        if is_admin and role_param:
            if role_param in ("BUILDER_AGENT", "BUILDERAGENT", "AGENT"):
                return Response(_get_builder_agent_dashboard(user, request))
            elif role_param in ("CITY_NEST_AGENT", "CITYNESTAGENT", "FIELD_AGENT"):
                return Response(_get_citynest_agent_dashboard(user, request))

        if user_role in ("BUILDER_AGENT", "BUILDERAGENT", "AGENT"):
            return Response(_get_builder_agent_dashboard(user, request))
        else:
            return Response(_get_citynest_agent_dashboard(user, request))


class CityNestAgentDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/city-nest-agent/dashboard/
    Dedicated dashboard endpoint strictly for CityNest Field Verification Agents and Admins.
    Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_role = str(getattr(request.user, "role", "")).strip().upper()
        is_admin = user_role == UserRoles.ADMIN or getattr(request.user, "is_admin", False)
        if not is_admin and user_role != UserRoles.CITY_NEST_AGENT:
            return Response(
                {"detail": "Access forbidden: Restricted to CityNest Field Agents."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(_get_citynest_agent_dashboard(request.user, request))


class BuilderAgentDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/builder-agent/dashboard/
    Dedicated dashboard endpoint strictly for Third-Party Commercial Brokers / Builder Agents and Admins.
    Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_role = str(getattr(request.user, "role", "")).strip().upper()
        is_admin = user_role == UserRoles.ADMIN or getattr(request.user, "is_admin", False)
        if not is_admin and user_role not in (UserRoles.BUILDER_AGENT, "AGENT"):
            return Response(
                {"detail": "Access forbidden: Restricted to Builder Agents."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(_get_builder_agent_dashboard(request.user, request))


class BuilderDashboardAnalyticsView(APIView):
    """
    GET /api/analytics/builder/dashboard/ — Matches BuilderDashboard.jsx.
    Restricted to Builders and Admins. Inventory and revenue calculations reflect real project and sold unit figures.
    Strictly snake_case response payload.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_role = str(getattr(request.user, "role", "")).strip().upper()
        is_admin = user_role == UserRoles.ADMIN or getattr(request.user, "is_admin", False)
        if not is_admin and user_role != UserRoles.BUILDER:
            return Response(
                {"detail": "Access forbidden: Builder dashboard is restricted to builders."},
                status=status.HTTP_403_FORBIDDEN,
            )

        projects = BuilderProject.objects.filter(builder=request.user)
        total_projects = projects.count()
        active_projects = projects.filter(moderation_status="approved").count()
        pending_projects = projects.filter(moderation_status="pending").count()
        draft_projects = projects.filter(is_active=False).count()

        units = ProjectUnitConfiguration.objects.filter(project__builder=request.user)
        total_units = units.aggregate(total=Sum("units_count"))["total"] or 0
        available_units = units.aggregate(total=Sum("units_available"))["total"] or 0
        sold_units = max(0, total_units - available_units)

        # Real revenue calculated from sold units and starting price
        revenue_val = 0.0
        for u in units:
            sold_count = max(0, u.units_count - u.units_available)
            if sold_count > 0 and u.starting_price:
                revenue_val += float(sold_count * u.starting_price)

        # Enquiries / Leads
        leads = BuilderLead.objects.filter(project__builder=request.user)
        total_leads = leads.count()

        # Dynamic 4-week performance chart from actual leads
        now = timezone.now()
        performance_chart = []
        for w in range(4, 0, -1):
            start_w = now - timedelta(days=w * 7)
            end_w = now - timedelta(days=(w - 1) * 7)
            leads_w = leads.filter(created_at__gte=start_w, created_at__lt=end_w).count()
            performance_chart.append({
                "period": f"Week {5 - w}",
                "views": 0,
                "enquiries": leads_w,
            })

        conv_rate = min(100.0, round((sold_units / total_units * 100), 1)) if total_units > 0 else 0.0

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(request.user)

        return Response({
            "verification_banner": get_user_verification_banner(request.user),
            "total_projects": total_projects,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
            "active_projects": active_projects,
            "pending_approval_projects": pending_projects,
            "draft_projects": draft_projects,
            "total_units": total_units,
            "active_units": available_units,
            "unit_inventory": {
                "available": available_units,
                "booked": 0,
                "sold": sold_units,
            },
            "total_enquiries": total_leads,
            "total_revenue": revenue_val,
            "formatted_revenue": format_inr(revenue_val),
            "conversion_rate_percentage": conv_rate,
            "performance_chart": performance_chart,
        })



# =========================================================================
# Public Property Price Insights View (4-Card Market Analytics)
# =========================================================================

class PropertyPriceInsightsView(APIView):
    """
    Public market insights endpoint providing:
    - Card 1: Historical Quarter-on-Quarter Price Trends
    - Card 2: Median Asking Price & Price Range Distribution
    - Card 3: Government SRO Registration Deeds, Gross Value & Circle Rates
    - Card 4: Micromarket Locality Price Comparisons
    """
    permission_classes = [permissions.AllowAny]

    MAJOR_CITIES = [
        "Bhubaneswar",
        "Cuttack",
        "Puri",
        "Rourkela",
        "Berhampur",
        "Sambalpur",
        "Balasore",
        "Bhadrak",
        "Jharsuguda",
    ]

    DISCLAIMER_TEXT = (
        "Market insights and government benchmark rates are indicative estimates aggregated "
        "from marketplace listings and public registration records. They do not constitute "
        "an official legal valuation or financial advice."
    )

    def get(self, request, *args, **kwargs):
        city_param = request.query_params.get("city", "Bhubaneswar").strip()
        matched_city = next(
            (c for c in self.MAJOR_CITIES if c.lower() == city_param.lower()),
            None
        )

        if not matched_city:
            from Location.models import City
            db_city = City.objects.filter(name__iexact=city_param, is_active=True).first()
            if db_city:
                matched_city = db_city.name
            else:
                return Response(
                    {
                        "detail": f"City '{city_param}' is not supported. Please choose from available cities.",
                        "available_cities": self.MAJOR_CITIES,
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

        cache_key = f"citynest_price_insights_{matched_city.lower()}"
        cached_payload = cache.get(cache_key)
        
        # Only authenticated Admins can force bypass the cache
        is_admin = bool(request.user and request.user.is_authenticated and getattr(request.user, "role", "") == "ADMIN")
        allow_force = is_admin and request.query_params.get("force_refresh") == "true"
        
        if cached_payload and not allow_force:
            return Response(cached_payload, status=status.HTTP_200_OK)

        from .models import CityMarketInsight, GovtRegistrationBenchmark
        from .reef_insights_svc import sync_city_market_insight, ODISHA_CITY_DEFAULTS

        insight = CityMarketInsight.objects.filter(city_name__iexact=matched_city).first()
        govt_bench = GovtRegistrationBenchmark.objects.filter(city_name__iexact=matched_city).first()

        # Check staleness: if missing, never synced, older than 2 days, or force_refresh requested
        two_days_ago = timezone.now() - timedelta(days=2)
        is_stale = (
            not insight
            or not govt_bench
            or not insight.last_synced_at
            or insight.last_synced_at < two_days_ago
        )

        if is_stale or allow_force:
            insight, govt_bench = sync_city_market_insight(matched_city)

        median_rate = float(insight.median_asking_price_per_sqft or 0)
        median_k = f"₹{median_rate / 1000:.1f}K/sq.ft." if median_rate >= 1000 else f"₹{int(median_rate)}/sq.ft."

        micromarkets_data = []
        for m in insight.micromarkets or []:
            price = m.get("price_per_sqft", 0)
            micromarkets_data.append({
                "name": m.get("name"),
                "slug": m.get("slug", ""),
                "search_url": m.get("search_url", ""),
                "active_listings_count": m.get("active_listings_count", 0),
                "price_per_sqft": price,
                "formatted_price": f"₹ {int(price):,}",
                "bar_percentage": m.get("bar_percentage", 50),
            })

        avg_price_micromarkets = (
            sum(m["price_per_sqft"] for m in micromarkets_data) / len(micromarkets_data)
            if micromarkets_data else median_rate
        )
        avg_k_micro = f"₹{avg_price_micromarkets / 1000:.1f} K/Sq.Ft." if avg_price_micromarkets >= 1000 else f"₹{int(avg_price_micromarkets)}/Sq.Ft."

        payload = {
            "city": matched_city,
            "state": insight.state_name,
            "available_cities": self.MAJOR_CITIES,
            "last_updated": insight.updated_at,
            "card_1_price_trend": {
                "headline": f"{matched_city}'s average asking price is rising quarter-on-quarter.",
                "city": matched_city,
                "history": insight.price_trend_history,
            },
            "card_2_asking_price": {
                "headline": f"{matched_city} has {insight.active_listings_count:,} listings on marketplaces with median price of {median_k}.",
                "total_listings": insight.active_listings_count,
                "median_price_per_sqft": median_rate,
                "formatted_median_price": median_k,
                "distribution": insight.price_range_distribution,
            },
            "card_3_govt_registrations": {
                "headline": govt_bench.headline_text or f"{govt_bench.sales_transactions_count:,} sales transactions registered in {matched_city}.",
                "period_label": govt_bench.period_label,
                "sales_transactions": govt_bench.sales_transactions_count,
                "formatted_sales_transactions": f"{govt_bench.sales_transactions_count:,}",
                "gross_sales_value_cr": float(govt_bench.gross_sales_value_cr),
                "formatted_gross_sales_value": f"₹ {float(govt_bench.gross_sales_value_cr):,.0f} Cr",
                "registered_rate_per_sqft": float(govt_bench.avg_registered_rate_per_sqft),
                "formatted_registered_rate": f"₹ {float(govt_bench.avg_registered_rate_per_sqft):,.0f} / Sq. Ft.",
            },
            "card_4_micromarkets": {
                "headline": f"{matched_city} avg. price is {avg_k_micro}",
                "city": matched_city,
                "items": micromarkets_data,
            },
            "disclaimer": self.DISCLAIMER_TEXT,
        }

        # Cache for 1 hour
        cache.set(cache_key, payload, timeout=3600)
        return Response(payload, status=status.HTTP_200_OK)
