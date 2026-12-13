"""Restaurant business analytics (docs/ANALYTICS.md): every figure is checked against hand-computed values."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import analytics as A
from app.database import connection
from conftest import authorize

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)  # 13:30 in Asia/Kolkata


def stamp(local_dt):
    return local_dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def add_order(db, oid, status, lines, when, restaurant=1, table=4, language="en-IN", history=()):
    sid = f"s-{oid}"
    if restaurant != 1 and not db.execute("SELECT 1 FROM restaurants WHERE id=?", (restaurant,)).fetchone():
        db.execute("INSERT INTO restaurants VALUES (?, 'Other', 1)", (restaurant,))
        db.execute("INSERT INTO tables VALUES (?, ?)", (restaurant, table))
        db.execute("INSERT INTO restaurant_settings (restaurant_id, timezone, meal_periods) VALUES (?, 'Asia/Kolkata', '[]')",
                   (restaurant,))
    db.execute("INSERT INTO customer_sessions (id, restaurant_id, table_number, language, created_at) VALUES (?,?,?,?,?)",
               (sid, restaurant, table, language, stamp(when)))
    total = sum(q * p for _, q, p in lines)
    db.execute("INSERT INTO orders (id, number, restaurant_id, table_number, session_id, status, total_paise, created_at,"
               " updated_at, cart_version) VALUES (?,?,?,?,?,?,?,?,?,1)",
               (oid, f"T-{oid}", restaurant, table, sid, status, total, stamp(when), stamp(when)))
    for item, qty, price in lines:
        db.execute("INSERT INTO order_items (order_id, item_id, names, quantity, unit_price_paise, instruction, "
                   "line_total_paise) VALUES (?,?,?,?,?,'',?)",
                   (oid, item, json.dumps({"en-IN": item.replace("-", " ").title()}), qty, price, qty * price))
    for status, at in history:
        db.execute("INSERT INTO order_status_history (order_id, status, changed_at) VALUES (?,?,?)", (oid, status, stamp(at)))
    return sid


@pytest.fixture
def db(settings, client):
    with connection(settings.database, write=True) as db:
        yield db


def compute(db, kind="today", **kw):
    return A.compute(db, 1, kind, kw.pop("start", None), kw.pop("end", None), now=NOW, **kw)


def test_empty_database_reports_no_data_and_invents_nothing(db):
    f = compute(db, "30d")
    s = f["sales"]
    assert s["confirmed_orders"] == 0 and s["confirmed_value_paise"] == 0
    assert s["average_order_value_paise"] is None and s["average_items_per_order"] is None
    assert s["top_by_quantity"] == [] and s["peak_hour"] is None
    assert f["operations"]["preparation_minutes"] is None
    assert f["voice"]["recording_since"] is None and f["voice"]["turns"] == 0
    assert any("No confirmed orders" in i["text"] for i in f["insights"])
    assert any("No voice or conversation telemetry" in i["text"] for i in f["insights"])
    assert not any(i["kind"] in ("top_dish", "peak_hour", "language") for i in f["insights"])


def test_values_use_historical_prices_and_exclude_cancelled(db):
    day = datetime(2026, 12, 13, 12, 15, tzinfo=IST)
    # Sold at an old price (₹100 per dosa) before the menu price changed: the order keeps its own price.
    add_order(db, "a", "COMPLETED", [("masala-dosa", 2, 10000), ("filter-coffee", 1, 5000)], day)
    add_order(db, "b", "NEW", [("chicken-biryani", 1, 23000)], day + timedelta(minutes=20))
    add_order(db, "c", "CANCELLED", [("chicken-biryani", 5, 23000)], day + timedelta(minutes=30))
    db.execute("UPDATE menu_items SET price_paise=99900 WHERE id='masala-dosa'")
    s = compute(db)["sales"]
    assert s["confirmed_value_paise"] == 25000 + 23000
    assert s["line_value_paise"] == s["confirmed_value_paise"]
    assert s["confirmed_orders"] == 2 and s["placed_orders"] == 3
    assert s["cancelled_orders"] == 1 and s["cancellation_rate"] == 33.3
    assert s["completed_orders"] == 1
    assert s["average_order_value_paise"] == 24000
    assert s["average_items_per_order"] == 2.0  # (2 + 1 + 1) servings / 2 orders
    assert s["today_confirmed_value_paise"] == 48000
    assert [d["item_id"] for d in s["top_by_quantity"]][:1] == ["masala-dosa"]
    assert s["top_by_value"][0]["item_id"] == "chicken-biryani" and s["top_by_value"][0]["value_paise"] == 23000
    categories = {c["category"]: c["value_paise"] for c in s["categories"]}
    assert categories == {"breakfast": 20000, "beverages": 5000, "mains": 23000}


def test_average_order_value_rounds_half_up_in_paise(db):
    day = datetime(2026, 12, 13, 10, 0, tzinfo=IST)
    add_order(db, "a", "COMPLETED", [("idli", 1, 1001)], day)
    add_order(db, "b", "COMPLETED", [("idli", 1, 1000)], day)
    assert compute(db)["sales"]["average_order_value_paise"] == 1001  # 2001 / 2 = 1000.5 -> 1001


def test_local_day_and_hour_boundaries_use_the_restaurant_timezone(db):
    # 23:50 IST on the 12th is 18:20 UTC on the 12th; 00:10 IST on the 13th is 18:40 UTC on the 12th.
    add_order(db, "late", "COMPLETED", [("idli", 1, 6000)], datetime(2026, 12, 12, 23, 50, tzinfo=IST))
    add_order(db, "early", "COMPLETED", [("idli", 2, 6000)], datetime(2026, 12, 13, 0, 10, tzinfo=IST))
    today = compute(db)
    assert today["sales"]["confirmed_orders"] == 1 and today["sales"]["confirmed_value_paise"] == 12000
    assert today["sales"]["hourly"][0]["orders"] == 1
    week = compute(db, "7d")
    daily = {d["date"]: d["value_paise"] for d in week["sales"]["daily"]}
    assert daily["2026-12-12"] == 6000 and daily["2026-12-13"] == 12000
    assert len(week["sales"]["daily"]) == 7
    assert week["sales"]["hourly"][23]["orders"] == 1
    custom = compute(db, "custom", start="2026-12-12", end="2026-12-12")
    assert custom["sales"]["confirmed_value_paise"] == 6000


def test_custom_range_is_validated(db):
    for start, end in (("2026-12-13", "2026-12-01"), ("bad", "2026-12-01"), ("2024-01-01", "2026-01-01")):
        with pytest.raises(A.RangeError):
            compute(db, "custom", start=start, end=end)
    with pytest.raises(A.RangeError):
        compute(db, "year")


def test_peak_hour_and_rankings(db):
    base = datetime(2026, 12, 13, 13, 5, tzinfo=IST)
    for n in range(3):
        add_order(db, f"p{n}", "COMPLETED", [("veg-biryani", 1, 17000)], base + timedelta(minutes=10 * n))
    add_order(db, "q", "COMPLETED", [("idli", 4, 6000)], datetime(2026, 12, 13, 9, 0, tzinfo=IST))
    f = compute(db)
    assert f["sales"]["peak_hour"] == 13
    assert f["sales"]["top_by_quantity"][0]["item_id"] == "idli"  # 4 servings beat 3
    assert f["sales"]["top_by_value"][0]["item_id"] == "veg-biryani"  # ₹510 beats ₹240
    texts = " ".join(i["text"] for i in f["insights"])
    assert "Idli was your most ordered dish today (4 servings across 1 order)" in texts
    assert "between 1 PM and 2 PM (3 of 4 orders)" in texts


def test_preparation_duration_only_from_recorded_timestamps(db):
    start = datetime(2026, 12, 13, 12, 0, tzinfo=IST)
    add_order(db, "x", "COMPLETED", [("idli", 1, 6000)], start,
              history=[("PREPARING", start + timedelta(minutes=2)), ("READY", start + timedelta(minutes=14))])
    add_order(db, "y", "PREPARING", [("idli", 1, 6000)], start, history=[("PREPARING", start)])
    ops = compute(db)["operations"]
    assert ops["preparation_minutes"] == 12.0 and ops["preparation_samples"] == 1
    assert ops["preparing"] == 1


def test_active_sessions_and_order_queues(settings, client, sid):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "idli", "quantity": 1})
    with connection(settings.database, write=True) as db:
        add_order(db, "n", "NEW", [("idli", 1, 6000)], datetime(2026, 12, 13, 13, 0, tzinfo=IST))
        f = A.compute(db, 1, "today", now=datetime.now(timezone.utc))
    assert f["operations"]["awaiting_preparation"] == 1
    assert f["operations"]["active_sessions"] >= 1


def test_language_and_route_aggregation_from_recorded_events(db):
    when = stamp(datetime(2026, 12, 13, 12, 0, tzinfo=IST))
    rows = [("kn-IN", "local", 1), ("kn-IN", "local", 1), ("ta-IN", "sarvam_assisted", 1), ("en-IN", "local", 0),
            ("kn-IN", "local", 1), ("hi-IN", "local_after_cloud_unavailable", 1)]
    for n, (lang, route, voice) in enumerate(rows):
        A.record(db, 1, f"v{n % 3}", {"channel": "web", "voice": voice, "language": lang, "route": route,
                                      "intent": "ADD_ITEM", "clarification": int(n == 0), "dietary": "",
                                      "nutrition": 0, "preparation": int(n == 1), "grp": ""}, when)
    v = compute(db)["voice"]
    assert v["turns"] == 6 and v["voice_turns"] == 5
    assert v["languages"][0] == {"code": "kn-IN", "name": "Kannada", "turns": 3, "share": 50.0}
    assert v["routes"] == {"local": 4, "cloud": 1, "local_after_cloud_unavailable": 1}
    assert v["clarifications"] == 1 and v["preparation_requests"] == 1
    texts = " ".join(i["text"] for i in compute(db)["insights"])
    assert "Kannada accounted for 50% of recorded conversation turns (3 of 6)" in texts


def test_missing_telemetry_is_reported_not_estimated(db):
    A.record(db, 1, "s", {"channel": "web", "voice": 1, "language": "en-IN", "route": "local", "intent": "",
                          "clarification": 0, "dietary": "", "nutrition": 0, "preparation": 0, "grp": ""},
             stamp(datetime(2026, 12, 13, 12, 0, tzinfo=IST)))
    old = compute(db, "custom", start="2026-11-01", end="2026-11-30")
    assert old["voice"]["turns"] == 0 and old["voice"]["covers_range"] is False
    month = compute(db, "30d")
    assert month["voice"]["partial_range"] is True
    assert any("too few" in i["text"] for i in month["insights"])


def test_ai_costs_by_service_with_allowance_and_no_per_session_figure(db):
    db.execute("INSERT INTO provider_usage VALUES ('2026-12','stt',10,40,1200000,0)")
    db.execute("INSERT INTO provider_usage VALUES ('2026-12','chat',20,20,300000,1)")
    db.execute("INSERT INTO provider_usage VALUES ('2026-12','tts',5,900,450000,0)")
    db.execute("INSERT INTO provider_usage VALUES ('2026-10','tts',5,900,9999999,0)")  # another month: not shown
    ai = compute(db, budget_rupees=985)["ai"]
    assert {s["service"]: s["cost_rupees"] for s in ai["services"]} == {"stt": 12.0, "chat": 3.0, "tts": 4.5}
    assert ai["total_rupees"] == 19.5 and ai["current_month_rupees"] == 19.5
    assert ai["allowance_rupees"] == 985 and ai["remaining_rupees"] == 965.5
    assert ai["per_session"] is None and "cannot be attributed" in ai["per_session_note"]
    assert "estimate" in ai["basis"]


def test_restaurant_isolation(db):
    when = datetime(2026, 12, 13, 12, 0, tzinfo=IST)
    add_order(db, "mine", "COMPLETED", [("idli", 1, 6000)], when)
    add_order(db, "theirs", "COMPLETED", [("idli", 9, 6000)], when, restaurant=2, table=1)
    A.record(db, 2, "other", {"channel": "web", "voice": 1, "language": "ta-IN", "route": "local", "intent": "",
                              "clarification": 0, "dietary": "", "nutrition": 0, "preparation": 0, "grp": ""},
             stamp(when))
    f = compute(db)
    assert f["sales"]["confirmed_value_paise"] == 6000 and f["sales"]["all_time_confirmed_orders"] == 1
    assert f["voice"]["turns"] == 0


def test_endpoint_requires_an_administrator(client, settings):
    assert client.get("/api/v1/admin/analytics").status_code == 200
    client.headers.pop("Authorization")
    assert client.get("/api/v1/admin/analytics").status_code == 401
    for role in ("kitchen", "service"):
        authorize(client, settings, role)
        assert client.get("/api/v1/admin/analytics").status_code == 403, role
        client.headers.pop("Authorization")


def test_endpoint_exposes_no_customer_detail(client, send):
    send("I'm allergic to peanuts")
    send("one idli")
    body = client.get("/api/v1/admin/analytics?range=30d").text
    for forbidden in ("peanut", "allergic", "one idli", "session_id", "transcript", "sk_", "api_key"):
        assert forbidden not in body.lower(), forbidden


def test_turns_are_recorded_going_forward_without_text(client, send, settings):
    send("Give me one masala dosa")
    send("How many calories are in idli?")
    with connection(settings.database) as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM analytics_events ORDER BY id")]
    assert len(rows) == 2
    assert rows[0]["intent"] == "ADD_ITEM" and rows[0]["language"] == "en-IN" and rows[0]["route"] == "local"
    assert rows[1]["dietary"] and rows[1]["nutrition"] == 1
    assert set(rows[0]) == {"id", "restaurant_id", "session_id", "occurred_at", "channel", "voice", "language", "route",
                            "intent", "clarification", "dietary", "nutrition", "preparation", "grp"}
    f = client.get("/api/v1/admin/analytics?range=today").json()
    assert f["voice"]["turns"] == 2 and f["voice"]["nutrition_enquiries"] == 1


def test_preparation_request_is_counted(client, send, settings):
    send("one masala dosa less spicy")
    with connection(settings.database) as db:
        assert db.execute("SELECT preparation FROM analytics_events").fetchone()[0] == 1


def test_response_has_no_internal_analytics_key(send):
    assert "analytics" not in send("Give me one masala dosa")


def test_preview_is_labelled_and_never_written_to_the_database(client, settings):
    with connection(settings.database) as db:
        before = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("orders", "order_items", "analytics_events", "provider_usage", "customer_sessions")]
    f = client.get("/api/v1/admin/analytics?range=30d&preview=true").json()
    assert f["preview"] is True and f["sales"]["confirmed_orders"] > 50
    with connection(settings.database) as db:
        after = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("orders", "order_items", "analytics_events", "provider_usage", "customer_sessions")]
    assert before == after
    real = client.get("/api/v1/admin/analytics?range=30d").json()
    assert real["preview"] is False and real["sales"]["confirmed_orders"] == 0


def test_custom_range_errors_are_422(client):
    r = client.get("/api/v1/admin/analytics?range=custom&from=2026-12-10&to=2026-12-01")
    assert r.status_code == 422
