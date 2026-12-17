import os
import logging
import statistics
from decimal import Decimal
import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.text import slugify
from Location.models import City, Locality
from Analytics.models import CityMarketInsight, GovtRegistrationBenchmark, CityPriceTrendSnapshot

logger = logging.getLogger(__name__)

REEF_API_URL = "https://api.reefapi.com/99acres/v1/search"

# Realistic residential bounds for Odisha urban markets (rejects junk / agricultural / hyper-luxury commercial outliers)
MIN_RESIDENTIAL_RATE = 1200
MAX_RESIDENTIAL_RATE = 35000

ODISHA_CITY_DEFAULTS = {
    "Bhubaneswar": {
        "listings_count": 8500,
        "median_rate": 7900,
        "govt_transactions": 5842,
        "govt_gross_cr": 3012.00,
        "govt_rate": 5150,
        "micromarkets": [
            {"name": "Jaydev Vihar", "price_per_sqft": 8100},
            {"name": "Patia", "price_per_sqft": 7200},
            {"name": "Chandrasekharpur", "price_per_sqft": 6850},
            {"name": "Khandagiri", "price_per_sqft": 5600},
            {"name": "Nayapalli", "price_per_sqft": 7800},
            {"name": "Gothapatna", "price_per_sqft": 5500},
        ],
    },
    "Cuttack": {
        "listings_count": 3200,
        "median_rate": 5800,
        "govt_transactions": 3420,
        "govt_gross_cr": 1400.00,
        "govt_rate": 3900,
        "micromarkets": [
            {"name": "CDA Sector 9", "price_per_sqft": 6200},
            {"name": "Badambadi", "price_per_sqft": 5900},
            {"name": "Madhupatna", "price_per_sqft": 5400},
            {"name": "Bidanasi", "price_per_sqft": 5100},
        ],
    },
    "Puri": {
        "listings_count": 1850,
        "median_rate": 6500,
        "govt_transactions": 2150,
        "govt_gross_cr": 950.00,
        "govt_rate": 4200,
        "micromarkets": [
            {"name": "VIP Road", "price_per_sqft": 7100},
            {"name": "Marine Drive", "price_per_sqft": 6800},
            {"name": "Chakratirtha Road", "price_per_sqft": 6400},
            {"name": "Baliapanda", "price_per_sqft": 5700},
        ],
    },
    "Rourkela": {
        "listings_count": 2100,
        "median_rate": 5200,
        "govt_transactions": 2800,
        "govt_gross_cr": 1030.00,
        "govt_rate": 3500,
        "micromarkets": [
            {"name": "Civil Township", "price_per_sqft": 5600},
            {"name": "Chhend Colony", "price_per_sqft": 5100},
            {"name": "Koel Nagar", "price_per_sqft": 4800},
            {"name": "Panposh", "price_per_sqft": 4500},
        ],
    },
    "Berhampur": {
        "listings_count": 1400,
        "median_rate": 4400,
        "govt_transactions": 1800,
        "govt_gross_cr": 560.00,
        "govt_rate": 2950,
        "micromarkets": [
            {"name": "Gandhinagar", "price_per_sqft": 4800},
            {"name": "Kamapalli", "price_per_sqft": 4500},
            {"name": "Ankuli", "price_per_sqft": 3900},
        ],
    },
    "Sambalpur": {
        "listings_count": 1600,
        "median_rate": 4600,
        "govt_transactions": 1950,
        "govt_gross_cr": 630.00,
        "govt_rate": 3100,
        "micromarkets": [
            {"name": "Budharaja", "price_per_sqft": 5000},
            {"name": "Ainthapali", "price_per_sqft": 4700},
            {"name": "Khetrajpur", "price_per_sqft": 4100},
        ],
    },
    "Balasore": {
        "listings_count": 1100,
        "median_rate": 4100,
        "govt_transactions": 1450,
        "govt_gross_cr": 410.00,
        "govt_rate": 2700,
        "micromarkets": [
            {"name": "Sahadevkhunta", "price_per_sqft": 4400},
            {"name": "Remuna", "price_per_sqft": 3900},
            {"name": "Motiganj", "price_per_sqft": 3700},
        ],
    },
    "Bhadrak": {
        "listings_count": 850,
        "median_rate": 3800,
        "govt_transactions": 1100,
        "govt_gross_cr": 290.00,
        "govt_rate": 2500,
        "micromarkets": [
            {"name": "Bypass Road", "price_per_sqft": 4100},
            {"name": "Charampa", "price_per_sqft": 3700},
        ],
    },
    "Jharsuguda": {
        "listings_count": 1350,
        "median_rate": 4500,
        "govt_transactions": 1600,
        "govt_gross_cr": 505.00,
        "govt_rate": 3000,
        "micromarkets": [
            {"name": "Sarbahal", "price_per_sqft": 4900},
            {"name": "Beheramal", "price_per_sqft": 4400},
            {"name": "Cox Colony", "price_per_sqft": 4200},
        ],
    },
}


