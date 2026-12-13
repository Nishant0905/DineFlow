"""Pre-dispatch hold after verified spoken consent, the Stop button / double press, and overlapping voices.

Nothing reaches the kitchen while a hold is pending; any change, stop or refusal withdraws it; the deadline
survives a restart; dispatch happens exactly once and re-validates the reviewed cart version."""
import json
import time
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.database import connection
from app.main import create_app
from conftest import authorize
from test_device import turn


class Ears:
    """Uploaded bytes are the transcript. "!" = the consent verifier approved; "~" = approved words, but the one-voice
    check's overlap score was too high; "#" = the same, with a score above the second-confirmation ceiling; "^" = approved
    words with speech before/after them (a speaker change)."""

    def __init__(self, _settings):
        pass

    async def start(self):
        pass

    async def close(self):
        pass

    def capability(self):
        return {"available": True, "provider": "scripted"}

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        text = audio.decode()
        mark = text[:1] if text[:1] in "!~^#" else ""
        text = text.lstrip("!~^#")
        result = {"transcript": text, "language": "en-IN" if language == "auto" else language, "provider": "scripted",
                  "needs_review": not mark, "confirmation_confident": mark == "!" and review_pending}
        if review_pending:
            result["consent"] = {"decision": {"!": "approve", "~": "overlap", "^": "overlap", "#": "overlap"}.get(mark, "affirm_uncertain"),
                                 "approved_by": ["en-IN"] if mark else [],
                                 "overlap_score": {"!": 0.08, "~": 0.61, "^": 0.12, "#": 0.95}.get(mark),
                                 "outside_speech_s": {"!": 0.0, "~": 0.35, "^": 0.9, "#": 0.0}.get(mark),
                                 "outside_sustained_s": {"!": 0.0, "~": 0.0, "^": 0.9, "#": 0.0}.get(mark),
                                 "overlap_reason": {"~": "overlap_score", "^": "speech_outside_consent",
                                                    "#": "overlap_score"}.get(mark)}
        return result


@pytest.fixture
def hold_settings(settings):
    return replace(settings, dispatch_hold_seconds=5, overlap_check=True)  # legacy one-voice check, opt-in


@pytest.fixture
def app(hold_settings):
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        yield client


def session(client, table=5):
    return client.post("/api/v1/sessions", json={"table_number": table}).json()["session_id"]


def say(client, sid, text, lang="en-IN", **extra):
    response = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": text, "language": lang, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def speak_consent(client, sid, text="Yes, confirm", lang="en-IN", mark="!"):
    heard = client.post("/api/v1/speech/transcribe", data={"session_id": sid, "language": lang},
                        files={"audio": ("a.wav", (mark + text).encode())})
    if heard.status_code != 200:
        return heard
    body = {"session_id": sid, "text": heard.json()["transcript"], "language": lang, "source": "local",
            "confirmation_receipt": heard.json().get("confirmation_receipt")}
    return client.post("/api/v1/conversations/message", json=body)


def reviewed(client, sid, lang="en-IN"):
    say(client, sid, {"en-IN": "Add one idli", "hi-IN": "एक इडली जोड़ो", "kn-IN": "ಒಂದು ಇಡ್ಲಿ ಸೇರಿಸಿ"}[lang], lang)
    assert say(client, sid, {"en-IN": "Confirm my order", "hi-IN": "ऑर्डर कन्फर्म करो",
                             "kn-IN": "ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ"}[lang], lang)["requires_confirmation"]


def held(client, sid, lang="en-IN"):
    reviewed(client, sid, lang)
    reply = speak_consent(client, sid, {"en-IN": "Yes, confirm", "hi-IN": "हाँ कन्फर्म", "kn-IN": "ಹೌದು ದೃಢೀಕರಿಸಿ"}[lang], lang)
    assert reply.status_code == 200, reply.text
    return reply.json()


def expire(settings, sid):
    with connection(settings.database, write=True) as db:
        db.execute("UPDATE carts SET dispatch_at=? WHERE session_id=?", (time.time() - 1, sid))


