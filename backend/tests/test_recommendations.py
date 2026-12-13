"""Contextual recommendations: restaurant-local time, meal periods, serving schedules, preferences, offers.

Every test injects a fixed clock (never the system time). docs/RECOMMENDATIONS.md."""
import json
import re
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.database import initialize
from app.main import create_app
from app.seed import ITEMS, MEAL_PERIODS
from conftest import authorize

IST = ZoneInfo("Asia/Kolkata")
DESCRIPTIONS = [description for *_, description, _, _, _ in ITEMS]


def at(hhmm):
    hour, minute = map(int, hhmm.split(":"))
    return lambda: datetime(2026, 12, 10, hour, minute, tzinfo=IST)


@pytest.fixture
def restaurant(settings):
    """restaurant(clock) -> (client, say, sid); all clients share one database."""
    opened = []

    def build(clock):
        client = TestClient(create_app(settings, clock=clock))
        client.__enter__()
        opened.append(client)
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]

        def say(text, language="en-IN", session=None, **extra):
            response = client.post("/api/v1/conversations/message", json={
                "session_id": session or sid, "text": text, "language": language, **extra})
            assert response.status_code == 200, response.text
            return response.json()
        return client, say, sid
    yield build
    for client in opened:
        client.__exit__(None, None, None)


def ids(result):
    return [i["id"] for i in result["recommended_items"]]


