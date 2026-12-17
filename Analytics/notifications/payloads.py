def build_daily_digest_payload(snapshot):
    """Builds executive daily KPI digest payload for Admins."""
    return {
        "event": "daily_analytics_digest",
        "date": str(snapshot.date),
        "revenue_today": float(snapshot.revenue_today),
        "total_revenue": float(snapshot.total_revenue_amount),
        "new_users_today": snapshot.new_users_today,
        "new_listings_today": snapshot.new_listings_today,
        "enquiries_today": snapshot.enquiries_today,
        "deals_closed_today": snapshot.deals_closed_today,
        "title": "📊 CityNest Daily Executive Digest",
        "message": (
            f"Daily Summary ({snapshot.date}): ₹{snapshot.revenue_today:,.0f} revenue generated • "
            f"{snapshot.new_listings_today} new properties • {snapshot.enquiries_today} enquiries."
        ),
        "action_url": "/admin/dashboard",
    }


def build_platform_milestone_payload(milestone_title: str, milestone_message: str):
    """Builds milestone celebration payload."""
    return {
        "event": "platform_milestone_achieved",
        "title": f"🏆 {milestone_title}",
        "message": milestone_message,
        "action_url": "/admin/dashboard",
    }
