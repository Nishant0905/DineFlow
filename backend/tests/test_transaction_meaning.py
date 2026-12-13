"""Whole-instruction validation (docs/TRANSACTION_RELIABILITY.md): a cloud reading with real dishes and numbers is
not yet a valid reading. These tests drive each CLASS of model error through the enhanced profile and check the
committed cart and the acknowledgement, never just one sentence."""
import re

import pytest

from app.transaction_meaning import binding_problem, conflicts, guard_offer, quantity_pairs, signals
from tests.test_intelligence import Chat, act, advice, chat, enhanced, items, lines, total  # noqa: F401  (fixtures)


def counts(result):
    return {key: quantity for key, quantity, _ in lines(result)}


def seed(say, text):
    """Fill the cart through the local planner (the default scripted reading is NONE with no actions)."""
    return counts(say(text))


# --------------------------------------------------------------------------- signals and guards (pure)

@pytest.mark.parametrize("text, signal", [
    ("add three coffees, actually just two", "correction"),
    ("remove the dosa, actually leave it", "retain"),
    ("remove everything except the coffee", "exclusion"),
    ("actually forget that last change", "undo"),
    ("don't remove the coffee", "negation"),
    ("कॉफ़ी मत हटाओ", "negation"),
    ("ಕಾಫಿ ತೆಗೆಯಬೇಡಿ", "negation"),
])
def test_structural_signals_are_seen_in_every_language(text, signal):
    assert signal in signals(text)


def test_a_reduction_read_as_an_addition_is_a_conflict(items):
    lines_ = [{"item_id": "paneer-tikka", "quantity": 2}]
    ops = [{"op": "add", "item": "paneer-tikka", "qty": 1}]
    assert conflicts(ops, lines_, items, "one paneer tikka less") == ["paneer-tikka"]
    assert conflicts(ops, lines_, items, "one more paneer tikka") == []


def test_less_spicy_is_not_fewer_servings(items):
    lines_ = [{"item_id": "paneer-tikka", "quantity": 2}]
    assert conflicts([{"op": "add", "item": "paneer-tikka", "qty": 1}], lines_, items,
                     "one more paneer tikka, less spicy") == []


def test_a_read_back_never_offers_to_add_a_dish_asked_to_be_taken_off(items):
    # The live Malayalam failure: "reduce one paneer tikka" with no tikka in the cart became "shall I add one?".
    kept, absent = guard_offer([{"op": "add", "item": "paneer-tikka", "qty": 1}], [], items,
                               "ഒരു പനീർ ടിക്ക കുറയ്ക്കൂ", "Reduce one paneer tikka")
    assert kept == [] and absent == ["paneer-tikka"]
    kept, absent = guard_offer([{"op": "remove", "item": "medu-vada"}], [], items, "remove the vada")
    assert kept == [] and absent == ["medu-vada"]


def test_counts_bind_to_their_own_dish(items):
    assert quantity_pairs("Done — added 1 × Masala Dosa and 2 × Chicken Biryani.", items, "en-IN") == [
        ("masala-dosa", 1), ("chicken-biryani", 2)]
    english = "Done — added 1 × Masala Dosa and 2 × Chicken Biryani. Your total is now ₹600."
    assert binding_problem(english, "Added two masala dosas and one chicken biryani.", items, "en-IN") \
        == "quantity_binding:masala-dosa=2"
    assert binding_problem(english, "One masala dosa and two chicken biryanis, done.", items, "en-IN") is None


# --------------------------------------------------------------------------- adversarial model readings, by class