def cart(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


def sentences(text):
    return [s for s in re.split(r"(?<=[.?!])\s+", text.strip()) if s]


@pytest.mark.parametrize("hhmm, period", [("08:00", "breakfast"), ("10:00", "breakfast"), ("12:30", "lunch"),
                                          ("16:00", "snacks"), ("20:00", "dinner")])
def test_recommendation_suits_the_restaurant_meal_period(restaurant, hhmm, period):
    _, say, _ = restaurant(at(hhmm))
    result = say("What would you recommend?", diagnostics=True)
    lead = result["recommended_items"][0]
    assert period in MEAL_PERIODS[lead["id"]].split("|"), (hhmm, lead["id"])
    assert result["diagnostics"]["restaurant_time"] == {"timezone": "Asia/Kolkata", "local_time": hhmm,
                                                        "meal_period": period}
    # Concise: a suggestion and a question, no menu description read out, no score in the spoken reply.
    assert len(sentences(result["assistant_message"])) <= 3
    assert not any(d in result["assistant_message"] for d in DESCRIPTIONS)
    assert "score" not in result["assistant_message"].lower()


def test_ten_am_recommends_breakfast_not_the_starter_speciality(restaurant):
    _, say, _ = restaurant(at("10:00"))
    result = say("What would you recommend?", diagnostics=True)
    assert ids(result) == ["masala-dosa", "filter-coffee"]
    assert result["assistant_message"] == ("I'd go with the Masala Dosa and Filter Coffee this morning. "
                                           "Would you like that?")
    ranking = {r["item"]: r for r in result["diagnostics"]["recommendation"]["ranking"]}
    assert "meal_period_match" in ranking["masala-dosa"]["reasons"]
    assert "paneer-tikka" not in ranking or ranking["paneer-tikka"]["score"] < ranking["masala-dosa"]["score"]


def test_time_of_day_never_refuses_an_explicit_order(restaurant):
    _, say, _ = restaurant(at("10:00"))
    assert cart(say("One paneer tikka please")) == [("paneer-tikka", 1, "")]


def test_outside_every_meal_period_and_unknown_time_make_no_time_claims(restaurant):
    for clock in (at("23:30"), lambda: None):
        _, say, _ = restaurant(clock)
        result = say("What do you recommend?", diagnostics=True)
        assert result["recommended_items"]
        assert not re.search(r"this (morning|afternoon|evening)|for lunch", result["assistant_message"])
        assert result["diagnostics"]["restaurant_time"]["meal_period"] is None


def test_restaurant_timezone_not_container_utc(restaurant):
    client, say, _ = restaurant(lambda: datetime(2026, 12, 10, 4, 30, tzinfo=timezone.utc))  # 10:00 in Kolkata
    assert say("What do you recommend?", diagnostics=True)["diagnostics"]["restaurant_time"]["meal_period"] == "breakfast"
    assert client.put("/api/v1/admin/restaurant", json={"timezone": "UTC"}).status_code == 200
    assert say("What do you recommend?", diagnostics=True)["diagnostics"]["restaurant_time"] == {
        "timezone": "UTC", "local_time": "04:30", "meal_period": None}
    periods = [{"id": "breakfast", "start": "04:00", "end": "12:00"}]
    settings = client.put("/api/v1/admin/restaurant", json={"meal_periods": periods}).json()
    assert settings["meal_periods"] == periods and settings["now"]["meal_period"] == "breakfast"


def test_restaurant_settings_are_validated_and_administrator_only(restaurant, settings):
    client, _, _ = restaurant(at("10:00"))
    assert client.put("/api/v1/admin/restaurant", json={"timezone": "Mars/Olympus"}).status_code == 422
    assert client.put("/api/v1/admin/restaurant", json={"meal_periods": [
        {"id": "brunch", "start": "09:00", "end": "11:00"}]}).status_code == 422
    assert client.put("/api/v1/admin/restaurant", json={"meal_periods": [
        {"id": "lunch", "start": "11:00", "end": "15:00"}, {"id": "lunch", "start": "18:00", "end": "22:00"}]}
    ).status_code == 422
    authorize(client, settings, role="kitchen")
    assert client.put("/api/v1/admin/restaurant", json={"timezone": "UTC"}).status_code == 403
    assert client.patch("/api/v1/admin/menu/idli", json={"meal_periods": ["lunch"]}).status_code == 403


def test_serving_schedule_is_a_hard_constraint_for_voice_and_buttons(restaurant):
    client, say, sid = restaurant(at("10:00"))
    edited = client.patch("/api/v1/admin/menu/paneer-tikka", json={"serving_hours": ["18:00-23:00"]})
    assert edited.status_code == 200 and edited.json()["serving_hours"] == "18:00-23:00"
    refused = say("One paneer tikka please")
    assert cart(refused) == [] and "isn't being served right now" in refused["assistant_message"]
    assert client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "paneer-tikka"}).status_code == 409
    assert "paneer-tikka" not in ids(say("What starters do you recommend?"))
    _, evening, _ = restaurant(at("19:00"))
    assert cart(evening("One paneer tikka please")) == [("paneer-tikka", 1, "")]


def test_invalid_schedule_and_metadata_are_rejected(restaurant):
    client, _, _ = restaurant(at("10:00"))
    for change in ({"serving_hours": ["25:00-26:00"]}, {"meal_periods": ["brunch"]}, {"tags": ["delicious"]},
                   {"tags": ["pairs:pizza"]}):
        assert client.patch("/api/v1/admin/menu/idli", json=change).status_code == 422, change
    assert client.patch("/api/v1/admin/menu/idli", json={"tags": ["light", "pairs:filter-coffee"],
                                                       "meal_periods": ["breakfast", "dinner"]}).status_code == 200


def test_missing_meal_metadata_is_neutral_not_a_restriction(restaurant):
    client, say, _ = restaurant(at("10:00"))
    for key, *_ in ITEMS:
        assert client.patch(f"/api/v1/admin/menu/{key}", json={"meal_periods": []}).status_code == 200
    result = say("What do you recommend?", diagnostics=True)
    assert result["recommended_items"]
    assert all("meal_period" not in reason for r in result["diagnostics"]["recommendation"]["ranking"]
               for reason in r["reasons"])


def test_unavailable_dishes_are_never_recommended(restaurant):
    client, say, _ = restaurant(at("10:00"))
    client.patch("/api/v1/admin/menu/masala-dosa", json={"available": False})
    result = say("What do you recommend?")
    assert result["recommended_items"] and "masala-dosa" not in ids(result)


