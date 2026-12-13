"""First-attempt reliability (targeted fix after 7ff5d40, docs/FIRST_ATTEMPT_RELIABILITY.md).

Reported in manual microphone testing: a self-correction that names a dish not yet planned ("...actually make it two
chicken biryani and one kesari bath") rolled the whole request back; code-mixed dish names ("paneer ടിക്ക",
"पनीर butter मसाला") were grounded on the generic word alone, so the cart picked a different paneer dish; reductions
("reduce one ...") were read as absolute totals. Wordings here differ from the held-out evaluation set
(scripts/reliability-eval.py), which is never used as test data.
"""
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import connection, initialize, menu
from app.intelligence import Advisor, verify_gloss
from app.main import create_app
from app.sarvam import SarvamClient
from app.understanding import QUANTITIES, matches, normalize
from conftest import authorize
from test_intelligence import KEY, Chat, act, advice, lines


@pytest.fixture
def seeded(client, sid):
    def seeded(cart):
        for item, quantity in cart.items():
            response = client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
            assert response.status_code == 201, response.text
    return seeded


def stored(client, sid):
    return {l["item_id"]: l["quantity"] for l in client.get(f"/api/v1/sessions/{sid}/cart").json()["items"]}


# --------------------------------------------------------------------------- compound self-corrections

def test_a_correction_naming_a_new_dish_adds_it_against_the_evolving_plan(send, client, sid):
    result = send("Add one rava dosa, one filter coffee and actually make it three filter coffees and one gulab jamun")
    assert stored(client, sid) == {"rava-dosa": 1, "filter-coffee": 3, "gulab-jamun": 1}
    assert "isn’t in your current order" not in result["assistant_message"]


def test_in_a_correction_a_dish_already_in_the_cart_keeps_the_absolute_meaning(send, client, sid, seeded):
    seeded({"gulab-jamun": 3})
    send("Add one idli, actually make it two idlis and one gulab jamun")
    # "...and one gulab jamun" about a dish already ordered states its total: 3 -> 1, never 3 + 1.
    assert stored(client, sid) == {"gulab-jamun": 1, "idli": 2}


def test_i_meant_corrects_the_planned_dish_of_the_same_kind(send, client, sid):
    send("a plain dosa and a masala chai, sorry, I meant rava dosa")
    assert stored(client, sid) == {"rava-dosa": 1, "masala-chai": 1}


def test_actually_no_leave_it_withdraws_the_planned_removal(send, client, sid, seeded):
    seeded({"idli": 2, "filter-coffee": 1})
    result = send("take off the idlis, actually no, leave it")
    assert stored(client, sid) == {"idli": 2, "filter-coffee": 1}
    assert result["requires_confirmation"] is False


def test_make_the_dish_n_sets_the_total_of_a_dish_planned_this_turn(send, client, sid):
    send("add a masala chai and two idlis, then make the idlis four")
    assert stored(client, sid) == {"masala-chai": 1, "idli": 4}


def test_an_unfollowable_correction_changes_nothing_and_asks_again(send, client, sid, seeded):
    seeded({"gulab-jamun": 2})
    result = send("take off the gulab jamun, sorry, never mind")
    # Before the fix the simple parser, which cannot see corrections, removed the gulab jamun.
    assert stored(client, sid) == {"gulab-jamun": 2}
    # "Never mind" is now understood as withdrawing the planned removal (dialogue.Planner.undo); either way nothing
    # changes and the reply says so.
    assert ("haven't changed anything" in result["assistant_message"]
            or "stays as it was" in result["assistant_message"])


def test_add_then_remove_some_of_those_in_one_breath(send, client, sid):
    send("add four masala chai and take off one of those")
    assert stored(client, sid) == {"masala-chai": 3}


# --------------------------------------------------------------------------- reductions: relative vs absolute

@pytest.mark.parametrize("said, start, expected", [
    ("please reduce two idlis", {"idli": 5}, {"idli": 3}),
    ("reduce the idlis to two", {"idli": 5}, {"idli": 2}),             # "to N" states the total
    ("इडली एक कम कीजिए", {"idli": 3}, {"idli": 2}),
    ("ಎರಡು ಕಾಫಿ ಕಮ್ಮಿ ಮಾಡಿ", {"filter-coffee": 3}, {"filter-coffee": 1}),
])
def test_a_counted_reduction_takes_that_many_off(send, client, sid, seeded, said, start, expected):
    seeded(start)
    send(said)
    assert stored(client, sid) == expected


def test_a_reduction_without_a_count_asks_how_many(send, client, sid, seeded):
    seeded({"masala-chai": 3})
    result = send("reduce the masala chai")
    assert stored(client, sid) == {"masala-chai": 3}
    assert "?" in result["assistant_message"]


# --------------------------------------------------------------------------- dish grounding

@pytest.fixture
def items(tmp_path):
    initialize(tmp_path / "m.db")
    with connection(tmp_path / "m.db") as db:
        return {i["id"]: i for i in menu(db)}


