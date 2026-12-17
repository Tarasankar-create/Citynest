import re
from decimal import Decimal
from django.db.models import Q
from Listings.models import PropertyListing
from Builder.models import BuilderProject
from .utils import build_media_url


def format_inr(amount):
    """Format numeric price into human-friendly Indian currency string."""
    try:
        val = float(amount)
        if val >= 10000000:
            cr = val / 10000000
            return f"₹{cr:.2f} Cr" if cr % 1 != 0 else f"₹{int(cr)} Cr"
        elif val >= 100000:
            lakh = val / 100000
            return f"₹{lakh:.2f} Lakh" if lakh % 1 != 0 else f"₹{int(lakh)} Lakh"
        elif val >= 1000:
            return f"₹{int(val):,}"
        return f"₹{int(val)}"
    except (ValueError, TypeError):
        return str(amount)


def extract_search_criteria(text):
    """
    Extracts search intent parameters from natural language user query.
    Returns dict with keys: bhk, listing_type, property_type, max_price, locality, city.
    """
    criteria = {
        "bhk": None,
        "listing_type": None,
        "property_type": None,
        "max_price": None,
        "min_price": None,
        "locality": None,
        "city": None,
    }
    lowered = text.lower()

    # 1. Detect BHK (e.g. "2 bhk", "3bhk", "1 bedroom", "4-bhk")
    bhk_match = re.search(r"(\d)\s*(?:bhk|bedroom|bed)", lowered)
    if bhk_match:
        criteria["bhk"] = bhk_match.group(1)

    # 2. Detect Listing Type (Rent vs Sale)
    if any(k in lowered for k in ["rent", "lease", "rental", "to-let", "pg"]):
        criteria["listing_type"] = "Rent"
    elif any(k in lowered for k in ["buy", "sale", "purchase", "resale"]):
        criteria["listing_type"] = "Sale"

    # 3. Detect Property Type
    if "villa" in lowered:
        criteria["property_type"] = "Villa"
    elif any(k in lowered for k in ["apartment", "flat"]):
        criteria["property_type"] = "Flat"
    elif any(k in lowered for k in ["commercial", "shop", "office", "showroom", "warehouse"]):
        criteria["property_type"] = "Commercial"
    elif any(k in lowered for k in ["plot", "land"]):
        criteria["property_type"] = "Plot"
    elif any(k in lowered for k in ["house", "duplex", "independent"]):
        criteria["property_type"] = "House"

    # 4. Detect Budget / Price
    # e.g. "under 50 lakhs", "below 1.2 cr", "under 25k", "budget 80L"
    cr_match = re.search(r"(?:under|below|budget|upto|within)?\s*(\d+(?:\.\d+)?)\s*(?:cr|crore|crores)", lowered)
    lakh_match = re.search(r"(?:under|below|budget|upto|within)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l)", lowered)
    k_match = re.search(r"(?:under|below|budget|upto|within)?\s*(\d+)\s*(?:k|thousand)", lowered)

    if cr_match:
        criteria["max_price"] = float(cr_match.group(1)) * 10000000
    elif lakh_match:
        criteria["max_price"] = float(lakh_match.group(1)) * 100000
    elif k_match:
        criteria["max_price"] = float(k_match.group(1)) * 1000

    # 5. Common localities in Bhubaneswar/Cuttack/Odisha
    known_localities = [
        "patia", "chandrasekharpur", "cs pur", "nayapalli", "saheed nagar", "sahid nagar",
        "khandagiri", "jaydev vihar", "jayadev vihar", "baramunda", "rasulgarh",
        "mancheswar", "infocity", "pahala", "tamando", "sundarpada", "jatni",
        "badagada", "dumduma", "bhubaneswar", "cuttack", "puri"
    ]
    for loc in known_localities:
        if loc in lowered:
            criteria["locality"] = loc.title()
            break

    return criteria


