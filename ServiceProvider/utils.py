import datetime
import json
import re
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Union


def parse_json_or_list(val: Any) -> list:
    """
    Parses JSON strings, comma-separated strings, or native lists/iterables into a Python list.
    Safely handles FormData stringified JSON arrays (e.g. '["10-9", "9-12"]') or comma-separated lists.
    """
    if val is None:
        return []
    if isinstance(val, (list, tuple, set)):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if not s or s.lower() in ("null", "undefined", "none", "[]"):
            return []
        if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
                elif isinstance(parsed, dict):
                    return [parsed]
            except Exception:
                pass
        # Fallback for brackets or comma-separated strings
        cleaned = s.strip("[]")
        return [item.strip().strip("'\"") for item in cleaned.split(",") if item.strip().strip("'\"")]
    return [val]


def parse_time_value(
    val: Any,
    is_end: bool = False,
    default_hour: Optional[int] = None,
    default_minute: int = 0,
) -> datetime.time:
    """
    Robustly parses various time representations into a datetime.time object.
    Supports:
      - datetime.time instances
      - datetime.datetime instances
      - Standard 24h strings: "09:00", "17:00", "09:00:00"
      - Standard 12h strings: "09:00 AM", "5:00 PM", "9:00AM", "5:00pm"
      - Hour-only with AM/PM: "9 AM", "5 PM", "9am", "5pm"
      - Pure integers/numeric strings: 9, 17, "9", "17", "5"
        (If is_end=True and value is between 1 and 7, it is intelligently treated as PM, e.g. 5 -> 17:00).
    """
    if default_hour is None:
        default_hour = 17 if is_end else 9

    if val is None or val == "":
        return datetime.time(default_hour, default_minute)

    if isinstance(val, datetime.time):
        return val

    if isinstance(val, datetime.datetime):
        return val.time()

    val_str = str(val).strip()
    if not val_str:
        return datetime.time(default_hour, default_minute)

    # 1. Pure digit (e.g. 9 or "9" or 17 or "17")
    if val_str.isdigit():
        h = int(val_str)
        if 0 <= h <= 23:
            # If end time specified as 1..7 (like "5"), map to 13..19 (5 PM)
            if is_end and 1 <= h <= 7:
                h += 12
            return datetime.time(h, 0)

    # 2. Try standard string formats
    formats = [
        "%H:%M:%S",
        "%H:%M",
        "%I:%M %p",
        "%I:%M%p",
        "%I:%M %P",
        "%I:%M%P",
        "%I %p",
        "%I%p",
        "%I %P",
        "%I%P",
    ]
    for fmt in formats:
        try:
            parsed = datetime.datetime.strptime(val_str, fmt)
            return parsed.time()
        except ValueError:
            pass

    # 3. Regex match for e.g. "9am", "5pm", "9:30am"
    match = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", val_str, re.IGNORECASE)
    if match:
        h = int(match.group(1))
        m = int(match.group(2) or 0)
        ampm = (match.group(3) or "").upper()
        if ampm == "PM" and h < 12:
            h += 12
        elif ampm == "AM" and h == 12:
            h = 0
        elif not ampm and is_end and 1 <= h <= 7:
            h += 12

        if 0 <= h <= 23 and 0 <= m <= 59:
            return datetime.time(h, m)

    return datetime.time(default_hour, default_minute)


def format_working_hours(start_time: datetime.time, end_time: datetime.time) -> str:
    """Formats start and end time into standard readable string: e.g. '09:00 AM - 05:00 PM'."""
    s_str = start_time.strftime("%I:%M %p")
    e_str = end_time.strftime("%I:%M %p")
    return f"{s_str} - {e_str}"


def format_single_time_short(t: Optional[datetime.time]) -> str:
    """
    Formats a single datetime.time into concise short label:
    e.g.
      10:00 -> "10am"
      13:00 -> "1pm"
      18:00 -> "6pm"
      23:00 -> "11pm"
      00:00 -> "12am"
      12:00 -> "12pm"
      10:30 -> "10:30am"
    """
    if t is None:
        return ""
    h12 = t.hour % 12
    if h12 == 0:
        h12 = 12
    ampm = "pm" if t.hour >= 12 else "am"
    if t.minute == 0:
        return f"{h12}{ampm}"
    return f"{h12}:{t.minute:02d}{ampm}"


