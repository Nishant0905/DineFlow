"""Spoken confirmation for controlled demonstrations (SPOKEN_CONFIRMATION=spoken), and the button default.

The spoken mode reuses the verified path: the dedicated consent verifier must approve the recording during a review,
the one-voice check must pass, the receipt binds the transcript to that review, and a stop window precedes dispatch.
Nothing a hosted model says can stand in for that. docs/SPOKEN_CONFIRMATION.md."""
import importlib
import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.database import connection
from app.main import create_app
from conftest import authorize
from test_dispatch_hold import Ears, expire, orders, say, session, speak_consent


@pytest.fixture
def spoken(settings):
    demo = replace(settings, spoken_dispatch="hold", dispatch_hold_seconds=5, overlap_check=True)  # legacy opt-in
    with TestClient(create_app(demo, Ears)) as client:
        authorize(client, demo)
        client.settings = demo
        yield client


def counts(cart):
    return {l["item_id"]: l["quantity"] for l in cart["items"]}


@pytest.mark.parametrize("env, expected", [
    ({}, "button"),
    ({"SPOKEN_CONFIRMATION": "spoken"}, "spoken_demo"),
    ({"SPOKEN_CONFIRMATION": "demo"}, "spoken_demo"),
    ({"SPOKEN_CONFIRMATION": "Spoken "}, "spoken_demo"),
    ({"SPOKEN_CONFIRMATION": "yes please"}, "button"),  # Anything unrecognized is the safe default.
    ({"SPOKEN_DISPATCH": "hold"}, "spoken_demo"),  # The earlier name keeps working.
])
def test_the_mode_is_explicit_and_defaults_to_the_button(monkeypatch, env, expected):
    import app.config as config
    for name in ("SPOKEN_CONFIRMATION", "SPOKEN_DISPATCH"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    try:
        assert importlib.reload(config).Settings().confirmation_mode == expected
    finally:
        for name in env:
            monkeypatch.delenv(name)
        importlib.reload(config)


def test_capabilities_never_call_the_spoken_mode_production_safe(spoken, settings):
    reported = spoken.get("/api/v1/capabilities").json()["confirmation"]
    assert reported == {"mode": "spoken_demo", "spoken_consent_places_order": True, "hold_seconds": 5,
                        "overlap_check": True, "second_confirmation_seconds": 30, "production_safe": False}
    with TestClient(create_app(replace(settings, spoken_dispatch="button", overlap_check=True), Ears)) as client:
        default = client.get("/api/v1/capabilities").json()["confirmation"]
    assert default["mode"] == "button" and default["production_safe"] and not default["spoken_consent_places_order"]


@pytest.mark.parametrize("phrase", ["Confirm the order", "please place the order", "send it to the kitchen",
                                    "yes confirm my order", "I'm ready to order"])
def test_an_unreviewed_confirmation_reads_the_whole_order_first(spoken, phrase):
    sid = session(spoken)
    say(spoken, sid, "two idlis and one filter coffee")
    reply = speak_consent(spoken, sid, phrase, mark="")  # Spoken, no verified consent: there is no review yet.
    assert reply.status_code == 200, reply.text
    review = reply.json()
    assert review["requires_confirmation"] and orders(spoken) == []
    assert "2 × Idli" in review["assistant_message"] and "1 × Filter Coffee" in review["assistant_message"]
    assert "₹" in review["assistant_message"]


def test_spoken_confirmation_completes_an_order_without_touching_the_screen(spoken):
    sid = session(spoken)
    say(spoken, sid, "two masala dosas")
    say(spoken, sid, "one filter coffee")
    review = speak_consent(spoken, sid, "Confirm the order", mark="").json()
    assert review["requires_confirmation"]
    held = speak_consent(spoken, sid, "Confirm the order")  # The verifier approves the recording ("!").
    assert held.status_code == 200 and held.json()["conversation_state"] == "DISPATCH_PENDING"
    assert orders(spoken) == []  # Nothing reaches the kitchen during the stop window.
    expire(spoken.settings, sid)
    placed = spoken.post(f"/api/v1/sessions/{sid}/dispatch").json()
    assert placed["state"] == "placed" and len(orders(spoken)) == 1
    ticket = orders(spoken)[0]
    assert sorted((i["item_id"], i["quantity"]) for i in ticket["items"]) == [("filter-coffee", 1), ("masala-dosa", 2)]
    # Repeating consent afterwards never creates a second ticket.
    speak_consent(spoken, sid, "Yes, confirm")
    spoken.post(f"/api/v1/sessions/{sid}/dispatch")
    assert len(orders(spoken)) == 1


def test_consent_is_bound_to_the_reviewed_cart_version(spoken):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    say(spoken, sid, "add one more idli")  # The cart changed after the review: that review no longer exists.
    reply = speak_consent(spoken, sid, "Yes, confirm")
    body = reply.json()
    assert orders(spoken) == [] and "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()
    if reply.status_code == 200:
        assert body["requires_confirmation"] and "2 × Idli" in body["assistant_message"]  # Read again, not placed.


@pytest.mark.parametrize("phrase", ["no, don't confirm", "wait", "yes but add a coffee", "hmm maybe",
                                    "my friend will confirm the order later", "what's the total"])
def test_negative_ambiguous_or_ordinary_speech_is_never_consent(spoken, phrase):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    reply = speak_consent(spoken, sid, phrase, mark="")  # The verifier did not approve these recordings.
    assert orders(spoken) == []
    assert "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()
    if reply.status_code == 422:
        assert "not been placed" in reply.json()["detail"] or "couldn't" in reply.json()["detail"]


def test_unverified_consent_explains_what_to_do(spoken):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    refused = speak_consent(spoken, sid, "Yes, confirm", mark="")  # Consent words, but the verifier said no.
    assert refused.status_code == 422 and refused.json()["code"] == "uncertain_confirmation"
    detail = refused.json()["detail"]
    assert "not been placed" in detail and "Yes, confirm" in detail and "call staff" in detail
    assert orders(spoken) == []


def test_overlapping_speakers_are_refused_in_the_spoken_mode(spoken):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    refused = speak_consent(spoken, sid, mark="~")
    assert refused.status_code == 422 and refused.json()["code"] == "consent_recheck" and orders(spoken) == []
    assert "not been placed" in refused.json()["detail"] and "once more" in refused.json()["detail"]
    assert "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()


# --- Second spoken confirmation (docs/SPOKEN_CONFIRMATION.md) -------------------------------------------------------
# "~" = the verifier approved the words but the overlap score was too high (what reverberant rooms do to one speaker);
# "^" = speech before/after the consent words (a speaker change). Different text = a different (fresh) recording.

def reviewed_cart(client, table=5):
    sid = session(client, table)
    say(client, sid, "one idli")
    say(client, sid, "confirm my order")
    return sid


def window(settings, sid):
    with connection(settings.database) as db:
        return json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0]
                          ).get("consent_recheck")


