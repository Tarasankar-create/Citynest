import logging
from datetime import datetime, time
from decimal import Decimal
from django.db.models import Sum
from django.utils import timezone

from Analytics.models import DailyAnalyticsSnapshot
from AgentCommission.models import CommissionDeal
from Enquiry.models import Enquiry
from Listings.models import PropertyListing
from LoginAccess.models import Admin
from Payments.models import PaymentTransaction, PaymentStatus
from Subscriptions.models import UserSubscription

logger = logging.getLogger(__name__)


def generate_daily_analytics_snapshot(target_date=None):
    """
    Computes real platform metrics for target_date (defaults to today)
    and saves/updates a DailyAnalyticsSnapshot record.
    """
    if target_date is None:
        target_date = timezone.localdate()

    start_of_day = timezone.make_aware(datetime.combine(target_date, time.min))
    end_of_day = timezone.make_aware(datetime.combine(target_date, time.max))

    # 1. User metrics
    total_users = Admin.objects.filter(is_active=True).count()
    new_users = Admin.objects.filter(registered_at__range=(start_of_day, end_of_day)).count()

    # 2. Listing metrics
    total_listings = PropertyListing.objects.count()
    new_listings = PropertyListing.objects.filter(created_at__range=(start_of_day, end_of_day)).count()

    # 3. Enquiry & Deal metrics
    enquiries_today = Enquiry.objects.filter(created_at__range=(start_of_day, end_of_day)).count()
    deals_today = CommissionDeal.objects.filter(deal_date=target_date, status__in=["approved", "paid"]).count()

    # 4. Revenue metrics
    # Daily revenue from completed PaymentTransactions
    tx_today = PaymentTransaction.objects.filter(
        status=PaymentStatus.SUCCESS,
        created_at__range=(start_of_day, end_of_day),
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    deals_comm_today = CommissionDeal.objects.filter(
        deal_date=target_date,
        status__in=["approved", "paid"],
    ).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")

    revenue_today = tx_today + deals_comm_today

    # Total lifetime platform revenue
    total_tx = PaymentTransaction.objects.filter(
        status=PaymentStatus.SUCCESS,
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    total_deals_comm = CommissionDeal.objects.filter(
        status__in=["approved", "paid"],
    ).aggregate(total=Sum("platform_revenue"))["total"] or Decimal("0.00")

    total_revenue = total_tx + total_deals_comm

    # Breakdown by role and status
    metrics_breakdown = {
        "active_subscriptions": UserSubscription.objects.filter(status="ACTIVE").count(),
        "residential_listings": PropertyListing.objects.filter(is_active=True, property_type__in=["Flat", "House", "Villa", "Residential", "Apartment"]).count(),
        "commercial_listings": PropertyListing.objects.filter(is_active=True, property_type__in=["Commercial", "Office", "Shop"]).count(),
        "agents_count": Admin.objects.filter(role__in=["CITY_NEST_AGENT", "BUILDER_AGENT", "AGENT"], is_active=True).count(),
        "generated_at": timezone.now().isoformat(),
    }

    snapshot, created = DailyAnalyticsSnapshot.objects.update_or_create(
        date=target_date,
        defaults={
            "total_users_count": total_users,
            "new_users_today": new_users,
            "total_listings_count": total_listings,
            "new_listings_today": new_listings,
            "total_revenue_amount": total_revenue,
            "revenue_today": revenue_today,
            "enquiries_today": enquiries_today,
            "deals_closed_today": deals_today,
            "metrics_breakdown": metrics_breakdown,
        },
    )
    logger.info("DailyAnalyticsSnapshot generated for %s (created=%s)", target_date, created)
    return snapshot