SHIFT_PRESET_MAP: Dict[str, Tuple[datetime.time, datetime.time, str, str]] = {
    "morning": (datetime.time(10, 0), datetime.time(13, 0), "10am-1pm", "Morning (10am-1pm)"),
    "morning shift": (datetime.time(10, 0), datetime.time(13, 0), "10am-1pm", "Morning (10am-1pm)"),
    "afternoon": (datetime.time(13, 0), datetime.time(17, 0), "1pm-5pm", "Afternoon (1pm-5pm)"),
    "afternoon shift": (datetime.time(13, 0), datetime.time(17, 0), "1pm-5pm", "Afternoon (1pm-5pm)"),
    "evening": (datetime.time(18, 0), datetime.time(23, 0), "6pm-11pm", "Evening (6pm-11pm)"),
    "evening shift": (datetime.time(18, 0), datetime.time(23, 0), "6pm-11pm", "Evening (6pm-11pm)"),
    "night": (datetime.time(19, 0), datetime.time(23, 59), "7pm-12am", "Night (7pm-12am)"),
    "night shift": (datetime.time(19, 0), datetime.time(23, 59), "7pm-12am", "Night (7pm-12am)"),
    "night_muhurat": (datetime.time(22, 0), datetime.time(4, 0), "10pm-4am", "Overnight / Muhurat (10pm-4am)"),
    "overnight": (datetime.time(22, 0), datetime.time(4, 0), "10pm-4am", "Overnight (10pm-4am)"),
    "muhurat": (datetime.time(22, 0), datetime.time(4, 0), "10pm-4am", "Muhurat (10pm-4am)"),
    "full day": (datetime.time(10, 0), datetime.time(23, 0), "10am-11pm", "Full Day (10am-11pm)"),
    "fullday": (datetime.time(10, 0), datetime.time(23, 0), "10am-11pm", "Full Day (10am-11pm)"),
    "full_day": (datetime.time(10, 0), datetime.time(23, 0), "10am-11pm", "Full Day (10am-11pm)"),
}


STANDARD_VENUE_SHIFT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "morning",
        "key": "morning",
        "label": "Morning Shift",
        "alias": "10-1",
        "shifting_time": "10am-1pm",
        "shiftingTime": "10am-1pm",
        "shift_time_short": "10am-1pm",
        "shiftTimeShort": "10am-1pm",
        "start_time": "10:00",
        "startTime": "10:00",
        "end_time": "13:00",
        "endTime": "13:00",
        "display": "Morning (10am-1pm)",
    },
    {
        "id": "afternoon",
        "key": "afternoon",
        "label": "Afternoon Shift",
        "alias": "1-5",
        "shifting_time": "1pm-5pm",
        "shiftingTime": "1pm-5pm",
        "shift_time_short": "1pm-5pm",
        "shiftTimeShort": "1pm-5pm",
        "start_time": "13:00",
        "startTime": "13:00",
        "end_time": "17:00",
        "endTime": "17:00",
        "display": "Afternoon (1pm-5pm)",
    },
    {
        "id": "evening",
        "key": "evening",
        "label": "Evening Shift",
        "alias": "6-11",
        "shifting_time": "6pm-11pm",
        "shiftingTime": "6pm-11pm",
        "shift_time_short": "6pm-11pm",
        "shiftTimeShort": "6pm-11pm",
        "start_time": "18:00",
        "startTime": "18:00",
        "end_time": "23:00",
        "endTime": "23:00",
        "display": "Evening (6pm-11pm)",
    },
    {
        "id": "full_day",
        "key": "full_day",
        "label": "Full Day",
        "alias": "10-11",
        "shifting_time": "10am-11pm",
        "shiftingTime": "10am-11pm",
        "shift_time_short": "10am-11pm",
        "shiftTimeShort": "10am-11pm",
        "start_time": "10:00",
        "startTime": "10:00",
        "end_time": "23:00",
        "endTime": "23:00",
        "display": "Full Day (10am-11pm)",
    },
    {
        "id": "night_muhurat",
        "key": "night_muhurat",
        "label": "Overnight / Muhurat Shift",
        "alias": "10-4",
        "shifting_time": "10pm-4am",
        "shiftingTime": "10pm-4am",
        "shift_time_short": "10pm-4am",
        "shiftTimeShort": "10pm-4am",
        "start_time": "22:00",
        "startTime": "22:00",
        "end_time": "04:00",
        "endTime": "04:00",
        "display": "Overnight / Muhurat (10pm-4am)",
        "is_overnight": True,
    },
]


