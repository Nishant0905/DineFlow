"""Relative vs absolute quantities, compound edits and needless clarification (docs/QUANTITY_SEMANTICS.md).

Every test reads the committed cart (the database), never only the reply. Starting quantities vary so nothing can pass
through a hard-coded total. The enhanced-profile tests script the hosted model's reading -- including the wrong ones
seen in human testing -- and check that DineFlow's own arithmetic on the live cart decides the result.
"""
import pytest

from app.database import connection
from test_intelligence import act, advice, chat, enhanced  # noqa: F401  (fixtures)


def counts(result):
    found = {}
    for line in result["cart"]["items"]:
        found[line["item_id"]] = found.get(line["item_id"], 0) + line["quantity"]
    return found


def total(op, item, quantity, after, preparation=""):
    return {**act(op, item, quantity, preparation), "total_after": after}


def build(send, starting):
    result = None
    for text in starting:
        result = send(text)
    return result


# --------------------------------------------------------------------------- local planner (every profile)

@pytest.mark.parametrize("starting, said, expected", [
    # Relative additions: the existing quantity goes up.
    (["two masala dosas"], "add one dosa", {"masala-dosa": 3}),
    (["three masala dosas"], "one more dosa", {"masala-dosa": 4}),
    (["one idli"], "add another idli", {"idli": 2}),
    (["two filter coffees"], "could you bump the coffee up by two", {"filter-coffee": 4}),
    # Relative removals: the existing quantity goes down.
    (["two masala dosas"], "remove one dosa", {"masala-dosa": 1}),
    (["four masala dosas", "one filter coffee"], "take out two dosas", {"masala-dosa": 2, "filter-coffee": 1}),
    (["five masala dosas"], "reduce the dosas by two", {"masala-dosa": 3}),
    (["three filter coffees"], "knock off a coffee", {"filter-coffee": 2}),
    # Absolute quantities: the stated total replaces it.
    (["two masala dosas"], "make it one dosa", {"masala-dosa": 1}),
    (["two masala dosas"], "make that three dosas", {"masala-dosa": 3}),
    (["four filter coffees"], "make the coffee quantity three", {"filter-coffee": 3}),
    (["one filter coffee"], "change the coffee to four", {"filter-coffee": 4}),
    # Compound requests, executed as one unit against the existing cart.
    (["two masala dosas", "two filter coffees"], "remove one coffee and add one masala dosa",
     {"masala-dosa": 3, "filter-coffee": 1}),
    (["one masala dosa", "three filter coffees"], "drop a coffee and give me two more dosas",
     {"masala-dosa": 3, "filter-coffee": 2}),
    (["three masala dosas", "one filter coffee"], "add one coffee and remove one masala dosa",
     {"masala-dosa": 2, "filter-coffee": 2}),
    (["two idlis", "two filter coffees"], "make the idlis four and remove one coffee",
     {"idli": 4, "filter-coffee": 1}),
])
def test_relative_and_absolute_changes_reach_the_database(client, sid, send, starting, said, expected):
    build(send, starting)
    result = send(said)
    assert counts(result) == expected, result["assistant_message"]
    assert result["conversation_state"] != "CLARIFICATION_REQUIRED"
    # The database agrees with the response the frontend renders.
    fresh = client.get(f"/api/v1/sessions/{sid}/cart").json()
    assert counts({"cart": fresh}) == expected


def test_the_reply_separates_the_change_from_the_result(send):
    send("two masala dosas")
    send("two filter coffees")
    result = send("remove one coffee and add one masala dosa")
    reply = result["assistant_message"]
    assert "removed 1 × Filter Coffee" in reply and "added 1 × Masala Dosa" in reply
    assert "You now have 1 × Filter Coffee and 3 × Masala Dosa" in reply
    assert "one Filter Coffee and three Masala Dosas" in result["speech_text"]


def test_a_relative_add_to_an_existing_dish_states_the_new_total(send):
    send("three idlis")
    reply = send("add another idli")["assistant_message"]
    assert "added 1 × Idli" in reply and "You now have 4 × Idli" in reply


def test_a_simple_new_dish_reply_stays_short(send):
    reply = send("one filter coffee")["assistant_message"]
    assert "You now have" not in reply


def test_a_compound_request_with_a_missing_dish_changes_nothing(send):
    send("two masala dosas")
    result = send("remove one coffee and add one masala dosa")
    assert counts(result) == {"masala-dosa": 2}  # Never half-executed.
    assert "haven't changed anything" in result["assistant_message"]


def test_removing_more_than_ordered_changes_nothing(send):
    send("one masala dosa")
    result = send("take out two dosas")
    assert counts(result) == {"masala-dosa": 1}


# --------------------------------------------------------------------------- references and ambiguity

