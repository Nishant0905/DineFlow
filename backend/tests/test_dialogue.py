"""Contextual memory, multi-step requests, self-corrections and grounded recommendations."""
import sqlite3
import uuid

import pytest

from app import memory as mem
from app.database import initialize


def lines(result):
    return [(l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"]]


def new_session(client, table=5, language="auto"):
    return client.post("/api/v1/sessions", json={"table_number": table, "language": language}).json()["session_id"]


def say(client, sid, text, lang="en-IN", **extra):
    response = client.post("/api/v1/conversations/message",
                           json={"session_id": sid, "text": text, "language": lang, **extra})
    assert response.status_code == 200, response.text
    return response.json()


# --- 2. Contextual conversation memory --------------------------------------------------------

def test_recommendation_then_two_of_those_then_one_of_them(send):
    lead = send("What do you recommend?")
    assert lead["intent"] == "RECOMMEND_FOOD"
    first = lead["recommended_items"][0]["id"]
    assert lead["recommended_items"][0]["names"]["en-IN"] in lead["assistant_message"].split("—")[0]
    assert lines(send("Add two of those")) == [(first, 2, "")]
    modified = send("Make one of them less spicy")
    assert sorted(lines(modified)) == sorted([(first, 1, ""), (first, 1, "mild")])
    assert "1 ×" in modified["assistant_message"] and "less spicy" in modified["assistant_message"]


def test_another_coffee_increments_the_appropriate_line(send):
    send("Add two coffees, one without sugar")
    result = send("Add another coffee")
    assert sorted(lines(result)) == [("filter-coffee", 1, "no_sugar"), ("filter-coffee", 2, "")]


def test_another_follows_the_only_existing_preparation(send):
    send("Add a coffee without sugar")
    assert lines(send("Add another coffee")) == [("filter-coffee", 2, "no_sugar")]


def test_remove_the_last_one_undoes_only_the_latest_addition(send):
    send("Add two masala dosas")
    send("Add a coffee")
    send("Add another coffee")
    result = send("Remove the last one")
    assert sorted(lines(result)) == [("filter-coffee", 1, ""), ("masala-dosa", 2, "")]


def test_remove_the_last_one_without_history_asks(send):
    result = send("Remove the last one")
    assert result["cart"]["items"] == []
    assert "which dish" in result["assistant_message"].lower()


def test_ambiguous_reference_asks_and_answer_completes_the_request(send):
    send("Add a masala dosa and a paneer tikka")
    asked = send("Make one of them less spicy")
    assert asked["requires_clarification"]
    assert "Masala Dosa" in asked["assistant_message"] and "Paneer Tikka" in asked["assistant_message"]
    assert all(l["instruction"] == "" for l in asked["cart"]["items"])
    done = send("the dosa")
    assert sorted(lines(done)) == [("masala-dosa", 1, "mild"), ("paneer-tikka", 1, "")]


def test_reference_is_narrowed_by_what_the_dish_supports(send):
    send("Add a masala dosa and a coffee")
    # Coffee cannot be made less spicy, so "one of them" can only be the dosa.
    assert sorted(lines(send("Make one of them less spicy"))) == [("filter-coffee", 1, ""), ("masala-dosa", 1, "mild")]


def test_singular_reference_means_the_most_recent_dish(send):
    send("Give me masala dosa and paneer tikka")
    assert send("Make it less spicy")["cart"]["items"][-1]["instruction"] == "mild"


def test_describe_and_price_follow_up_on_a_recommendation(send):
    recommended = send("What do you recommend?")["recommended_items"]
    second = recommended[1]
    described = send("Tell me more about the second one")
    assert second["names"]["en-IN"] in described["assistant_message"]
    assert second["descriptions"]["en-IN"] in described["assistant_message"]
    assert second["names"]["en-IN"] in send("How much is it?")["assistant_message"]
    assert lines(send("Add it")) == [(second["id"], 1, "")]


def test_memory_snapshot_reports_structured_context(send):
    send("What do you recommend?")
    send("Add two of those")
    result = send("What's my total?", diagnostics=True)
    snapshot = result["diagnostics"]["memory"]
    assert snapshot["recommendation"]["lead"] == snapshot["recent_events"][-1]["item"]
    assert snapshot["cart"]["lines"] and snapshot["confirmation"]["awaiting"] is False
    assert snapshot["language"] == "en-IN" and snapshot["turn"] == 3


def test_sessions_never_share_context(client):
    table_a, table_b = new_session(client, 5), new_session(client, 6)
    say(client, table_a, "What do you recommend?")
    say(client, table_a, "Add a masala dosa")
    other = say(client, table_b, "Add two of those")
    assert other["cart"]["items"] == []
    assert say(client, table_b, "Remove the last one")["cart"]["items"] == []
    assert lines(say(client, table_a, "Add another one")) == [("masala-dosa", 2, "")]


def test_context_expires_after_inactivity(send, monkeypatch):
    send("What do you recommend?")
    monkeypatch.setattr(mem, "TTL_SECONDS", -1)
    result = send("Add two of those")
    assert result["cart"]["items"] == []


def test_context_survives_a_language_switch(client):
    sid = new_session(client)
    lead = say(client, sid, "What do you recommend?")["recommended_items"][0]["id"]
    result = say(client, sid, "उनमें से दो दीजिए", "hi-IN")
    assert lines(result) == [(lead, 2, "")]
    assert result["language"] == "hi-IN"


# --- 3. Multiple instructions in one request -------------------------------------------------

def test_list_with_commas_and_conjunctions(send):
    result = send("Add two masala dosas, one paneer tikka and three filter coffees")
    assert lines(result) == [("masala-dosa", 2, ""), ("paneer-tikka", 1, ""), ("filter-coffee", 3, "")]


def test_add_and_remove_in_one_request_uses_the_dosa_already_ordered(send):
    send("Add two masala dosas and two filter coffees")
    result = send("Add one dosa and remove one coffee")
    assert lines(result) == [("masala-dosa", 3, ""), ("filter-coffee", 1, "")]
    assert "removed 1 × Filter Coffee" in result["assistant_message"]
    assert "added 1 × Masala Dosa" in result["assistant_message"]


def test_modify_and_add(send):
    send("Add two masala dosas")
    result = send("Make one dosa less spicy and add two idlis")
    assert sorted(lines(result)) == [("idli", 2, ""), ("masala-dosa", 1, ""), ("masala-dosa", 1, "mild")]


def test_remove_and_replace_it(send):
    send("Add a paneer tikka")
    result = send("Remove the paneer tikka and replace it with a masala dosa")
    assert lines(result) == [("masala-dosa", 1, "")]


def test_add_three_but_one_without_sugar_then_keep_the_rest(send):
    result = send("Add three coffees, but make one without sugar")
    assert sorted(lines(result)) == [("filter-coffee", 1, "no_sugar"), ("filter-coffee", 2, "")]
    assert "1 with no sugar" in result["assistant_message"]
    kept = send("Keep everything else the same")
    assert kept["intent"] == "VIEW_CART" and lines(kept) == lines(result)
    assert not kept["requires_confirmation"] and kept["conversation_state"] != "AWAITING_CONFIRMATION"


def test_swap_and_instead_of(send):
    send("Add an idli")
    assert lines(send("Swap the idli for a vada")) == [("medu-vada", 1, "")]
    send("Add a coffee")
    assert lines(send("Give me a masala chai instead of the coffee")) == [("medu-vada", 1, ""), ("masala-chai", 1, "")]


def test_unsupported_preparation_in_a_plan_changes_nothing(send):
    send("Add a coffee")
    result = send("Add two idlis and make the coffee less spicy")
    assert lines(result) == [("filter-coffee", 1, "")]
    assert "isn’t supported" in result["assistant_message"]
    assert "haven't changed anything" in result["assistant_message"]


def test_unavailable_item_in_a_plan_changes_nothing_and_offers_an_alternative(client, send):
    client.patch("/api/v1/admin/menu/paneer-butter-masala", json={"available": False})
    result = send("Add two idlis and also add a paneer butter masala")
    assert result["cart"]["items"] == []
    assert "Paneer Tikka" in result["assistant_message"]


def test_ambiguous_dish_in_a_plan_waits_then_runs_the_whole_plan(send):
    send("Add two coffees")
    asked = send("Remove one coffee and add a dosa")
    assert asked["requires_clarification"] and lines(asked) == [("filter-coffee", 2, "")]
    done = send("rava")
    assert lines(done) == [("filter-coffee", 1, ""), ("rava-dosa", 1, "")]


def test_stale_pending_plan_never_runs_later(send):
    send("Add two coffees")
    send("Remove one coffee and add a dosa")
    send("Add an idli")
    result = send("rava")
    assert ("rava-dosa", 1, "") not in lines(result)
    assert ("filter-coffee", 2, "") in lines(result)


def test_retried_request_is_not_applied_twice(client, sid):
    request_id = str(uuid.uuid4())
    body = {"session_id": sid, "text": "Add one dosa and two coffees. Actually, make that three coffees.",
            "language": "en-IN", "request_id": request_id}
    first = client.post("/api/v1/conversations/message", json=body)
    assert first.status_code == 200
    assert client.post("/api/v1/conversations/message", json=body).status_code == 409
    assert client.get(f"/api/v1/sessions/{sid}/cart").json()["items"] == first.json()["cart"]["items"]


def test_preparation_specific_removal_and_spoken_line_choice(send):
    send("Add two coffees")
    send("Make one without sugar")
    assert lines(send("Remove the coffee without sugar")) == [("filter-coffee", 1, "")]
    send("Add a coffee without sugar")
    asked = send("Remove one coffee")
    assert asked["requires_clarification"] and "with no sugar" in asked["assistant_message"]
    assert "cart controls" not in asked["assistant_message"]
    assert lines(send("plain")) == [("filter-coffee", 1, "no_sugar")]


def test_regional_multi_step_requests(client):
    sid = new_session(client)
    say(client, sid, "दो मसाला डोसा और तीन फ़िल्टर कॉफ़ी चाहिए", "hi-IN")
    assert lines(say(client, sid, "एक कॉफ़ी हटाओ और एक इडली जोड़ो", "hi-IN")) == [
        ("masala-dosa", 2, ""), ("filter-coffee", 2, ""), ("idli", 1, "")]
    sid = new_session(client)
    say(client, sid, "ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಮತ್ತು ಒಂದು ಕಾಫಿ ಕೊಡಿ", "kn-IN")
    assert lines(say(client, sid, "ಕಾಫಿ ತೆಗೆದುಹಾಕಿ ಮತ್ತು ಎರಡು ಇಡ್ಲಿ ಸೇರಿಸಿ", "kn-IN")) == [
        ("masala-dosa", 2, ""), ("idli", 2, "")]


# --- 4. Self-corrections ------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "lang", "expected"), [
    ("Add two coffees. Actually, make that three.", "en-IN", [("filter-coffee", 3, "")]),
    ("One masala dosa, no wait, make it two.", "en-IN", [("masala-dosa", 2, "")]),
    ("Add two coffees and one paneer tikka. Actually, remove the paneer tikka.", "en-IN", [("filter-coffee", 2, "")]),
    ("Two masala dosas, no sorry, rava dosas", "en-IN", [("rava-dosa", 2, "")]),
    ("Add a coffee. Actually, remove the coffee.", "en-IN", []),
    ("दो कॉफ़ी, नहीं नहीं, तीन कॉफ़ी", "hi-IN", [("filter-coffee", 3, "")]),
    ("ಎರಡು ಕಾಫಿ, ಇಲ್ಲ ಇಲ್ಲ, ಮೂರು ಕಾಫಿ", "kn-IN", [("filter-coffee", 3, "")]),
])
def test_only_the_final_intent_is_executed(client, text, lang, expected):
    assert lines(say(client, new_session(client), text, lang)) == expected