ADVERSARIAL = [
    # (class, seed, customer words, scripted wrong reading, expected cart)
    ("omitted self-correction", "", "add three coffees, actually just two",
     advice("Add three coffees", "ADD", actions=[act("add", "filter-coffee", 3)]), {"filter-coffee": 2}),
    ("omitted self-correction, compound", "", "add one biryani, actually two, and one coffee",
     advice("Add one biryani and one coffee", "ADD",
            actions=[act("add", "veg-biryani", 1), act("add", "filter-coffee", 1)]), None),
    ("omitted negation", "two filter coffee", "don't remove the coffee",
     advice("Remove the coffee", "REMOVE", actions=[act("remove", "filter-coffee")]), {"filter-coffee": 2}),
    ("omitted retain", "one masala dosa", "remove the dosa, actually leave it",
     advice("Remove the masala dosa", "REMOVE", actions=[act("remove", "masala-dosa")]), {"masala-dosa": 1}),
    ("wrong direction", "two paneer tikka", "one paneer tikka less",
     advice("One more paneer tikka", "ADD", actions=[total("add", "paneer-tikka", 1, 3)]), {"paneer-tikka": 1}),
    ("relative read as absolute", "three filter coffee", "reduce the coffee by one",
     advice("Make it one coffee", "CHANGE_QUANTITY", actions=[act("set", "filter-coffee", 1)]), {"filter-coffee": 2}),
    ("wrong quantity", "", "add two idlis",
     advice("Add three idlis", "ADD", actions=[act("add", "idli", 3)]), {"idli": 2}),
    ("wrong dish", "", "add one plain dosa",
     advice("Add one masala dosa", "ADD", actions=[act("add", "masala-dosa", 1)]), {"plain-dosa": 1}),
    ("partial compound", "", "add two idlis and one filter coffee",
     advice("Add two idlis", "ADD", actions=[act("add", "idli", 2)]), {"idli": 2, "filter-coffee": 1}),
    ("incorrect replacement", "one masala dosa", "I meant plain dosa, not masala dosa",
     advice("Add a plain dosa", "ADD", actions=[act("add", "plain-dosa", 1)]), {"plain-dosa": 1}),
    ("exclusion read as clear", "one filter coffee and two idli", "remove everything except the coffee",
     advice("Clear the cart", "CLEAR"), {"filter-coffee": 1}),
    ("reduce of an absent dish read as add", "two idli", "reduce the vada by one",
     advice("Add one vada", "ADD", actions=[act("add", "medu-vada", 1)]), {"idli": 2}),
    ("negated add", "one lime soda", "don't add another lime soda",
     advice("Add another lime soda", "ADD", actions=[total("add", "lime-soda", 1, 2)]), {"lime-soda": 1}),
    # Classes found by the first unseen final set (83dc4b7), fixed before the second unseen set was run:
    ("correction with a filler", "", "get me four butter naans, oops, I meant three",
     advice("Get me four butter naans", "ADD", actions=[act("add", "butter-naan", 4)]), {"butter-naan": 3}),
    ("correction naming part of a planned dish", "one dal tadka",
     "add a dal tadka and two butter naans, actually no more dal, just the naans",
     advice("Add a dal tadka and two butter naans", "ADD",
            actions=[total("add", "dal-tadka", 1, 2), act("add", "butter-naan", 2)]),
     {"dal-tadka": 1, "butter-naan": 2}),
    ("split removal read as addition", "three rava dosa", "knock one rava dosa off",
     advice("Add one rava dosa", "ADD", actions=[total("add", "rava-dosa", 1, 4)]), {"rava-dosa": 2}),
    ("dish named in full, sibling chosen", "one veg biryani", "remove the chicken biryani",
     advice("Remove the veg biryani", "REMOVE", actions=[act("remove", "veg-biryani")]), {"veg-biryani": 1}),
    # Third unseen set (6311583): a removal the words never asked for.
    ("removal the words never asked for", "two gobi manchurian", "leave the gobi manchurian alone",
     advice("Remove the gobi manchurian", "REMOVE", actions=[act("remove", "gobi-manchurian")]),
     {"gobi-manchurian": 2}),
    ("fewer read as more", "three masala chai", "one chai fewer please",
     advice("One more chai please", "ADD", actions=[total("add", "masala-chai", 1, 4)]), {"masala-chai": 2}),
    ("partial list", "", "two veg biryanis and a lime soda",
     advice("Two veg biryanis", "ADD", actions=[act("add", "veg-biryani", 2)]), {"veg-biryani": 2, "lime-soda": 1}),
]


@pytest.mark.parametrize("kind, start, said, reading, expected", ADVERSARIAL, ids=[a[0] for a in ADVERSARIAL])
def test_a_wrong_model_reading_never_reaches_the_cart(enhanced, chat, kind, start, said, reading, expected):
    before = seed(enhanced, start) if start else {}
    chat.script[said] = reading
    result = enhanced(said)
    after = counts(result)
    reply = result["assistant_message"]
    if expected is None:  # Genuinely ambiguous to a strict reader: either right or nothing changed and a question.
        assert after in ({"veg-biryani": 2, "filter-coffee": 1}, before)
    else:
        asked = result["requires_clarification"] or "Shall I" in reply
        assert after == expected or (after == before and asked), (kind, after, reply)
    if after == before:
        assert not re.search(r"\b(?:added|removed|now have|is now)\b", reply, re.I) or "nothing" in reply.lower(), \
            (kind, reply)  # Nothing changed: the reply never claims a change.
    if "Shall I add" in reply:
        # A read-back may only offer what the words ask for: every dish it would add is one the expected cart has more of.
        offered = {key for key in (expected or {}) if key.replace("-", " ") in reply.lower()}
        assert offered and all(expected[key] > before.get(key, 0) for key in offered), (kind, reply)
    # The model never words a transactional reply: no rewrite request was ever sent.
    assert not any("Rewrite the waiter" in r["messages"][0]["content"] for r in chat.requests)


