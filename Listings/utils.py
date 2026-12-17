from datetime import timedelta
from django.utils import timezone
from django.db.models import Q


def calculate_end_of_day_expiry(base_dt, duration_days: int):
    """
    Given a base datetime (or timezone.now()), adds duration_days and sets the time to
    end of that day (23:59:59.999999) in the active project timezone (Asia/Kolkata).
    Ensures listings remain live through midnight of their final valid calendar day.
    """
    if not base_dt:
        base_dt = timezone.now()
    target_dt = base_dt + timedelta(days=int(duration_days))
    local_target = timezone.localtime(target_dt)
    eod_local = local_target.replace(hour=23, minute=59, second=59, microsecond=999999)
    return eod_local


# ==============================================================================
# BUYER SIDE CATEGORY DEFINITIONS & SYNONYM RESOLUTION
# ==============================================================================

# 1. Under "Buy" categories:
#    Flat, Villas, New Launch ("New Lunch"), Office Space, Shop,
#    Residential Plot, Commercial Plot, Agricultural Land, Farm Land, Industrial Plot
BUY_CATEGORIES = {
    "flat": ["Flat", "Flats", "Apartment", "Apartments"],
    "flats": ["Flat", "Flats", "Apartment", "Apartments"],
    "apartment": ["Flat", "Flats", "Apartment", "Apartments"],
    "apartments": ["Flat", "Flats", "Apartment", "Apartments"],
    "villas": ["Villa", "Villas", "Bungalow", "Row House"],
    "villa": ["Villa", "Villas", "Bungalow", "Row House"],
    "new lunch": ["New Launch", "New", "Under Construction", "Upcoming"],
    "new launch": ["New Launch", "New", "Under Construction", "Upcoming"],
    "new_launch": ["New Launch", "New", "Under Construction", "Upcoming"],
    "office space": ["Office Space", "Commercial Office", "Office", "IT Park", "Bare Shell Office"],
    "office": ["Office Space", "Commercial Office", "Office", "IT Park"],
    "commercial office": ["Office Space", "Commercial Office", "Office", "IT Park"],
    "shop": ["Shop", "Shops", "Retail Shop", "Retail Shops", "Showroom", "Commercial Shop"],
    "shops": ["Shop", "Shops", "Retail Shop", "Retail Shops", "Showroom", "Commercial Shop"],
    "residential plot": ["Residential Plot", "Residential Plots", "Residential Land", "Plot", "Plots", "Plotted Scheme"],
    "commercial plot": ["Commercial Plot", "Commercial Plots", "Commercial Land"],
    "agricultural land": ["Agricultural Land", "Agriculture Land", "Farm Land", "Farmland"],
    "agriculture land": ["Agricultural Land", "Agriculture Land", "Farm Land", "Farmland"],
    "farm land": ["Farm Land", "Farmland", "Farm House Land", "Agricultural Land"],
    "farmland": ["Farm Land", "Farmland", "Farm House Land", "Agricultural Land"],
    "industrial plot": ["Industrial Plot", "Industrial Plots", "Industrial Land"],
    "commercial": ["Commercial", "Commercial Office", "Office Space", "Shop", "Shops", "Retail Shop", "Showroom", "Warehouse", "Commercial Plot", "Commercial Land"],
    "commercials": ["Commercial", "Commercial Office", "Office Space", "Shop", "Shops", "Retail Shop", "Showroom", "Warehouse", "Commercial Plot", "Commercial Land"],
    "commercial space": ["Commercial", "Commercial Office", "Office Space", "Shop", "Warehouse"],
    "plotted scheme": ["Plotted Scheme", "Plot", "Plots", "Residential Plot", "Land"],
    "plotted": ["Plotted Scheme", "Plot", "Plots", "Residential Plot", "Land"],
    "township": ["Township", "Integrated Township", "Residential", "Apartment", "Villa"],
    "mixed use": ["Mixed Use", "Commercial", "Office Space", "Retail Shop", "Apartment"],
    "residential": ["Residential", "Apartment", "Flat", "Flats", "Villa", "Villas", "House", "Houses", "Builder Floor", "Plotted Scheme"],
    "plot": ["Plot", "Plots", "Residential Plot", "Commercial Plot", "Industrial Plot", "Land", "Plotted Scheme"],
    "plots": ["Plot", "Plots", "Residential Plot", "Commercial Plot", "Industrial Plot", "Land", "Plotted Scheme"],
    "land": ["Land", "Plot", "Plots", "Agricultural Land", "Residential Land", "Plotted Scheme"],
}