def test_budget_and_vegetarian_are_hard_constraints(restaurant):
    _, say, _ = restaurant(at("20:00"))
    cheap = say("Suggest something under 100 rupees")
    assert cheap["recommended_items"] and all(i["price_paise"] < 10000 for i in cheap["recommended_items"])
    _, say, _ = restaurant(at("20:00"))
    meat = say("Recommend something non veg")
    assert meat["recommended_items"] and not any(i["vegetarian"] for i in meat["recommended_items"])
    _, say, _ = restaurant(at("20:00"))
    assert "nothing fits that budget" in say("Recommend something under 20 rupees")["assistant_message"]


def test_preferences_combine_and_the_first_one_resolves(restaurant):
    _, say, _ = restaurant(at("10:00"))
    light = say("I want something light")
    assert ids(light) == ["idli", "plain-dosa"]
    narrowed = say("Under 150")
    assert narrowed["recommended_items"]
    assert all("light" in i["tags"] and i["price_paise"] < 15000 for i in narrowed["recommended_items"])
    assert cart(say("That first one")) == [(narrowed["recommended_items"][0]["id"], 1, "")]


def test_exclusions_and_avoid_spicy_are_remembered(restaurant):
    _, say, _ = restaurant(at("20:00"))
    say("No paneer for me please, and nothing spicy")
    result = say("What do you recommend?", diagnostics=True)
    assert result["diagnostics"]["preferences"]["exclude"] == ["paneer"]
    assert result["recommended_items"]
    assert all("paneer" not in i["id"] and "spicy" not in i["tags"] for i in result["recommended_items"])


def test_party_size_sets_the_offered_quantity(restaurant):
    _, say, _ = restaurant(at("10:00"))
    say("We are three people")
    say("What do you recommend?")
    assert cart(say("Yes please")) == [("filter-coffee", 1, ""), ("masala-dosa", 3, "")]


def test_accepting_and_declining_an_offer(restaurant):
    _, say, sid = restaurant(at("10:00"))
    say("What would you recommend?")
    assert cart(say("Yes")) == [("filter-coffee", 1, ""), ("masala-dosa", 1, "")]
    _, say, _ = restaurant(at("10:00"))
    say("What would you recommend?")
    declined = say("No thanks")
    assert cart(declined) == [] and "haven't changed anything" in declined["assistant_message"]


def test_two_of_that_takes_the_lead_or_asks_which_of_two(restaurant):
    _, say, _ = restaurant(at("10:00"))
    say("What do you recommend?")
    assert cart(say("Two of that")) == [("masala-dosa", 2, "")]
    _, say, _ = restaurant(at("10:00"))
    say("Something light")
    asked = say("Two of that")
    assert cart(asked) == [] and asked["assistant_message"] == "Which would you like, Idli or Plain Dosa?"
    assert cart(say("Plain dosa")) == [("plain-dosa", 2, "")]


def test_an_offer_is_dropped_when_the_customer_moves_on(restaurant):
    _, say, _ = restaurant(at("10:00"))
    say("What do you recommend?")
    say("What's my total?")
    assert cart(say("Yes")) == []


def test_an_offered_choice_never_blocks_the_review(restaurant):
    _, say, _ = restaurant(at("10:00"))
    say("Something light")
    say("Two of that")
    say("One filter coffee")
    review = say("Place my order")
    assert review["requires_confirmation"] and "Filter Coffee" in review["assistant_message"]


def test_no_offer_during_review_and_yes_is_never_an_offer_answer_there(restaurant):
    _, say, _ = restaurant(at("10:00"))
    say("One idli")
    assert say("Place my order")["requires_confirmation"]
    say("What do you recommend?")
    assert cart(say("Yes")) == [("idli", 1, "")]


