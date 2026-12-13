"""Real-world voice usability (docs/REAL_WORLD_VOICE.md): failures from the owner's microphone session on 3050
(2026-12-12, Intelligence Inspector traces), reproduced as tests, plus the general rules behind each fix.

1. Conversation language: a short dish-name / number / yes-no turn keeps the active language, whatever script speech
   recognition wrote it in ("મસાલા દોસા." after an English question was answered in Gujarati and not understood).
2. A new generic request ("give me one dosa") asks which variety; the cart or an earlier dish is not evidence.
   Continuations ("another dosa", "one more", "same thing again") still use context.
3. A short answer to a pending clarification completes the original request (quantity, preparation, language).
"""
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.intelligence import Advisor
from app.main import create_app
from app.sarvam import SarvamClient
from conftest import authorize
from test_intelligence import KEY, Chat, act, advice

ALL = "en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN"


def counts(result):
    out = {}
    for line in result["cart"]["items"]:
        out[line["item_id"]] = out.get(line["item_id"], 0) + line["quantity"]
    return out


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


@pytest.fixture
def stack(tmp_path):
    """3050's configuration (enhanced, 11 languages) with a scripted model. ``stack()`` opens a session and returns a
    ``say(text, reading=None, spoken=None)`` function; ``spoken`` is the language speech recognition reported."""
    chat = Chat()
    settings = replace(Settings(), database=tmp_path / "rw.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="enhanced", natural_replies=False, sarvam_budget_rupees=5, languages=ALL)
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)

        def session(**start):
            sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
            for item, quantity in start.items():
                assert client.post(f"/api/v1/sessions/{sid}/cart/items",
                                   json={"item_id": item.replace("_", "-"), "quantity": quantity}).status_code == 201

            def say(text, reading=None, spoken=None, lang="auto"):
                if reading is not None:
                    chat.script[text] = reading
                body = {"session_id": sid, "text": text, "language": lang, "diagnostics": True}
                if spoken:
                    body.update(source="local", spoken_language=spoken)
                response = client.post("/api/v1/conversations/message", json=body)
                assert response.status_code == 200, response.text
                return response.json()
            say.sid = sid
            return say
        session.chat, session.client = chat, client
        yield session


def asked_which_dosa(result):
    text = result["assistant_message"]
    return result["requires_clarification"] and all(n in text for n in ("Masala Dosa", "Plain Dosa", "Rava Dosa"))


# --------------------------------------------------------------------------- 1. conversation language

@pytest.mark.parametrize(("answer", "spoken"), [("મસાલા દોસા.", "gu-IN"), ("ಮಸಾಲ ದೋಸೆ", "kn-IN"), ("ಮಸಾಲೆ ದೋಸೆ", "kn-IN"),
                                                ("Masala dosa.", "en-IN"), ("मसाला डोसा", "hi-IN")])