def search_properties(query_text, context=None, limit=4):
    """
    Searches active PropertyListing and BuilderProject based on query.
    Supports multi-turn search memory by merging with previous criteria from context.
    """
    context = context or {}
    lowered = query_text.lower() if query_text else ""

    # Check if user explicitly asked to reset/clear filters
    if any(w in lowered for w in ["clear filter", "reset filter", "start over", "new search", "clear search"]):
        prev_criteria = {}
    else:
        prev_criteria = context.get("last_search_criteria") or {}

    extracted = extract_search_criteria(query_text)
    criteria = {
        "bhk": extracted["bhk"] or prev_criteria.get("bhk"),
        "listing_type": extracted["listing_type"] or prev_criteria.get("listing_type"),
        "property_type": extracted["property_type"] or prev_criteria.get("property_type"),
        "max_price": extracted["max_price"] if extracted["max_price"] is not None else prev_criteria.get("max_price"),
        "min_price": extracted["min_price"] if extracted["min_price"] is not None else prev_criteria.get("min_price"),
        "locality": extracted["locality"] or prev_criteria.get("locality"),
        "city": extracted["city"] or prev_criteria.get("city"),
    }

    # Base queryset for verified/approved active listings
    qs = PropertyListing.objects.filter(is_active=True, moderation_status="approved")

    # Availability filter
    if hasattr(PropertyListing, "availability_status"):
        qs = qs.filter(availability_status="available")

    if criteria["listing_type"]:
        qs = qs.filter(listing_type__iexact=criteria["listing_type"])

    if criteria["property_type"]:
        qs = qs.filter(property_type__icontains=criteria["property_type"])

    if criteria["bhk"]:
        qs = qs.filter(Q(noof_bhk__icontains=criteria["bhk"]) | Q(listing_title__icontains=f"{criteria['bhk']} BHK"))

    if criteria["locality"]:
        qs = qs.filter(
            Q(locality__icontains=criteria["locality"]) |
            Q(full_address__icontains=criteria["locality"]) |
            Q(city__icontains=criteria["locality"])
        )

    if criteria["max_price"]:
        qs = qs.filter(property_price__lte=criteria["max_price"])

    results = list(qs.select_related("user_subscription").prefetch_related("media_files")[:limit])

    # If strict search returned nothing, relax criteria to still show relevant options
    is_relaxed = False
    if not results:
        relaxed_qs = PropertyListing.objects.filter(is_active=True, moderation_status="approved")
        if criteria["listing_type"]:
            relaxed_qs = relaxed_qs.filter(listing_type__iexact=criteria["listing_type"])
        if criteria["locality"]:
            relaxed_qs = relaxed_qs.filter(
                Q(locality__icontains=criteria["locality"]) | Q(city__icontains=criteria["locality"])
            )
        results = list(relaxed_qs.prefetch_related("media_files")[:limit])
        if results:
            is_relaxed = True

    # Also search BuilderProjects if searching for sale / new apartments
    project_cards = []
    if criteria["listing_type"] != "Rent":
        prj_qs = BuilderProject.objects.filter(is_active=True, moderation_status="approved")
        if criteria["locality"]:
            prj_qs = prj_qs.filter(
                Q(locality__icontains=criteria["locality"]) | Q(city__icontains=criteria["locality"])
            )
        if criteria["max_price"]:
            prj_qs = prj_qs.filter(min_price__lte=criteria["max_price"])

        for prj in prj_qs.prefetch_related("media_files")[:2]:
            prj_media = list(prj.media_files.all())
            cover = next((m for m in prj_media if getattr(m, "is_cover", False)), None) or (prj_media[0] if prj_media else None)
            img_url = build_media_url(cover.image) if (cover and hasattr(cover, "image")) else ""
            price_display = f"From {format_inr(prj.min_price)}" if prj.min_price > 0 else "Price on Request"
            project_cards.append({
                "id": prj.project_id,
                "type": "project",
                "title": prj.project_name,
                "subtitle": f"{prj.developer_name or 'Builder Project'} • {prj.project_type}",
                "price": price_display,
                "raw_price": float(prj.min_price or 0),
                "location": f"{prj.locality or ''}, {prj.city}".strip(", "),
                "badge": "RERA Approved" if prj.rera_approved else "New Launch",
                "image_url": img_url,
                "url": f"/projects/{prj.slug or prj.project_id}",
            })

    # Format property listings cards
    cards = []
    for prop in results:
        prop_media = list(prop.media_files.all())
        media = prop_media[0] if prop_media else None
        img_url = build_media_url(media.image) if (media and hasattr(media, "image")) else ""
        
        specs = []
        if prop.noof_bhk:
            specs.append(f"{prop.noof_bhk} BHK")
        if prop.property_type:
            specs.append(prop.property_type)
        if getattr(prop, "carpet_area", None):
            area_str = str(prop.carpet_area).strip()
            specs.append(f"{area_str} sq.ft" if "sq" not in area_str.lower() else area_str)
        if getattr(prop, "furnishing", None):
            specs.append(str(prop.furnishing).strip())

        subtitle = " • ".join(specs) if specs else f"{prop.property_type} for {prop.listing_type}"
        badge = "Verified" if prop.verification_status == "verified" else ("Featured" if prop.is_featured else None)

        cards.append({
            "id": prop.listing_id,
            "type": "property",
            "title": prop.listing_title,
            "subtitle": subtitle,
            "listing_type": prop.listing_type,
            "price": format_inr(prop.property_price),
            "raw_price": float(prop.property_price or 0),
            "carpet_area": getattr(prop, "carpet_area", "") or "",
            "furnishing": getattr(prop, "furnishing", "") or "",
            "possession_status": getattr(prop, "possession_status", "") or "",
            "location": f"{prop.locality or ''}, {prop.city}".strip(", "),
            "badge": badge,
            "image_url": img_url,
            "url": f"/property/{prop.listing_id}",
        })

    all_cards = cards + project_cards

    # Build human summary response
    total = len(all_cards)
    if total > 0:
        if is_relaxed:
            summary = f"I couldn't find an exact match for all your filters, but here are {total} similar properties you might love:"
        else:
            summary = f"I found {total} verified properties matching your requirements:"
    else:
        summary = "I couldn't find any properties matching that exact criteria right now. Would you like me to notify you when new listings are added, or try a nearby locality?"

    quick_replies = []
    if all_cards:
        first = all_cards[0]
        quick_replies.append({"label": f"Book Site Visit for {first['title'][:20]}...", "action": "book_visit", "payload": {"id": first["id"]}})
        quick_replies.append({"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {"price": first.get("raw_price", 5000000)}})
    quick_replies.append({"label": "Check Locality Price Trends", "action": "check_trends", "payload": {"locality": criteria.get("locality") or "Patia"}})

    return {
        "properties": all_cards,
        "criteria": {k: v for k, v in criteria.items() if v is not None},
        "summary": summary,
        "quick_replies": quick_replies,
    }
