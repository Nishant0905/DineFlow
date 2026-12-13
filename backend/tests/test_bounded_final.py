"""Final bounded pass (docs/TRANSACTION_RELIABILITY.md, "Final bounded pass"): the four open behaviours of final5,
each as a general rule with multilingual variations, plus a direct trigger of the agreed-but-incomplete safeguard.

1. A dish named only by a word several menu dishes share ("add a dosa") is asked about unless the cart, the dish in
   focus, an offer or the menu's own descriptions settle it. A cloud model's pick never bypasses the check.
2. A negated reduction ("कॉफ़ी कम मत करो") keeps the quantity: no offer, no add-or-remove question.
3. "Wait, keep it" right after a removal puts back exactly what the previous turn took off. "Leave it" there is
   two-way and is asked about specifically; after an addition it keeps the dish with no question.
4. A reduction with no number ("fewer idlis") asks how many servings to take off; a bare number answers it.
"""
from dataclasses import replace
from pathlib import Path
import tempfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import connection, initialize, menu
from app.intelligence import Advisor
from app.main import create_app
from app.sarvam import SarvamClient
from app.transaction_meaning import negated_change, recent_reversal, unaccounted, unspecified_reduction, varieties
from conftest import authorize
from test_intelligence import KEY, Chat, act, advice


def counts(result):
    out = {}
    for line in result["cart"]["items"]:
        out[line["item_id"]] = out.get(line["item_id"], 0) + line["quantity"]
    return out


def seed(client, sid, **dishes):
    for item, quantity in dishes.items():
        response = client.post(f"/api/v1/sessions/{sid}/cart/items",
                               json={"item_id": item.replace("_", "-"), "quantity": quantity})
        assert response.status_code == 201, response.text


@pytest.fixture(scope="module")
def items():
    path = Path(tempfile.mkdtemp()) / "t.db"
    initialize(path)
    with connection(path) as db:
        return {i["id"]: i for i in menu(db)}


