"""Restaurant business analytics (docs/ANALYTICS.md): deterministic figures from recorded data only.

* Sales use the prices stored on each order (``orders.total_paise``, ``order_items.line_total_paise``), never the
  current menu. Cancelled orders are excluded from every value; "confirmed order value" is not collected revenue
  (DineFlow records no payments).
* Dates and hours are the restaurant's configured timezone (``restaurant_settings.timezone``).
* Voice figures come from ``analytics_events``, one row per conversation turn recorded since this release (no text, no
  audio, no customer details). Earlier periods are reported as "not recorded", never estimated.
* AI expenditure is DineFlow's own meter (``provider_usage``): request units at Sarvam list prices, per calendar month
  (UTC). It is an estimate of charges, not an invoice, and it is not attributed to individual sessions.
* Insights are fixed templates over these numbers, with the sample size; no model call.

``preview_db`` builds a clearly labelled sample dataset in memory (never in the restaurant's database).
"""
import json
import random
import re
import sqlite3
from datetime import date, datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from .database import SCHEMA

VALID = "o.status <> 'CANCELLED'"
OPEN_STATUSES = ("NEW", "ACCEPTED", "PREPARING", "READY")
MIN_ORDERS_FOR_RANKING = 1
MIN_EVENTS_FOR_SHARE = 5
NUTRITION_WORDS = re.compile(r"calori|kcal|protein|carb|fat\b|fibre|fiber|sugar|sodium|nutrition|कैलोरी|प्रोटीन|"
                             r"ಕ್ಯಾಲೊರಿ|ಕ್ಯಾಲೋರಿ|ಪ್ರೋಟೀನ್", re.I)
DIETARY_RECOMMEND = {"recommend", "declare_and_recommend", "limit_and_recommend"}
LANGUAGE_NAMES = {"en-IN": "English", "hi-IN": "Hindi", "kn-IN": "Kannada", "ml-IN": "Malayalam", "ta-IN": "Tamil",
                  "te-IN": "Telugu", "gu-IN": "Gujarati", "mr-IN": "Marathi", "bn-IN": "Bengali", "pa-IN": "Punjabi",
                  "od-IN": "Odia"}
SERVICES = {"stt": "Speech recognition", "chat": "Language model", "tts": "Speech synthesis"}

EVENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS analytics_events (
    id INTEGER PRIMARY KEY, restaurant_id INTEGER NOT NULL, session_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'web', voice INTEGER NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT '',
    route TEXT NOT NULL DEFAULT 'local', intent TEXT NOT NULL DEFAULT '', clarification INTEGER NOT NULL DEFAULT 0,
    dietary TEXT NOT NULL DEFAULT '', nutrition INTEGER NOT NULL DEFAULT 0, preparation INTEGER NOT NULL DEFAULT 0,
    grp TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS analytics_events_time ON analytics_events(restaurant_id, occurred_at);
"""


# ---------------------------------------------------------------------------------------------------------------------
# Recording (one row per turn, written after the turn in its own short transaction)
# ---------------------------------------------------------------------------------------------------------------------
def event_from_turn(body, result, channel, route):
    tags = result.get("analytics") or {}
    dietary = tags.get("dietary") or ""
    return {"voice": int(getattr(body, "source", "text") != "text"),
            "language": result.get("language") or "", "route": route or "local", "channel": channel or "web",
            "intent": result.get("intent") or "", "clarification": int(bool(result.get("requires_clarification"))),
            "dietary": dietary,
            # A dietary question about nutrition ("question:nutrient", or an answer whose words are about nutrition).
            "nutrition": int("nutrient" in dietary or (dietary not in DIETARY_RECOMMEND and dietary.startswith(
                ("answer", "question")) and bool(NUTRITION_WORDS.search(getattr(body, "text", "") or "")))),
            "preparation": int(bool(tags.get("preparation"))), "grp": result.get("group_plan") or ""}


def record(db, restaurant, session_id, event, occurred_at):
    db.execute("""INSERT INTO analytics_events (restaurant_id, session_id, occurred_at, channel, voice, language, route,
                  intent, clarification, dietary, nutrition, preparation, grp)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (restaurant, session_id, occurred_at, event["channel"], event["voice"], event["language"],
                event["route"], event["intent"], event["clarification"], event["dietary"], event["nutrition"],
                event["preparation"], event["grp"]))