def test_trace_which_dosa_answered_in_another_script_stays_english_and_adds_it(stack, answer, spoken):
    say = stack()
    first = say("Give me one dosa.", advice("Give me one dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]),
                spoken="en-IN")
    assert asked_which_dosa(first) and counts(first) == {}
    result = say(answer, spoken=spoken)
    assert counts(result) == {"masala-dosa": 1}
    assert result["language"] == "en-IN" and result.get("speech_language", "en-IN") == "en-IN"
    assert "Masala Dosa" in result["assistant_message"]


def test_trace_three_dosas_then_plain_in_kannada_script(stack):
    say = stack()
    say("Give me three dosa.", advice("Give me three dosas.", "ADD", actions=[act("add", "masala-dosa", 3)]),
        spoken="en-IN")
    result = say("Plain ದೋಸೆ.", spoken="kn-IN")
    assert counts(result) == {"plain-dosa": 3} and result["language"] == "en-IN"


@pytest.mark.parametrize("short", ["Masala Dosa", "Rava Dosa", "Paneer Tikka", "Coffee", "two", "yes", "no"])
@pytest.mark.parametrize("active", ["en-IN", "hi-IN", "kn-IN"])
def test_short_turns_keep_a_native_active_language(stack, short, active):
    opening = {"en-IN": "I would like to see the menu please", "hi-IN": "मुझे मेन्यू दिखाइए",
               "kn-IN": "ನನಗೆ ಮೆನು ತೋರಿಸಿ"}[active]
    say = stack()
    assert say(opening)["language"] == active
    result = say(short, spoken="gu-IN")  # Whatever recognition guessed, the conversation's language stays.
    assert result["language"] == active


@pytest.mark.parametrize("active", ["ml-IN", "ta-IN", "te-IN"])
@pytest.mark.parametrize(("short", "expect"), [("Masala Dosa", {"masala-dosa": 1}), ("Coffee", {"filter-coffee": 1}),
                                               ("Paneer Tikka", {"paneer-tikka": 1})])
def test_short_dish_turns_keep_a_cloud_active_language_without_a_model_call(stack, active, short, expect):
    opening = {"ml-IN": "എനിക്ക് മെനു കാണിക്കൂ", "ta-IN": "எனக்கு மெனு காட்டுங்கள்", "te-IN": "నాకు మెనూ చూపించండి"}[active]
    say = stack()
    assert say(opening, advice("Show me the menu.", "MENU", language=active))["language"] == active
    calls = len(stack.chat.requests)
    result = say(short, spoken="gu-IN")
    assert result["language"] == active and counts(result) == expect
    # Only the reply's localization may call the model: the reading itself is the customer's own words.
    assert all("Rewrite the waiter" in r["messages"][0]["content"] for r in stack.chat.requests[calls:])


@pytest.mark.parametrize(("sentence", "reading", "expect"), [
    ("मुझे एक मसाला डोसा चाहिए", None, "hi-IN"),
    ("ನನಗೆ ಒಂದು ಮಸಾಲೆ ದೋಸೆ ಬೇಕು", None, "kn-IN"),
    ("എനിക്ക് ഒരു മസാല ദോശ വേണം", advice("I want one masala dosa.", "ADD", language="ml-IN",
                                         actions=[act("add", "masala-dosa", 1)]), "ml-IN"),
    ("எனக்கு ஒரு மசாலா தோசை வேண்டும்", advice("I want one masala dosa.", "ADD", language="ta-IN",
                                              actions=[act("add", "masala-dosa", 1)]), "ta-IN"),
    ("నాకు ఒక మసాలా దోశ కావాలి", advice("I want one masala dosa.", "ADD", language="te-IN",
                                       actions=[act("add", "masala-dosa", 1)]), "te-IN"),
])
def test_a_clear_sentence_in_another_language_switches(stack, sentence, reading, expect):
    say = stack()
    assert say("I would like to see the menu please")["language"] == "en-IN"
    result = say(sentence, reading)
    assert result["language"] == expect


def test_switching_back_and_forth_and_explicit_requests(stack):
    say = stack()
    assert say("Show me the menu please")["language"] == "en-IN"
    assert say("मुझे एक कॉफ़ी चाहिए")["language"] == "hi-IN"
    assert say("Masala Dosa", spoken="kn-IN")["language"] == "hi-IN"  # Neutral: stays Hindi.
    assert say("ನನಗೆ ಒಂದು ಕಾಫಿ ಬೇಕು")["language"] == "kn-IN"
    assert say("two", spoken="en-IN")["language"] == "kn-IN"
    assert say("Speak in English")["language"] == "en-IN"
    assert say("ಮಸಾಲೆ ದೋಸೆ", spoken="kn-IN")["language"] == "en-IN"


def test_code_mixed_sentence_still_routes_by_its_words(stack):
    say = stack()
    say("Show me the menu please")
    result = say("1 chicken बिरयानी और गुलाब जामुन कर देना।")
    assert result["language"] == "hi-IN" and counts(result) == {"chicken-biryani": 1, "gulab-jamun": 1}


def test_inspector_shows_the_active_language_decision(stack):
    say = stack()
    say("Give me one dosa.", advice("Give me one dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]),
        spoken="en-IN")
    result = say("મસાલા દોસા.", spoken="gu-IN")
    assert result["diagnostics"]["locale"]["reason"] == "active_language"
    assert result.get("understood_as") == "Masala Dosa"


# --------------------------------------------------------------------------- 2. generic requests vs references

def test_trace_generic_dosa_after_unrelated_orders_asks_which(stack):
    say = stack(rava_dosa=1)
    say("एक नींबू सोडा और एक चिकन बिरयानी")
    say("Add one paneer tikka", advice("Add one paneer tikka.", "ADD", actions=[act("add", "paneer-tikka", 1)]))
    result = say("Give me one dosa.", advice("Give me one dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]),
                 spoken="en-IN")
    assert asked_which_dosa(result)
    assert counts(result)["rava-dosa"] == 1 and "masala-dosa" not in counts(result)


@pytest.mark.parametrize("cart", [{"rava_dosa": 1}, {"plain_dosa": 3}, {"masala_dosa": 1}])
def test_a_new_generic_request_is_not_settled_by_the_cart(stack, cart):
    say = stack(**cart)
    before = counts(say("What's in my order?"))
    result = say("Give me one dosa", advice("Give me one dosa.", "ADD", actions=[act("add", "masala-dosa", 1)]))
    assert asked_which_dosa(result) and counts(result) == before


def test_local_profile_new_generic_request_with_a_dosa_in_the_cart_asks(client, sid, send):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "rava-dosa", "quantity": 1})
    result = send("Give me one dosa")
    assert result["requires_clarification"] and counts(result) == {"rava-dosa": 1}


@pytest.mark.parametrize("said", ["Another dosa", "One more dosa", "Add another one", "One more"])
def test_explicit_continuations_use_the_dosa_in_the_cart(stack, said):
    say = stack(rava_dosa=1)
    result = say(said, advice("Add another rava dosa.", "ADD", actions=[act("add", "rava-dosa", 1)]))
    assert counts(result) == {"rava-dosa": 2} and not result["requires_clarification"]


def test_a_direct_dish_request_runs_at_once(stack):
    say = stack(rava_dosa=1)
    result = say("One more masala dosa", advice("Add one more masala dosa.", "ADD",
                                                actions=[act("add", "masala-dosa", 1)]))
    assert counts(result) == {"rava-dosa": 1, "masala-dosa": 1} and not result["requires_clarification"]


def test_same_thing_again_repeats_the_previous_addition(stack):
    say = stack()
    say("Add a rava dosa", advice("Add a rava dosa.", "ADD", actions=[act("add", "rava-dosa", 1)]))
    result = say("Same thing again", advice("Add a rava dosa.", "ADD", actions=[act("add", "rava-dosa", 1)]))
    assert counts(result) == {"rava-dosa": 2}


def test_trace_generic_after_clear_and_earlier_mention_asks(stack):
    say = stack(masala_dosa=3)
    say("Clear the cart.")
    result = say("Give me three dosa.", advice("Give me three dosas.", "ADD", actions=[act("add", "masala-dosa", 3)]))
    assert asked_which_dosa(result) and counts(result) == {}


# --------------------------------------------------------------------------- 3. clarification follow-ups

def test_the_answer_keeps_quantity_and_preparation(stack):
    say = stack()
    first = say("Two dosas, less spicy", advice("Two dosas, less spicy.", "ADD",
                                                actions=[act("add", "masala-dosa", 2, "mild")]))
    assert asked_which_dosa(first)
    assert lines(say("Masala dosa", spoken="gu-IN")) == [("masala-dosa", 2, "mild")]


def test_a_hindi_clarification_is_answered_in_hindi(stack):
    say = stack()
    first = say("दो डोसा दे दो")
    assert first["requires_clarification"] and first["language"] == "hi-IN"
    result = say("Rava Dosa", spoken="en-IN")
    assert counts(result) == {"rava-dosa": 2} and result["language"] == "hi-IN"


def test_an_unrelated_change_keeps_the_question_open_and_says_so(stack):
    # The question is never dropped silently: the reply to the other change asks it again, so the next short answer
    # still completes the original request (tests/test_release_conversation.py keeps the same rule).
    say = stack()
    say("Give me two dosa", advice("Give me two dosas.", "ADD", actions=[act("add", "masala-dosa", 2)]))
    other = say("Add a filter coffee", advice("Add a filter coffee.", "ADD", actions=[act("add", "filter-coffee", 1)]))
    assert counts(other) == {"filter-coffee": 1} and other["requires_clarification"]
    assert counts(say("Masala dosa")) == {"filter-coffee": 1, "masala-dosa": 2}


def test_clearing_the_cart_ends_the_question(stack):
    say = stack(filter_coffee=1)
    say("Give me two dosa", advice("Give me two dosas.", "ADD", actions=[act("add", "masala-dosa", 2)]))
    say("Clear the cart.")
    assert counts(say("Masala dosa")) == {"masala-dosa": 1}


def test_immediate_repetition_uses_the_dosa_just_added(stack):
    say = stack()
    say("Give me three dosa.", advice("Give me three dosas.", "ADD", actions=[act("add", "masala-dosa", 3)]))
    assert counts(say("Plain ದೋಸೆ.", spoken="kn-IN")) == {"plain-dosa": 3}
    result = say("Give me one dosa.", advice("Give me one dosa.", "ADD", actions=[act("add", "plain-dosa", 1)]))
    assert counts(result) == {"plain-dosa": 4} and not result["requires_clarification"]
    say("Add a filter coffee", advice("Add a filter coffee.", "ADD", actions=[act("add", "filter-coffee", 1)]))
    # One unrelated turn later the plain dosa is no longer the immediate context: a new generic request asks.
    later = say("Give me one dosa.", advice("Give me one dosa.", "ADD", actions=[act("add", "plain-dosa", 1)]))
    assert asked_which_dosa(later) and counts(later)["plain-dosa"] == 4


@pytest.mark.parametrize("said", ["Two more dosas", "एक और डोसा", "ಇನ್ನೊಂದು ದೋಸೆ"])
def test_continuations_in_several_languages(stack, said):
    say = stack(rava_dosa=1)
    say("What's in my order?")
    result = say(said, advice("Add more rava dosa.", "ADD", actions=[act("add", "rava-dosa", 1)]))
    assert counts(result)["rava-dosa"] >= 2 and "masala-dosa" not in counts(result)


# --------------------------------------------------------------------------- 7. no unintended replacements

def test_trace_keep_one_masala_dosa_never_replaces_the_rava_dosa(stack):
    say = stack(masala_dosa=1, rava_dosa=3)
    say("Remove two Ravadosa.", advice("Remove two rava dosa.", "REMOVE", actions=[act("remove", "rava-dosa", 2)]))
    result = say("Actually I'd keep one masala dosa.", advice("Actually, I'll keep one masala dosa.", "ADD", actions=[
        act("remove", "rava-dosa", None), act("add", "masala-dosa", 1)]))
    assert counts(result) == {"masala-dosa": 1, "rava-dosa": 1}


def test_add_and_keep_together_asks_one_question_without_changing_the_cart(stack):
    say = stack(masala_dosa=1, rava_dosa=1)
    result = say("Actually add keep one masala dosa.", advice("Add one masala dosa.", "ADD",
                                                               actions=[act("add", "masala-dosa", 1)]))
    assert counts(result) == {"masala-dosa": 1, "rava-dosa": 1}
    assert "add" in result["assistant_message"].lower() and "keep" in result["assistant_message"].lower()
    assert counts(say("yes")) == {"masala-dosa": 2, "rava-dosa": 1}


def test_keep_a_smaller_count_is_read_back_and_touches_only_that_dish(client, sid, send):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "masala-dosa", "quantity": 2})
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "rava-dosa", "quantity": 1})
    result = send("Keep one masala dosa")
    assert counts(result) == {"masala-dosa": 2, "rava-dosa": 1} and "1 × Masala Dosa" in result["assistant_message"]
    assert counts(send("yes")) == {"masala-dosa": 1, "rava-dosa": 1}