def test_a_second_fresh_spoken_confirmation_places_exactly_one_order(spoken):
    sid = reviewed_cart(spoken)
    first = speak_consent(spoken, sid, "Yes, confirm", mark="~")
    assert first.json()["code"] == "consent_recheck" and orders(spoken) == []
    second = speak_consent(spoken, sid, "Yes, confirm.", mark="~")  # A new recording, same review.
    assert second.status_code == 200, second.text
    assert second.json()["conversation_state"] == "DISPATCH_PENDING" and orders(spoken) == []  # Stop window first.
    assert window(spoken.settings, sid) is None  # Single use.
    expire(spoken.settings, sid)
    assert spoken.post(f"/api/v1/sessions/{sid}/dispatch").json()["state"] == "placed"
    assert len(orders(spoken)) == 1
    # Saying it again, or calling dispatch again, never creates a second ticket.
    speak_consent(spoken, sid, "Yes, confirm!", mark="~")
    speak_consent(spoken, sid, "Yes, confirm", mark="!")
    spoken.post(f"/api/v1/sessions/{sid}/dispatch")
    assert len(orders(spoken)) == 1


def test_a_clean_first_confirmation_needs_no_second(spoken):
    sid = reviewed_cart(spoken)
    held = speak_consent(spoken, sid, "Yes, confirm", mark="!")
    assert held.json()["conversation_state"] == "DISPATCH_PENDING" and window(spoken.settings, sid) is None