# ---------------------------------------------------------------------------------------------------------------------
# Ranges and time
# ---------------------------------------------------------------------------------------------------------------------
class RangeError(ValueError):
    pass


def zone(db, restaurant):
    row = db.execute("SELECT timezone FROM restaurant_settings WHERE restaurant_id=?", (restaurant,)).fetchone()
    try:
        return ZoneInfo(row["timezone"] if row else "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def resolve_range(kind, start, end, today):
    if kind == "today":
        return today, today
    if kind == "7d":
        return today - timedelta(days=6), today
    if kind == "30d":
        return today - timedelta(days=29), today
    if kind == "custom":
        try:
            first, last = date.fromisoformat(start or ""), date.fromisoformat(end or "")
        except ValueError as exc:
            raise RangeError("Custom ranges need from and to dates as YYYY-MM-DD.") from exc
        if first > last:
            raise RangeError("The start date must not be after the end date.")
        if (last - first).days > 366:
            raise RangeError("Choose a range of at most one year.")
        return first, last
    raise RangeError("Range must be today, 7d, 30d or custom.")


def utc_bounds(first, last, tz):
    lo = datetime.combine(first, dtime.min, tz).astimezone(timezone.utc)
    hi = datetime.combine(last + timedelta(days=1), dtime.min, tz).astimezone(timezone.utc)
    fmt = lambda d: d.isoformat(timespec="milliseconds")
    return fmt(lo), fmt(hi)


def local(stamp, tz):
    return datetime.fromisoformat(stamp).astimezone(tz)


def rupees(paise):
    return round(paise / 100, 2)


def share(part, whole):
    return round(100 * part / whole, 1) if whole else None


def name_of(names_json, fallback):
    try:
        names = json.loads(names_json) if isinstance(names_json, str) else (names_json or {})
    except ValueError:
        names = {}
    return names.get("en-IN") or fallback


# ---------------------------------------------------------------------------------------------------------------------
# Computation
# ---------------------------------------------------------------------------------------------------------------------
def compute(db, restaurant, kind="today", start=None, end=None, now=None, budget_rupees=0, session_hours=12,
            preview=False):
    now = now or datetime.now(timezone.utc)
    tz = zone(db, restaurant)
    today = now.astimezone(tz).date()
    first, last = resolve_range(kind, start, end, today)
    lo, hi = utc_bounds(first, last, tz)
    t_lo, t_hi = utc_bounds(today, today, tz)
    r = restaurant

    orders = [dict(o) for o in db.execute(
        "SELECT id, status, total_paise, created_at, session_id, table_number FROM orders o "
        "WHERE restaurant_id=? AND created_at>=? AND created_at<?", (r, lo, hi))]
    valid = [o for o in orders if o["status"] != "CANCELLED"]
    status_counts = {}
    for o in orders:
        status_counts[o["status"]] = status_counts.get(o["status"], 0) + 1
    value = sum(o["total_paise"] for o in valid)
    lines = [dict(x) for x in db.execute(f"""
        SELECT i.item_id, i.names, i.quantity, i.line_total_paise, o.id AS order_id, m.category
        FROM order_items i JOIN orders o ON o.id=i.order_id LEFT JOIN menu_items m ON m.id=i.item_id
        WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<? AND {VALID}""", (r, lo, hi))]
    line_value = sum(x["line_total_paise"] for x in lines)
    servings = sum(x["quantity"] for x in lines)
    today_value = db.execute(f"SELECT COALESCE(SUM(total_paise),0) FROM orders o WHERE restaurant_id=? AND "
                             f"created_at>=? AND created_at<? AND {VALID}", (r, t_lo, t_hi)).fetchone()[0]
    all_time = db.execute(f"SELECT COUNT(*), COALESCE(SUM(total_paise),0) FROM orders o WHERE restaurant_id=? AND "
                          f"{VALID}", (r,)).fetchone()

    dishes = {}
    for x in lines:
        d = dishes.setdefault(x["item_id"], {"item_id": x["item_id"], "name": name_of(x["names"], x["item_id"]),
                                            "quantity": 0, "value_paise": 0, "orders": set()})
        d["quantity"] += x["quantity"]
        d["value_paise"] += x["line_total_paise"]
        d["orders"].add(x["order_id"])
    for d in dishes.values():
        d["orders"] = len(d["orders"])
    by_quantity = sorted(dishes.values(), key=lambda d: (-d["quantity"], -d["value_paise"], d["name"]))[:8]
    by_value = sorted(dishes.values(), key=lambda d: (-d["value_paise"], -d["quantity"], d["name"]))[:8]
    category_names = {row["id"]: name_of(row["names"], row["id"]) for row in db.execute(
        "SELECT id, names FROM menu_categories WHERE restaurant_id=?", (r,))}
    categories = {}
    for x in lines:
        key = x["category"] or "unknown"
        c = categories.setdefault(key, {"category": key, "name": category_names.get(key, "Not on the menu now"),
                                        "value_paise": 0, "quantity": 0})
        c["value_paise"] += x["line_total_paise"]
        c["quantity"] += x["quantity"]

    days = []
    day = first
    while day <= last:
        days.append({"date": day.isoformat(), "orders": 0, "value_paise": 0})
        day += timedelta(days=1)
    day_index = {d["date"]: d for d in days}
    hours = [{"hour": h, "orders": 0} for h in range(24)]
    for o in valid:
        when = local(o["created_at"], tz)
        bucket = day_index.get(when.date().isoformat())
        if bucket:
            bucket["orders"] += 1
            bucket["value_paise"] += o["total_paise"]
        hours[when.hour]["orders"] += 1
    peak = max(hours, key=lambda h: (h["orders"], -h["hour"])) if valid else None

    # ------------------------------------------------------------------------------------------------ operations
    cutoff = (now - timedelta(hours=session_hours)).isoformat(timespec="milliseconds")
    active_sessions = db.execute(f"""
        SELECT COUNT(*) FROM customer_sessions s WHERE s.restaurant_id=? AND s.created_at>=? AND (
            EXISTS (SELECT 1 FROM cart_items c WHERE c.session_id=s.id) OR
            EXISTS (SELECT 1 FROM orders o WHERE o.session_id=s.id AND o.status IN ({",".join("?" * len(OPEN_STATUSES))})))
        """, (r, cutoff, *OPEN_STATUSES)).fetchone()[0]
    live = {row["status"]: row["n"] for row in db.execute(
        "SELECT status, COUNT(*) n FROM orders WHERE restaurant_id=? AND status IN ('NEW','ACCEPTED','PREPARING','READY') "
        "GROUP BY status", (r,))}
    durations = []
    for row in db.execute("""
        SELECT o.id, MIN(CASE WHEN h.status='PREPARING' THEN h.changed_at END) started,
               MIN(CASE WHEN h.status='READY' THEN h.changed_at END) ready
        FROM orders o JOIN order_status_history h ON h.order_id=o.id
        WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<? GROUP BY o.id""", (r, lo, hi)):
        if row["started"] and row["ready"]:
            seconds = (datetime.fromisoformat(row["ready"]) - datetime.fromisoformat(row["started"])).total_seconds()
            if seconds >= 0:
                durations.append(seconds)
    staff_rows = [dict(x) for x in db.execute("""
        SELECT q.reason, q.status FROM staff_requests q JOIN customer_sessions s ON s.id=q.session_id
        WHERE s.restaurant_id=? AND q.created_at>=? AND q.created_at<?""", (r, lo, hi))]
    reasons = {}
    for x in staff_rows:
        reasons[x["reason"]] = reasons.get(x["reason"], 0) + 1
    allergy = {row["status"]: row["n"] for row in db.execute("""
        SELECT a.status, COUNT(*) n FROM allergy_checks a JOIN orders o ON o.id=a.order_id
        WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<? GROUP BY a.status""", (r, lo, hi))}

    # ------------------------------------------------------------------------------------------------ voice
    since = db.execute("SELECT MIN(occurred_at) FROM analytics_events WHERE restaurant_id=?", (r,)).fetchone()[0]
    events = [dict(x) for x in db.execute(
        "SELECT session_id, voice, language, route, clarification, dietary, nutrition, preparation, grp, occurred_at "
        "FROM analytics_events WHERE restaurant_id=? AND occurred_at>=? AND occurred_at<?", (r, lo, hi))]
    covered = bool(since) and since < hi
    partial = bool(since) and since > lo
    languages, routes = {}, {}
    for e in events:
        languages[e["language"] or "unknown"] = languages.get(e["language"] or "unknown", 0) + 1
        routes[e["route"]] = routes.get(e["route"], 0) + 1
    voice_sessions = {e["session_id"] for e in events if e["voice"]}
    ordered_sessions = {o["session_id"] for o in valid}
    session_languages = {}
    for row in db.execute(f"""SELECT s.language, COUNT(*) n FROM orders o JOIN customer_sessions s ON s.id=o.session_id
                              WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<? AND {VALID}
                              GROUP BY s.language""", (r, lo, hi)):
        session_languages[row["language"]] = row["n"]
    voice = {
        "recording_since": since, "covers_range": covered, "partial_range": partial,
        "turns": len(events), "voice_turns": sum(e["voice"] for e in events),
        "voice_sessions": len(voice_sessions), "voice_sessions_with_order": len(voice_sessions & ordered_sessions),
        "languages": [{"code": k, "name": LANGUAGE_NAMES.get(k, k), "turns": v, "share": share(v, len(events))}
                      for k, v in sorted(languages.items(), key=lambda kv: -kv[1])],
        "routes": {"local": routes.get("local", 0), "cloud": routes.get("sarvam_assisted", 0),
                   "local_after_cloud_unavailable": routes.get("local_after_cloud_unavailable", 0)},
        "clarifications": sum(e["clarification"] for e in events),
        "dietary_recommendations": sum(1 for e in events if e["dietary"] in DIETARY_RECOMMEND),
        "nutrition_enquiries": sum(e["nutrition"] for e in events),
        "dietary_turns": sum(1 for e in events if e["dietary"]),
        "preparation_requests": sum(e["preparation"] for e in events),
        "group_recommendations": sum(1 for e in events if e["grp"] in ("proposal", "replanned")),
        "group_orders_added": sum(1 for e in events if e["grp"] == "executed"),
        "orders_by_session_language": [{"code": k, "name": LANGUAGE_NAMES.get(k, k), "orders": v,
                                        "share": share(v, len(valid))}
                                       for k, v in sorted(session_languages.items(), key=lambda kv: -kv[1])],
    }

    # ------------------------------------------------------------------------------------------------ AI costs
    months = sorted({first.strftime("%Y-%m"), last.strftime("%Y-%m"), *(
        (first + timedelta(days=n)).strftime("%Y-%m") for n in range(0, (last - first).days + 1, 27))})
    usage = [dict(x) for x in db.execute(
        f"SELECT month, service, requests, units, cost_millipaise, failures FROM provider_usage "
        f"WHERE month IN ({','.join('?' * len(months))})", months)]
    services = {}
    for u in usage:
        s = services.setdefault(u["service"], {"service": u["service"], "name": SERVICES.get(u["service"], u["service"]),
                                               "requests": 0, "failures": 0, "cost_rupees": 0.0})
        s["requests"] += u["requests"]
        s["failures"] += u["failures"]
        s["cost_rupees"] = round(s["cost_rupees"] + u["cost_millipaise"] / 100_000, 2)
    current_month = now.strftime("%Y-%m")
    month_spend = db.execute("SELECT COALESCE(SUM(cost_millipaise),0) FROM provider_usage WHERE month=?",
                             (current_month,)).fetchone()[0] / 100_000
    ai = {"months": months, "services": sorted(services.values(), key=lambda s: -s["cost_rupees"]),
          "total_rupees": round(sum(s["cost_rupees"] for s in services.values()), 2),
          "current_month": current_month, "current_month_rupees": round(month_spend, 2),
          "allowance_rupees": budget_rupees or None,
          "remaining_rupees": round(budget_rupees - month_spend, 2) if budget_rupees else None,
          "basis": "Metered by DineFlow from request units at Sarvam list prices; an estimate of charges, not an "
                   "invoice. Calendar months (UTC), for this deployment.",
          "per_session": None,
          "per_session_note": "Not calculated: the meter is monthly and shared by every request (tests, cancelled "
                              "sessions and staff checks included), so it cannot be attributed to ordering sessions."}

    figures = {
        "range": {"kind": kind, "from": first.isoformat(), "to": last.isoformat(), "timezone": str(tz.key),
                  "today": today.isoformat()},
        "preview": preview,
        "sales": {
            "confirmed_value_paise": value, "today_confirmed_value_paise": today_value,
            "all_time_confirmed_value_paise": all_time[1], "all_time_confirmed_orders": all_time[0],
            "confirmed_orders": len(valid), "placed_orders": len(orders),
            "completed_orders": status_counts.get("COMPLETED", 0), "cancelled_orders": status_counts.get("CANCELLED", 0),
            "cancellation_rate": share(status_counts.get("CANCELLED", 0), len(orders)),
            "average_order_value_paise": (value + len(valid) // 2) // len(valid) if valid else None,
            "average_items_per_order": round(servings / len(valid), 2) if valid else None,
            "line_value_paise": line_value,
            "top_by_quantity": by_quantity, "top_by_value": by_value,
            "categories": sorted(categories.values(), key=lambda c: -c["value_paise"]),
            "daily": days, "hourly": hours,
            "peak_hour": peak["hour"] if peak and peak["orders"] else None,
            "status_counts": status_counts,
        },
        "operations": {
            "active_sessions": active_sessions,
            "awaiting_preparation": live.get("NEW", 0) + live.get("ACCEPTED", 0),
            "preparing": live.get("PREPARING", 0), "ready": live.get("READY", 0),
            "completed_in_range": status_counts.get("COMPLETED", 0),
            "staff_requests": len(staff_rows), "staff_requests_open": sum(1 for x in staff_rows if x["status"] == "OPEN"),
            "staff_reasons": reasons,
            "preparation_minutes": round(sum(durations) / len(durations) / 60, 1) if durations else None,
            "preparation_samples": len(durations),
            "allergy_checks": allergy,
        },
        "voice": voice,
        "ai": ai,
    }
    figures["insights"] = insights(figures)
    return figures


def hour_label(h):
    def one(x):
        x %= 24
        return f"{12 if x % 12 == 0 else x % 12} {'AM' if x < 12 else 'PM'}"
    return f"{one(h)} and {one(h + 1)}"


def insights(f):
    """Fixed templates over the computed figures; each says what it is based on. Nothing comparative is claimed."""
    out = []
    s, v, ai = f["sales"], f["voice"], f["ai"]
    period = {"today": "today", "7d": "in the last 7 days", "30d": "in the last 30 days"}.get(
        f["range"]["kind"], f"between {f['range']['from']} and {f['range']['to']}")
    if not s["confirmed_orders"]:
        out.append({"kind": "insufficient", "text": f"No confirmed orders {period}, so there are no sales insights yet."})
    else:
        top = s["top_by_quantity"][0]
        plural = lambda n, word: f"{n} {word}{'' if n == 1 else 's'}"  # noqa: E731
        out.append({"kind": "top_dish", "text": f"{top['name']} was your most ordered dish {period} "
                                                f"({plural(top['quantity'], 'serving')} across "
                                                f"{plural(top['orders'], 'order')})."})
        if s["confirmed_orders"] >= 2 and s["peak_hour"] is not None:
            n = s["hourly"][s["peak_hour"]]["orders"]
            out.append({"kind": "peak_hour", "text": f"Your busiest ordering period {period} was between "
                                                     f"{hour_label(s['peak_hour'])} ({n} of {s['confirmed_orders']} "
                                                     f"orders)."})
        if s["placed_orders"] and s["cancelled_orders"]:
            out.append({"kind": "cancellations", "text": f"{s['cancelled_orders']} of {s['placed_orders']} placed orders "
                                                         f"were cancelled ({s['cancellation_rate']}%)."})
    if v["turns"] >= MIN_EVENTS_FOR_SHARE and v["languages"]:
        lead = v["languages"][0]
        out.append({"kind": "language", "text": f"{lead['name']} accounted for {lead['share']:g}% of recorded "
                                                f"conversation turns ({lead['turns']} of {v['turns']})."})
    elif v["turns"]:
        out.append({"kind": "insufficient", "text": f"Only {v['turns']} conversation turns recorded {period}: too few "
                                                    f"for a language breakdown."})
    else:
        out.append({"kind": "insufficient", "text": "No voice or conversation telemetry recorded for this period."})
    if ai["allowance_rupees"]:
        out.append({"kind": "ai_cost", "text": f"Recorded AI expenditure for {ai['current_month']} is "
                                               f"₹{ai['current_month_rupees']:,.2f} of your ₹{ai['allowance_rupees']:,.0f} "
                                               f"monthly allowance (DineFlow's meter, an estimate)."})
    elif ai["total_rupees"]:
        out.append({"kind": "ai_cost", "text": f"Recorded AI expenditure for {', '.join(ai['months'])} is "
                                               f"₹{ai['total_rupees']:,.2f} (DineFlow's meter, an estimate)."})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Preview: a clearly labelled sample dataset, built in memory from the restaurant's current menu
# ---------------------------------------------------------------------------------------------------------------------
def preview_db(source, restaurant, now=None):
    """A separate in-memory database with the real menu and synthetic, deterministic orders and events. Nothing is
    written to ``source``; the result is never stored."""
    now = now or datetime.now(timezone.utc)
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.executescript(SCHEMA)
    mem.executescript(EVENTS_SCHEMA)
    for table in ("menu_items", "restaurant_settings", "order_items", "carts", "staff_requests"):
        have = {row[1] for row in mem.execute(f"PRAGMA table_info({table})")}
        for column in [row[1] for row in source.execute(f"PRAGMA table_info({table})")]:
            if column not in have:  # Columns added by migrations (database.migrate) exist in the source.
                mem.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT DEFAULT ''")
    for table, where in (("restaurants", "id=?"), ("restaurant_settings", "restaurant_id=?"),
                         ("menu_categories", "restaurant_id=?"), ("menu_items", "restaurant_id=?"),
                         ("tables", "restaurant_id=?")):
        rows = source.execute(f"SELECT * FROM {table} WHERE {where}", (restaurant,)).fetchall()
        if not rows:
            continue
        names = rows[0].keys()
        mem.executemany(f"INSERT INTO {table} ({','.join(names)}) VALUES ({','.join('?' * len(names))})",
                        [tuple(row) for row in rows])
    dishes = [dict(x) for x in mem.execute("SELECT id, names, price_paise FROM menu_items WHERE archived=0")]
    tables = [x[0] for x in mem.execute("SELECT number FROM tables")] or [1]
    if not dishes:
        return mem
    rng = random.Random(20261213)
    weights = [max(1, 30 - i * 2) for i in range(len(dishes))]
    hour_weights = {8: 3, 9: 4, 10: 2, 12: 6, 13: 9, 14: 6, 16: 2, 19: 6, 20: 9, 21: 5}
    tz = zone(mem, restaurant)
    languages = ["en-IN"] * 6 + ["kn-IN"] * 4 + ["hi-IN"] * 3 + ["ta-IN", "te-IN", "ml-IN"]
    number = 0
    for back in range(29, -1, -1):
        day = (now.astimezone(tz) - timedelta(days=back)).date()
        for _ in range(rng.randint(6, 14) if back else rng.randint(3, 6)):
            hour = rng.choices(list(hour_weights), list(hour_weights.values()))[0]
            when = datetime.combine(day, dtime(hour, rng.randint(0, 59)), tz)
            if when > now:
                continue
            stamp = when.astimezone(timezone.utc).isoformat(timespec="milliseconds")
            number += 1
            sid, oid = f"preview-s{number}", f"preview-o{number}"
            table = rng.choice(tables)
            language = rng.choice(languages)
            mem.execute("INSERT INTO customer_sessions (id, restaurant_id, table_number, language, created_at) "
                        "VALUES (?,?,?,?,?)", (sid, restaurant, table, language, stamp))
            picks = rng.choices(dishes, weights, k=rng.randint(1, 4))
            total = 0
            lines = []
            for dish in picks:
                qty = rng.choice([1, 1, 1, 2, 2, 3])
                lines.append((oid, dish["id"], dish["names"], qty, dish["price_paise"], "", qty * dish["price_paise"]))
                total += qty * dish["price_paise"]
            status = "CANCELLED" if rng.random() < 0.06 else ("COMPLETED" if back else rng.choice(
                ["COMPLETED", "PREPARING", "ACCEPTED", "NEW"]))
            mem.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (oid, f"PV-{number:04}", restaurant, table, sid, status, total, stamp, stamp, 1))
            mem.executemany("INSERT INTO order_items (order_id, item_id, names, quantity, unit_price_paise, instruction,"
                            " line_total_paise) VALUES (?,?,?,?,?,?,?)", lines)
            if status in ("COMPLETED", "PREPARING"):
                started = when + timedelta(minutes=rng.randint(1, 4))
                mem.execute("INSERT INTO order_status_history (order_id, status, changed_at) VALUES (?,?,?)",
                            (oid, "PREPARING", started.astimezone(timezone.utc).isoformat(timespec="milliseconds")))
                if status == "COMPLETED":
                    ready = started + timedelta(minutes=rng.randint(8, 22))
                    mem.execute("INSERT INTO order_status_history (order_id, status, changed_at) VALUES (?,?,?)",
                                (oid, "READY", ready.astimezone(timezone.utc).isoformat(timespec="milliseconds")))
            for turn in range(rng.randint(2, 6)):
                cloud = language not in ("en-IN", "hi-IN", "kn-IN")
                mem.execute("INSERT INTO analytics_events (restaurant_id, session_id, occurred_at, voice, language, "
                            "route, intent, clarification, dietary, nutrition, preparation, grp) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (restaurant, sid, stamp, int(rng.random() < 0.8), language,
                             "sarvam_assisted" if cloud else "local", "ADD_ITEM", int(rng.random() < 0.08),
                             "recommend" if rng.random() < 0.05 else ("answer" if rng.random() < 0.05 else ""),
                             int(rng.random() < 0.04), int(rng.random() < 0.07),
                             "proposal" if rng.random() < 0.03 else ""))
            if rng.random() < 0.08:
                mem.execute("INSERT INTO staff_requests (session_id, table_number, reason, language, status, created_at) "
                            "VALUES (?,?,?,?,?,?)", (sid, table, rng.choice(["assistance", "water", "bill"]), language,
                                                     "RESOLVED", stamp))
    month = now.strftime("%Y-%m")
    for service, requests, units, cost in (("stt", 420, 1700, 5_100_000), ("chat", 610, 610, 2_400_000),
                                           ("tts", 380, 31000, 4_650_000)):
        mem.execute("INSERT INTO provider_usage VALUES (?,?,?,?,?,?)", (month, service, requests, units, cost, 0))
    mem.commit()
    return mem