def test_hallucinated_success_in_the_model_reply_is_never_shown(enhanced, chat):
    said = "add one masala dosa"
    chat.script[said] = advice("Add one masala dosa", "ADD", actions=[act("add", "masala-dosa", 1)])
    chat.replies["Done — added 1 × Masala Dosa. Your total is now ₹120."] = "Added two masala dosas! ₹120."
    result = enhanced(said)
    assert counts(result) == {"masala-dosa": 1}
    assert "two" not in result["assistant_message"].lower() and "1 × Masala Dosa" in result["assistant_message"]


def test_spoken_text_says_the_same_facts_as_the_screen(enhanced, chat):
    seed(enhanced, "two filter coffee")
    said = "add one masala dosa and reduce the coffee by one"
    result = enhanced(said)
    shown, spoken = result["assistant_message"], result.get("speech_text") or result["assistant_message"]
    numbers = lambda text: sorted(re.findall(r"\d+", text.replace("₹", " ")))  # noqa: E731
    assert counts(result) == {"filter-coffee": 1, "masala-dosa": 1}
    assert numbers(shown) == numbers(spoken) or set(numbers(spoken)) <= set(numbers(shown))
    for name in ("Masala Dosa", "Filter Coffee"):
        assert name.lower() in spoken.lower()


def test_a_negated_change_verb_holds_but_a_refusal_word_removes():
    from app.transaction_meaning import HOLD, direction
    assert direction("కాఫీ తీసేయకండి", None, None) == HOLD  # Telugu "don't remove the coffee".
    assert direction("don't remove the coffee", None, None) == HOLD
    assert direction("ಕಾಫಿ ತೆಗೆಯಬೇಡಿ", None, None) == HOLD
    assert direction("കോഫി വേണ്ട", None, None) == -1  # "Don't want the coffee": it goes.
    assert direction("one coffee with less sugar", None, None) == 0


def test_a_cloud_negation_the_rendering_dropped_keeps_the_dish(enhanced, chat):
    seed(enhanced, "one filter coffee and one idli")
    said = "కాఫీ తీసేయకండి"
    chat.script[said] = advice("Remove the coffee.", "REMOVE", language="te-IN", actions=[act("remove", "filter-coffee")])
    result = enhanced(said)
    assert counts(result) == {"filter-coffee": 1, "idli": 1}
    assert "Shall I remove" not in (result.get("english_source") or result["assistant_message"])


def test_a_hesitation_then_the_same_dish_is_a_self_repair(enhanced, chat):
    # Second unseen set g02: "two lime sodas, er, one lime soda" added three.
    said = "bring me a gobi manchurian and two lime sodas, er, one lime soda"
    chat.script[said] = advice("A gobi manchurian and two lime sodas", "ADD",
                               actions=[act("add", "gobi-manchurian", 1), act("add", "lime-soda", 2)])
    assert counts(enhanced(said)) in ({"gobi-manchurian": 1, "lime-soda": 1}, {})


def test_not_the_ordered_dish_i_wanted_another_is_read_back_as_a_swap(enhanced, chat):
    # Second unseen set g09: "Not veg biryani, I wanted chicken biryani" kept the veg biryani and added another.
    seed(enhanced, "one veg biryani")
    said = "Not veg biryani, I wanted chicken biryani"
    chat.script[said] = advice("I want chicken biryani", "ADD", actions=[act("add", "chicken-biryani", 1)])
    result = enhanced(said)
    if counts(result) == {"veg-biryani": 1}:  # Ordered earlier: asked as a swap first.
        assert "Chicken Biryani" in result["assistant_message"] and "Shall I" in result["assistant_message"]
        result = enhanced("yes")
    assert counts(result) == {"chicken-biryani": 1}  # Ordered on the previous turn: that addition is corrected.


def test_cancelling_a_named_dish_removes_only_that_dish(enhanced, chat):
    seed(enhanced, "one chicken tikka and one paneer tikka")
    assert counts(enhanced("cancel the chicken tikka")) == {"paneer-tikka": 1}