def get_shift_alias(st: Optional[datetime.time], et: Optional[datetime.time]) -> str:
    """Returns concise numeric alias like '10-9', '9-12', '10-1', '6-11'."""
    if not st or not et:
        return ""
    h_start = st.hour % 12 or 12
    h_end = et.hour % 12 or 12
    if st.minute == 0 and et.minute == 0:
        return f"{h_start}-{h_end}"
    return f"{h_start}:{st.minute:02d}-{h_end}:{et.minute:02d}"


def parse_shift_time_range(
    val: Any = None,
    start_time: Any = None,
    end_time: Any = None,
    default_short: str = "10am-1pm",
) -> Tuple[Optional[datetime.time], Optional[datetime.time], str, str]:
    """
    Parses shift time representation into:
      (start_time_obj, end_time_obj, short_label_e.g._'10am-1pm', display_label_e.g._'10:00 AM - 01:00 PM')
    Accepts:
      - "10am-1pm", "10am - 1pm", "10AM-1PM", "10am to 1pm"
      - "10:00 AM - 01:00 PM", "10:00am - 1:00pm"
      - Aliases: "10-9", "9-12", "10-1", "6-11", "1-5", "10-11"
      - Presets: "morning", "afternoon", "evening", "night", "full day"
      - Explicit start_time and end_time (time objects or string representations)
    """
    # 1. Explicit start and end times provided
    if start_time and end_time:
        st = parse_time_value(start_time, is_end=False, default_hour=10)
        et = parse_time_value(end_time, is_end=True, default_hour=13)
        short_label = f"{format_single_time_short(st)}-{format_single_time_short(et)}"
        return (st, et, short_label, format_working_hours(st, et))

    # 2. String representation in val
    if val is not None and str(val).strip():
        val_str = str(val).strip()
        val_clean = val_str.lower()

        # Check preset dictionary
        if val_clean in SHIFT_PRESET_MAP:
            return SHIFT_PRESET_MAP[val_clean]

        # Regex match for range e.g. "10am-1pm", "10-9", "9-12", "10:00 AM - 01:00 PM", "10am to 1pm"
        match = re.search(
            r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?:-|–|—|to)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
            val_str,
            re.IGNORECASE,
        )
        if match:
            s_raw = match.group(1).strip()
            e_raw = match.group(2).strip()
            has_ampm_s = bool(re.search(r"am|pm", s_raw, re.IGNORECASE))
            has_ampm_e = bool(re.search(r"am|pm", e_raw, re.IGNORECASE))

            if not has_ampm_s and not has_ampm_e:
                s_parts = s_raw.split(":")
                e_parts = e_raw.split(":")
                s_h = int(s_parts[0])
                s_m = int(s_parts[1]) if len(s_parts) > 1 else 0
                e_h = int(e_parts[0])
                e_m = int(e_parts[1]) if len(e_parts) > 1 else 0

                # Intelligently infer 24h venue shift hours for aliases e.g. "10-9", "9-12", "6-11", "1-5"
                if s_h in (1, 2, 3, 4, 5, 6, 7):
                    # Starts afternoon/evening e.g. "1-5", "6-11"
                    s_h += 12
                    if e_h <= 11 and e_h > (s_h - 12):
                        e_h += 12
                    elif e_h == 12:
                        e_h = 0
                elif s_h in (8, 9, 10, 11):
                    # Starts in morning
                    if e_h == 12:
                        e_h = 12  # noon e.g. "9-12"
                    elif e_h < s_h:
                        e_h += 12  # e.g. "10-1" -> 13:00, "10-9" -> 21:00
                    elif e_h in (10, 11):
                        e_h += 12  # e.g. "10-11" -> 23:00 full day
                elif s_h == 12:
                    if e_h < 12:
                        e_h += 12  # e.g. "12-6" -> 18:00

                st = datetime.time(s_h % 24, s_m)
                et = datetime.time(e_h % 24, e_m)
                short_label = f"{format_single_time_short(st)}-{format_single_time_short(et)}"
                return (st, et, short_label, format_working_hours(st, et))

            st = parse_time_value(s_raw, is_end=False, default_hour=10)
            et = parse_time_value(e_raw, is_end=True, default_hour=13)
            short_label = f"{format_single_time_short(st)}-{format_single_time_short(et)}"
            return (st, et, short_label, format_working_hours(st, et))

        # Partial preset detection in string like "morning banquet"
        for k, preset_data in SHIFT_PRESET_MAP.items():
            if k in val_clean:
                return preset_data

    # 3. If only start_time was provided
    if start_time:
        st = parse_time_value(start_time, is_end=False, default_hour=10)
        et = datetime.time((st.hour + 3) % 24, st.minute)
        short_label = f"{format_single_time_short(st)}-{format_single_time_short(et)}"
        return (st, et, short_label, format_working_hours(st, et))

    # 4. Fallback default
    if default_short:
        clean_def = str(default_short).strip().lower()
        if clean_def in SHIFT_PRESET_MAP:
            return SHIFT_PRESET_MAP[clean_def]
        match = re.search(
            r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?:-|–|—|to)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
            str(default_short),
            re.IGNORECASE,
        )
        if match:
            st = parse_time_value(match.group(1).strip(), is_end=False, default_hour=10)
            et = parse_time_value(match.group(2).strip(), is_end=True, default_hour=13)
            short_label = f"{format_single_time_short(st)}-{format_single_time_short(et)}"
            return (st, et, short_label, format_working_hours(st, et))

    return (datetime.time(10, 0), datetime.time(13, 0), "10am-1pm", "10:00 AM - 01:00 PM")