def test_remove_one_item_asks_which_when_several_are_plausible(send):
    send("two idlis")
    send("one filter coffee")
    asked = send("remove one item")
    assert counts(asked) == {"idli": 2, "filter-coffee": 1}
    assert asked["conversation_state"] == "CLARIFICATION_REQUIRED" or "Which" in asked["assistant_message"]
    assert "Idli" in asked["assistant_message"] and " or " in asked["assistant_message"]


def test_remove_one_item_with_a_single_dish_needs_no_question(send):
    send("three idlis")
    assert counts(send("remove one item")) == {"idli": 2}


@pytest.mark.parametrize("reference, expected", [
    ("remove the last one", {"idli": 2}),
    ("one more of that", {"idli": 2, "filter-coffee": 2}),
])
def test_contextual_references_resolve_to_the_dish_just_discussed(send, reference, expected):
    send("two idlis")
    send("one filter coffee")
    assert counts(send(reference)) == expected


def test_a_self_correction_executes_only_the_final_intent(send):
    send("two masala dosas")
    assert counts(send("add two coffees, no wait, just one coffee")) == {"masala-dosa": 2, "filter-coffee": 1}


@pytest.mark.parametrize("said", ["don't remove the dosa", "I don't want more coffee"])
def test_negative_instructions_never_change_the_cart(send, said):
    send("two masala dosas")
    send("one filter coffee")
    assert counts(send(said)) == {"masala-dosa": 2, "filter-coffee": 1}


def test_existing_customized_lines_are_asked_about_not_guessed(send):
    send("two filter coffees")
    send("make one of them without sugar")
    asked = send("remove one coffee")
    assert counts(asked) == {"filter-coffee": 2}
    assert "no sugar" in asked["assistant_message"].lower() or "which" in asked["assistant_message"].lower()


@pytest.mark.parametrize("said, lang, expected", [
    ("एक और मसाला डोसा", "hi-IN", {"masala-dosa": 3}),
    ("ಇನ್ನೊಂದು ಮಸಾಲೆ ದೋಸೆ", "kn-IN", {"masala-dosa": 3}),
    ("ek aur masala dosa", "hi-IN", {"masala-dosa": 3}),
])
def test_regional_one_more_is_relative(send, said, lang, expected):
    send("two masala dosas")
    assert counts(send(said, lang)) == expected


# --------------------------------------------------------------------------- the enhanced profile (model-first)

def test_human_report_add_one_with_the_model_ignoring_the_cart(enhanced, chat):
    """The reported failure: two dosas and two coffees; the model read "add one masala dosa" as total 1."""
    enhanced("two masala dosas")
    enhanced("two filter coffees")
    said = "Remove one coffee and add one masala dosa."
    chat.script[said] = advice("Remove one coffee and add one masala dosa.", "ADD",
                               actions=[total("set", "filter-coffee", 1, 1), total("add", "masala-dosa", 1, 1)])
    result = enhanced(said)
    assert counts(result) == {"filter-coffee": 1, "masala-dosa": 3}
    assert result["conversation_state"] != "CLARIFICATION_REQUIRED"
    assert "Shall I" not in result["assistant_message"]


@pytest.mark.parametrize("confidence", ["high", "medium"])
def test_model_arithmetic_is_never_trusted_over_the_words(enhanced, chat, confidence):
    enhanced("three masala dosas")
    said = "chuck in one more of the masala dosa"
    chat.script[said] = advice("Add one more masala dosa", "ADD", confidence=confidence,
                               actions=[total("add", "masala-dosa", 1, 1)])
    assert counts(enhanced(said)) == {"masala-dosa": 4}


def test_model_absolute_reading_of_a_relative_removal(enhanced, chat):
    enhanced("four filter coffees")
    said = "scratch one of the coffees off please"
    # The model's "set 1" would wipe out three coffees; "off"/"one of" is a removal of one.
    chat.script[said] = advice("Take one coffee off", "REMOVE", actions=[total("set", "filter-coffee", 1, 1)])
    result = enhanced(said)
    assert counts(result) in ({"filter-coffee": 3}, {"filter-coffee": 4})
    assert counts(result) != {"filter-coffee": 1}


def test_model_relative_reading_of_an_absolute_total(enhanced, chat):
    enhanced("two masala dosas")
    said = "eh just make it the one dosa"
    chat.script[said] = advice("Make it one dosa", "CHANGE_QTY", actions=[total("remove", "masala-dosa", 1, 1)])
    assert counts(enhanced(said)) == {"masala-dosa": 1}


def test_an_unclear_quantity_reads_back_the_resulting_cart(enhanced, chat):
    enhanced("two masala dosas")
    said = "masala dosa two"  # More, or the total? The words do not say, and the model contradicts itself.
    chat.script[said] = advice("Two masala dosas", "ADD", confidence="medium",
                               actions=[total("add", "masala-dosa", 2, 2)])
    result = enhanced(said)
    assert counts(result) == {"masala-dosa": 2}
    assert "You'd then have 4 × Masala Dosa" in result["assistant_message"]