def test_correcting_a_planned_addition_keeps_what_was_already_ordered(send):
    send("Add a paneer tikka")
    result = send("Add two coffees and one paneer tikka. Actually, remove the paneer tikka.")
    assert lines(result) == [("paneer-tikka", 1, ""), ("filter-coffee", 2, "")]


def test_final_preparation_wins(send):
    send("Add two masala dosas")
    result = send("Make one dosa spicy. Actually, less spicy.")
    assert sorted(lines(result)) == [("masala-dosa", 1, ""), ("masala-dosa", 1, "mild")]


def test_correction_of_the_previous_turn(send):
    send("Add two coffees")
    assert lines(send("Actually, make that three")) == [("filter-coffee", 3, "")]
    send("Add two masala dosas")
    send("Make one less spicy")
    assert ("masala-dosa", 1, "extra_spicy") in lines(send("Sorry, I meant extra spicy"))
    send("Add a plain dosa")
    result = send("No, a rava dosa")
    assert ("rava-dosa", 1, "") in lines(result) and not any(l[0] == "plain-dosa" for l in lines(result))


def test_correction_of_the_previous_turn_adds_to_existing_quantity_correctly(send):
    send("Add a coffee")
    send("Add two coffees")
    # The *addition* of two is corrected to three: 1 + 3, never 1 + 2 + 3.
    assert lines(send("Actually, make that three")) == [("filter-coffee", 4, "")]