def normalize_space_time_slots(
    raw_slots: Any = None,
    legacy_slot: Any = None,
) -> Tuple[List[str], List[str], List[Dict[str, Any]]]:
    """
    Parses and normalizes any shift time representation (list of strings, list of dicts,
    comma-separated string, or legacy slot string).
    Returns:
      (aliases, formatted_labels, shift_objects)
      e.g.
      aliases: ["10-9", "9-12"]
      formatted_labels: ["10am-9pm", "9am-12pm"]
      shift_objects: [
        {
          "alias": "10-9",
          "slot": "10-9",
          "short_label": "10am-9pm",
          "display": "10:00 AM - 09:00 PM",
          "start_time": "10:00",
          "end_time": "21:00"
        },
        ...
      ]
    """
    slots_input = []
    if raw_slots is not None:
        if isinstance(raw_slots, str):
            raw_clean = raw_slots.strip()
            if (raw_clean.startswith("[") and raw_clean.endswith("]")) or (raw_clean.startswith("{") and raw_clean.endswith("}")):
                slots_input = parse_json_or_list(raw_clean)
            elif "," in raw_clean:
                slots_input = [s.strip() for s in raw_clean.split(",") if s.strip()]
            elif raw_clean:
                slots_input = [raw_clean]
        elif isinstance(raw_slots, list):
            slots_input = raw_slots
        elif isinstance(raw_slots, (tuple, set)):
            slots_input = list(raw_slots)

    if not slots_input and legacy_slot:
        if isinstance(legacy_slot, str):
            leg_clean = legacy_slot.strip()
            if (leg_clean.startswith("[") and leg_clean.endswith("]")) or (leg_clean.startswith("{") and leg_clean.endswith("}")):
                slots_input = parse_json_or_list(leg_clean)
            elif "," in leg_clean:
                slots_input = [s.strip() for s in leg_clean.split(",") if s.strip()]
            elif leg_clean:
                slots_input = [leg_clean]
        elif isinstance(legacy_slot, list):
            slots_input = legacy_slot

    aliases = []
    formatted_labels = []
    shift_objects = []

    for item in slots_input:
        if not item:
            continue
        item_price = None
        item_label = None
        if isinstance(item, dict):
            slot_val = (
                item.get("slot")
                or item.get("time_slot")
                or item.get("timeSlot")
                or item.get("shifting_time")
                or item.get("alias")
            )
            item_price = item.get("price") or item.get("rate")
            item_label = item.get("name") or item.get("label")
            st_raw = item.get("start_time") or item.get("startTime")
            et_raw = item.get("end_time") or item.get("endTime")
            st, et, short_lbl, disp_lbl = parse_shift_time_range(slot_val, start_time=st_raw, end_time=et_raw)
        else:
            slot_str = str(item).strip()
            st, et, short_lbl, disp_lbl = parse_shift_time_range(slot_str)

        alias = get_shift_alias(st, et) or short_lbl
        if alias and alias not in aliases:
            aliases.append(alias)
            formatted_labels.append(short_lbl)
            shift_dict = {
                "alias": alias,
                "slot": alias,
                "short_label": short_lbl,
                "display": disp_lbl,
                "start_time": st.strftime("%H:%M") if st else None,
                "end_time": et.strftime("%H:%M") if et else None,
            }
            if item_label:
                shift_dict["label"] = str(item_label)
            if item_price is not None:
                try:
                    shift_dict["price"] = float(item_price)
                except (ValueError, TypeError):
                    pass
            shift_objects.append(shift_dict)

    return aliases, formatted_labels, shift_objects