@pytest.mark.parametrize("said, dish", [
    ("രണ്ട് chicken ബിരിയാണി വേണം", "chicken-biryani"),
    ("दो chicken बिरयानी", "chicken-biryani"),
    ("ಒಂದು butter ನಾನ್", "butter-naan"),
    ("ఒక paneer టిక్కా", "paneer-tikka"),
    ("paneer ടിക്ക", "paneer-tikka"),
    ("पनीर butter मसालों को", "paneer-butter-masala"),  # inflected: the distinguishing word narrows "paneer"
])
def test_code_mixed_dish_names_are_grounded_exactly(items, said, dish):
    found, ambiguous = matches(normalize(said), items, False)
    assert [key for *_, key in found] == [dish] and not ambiguous


def test_a_generic_word_is_not_narrowed_by_another_dishs_word(items):
    # "butter" belongs to Butter Naan, claimed as its own dish: "paneer" stays the generic paneer.
    found, ambiguous = matches(normalize("paneer and butter naan"), items, False)
    assert [key for *_, key in found] == ["butter-naan"]
    assert set().union(*ambiguous.values()) == {"paneer-tikka", "paneer-butter-masala"}


def test_native_number_words_are_counts():
    assert QUANTITIES[normalize("ഒരു")] == 1 and QUANTITIES[normalize("இரண்டு")] == 2
    assert QUANTITIES[normalize("మూడు")] == 3


def test_code_mixed_rendering_is_verified(items):
    assert verify_gloss("ഒരു chicken ടിക്ക കുറയ്ക്കണം", "Reduce one chicken tikka.", items, "ml-IN")[0]
    assert not verify_gloss("ഒരു paneer ടിക്ക മാറ്റുക", "Remove one paneer butter masala.", items, "ml-IN")[0]


def test_the_dish_named_is_never_swapped_for_a_namesake_in_the_cart(send, client, sid, seeded):
    seeded({"chicken-tikka": 1, "paneer-butter-masala": 2})
    result = send("take away one paneer tikka")
    assert stored(client, sid) == {"chicken-tikka": 1, "paneer-butter-masala": 2}
    assert "Paneer Tikka" in result["assistant_message"]
    assert "Paneer Butter Masala" not in result["assistant_message"]


def test_hindi_reply_names_the_dish_that_is_not_in_the_order(send, client, sid, seeded):
    seeded({"butter-naan": 1})
    result = send("एक paneer टिक्का निकालो", "hi-IN")
    assert stored(client, sid) == {"butter-naan": 1}
    assert "पनीर टिक्का" in result["assistant_message"]


# --------------------------------------------------------------------------- negative commands

@pytest.mark.parametrize("said, start", [
    ("never take the masala chai off", {"masala-chai": 1}),
    ("इडली मत निकालो", {"idli": 2}),
    ("ಕಾಫಿ ತೆಗೆಯಬೇಡಿ", {"filter-coffee": 1}),
])
def test_a_negated_removal_keeps_the_dish_and_does_not_offer_to_remove_it(send, client, sid, seeded, said, start):
    seeded(start)
    result = send(said)
    assert stored(client, sid) == start
    assert "?" not in result["assistant_message"]


def test_no_then_a_removal_is_still_a_removal(send, client, sid, seeded):
    seeded({"filter-coffee": 2, "idli": 1})
    send("no, remove one coffee")
    assert stored(client, sid) == {"filter-coffee": 1, "idli": 1}


# --------------------------------------------------------------------------- enhanced profile, scripted model