# 2. Under "Sell" / "Rent" categories:
#    Flats, Houses, Builder Floors, Villas, PG, Office Space, Shops,
#    Warehousing Space, Mandap, Convention Hall, Banquet Hall, Party Hall, Open Lawn
RENT_OR_SELL_CATEGORIES = {
    "flats": ["Flat", "Flats", "Apartment", "Apartments"],
    "flat": ["Flat", "Flats", "Apartment", "Apartments"],
    "houses": ["House", "Houses", "Independent House", "Independent Houses", "Villa", "Villas", "Bungalow", "Kothi"],
    "house": ["House", "Houses", "Independent House", "Independent Houses", "Villa", "Villas", "Bungalow", "Kothi"],
    "independent house": ["House", "Houses", "Independent House", "Independent Houses"],
    "builder floors": ["Builder Floor", "Builder Floors", "Builder Floore", "Builder Floores", "Independent Floor"],
    "builder floor": ["Builder Floor", "Builder Floors", "Builder Floore", "Builder Floores", "Independent Floor"],
    "builder floore": ["Builder Floor", "Builder Floors", "Builder Floore", "Builder Floores", "Independent Floor"],
    "villas": ["Villa", "Villas", "Bungalow", "Row House"],
    "villa": ["Villa", "Villas", "Bungalow", "Row House"],
    "pg": ["PG", "Paying Guest", "Co-Living", "Coliving", "Hostel"],
    "paying guest": ["PG", "Paying Guest", "Co-Living", "Coliving", "Hostel"],
    "co-living": ["PG", "Paying Guest", "Co-Living", "Coliving", "Hostel"],
    "coliving": ["PG", "Paying Guest", "Co-Living", "Coliving", "Hostel"],
    "office space": ["Office Space", "Commercial Office", "Office", "IT Park", "Bare Shell Office"],
    "office": ["Office Space", "Commercial Office", "Office", "IT Park"],
    "shops": ["Shop", "Shops", "Retail Shop", "Retail Shops", "Showroom", "Commercial Shop"],
    "shop": ["Shop", "Shops", "Retail Shop", "Retail Shops", "Showroom", "Commercial Shop"],
    "warehousing spac": ["Warehouse", "Warehousing Space", "Warehousing Spac", "Godown", "Storage"],
    "warehousing space": ["Warehouse", "Warehousing Space", "Warehousing Spac", "Godown", "Storage"],
    "warehouse": ["Warehouse", "Warehousing Space", "Warehousing Spac", "Godown", "Storage"],
    "mandap": ["Mandap", "mandap", "Kalyana Mandapam", "Wedding Mandap"],
    "convention hall": ["Convention Hall", "convention hall", "convention", "Convention Center"],
    "banquet hall": ["Banquet Hall", "banquet hall", "banquet", "Banquet"],
    "banquet": ["Banquet Hall", "banquet hall", "banquet", "Banquet"],
    "party hall": ["Party Hall", "party hall", "Party", "pirty-hall"],
    "open lawn": ["Open Lawn", "open lawn", "open-lawn", "lawn", "Lawn", "Party Lawn"],
    "lawn": ["Open Lawn", "open lawn", "open-lawn", "lawn", "Lawn", "Party Lawn"],
    "venue rentals": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
    "venue rental": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
    "venue_rentals": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
    "venue_rental": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
    "venues": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
    "venue": ["Mandap", "Convention Hall", "Banquet Hall", "Party Hall", "Open Lawn", "Venue / Hall Rental", "Venue", "Venues"],
}