def is_shift_match(val1: Any, val2: Any) -> bool:
    """
    Checks if two shift representations refer to the same operational shift.
    Matches aliases (e.g. '10-9'), short labels ('10am-9pm'), display strings, or time intervals.
    """
    if not val1 or not val2:
        return False
    v1_str = str(val1).strip().lower()
    v2_str = str(val2).strip().lower()
    if v1_str == v2_str:
        return True

    st1, et1, short1, disp1 = parse_shift_time_range(v1_str)
    st2, et2, short2, disp2 = parse_shift_time_range(v2_str)

    if st1 and et1 and st2 and et2:
        if st1 == st2 and et1 == et2:
            return True

    alias1 = get_shift_alias(st1, et1).lower() if (st1 and et1) else ""
    alias2 = get_shift_alias(st2, et2).lower() if (st2 and et2) else ""
    if alias1 and alias2 and alias1 == alias2:
        return True

    if short1 and short2 and short1.lower() == short2.lower():
        return True

    return False


def parse_date_value(val: Any) -> Optional[datetime.date]:
    """Parses date from datetime.date, datetime.datetime, or various string formats."""
    if not val:
        return None
    if isinstance(val, datetime.date) and not isinstance(val, datetime.datetime):
        return val
    if isinstance(val, datetime.datetime):
        return val.date()
    val_str = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(val_str, fmt).date()
        except ValueError:
            pass
    try:
        from django.utils.dateparse import parse_date
        d = parse_date(val_str)
        if d:
            return d
    except Exception:
        pass
    return None


def get_shift_datetimes(
    event_date: Any,
    slot_str: Any,
    end_date: Optional[Any] = None,
) -> Tuple[Optional[datetime.datetime], Optional[datetime.datetime], bool]:
    """
    Parses event start date, shift slot, and optional multi-day end date into:
      (start_dt, end_dt, is_overnight)

    Features:
      1. Overnight shift handling: if end_time <= start_time (e.g. 10pm-4am / 22:00 -> 04:00),
         end_dt rolls over to the next morning (end_date + 1 day).
      2. Multi-day event support: if end_date > event_date, start_dt is on event_date
         and end_dt is on end_date (or end_date + 1 day if overnight).
    """
    d_start = parse_date_value(event_date)
    if not d_start:
        return None, None, False

    d_end = parse_date_value(end_date) or d_start
    if d_end < d_start:
        d_end = d_start

    st, et, _, _ = parse_shift_time_range(slot_str)
    if not st or not et:
        return None, None, False

    # Check if overnight shift (end time at or before start time)
    is_overnight = (et.hour * 60 + et.minute) <= (st.hour * 60 + st.minute)

    start_dt = datetime.datetime.combine(d_start, st)
    if is_overnight:
        end_dt = datetime.datetime.combine(d_end + datetime.timedelta(days=1), et)
    else:
        end_dt = datetime.datetime.combine(d_end, et)

    return start_dt, end_dt, is_overnight