def test_offers_and_preferences_never_cross_sessions(restaurant):
    client, say, sid = restaurant(at("10:00"))
    say("I'm vegetarian, under 150 please")
    say("What do you recommend?")
    other = client.post("/api/v1/sessions", json={"table_number": 9}).json()["session_id"]
    assert cart(say("Yes", session=other)) == []
    fresh = say("What do you recommend?", session=other, diagnostics=True)
    assert "maximum_price_paise" not in fresh["diagnostics"]["preferences"]


def test_descriptions_only_when_asked(restaurant):
    _, say, _ = restaurant(at("10:00"))
    recommendation = say("What do you recommend?")
    assert not any(d in recommendation["assistant_message"] for d in DESCRIPTIONS)
    described = say("Tell me more about the first one")
    assert "Crisp rice crêpe" in described["assistant_message"]


def test_menu_overview_lists_what_is_served_now(restaurant):
    _, say, _ = restaurant(at("10:00"))
    overview = say("Show me the menu")
    text = overview["assistant_message"]
    assert overview["intent"] == "SHOW_MENU" and cart(overview) == []
    # Short and spoken like a waiter (Round 4): dishes of one kind named once, drinks in the same sentence, no
    # descriptions, no reading out every dosa, and no stock closing question.
    assert text.startswith("We've got idli, medu vada, dosa and kesari bath this morning, with filter coffee")
    assert "masala dosa" not in text.lower() and not text.endswith("What would you like?")
    assert "paneer tikka" not in text.lower() and not any(d in text for d in DESCRIPTIONS)
    _, say, _ = restaurant(at("13:00"))
    assert "veg biryani" in say("Show me the menu")["assistant_message"].lower()


def test_bestseller_needs_completed_orders_and_specialities_are_not_called_popular(restaurant):
    _, say, _ = restaurant(at("10:00"))
    reply = say("What's your bestseller?")["assistant_message"]
    assert "enough order history" in reply and "most ordered" not in reply


def test_clock_override_is_for_rehearsals_only(settings):
    with TestClient(create_app(replace(settings, clock_override="10:00"))) as client:
        authorize(client, settings)
        assert client.get("/api/v1/admin/restaurant").json()["now"]["local_time"] == "10:00"
    with TestClient(create_app(replace(settings, clock_override="10:00", production=True))) as client:
        authorize(client, settings)
        now = client.get("/api/v1/admin/restaurant").json()["now"]["local_time"]
        real = {datetime.now(IST).strftime("%H:%M"), datetime.now(IST).replace(second=0).strftime("%H:%M")}
        assert now in real or now != "10:00"


def test_migration_adds_metadata_without_touching_staff_edits(tmp_path):
    path = tmp_path / "legacy.db"
    initialize(path)
    with sqlite3.connect(path) as db:  # Rebuild the pre-Round-3 shape: no meal metadata, a staff-edited tag.
        db.execute("UPDATE menu_items SET tags='spicy' WHERE id='masala-dosa'")
        db.execute("UPDATE menu_items SET price_paise=13000 WHERE id='masala-dosa'")
        db.execute("ALTER TABLE menu_items DROP COLUMN meal_periods")
        db.execute("ALTER TABLE menu_items DROP COLUMN serving_hours")
        db.execute("DROP TABLE schema_steps")
        db.execute("DROP TABLE restaurant_settings")
        count = db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
    for _ in range(2):  # Idempotent.
        initialize(path)
    with sqlite3.connect(path) as db:
        row = db.execute("SELECT tags, price_paise, meal_periods, serving_hours FROM menu_items WHERE id='masala-dosa'"
                         ).fetchone()
        assert row == ("spicy|filling", 13000, MEAL_PERIODS["masala-dosa"], "")
        assert db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == count
        assert db.execute("SELECT timezone FROM restaurant_settings").fetchone()[0] == "Asia/Kolkata"
        assert json.loads(db.execute("SELECT meal_periods FROM restaurant_settings").fetchone()[0])[0]["id"] == "breakfast"