# --- 7. Transaction safety -----------------------------------------------------------------------

def test_planner_edits_after_review_require_a_fresh_review(send):
    send("Add a coffee")
    assert send("Confirm my order")["requires_confirmation"]
    changed = send("Actually, add another coffee")
    assert not changed["requires_confirmation"] and changed["cart"]["requires_confirmation"] is False
    attempt = send("Yes confirm")
    assert attempt["order"] is None
    review = send("Confirm my order")
    assert "₹100" in review["assistant_message"]
    assert send("Yes confirm")["order"]["total_paise"] == 10000


@pytest.mark.parametrize("text", [
    "Add a coffee and confirm my order", "Add a coffee. Yes confirm.", "Add two idlis and place my order",
])
def test_compound_requests_never_place_an_order(send, text):
    result = send(text)
    assert result["order"] is None
    assert result["intent"] != "CONFIRM_ORDER"


def test_quantity_bounds_hold_in_plans(send):
    result = send("Add two coffees. Actually, make that fifty.")
    assert result["cart"]["items"] == []


# --- 5. Grounded recommendations -----------------------------------------------------------------

def test_light_not_spicy_pairing_and_similar_are_grounded(client, send):  # noqa: PLR0914
    menu = {i["id"]: i for i in client.get("/api/v1/restaurants/1/menu").json()["items"]}
    light = send("I want something light")
    assert light["recommended_items"] and all("light" in i["tags"] for i in light["recommended_items"])
    not_spicy = send("I don't want anything spicy")
    assert not_spicy["recommended_items"] and all("spicy" not in i["tags"] for i in not_spicy["recommended_items"])
    later = send("What do you recommend?")
    assert all("spicy" not in i["tags"] for i in later["recommended_items"])
    pairing = send("What goes well with coffee?")
    assert pairing["recommended_items"]
    for item in pairing["recommended_items"]:
        assert ("pairs:filter-coffee" in menu[item["id"]]["tags"]
                or f"pairs:{item['id']}" in menu["filter-coffee"]["tags"])
    # The stated "nothing spicy" preference still applies: Paneer Tikka is tagged spicy.
    assert "Paneer Tikka" not in send("Is there something similar to paneer butter masala?")["assistant_message"]
    fresh = new_session(client)
    similar = say(client, fresh, "Is there something similar to paneer butter masala?")
    assert similar["recommended_items"][0]["id"] == "paneer-tikka"
    assert "paneer" in similar["assistant_message"]
    assert all(i["category"] == "mains" or i["ingredients"][0] == "paneer" for i in similar["recommended_items"])