def do_shifts_collide(
    date1: Any,
    slot1: Any,
    date2: Any,
    slot2: Any,
    end_date1: Optional[Any] = None,
    end_date2: Optional[Any] = None,
    buffer_minutes: int = 30,
) -> bool:
    """
    Determines whether two venue bookings/shifts collide on a space considering:
      1. Interval-based overlap (real start and end times, not naive string match)
      2. Turnaround cleaning & decor setup buffer (default 30 mins)
      3. Overnight midnight-crossing shifts (e.g. 10pm-4am rolls into next morning)
      4. Multi-day date ranges (e.g. 2026-11-15 to 2026-11-17)

    Two buffered shift intervals [s1, e1 + buffer] and [s2, e2 + buffer] collide when:
      s2 < (e1 + buffer) and s1 < (e2 + buffer)
    """
    s1, e1, _ = get_shift_datetimes(date1, slot1, end_date1)
    s2, e2, _ = get_shift_datetimes(date2, slot2, end_date2)

    if not s1 or not e1 or not s2 or not e2:
        d1 = parse_date_value(date1)
        d2 = parse_date_value(date2)
        if d1 and d2 and d1 == d2:
            return is_shift_match(slot1, slot2)
        return False

    buf = datetime.timedelta(minutes=max(0, int(buffer_minutes or 0)))
    e1_buffered = e1 + buf
    e2_buffered = e2 + buf

    return (s2 < e1_buffered) and (s1 < e2_buffered)


def format_shift_time_short(
    start_t: Any = None,
    end_t: Any = None,
    default: str = "10am-1pm",
) -> str:
    """
    Formats shift timing into concise format like '10am-1pm', '1pm-5pm', '6pm-11pm', '10am-11pm'.
    Accepts:
      - datetime.time instances
      - string times ("10:00", "13:00")
      - combined strings ("10am-1pm", "10:00 AM - 01:00 PM", "morning")
    """
    if start_t and end_t:
        s_obj = parse_time_value(start_t, is_end=False) if not isinstance(start_t, datetime.time) else start_t
        e_obj = parse_time_value(end_t, is_end=True) if not isinstance(end_t, datetime.time) else end_t
        return f"{format_single_time_short(s_obj)}-{format_single_time_short(e_obj)}"

    input_str = str(start_t or default or "").strip()
    if input_str:
        _, _, short_label, _ = parse_shift_time_range(input_str, default_short=default or "10am-1pm")
        if short_label:
            return short_label

    return default or "10am-1pm"