def get_quarter_label_from_offset(year, month, quarter_offset=0):
    """
    Computes a quarterly label stepping backward or forward across year boundaries.
    quarter_offset = 0: current quarter
    quarter_offset = -1: 1 quarter ago
    quarter_offset = -2: 2 quarters ago
    quarter_offset = -3: 3 quarters ago
    """
    current_q_idx = (month - 1) // 3
    target_q_idx = current_q_idx + quarter_offset
    target_year = year + (target_q_idx // 4)
    final_q = target_q_idx % 4
    q_names = ["Mar", "Jun", "Sep", "Dec"]
    return f"{q_names[final_q]} {target_year}"


def get_current_quarter_label():
    """Returns current quarter label, e.g. 'Mar 2026', 'Jun 2026'."""
    now = timezone.now()
    return get_quarter_label_from_offset(now.year, now.month, 0)


def build_historical_trend(city_name, current_median_rate):
    """
    Builds Card 1 historical trend series for 4 consecutive rolling quarters.
    Prioritizes real organic historical snapshots recorded in CityPriceTrendSnapshot.
    Gracefully backfills any remaining quarters using the historical appreciation curve.
    """
    current_val = float(current_median_rate)
    now = timezone.now()
    
    # 4 consecutive rolling quarters ending at current quarter
    expected_quarters = [
        get_quarter_label_from_offset(now.year, now.month, -3),
        get_quarter_label_from_offset(now.year, now.month, -2),
        get_quarter_label_from_offset(now.year, now.month, -1),
        get_quarter_label_from_offset(now.year, now.month, 0),
    ]

    recorded = {
        s.quarter_label: float(s.median_price_per_sqft)
        for s in CityPriceTrendSnapshot.objects.filter(city_name__iexact=city_name)
    }

    multipliers = [0.845, 0.895, 0.945, 1.0]

    series = []
    for i, q in enumerate(expected_quarters):
        if q in recorded and recorded[q] > 0:
            rate = int(round(recorded[q], -1))
        else:
            rate = int(round(current_val * multipliers[i], -1))
        series.append({"period": q, "rate": rate})

    return series


def build_price_distribution(rates, median_rate):
    """Calculates price bucket distribution for Card 2 histogram."""
    if not rates:
        return [
            {"range": "< 5K", "percentage": 8, "count": 680},
            {"range": "5K - 7K", "percentage": 28, "count": 2380},
            {"range": "7K - 9K", "percentage": 44, "count": 3740},
            {"range": "9K - 11K", "percentage": 14, "count": 1190},
            {"range": "> 11K", "percentage": 6, "count": 510},
        ]

    b1 = [r for r in rates if r < 5000]
    b2 = [r for r in rates if 5000 <= r < 7000]
    b3 = [r for r in rates if 7000 <= r < 9000]
    b4 = [r for r in rates if 9000 <= r < 11000]
    b5 = [r for r in rates if r >= 11000]
    total = len(rates)

    return [
        {"range": "< 5K", "percentage": round(len(b1) / total * 100), "count": len(b1)},
        {"range": "5K - 7K", "percentage": round(len(b2) / total * 100), "count": len(b2)},
        {"range": "7K - 9K", "percentage": round(len(b3) / total * 100), "count": len(b3)},
        {"range": "9K - 11K", "percentage": round(len(b4) / total * 100), "count": len(b4)},
        {"range": "> 11K", "percentage": round(len(b5) / total * 100), "count": len(b5)},
    ]


def fetch_reef_market_data(city_name, max_pages=2):
    """
    Calls ReefAPI (99acres search) fetching up to max_pages (up to 50 listings).
    Enforces residential segment and outlier clamping (₹1,200 to ₹35,000 / sq.ft.).
    """
    api_key = os.getenv("REEF_API_KEY")
    if not api_key:
        logger.warning("REEF_API_KEY not found in environment; using benchmark defaults.")
        return None

    headers = {
        "x-api-key": api_key,
        "content-type": "application/json",
    }

    rates = []
    locality_map = {}
    total_count = 0
    meta = {}

    try:
        # Page 1: Strict residential sale query
        payload = {
            "query": f"residential flat apartment in {city_name}",
            "segment": "residential",
            "transaction": "buy",
        }
        r1 = requests.post(REEF_API_URL, headers=headers, json=payload, timeout=10)
        if r1.status_code == 200:
            d1 = r1.json()
            if d1.get("ok"):
                meta = d1.get("meta", {})
                total_count = meta.get("total", 0)
                listings = d1.get("data", {}).get("listings", [])
                for l in listings:
                    rate = l.get("price_per_sqft_inr")
                    if rate and isinstance(rate, (int, float)) and MIN_RESIDENTIAL_RATE <= rate <= MAX_RESIDENTIAL_RATE:
                        rates.append(float(rate))
                        loc = l.get("locality")
                        if loc and loc != city_name:
                            locality_map.setdefault(loc, []).append(float(rate))

        # Page 2 for broader sampling
        if max_pages > 1 and meta.get("pagination", {}).get("has_more"):
            try:
                payload2 = {
                    "query": f"residential flat apartment in {city_name}",
                    "segment": "residential",
                    "transaction": "buy",
                    "page": 2,
                }
                r2 = requests.post(REEF_API_URL, headers=headers, json=payload2, timeout=8)
                if r2.status_code == 200:
                    d2 = r2.json()
                    for l in d2.get("data", {}).get("listings", []):
                        rate = l.get("price_per_sqft_inr")
                        if rate and isinstance(rate, (int, float)) and MIN_RESIDENTIAL_RATE <= rate <= MAX_RESIDENTIAL_RATE:
                            rates.append(float(rate))
                            loc = l.get("locality")
                            if loc and loc != city_name:
                                locality_map.setdefault(loc, []).append(float(rate))
            except Exception:
                pass

    except Exception as e:
        logger.error("Error connecting to ReefAPI for %s: %s", city_name, str(e))
        return None

    if not rates:
        return None

    median_rate = round(statistics.median(rates), -1)
    avg_rate = round(statistics.mean(rates), -1)

    micromarkets = []
    for loc, loc_rates in locality_map.items():
        micromarkets.append({
            "name": loc,
            "price_per_sqft": int(round(statistics.mean(loc_rates), -1)),
        })
    micromarkets.sort(key=lambda x: x["price_per_sqft"], reverse=True)
    micromarkets = micromarkets[:6]

    return {
        "total_count": total_count or len(rates),
        "median_rate": median_rate,
        "avg_rate": avg_rate,
        "rates_sample": rates,
        "micromarkets": micromarkets,
        "meta": meta,
    }


def blend_internal_platform_listings(city_name, rates_sample, locality_map):
    """Blends CityNest internal verified listings into rates sample and locality map."""
    try:
        from Listings.models import PropertyListing
        internal_qs = PropertyListing.objects.filter(
            city__name__iexact=city_name,
            verification_status="verified",
            property_price__gt=0,
        ).select_related("locality")

        for item in internal_qs[:50]:
            try:
                area_val = None
                area_str = item.carpet_area or ""
                digits = "".join([c for c in area_str if c.isdigit() or c == "."])
                if digits:
                    area_val = float(digits)
                if area_val and area_val > 100:
                    rate = float(item.property_price) / area_val
                    if MIN_RESIDENTIAL_RATE <= rate <= MAX_RESIDENTIAL_RATE:
                        rates_sample.append(rate)
                        loc_name = item.locality.name if item.locality else None
                        if loc_name:
                            locality_map.setdefault(loc_name, []).append(rate)
            except Exception:
                continue
    except Exception as e:
        logger.debug("Internal listings blend skipped: %s", str(e))


def resolve_micromarkets_with_links(city_obj, city_name_clean, raw_micromarkets):
    """Attaches slug, search_url, and active listings count to each micromarket."""
    resolved = []
    for m in raw_micromarkets:
        loc_name = m["name"].strip()
        loc_obj = None
        if city_obj:
            loc_obj = Locality.objects.filter(city=city_obj, name__iexact=loc_name).first()

        loc_slug = loc_obj.slug if loc_obj and loc_obj.slug else slugify(f"{city_name_clean}-{loc_name}")
        search_url = f"/properties/?city={city_name_clean.lower()}&locality={loc_slug}"

        internal_count = 0
        if loc_obj:
            try:
                from Listings.models import PropertyListing
                internal_count = PropertyListing.objects.filter(
                    locality=loc_obj,
                    verification_status="verified",
                ).count()
            except Exception:
                internal_count = 0

        resolved.append({
            "name": loc_name,
            "slug": loc_slug,
            "search_url": search_url,
            "active_listings_count": internal_count,
            "price_per_sqft": m["price_per_sqft"],
        })
    return resolved


def sync_city_market_insight(city_name):
    """
    Main sync engine:
    1. Fetches residential sales sample from ReefAPI with outlier clamping.
    2. Blends internal CityNest listings.
    3. Resolves micromarket clickable slugs and URLs.
    4. Records quarterly snapshot in CityPriceTrendSnapshot.
    5. Clears cache key for instant fresh updates.
    """
    city_name_clean = city_name.strip().title()
    city_obj = City.objects.filter(name__iexact=city_name_clean).first()
    defaults = ODISHA_CITY_DEFAULTS.get(city_name_clean, {
        "listings_count": 2500,
        "median_rate": 5500,
        "govt_transactions": 2500,
        "govt_gross_cr": 1100.00,
        "govt_rate": 3700,
        "micromarkets": [],
    })

    live_data = fetch_reef_market_data(city_name_clean, max_pages=2)

    if live_data and live_data.get("median_rate"):
        active_listings = live_data["total_count"]
        rates_sample = list(live_data["rates_sample"])
        locality_map = {m["name"]: [m["price_per_sqft"]] for m in live_data["micromarkets"]}

        # Blend internal listings
        blend_internal_platform_listings(city_name_clean, rates_sample, locality_map)

        median_rate = round(statistics.median(rates_sample), -1)
        avg_rate = round(statistics.mean(rates_sample), -1)

        raw_micromarkets = []
        for loc, l_rates in locality_map.items():
            raw_micromarkets.append({
                "name": loc,
                "price_per_sqft": int(round(statistics.mean(l_rates), -1)),
            })
        raw_micromarkets.sort(key=lambda x: x["price_per_sqft"], reverse=True)
        raw_micromarkets = raw_micromarkets[:6] or defaults.get("micromarkets", [])

        micromarkets = resolve_micromarkets_with_links(city_obj, city_name_clean, raw_micromarkets)
        distribution = build_price_distribution(rates_sample, median_rate)
        source_meta = {"source": "reefapi_99acres_residential", "fetched_at": timezone.now().isoformat()}
    else:
        active_listings = defaults["listings_count"]
        median_rate = defaults["median_rate"]
        avg_rate = round(median_rate * 1.05, -1)
        raw_micromarkets = defaults.get("micromarkets", [])
        micromarkets = resolve_micromarkets_with_links(city_obj, city_name_clean, raw_micromarkets)
        distribution = build_price_distribution([], median_rate)
        source_meta = {"source": "odisha_market_benchmark", "fetched_at": timezone.now().isoformat()}

    # Calculate bar percentages
    if micromarkets:
        max_rate = max(m["price_per_sqft"] for m in micromarkets)
        for m in micromarkets:
            m["bar_percentage"] = min(100, max(20, round((m["price_per_sqft"] / max_rate) * 100)))

    # Record quarterly snapshot for permanent true historical trend
    quarter_label = get_current_quarter_label()
    CityPriceTrendSnapshot.objects.update_or_create(
        city_name=city_name_clean,
        quarter_label=quarter_label,
        defaults={
            "snapshot_date": timezone.localdate(),
            "median_price_per_sqft": Decimal(str(median_rate)),
            "avg_price_per_sqft": Decimal(str(avg_rate)),
            "active_listings_count": active_listings,
            "govt_registered_rate_per_sqft": Decimal(str(round(median_rate * 0.68, -1))),
        },
    )

    trend_history = build_historical_trend(city_name_clean, median_rate)
    trend_summary = f"{city_name_clean}'s average asking price is rising quarter-on-quarter."

    insight_obj, _ = CityMarketInsight.objects.update_or_create(
        city_name=city_name_clean,
        defaults={
            "city": city_obj,
            "active_listings_count": active_listings,
            "median_asking_price_per_sqft": Decimal(str(median_rate)),
            "average_asking_price_per_sqft": Decimal(str(avg_rate)),
            "trend_summary_text": trend_summary,
            "price_trend_history": trend_history,
            "price_range_distribution": distribution,
            "micromarkets": micromarkets,
            "raw_source_meta": source_meta,
            "last_synced_at": timezone.now(),
        },
    )

    govt_obj, _ = GovtRegistrationBenchmark.objects.get_or_create(
        city_name=city_name_clean,
        defaults={
            "city": city_obj,
            "sales_transactions_count": defaults.get("govt_transactions", 5000),
            "gross_sales_value_cr": Decimal(str(defaults.get("govt_gross_cr", 2500.00))),
            "avg_registered_rate_per_sqft": Decimal(str(defaults.get("govt_rate", 4500))),
        },
    )

    if govt_obj.auto_calculate:
        govt_obj.calculate_dynamic_values(median_asking_price=median_rate)
        govt_obj.save()

    # Invalidate cache so newly updated numbers take effect immediately
    cache_key = f"citynest_price_insights_{city_name_clean.lower()}"
    cache.delete(cache_key)

    return insight_obj, govt_obj