def test_the_second_confirmation_can_still_be_stopped(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    assert speak_consent(spoken, sid, "Yes, confirm.", mark="~").json()["conversation_state"] == "DISPATCH_PENDING"
    assert spoken.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()["state"] == "stopped"
    expire(spoken.settings, sid)
    spoken.post(f"/api/v1/sessions/{sid}/dispatch")
    assert orders(spoken) == []


def test_a_replayed_recording_is_not_a_second_confirmation(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    replay = speak_consent(spoken, sid, "Yes, confirm", mark="~")  # Byte-identical upload.
    assert replay.status_code == 422 and replay.json()["code"] == "consent_recheck"
    assert orders(spoken) == [] and "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()


@pytest.mark.parametrize("between", ["no, wait", "wait", "yes but add a coffee", "hmm maybe", "what's the total"])
def test_anything_else_said_in_the_window_closes_it(spoken, between):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    speak_consent(spoken, sid, between, mark="")  # The verifier did not approve this recording.
    assert window(spoken.settings, sid) is None
    again = speak_consent(spoken, sid, "Yes, confirm.", mark="~")  # Never a second confirmation now.
    assert orders(spoken) == [] and "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()
    if again.status_code == 200:  # "no, wait" withdrew the review itself: the order is read back again.
        assert again.json()["requires_confirmation"] and again.json()["conversation_state"] != "DISPATCH_PENDING"
    else:  # The review is still pending: this is a first confirmation again.
        assert again.json()["code"] == "consent_recheck"


def test_negative_speech_is_never_accepted_as_the_second_confirmation(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    for phrase in ["no, don't confirm", "cancel it", "my friend will confirm later"]:
        speak_consent(spoken, sid, phrase, mark="")
    assert orders(spoken) == [] and "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()


def test_a_speaker_change_on_the_second_attempt_goes_to_the_button(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    refused = speak_consent(spoken, sid, "Yes, confirm.", mark="^")
    assert refused.status_code == 422 and refused.json()["code"] == "consent_overlap"
    assert "tap “Yes, confirm”" in refused.json()["detail"] and window(spoken.settings, sid) is None
    assert orders(spoken) == []
    assert say(spoken, sid, "Yes, confirm", source="text")["order"]["status"] == "NEW"  # The button still works.


def test_a_clearly_two_voice_second_attempt_goes_to_the_button(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    refused = speak_consent(spoken, sid, "Yes, confirm.", mark="#")  # Overlap score above the room-calibrated ceiling.
    assert refused.status_code == 422 and refused.json()["code"] == "consent_overlap" and orders(spoken) == []


def test_the_window_is_bound_to_the_reviewed_cart_version(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    say(spoken, sid, "add one filter coffee")  # Cart changed: that review and its window no longer apply.
    say(spoken, sid, "confirm my order")
    again = speak_consent(spoken, sid, "Yes, confirm.", mark="~")
    assert again.status_code == 422 and again.json()["code"] == "consent_recheck" and orders(spoken) == []


def test_the_window_expires(spoken):
    sid = reviewed_cart(spoken)
    speak_consent(spoken, sid, "Yes, confirm", mark="~")
    with connection(spoken.settings.database, write=True) as db:
        context = json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0])
        context["consent_recheck"]["expires"] = time.time() - 1
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))
    late = speak_consent(spoken, sid, "Yes, confirm.", mark="~")
    assert late.status_code == 422 and late.json()["code"] == "consent_recheck" and orders(spoken) == []


def test_windows_are_isolated_between_sessions(spoken):
    first = reviewed_cart(spoken, 5)
    other = reviewed_cart(spoken, 6)
    speak_consent(spoken, first, "Yes, confirm", mark="~")
    elsewhere = speak_consent(spoken, other, "Yes, confirm.", mark="~")  # Table 6 never had a first attempt.
    assert elsewhere.status_code == 422 and elsewhere.json()["code"] == "consent_recheck" and orders(spoken) == []


def test_the_button_mode_never_opens_a_second_spoken_window(settings):
    with TestClient(create_app(replace(settings, spoken_dispatch="button", overlap_check=True), Ears)) as client:
        authorize(client, settings)
        sid = reviewed_cart(client)
        for text in ["Yes, confirm", "Yes, confirm."]:
            refused = speak_consent(client, sid, text, mark="~")
            assert refused.status_code == 422 and refused.json()["code"] == "consent_overlap"
        assert window(settings, sid) is None and orders(client) == []


def test_diagnostics_explain_each_consent_recording(spoken):
    sid = reviewed_cart(spoken)

    def upload(text, diagnostics):
        data = {"session_id": sid, "language": "en-IN", **({"diagnostics": "true"} if diagnostics else {})}
        return spoken.post("/api/v1/speech/transcribe", data=data, files={"audio": ("a.wav", text.encode())}).json()

    quiet = upload("~Yes, confirm", False)
    assert quiet["code"] == "consent_recheck" and "consent_report" not in quiet  # Only when asked for.
    spoken_settings = spoken.settings
    with connection(spoken_settings.database, write=True) as db:  # Start over: close that window.
        context = json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0])
        context.pop("consent_recheck")
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))
    refused = upload("~Yes, confirm", True)["consent_report"]
    assert refused == {"transcript": "Yes, confirm", "confirmation_mode": "spoken_demo", "step": "first",
                       "verifier_decision": "approve", "approved_by": ["en-IN"], "overlap_score": 0.61,
                       "overlap_threshold": 0.25, "outside_speech_s": 0.35, "outside_limit_s": 0.3,
                       "overlap_reason": "overlap_score", "rejection_reason": "overlap_score", "result": "refused",
                       "recheck_seconds": 30}
    accepted = upload("~Yes, confirm.", True)
    assert accepted["confirmation_receipt"] and accepted["consent_report"]["step"] == "second"
    assert accepted["consent_report"]["result"] == "receipt" and accepted["consent_report"]["rejection_reason"] is None
    # The second attempt is judged against its own limits, and the report says which.
    assert accepted["consent_report"]["overlap_threshold"] == 0.87 and accepted["consent_report"]["outside_speech_s"] == 0.0
    assert "confirmation_receipt" not in json.dumps(accepted["consent_report"])
    ordinary = upload("hmm maybe", True)["consent_report"]
    assert ordinary["rejection_reason"] == "verifier_affirm_uncertain" and ordinary["result"] == "refused"