# Combined dictionary
ALL_CATEGORY_MAP = {**BUY_CATEGORIES, **RENT_OR_SELL_CATEGORIES}

# Set of venue categories that can be queried from ServiceProvider if needed
VENUE_CATEGORIES = {
    "mandap", "convention hall", "convention", "convention_hall",
    "banquet hall", "banquet", "banquet_hall",
    "party hall", "party", "party_hall", "pirty-hall",
    "open lawn", "open-lawn", "lawn", "venue", "venues",
    "venue rentals", "venue rental", "venue_rentals", "venue_rental"
}


def first_non_empty_query_param(query_params, *keys):
    """Return the first non-empty query parameter value (joining multi-values with commas)."""
    for key in keys:
        raw_vals = [v.strip() for v in query_params.getlist(key) if str(v).strip()]
        if raw_vals:
            return ",".join(raw_vals)
    return None


def _split_filter_categories(category_str: str) -> list[str]:
    """Split comma-separated filter values into non-empty stripped tokens."""
    if not category_str:
        return []
    return [part.strip() for part in str(category_str).split(",") if part.strip()]


def _build_single_property_type_filter(category_str: str) -> Q:
    """Build a Q filter for a single PropertyListing category/type token."""
    raw_clean = str(category_str).strip().lower().replace("-", " ").replace("_", " ")
    clean = " ".join(raw_clean.split())

    # Special handling for "New Launch" / "New Lunch"
    if clean in ("new lunch", "new launch", "new_launch", "newlaunch"):
        return (
            Q(sale_type__iexact="New")
            | Q(possession_status__iexact="New Launch")
            | Q(possession_status__iexact="Under Construction")
            | Q(possession_status__iexact="Upcoming")
            | Q(listing_title__icontains="New Launch")
            | Q(property_age__in=["0-1 Year", "New", "Under Construction"])
        )

    synonyms = ALL_CATEGORY_MAP.get(clean)
    if synonyms:
        q_obj = Q()
        for syn in synonyms:
            q_obj |= Q(property_type__iexact=syn) | Q(property_type__icontains=syn)
        return q_obj

    # Direct fallback: test raw_val as well as space-separated clean
    raw_val = category_str.strip()
    return (
        Q(property_type__iexact=raw_val)
        | Q(property_type__icontains=raw_val)
        | Q(property_type__iexact=clean)
        | Q(property_type__icontains=clean)
    )


def build_property_type_filter(category_str: str) -> Q:
    """
    Constructs a robust Q filter for PropertyListing based on buyer category selection,
    handling comma-separated multi-selects, pluralization, hyphens/underscores,
    abbreviations, spelling variants (e.g. 'new lunch', 'builder floore'), and subcategories.
    """
    tokens = _split_filter_categories(category_str)
    if not tokens or any(t.lower() in ("all", "*") for t in tokens):
        return Q()

    combined = Q()
    for token in tokens:
        combined |= _build_single_property_type_filter(token)
    return combined


def build_listing_type_filter(listing_type_str: str) -> Q:
    """
    Normalizes 'buy', 'sale', 'sell', 'rent', 'lease' into database queries for PropertyListing.
    """
    if not listing_type_str or str(listing_type_str).strip().lower() in ("all", "*"):
        return Q()

    clean = str(listing_type_str).strip().lower()
    if clean in ("buy", "sale", "sell"):
        return Q(listing_type__iexact="Sale") | Q(listing_type__iexact="Buy") | Q(listing_type__iexact="Sell")
    elif clean in ("rent", "lease", "venue rentals", "venue rental", "venue_rentals", "venue_rental", "venues", "venue"):
        return Q(listing_type__iexact="Rent") | Q(listing_type__iexact="Lease")
    return Q(listing_type__iexact=clean)


