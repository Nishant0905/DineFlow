"""Restaurant-local time: timezone, configurable meal periods and per-dish serving schedules.

The container clock is UTC; recommendations must use the restaurant's own local time. Everything here takes the
current instant as an argument (``now``: an aware datetime), so tests and rehearsals inject a clock instead of
changing the system time. When the timezone cannot be resolved the local time is ``None`` and nothing pretends to
know the meal period.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Kolkata"
# Illustrative defaults; each restaurant edits its own (PUT /api/v1/admin/restaurant). Ends are exclusive.
DEFAULT_MEAL_PERIODS = (
    {"id": "breakfast", "start": "06:00", "end": "11:00"},
    {"id": "lunch", "start": "11:00", "end": "15:00"},
    {"id": "snacks", "start": "15:00", "end": "18:00"},
    {"id": "dinner", "start": "18:00", "end": "23:00"},
)
PERIOD_IDS = ("breakfast", "lunch", "snacks", "dinner")
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_hhmm(value):
    match = HHMM.match(value or "")
    if not match:
        raise ValueError(f"expected HH:MM, got {value!r}")
    return time(int(match.group(1)), int(match.group(2)))


def within(moment, start, end):
    """Is ``moment`` (a time) in [start, end)? A window whose end is before its start crosses midnight."""
    return start <= moment < end if start <= end else moment >= start or moment < end


def parse_windows(text):
    """'06:00-11:30,18:00-22:00' -> [(time, time), ...]. Empty means "whenever the dish is available"."""
    windows = []
    for part in filter(None, (p.strip() for p in (text or "").split(","))):
        start, _, end = part.partition("-")
        windows.append((parse_hhmm(start.strip()), parse_hhmm(end.strip())))
    return windows


def validate_periods(periods):
    clean = []
    for period in periods:
        if period.get("id") not in PERIOD_IDS:
            raise ValueError(f"meal period must be one of {', '.join(PERIOD_IDS)}")
        parse_hhmm(period.get("start")), parse_hhmm(period.get("end"))
        clean.append({"id": period["id"], "start": period["start"], "end": period["end"]})
    if len({p["id"] for p in clean}) != len(clean):
        raise ValueError("each meal period may appear once")
    return clean


@dataclass(frozen=True)
class LocalTime:
    when: datetime | None          # restaurant-local, aware; None if the timezone is unknown
    period: str | None             # breakfast / lunch / snacks / dinner, or None outside every period / unknown
    timezone: str

    @property
    def known(self):
        return self.when is not None

    def describe(self):
        return {"timezone": self.timezone, "local_time": self.when.strftime("%H:%M") if self.when else None,
                "meal_period": self.period}


def settings_row(db, restaurant=1):
    row = db.execute("SELECT timezone, meal_periods FROM restaurant_settings WHERE restaurant_id=?",
                     (restaurant,)).fetchone()
    if not row:
        return DEFAULT_TIMEZONE, list(DEFAULT_MEAL_PERIODS)
    try:
        periods = validate_periods(json.loads(row["meal_periods"]))
    except (ValueError, TypeError, AttributeError):
        periods = list(DEFAULT_MEAL_PERIODS)
    return row["timezone"], periods


def local_time(db, now, restaurant=1):
    zone_name, periods = settings_row(db, restaurant)
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError):
        return LocalTime(None, None, zone_name)
    if now is None:
        return LocalTime(None, None, zone_name)
    when = now.astimezone(zone)
    moment = when.time()
    period = next((p["id"] for p in periods if within(moment, parse_hhmm(p["start"]), parse_hhmm(p["end"]))), None)
    return LocalTime(when, period, zone_name)


def served_now(item, local):
    """Hard constraint: a dish with a serving schedule is orderable only inside it. Unknown time never blocks."""
    windows = item.get("serving_windows") or []
    if not windows or not local.known:
        return True
    moment = local.when.time()
    return any(within(moment, start, end) for start, end in windows)


def apply_schedule(items, local):
    """Mark dishes outside their serving schedule unavailable for this turn (the menu row is not changed)."""
    for item in items.values():
        if item["available"] and not served_now(item, local):
            item["available"] = False
            item["off_schedule"] = True
    return items


def system_clock():
    return datetime.now(timezone.utc)


def fixed_clock(value):
    """DINEFLOW_CLOCK_OVERRIDE for rehearsals: 'HH:MM' (restaurant-local, today) or an ISO-8601 instant."""
    if HHMM.match(value):
        hour, minute = map(int, value.split(":"))

        def clock():
            return "local", time(hour, minute)
        return clock
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("an ISO clock override needs a UTC offset")
    return lambda: instant


def resolve(clock, db, restaurant=1):
    """Call the injected clock. A rehearsal 'HH:MM' override is interpreted in the restaurant's own timezone."""
    value = clock() if clock else None
    if isinstance(value, tuple) and value[0] == "local":
        zone_name, _ = settings_row(db, restaurant)
        try:
            zone = ZoneInfo(zone_name)
        except (ZoneInfoNotFoundError, ValueError):
            return None
        today = datetime.now(zone).date()
        return datetime.combine(today, value[1], tzinfo=zone)
    return value