def orders(client):
    return client.get("/api/v1/orders").json()


def test_spoken_consent_holds_the_order_and_the_kitchen_sees_nothing_until_dispatch(app, hold_settings):
    sid = session(app)
    reply = held(app, sid)
    assert reply["conversation_state"] == "DISPATCH_PENDING" and reply["order"] is None
    # Five seconds after the announcement has been heard (its length is estimated for the web page).
    assert reply["dispatch"]["seconds"] == pytest.approx(5 + reply["dispatch"]["announcement_seconds"], abs=0.2)
    assert reply["dispatch"]["announcement_seconds"] > 2
    assert "5 seconds" in reply["assistant_message"] and "Tap Stop" in reply["assistant_message"]
    assert "say stop" not in reply["assistant_message"].lower()  # The microphone is push-to-talk.
    assert orders(app) == []
    assert app.post(f"/api/v1/sessions/{sid}/dispatch").json()["state"] == "pending"
    expire(hold_settings, sid)
    placed = app.post(f"/api/v1/sessions/{sid}/dispatch").json()
    assert placed["state"] == "placed" and placed["order"]["status"] == "NEW"
    assert placed["order"]["number"] in placed["assistant_message"]
    again = app.post(f"/api/v1/sessions/{sid}/dispatch").json()
    assert again["order"]["id"] == placed["order"]["id"] and len(orders(app)) == 1


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "kn-IN"])
def test_stop_button_before_the_deadline_sends_nothing(app, hold_settings, lang):
    sid = session(app)
    held(app, sid, lang)
    stopped = app.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()
    assert stopped["state"] == "stopped" and stopped["cart"]["items"] and not stopped["cart"]["requires_confirmation"]
    expire(hold_settings, sid)
    assert app.post(f"/api/v1/sessions/{sid}/dispatch").json()["state"] == "none"
    assert orders(app) == []
    # The spent consent cannot be replayed: a new review is needed.
    assert speak_consent(app, sid, lang=lang).status_code == 422 or orders(app) == []


@pytest.mark.parametrize(("text", "lang"), [("Stop", "en-IN"), ("Wait", "en-IN"), ("Cancel the order", "en-IN"),
                                            ("रोको", "hi-IN"), ("ನಿಲ್ಲಿಸಿ", "kn-IN")])
def test_saying_stop_during_the_hold_also_stops_it(app, hold_settings, text, lang):
    sid = session(app)
    held(app, sid, lang)
    reply = say(app, sid, text, lang)
    assert reply["conversation_state"] in {"CART_ACTIVE", "BROWSING"} and reply["order"] is None
    assert {"en-IN": "Stopped", "hi-IN": "रोक दिया", "kn-IN": "ನಿಲ್ಲಿಸಲಾಗಿದೆ"}[lang] in reply["assistant_message"]
    expire(hold_settings, sid)
    app.post(f"/api/v1/sessions/{sid}/dispatch")
    assert orders(app) == []


def test_a_cart_change_during_the_hold_withdraws_it(app, hold_settings):
    sid = session(app)
    held(app, sid)
    reply = say(app, sid, "Add one filter coffee")
    assert reply["assistant_message"].startswith("Stopped") and len(reply["cart"]["items"]) == 2
    expire(hold_settings, sid)
    app.post(f"/api/v1/sessions/{sid}/dispatch")
    assert orders(app) == []


def test_repeating_consent_during_the_hold_does_not_duplicate(app, hold_settings):
    sid = session(app)
    held(app, sid)
    again = say(app, sid, "Yes, confirm", source="text")
    assert again["conversation_state"] == "DISPATCH_PENDING"
    expire(hold_settings, sid)
    app.post(f"/api/v1/sessions/{sid}/dispatch")
    app.post(f"/api/v1/sessions/{sid}/dispatch")
    assert len(orders(app)) == 1