def test_budget_question_is_not_mistaken_for_an_order(send):
    result = send("What can I get under 200 rupees?")
    assert result["cart"]["items"] == []
    assert all(i["price_paise"] < 20000 for i in result["recommended_items"])


def test_no_bestseller_claim_without_sales_data(send):
    for text in ("What do you recommend?", "What is your speciality?", "What's your bestseller?"):
        reply = send(text)["assistant_message"].lower()
        assert "bestseller" not in reply.replace("enough order history to name a bestseller", "")
        assert "best seller" not in reply and "most popular" not in reply


def test_recommendation_lead_skips_dishes_already_ordered(send):
    first = send("What do you recommend?")["recommended_items"][0]["id"]
    send("Add two of those")
    assert send("What do you recommend?")["recommended_items"][0]["id"] != first


def test_unavailable_dishes_are_never_recommended(client, send):
    client.patch("/api/v1/admin/menu/paneer-tikka", json={"available": False})
    assert "paneer-tikka" not in [i["id"] for i in send("What do you recommend?")["recommended_items"]]
    assert "Paneer Tikka" not in send("Is there something similar to paneer butter masala?")["assistant_message"]


# --- Migration ---------------------------------------------------------------------------------

def test_existing_database_gains_menu_tags_without_losing_edits(tmp_path):
    path = tmp_path / "old.db"
    initialize(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE menu_items SET price_paise=9999 WHERE id='idli'")
        db.execute("ALTER TABLE menu_items DROP COLUMN tags")
    initialize(path)
    with sqlite3.connect(path) as db:
        price, tags = db.execute("SELECT price_paise, tags FROM menu_items WHERE id='idli'").fetchone()
    assert price == 9999 and "light" in tags


@pytest.mark.parametrize(("text", "lang"), [
    ("Don't add any coffee.", "en-IN"), ("I don't want two masala dosas", "en-IN"),
    ("मुझे कॉफी नहीं चाहिए।", "hi-IN"), ("ನನಗೆ ಕಾಫಿ ಬೇಡ.", "kn-IN"), ("I like the sound of the masala dosa.", "en-IN"),
])
def test_negated_or_musing_phrases_never_add(client, text, lang):
    assert say(client, new_session(client), text, lang)["cart"]["items"] == []


# --- Structural fixes found by the held-out evaluation ---------------------------------------------

def test_cue_words_inside_dish_names_are_not_questions(send):
    send("Add a chicken biryani")
    assert lines(send("Replace the chicken biryani with a veg biryani")) == [("veg-biryani", 1, "")]


def test_conjunction_before_a_bare_verb_means_more(client):
    sid = new_session(client)
    say(client, sid, "दो इडली और एक वडा चाहिए", "hi-IN")
    assert sorted(lines(say(client, sid, "एक इडली और दे दो", "hi-IN"))) == [("idli", 3, ""), ("medu-vada", 1, "")]


def test_both_applies_a_preparation_to_every_dish_named(send):
    result = send("Add a gobi manchurian and a chicken tikka, both mild")
    assert sorted(lines(result)) == [("chicken-tikka", 1, "mild"), ("gobi-manchurian", 1, "mild")]


def test_reverting_to_the_standard_preparation(send):
    result = send("Add a chicken biryani extra spicy. Actually, normal spice is fine.")
    assert lines(result) == [("chicken-biryani", 1, "")]


def test_a_dish_asked_about_becomes_the_reference(send):
    answer = send("Is the dal tadka spicy?")
    assert "Dal Tadka" in answer["assistant_message"] and answer["cart"]["items"] == []
    assert lines(send("Add one of it, less spicy")) == [("dal-tadka", 1, "mild")]


def test_spiciness_answers_come_only_from_configured_tags(send):
    assert "spicy" in send("Is the chicken tikka spicy?")["assistant_message"]
    assert "isn't marked as spicy" in send("Is the idli spicy?")["assistant_message"]


# --- Optional Stage 3 (constrained proposer) is validated and fails closed --------------------------

class Scripted:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def propose(self, utterance, language, items, lines, focus):
        self.calls.append(utterance)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def with_fallback(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    def build(provider):
        # Stage 3 is consulted only when every deterministic stage fails; these tests pin the sparse model so that
        # "Grab me a lime soda" stays a Stage-1 failure (the semantic layer would understand it).
        from dataclasses import replace
        client = TestClient(create_app(replace(settings, meaning_model=""), fallback_provider=provider))
        client.__enter__()
        sid = new_session(client)
        return client, sid
    return build


def test_stage3_is_only_consulted_when_every_deterministic_stage_fails(with_fallback):
    provider = Scripted({"kind": "order_change", "actions": [
        {"op": "add", "item": "lime-soda", "quantity": 1, "preparation": ""}]})
    client, sid = with_fallback(provider)
    assert lines(say(client, sid, "Add two idlis")) == [("idli", 2, "")]
    assert say(client, sid, "What do you recommend?")["recommended_items"]
    assert provider.calls == []
    result = say(client, sid, "Grab me a lime soda", diagnostics=True)
    assert provider.calls == ["Grab me a lime soda"]
    assert ("lime-soda", 1, "") in lines(result) and result["diagnostics"]["stage"] == "llm_fallback"


@pytest.mark.parametrize("proposal", [
    None, "add everything", {"kind": "other", "actions": []},
    {"kind": "order_change", "actions": [{"op": "confirm", "item": "idli", "quantity": 1, "preparation": ""}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "pizza", "quantity": 1, "preparation": ""}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "idli", "quantity": 99, "preparation": ""}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "idli", "quantity": True, "preparation": ""}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "filter-coffee", "quantity": 1, "preparation": "mild"}]},
    {"kind": "order_change", "actions": [{"op": "remove", "item": "idli", "quantity": None, "preparation": ""}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "idli", "quantity": 1, "preparation": "",
                                          "price_paise": 1}]},
    {"kind": "order_change", "actions": [{"op": "add", "item": "idli", "quantity": 1, "preparation": ""}] * 7},
    RuntimeError("model crashed"),
])
def test_stage3_proposals_are_validated_and_fail_closed(with_fallback, proposal):
    client, sid = with_fallback(Scripted(proposal))
    result = say(client, sid, "Grab me something nice")
    assert result["cart"]["items"] == [] and result["order"] is None


def test_stage3_cannot_place_an_order_or_bypass_review(with_fallback):
    provider = Scripted({"kind": "order_change", "actions": [
        {"op": "add", "item": "idli", "quantity": 1, "preparation": ""}]})
    client, sid = with_fallback(provider)
    say(client, sid, "Add a coffee")
    assert say(client, sid, "Confirm my order")["requires_confirmation"]
    result = say(client, sid, "Grab me an idli as well")
    assert result["order"] is None and not result["cart"]["requires_confirmation"]
    assert say(client, sid, "Yes confirm")["order"] is None


@pytest.mark.parametrize("text", [
    "Add 1 idli & 1 pizza", "Add an idli. Also add a pizza.", "Two coffees and a burger", "Add a vada, actually a croissant",
])
def test_an_unmatched_dish_anywhere_changes_nothing(send, text):
    assert send(text)["cart"]["items"] == []
