"""No single-speaker requirement (owner decision 2026-12-13): a verifier-approved spoken "Yes, confirm" starts the
stop window even when the one-voice detector heard more than one person. Word-level vetoes, the stop window and the
cart-version receipt are unchanged."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from conftest import authorize
from test_dispatch_hold import Ears, expire, orders, reviewed, say, session, speak_consent


@pytest.fixture
def table(settings):
    demo = replace(settings, spoken_dispatch="hold", dispatch_hold_seconds=5)
    with TestClient(create_app(demo, Ears)) as client:
        authorize(client, demo)
        client.settings = demo
        yield client


def test_the_check_is_off_by_default():
    assert Settings().overlap_check is False


@pytest.mark.parametrize("mark", ["~", "^", "#"])
@pytest.mark.parametrize("lang,yes", [("en-IN", "Yes, confirm"), ("hi-IN", "हाँ कन्फर्म"), ("kn-IN", "ಹೌದು ದೃಢೀಕರಿಸಿ")])
def test_several_voices_still_start_the_countdown(table, mark, lang, yes):
    sid = session(table)
    reviewed(table, sid, lang)
    reply = speak_consent(table, sid, yes, lang, mark=mark)
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["conversation_state"] == "DISPATCH_PENDING" and body["order"] is None and orders(table) == []
    expire(table.settings, sid)
    assert table.post(f"/api/v1/sessions/{sid}/dispatch").json()["order"]["status"] == "NEW"
    assert len(orders(table)) == 1


def test_stop_still_cancels_the_countdown(table):
    sid = session(table)
    reviewed(table, sid)
    assert speak_consent(table, sid, mark="~").status_code == 200
    assert table.post(f"/api/v1/sessions/{sid}/dispatch/stop").json()["state"] == "stopped"
    expire(table.settings, sid)
    table.post(f"/api/v1/sessions/{sid}/dispatch")
    assert orders(table) == []


@pytest.mark.parametrize("text", ["No, don't place it", "wait", "what is in the dosa"])
def test_unclear_or_negative_speech_is_not_consent(table, text):
    sid = session(table)
    reviewed(table, sid)
    reply = speak_consent(table, sid, text, mark="?")
    assert reply.status_code != 200 or reply.json()["conversation_state"] != "DISPATCH_PENDING"
    assert orders(table) == []