def test_the_server_dispatches_by_itself_and_after_a_restart(hold_settings):
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        sid = session(client)
        held(client, sid)
    # The process stops during the hold; the deadline passes while it is down.
    expire(hold_settings, sid)
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        for _ in range(40):
            if orders(client):
                break
            time.sleep(0.1)
        assert len(orders(client)) == 1  # Placed by the background loop, without any client request.
        time.sleep(0.6)
        assert len(orders(client)) == 1


def test_stop_just_after_dispatch_cancels_while_the_kitchen_has_not_accepted(app, hold_settings):
    sid = session(app)
    held(app, sid)
    expire(hold_settings, sid)
    placed = app.post(f"/api/v1/sessions/{sid}/dispatch").json()["order"]
    stopped = app.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()
    assert stopped["state"] == "cancelled" and stopped["order"]["status"] == "CANCELLED"
    assert app.get(f"/api/v1/orders/{placed['id']}").json()["status"] == "CANCELLED"


def test_stop_after_the_kitchen_accepted_is_truthful(app, hold_settings):
    sid = session(app)
    held(app, sid)
    expire(hold_settings, sid)
    placed = app.post(f"/api/v1/sessions/{sid}/dispatch").json()["order"]
    app.patch(f"/api/v1/orders/{placed['id']}/status", json={"status": "ACCEPTED"})
    late = app.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()
    assert late["order"]["status"] == "ACCEPTED" and "call staff" in late["assistant_message"]
    spoken = say(app, sid, "Stop")
    assert spoken["intent"] == "CANCEL_ORDER" and "call staff" in spoken["assistant_message"]


def test_a_spoken_stop_just_after_dispatch_cancels_that_order(app, hold_settings):
    sid = session(app)
    held(app, sid)
    expire(hold_settings, sid)
    reply = say(app, sid, "Wait")  # Arrives after the deadline: the order exists; cancel it, never a review.
    assert reply["intent"] == "CANCEL_ORDER" and reply["order"]["status"] == "CANCELLED"


def test_overlapping_voices_never_hold_or_place(app):
    sid = session(app)
    reviewed(app, sid)
    refused = speak_consent(app, sid, mark="~")
    # Spoken mode: nothing is placed; one more fresh spoken confirmation (or the button) is asked for.
    assert refused.status_code == 422 and refused.json()["code"] == "consent_recheck"
    assert "only one person" in refused.json()["detail"] and "not been placed" in refused.json()["detail"]
    assert app.get(f"/api/v1/sessions/{sid}/cart").json()["requires_confirmation"]
    assert "dispatch_in" not in app.get(f"/api/v1/sessions/{sid}/cart").json() and orders(app) == []
    # The deliberate button still works.
    assert say(app, sid, "Yes, confirm", source="text")["order"]["status"] == "NEW"


def test_button_mode_never_places_by_voice(hold_settings):
    with TestClient(create_app(replace(hold_settings, spoken_dispatch="button"), Ears)) as client:
        authorize(client, hold_settings)
        sid = session(client)
        reviewed(client, sid)
        refused = speak_consent(client, sid)
        assert refused.status_code == 422 and refused.json()["code"] == "consent_needs_button"
        assert "tap “Yes, confirm”" in refused.json()["detail"] and orders(client) == []
        assert say(client, sid, "Yes, confirm", source="text")["order"]["status"] == "NEW"


def test_gesture_and_button_confirmation_are_immediate(app):
    sid = session(app)
    reviewed(app, sid)
    assert say(app, sid, "Yes, confirm", source="text")["order"]["status"] == "NEW"


# --- Screenless device --------------------------------------------------------------------------------------

@pytest.fixture
def device(app):
    return app.post("/api/v1/devices", json={"name": "Table 3", "table_number": 3}).json()


def device_held(app, token):
    turn(app, token, audio="Add one idli")
    turn(app, token, audio="Confirm my order")
    reply = turn(app, token, audio="!Yes, confirm my order")
    assert reply["order"] is None and "press the button twice" in reply["assistant_message"].lower()
    return reply


