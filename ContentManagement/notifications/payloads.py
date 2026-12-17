def build_price_alert_match_payload(alert, listing, price_per_sqft):
    """Builds structured notification payload for matched price alert subscriber."""
    return {
        "event": "price_alert_match",
        "recipient_email": alert.email,
        "city": alert.city_name,
        "locality": alert.locality_name,
        "target_price": float(alert.target_price_per_sqft),
        "actual_price_per_sqft": float(price_per_sqft),
        "listing_id": listing.id,
        "listing_code": listing.listing_id,
        "listing_title": listing.listing_title,
        "title": "🎯 Locality Price Match Alert!",
        "message": (
            f"A property in {listing.locality or alert.city_name} ('{listing.listing_title}') "
            f"was just listed at ₹{price_per_sqft:,.0f}/sq.ft, matching your alert target of ₹{alert.target_price_per_sqft:,.0f}/sq.ft."
        ),
        "action_url": f"/property/{listing.id}",
    }


def build_featured_news_payload(article):
    """Builds notification payload when a news article is published."""
    desc = article.description or article.excerpt or ""
    return {
        "event": "featured_news_published",
        "article_id": article.id,
        "slug": article.slug,
        "title": f"**NEWS**: {article.title}",
        "category": article.category,
        "author": article.author_name,
        "description": desc,
        "excerpt": desc,
        "news_link": article.news_link,
        "message": f"**NEWS**: {desc}" if desc else f"**NEWS**: {article.title}",
        "action_url": f"/news/{article.slug}",
    }


def build_newsletter_welcome_payload(subscriber):
    """Builds welcome notification payload for a new newsletter subscriber."""
    return {
        "event": "newsletter_welcome",
        "recipient_email": subscriber.email,
        "title": "📬 Welcome to CityNest Real Estate Digest!",
        "message": "You're now subscribed to weekly real estate trends, market insights, and exclusive listings from CityNest.",
        "action_url": "/news",
    }


def build_banner_campaign_created_payload(banner):
    """Builds notification payload when an advertising banner campaign is created/activated."""
    from ContentManagement.queue_services import resolve_banner_plan_duration
    duration = resolve_banner_plan_duration(banner)
    day_label = f"{duration} day" if duration == 1 else f"{duration} days"
    return {
        "event": "banner_campaign_created",
        "banner_id": banner.id,
        "title": f"📢 Banner Campaign: {banner.title}",
        "advertiser_name": banner.advertiser_name or "",
        "advertiser_email": banner.advertiser_email or (banner.user.email if banner.user else ""),
        "banner_plan": banner.banner_plan or "BASIC",
        "duration_days": duration,
        "target_city": banner.target_city or "All Cities",
        "start_date": banner.start_date.isoformat() if banner.start_date else None,
        "end_date": banner.end_date.isoformat() if banner.end_date else None,
        "message": f"Your banner campaign '{banner.title}' ({banner.banner_plan} Plan) is set for {day_label} of display on CityNest.",
        "action_url": banner.target_url or "/my-ads",
    }