def test_a_weak_correction_of_an_older_dish_is_read_back_not_swapped(client, sid, send):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "rava-dosa", "quantity": 1})
    send("Add a filter coffee")
    result = send("Actually, masala dosa")
    assert counts(result) == {"rava-dosa": 1, "filter-coffee": 1}
    assert "Rava Dosa" in result["assistant_message"] and "Masala Dosa" in result["assistant_message"]


@pytest.mark.parametrize("said", ["Replace the rava dosa with a masala dosa", "Masala dosa instead of the rava dosa",
                                  "रवा डोसा की जगह मसाला डोसा कर दो"])
def test_clear_replacements_still_run(client, sid, send, said):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "rava-dosa", "quantity": 1})
    assert counts(send(said)) == {"masala-dosa": 1}


def test_a_correction_of_the_dish_just_added_still_swaps(client, sid, send):
    send("Add a rava dosa")
    assert counts(send("Actually, masala dosa")) == {"masala-dosa": 1}


# --------------------------------------------------------------------------- 8. explicit removals run at once

@pytest.mark.parametrize("said", ["गुलाब जामुन निकाल देना, वो नहीं चाहिए अभी।", "Remove the gulab jamun, I don't want it now.",
                                  "ಗುಲಾಬ್ ಜಾಮೂನ್ ತೆಗೆದುಹಾಕಿ, ಅದು ಈಗ ಬೇಡ", "Take off the gulab jamun, we don't need it"])