def _build_single_builder_project_type_filter(category_str: str) -> Q:
    """Build a Q filter for a single BuilderProject category/type token."""
    raw_clean = str(category_str).strip().lower().replace("-", " ").replace("_", " ")
    clean = " ".join(raw_clean.split())

    # 1. Office Space / Commercial Office
    if clean in (
        "office space", "office", "offices", "office spaces",
        "commercial office", "commercial office space", "commercial offices",
        "it park", "bare shell office", "coworking", "co working"
    ):
        return (
            Q(project_type__iexact="Office Space")
            | Q(project_type__iexact="Commercial")
            | Q(project_name__icontains="Office")
            | Q(project_name__icontains="IT Park")
            | Q(description__icontains="Office Space")
        )

    # 2. Commercial (umbrella category covering Office Space, Shop, Warehouse, Commercial Land, Mixed Use)
    if clean in (
        "commercial", "commercials", "commercial space", "commercial spaces",
        "commercial property", "commercial properties", "commercial project", "commercial projects"
    ):
        return (
            Q(project_type__in=["Commercial", "Office Space", "Shop", "Warehouse", "Land", "Mixed Use"])
            | Q(project_name__icontains="Commercial")
            | Q(description__icontains="Commercial")
        )

    # 3. Shop / Retail / Showroom
    if clean in (
        "shop", "shops", "retail", "retail shop", "retail shops",
        "showroom", "showrooms", "commercial shop", "commercial shops"
    ):
        return (
            Q(project_type__iexact="Shop")
            | Q(project_type__iexact="Commercial")
            | Q(project_name__icontains="Shop")
            | Q(project_name__icontains="Retail")
            | Q(project_name__icontains="Showroom")
            | Q(description__icontains="Shop")
        )

    # 4. Warehouse / Storage / Godown / Industrial Shed
    if clean in (
        "warehouse", "warehouses", "warehousing space", "warehousing spac",
        "warehousing spaces", "godown", "godowns", "storage", "industrial shed"
    ):
        return (
            Q(project_type__iexact="Warehouse")
            | Q(project_type__iexact="Commercial")
            | Q(project_name__icontains="Warehouse")
            | Q(project_name__icontains="Godown")
            | Q(description__icontains="Warehouse")
        )

    # 5. Apartment / Flat
    if clean in (
        "flat", "flats", "apartment", "apartments", "multistorey apartment",
        "high rise", "highrise"
    ):
        return (
            Q(project_type__iexact="Apartment")
            | Q(project_name__icontains="Apartment")
            | Q(project_name__icontains="Flat")
        )

    # 6. Villa / House / Bungalow / Row House
    if clean in (
        "villa", "villas", "bungalow", "bungalows", "row house", "row houses",
        "house", "houses", "independent house", "independent houses", "kothi"
    ):
        return (
            Q(project_type__iexact="Villa")
            | Q(project_name__icontains="Villa")
            | Q(project_name__icontains="Bungalow")
            | Q(project_name__icontains="Row House")
        )

    # 7. Plotted Scheme / Plots / Residential Plot
    if clean in (
        "plotted scheme", "plotted", "plotted schemes", "plotted project",
        "plot", "plots", "residential plot", "residential plots",
        "residential land", "housing layout"
    ):
        return (
            Q(project_type__iexact="Plotted Scheme")
            | Q(project_type__iexact="Land")
            | Q(project_name__icontains="Plot")
            | Q(project_name__icontains="Plotted")
            | Q(description__icontains="Plotted Scheme")
            | Q(description__icontains="Plot")
        )

    # 8. Land / Farm Land / Agricultural / Industrial
    if clean in ("commercial plot", "commercial plots", "commercial land"):
        return (
            Q(project_type__iexact="Land")
            | Q(project_type__iexact="Commercial")
            | Q(project_name__icontains="Commercial Plot")
            | Q(description__icontains="Commercial Plot")
        )

    if clean in ("agricultural land", "agriculture land", "agri land"):
        return (
            Q(project_type__iexact="Land")
            | Q(project_name__icontains="Agricultural")
            | Q(description__icontains="Agricultural")
        )

    if clean in ("farm land", "farmland", "farm house land"):
        return (
            Q(project_type__iexact="Land")
            | Q(project_name__icontains="Farm")
            | Q(description__icontains="Farm")
        )

    if clean in ("industrial plot", "industrial land", "industrial plots"):
        return (
            Q(project_type__iexact="Land")
            | Q(project_type__iexact="Commercial")
            | Q(project_name__icontains="Industrial")
            | Q(description__icontains="Industrial")
        )

    if clean in ("land", "lands"):
        return (
            Q(project_type__iexact="Land")
            | Q(project_type__iexact="Plotted Scheme")
            | Q(project_name__icontains="Land")
            | Q(description__icontains="Land")
        )

    # 9. Mixed Use
    if clean in ("mixed use", "mixed", "mixed use development"):
        return (
            Q(project_type__iexact="Mixed Use")
            | Q(project_name__icontains="Mixed Use")
            | Q(description__icontains="Mixed Use")
        )

    # 10. Township
    if clean in ("township", "townships", "mega township", "integrated township"):
        return (
            Q(project_type__iexact="Township")
            | Q(project_name__icontains="Township")
            | Q(description__icontains="Township")
        )

    # 11. Residential
    if clean in (
        "residential", "residential project", "residential projects",
        "residential property", "residential properties"
    ):
        return (
            Q(project_type__in=["Residential", "Apartment", "Villa", "Plotted Scheme", "Township"])
            | Q(project_name__icontains="Residential")
            | Q(description__icontains="Residential")
        )

    # 12. New Launch
    if clean in ("new lunch", "new launch", "new_launch", "newlaunch"):
        return (
            Q(project_status__iexact="New Launch")
            | Q(project_status__iexact="Upcoming")
            | Q(project_status__iexact="Under Construction")
        )

    # If it's a venue or PG or builder floor, builder projects typically don't have them
    if clean in VENUE_CATEGORIES or clean in ("pg", "paying guest", "builder floor", "builder floors", "builder floore"):
        return Q(pk__in=[])

    # Direct fallback: check both original raw value and normalized space-separated value
    raw_val = category_str.strip()
    return (
        Q(project_type__iexact=raw_val)
        | Q(project_type__iexact=clean)
        | Q(project_name__icontains=raw_val)
        | Q(project_name__icontains=clean)
    )