def test_browser_recognition_can_never_grant_consent(spoken):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    refused = spoken.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "yes confirm", "language": "en-IN", "source": "browser"})
    assert refused.status_code == 422 and orders(spoken) == []


def test_a_forged_or_replayed_receipt_is_refused(spoken):
    sid, other = session(spoken), session(spoken, 9)
    for table in (sid, other):
        say(spoken, table, "one idli")
        say(spoken, table, "confirm my order")
    heard = spoken.post("/api/v1/speech/transcribe", data={"session_id": other, "language": "en-IN"},
                        files={"audio": ("a.wav", b"!Yes, confirm")}).json()
    stolen = spoken.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "Yes, confirm", "language": "en-IN", "source": "local",
        "confirmation_receipt": heard["confirmation_receipt"]})
    assert stolen.status_code == 422 and orders(spoken) == []  # Another table's consent is not this table's.


def test_cancellation_and_staff_fallbacks_remain(spoken):
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    assert speak_consent(spoken, sid).json()["conversation_state"] == "DISPATCH_PENDING"
    stopped = spoken.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()
    assert stopped["state"] == "stopped" and orders(spoken) == []
    staff = say(spoken, sid, "call staff please")
    assert staff["intent"] == "CALL_STAFF"


def test_a_hosted_model_reading_never_stands_in_for_the_verifier(spoken):
    """Even if a model reads "yes confirm" as PLACE_ORDER, only the server's verifier receipt can place an order."""
    sid = session(spoken)
    say(spoken, sid, "one idli")
    say(spoken, sid, "confirm my order")
    for source in ("text", "local"):
        body = {"session_id": sid, "text": "yes go ahead and place the order", "language": "en-IN", "source": source}
        spoken.post("/api/v1/conversations/message", json=body)
    assert "dispatch_in" not in spoken.get(f"/api/v1/sessions/{sid}/cart").json()


def test_the_button_default_still_asks_for_the_tap(settings):
    with TestClient(create_app(replace(settings, spoken_dispatch="button", overlap_check=True), Ears)) as client:
        authorize(client, settings)
        sid = session(client)
        say(client, sid, "one idli")
        review = speak_consent(client, sid, "Confirm the order", mark="").json()
        assert review["requires_confirmation"] and "Tap “Yes, confirm”" in review["assistant_message"]
        refused = speak_consent(client, sid, "Confirm the order")
        assert refused.status_code == 422 and refused.json()["code"] == "consent_needs_button"
        assert client.get("/api/v1/orders").json() == []


def test_sessions_are_isolated_in_the_spoken_mode(spoken):
    first, second = session(spoken), session(spoken, 6)
    say(spoken, first, "one idli")
    say(spoken, second, "two filter coffees")
    say(spoken, first, "confirm my order")
    say(spoken, second, "confirm my order")
    speak_consent(spoken, first)
    expire(spoken.settings, first)
    spoken.post(f"/api/v1/sessions/{first}/dispatch")
    assert len(orders(spoken)) == 1
    assert counts(spoken.get(f"/api/v1/sessions/{second}/cart").json()) == {"filter-coffee": 2}