def test_trace_an_explicit_removal_is_done_without_a_question(stack, said):
    say = stack(chicken_biryani=1, gulab_jamun=1)
    result = say(said, advice("Remove the gulab jamun.", "REMOVE", actions=[act("remove", "gulab-jamun", None)]))
    assert counts(result) == {"chicken-biryani": 1} and "?" not in result["assistant_message"]


@pytest.mark.parametrize("said", ["गुलाब जामुन मत निकालो", "Don't remove the gulab jamun, I want it"])
def test_a_negated_removal_keeps_the_dish(client, sid, send, said):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "gulab-jamun", "quantity": 1})
    assert counts(send(said)) == {"gulab-jamun": 1}


def test_a_refusal_without_a_removal_verb_still_asks(client, sid, send):
    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": "gulab-jamun", "quantity": 1})
    result = send("गुलाब जामुन नहीं चाहिए")  # "Don't want gulab jamun": could be "don't add more". Asked, unchanged.
    assert counts(result) == {"gulab-jamun": 1}


# --------------------------------------------------------------------------- 6. preparation notes

def test_trace_lime_soda_with_salt_keeps_the_salt(stack):
    say = stack()
    say("मुझे मेन्यू दिखाइए")
    result = say("1 नींबू सोडा with salt करना।", advice("Make one lime soda with salt.", "ADD", language="hi-IN",
                                                    actions=[act("add", "lime-soda", 1)]))
    assert lines(result) == [("lime-soda", 1, "salted")]
    assert "नमक" in result["assistant_message"] and "नमक" in result["speech_text"]