def build_builder_project_type_filter(category_str: str) -> Q:
    """
    Translates buyer category strings into Q objects matching BuilderProject fields.
    Handles comma-separated multi-selects, hyphens, underscores, abbreviations, plurals,
    and canonical ProjectType choices without letting generic 'Residential' projects
    bleed into specific type queries like 'Villa' or 'Flat'.
    """
    tokens = _split_filter_categories(category_str)
    if not tokens or any(t.lower() in ("all", "*") for t in tokens):
        return Q()

    combined = Q()
    for token in tokens:
        combined |= _build_single_builder_project_type_filter(token)
    return combined


def build_builder_project_budget_filter(price_min=None, price_max=None) -> Q:
    """
    Build a Q filter for BuilderProject budget bounds, treating 0.00 as unset
    so projects with only `price` (or `min_price`/`max_price`) match accurately.
    """
    q = Q()
    if price_min is not None and str(price_min).strip() != "":
        try:
            p_min = float(price_min)
            q &= (
                Q(max_price__gt=0, max_price__gte=p_min)
                | Q(max_price__lte=0, min_price__gt=0, min_price__gte=p_min)
                | Q(max_price__lte=0, min_price__lte=0, price__gt=0, price__gte=p_min)
            )
        except (ValueError, TypeError):
            pass

    if price_max is not None and str(price_max).strip() != "":
        try:
            p_max = float(price_max)
            q &= (
                Q(min_price__gt=0, min_price__lte=p_max)
                | Q(min_price__lte=0, price__gt=0, price__lte=p_max)
                | Q(min_price__lte=0, price__lte=0, max_price__gt=0, max_price__lte=p_max)
            )
        except (ValueError, TypeError):
            pass

    return q