def generate_time_slots(
    start_time: Any = None,
    end_time: Any = None,
    provider_id: Optional[int] = None,
    listing_id: Optional[Any] = None,
    date: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Generates 1-hour booking time slots for a service provider's business hours.
    Example:
      start=9, end=17 ->
        time_slots: ["09:00 AM - 10:00 AM", "10:00 AM - 11:00 AM", ... "04:00 PM - 05:00 PM"]
        time_slots_short: ["9-10", "10-11", "11-12", "12-1", "1-2", "2-3", "3-4", "4-5"]
    """
    s_time = parse_time_value(start_time, is_end=False, default_hour=9)
    e_time = parse_time_value(end_time, is_end=True, default_hour=17)

    # Sanity check: if end time is before or equal to start time, default to 09:00 to 17:00
    if (s_time.hour * 60 + s_time.minute) >= (e_time.hour * 60 + e_time.minute):
        s_time = datetime.time(9, 0)
        e_time = datetime.time(17, 0)

    # Build reference date for stepping through 1-hour intervals
    ref_date = datetime.date(2000, 1, 1)
    cur_dt = datetime.datetime.combine(ref_date, s_time)
    end_dt = datetime.datetime.combine(ref_date, e_time)
    step = datetime.timedelta(hours=1)

    # Check for existing booked slots on requested date if provided
    booked_slots = set()
    if provider_id and date:
        try:
            from .models import ServiceBooking, BookingStatus
            from django.db.models import Q

            date_val = str(date).strip()
            bookings_qs = ServiceBooking.objects.filter(
                provider_id=provider_id
            ).exclude(
                status=BookingStatus.CANCELLED
            ).filter(
                Q(preferred_date=date_val) | Q(event_or_move_date=date_val)
            )

            for b in bookings_qs:
                slot_str = (b.preferred_time_slot or "").strip()
                if slot_str:
                    booked_slots.add(slot_str.lower())
                # Also check legacy message text if slot in message
                msg = (b.message or "").lower()
                for bk in ["9-10", "10-11", "11-12", "12-1", "1-2", "2-3", "3-4", "4-5"]:
                    if bk in msg:
                        booked_slots.add(bk)
        except Exception:
            pass

    time_slots = []
    time_slots_short = []
    available_time_slots = []

    while cur_dt + step <= end_dt:
        next_dt = cur_dt + step

        # Format standard 12-hour label e.g. "09:00 AM - 10:00 AM"
        label_12h = f"{cur_dt.strftime('%I:%M %p')} - {next_dt.strftime('%I:%M %p')}"

        # Format short label e.g. "9-10", "12-1", "4-5"
        if cur_dt.minute == 0 and next_dt.minute == 0:
            h_start = cur_dt.hour % 12 or 12
            h_end = next_dt.hour % 12 or 12
            short_label = f"{h_start}-{h_end}"
        else:
            short_label = f"{cur_dt.strftime('%I:%M')}-{next_dt.strftime('%I:%M')}"

        # 24-hour time strings
        start_24 = cur_dt.strftime("%H:%M")
        end_24 = next_dt.strftime("%H:%M")

        is_booked = (
            label_12h.lower() in booked_slots
            or short_label.lower() in booked_slots
            or f"{start_24} - {end_24}".lower() in booked_slots
        )

        time_slots.append(label_12h)
        time_slots_short.append(short_label)

        available_time_slots.append({
            "slot": label_12h,
            "label": label_12h,
            "short_label": short_label,
            "value": label_12h,
            "short_value": short_label,
            "start_time": start_24,
            "end_time": end_24,
            "is_booked": is_booked,
            "is_available": not is_booked,
        })

        cur_dt = next_dt

    working_hours_str = format_working_hours(s_time, e_time)

    return {
        "business_start_time": s_time.strftime("%H:%M"),
        "business_end_time": e_time.strftime("%H:%M"),
        "working_hours": working_hours_str,
        "time_slots": time_slots,
        "time_slots_short": time_slots_short,
        "available_time_slots": available_time_slots,
    }


VENUE_TIER_SQFT_RATES: Dict[str, Decimal] = {
    "budget": Decimal("1.50"),
    "premium": Decimal("3.00"),
    "luxury": Decimal("5.50"),
}

VENUE_TIER_MIN_PRICE: Dict[str, Decimal] = {
    "budget": Decimal("15000.00"),
    "premium": Decimal("35000.00"),
    "luxury": Decimal("75000.00"),
}


def calculate_venue_space_price(area_sqft: Any, tier: str = "premium") -> Decimal:
    """
    Dynamically generates platform listing fee based on sqft and tier (luxury, premium, budget).
    Formula: fee = area_sqft * rate_per_sqft (with minimum floor price).
    Option B:
      - Budget:  Base ₹1.50 / sqft (Min floor: ₹15,000)
      - Premium: Base ₹3.00 / sqft (Min floor: ₹35,000)
      - Luxury:  Base ₹5.50 / sqft (Min floor: ₹75,000)
    """
    try:
        sqft_val = Decimal(str(area_sqft or 0))
    except Exception:
        sqft_val = Decimal("0")

    tier_clean = str(tier or "premium").strip().lower()
    rate = VENUE_TIER_SQFT_RATES.get(tier_clean, VENUE_TIER_SQFT_RATES["premium"])
    min_floor = VENUE_TIER_MIN_PRICE.get(tier_clean, VENUE_TIER_MIN_PRICE["premium"])

    if sqft_val <= 0:
        return min_floor

    calc = (sqft_val * rate).quantize(Decimal("1.00"))
    return max(calc, min_floor)


calculate_venue_listing_fee = calculate_venue_space_price