@pytest.mark.parametrize(("said", "expect"), [
    ("Lemon soda without sugar", ("lime-soda", 1, "no_sugar")),
    ("Coffee with less sugar", ("filter-coffee", 1, "less_sugar")),
    ("One chicken biryani less spicy", ("chicken-biryani", 1, "mild")),
    ("Masala dosa without onion", ("masala-dosa", 1, "no_onion")),
    ("Masala dosa with extra chutney", ("masala-dosa", 1, "extra_chutney")),
    ("एक कॉफ़ी कम चीनी वाली", ("filter-coffee", 1, "less_sugar")),
    ("ಒಂದು ಮಸಾಲೆ ದೋಸೆ ಹೆಚ್ಚು ಚಟ್ನಿ", ("masala-dosa", 1, "extra_chutney")),
])
def test_preparation_notes_are_stored_with_the_line(client, sid, send, said, expect):
    assert lines(send(said, lang="auto")) == [expect]


def test_same_dish_with_different_notes_stays_on_separate_lines(client, sid, send):
    send("Add two coffees")
    result = send("Make one without sugar")
    assert lines(result) == [("filter-coffee", 1, ""), ("filter-coffee", 1, "no_sugar")]
    assert "no sugar" in send("What's in my order?")["assistant_message"]


def test_notes_survive_quantity_changes(client, sid, send):
    send("Lemon soda with salt")
    assert lines(send("Make it two lemon sodas")) == [("lime-soda", 2, "salted")]


