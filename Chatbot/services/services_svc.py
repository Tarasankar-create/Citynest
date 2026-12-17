from django.db.models import Q
from ServiceProvider.models import ServiceProviderProfile, ServiceCategory, ProviderServiceListing
from .utils import build_media_url


CATEGORY_KEYWORDS = {
    "interior": ["interior", "decorator", "furnishing", "home decor"],
    "paint": ["painter", "paint", "painting", "whitewash"],
    "civil": ["civil", "mason", "construction", "builder"],
    "plumbing": ["plumber", "plumbing", "pipe", "drainage"],
    "electrical": ["electrician", "electrical", "wiring", "fan repair", "light"],
    "architect": ["architect", "floor plan", "elevation", "blueprints"],
    "pest_control": ["pest", "termite", "cockroach", "fumigation"],
    "mandap": ["mandap", "wedding venue", "marriage hall"],
    "banquet": ["banquet", "party hall", "convention hall", "reception hall"],
    "venue_rental": ["venue", "hall", "lawn", "event space"],
}


def search_service_providers(query_text, limit=4):
    """
    Finds verified service listings and provider profiles matching user request.
    Leverages individual ProviderServiceListing offerings (with capacity, tiers,
    and verified status) and falls back to ServiceProviderProfile.
    """
    lowered = query_text.lower()
    matched_category = None

    for cat, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            matched_category = cat
            break

    cards = []
    seen_provider_ids = set()

    # 1. Search individual active & approved ProviderServiceListing offerings
    listing_qs = ProviderServiceListing.objects.filter(is_active=True)
    if hasattr(ProviderServiceListing, "status"):
        listing_qs = listing_qs.filter(status__in=["active", "approved"])
    if matched_category:
        listing_qs = listing_qs.filter(
            Q(provider_type=matched_category) |
            Q(services_offered__icontains=matched_category) |
            Q(title__icontains=matched_category) |
            Q(business_name__icontains=matched_category)
        )
    else:
        words = [w for w in lowered.split() if len(w) > 3]
        if words:
            q_filter = Q()
            for w in words:
                q_filter |= (
                    Q(title__icontains=w) |
                    Q(business_name__icontains=w) |
                    Q(description__icontains=w) |
                    Q(city__icontains=w)
                )
            listing_qs = listing_qs.filter(q_filter)

    for item in listing_qs.select_related("provider")[:limit]:
        p = item.provider
        seen_provider_ids.add(p.id if p else None)
        img_url = build_media_url(item.business_image) if (item.business_image and hasattr(item.business_image, "url")) else ""
        if not img_url and p and p.logo:
            img_url = build_media_url(p.logo)

        price_str = f"From ₹{item.price_starting:,.0f} {item.price_unit}" if item.price_starting > 0 else "Quote on Request"
        cap_str = f" • Cap: {item.guest_capacity_min}-{item.guest_capacity_max}" if (item.guest_capacity_max and item.guest_capacity_max > 0) else ""

        cards.append({
            "id": item.listing_id,
            "type": "service_listing",
            "name": item.title or item.business_name,
            "business_name": item.business_name,
            "category": item.get_provider_type_display() if hasattr(item, "get_provider_type_display") else item.provider_type,
            "rating": float(p.rating) if p else 0.0,
            "reviews_count": p.reviews_count if p else 0,
            "location": f"{item.city}{cap_str}",
            "pricing": price_str,
            "phone": item.phone,
            "venue_tier": item.venue_tier or "",
            "is_verified": p.is_verified if p else False,
            "image_url": img_url,
            "url": f"/services/listings/{item.listing_id}",
        })

    # 2. If needed, supplement or fallback from ServiceProviderProfile
    remaining = limit - len(cards)
    if remaining > 0:
        profile_qs = ServiceProviderProfile.objects.filter(is_active=True).exclude(id__in=[i for i in seen_provider_ids if i])
        if matched_category:
            profile_qs = profile_qs.filter(
                Q(category=matched_category) |
                Q(services_offered__icontains=matched_category) |
                Q(business_name__icontains=matched_category)
            )
        else:
            words = [w for w in lowered.split() if len(w) > 3]
            if words:
                query_filter = Q()
                for w in words:
                    query_filter |= Q(business_name__icontains=w) | Q(about__icontains=w) | Q(city__icontains=w)
                profile_qs = profile_qs.filter(query_filter)

        profiles = list(profile_qs.order_by("-is_verified", "-rating", "-reviews_count")[:remaining])

        # Global fallback if still completely empty
        if not cards and not profiles:
            profiles = list(ServiceProviderProfile.objects.filter(is_active=True).order_by("-is_verified", "-rating")[:limit])

        for p in profiles:
            img_url = build_media_url(p.logo) if (p.logo and hasattr(p.logo, "url")) else ""
            price_str = f"From ₹{p.price_starting:,.0f} {p.price_unit}" if p.price_starting > 0 else "Quote on Request"
            cards.append({
                "id": p.id,
                "type": "provider_profile",
                "name": p.business_name,
                "category": p.get_category_display() if hasattr(p, "get_category_display") else p.category,
                "rating": float(p.rating),
                "reviews_count": p.reviews_count,
                "location": f"{p.city}",
                "pricing": price_str,
                "phone": p.phone,
                "is_verified": p.is_verified,
                "image_url": img_url,
                "url": f"/services/{p.id}",
            })

    cat_label = matched_category.replace("_", " ").title() if matched_category else "Home Services & Venues"
    if cards:
        reply = f"🛠️ Here are top-rated verified professionals and listings for **{cat_label}** in your area:"
    else:
        reply = f"No service providers found for that specific category yet. Here are our top-rated partners:"

    quick_replies = [
        {"label": "Electrician Services", "action": "search_services", "payload": {"query": "electrician"}},
        {"label": "Painting Services", "action": "search_services", "payload": {"query": "painter"}},
        {"label": "Mandap & Banquet Halls", "action": "search_services", "payload": {"query": "mandap banquet"}},
        {"label": "Interior Designers", "action": "search_services", "payload": {"query": "interior designer"}},
    ]

    return {
        "reply": reply,
        "providers": cards,
        "quick_replies": quick_replies,
    }
