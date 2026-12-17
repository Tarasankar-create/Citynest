import calendar
import logging
import threading
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Q, Case, When, Value, IntegerField
from django.utils import timezone

from .models import BannerCampaign, BannerPlacement, BannerQueueStatus

logger = logging.getLogger(__name__)

MAX_HOME_PAGE_ACTIVE_SLOTS = 6
CHECKOUT_HOLD_DURATION_SECONDS = 900  # 15 minutes checkout hold window
HOLDS_CACHE_KEY = "banner_active_checkout_holds_registry"
_holds_mutex = threading.RLock()



def get_max_active_banner_slots():
    """
    Dynamically loads the maximum active banner slot limit configured by Admin
    in ListingLifecycleConfig. Defaults to 6 if unconfigured or error occurs.
    """
    try:
        from Listings.models import ListingLifecycleConfig
        return ListingLifecycleConfig.get_config().max_banner_slots or 6
    except Exception:
        return 6


def get_banner_capacity_status(placement=BannerPlacement.HOMEPAGE_HERO, city=None, locality=None, target_date=None):
    """
    Returns real-time capacity and occupancy status of the banner section.
    Optionally evaluates future capacity and reservation density if target_date is provided.
    """
    today = timezone.localdate()
    max_slots = get_max_active_banner_slots()
    active_qs = BannerCampaign.objects.filter(
        placement=placement,
        queue_status=BannerQueueStatus.ACTIVE,
        is_active=True,
        end_date__gte=today,
    )
    if _normalize_city_bucket(city):
        active_qs = active_qs.filter(
            Q(target_city__iexact=city)
            | Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
    if locality and locality.strip():
        active_qs = active_qs.filter(
            Q(target_locality__iexact=locality.strip()) | Q(target_locality="") | Q(target_locality__isnull=True)
        )

    current_active_count = active_qs.count()
    effective_live_count = min(current_active_count, max_slots)
    empty_slots = max(0, max_slots - current_active_count)
    result = {
        "max_slots": max_slots,
        "maxSlots": max_slots,
        "active_banners_count": effective_live_count,
        "activeBannersCount": effective_live_count,
        "live_slots": effective_live_count,
        "liveSlots": effective_live_count,
        "occupied_slots": effective_live_count,
        "occupiedSlots": effective_live_count,
        "slots_live": effective_live_count,
        "slotsLive": effective_live_count,
        "live_count": effective_live_count,
        "liveCount": effective_live_count,
        "is_full": current_active_count >= max_slots,
        "isFull": current_active_count >= max_slots,
        "available_slots": empty_slots,
        "availableSlots": empty_slots,
        "empty_slots": empty_slots,
        "emptySlots": empty_slots,
        "min_allowed_slots": effective_live_count,
        "minAllowedSlots": effective_live_count,
        "can_decrease_slots": empty_slots > 0,
        "canDecreaseSlots": empty_slots > 0,
        "max_decrease_allowed": empty_slots,
        "maxDecreaseAllowed": empty_slots,
        "can_increase_slots": True,
        "canIncreaseSlots": True,
    }

    if target_date:
        if isinstance(target_date, str):
            try:
                from datetime import date
                target_date = date.fromisoformat(target_date)
            except (ValueError, TypeError):
                target_date = None

        if target_date and target_date > today:
            future_qs = BannerCampaign.objects.filter(
                placement=placement,
                is_active=True,
                start_date__lte=target_date,
                end_date__gte=target_date,
            )
            if _normalize_city_bucket(city):
                future_qs = future_qs.filter(
                    Q(target_city__iexact=city)
                    | Q(target_city__iexact="All Cities")
                    | Q(target_city__iexact="All")
                    | Q(target_city="")
                    | Q(target_city__isnull=True)
                )
            if locality and locality.strip():
                future_qs = future_qs.filter(
                    Q(target_locality__iexact=locality.strip()) | Q(target_locality="") | Q(target_locality__isnull=True)
                )
            future_count = future_qs.count()
            result["target_date"] = target_date.isoformat()
            result["target_date_density"] = {
                "date": target_date.isoformat(),
                "scheduled_count": future_count,
                "is_full_on_date": future_count >= max_slots,
                "available_slots_on_date": max(0, max_slots - future_count),
            }
            result["targetDateDensity"] = result["target_date_density"]

    return result


def _get_cleaned_active_holds():
    """Returns currently valid checkout holds, purging expired ones from cache."""
    now_ts = timezone.now().timestamp()
    raw_holds = cache.get(HOLDS_CACHE_KEY) or []
    valid_holds = []
    has_expired = False
    for h in raw_holds:
        if h.get("expires_at", 0) > now_ts:
            valid_holds.append(h)
        else:
            has_expired = True
    if has_expired or len(valid_holds) != len(raw_holds):
        cache.set(HOLDS_CACHE_KEY, valid_holds, timeout=CHECKOUT_HOLD_DURATION_SECONDS * 2)
    return valid_holds


def get_active_checkout_holds_for_date(target_date, placement=BannerPlacement.HOMEPAGE_HERO, city=None, exclude_request_id=None):
    """Counts active 15-minute checkout holds covering target_date."""
    if isinstance(target_date, str):
        try:
            target_date = date.fromisoformat(target_date)
        except (ValueError, TypeError):
            return 0

    holds = _get_cleaned_active_holds()
    count = 0
    for h in holds:
        if exclude_request_id and str(h.get("request_id")) == str(exclude_request_id):
            continue
        if h.get("placement") and h["placement"] != placement:
            continue
        if _normalize_city_bucket(city):
            h_city = _normalize_city_bucket(h.get("city"))
            if h_city and h_city != _normalize_city_bucket(city):
                continue
        try:
            s = date.fromisoformat(h["start_date"])
            e = date.fromisoformat(h["end_date"])
            if s <= target_date <= e:
                count += 1
        except Exception:
            continue
    return count


def acquire_slot_checkout_hold(
    request_id,
    user_id=None,
    start_date=None,
    duration_days=30,
    placement=BannerPlacement.HOMEPAGE_HERO,
    city=None,
    locality=None,
    timeout_seconds=CHECKOUT_HOLD_DURATION_SECONDS,
):
    """
    Acquires a 15-minute checkout lock for a user during payment processing.
    Ensures that another advertiser cannot purchase the last remaining slot
    while this user is on the payment screen.
    """
    if isinstance(start_date, str):
        try:
            start_date = date.fromisoformat(start_date)
        except (ValueError, TypeError):
            return {"success": False, "error": "Invalid start_date format."}
    if not start_date:
        start_date = timezone.localdate()

    duration = max(1, int(duration_days or 30))
    end_date = start_date + timedelta(days=duration - 1)

    # Validate slot availability for all days in range (excluding any prior hold for this same request_id)
    validation = validate_continuous_slot_availability(
        start_date=start_date,
        duration_days=duration,
        placement=placement,
        city=city,
        locality=locality,
        exclude_request_id=request_id,
    )
    if not validation.get("is_available"):
        return {
            "success": False,
            "error": validation.get("message", "Requested date range is currently full."),
            "validation": validation,
        }

    now_ts = timezone.now().timestamp()
    expires_at = now_ts + timeout_seconds

    with _holds_mutex:
        holds = _get_cleaned_active_holds()
        # Replace existing hold for this request if present
        holds = [h for h in holds if str(h.get("request_id")) != str(request_id)]
        new_hold = {
            "request_id": str(request_id),
            "user_id": str(user_id) if user_id else "",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "duration_days": duration,
            "placement": placement,
            "city": city or "All Cities",
            "locality": locality or "",
            "acquired_at": now_ts,
            "expires_at": expires_at,
        }
        holds.append(new_hold)
        cache.set(HOLDS_CACHE_KEY, holds, timeout=CHECKOUT_HOLD_DURATION_SECONDS * 2)

    return {
        "success": True,
        "request_id": str(request_id),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "duration_days": duration,
        "expires_in_seconds": timeout_seconds,
        "expires_at": datetime.fromtimestamp(expires_at, tz=dt_timezone.utc).isoformat(),
    }


def release_slot_checkout_hold(request_id):
    """Releases temporary checkout hold upon payment completion or cancellation."""
    if not request_id:
        return False
    with _holds_mutex:
        raw_holds = cache.get(HOLDS_CACHE_KEY) or []
        updated_holds = [h for h in raw_holds if str(h.get("request_id")) != str(request_id)]
        if len(updated_holds) != len(raw_holds):
            cache.set(HOLDS_CACHE_KEY, updated_holds, timeout=CHECKOUT_HOLD_DURATION_SECONDS * 2)
            return True
        return False


def _normalize_city_bucket(city_val):
    cleaned = (city_val or "").strip().lower()
    if cleaned in ("all cities", "all", ""):
        return ""
    return cleaned


def _count_holds_for_date(active_holds, target_d, city=None):
    """Counts checkout holds covering target_d, separating per-city holds when city is All Cities."""
    city_norm = _normalize_city_bucket(city)
    if city_norm:
        return sum(1 for s, e, _ in active_holds if s <= target_d <= e)
    all_cities_holds = sum(1 for s, e, hc in active_holds if s <= target_d <= e and not hc)
    local_holds = {}
    for s, e, hc in active_holds:
        if s <= target_d <= e and hc:
            local_holds[hc] = local_holds.get(hc, 0) + 1
    return all_cities_holds + (max(local_holds.values()) if local_holds else 0)


def get_calendar_month_availability(
    year=None,
    month=None,
    placement=BannerPlacement.HOMEPAGE_HERO,
    city=None,
    locality=None,
    duration_days=None,
    exclude_request_id=None,
):
    """
    Computes real-time day-by-day slot availability for a specified month.
    Used by the front-end calendar to block fully occupied dates (red) and unblock available dates (green).
    Dynamically respects max_banner_slots configured by Admin in ListingLifecycleConfig.
    """
    today = timezone.localdate()
    if year is None or month is None:
        year = today.year
        month = today.month
    else:
        year = int(year)
        month = int(month)

    max_slots = get_max_active_banner_slots()
    _, num_days = calendar.monthrange(year, month)
    first_date = date(year, month, 1)
    last_date = date(year, month, num_days)

    # Query active/pre-scheduled banner campaigns overlapping this month
    campaigns_qs = BannerCampaign.objects.filter(
        placement=placement,
        is_active=True,
        queue_status__in=[BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED],
        start_date__lte=last_date,
        end_date__gte=first_date,
    )
    if _normalize_city_bucket(city):
        campaigns_qs = campaigns_qs.filter(
            Q(target_city__iexact=city)
            | Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
    if locality and locality.strip():
        campaigns_qs = campaigns_qs.filter(
            Q(target_locality__iexact=locality.strip()) | Q(target_locality="") | Q(target_locality__isnull=True)
        )

    campaigns = list(campaigns_qs.values("id", "start_date", "end_date", "target_city", "target_locality"))

    cleaned_holds = _get_cleaned_active_holds()
    active_holds = []
    for h in cleaned_holds:
        if exclude_request_id and str(h.get("request_id")) == str(exclude_request_id):
            continue
        if h.get("placement") and h["placement"] != placement:
            continue
        if _normalize_city_bucket(city):
            h_city = _normalize_city_bucket(h.get("city"))
            if h_city and h_city != _normalize_city_bucket(city):
                continue
        try:
            s = date.fromisoformat(h["start_date"])
            e = date.fromisoformat(h["end_date"])
            if s <= last_date and e >= first_date:
                active_holds.append((s, e, _normalize_city_bucket(h.get("city"))))
        except Exception:
            continue

    daily_slots = []
    available_days_count = 0
    full_days_count = 0
    past_days_count = 0

    for day_num in range(1, num_days + 1):
        cur_date = date(year, month, day_num)
        is_past = cur_date < today

        # Count active campaigns occupying this specific day (respecting geo-targeting & All Cities concurrency)
        if not city or city.lower() in ("all", "all cities"):
            all_cities_camp = sum(
                1 for c in campaigns
                if c["start_date"] <= cur_date <= c["end_date"] and (c.get("target_city") or "").strip().lower() in ("all cities", "all", "")
            )
            local_camps = {}
            for c in campaigns:
                if c["start_date"] <= cur_date <= c["end_date"]:
                    t_city = (c.get("target_city") or "").strip().lower()
                    if t_city and t_city not in ("all cities", "all"):
                        local_camps[t_city] = local_camps.get(t_city, 0) + 1
            max_local = max(local_camps.values()) if local_camps else 0
            occupied_by_campaigns = all_cities_camp + max_local
        else:
            occupied_by_campaigns = sum(
                1 for c in campaigns if c["start_date"] <= cur_date <= c["end_date"]
            )
        # Count active temporary checkout holds occupying this specific day
        occupied_by_holds = _count_holds_for_date(active_holds, cur_date, city=city)
        total_occupied = occupied_by_campaigns + occupied_by_holds
        effective_occupied = min(max_slots, total_occupied)
        available_slots = max(0, max_slots - total_occupied)
        is_full = (available_slots == 0)

        if is_past:
            past_days_count += 1
            status_label = "past"
        elif is_full:
            full_days_count += 1
            status_label = "full"
        elif available_slots == 1:
            available_days_count += 1
            status_label = "almost_full"
        else:
            available_days_count += 1
            status_label = "available"

        daily_slots.append({
            "date": cur_date.isoformat(),
            "day": day_num,
            "weekday": cur_date.strftime("%a"),
            "total_slots": max_slots,
            "max_slots": max_slots,
            "occupied_slots": effective_occupied,
            "available_slots": available_slots,
            "is_full": is_full,
            "is_past": is_past,
            "is_selectable": (not is_past) and (not is_full),
            "status": status_label,
            "badge_color": "gray" if is_past else ("red" if is_full else ("amber" if status_label == "almost_full" else "emerald")),
            "badge_text": "Past" if is_past else ("Fully Booked" if is_full else f"{available_slots} Slot{'s' if available_slots != 1 else ''} Left"),
        })

    # If duration_days is provided (e.g. 7, 15, 30), check whether booking continuous duration from each day is valid
    if duration_days:
        try:
            dur = max(1, int(duration_days))
            for slot_info in daily_slots:
                if not slot_info["is_selectable"]:
                    slot_info["can_book_duration"] = False
                    continue
                start_d = date.fromisoformat(slot_info["date"])
                check = validate_continuous_slot_availability(
                    start_date=start_d,
                    duration_days=dur,
                    placement=placement,
                    city=city,
                    locality=locality,
                    exclude_request_id=exclude_request_id,
                )
                slot_info["can_book_duration"] = bool(check.get("is_available"))
                if not slot_info["can_book_duration"]:
                    slot_info["duration_conflict_date"] = check.get("error_date")
        except Exception as dur_err:
            logger.debug("Failed duration calculation on calendar: %s", dur_err)

    return {
        "success": True,
        "year": year,
        "month": month,
        "month_name": date(year, month, 1).strftime("%B"),
        "max_slots": max_slots,
        "maxSlots": max_slots,
        "placement": placement,
        "city": city or "All Cities",
        "locality": locality or "",
        "duration_days": duration_days,
        "days_in_month": num_days,
        "summary": {
            "total_days": num_days,
            "available_days": available_days_count,
            "fully_booked_days": full_days_count,
            "past_days": past_days_count,
        },
        "days": daily_slots,
    }


def validate_continuous_slot_availability(
    start_date,
    duration_days=30,
    placement=BannerPlacement.HOMEPAGE_HERO,
    city=None,
    locality=None,
    exclude_request_id=None,
):
    """
    Validates that every single day in [start_date, start_date + duration_days - 1]
    has at least 1 slot available.
    If full on any date, identifies the blocking date and scans ahead for the next open continuous window.
    """
    today = timezone.localdate()
    if isinstance(start_date, str):
        try:
            start_date = date.fromisoformat(start_date)
        except (ValueError, TypeError):
            return {
                "is_available": False,
                "error": "Invalid start_date format. Must be YYYY-MM-DD.",
            }
    if not start_date:
        start_date = today

    if start_date < today:
        return {
            "is_available": False,
            "error_date": start_date.isoformat(),
            "message": "Cannot book a publication start date in the past.",
        }

    duration = max(1, int(duration_days or 30))
    end_date = start_date + timedelta(days=duration - 1)
    max_slots = get_max_active_banner_slots()

    # Pre-fetch all campaigns covering this range
    campaigns_qs = BannerCampaign.objects.filter(
        placement=placement,
        is_active=True,
        queue_status__in=[BannerQueueStatus.ACTIVE, BannerQueueStatus.QUEUED],
        start_date__lte=end_date,
        end_date__gte=start_date,
    )
    if _normalize_city_bucket(city):
        campaigns_qs = campaigns_qs.filter(
            Q(target_city__iexact=city)
            | Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
    if locality and locality.strip():
        campaigns_qs = campaigns_qs.filter(
            Q(target_locality__iexact=locality.strip()) | Q(target_locality="") | Q(target_locality__isnull=True)
        )

    campaigns = list(campaigns_qs.values("id", "start_date", "end_date", "target_city"))

    cleaned_holds = _get_cleaned_active_holds()
    active_holds = []
    for h in cleaned_holds:
        if exclude_request_id and str(h.get("request_id")) == str(exclude_request_id):
            continue
        if h.get("placement") and h["placement"] != placement:
            continue
        if _normalize_city_bucket(city):
            h_city = _normalize_city_bucket(h.get("city"))
            if h_city and h_city != _normalize_city_bucket(city):
                continue
        try:
            s = date.fromisoformat(h["start_date"])
            e = date.fromisoformat(h["end_date"])
            if s <= end_date and e >= start_date:
                active_holds.append((s, e, _normalize_city_bucket(h.get("city"))))
        except Exception:
            continue

    def _calc_day_camp_occupancy(target_d):
        if not city or city.lower() in ("all", "all cities"):
            all_cities_camp = sum(
                1 for c in campaigns
                if c["start_date"] <= target_d <= c["end_date"] and (c.get("target_city") or "").strip().lower() in ("all cities", "all", "")
            )
            local_camps = {}
            for c in campaigns:
                if c["start_date"] <= target_d <= c["end_date"]:
                    t_city = (c.get("target_city") or "").strip().lower()
                    if t_city and t_city not in ("all cities", "all"):
                        local_camps[t_city] = local_camps.get(t_city, 0) + 1
            max_local = max(local_camps.values()) if local_camps else 0
            return all_cities_camp + max_local
        else:
            return sum(1 for c in campaigns if c["start_date"] <= target_d <= c["end_date"])

    # Verify each day in the requested range
    for day_offset in range(duration):
        check_d = start_date + timedelta(days=day_offset)
        occ_camp = _calc_day_camp_occupancy(check_d)
        occ_holds = _count_holds_for_date(active_holds, check_d, city=city)
        total_occ = occ_camp + occ_holds
        if total_occ >= max_slots:
            formatted_date = check_d.strftime("%d %b %Y")
            # Find next continuous start date scanning forward up to 60 days
            next_start = None
            for scan_offset in range(1, 61):
                candidate_start = check_d + timedelta(days=scan_offset)
                can_fit = True
                for c_day_idx in range(duration):
                    c_day = candidate_start + timedelta(days=c_day_idx)
                    c_occ = _calc_day_camp_occupancy(c_day)
                    c_holds = _count_holds_for_date(active_holds, c_day, city=city)
                    if (c_occ + c_holds) >= max_slots:
                        can_fit = False
                        break
                if can_fit:
                    next_start = candidate_start
                    break

            return {
                "is_available": False,
                "error_date": check_d.isoformat(),
                "formatted_error_date": formatted_date,
                "message": (
                    f"Slot capacity ({max_slots}/{max_slots}) is fully booked on {formatted_date}. "
                    f"Cannot schedule an uninterrupted {duration}-day campaign starting {start_date.strftime('%d %b %Y')}."
                ),
                "next_available_start_date": next_start.isoformat() if next_start else None,
                "formatted_next_available_start_date": next_start.strftime("%d %b %Y") if next_start else None,
            }

    return {
        "is_available": True,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "duration_days": duration,
        "max_slots": max_slots,
        "message": f"Slots available for all {duration} days from {start_date.strftime('%d %b %Y')} to {end_date.strftime('%d %b %Y')}.",
    }



def resolve_banner_plan_info(banner):
    """
    Dynamically determines the plan duration (in days) and plan name
    for a given banner campaign, inspecting:
    1. Linked PropertyRequest -> plan (SubscriptionPlan.duration_days) & plan_name
    2. Linked PropertyRequest -> plan_name lookup in SubscriptionPlan
    3. User's active subscription plan duration
    4. banner.duration_days (if > 0 and explicitly specified)
    5. Duration calculated from (banner.end_date - banner.start_date)
    6. Default fallback to 30 days.

    Returns:
        (duration_days: int, plan_name: str)
    """
    plan_name = ""
    duration_days = None

    # 1. Check linked PropertyRequest(s)
    try:
        req_manager = getattr(banner, "property_requests", None)
        if req_manager is not None:
            first_req = req_manager.select_related("plan").first() if hasattr(req_manager, "select_related") else req_manager.first()
            if first_req:
                if first_req.plan:
                    if getattr(first_req.plan, "duration_days", None):
                        duration_days = first_req.plan.duration_days
                    if getattr(first_req.plan, "name", None):
                        plan_name = first_req.plan.name
                if not plan_name and getattr(first_req, "plan_name", None):
                    plan_name = first_req.plan_name

                # If plan was not linked directly by FK, try lookup by plan_name
                if not duration_days and plan_name:
                    from Subscriptions.models import SubscriptionPlan
                    matched_plan = SubscriptionPlan.objects.filter(name__iexact=plan_name).first()
                    if matched_plan and matched_plan.duration_days:
                        duration_days = matched_plan.duration_days
    except Exception as exc:
        logger.debug("Error inspecting property_requests on banner %s: %s", getattr(banner, "id", None), exc)

    # 2. Check banner's own duration_days
    if not duration_days:
        if getattr(banner, "duration_days", None) and banner.duration_days > 0:
            duration_days = banner.duration_days

    # 3. Check banner dates difference if available
    if not duration_days and getattr(banner, "start_date", None) and getattr(banner, "end_date", None):
        diff = (banner.end_date - banner.start_date).days
        if diff > 0:
            duration_days = diff

    # 4. Check user's active subscription if still unresolved
    if not duration_days:
        user = getattr(banner, "user", None)
        if not user and getattr(banner, "advertiser_email", None):
            from LoginAccess.models import Admin
            user = Admin.objects.filter(email__iexact=banner.advertiser_email).first()
        if user:
            try:
                from Subscriptions.services import get_or_assign_user_subscription
                active_sub = get_or_assign_user_subscription(user)
                if active_sub and active_sub.plan and getattr(active_sub.plan, "duration_days", None):
                    duration_days = active_sub.plan.duration_days
                    if not plan_name:
                        plan_name = active_sub.plan.name
            except Exception:
                pass

    # 5. Final fallback
    if not duration_days or duration_days <= 0:
        duration_days = 30

    if not plan_name and getattr(banner, "banner_plan", None):
        plan_name = str(banner.banner_plan).capitalize()

    return int(duration_days), str(plan_name or "").strip()


def resolve_banner_plan_duration(banner):
    """Convenience helper returning just duration_days as an integer."""
    duration, _ = resolve_banner_plan_info(banner)
    return duration


def notify_advertiser_banner_live(banner):
    """Dispatches in-app notification when an ad graduates from the queue to the live 6 slots."""
    user = banner.user
    if not user and banner.advertiser_email:
        from LoginAccess.models import Admin
        user = Admin.objects.filter(email__iexact=banner.advertiser_email).first()
    if user:
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            duration, plan_name = resolve_banner_plan_info(banner)
            day_label = f"{duration} day" if duration == 1 else f"{duration} days"
            end_date_str = banner.end_date.strftime("%d %b %Y") if banner.end_date else ""

            plan_mention = f" under your {plan_name}" if plan_name and plan_name.upper() not in ("BASIC", "BANNER", "STANDARD") else ""
            if end_date_str:
                msg = (
                    f"Congratulations! Your ad '{banner.title}' is now live on the CityNest Buyer Home Page "
                    f"for the next {day_label}{plan_mention} (until {end_date_str})."
                )
            else:
                msg = (
                    f"Congratulations! Your ad '{banner.title}' is now live on the CityNest Buyer Home Page "
                    f"for the next {day_label}{plan_mention}."
                )

            action_url = "/advertise/"
            req = banner.property_requests.first()
            if req:
                from Listings.views import _resolve_ad_action_url
                action_url = _resolve_ad_action_url(user, req.request_id)
            elif getattr(user, "role", "") in ("BUILDER_AGENT", "AGENT"):
                action_url = "/builder-agent/advertise/"
            elif getattr(user, "role", "") == "BUILDER":
                action_url = "/builder/advertise/"
            elif getattr(user, "role", "") in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
                action_url = "/service-providers/advertise/"

            # Prevent duplicate notifications if sent within last 60 seconds
            recent_exists = InAppNotification.objects.filter(
                recipient=user,
                title="Your Ad is Now LIVE! 🎉",
                created_at__gte=timezone.now() - timedelta(seconds=60),
            ).exists()
            if not recent_exists:
                InAppNotification.send_notification(
                    recipient=user,
                    title="Your Ad is Now LIVE! 🎉",
                    message=msg,
                    notification_type=NotificationType.APPROVAL,
                    action_url=action_url,
                )

            if getattr(user, "fcm_token", None):
                try:
                    from LoginAccess.notifications.fcm import send_fcm_notification
                    send_fcm_notification(
                        user.fcm_token,
                        "Your Ad is Now LIVE! 🎉",
                        msg,
                        {
                            "event": "banner_live",
                            "banner_id": banner.id,
                            "action_url": action_url,
                        },
                    )
                except Exception as fcm_err:
                    logger.debug("FCM dispatch failed for live banner %s: %s", banner.id, fcm_err)
        except Exception as exc:
            logger.warning("Failed to send notification for live banner %s: %s", banner.id, exc)


def reconcile_banner_property_requests():
    """
    Ensures that every active/queued BannerCampaign has a corresponding PropertyRequest record,
    and that their live state, status, and is_banner_posted flags are perfectly synchronized:
    - Strictly caps active HOMEPAGE_HERO banners to max_slots (6) - excess are demoted to QUEUED!
    - Active banners in top 6 slots -> status = APPROVED, is_banner_posted = True
    - Queued banners -> status = WAITLISTED (In Queue), is_banner_posted = False
    """
    try:
        from Listings.models import PropertyRequest, PropertyRequestStatus, PropertyRequestPaymentStatus
        today = timezone.localdate()

        # 1. Normalize all campaigns linked to PropertyRequest to HOMEPAGE_HERO
        BannerCampaign.objects.filter(
            property_requests__isnull=False
        ).exclude(
            placement=BannerPlacement.HOMEPAGE_HERO
        ).update(placement=BannerPlacement.HOMEPAGE_HERO)

        # 2. Enforce max slots per city on HOMEPAGE_HERO: at most max_slots (6) visible in any single city!
        max_slots = get_max_active_banner_slots()
        active_hero = list(BannerCampaign.objects.filter(
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            end_date__gte=today,
        ).order_by("-is_pinned", "-display_priority", "-plan_price", "activated_at", "id"))

        city_buckets = {_normalize_city_bucket(b.target_city) for b in active_hero} or {""}
        demoted_ids = set()
        for bucket in sorted(city_buckets, key=lambda c: (c != "", c)):
            if not bucket:
                visible = [b for b in active_hero if b.id not in demoted_ids and not _normalize_city_bucket(b.target_city)]
            else:
                visible = [b for b in active_hero if b.id not in demoted_ids and _normalize_city_bucket(b.target_city) in ("", bucket)]
            if len(visible) > max_slots:
                for b in visible[max_slots:]:
                    demoted_ids.add(b.id)

        if demoted_ids:
            for b in active_hero:
                if b.id not in demoted_ids:
                    continue
                b.queue_status = BannerQueueStatus.QUEUED
                b.save(update_fields=["queue_status"])
                for pr in PropertyRequest.objects.filter(banner_campaign=b):
                    if pr.payment_status == "paid" or pr.status == PropertyRequestStatus.APPROVED:
                        pr.is_banner_posted = False
                        pr.save(update_fields=["is_banner_posted", "updated_at"])
                    else:
                        pr.status = PropertyRequestStatus.WAITLISTED
                        pr.is_banner_posted = False
                        pr.save(update_fields=["status", "is_banner_posted", "updated_at"])

        # 3. For banners without any PropertyRequest, create the linked PropertyRequest
        unlinked = BannerCampaign.objects.filter(property_requests__isnull=True)
        for banner in unlinked:
            if banner.queue_status == BannerQueueStatus.ACTIVE:
                req_status = PropertyRequestStatus.APPROVED
                is_posted = True
            elif banner.queue_status == BannerQueueStatus.QUEUED:
                req_status = PropertyRequestStatus.WAITLISTED
                is_posted = False
            else:
                req_status = PropertyRequestStatus.PENDING
                is_posted = False

            pay_status = (
                PropertyRequestPaymentStatus.PAID 
                if (banner.plan_price and banner.plan_price > 0) or req_status == PropertyRequestStatus.APPROVED 
                else PropertyRequestPaymentStatus.PENDING
            )
            req_id = f"PR-{today.year}-B{banner.id:04d}"
            
            counter = 1
            while PropertyRequest.objects.filter(request_id=req_id).exists():
                req_id = f"PR-{today.year}-B{banner.id:04d}-{counter}"
                counter += 1

            PropertyRequest.objects.create(
                request_id=req_id,
                title=banner.title or f"Ad Campaign #{banner.id}",
                user=banner.user,
                submitter_name=banner.advertiser_name or "Advertiser",
                submitter_email=banner.advertiser_email or "",
                submitter_phone=banner.advertiser_phone or "",
                post_type="Advertisement",
                description=banner.ad_text or "",
                city=banner.target_city or "All Cities",
                locality=banner.target_locality or "",
                publication_date=banner.start_date or today,
                status=req_status,
                payment_status=pay_status,
                amount_requested=banner.plan_price or Decimal("0.00"),
                amount_paid=banner.plan_price if pay_status == PropertyRequestPaymentStatus.PAID else Decimal("0.00"),
                banner_campaign=banner,
                is_banner_posted=is_posted,
                approved_at=banner.activated_at or timezone.now() if req_status == PropertyRequestStatus.APPROVED else None,
            )

        # 4. For banners that ARE active and live (strictly within max_slots), mark linked requests approved & posted
        active_banners = BannerCampaign.objects.filter(
            placement=BannerPlacement.HOMEPAGE_HERO,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            end_date__gte=today,
        )
        for b in active_banners:
            PropertyRequest.objects.filter(banner_campaign=b).update(
                is_banner_posted=True,
                status=PropertyRequestStatus.APPROVED,
            )

        # 5. For banners that are QUEUED, ensure status consistency
        queued_banners = BannerCampaign.objects.filter(
            queue_status=BannerQueueStatus.QUEUED,
        )
        for b in queued_banners:
            for pr in PropertyRequest.objects.filter(banner_campaign=b):
                if pr.payment_status == "paid" or pr.status == PropertyRequestStatus.APPROVED:
                    pr.is_banner_posted = False
                    pr.save(update_fields=["is_banner_posted", "updated_at"])
                else:
                    pr.status = PropertyRequestStatus.WAITLISTED
                    pr.is_banner_posted = False
                    pr.save(update_fields=["status", "is_banner_posted", "updated_at"])

        # 6. For banners that are PAUSED or EXPIRED, ensure is_banner_posted is False and status reflects expiry
        paused_banners = BannerCampaign.objects.filter(
            queue_status=BannerQueueStatus.PAUSED,
        )
        for b in paused_banners:
            PropertyRequest.objects.filter(banner_campaign=b).update(
                is_banner_posted=False,
            )

        expired_banners = BannerCampaign.objects.filter(
            Q(queue_status=BannerQueueStatus.EXPIRED) | Q(end_date__lt=today),
        )
        for b in expired_banners:
            PropertyRequest.objects.filter(banner_campaign=b).exclude(
                status__in=[PropertyRequestStatus.CANCELLED, PropertyRequestStatus.REJECTED]
            ).update(
                is_banner_posted=False,
                status=PropertyRequestStatus.EXPIRED,
            )

        # 7. Ensure every banner has a valid non-empty target_url and synced description
        for b in BannerCampaign.objects.all():
            updated_fields = []
            if not b.target_url or not b.target_url.strip():
                req = b.property_requests.first()
                if req and getattr(req, "property_listing", None):
                    b.target_url = f"/properties/{req.property_listing.listing_id}"
                elif req and getattr(req, "builder_project", None):
                    b.target_url = f"/projects/{req.builder_project.project_id}"
                elif req and getattr(req, "service_listing", None):
                    sl = req.service_listing
                    is_v = getattr(sl, "provider_type", "") in ("venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn", "VENUE_HALL")
                    b.target_url = f"/services/venues/{sl.listing_id}" if is_v else f"/services/{str(sl.provider_type).lower()}/{sl.listing_id}"
                else:
                    b.target_url = f"/ads/{b.id}"
                updated_fields.append("target_url")

            if not b.description or not b.description.strip():
                req = b.property_requests.first()
                if req and req.description:
                    b.description = req.description
                    updated_fields.append("description")
                    if not b.ad_text:
                        b.ad_text = req.description[:280]
                        updated_fields.append("ad_text")

            if updated_fields:
                b.save(update_fields=updated_fields)
    except Exception as exc:
        logger.warning("reconcile_banner_property_requests encountered an error: %s", exc)


def resolve_user_subscription_expiry_date(user):
    """Returns the latest active UserSubscription expiry date for user (or None if lifetime/none)."""
    if not user:
        return None
    try:
        from Subscriptions.services import get_or_assign_user_subscription
        active_sub = get_or_assign_user_subscription(user)
        if active_sub and getattr(active_sub, "expires_at", None):
            exp = active_sub.expires_at
            return timezone.localdate(exp) if timezone.is_aware(exp) else exp.date()
    except Exception as exc:
        logger.debug("Could not resolve subscription expiry for user %s: %s", getattr(user, "id", None), exc)
    return None


def _activate_candidate_banner(banner, today):
    """Promotes a queued BannerCampaign to ACTIVE, aligning start_date/end_date and syncing PropertyRequest."""
    from Listings.models import PropertyRequest, PropertyRequestStatus

    duration = resolve_banner_plan_duration(banner)
    banner.queue_status = BannerQueueStatus.ACTIVE
    banner.activated_at = timezone.now()
    banner.duration_days = duration
    fields_to_save = ["queue_status", "activated_at", "duration_days"]

    needs_countdown_reset = (
        not banner.start_date
        or not banner.end_date
        or banner.end_date < today
        or banner.start_date < today
        or (banner.start_date == today and banner.end_date == today and duration > 1)
    )
    if needs_countdown_reset:
        banner.start_date = today
        banner.end_date = today + timedelta(days=max(0, duration - 1))
        fields_to_save.extend(["start_date", "end_date"])

    # If covered by an active subscription with an expiry date, cap ad validity at subscription expiry
    linked_req = banner.property_requests.select_related("user").first()
    if linked_req and getattr(linked_req, "is_covered_by_subscription", False):
        sub_exp_date = resolve_user_subscription_expiry_date(linked_req.user or banner.user)
        if sub_exp_date is not None:
            if sub_exp_date < today:
                banner.queue_status = BannerQueueStatus.EXPIRED
                banner.is_active = False
                banner.end_date = sub_exp_date
                banner.save(update_fields=["queue_status", "is_active", "end_date"])
                PropertyRequest.objects.filter(banner_campaign=banner).exclude(
                    status__in=[PropertyRequestStatus.CANCELLED, PropertyRequestStatus.REJECTED]
                ).update(is_banner_posted=False, status=PropertyRequestStatus.EXPIRED)
                return False
            if banner.end_date > sub_exp_date:
                banner.end_date = sub_exp_date
                if "end_date" not in fields_to_save:
                    fields_to_save.append("end_date")

    banner.save(update_fields=fields_to_save)

    try:
        PropertyRequest.objects.filter(banner_campaign=banner).update(
            is_banner_posted=True,
            status=PropertyRequestStatus.APPROVED,
        )
    except Exception as sync_err:
        logger.debug("Failed to sync PropertyRequest for promoted banner %s: %s", banner.id, sync_err)

    notify_advertiser_banner_live(banner)
    return True


def _promote_queued_banners_for_city(placement, city, locality, max_active_slots, today, unpaid_banner_ids):
    """Promotes eligible QUEUED banners into vacant slots for a specific city scope."""
    from Listings.models import PropertyRequest, PropertyRequestStatus

    active_qs = BannerCampaign.objects.filter(
        placement=placement,
        queue_status=BannerQueueStatus.ACTIVE,
        is_active=True,
        end_date__gte=today,
    )
    city_bucket = _normalize_city_bucket(city)
    if city_bucket:
        active_qs = active_qs.filter(
            Q(target_city__iexact=city)
            | Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
    else:
        active_qs = active_qs.filter(
            Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
    if locality and locality.strip():
        active_qs = active_qs.filter(
            Q(target_locality__iexact=locality.strip()) | Q(target_locality="") | Q(target_locality__isnull=True)
        )

    current_active_count = active_qs.count()
    if current_active_count > max_active_slots:
        excess_banners = list(active_qs.order_by("-is_pinned", "-display_priority", "-plan_price", "activated_at", "id")[max_active_slots:])
        for eb in excess_banners:
            eb.queue_status = BannerQueueStatus.QUEUED
            eb.save(update_fields=["queue_status"])
            for req_item in PropertyRequest.objects.filter(banner_campaign=eb):
                if req_item.payment_status == "paid" or req_item.status == PropertyRequestStatus.APPROVED:
                    req_item.is_banner_posted = False
                    req_item.save(update_fields=["is_banner_posted", "updated_at"])
                else:
                    req_item.status = PropertyRequestStatus.WAITLISTED
                    req_item.is_banner_posted = False
                    req_item.save(update_fields=["status", "is_banner_posted", "updated_at"])
        current_active_count = max_active_slots

    vacancies = max(0, max_active_slots - current_active_count)
    if vacancies <= 0:
        return

    queued_qs = BannerCampaign.objects.filter(
        placement=placement,
        queue_status=BannerQueueStatus.QUEUED,
        is_active=True,
        start_date__lte=today,
    )
    if unpaid_banner_ids:
        queued_qs = queued_qs.exclude(id__in=unpaid_banner_ids)

    annotations = {}
    ordering = ["-is_pinned"]

    if locality and locality.strip():
        annotations["locality_priority"] = Case(
            When(target_locality__iexact=locality.strip(), then=Value(2)),
            When(Q(target_locality="") | Q(target_locality__isnull=True), then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )
        ordering.append("-locality_priority")

    if city_bucket:
        queued_qs = queued_qs.filter(
            Q(target_city__iexact=city)
            | Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )
        annotations["city_priority"] = Case(
            When(target_city__iexact=city, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )
        ordering.append("-city_priority")
    else:
        queued_qs = queued_qs.filter(
            Q(target_city__iexact="All Cities")
            | Q(target_city__iexact="All")
            | Q(target_city="")
            | Q(target_city__isnull=True)
        )

    if annotations:
        queued_qs = queued_qs.annotate(**annotations)

    ordering.extend(["-display_priority", "-plan_price", "queue_joined_at", "created_at"])
    candidates = list(queued_qs.order_by(*ordering)[:vacancies])
    for banner in candidates:
        _activate_candidate_banner(banner, today)


def sync_and_promote_banner_queue(
    placement=BannerPlacement.HOMEPAGE_HERO,
    city=None,
    locality=None,
    max_active_slots=None,
):
    """
    Core Priority Queue Synchronization & Auto-Graduation Engine:
    1. Expires active banners whose end_date has passed (< today) and syncs PropertyRequest.
    2. Calculates vacant slots per city scope out of dynamic max_active_slots.
    3. Promotes highest-plan paid/quota-covered queued banners whose start_date <= today into vacant slots.
    4. Aligns start_date/end_date with inclusive duration_days (and subscription expiry if applicable).
    5. Returns currently active banners ordered by -is_pinned, -display_priority, -locality_priority, -city_priority, -plan_price, activated_at.
    """
    if max_active_slots is None:
        max_active_slots = get_max_active_banner_slots()

    today = timezone.localdate()

    with transaction.atomic():
        # 1. Expire outdated active banners and dispatch completion performance notifications
        from Listings.models import PropertyRequest, PropertyRequestStatus
        expiring_banners = list(BannerCampaign.objects.filter(
            placement=placement,
            queue_status=BannerQueueStatus.ACTIVE,
            end_date__lt=today,
        ).select_related("user"))
        if expiring_banners:
            expiring_ids = [b.id for b in expiring_banners]
            BannerCampaign.objects.filter(id__in=expiring_ids).update(
                queue_status=BannerQueueStatus.EXPIRED,
                is_active=False,
            )
            PropertyRequest.objects.filter(banner_campaign_id__in=expiring_ids).exclude(
                status__in=[PropertyRequestStatus.CANCELLED, PropertyRequestStatus.REJECTED]
            ).update(
                is_banner_posted=False,
                status=PropertyRequestStatus.EXPIRED,
            )
            try:
                from LoginAccess.models import InAppNotification, NotificationType, Admin
                for eb in expiring_banners:
                    views = eb.impressions_count or 0
                    clicks = eb.clicks_count or 0
                    ctr = f"{(clicks / views * 100):.2f}%" if views > 0 else "0.0%"
                    recipient = eb.user
                    if not recipient and eb.advertiser_email:
                        recipient = Admin.objects.filter(email__iexact=eb.advertiser_email).first()
                    if recipient:
                        InAppNotification.send_notification(
                            recipient=recipient,
                            title="Campaign Completed 📊",
                            message=(
                                f"Your ad campaign '{eb.title}' has concluded. "
                                f"Performance: {views} impressions, {clicks} clicks ({ctr} CTR). "
                                f"Book your next calendar slot to keep reaching buyers!"
                            ),
                            notification_type=NotificationType.APPROVAL,
                            action_url="/advertise/calendar",
                        )
            except Exception as notif_err:
                logger.debug("Failed sending banner expiration notification: %s", notif_err)

        # 2 & 3. Promote paid/quota-covered queued banners if vacancies exist (start_date <= today)
        unpaid_banner_ids = list(PropertyRequest.objects.filter(
            banner_campaign__isnull=False,
            payment_status__in=["pending", "failed", "unpaid"],
            requires_payment=True,
        ).values_list("banner_campaign_id", flat=True))

        city_bucket = _normalize_city_bucket(city)
        if city_bucket:
            _promote_queued_banners_for_city(
                placement=placement,
                city=city,
                locality=locality,
                max_active_slots=max_active_slots,
                today=today,
                unpaid_banner_ids=unpaid_banner_ids,
            )
        else:
            # Global sync: evaluate All Cities against max local occupancy, then each city bucket
            active_now = list(BannerCampaign.objects.filter(
                placement=placement,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
                end_date__gte=today,
            ).values("id", "target_city"))
            all_cities_count = sum(1 for a in active_now if not _normalize_city_bucket(a["target_city"]))
            local_counts = {}
            for a in active_now:
                cb = _normalize_city_bucket(a["target_city"])
                if cb:
                    local_counts[cb] = local_counts.get(cb, 0) + 1
            max_local = max(local_counts.values()) if local_counts else 0
            all_cities_vacancies = max(0, max_active_slots - (all_cities_count + max_local))
            if all_cities_vacancies > 0:
                all_queued_qs = BannerCampaign.objects.filter(
                    placement=placement,
                    queue_status=BannerQueueStatus.QUEUED,
                    is_active=True,
                    start_date__lte=today,
                ).filter(
                    Q(target_city__iexact="All Cities")
                    | Q(target_city__iexact="All")
                    | Q(target_city="")
                    | Q(target_city__isnull=True)
                )
                if unpaid_banner_ids:
                    all_queued_qs = all_queued_qs.exclude(id__in=unpaid_banner_ids)
                for banner in all_queued_qs.order_by("-is_pinned", "-display_priority", "-plan_price", "queue_joined_at", "created_at")[:all_cities_vacancies]:
                    _activate_candidate_banner(banner, today)

            # Now promote per distinct city among remaining queued banners
            queued_city_values = (
                BannerCampaign.objects.filter(
                    placement=placement,
                    queue_status=BannerQueueStatus.QUEUED,
                    is_active=True,
                    start_date__lte=today,
                )
                .exclude(
                    Q(target_city__iexact="All Cities")
                    | Q(target_city__iexact="All")
                    | Q(target_city="")
                    | Q(target_city__isnull=True)
                )
                .values_list("target_city", flat=True)
            )
            seen_buckets = {}
            for raw_c in queued_city_values:
                cb = _normalize_city_bucket(raw_c)
                if cb and cb not in seen_buckets:
                    seen_buckets[cb] = raw_c
            for _, raw_c in sorted(seen_buckets.items()):
                _promote_queued_banners_for_city(
                    placement=placement,
                    city=raw_c,
                    locality=locality,
                    max_active_slots=max_active_slots,
                    today=today,
                    unpaid_banner_ids=unpaid_banner_ids,
                )

        # 4. Notify admin if vacancies exist and waitlisted requests are waiting
        remaining_vacancies = max(0, max_active_slots - BannerCampaign.objects.filter(
            placement=placement,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            end_date__gte=today,
        ).count())
        if remaining_vacancies > 0:
            notify_admin_waitlist_slots_available(placement=placement, city=city, available_slots=remaining_vacancies)

        # 5. Fetch final ordered active banners
        # Slot 1 is the highest plan price / most specific geo-target!
        final_active = BannerCampaign.objects.filter(
            placement=placement,
            queue_status=BannerQueueStatus.ACTIVE,
            is_active=True,
            end_date__gte=today,
        )
        final_annotations = {}
        final_ordering = ["-is_pinned"]

        if locality and locality.strip():
            loc = locality.strip()
            tokens = [t.strip() for t in loc.replace(",", " ").split() if len(t.strip()) >= 3]
            locality_filter = (
                Q(target_locality__iexact=loc)
                | Q(target_locality__icontains=loc)
                | Q(target_locality="")
                | Q(target_locality__isnull=True)
            )
            for tok in tokens:
                locality_filter |= Q(target_locality__icontains=tok)

            final_active = final_active.filter(locality_filter)
            final_annotations["locality_priority"] = Case(
                When(target_locality__iexact=loc, then=Value(4)),
                When(target_locality__icontains=loc, then=Value(3)),
                When(Q(target_locality="") | Q(target_locality__isnull=True), then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
            final_ordering.append("-locality_priority")

        if city and city.lower() != "all":
            final_active = final_active.filter(
                Q(target_city__iexact=city)
                | Q(target_city__iexact="All Cities")
                | Q(target_city__iexact="All")
                | Q(target_city="")
                | Q(target_city__isnull=True)
            )
            final_annotations["city_priority"] = Case(
                When(target_city__iexact=city, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
            final_ordering.append("-city_priority")

        if final_annotations:
            final_active = final_active.annotate(**final_annotations)

        # Auto-reconcile orphaned or status-mismatched PropertyRequest records
        reconcile_banner_property_requests()

        final_ordering.extend(["-display_priority", "-plan_price", "activated_at", "id"])
        return final_active.order_by(*final_ordering)[:max_active_slots]


def notify_admin_waitlist_slots_available(placement=None, city=None, available_slots=1):
    """
    Alerts Platform Admins when banner slots become available and there are waitlisted PropertyRequests.
    Throttled by cache to avoid duplicate alerts within 30 minutes.
    """
    if available_slots <= 0:
        return 0

    try:
        from django.core.cache import cache
        cache_key = f"waitlist_slot_alert_{placement or 'any'}_{city or 'all'}"
        if cache.get(cache_key):
            return 0

        from Listings.models import PropertyRequest, PropertyRequestStatus
        waitlisted_qs = PropertyRequest.objects.filter(status=PropertyRequestStatus.WAITLISTED)
        if city and city.lower() != "all":
            waitlisted_qs = waitlisted_qs.filter(Q(city__iexact=city) | Q(city="") | Q(city__isnull=True))

        count = waitlisted_qs.count()
        if count == 0:
            return 0

        cache.set(cache_key, True, timeout=1800)

        from django.contrib.auth import get_user_model
        User = get_user_model()
        from LoginAccess.models import InAppNotification, NotificationType
        admins = User.objects.filter(is_active=True).filter(Q(is_admin=True) | Q(is_superuser=True) | Q(role__iexact="ADMIN"))
        loc_label = f"in {city}" if (city and city.lower() != "all") else "on the platform"
        for adm in admins:
            InAppNotification.send_notification(
                recipient=adm,
                title="Banner Slot Available for Waitlisted Ads",
                message=f"{available_slots} banner slot(s) now available {loc_label}. You have {count} waitlisted ad request(s) awaiting review.",
                notification_type=NotificationType.SYSTEM,
                action_url="/admin/property-requests?status=waitlisted",
            )
        return count
    except Exception as exc:
        logger.warning("Failed to dispatch waitlist slot notification: %s", exc)
        return 0


def calculate_banner_queue_info(banner, max_active_slots=MAX_HOME_PAGE_ACTIVE_SLOTS):
    """
    Computes accurate, human-readable queue status, position, and estimated go-live date
    for an advertiser's banner card.
    """
    today = timezone.localdate()
    status = banner.queue_status
    duration = resolve_banner_plan_duration(banner)

    if status == BannerQueueStatus.ACTIVE:
        # Determine slot number (1 to 6)
        active_list = list(
            BannerCampaign.objects.filter(
                placement=banner.placement,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
                end_date__gte=today,
            ).order_by("-is_pinned", "-display_priority", "-plan_price", "activated_at", "id")[:max_active_slots]
        )
        try:
            slot_number = [b.id for b in active_list].index(banner.id) + 1
        except ValueError:
            slot_number = 1

        days_remaining = max(0, (banner.end_date - today).days) if banner.end_date else duration
        formatted_end = banner.end_date.strftime("%d %b %Y") if banner.end_date else ""

        return {
            "status": "ACTIVE",
            "badge_text": f"Live on Home Page (Slot {slot_number})",
            "badge_color": "green",
            "active_slot": slot_number,
            "max_active_slots": max_active_slots,
            "start_date": banner.start_date.isoformat() if banner.start_date else None,
            "end_date": banner.end_date.isoformat() if banner.end_date else None,
            "formatted_end_date": formatted_end,
            "days_remaining": days_remaining,
            "paid_duration_days": duration,
            "impressions_count": banner.impressions_count,
            "clicks_count": banner.clicks_count,
            "message": (
                f"Your ad is currently LIVE on the Buyer Home Page in Slot {slot_number}! "
                f"It will run until {formatted_end} ({days_remaining} day{'s' if days_remaining != 1 else ''} remaining)."
            ),
        }

    elif status == BannerQueueStatus.QUEUED:
        # 1. Determine position in the queue
        all_queued = list(
            BannerCampaign.objects.filter(
                placement=banner.placement,
                queue_status=BannerQueueStatus.QUEUED,
                is_active=True,
            ).order_by("-is_pinned", "-display_priority", "-plan_price", "queue_joined_at", "created_at")
        )
        try:
            queue_pos = [b.id for b in all_queued].index(banner.id) + 1
        except ValueError:
            queue_pos = 1

        total_queued = max(1, len(all_queued))

        # 2. Calculate Estimated Go-Live Date based on active ads' expiry schedule
        active_expiries = sorted([
            b.end_date for b in BannerCampaign.objects.filter(
                placement=banner.placement,
                queue_status=BannerQueueStatus.ACTIVE,
                is_active=True,
                end_date__gte=today,
            ) if b.end_date
        ])

        if len(active_expiries) < max_active_slots:
            # Vacant slot available right now!
            estimated_live_date = today
            days_until_live = 0
        else:
            slot_idx = queue_pos - 1
            if slot_idx < len(active_expiries):
                estimated_live_date = active_expiries[slot_idx]
            else:
                cycles = slot_idx // len(active_expiries)
                base_idx = slot_idx % len(active_expiries)
                estimated_live_date = active_expiries[base_idx] + timedelta(days=cycles * duration)

            days_until_live = max(0, (estimated_live_date - today).days)

        formatted_live_date = estimated_live_date.strftime("%d %b %Y")

        if days_until_live == 0:
            msg = (
                f"Your ad is approved and is #{queue_pos} in line. "
                f"A slot is open and your ad will go live immediately on the Buyer Home Page!"
            )
        else:
            msg = (
                f"Your ad is posted and is in the waiting queue (Position #{queue_pos} of {total_queued}). "
                f"Estimated to go live on {formatted_live_date} (in {days_until_live} day{'s' if days_until_live != 1 else ''}) "
                f"when a current active ad completes. Your {duration}-day display countdown has not started yet!"
            )

        return {
            "status": "QUEUED",
            "badge_text": f"In Waiting Queue (#{queue_pos})",
            "badge_color": "amber",
            "queue_position": queue_pos,
            "position": queue_pos,
            "total_in_queue": total_queued,
            "estimated_live_date": estimated_live_date.isoformat(),
            "formatted_estimated_live_date": formatted_live_date,
            "days_until_live": days_until_live,
            "paid_duration_days": duration,
            "message": msg,
        }

    elif status == BannerQueueStatus.EXPIRED:
        formatted_end = banner.end_date.strftime("%d %b %Y") if banner.end_date else ""
        return {
            "status": "EXPIRED",
            "badge_text": "Campaign Expired",
            "badge_color": "gray",
            "start_date": banner.start_date.isoformat() if banner.start_date else None,
            "end_date": banner.end_date.isoformat() if banner.end_date else None,
            "formatted_end_date": formatted_end,
            "paid_duration_days": duration,
            "impressions_count": banner.impressions_count,
            "clicks_count": banner.clicks_count,
            "message": f"Your advertising campaign completed its run on {formatted_end}.",
        }

    else:
        return {
            "status": status,
            "badge_text": status.capitalize(),
            "badge_color": "gray",
            "paid_duration_days": duration,
            "message": f"Your ad is currently {status.lower()}.",
        }