def test_a_note_can_be_changed_and_removed(client, sid, send):
    send("Add a filter coffee")
    assert lines(send("Make the coffee with less sugar")) == [("filter-coffee", 1, "less_sugar")]
    assert lines(send("Actually make the coffee without sugar")) == [("filter-coffee", 1, "no_sugar")]
    assert lines(send("Make the coffee regular")) == [("filter-coffee", 1, "")]


@pytest.mark.parametrize("said", ["Remove the no sugar from the coffee", "Make the coffee with sugar",
                                  "Coffee with normal sugar", "कॉफ़ी नॉर्मल कर दो"])
def test_taking_a_note_off_keeps_the_dish(client, sid, send, said):
    send("Add a filter coffee")
    send("Make the coffee without sugar")
    assert lines(send(said)) == [("filter-coffee", 1, "")]


def test_an_option_the_dish_does_not_offer_is_marked_for_the_kitchen(client, sid, send):
    result = send("Veg biryani without onion")
    assert lines(result) == [("veg-biryani", 1, "ask:no_onion")]
    assert "kitchen to confirm" in result["assistant_message"] and "kitchen to confirm" in result["speech_text"]


@pytest.mark.parametrize("said", ["Idli less spicy", "Coffee extra spicy"])
def test_an_option_unrelated_to_the_dish_is_refused(client, sid, send, said):
    assert lines(send(said)) == []


def test_notes_reach_the_review_the_order_and_the_kitchen(client, sid, send):
    send("Lemon soda with salt")
    send("Add two coffees")
    send("Make one without sugar")
    review = send("Place my order")
    assert "salted" in review["assistant_message"] and "no sugar" in review["assistant_message"]
    assert "salt" in review["speech_text"] and "sugar" in review["speech_text"]
    placed = send("Yes, confirm")
    assert placed["order"]
    tickets = client.get("/api/v1/orders").json()
    ticket = next(o for o in (tickets["orders"] if isinstance(tickets, dict) else tickets)
                  if o["number"] == placed["order"]["number"])
    assert sorted((i["item_id"], i["quantity"], i["instruction"]) for i in ticket["items"]) == [
        ("filter-coffee", 1, ""), ("filter-coffee", 1, "no_sugar"), ("lime-soda", 1, "salted")]


# --------------------------------------------------------------------------- waiter assistance: regression only
# The owner tested "I need a waiter" physically; this pass changes nothing there and only checks it still works,
# including with the new language hold, preparation notes and a staff-added dish in play.

@pytest.mark.parametrize(("said", "lang"), [("I need a waiter", "auto"), ("I need a waiter.", "en-IN"),
                                            ("Please call a waiter", "auto"), ("वेटर को बुलाओ", "auto"),
                                            ("ವೇಟರ್ ಕರೆಯಿರಿ", "auto")])
def test_waiter_request_still_reaches_staff(client, sid, send, said, lang):
    send("Lemon soda with salt")
    result = send(said, lang=lang)
    assert result["intent"] == "CALL_STAFF" and lines(result) == [("lime-soda", 1, "salted")]
    open_requests = client.get("/api/v1/staff-requests").json()
    assert any(r["table_number"] == 4 and r["status"] == "OPEN" for r in
               (open_requests["requests"] if isinstance(open_requests, dict) else open_requests))


def test_waiter_request_after_a_language_hold(stack):
    say = stack()
    say("मुझे मेन्यू दिखाइए")
    say("मसाला डोसा")
    assert say("I need a waiter")["intent"] == "CALL_STAFF"