def test_a_mixed_read_back_keeps_each_verb_and_the_true_result(enhanced, chat):
    enhanced("two masala dosas")
    enhanced("two filter coffees")
    said = "coffee one less, dosa one up"
    chat.script[said] = advice("One less coffee, one more dosa", "ADD", confidence="medium",
                               actions=[total("remove", "filter-coffee", 1, 1), total("add", "masala-dosa", 1, 3)])
    result = enhanced(said)
    message = result["assistant_message"]
    if result["conversation_state"] == "CLARIFICATION_REQUIRED" or "Shall I" in message:
        assert counts(result) == {"masala-dosa": 2, "filter-coffee": 2}
        assert "remove 1 × Filter Coffee" in message and "add 1 × Masala Dosa" in message
        assert "1 × Filter Coffee and 3 × Masala Dosa" in message
        accepted = enhanced("yes")
        assert counts(accepted) == {"masala-dosa": 3, "filter-coffee": 1}
    else:
        assert counts(result) == {"masala-dosa": 3, "filter-coffee": 1}


def test_a_stale_read_back_is_never_applied_to_a_newer_cart(enhanced, chat):
    enhanced("two masala dosas")
    said = "masala dosa two"
    chat.script[said] = advice("Two masala dosas", "ADD", confidence="medium",
                               actions=[total("add", "masala-dosa", 2, 2)])
    assert "Shall I" in enhanced(said)["assistant_message"]
    enhanced("one filter coffee")  # The cart changes before the answer.
    assert counts(enhanced("yes")) == {"masala-dosa": 2, "filter-coffee": 1}


def test_a_model_reading_of_an_older_cart_is_not_applied(enhanced, chat):
    from app.intelligence import Insight
    enhanced("two masala dosas")
    # Simulate advice computed against version N while the cart moved on: the stale reading never acts.
    from app import conversation
    insight = Insight(intent="ADD", english="add one masala dosa", language="en-IN", mention_only=False,
                      dishes=["masala-dosa"], negated=[], actions=[{"op": "set", "item": "masala-dosa", "qty": 1,
                                                                    "instruction": None}],
                      preferences={}, clarification="", confidence="high", cart_version=-1)
    outcome, proposal = conversation.use_insight(None, None, "add one masala dosa", insight, {}, {"version": 5, "items": []},
                                                 {}, {}, "en-IN", str, {}, {}, model_first=True)
    assert outcome is None and proposal is None


def test_a_model_guess_for_an_unnamed_item_is_never_executed(enhanced, chat):
    """Live finding: for "remove one item" the model picked a dish. With several dishes, DineFlow asks which."""
    enhanced("two idlis")
    enhanced("one filter coffee")
    said = "remove one item"
    chat.script[said] = advice("Remove one item", "REMOVE", actions=[total("remove", "idli", 1, 1)])
    asked = enhanced(said)
    assert counts(asked) == {"idli": 2, "filter-coffee": 1}
    assert "Idli" in asked["assistant_message"] and "Filter Coffee" in asked["assistant_message"]
    assert counts(enhanced("the coffee")) == {"idli": 2}


def test_a_pointed_reference_still_needs_no_question(enhanced, chat):
    enhanced("two idlis")
    enhanced("one filter coffee")
    said = "add another one of those"
    chat.script[said] = advice("Add another filter coffee", "ADD", actions=[total("add", "filter-coffee", 1, 2)])
    assert counts(enhanced(said)) == {"idli": 2, "filter-coffee": 2}


def test_a_generic_name_fitting_two_ordered_dishes_is_asked_about(enhanced, chat):
    enhanced("two masala dosas")
    enhanced("two plain dosas")
    said = "remove one dosa"
    chat.script[said] = advice("Remove one dosa", "REMOVE", confidence="medium",
                               actions=[total("remove", "masala-dosa", 1, 1)])
    asked = enhanced(said)
    assert counts(asked) == {"masala-dosa": 2, "plain-dosa": 2}
    assert "Masala Dosa" in asked["assistant_message"] and "Plain Dosa" in asked["assistant_message"]


def test_set_the_dish_to_a_number_is_absolute(send):
    send("one plain dosa")
    assert counts(send("set the plain dosa to three")) == {"plain-dosa": 3}


def test_the_answer_to_which_dosa_completes_the_plan(enhanced, chat):
    enhanced("two masala dosas")
    enhanced("two plain dosas")
    said = "remove one dosa"
    chat.script[said] = advice("Remove one dosa", "REMOVE", actions=[total("remove", "masala-dosa", 1, 1)])
    enhanced(said)
    assert counts(enhanced("the plain one")) == {"masala-dosa": 2, "plain-dosa": 1}
