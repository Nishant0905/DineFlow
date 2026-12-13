"""The kitchen queue must stay empty from recording registration through interpretation."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import ordering
from app.database import connection
from app.intelligence import Advisor
from app.main import create_app
from app.sarvam import SarvamClient
from app.speech import SpeechProblem
from conftest import authorize
from test_device import turn
from test_dispatch_hold import Ears, held, orders, say, session, speak_consent
from test_intelligence import KEY, Chat, advice


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=ordering.time.time())
    monkeypatch.setattr(ordering, "time", SimpleNamespace(time=lambda: clock.now))
    return clock


@pytest.fixture
def hold_settings(settings):
    return replace(settings, dispatch_hold_seconds=5)


@pytest.fixture
def app(hold_settings):
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        yield client


def deadline(settings, sid):
    with connection(settings.database) as db:
        return db.execute("SELECT dispatch_at FROM carts WHERE session_id=?", (sid,)).fetchone()[0]


def register(client, sid, hold, request_id=None):
    return client.post(f"/api/v1/sessions/{sid}/dispatch/recording",
                       json={"request_id": request_id or str(uuid4()), "hold_id": hold["dispatch"]["hold_id"]})


def upload(client, sid, recording, words):
    data = {"session_id": sid, "language": "en-IN"}
    if recording:
        data["interruption_id"] = recording
    return client.post("/api/v1/speech/transcribe", data=data, files={"audio": ("turn.wav", words.encode())})


def assert_unsent(client, settings, sid, phase):
    dispatch = client.post(f"/api/v1/sessions/{sid}/dispatch").raise_for_status().json()
    assert dispatch["order"] is None
    assert dispatch["cart"]["confirmation_state"] == phase
    assert not dispatch["cart"]["requires_confirmation"] and dispatch["dispatch"] is None
    assert orders(client) == []  # Same endpoint the kitchen dashboard polls.
    with connection(settings.database) as db:
        state = db.execute("SELECT pending_version, dispatch_at, interruption_state FROM carts WHERE session_id=?",
                           (sid,)).fetchone()
        assert tuple(state) == (None, None, phase)
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM order_status_history").fetchone()[0] == 0


@pytest.mark.parametrize("elapsed", ["confirmation", 0, 1, 4, 4.9, 4.999])
def test_recording_revokes_consent_before_each_deadline(app, hold_settings, clock, elapsed):
    sid = session(app)
    reply = held(app, sid)
    assert reply["cart"]["confirmation_state"] == "holding"
    due = deadline(hold_settings, sid)
    clock.now = due - reply["dispatch"]["seconds"] if elapsed == "confirmation" else due - 5 + elapsed
    receipt = register(app, sid, reply).raise_for_status().json()
    assert receipt["cart"]["confirmation_state"] == "recording"
    clock.now = due + 10
    assert_unsent(app, hold_settings, sid, "recording")
    heard = upload(app, sid, receipt["interruption_id"], "!Stop").raise_for_status().json()
    assert "confirmation_receipt" not in heard
    result = say(app, sid, heard["transcript"], source="local", interruption_id=heard["interruption_id"])
    assert result["assistant_message"].startswith("Stopped")
    assert_unsent(app, hold_settings, sid, "cancelled")


@pytest.mark.parametrize(("words", "items"), [
    ("Wait", {"idli": 1}), ("Cancel the order", {"idli": 1}), ("Yes, confirm", {"idli": 1}),
    ("Add one filter coffee", {"idli": 1, "filter-coffee": 1}),
])
def test_interpretation_never_reuses_revoked_consent(app, hold_settings, clock, words, items):
    sid = session(app)
    reply = held(app, sid)
    due = deadline(hold_settings, sid)
    ident = register(app, sid, reply).raise_for_status().json()["interruption_id"]
    heard = upload(app, sid, ident, "!" + words).raise_for_status().json()
    assert_unsent(app, hold_settings, sid, "processing")
    clock.now = due + 10
    result = say(app, sid, heard["transcript"], source="local", interruption_id=ident)
    assert {line["item_id"]: line["quantity"] for line in result["cart"]["items"]} == items
    assert_unsent(app, hold_settings, sid, "cancelled")
    assert say(app, sid, "Confirm my order")["cart"]["confirmation_state"] == "awaiting_confirmation"
    assert say(app, sid, "Yes, confirm")["cart"]["confirmation_state"] == "dispatched"
    assert len(orders(app)) == 1


@pytest.mark.parametrize("outcome", ["clear", "unintelligible", "timeout"])
def test_transcription_past_deadline_cannot_dispatch(hold_settings, clock, outcome):
    started, resume = Event(), Event()

    class SlowSpeech(Ears):
        async def transcribe(self, audio, language, **kwargs):
            if audio == b"!Yes, confirm":
                return await super().transcribe(audio, language, **kwargs)
            started.set()
            assert await asyncio.to_thread(resume.wait, 5)
            if outcome == "timeout":
                raise SpeechProblem(504, "speech_timeout", "Transcription timed out.")
            return await super().transcribe(b"!Stop" if outcome == "clear" else b"unclear", language, **kwargs)

    with TestClient(create_app(hold_settings, SlowSpeech)) as client, ThreadPoolExecutor() as pool:
        authorize(client, hold_settings)
        sid = session(client)
        reply = held(client, sid)
        due = deadline(hold_settings, sid)
        clock.now = due - 0.1
        # A legacy upload has no begin request. It still blocks dispatch once it reaches transcription.
        if outcome == "clear":
            ident = None
        else:
            ident = register(client, sid, reply).raise_for_status().json()["interruption_id"]
        in_flight = pool.submit(upload, client, sid, ident, "interruption")
        try:
            assert started.wait(5)
            clock.now = due + 10
            assert_unsent(client, hold_settings, sid, "processing")
            if ident:
                assert upload(client, sid, ident, "duplicate").status_code == 409
        finally:
            resume.set()
        response = in_flight.result(timeout=5)
        if outcome == "clear":
            heard = response.raise_for_status().json()
            say(client, sid, heard["transcript"], source="local", interruption_id=heard["interruption_id"])
        elif outcome == "unintelligible":
            assert response.raise_for_status().json()["needs_review"]
        else:
            assert response.status_code == 504
        assert_unsent(client, hold_settings, sid, "cancelled")


@pytest.mark.parametrize("fails", [False, True])
def test_cloud_interpretation_past_deadline_remains_unsent(hold_settings, clock, fails):
    started, resume = Event(), Event()
    tamil = "கொஞ்சம் காத்திருங்கள்"
    hosted = replace(hold_settings, intelligence="enhanced", sarvam_key=KEY, languages="en-IN,hi-IN,kn-IN,ta-IN",
                     natural_replies=False, sarvam_budget_rupees=5)
    chat = Chat(script={tamil: advice("Wait", language="ta-IN")})

    async def slow_chat(request):
        if json.loads(request.content)["messages"][1]["content"].find(tamil) >= 0:
            started.set()
            assert await asyncio.to_thread(resume.wait, 5)
            if fails:
                raise httpx.ReadTimeout("mock Sarvam timeout", request=request)
        return chat(request)

    advisor = Advisor(SarvamClient(hosted, transport=httpx.MockTransport(slow_chat)), "enhanced")
    with TestClient(create_app(hosted, Ears, advisor=advisor)) as client, ThreadPoolExecutor() as pool:
        authorize(client, hosted)
        sid = session(client)
        reply = held(client, sid)
        due = deadline(hosted, sid)
        ident = register(client, sid, reply).raise_for_status().json()["interruption_id"]
        heard = upload(client, sid, ident, "!" + tamil).raise_for_status().json()
        in_flight = pool.submit(say, client, sid, heard["transcript"], "ta-IN", source="local", interruption_id=ident)
        try:
            assert started.wait(5)
            clock.now = due + 10
            assert_unsent(client, hosted, sid, "processing")
        finally:
            resume.set()
        stopped = in_flight.result(timeout=5)
        assert stopped.get("order") is None
        if fails:
            assert "Review it again" in stopped["assistant_message"]
        assert_unsent(client, hosted, sid, "cancelled")


@pytest.mark.parametrize("upload_started", [False, True])
def test_refresh_restart_and_late_upload_after_fresh_review(hold_settings, clock, upload_started):
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        sid = session(client)
        reply = held(client, sid)
        due = deadline(hold_settings, sid)
        ident = register(client, sid, reply).raise_for_status().json()["interruption_id"]
        if upload_started:
            upload(client, sid, ident, "!Add one filter coffee").raise_for_status()
    clock.now = due + 10
    with TestClient(create_app(hold_settings, Ears)) as client:
        authorize(client, hold_settings)
        phase = "processing" if upload_started else "recording"
        # The page refresh uses GET /cart and can offer a fresh review without resurrecting the old deadline.
        assert client.get(f"/api/v1/sessions/{sid}/cart").json()["confirmation_state"] == phase
        assert_unsent(client, hold_settings, sid, phase)
        assert say(client, sid, "Confirm my order")["requires_confirmation"]
        assert upload(client, sid, ident, "!Yes, confirm").status_code == 409
        late = client.post("/api/v1/conversations/message",
                           json={"session_id": sid, "source": "local", "interruption_id": ident,
                                 "text": "Add one filter coffee"})
        assert late.status_code == 409
        assert say(client, sid, "Yes, confirm")["order"]["items"][0]["item_id"] == "idli"
        assert len(orders(client)) == 1


def test_duplicate_and_stale_registration_cannot_change_a_new_hold(app, hold_settings, clock):
    sid = session(app)
    reply = held(app, sid)
    ident = str(uuid4())
    assert register(app, sid, reply, ident).raise_for_status().json()["interruption_id"] == ident
    assert register(app, sid, reply, ident).raise_for_status().json()["interruption_id"] == ident
    assert register(app, sid, reply).status_code == 409
    assert say(app, sid, "Confirm my order")["requires_confirmation"]
    new = speak_consent(app, sid).raise_for_status().json()
    assert new["dispatch"]["hold_id"] != reply["dispatch"]["hold_id"]
    assert register(app, sid, reply, ident).status_code == 409
    clock.now = deadline(hold_settings, sid) + 10
    assert app.post(f"/api/v1/sessions/{sid}/dispatch").json()["state"] == "placed"
    assert len(orders(app)) == 1


@pytest.mark.parametrize("before_deadline", [True, False])
def test_dispatch_and_recording_serialize_at_deadline(app, hold_settings, clock, before_deadline):
    sid = session(app)
    reply = held(app, sid)
    due = deadline(hold_settings, sid)
    clock.now = due - 0.001 if before_deadline else due
    ready = Barrier(2)

    def dispatch():
        ready.wait(timeout=5)
        return app.post(f"/api/v1/sessions/{sid}/dispatch").raise_for_status().json()

    with ThreadPoolExecutor() as pool:
        pending = pool.submit(dispatch)
        ready.wait(timeout=5)
        interrupted = register(app, sid, reply)
        dispatched = pending.result(timeout=5)
    clock.now = due + 10
    if before_deadline:
        assert interrupted.status_code == 200 and dispatched["order"] is None
        assert_unsent(app, hold_settings, sid, "recording")
    else:
        assert interrupted.status_code == 409 and dispatched["state"] == "placed"
        assert app.post(f"/api/v1/sessions/{sid}/dispatch").json()["order"]["id"] == dispatched["order"]["id"]
        assert len(orders(app)) == 1
        with connection(hold_settings.database) as db:
            assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM order_status_history").fetchone()[0] == 1


def test_authenticated_device_registers_before_audio(app, hold_settings, clock):
    device = app.post("/api/v1/devices", json={"name": "Demo device", "table_number": 5}).raise_for_status().json()
    token = device["token"]
    turn(app, token, text="Add one idli")
    turn(app, token, text="Confirm my order")
    held_order = turn(app, token, audio="!Yes, confirm")
    sid = held_order["session_id"]
    due = deadline(hold_settings, sid)
    path = "/api/v1/device/dispatch/recording"
    payload = {"request_id": str(uuid4()), "hold_id": held_order["dispatch"]["hold_id"]}
    assert app.post(path, json=payload).status_code == 401
    headers = {"Authorization": f"Bearer {token}"}
    ident = app.post(path, headers=headers, json=payload).raise_for_status().json()["interruption_id"]
    clock.now = due + 10
    assert_unsent(app, hold_settings, sid, "recording")
    assert app.get("/api/v1/device/state", headers=headers).json()["dispatch"] is None
    result = app.post("/api/v1/device/turn", headers=headers,
                      data={"request_id": str(uuid4()), "interruption_id": ident},
                      files={"audio": ("a.wav", b"!Wait")}).raise_for_status().json()
    assert result["assistant_message"].startswith("Stopped")
    assert_unsent(app, hold_settings, sid, "cancelled")


@pytest.mark.parametrize(("language", "stop"), [("hi-IN", "रोको"), ("kn-IN", "ನಿಲ್ಲಿಸಿ")])
def test_browser_recognition_interrupts_without_server_audio_upload(app, hold_settings, clock, language, stop):
    sid = session(app)
    reply = held(app, sid, language)
    due = deadline(hold_settings, sid)
    ident = register(app, sid, reply).raise_for_status().json()["interruption_id"]
    clock.now = due + 10
    result = say(app, sid, stop, language, source="browser", interruption_id=ident)
    assert result["language"] == language and result["order"] is None
    assert_unsent(app, hold_settings, sid, "cancelled")


@pytest.mark.parametrize("changed", ["version", "price", "availability"])
def test_uninterrupted_hold_revalidates_cart_and_menu_before_dispatch(app, hold_settings, clock, changed):
    sid = session(app)
    held(app, sid)
    due = deadline(hold_settings, sid)
    with connection(hold_settings.database, write=True) as db:
        if changed == "version":
            db.execute("UPDATE carts SET version=version+1 WHERE session_id=?", (sid,))
        elif changed == "price":
            db.execute("UPDATE menu_items SET price_paise=price_paise+100 WHERE id='idli'")
        else:
            db.execute("UPDATE menu_items SET available=0 WHERE id='idli'")
    clock.now = due + 1
    assert app.post(f"/api/v1/sessions/{sid}/dispatch").raise_for_status().json()["order"] is None
    assert orders(app) == []
    with connection(hold_settings.database) as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
        assert tuple(db.execute("SELECT pending_version, dispatch_at FROM carts WHERE session_id=?",
                                (sid,)).fetchone()) == (None, None)