@pytest.fixture
def enhanced(tmp_path):
    """Enhanced profile with a scripted model. ``session()`` returns a send function bound to one new session."""
    chat = Chat()
    settings = replace(Settings(), database=tmp_path / "e.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="enhanced", natural_replies=False, sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)

        def session(**start):
            sid = client.post("/api/v1/sessions", json={"table_number": 9}).json()["session_id"]
            seed(client, sid, **start)

            def say(text, reading=None, lang="auto"):
                if reading is not None:
                    chat.script[text] = reading
                response = client.post("/api/v1/conversations/message",
                                       json={"session_id": sid, "text": text, "language": lang, "diagnostics": True})
                assert response.status_code == 200, response.text
                return response.json()
            return say
        session.chat = chat
        yield session


# --------------------------------------------------------------------------- 1. ambiguous dish names

@pytest.mark.parametrize("said", ["Add a dosa", "एक डोसा जोड़ दो", "ಒಂದು ದೋಸೆ ಸೇರಿಸಿ", "ஒரு தோசை சேர்க்கவும்",
                                  "ఒక దోశ వేయండి", "ഒരു ദോശ ചേർക്കൂ"])
def test_a_shared_dish_word_has_several_varieties(items, said):
    assert set(varieties(said, "masala-dosa", items)) == {"masala-dosa", "plain-dosa", "rava-dosa"}


@pytest.mark.parametrize("said", ["Add a masala dosa", "मसाला डोसा जोड़ दो", "ಮಸಾಲೆ ದೋಸೆ ಸೇರಿಸಿ",
                                  "sort me out with a couple of them crispy masala ones"])
def test_a_dish_named_in_full_or_described_by_the_menu_is_not_ambiguous(items, said):
    assert varieties(said, "masala-dosa", items) == []


def test_the_menu_description_can_settle_the_variety(items):
    assert varieties("a spicy dosa please", "rava-dosa", items) == []  # Rava dosa is the one tagged spicy.
    assert varieties("a spicy dosa please", "masala-dosa", items)  # ... so the model's masala pick is not settled.


@pytest.mark.parametrize(("said", "lang"), [("Add a dosa", "en-IN"), ("एक डोसा जोड़ दो", "hi-IN"),
                                            ("ಒಂದು ದೋಸೆ ಸೇರಿಸಿ", "kn-IN"), ("ഒരു ദോശ ചേർക്കൂ", "ml-IN"),
                                            ("ஒரு தோசை சேர்க்கவும்", "ta-IN")])
def test_the_models_pick_of_a_variety_is_never_committed(enhanced, said, lang):
    say = enhanced()
    result = say(said, advice("Add a masala dosa.", "ADD", language=lang, actions=[act("add", "masala-dosa", 1)]))
    assert counts(result) == {}
    assert result["requires_clarification"] or "?" in result["assistant_message"]
    # The question is about which dosa, never "Shall I add 1 × Masala Dosa?".
    assert "Shall I add" not in result["assistant_message"]


def test_the_answer_to_which_dosa_adds_it(enhanced):
    say = enhanced()
    say("Add a dosa", advice("Add a masala dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]))
    assert counts(say("Rava dosa", advice("Rava dosa.", "ADD", actions=[act("add", "rava-dosa", 1)]))) == {
        "rava-dosa": 1}


def test_context_resolves_the_variety_without_a_question(enhanced):
    say = enhanced(masala_dosa=1)
    result = say("Add another dosa", advice("Add another masala dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]))
    assert counts(result) == {"masala-dosa": 2}
    assert not result["requires_clarification"]


def test_a_dish_named_in_full_runs_at_once(enhanced):
    say = enhanced()
    result = say("Add a plain dosa", advice("Add a plain dosa.", "ADD", actions=[act("add", "plain-dosa", 1)]))
    assert counts(result) == {"plain-dosa": 1} and not result["requires_clarification"]


def test_local_profile_asks_which_dosa(client, sid, send):
    result = send("Add a dosa")
    assert counts(result) == {} and result["requires_clarification"]


# --------------------------------------------------------------------------- 2. negated reductions

@pytest.mark.parametrize("said", ["कॉफ़ी कम मत करो", "Don't reduce the coffee", "don't take the coffee off",
                                  "ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಬೇಡಿ", "காபி குறைக்காதீங்க", "కాఫీ తగ్గించకండి"])
def test_a_negated_change_keeps_the_dish(items, said):
    assert negated_change(said, items, [{"item_id": "filter-coffee", "quantity": 2}]) == ["filter-coffee"]


@pytest.mark.parametrize("said", ["Don't reduce the coffee, add an idli", "Don't reduce the coffee to one",
                                  "no coffee", "कॉफ़ी कम करो", "don't reduce the idli"])
def test_anything_more_is_not_a_plain_negated_change(items, said):
    assert negated_change(said, items, [{"item_id": "filter-coffee", "quantity": 2}]) is None


@pytest.mark.parametrize(("said", "lang"), [("कॉफ़ी कम मत करो", "hi-IN"), ("Don't reduce the coffee", "en-IN"),
                                            ("ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಬೇಡಿ", "kn-IN")])
def test_negated_reduction_keeps_the_quantity_and_offers_nothing(client, sid, send, said, lang):
    seed(client, sid, filter_coffee=2)
    result = send(said, lang)
    assert counts(result) == {"filter-coffee": 2}
    assert "?" not in result["assistant_message"]  # Never "add or remove?", never "shall I ...?".
    assert send("yes", lang)["cart"]["items"][0]["quantity"] == 2  # No offer was left open.


def test_negated_reduction_with_a_model_reading_the_reduction(enhanced):
    say = enhanced(filter_coffee=2)
    result = say("कॉफ़ी कम मत करो", advice("Reduce the coffee.", "CHANGE_QTY", language="hi-IN",
                                          actions=[act("remove", "filter-coffee", 1)]))
    assert counts(result) == {"filter-coffee": 2} and "?" not in result["assistant_message"]


# --------------------------------------------------------------------------- 3. reversing the previous change

REMOVED = [{"turn": 3, "item": "butter-naan", "instruction": "", "delta": -1}]


@pytest.mark.parametrize("said", ["Wait, keep it", "No, keep it", "keep the butter naan", "रुको, रख लो",
                                  "ಇಟ್ಟುಕೊಳ್ಳಿ", "ఉంచండి"])
def test_keep_after_a_removal_restores_it(items, said):
    kind, ops = recent_reversal(said, items, [{"item_id": "dal-tadka", "quantity": 1}], REMOVED)
    assert kind == "restore" and ops == [{"op": "add", "item": "butter-naan", "qty": 1, "instruction": ""}]


@pytest.mark.parametrize("said", ["Leave it", "leave it as it is", "रहने दो", "ಹಾಗೇ ಇರಲಿ", "అలాగే ఉంచండి"])
def test_leave_it_after_a_removal_is_asked_about(items, said):
    assert recent_reversal(said, items, [{"item_id": "dal-tadka", "quantity": 1}], REMOVED)[0] == "ask_restore"


@pytest.mark.parametrize("said", ["Never mind", "forget that", "keep the dal", "keep two naans", "add a naan"])
def test_other_turns_are_not_reversals(items, said):
    # Undo stays with the planner; a dish the previous turn did not touch, a number or a new request: not this rule.
    assert recent_reversal(said, items, [{"item_id": "dal-tadka", "quantity": 1}], REMOVED) is None


@pytest.mark.parametrize(("removal", "keep", "lang"), [
    ("Remove the butter naan", "Wait, keep it", "en-IN"),
    ("बटर नान हटा दो", "रुको, रख लो", "hi-IN"),
    ("ಬಟರ್ ನಾನ್ ತೆಗೆದುಹಾಕಿ", "ಇಟ್ಟುಕೊಳ್ಳಿ", "kn-IN"),
])
def test_wait_keep_it_puts_back_what_was_just_removed(client, sid, send, removal, keep, lang):
    seed(client, sid, butter_naan=2, dal_tadka=1)
    assert counts(send(removal, lang)) == {"dal-tadka": 1}
    result = send(keep, lang)
    assert counts(result) == {"butter-naan": 2, "dal-tadka": 1}  # Exactly the servings taken off.
    assert not result["requires_clarification"]


def test_wait_keep_it_in_the_enhanced_profile(enhanced):
    say = enhanced(butter_naan=1, dal_tadka=1)
    say("Remove the butter naan", advice("Remove the butter naan.", "REMOVE", actions=[act("remove", "butter-naan")]))
    result = say("Wait, keep it", advice("Keep it.", "NONE"))
    assert counts(result) == {"butter-naan": 1, "dal-tadka": 1}


def test_leave_it_after_a_removal_asks_and_yes_restores(client, sid, send):
    seed(client, sid, butter_naan=1, dal_tadka=1)
    send("Remove the butter naan")
    result = send("Leave it")
    assert counts(result) == {"dal-tadka": 1} and "Butter Naan" in result["assistant_message"]
    assert "?" in result["assistant_message"]
    assert counts(send("Yes")) == {"butter-naan": 1, "dal-tadka": 1}


def test_keep_it_after_an_addition_changes_nothing_and_asks_nothing(client, sid, send):
    send("Add a lime soda")
    result = send("Wait, keep it")
    assert counts(result) == {"lime-soda": 1} and "?" not in result["assistant_message"]


def test_keep_it_is_only_about_the_immediately_preceding_change(client, sid, send):
    seed(client, sid, butter_naan=1, dal_tadka=1)
    send("Remove the butter naan")
    send("Add a lime soda")
    assert "butter-naan" not in counts(send("Wait, keep it"))


def test_keep_it_never_touches_a_placed_order(client, sid, send):
    send("Add one butter naan")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    assert order and order["status"] == "NEW"
    placed = client.get(f"/api/v1/orders/{order['id']}").json()
    send("Remove the butter naan")  # About the order with the kitchen: not a cart change.
    result = send("Wait, keep it")
    assert counts(result) == {}  # Nothing is re-added to the new cart from the placed order.
    assert client.get(f"/api/v1/orders/{order['id']}").json() == placed
    # A cart change after the order was placed is still restored, and the placed order stays exactly as it was.
    send("Add a lime soda")
    send("Remove the lime soda")
    assert counts(send("Wait, keep it")) == {"lime-soda": 1}
    assert client.get(f"/api/v1/orders/{order['id']}").json() == placed


# --------------------------------------------------------------------------- 4. reductions with no number

@pytest.mark.parametrize("said", ["Fewer idlis", "reduce the idli", "less idli please", "इडली कम कर दो",
                                  "ಇಡ್ಲಿ ಕಡಿಮೆ ಮಾಡಿ", "இட்லி குறைச்சிடுங்க"])
def test_a_reduction_without_a_number_is_recognised(items, said):
    assert unspecified_reduction(said, items, [{"item_id": "idli", "quantity": 3}]) == "idli"


@pytest.mark.parametrize("said", ["One idli less", "reduce the idli to one", "less spicy idli", "fewer idlis and a vada",
                                  "don't reduce the idli", "reduce the coffee"])
def test_a_number_or_another_instruction_is_not_this_rule(items, said):
    assert unspecified_reduction(said, items, [{"item_id": "idli", "quantity": 3}]) is None


@pytest.mark.parametrize(("said", "answer", "lang"), [("Fewer idlis", "two", "en-IN"), ("इडली कम कर दो", "दो", "hi-IN"),
                                                      ("ಇಡ್ಲಿ ಕಡಿಮೆ ಮಾಡಿ", "ಎರಡು", "kn-IN")])
def test_how_many_is_asked_and_a_number_answers_it(client, sid, send, said, answer, lang):
    seed(client, sid, idli=3)
    result = send(said, lang)
    assert counts(result) == {"idli": 3} and result["requires_clarification"]
    assert "?" in result["assistant_message"]
    assert counts(send(answer, lang)) == {"idli": 1}  # Two servings taken off: 3 -> 1.


def test_the_model_cannot_invent_the_number(enhanced):
    say = enhanced(idli=3)
    result = say("Fewer idlis", advice("Two idlis.", "CHANGE_QTY", actions=[act("set", "idli", 2)]))
    assert counts(result) == {"idli": 3}
    assert "2 ×" not in result["assistant_message"] and "How many" in result["assistant_message"]


def test_a_number_said_runs_at_once(client, sid, send):
    seed(client, sid, idli=3)
    result = send("One idli less")
    assert counts(result) == {"idli": 2} and not result["requires_clarification"]


# --------------------------------------------------------------------------- whole-instruction coverage safeguard

def test_unaccounted_finds_a_named_dish_both_readings_left_out(items):
    said = "remove one idli, add a vada and make the coffee two"
    assert unaccounted([said], {"idli", "medu-vada"}, items) == ["filter-coffee"]
    assert unaccounted([said], {"idli", "medu-vada", "filter-coffee"}, items) == []
    # A dish the words keep, refuse or ask about is accounted for.
    assert unaccounted(["add a vada but leave the coffee alone"], {"medu-vada"}, items) == []
    assert unaccounted(["add a vada, is the coffee hot?"], {"medu-vada"}, items) == []


def test_agreed_but_incomplete_readings_commit_nothing(enhanced, monkeypatch):
    """Direct trigger: the planner and the model agree on a change that leaves a named dish untouched. With today's
    planner this does not arise from natural phrasing (it reads the coffee clause, so the readings disagree); the
    safeguard is defence in depth, so the planner is made to miss the clause here."""
    from app import conversation, dialogue
    real = conversation.plan_turn
    said = "remove one idli, add a vada and make the coffee two"

    def partial(db, sid, raw, *args, **kwargs):
        return real(db, sid, "remove one idli and add a vada" if raw == said else raw, *args, **kwargs)
    monkeypatch.setattr(conversation, "plan_turn", partial)
    monkeypatch.setattr(dialogue, "understood_fully", lambda raw, items: False)
    say = enhanced(idli=2, filter_coffee=1)
    result = say(said, advice("Remove one idli and add a vada.", "REMOVE",
                              actions=[act("remove", "idli", 1), act("add", "medu-vada", 1)]))
    assert result["diagnostics"]["advisory"]["validation"]["decision"] == "agreed_but_incomplete"
    assert result["diagnostics"]["advisory"]["validation"]["left_out"] == ["filter-coffee"]
    assert counts(result) == {"idli": 2, "filter-coffee": 1}  # The savepoint was rolled back: nothing committed.
    assert "Filter Coffee" in result["assistant_message"] and "haven't changed anything" in result["assistant_message"]


# --------------------------------------------------------------------------- context: "same thing again"

def test_same_thing_again_repeats_the_previous_turn_without_a_question(enhanced):
    say = enhanced()
    say("Add a masala dosa and a filter coffee", advice("Add a masala dosa and a filter coffee.", "ADD", actions=[
        act("add", "masala-dosa", 1), act("add", "filter-coffee", 1)]))
    result = say("Same thing again", advice("Same again.", "ADD", actions=[act("add", "masala-dosa", 1),
                                                                         act("add", "filter-coffee", 1)]))
    assert counts(result) == {"masala-dosa": 2, "filter-coffee": 2} and not result["requires_clarification"]


@pytest.mark.parametrize("reading", [
    [act("add", "masala-dosa", 2), act("add", "filter-coffee", 1)],  # More than the previous turn added.
    [act("add", "masala-dosa", 1)],  # Only part of it.
    [act("add", "rava-dosa", 1), act("add", "filter-coffee", 1)],  # A different dish.
])
def test_a_repeat_that_differs_from_the_previous_turn_is_not_committed(enhanced, reading):
    say = enhanced()
    say("Add a masala dosa and a filter coffee", advice("Add a masala dosa and a filter coffee.", "ADD", actions=[
        act("add", "masala-dosa", 1), act("add", "filter-coffee", 1)]))
    result = say("Same thing again", advice("Same again.", "ADD", actions=reading))
    assert counts(result) == {"masala-dosa": 1, "filter-coffee": 1}


def test_a_repeat_after_a_removal_is_not_an_addition(enhanced):
    say = enhanced(idli=2)
    say("Remove one idli", advice("Remove one idli.", "REMOVE", actions=[act("remove", "idli", 1)]))
    result = say("Same thing again", advice("Add an idli.", "ADD", actions=[act("add", "idli", 1)]))
    assert counts(result) == {"idli": 1}