_AVAILABILITY_EMAIL_SALT = "listings-availability-check-email"
_PROJECT_AVAILABILITY_EMAIL_SALT = "builder-project-availability-check-email"


def _sign_availability_payload(payload: dict, salt: str) -> str:
    from urllib.parse import quote
    from django.core.signing import TimestampSigner

    return quote(TimestampSigner(salt=salt).sign_object(payload))


def _verify_availability_payload(token: str, id_key: str, expected_id: str, salt: str, max_age: int = 30 * 86400):
    from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

    if not token:
        return None
    try:
        payload = TimestampSigner(salt=salt).unsign_object(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict) or str(payload.get(id_key, "")) != str(expected_id):
        return None
    if str(payload.get("choice", "")).strip().lower() not in ("yes", "no"):
        return None
    return payload


def resolve_listing_portal_url(listing, owner_role: str = "") -> str:
    """Resolve the role-appropriate frontend portal path for a PropertyListing."""
    role = str(owner_role or "").upper()
    if role in ("BUILDER_AGENT", "AGENT"):
        if getattr(listing, "builder_project_id", None):
            return f"/builder-agent/project-units/{listing.listing_id}"
        return f"/builder-agent/properties/{listing.listing_id}"
    if role == "BUILDER":
        return f"/builder/properties/{listing.listing_id}"
    return f"/owner/properties/{listing.listing_id}"


def resolve_project_portal_url(project, builder_role: str = "") -> str:
    """Resolve the role-appropriate frontend portal path for a BuilderProject."""
    role = str(builder_role or "").upper()
    if role in ("BUILDER_AGENT", "AGENT"):
        return f"/builder-agent/projects/{project.project_id}"
    return f"/builder/projects/{project.project_id}"


def build_availability_email_action_url(
    listing_id: str,
    user_id: str,
    choice: str,
    base_url: str = "",
    endpoint_prefix: str = "listings",
) -> str:
    """Build a signed one-click URL for property availability Yes/No email links."""
    from django.conf import settings

    encoded = _sign_availability_payload(
        {"listing_id": str(listing_id), "user_id": str(user_id), "choice": str(choice).strip().lower()},
        salt=_AVAILABILITY_EMAIL_SALT,
    )
    root = (base_url or getattr(settings, "SITE_URL", "") or "").rstrip("/")
    prefix = (endpoint_prefix or "listings").strip("/")
    return f"{root}/api/{prefix}/properties/{listing_id}/availability-check-email-action/?token={encoded}"


def verify_availability_email_token(token: str, listing_id: str, max_age: int = 30 * 86400):
    """Verify a signed property availability email token."""
    return _verify_availability_payload(token, "listing_id", listing_id, salt=_AVAILABILITY_EMAIL_SALT, max_age=max_age)


def build_project_availability_email_action_url(
    project_id: str,
    user_id: str,
    choice: str,
    base_url: str = "",
    endpoint_prefix: str = "builder",
) -> str:
    """Build a signed one-click URL for BuilderProject 30-day Yes/No email links."""
    from django.conf import settings

    encoded = _sign_availability_payload(
        {"project_id": str(project_id), "user_id": str(user_id), "choice": str(choice).strip().lower()},
        salt=_PROJECT_AVAILABILITY_EMAIL_SALT,
    )
    root = (base_url or getattr(settings, "SITE_URL", "") or "").rstrip("/")
    prefix = (endpoint_prefix or "builder").strip("/")
    return f"{root}/api/{prefix}/projects/{project_id}/availability-check-email-action/?token={encoded}"


def verify_project_availability_email_token(token: str, project_id: str, max_age: int = 30 * 86400):
    """Verify a signed BuilderProject availability email token."""
    return _verify_availability_payload(token, "project_id", project_id, salt=_PROJECT_AVAILABILITY_EMAIL_SALT, max_age=max_age)