@pytest.fixture
def enhanced(tmp_path):
    chat = Chat()
    settings = replace(Settings(), database=tmp_path / "e.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="enhanced", natural_replies=False, sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)

        def say(text, start, lang="auto"):
            sid = client.post("/api/v1/sessions", json={"table_number": 9}).json()["session_id"]
            for item, quantity in start.items():
                client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
            response = client.post("/api/v1/conversations/message",
                                   json={"session_id": sid, "text": text, "language": lang, "diagnostics": True})
            assert response.status_code == 200, response.text
            return response.json()
        say.chat = chat
        yield say


def test_enhanced_code_mixed_reduction_runs_on_the_first_attempt(enhanced):
    said = "chicken ടിക്ക ഒന്ന് കുറയ്ക്കണം"
    enhanced.chat.script[said] = advice("Reduce chicken tikka by one.", "REMOVE", language="ml-IN",
                                        actions=[act("remove", "chicken-tikka", 1)], confidence="medium")
    result = enhanced(said, {"chicken-tikka": 3, "butter-naan": 1})
    assert lines(result) == [("butter-naan", 1, ""), ("chicken-tikka", 2, "")]


def test_enhanced_model_reading_a_namesake_is_not_offered(enhanced):
    said = "ഒരു paneer tikka ഒഴിവാക്കുക"
    # A wrong reading on purpose: the customer named Paneer Tikka (not ordered), the model read Paneer Butter Masala.
    enhanced.chat.script[said] = advice("Remove one paneer butter masala.", "REMOVE", language="ml-IN",
                                        actions=[act("remove", "paneer-butter-masala", 1)], confidence="medium")
    result = enhanced(said, {"chicken-tikka": 1, "paneer-butter-masala": 2})
    assert lines(result) == [("chicken-tikka", 1, ""), ("paneer-butter-masala", 2, "")]
    assert "Paneer Butter Masala" not in result["assistant_message"]


def test_enhanced_absolute_model_op_for_a_relative_reduction_is_not_applied(enhanced):
    said = "ரெண்டு காபி குறைங்க"
    enhanced.chat.script[said] = advice("Reduce two coffees.", "CHANGE_QTY", language="ta-IN",
                                        actions=[act("set", "filter-coffee", 2)], confidence="high")
    result = enhanced(said, {"filter-coffee": 5})
    assert lines(result) in ([("filter-coffee", 3, "")], [("filter-coffee", 5, "")])  # Done right, or read back.
    assert lines(result) != [("filter-coffee", 2, "")]


def test_enhanced_correction_with_a_new_dish_and_a_matching_model_reading(enhanced):
    said = "One idli and one masala chai, actually make it two masala chai and one filter coffee"
    enhanced.chat.script[said] = advice("One idli, two masala chai and one filter coffee.", "ADD",
                                        actions=[act("add", "idli", 1), act("add", "masala-chai", 2),
                                                 act("add", "filter-coffee", 1)])
    result = enhanced(said, {})
    assert lines(result) == [("filter-coffee", 1, ""), ("idli", 1, ""), ("masala-chai", 2, "")]


def test_enhanced_provider_failure_falls_back_without_a_wrong_change(tmp_path):
    chat = Chat(status=429)
    settings = replace(Settings(), database=tmp_path / "f.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", natural_replies=False, sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 5}).json()["session_id"]
        reply = client.post("/api/v1/conversations/message", json={
            "session_id": sid, "text": "Add a plain dosa and a lime soda, actually make it two lime sodas"}).json()
        assert {l["item_id"]: l["quantity"] for l in reply["cart"]["items"]} == {"plain-dosa": 1, "lime-soda": 2}
        malayalam = client.post("/api/v1/conversations/message", json={
            "session_id": sid, "text": "ഒരു ദോശ ഒഴിവാക്കുക"}).json()
        assert {l["item_id"]: l["quantity"] for l in malayalam["cart"]["items"]} == {"plain-dosa": 1, "lime-soda": 2}


# --------------------------------------------------------------------------- live check (2026-12-12), replayed
# The model's live readings dropped the customer's self-correction; every dish and number in them is in the words,
# so corroboration alone committed them. These replay those exact readings.

def test_enhanced_reading_that_ignores_a_quantity_correction_is_not_committed(enhanced):
    said = "Add two filter coffees and one idli, actually just one coffee."
    enhanced.chat.script[said] = advice("Add two filter coffees and one idli.", "ADD",
                                        actions=[act("add", "filter-coffee", 2), act("add", "idli", 1)])
    result = enhanced(said, {"gulab-jamun": 1})
    assert sorted(lines(result)) == [("filter-coffee", 1, ""), ("gulab-jamun", 1, ""), ("idli", 1, "")]


def test_enhanced_reading_that_ignores_keep_it_does_not_remove(enhanced):
    said = "Add two idlis and remove the medu vada, actually no, keep it."
    enhanced.chat.script[said] = advice("Add two idlis and remove the medu vada.", "ADD",
                                        actions=[act("add", "idli", 2), act("remove", "medu-vada", 1)])
    result = enhanced(said, {"medu-vada": 1})
    assert sorted(lines(result)) == [("idli", 2, ""), ("medu-vada", 1, "")]


def test_keep_the_named_dish_withdraws_its_removal(send, client, sid, seeded):
    seeded({"medu-vada": 1})
    send("Remove the medu vada and add two idlis, actually no, keep the vada.")
    assert stored(client, sid) == {"medu-vada": 1, "idli": 2}


def test_dish_less_is_a_reduction(send, client, sid, seeded):
    seeded({"paneer-tikka": 3})
    send("One paneer tikka less.")
    assert stored(client, sid) == {"paneer-tikka": 2}


def test_dish_less_for_an_absent_dish_says_so_and_offers_nothing(send, client, sid, seeded):
    seeded({"chicken-tikka": 1})
    result = send("One paneer tikka less.")
    assert stored(client, sid) == {"chicken-tikka": 1}
    assert "Paneer Tikka" in result["assistant_message"] and "add" not in result["assistant_message"].lower()


def test_less_spicy_is_not_a_reduction(send, client, sid, seeded):
    seeded({"paneer-tikka": 2})
    send("make the paneer tikka less spicy")
    assert sum(stored(client, sid).values()) == 2