def test_device_double_press_stops_the_hold(app, device, hold_settings):
    token, headers = device["token"], {"Authorization": f"Bearer {device['token']}"}
    device_held(app, token)
    stopped = app.post("/api/v1/device/gesture", headers=headers,
                       json={"request_id": str(uuid.uuid4()), "gesture": "cancel_double_press"}).json()
    assert "Stopped" in stopped["assistant_message"]
    sid = app.get("/api/v1/device/state", headers=headers).json()["session_id"]
    expire(hold_settings, sid)
    assert app.post("/api/v1/device/dispatch", headers=headers).json()["state"] == "none" and orders(app) == []


def test_device_dispatch_announces_the_order_once(app, device, hold_settings):
    token, headers = device["token"], {"Authorization": f"Bearer {device['token']}"}
    device_held(app, token)
    sid = app.get("/api/v1/device/state", headers=headers).json()["session_id"]
    assert app.post("/api/v1/device/dispatch", headers=headers).json()["state"] == "pending"
    expire(hold_settings, sid)
    placed = app.post("/api/v1/device/dispatch", headers=headers).json()
    assert placed["state"] == "placed" and placed["cue"] == "ordered" and placed["order"]["number"]
    assert app.post("/api/v1/device/dispatch", headers=headers).json()["order"] == placed["order"]
    assert len(orders(app)) == 1
    # A double press now cancels the just-placed order (the kitchen has not accepted it).
    cancelled = app.post("/api/v1/device/gesture", headers=headers,
                         json={"request_id": str(uuid.uuid4()), "gesture": "cancel_double_press"}).json()
    assert cancelled["order"]["status"] == "CANCELLED"


def test_device_overlap_is_spoken_with_the_button_alternative(app, device):
    token = device["token"]
    turn(app, token, audio="Add one idli")
    turn(app, token, audio="Confirm my order")
    reply = turn(app, token, audio="~Yes, confirm my order")
    assert reply["error"] == "consent_recheck" and "three times" in reply["assistant_message"]
    assert "once more" in reply["assistant_message"]
    assert orders(app) == []


def test_dispatch_endpoints_respect_session_isolation(app):
    import uuid as u
    assert app.post(f"/api/v1/sessions/{u.uuid4()}/dispatch").status_code == 404
    assert app.post(f"/api/v1/sessions/{u.uuid4()}/dispatch/stop").status_code == 404


def test_the_default_is_button_confirmation_and_the_review_asks_for_it(monkeypatch, settings):
    import importlib

    import app.config as config
    monkeypatch.delenv("SPOKEN_DISPATCH", raising=False)
    assert importlib.reload(config).Settings().spoken_dispatch == "button"
    monkeypatch.setenv("SPOKEN_DISPATCH", "anything else")
    assert importlib.reload(config).Settings().spoken_dispatch == "button"  # Unknown values fail safe.
    monkeypatch.delenv("SPOKEN_DISPATCH")
    importlib.reload(config)
    with TestClient(create_app(replace(settings, spoken_dispatch="button"), Ears)) as client:
        authorize(client, settings)
        sid = session(client)
        say(client, sid, "Add one idli")
        review = say(client, sid, "Confirm my order")
        assert "Tap “Yes, confirm” to send it" in review["assistant_message"]
        assert "Just say" not in review["assistant_message"] and review["requires_confirmation"]
        hindi = session(client, 6)
        say(client, hindi, "एक इडली जोड़ो", "hi-IN")
        assert "“हाँ, कन्फर्म” दबाएँ" in say(client, hindi, "ऑर्डर कन्फर्म करो", "hi-IN")["assistant_message"]
        made = client.post("/api/v1/devices", json={"name": "T3", "table_number": 3}).json()
        turn(client, made["token"], audio="Add one idli")
        spoken = turn(client, made["token"], audio="Confirm my order")
        assert "press the button three times quickly" in spoken["assistant_message"]
        assert "You can also" not in spoken.get("speech_text", "")
        heard = turn(client, made["token"], audio="!Yes, confirm my order")
        assert heard["error"] == "consent_needs_button" and "three times" in heard["assistant_message"]
        assert client.get("/api/v1/orders").json() == []
