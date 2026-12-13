"""Improved hybrid speech routing: a second opinion from Saaras when the local transcript is doubtful, reconciled
without ever dropping a negation, and a device turn that can only ask when the recognisers disagree. docs/SARVAM.md."""
import asyncio
import uuid
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import initialize
from app.main import create_app
from app.sarvam import CloudAssistedSpeech, reconcile
from conftest import authorize
from test_sarvam import KEY, FakeLocal, Server

CLOUD = (200, {"transcript": "two masala dosa", "language_code": "en-IN", "language_probability": 0.9})


def heard(text, language="en-IN", review=False):
    return {"transcript": text, "language": language, "provider": "x", "needs_review": review,
            "confirmation_confident": False}


def test_negation_heard_by_either_side_is_kept():
    for local, cloud in (("no coffee please", "one coffee please"), ("one coffee please", "no coffee please")):
        chosen = reconcile(heard(local), heard(cloud), "not_understood", lambda t, l: None)
        assert chosen["transcript"].startswith("no") and chosen["needs_review"] is True
        assert chosen["diagnostics"]["second_opinion"]["chosen"] == "negation_kept"


def test_cloud_reading_wins_only_when_understood():
    chosen = reconcile(heard("tu masala those"), heard("two masala dosa"), "not_understood", lambda t, l: None)
    assert chosen["transcript"] == "two masala dosa" and chosen["needs_review"] is False
    doubtful = reconcile(heard("tu masala those"), heard("to mass a lot"), "not_understood",
                         lambda t, l: "not_understood")
    assert doubtful["transcript"] == "tu masala those" and doubtful["needs_review"] is True
    assert doubtful["confirmation_confident"] is False


@pytest.fixture
def settings(tmp_path):
    initialize(tmp_path / "h.db")
    return replace(Settings(), database=tmp_path / "h.db", provider="hybrid", sarvam_key=KEY, sarvam_budget_rupees=5,
                   sarvam_stt_mode="codemix")


def speech(settings, server, checker):
    built = CloudAssistedSpeech(settings, local_factory=lambda s: FakeLocal(s), transport=httpx.MockTransport(server))
    built.second_opinion = checker
    return built


def test_understood_local_transcript_sends_nothing(settings):
    server = Server(CLOUD)
    result = asyncio.run(speech(settings, server, lambda t, l: None).transcribe(b"audio", "auto"))
    assert result["provider"] == "local" and server.requests == []


def test_not_understood_local_transcript_gets_a_codemix_second_opinion(settings):
    server = Server(CLOUD)
    result = asyncio.run(speech(settings, server, lambda t, l: None if t == "two masala dosa" else "not_understood")
                         .transcribe(b"audio", "auto"))
    assert result["transcript"] == "two masala dosa" and result["provider"] == "sarvam"
    assert result["diagnostics"]["second_opinion"]["local"] == "one idli"
    body = server.requests[0].content.decode("utf-8", "replace")
    assert 'name="mode"\r\n\r\ncodemix' in body


def test_second_opinion_failure_keeps_the_local_transcript(settings):
    server = Server((429, {}))
    result = asyncio.run(speech(settings, server, lambda t, l: "not_understood").transcribe(b"audio", "auto"))
    assert result["transcript"] == "one idli"
    assert result["diagnostics"]["second_opinion"]["unavailable"] == "rate_limited"


def test_consent_never_goes_to_the_cloud(settings):
    server = Server(CLOUD)
    asyncio.run(speech(settings, server, lambda t, l: "not_understood").transcribe(b"a", "auto", review_pending=True))
    assert server.requests == []


def test_cloud_detects_registry_languages(settings):
    server = Server((200, {"transcript": "இரண்டு மசாலா தோசை", "language_code": "ta-IN", "language_probability": .9}))
    built = CloudAssistedSpeech(replace(settings, provider="sarvam"), local_factory=lambda s: FakeLocal(s),
                                transport=httpx.MockTransport(server))
    built.languages = lambda: ("en-IN", "hi-IN", "kn-IN", "ta-IN")  # Tamil enabled, cloud profile ready.
    result = asyncio.run(built.transcribe(b"audio", "auto"))
    assert result["language"] == "ta-IN" and result["needs_review"] is False


def test_a_detection_outside_the_offered_languages_is_not_trusted(settings):
    from app.speech import SpeechProblem
    server = Server((200, {"transcript": "કાર ખાલી કરો", "language_code": "gu-IN", "language_probability": .6}))
    built = CloudAssistedSpeech(replace(settings, provider="sarvam"), local_factory=lambda s: FakeLocal(s, "speech_failed"),
                                transport=httpx.MockTransport(server))
    with pytest.raises(SpeechProblem) as problem:
        asyncio.run(built.transcribe(b"audio", "auto"))
    assert problem.value.code in {"uncertain_language", "speech_failed"}


def test_agreeing_recognisers_clear_the_review_flag():
    chosen = reconcile(heard("one dosa please", review=True), heard("One dosa please."), "local_review",
                       lambda t, l: None)
    assert chosen["needs_review"] is False and chosen["diagnostics"]["second_opinion"]["chosen"] == "agreed"


class DisagreeingEars:
    """Every recording comes back as a reconciled hybrid result the recognisers disagreed about."""

    def __init__(self, _settings):
        pass

    async def start(self): ...
    async def close(self): ...

    def capability(self):
        return {"available": True, "provider": "scripted"}

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        text = audio.decode()
        return {"transcript": text, "language": "en-IN", "provider": "sarvam", "needs_review": True,
                "confirmation_confident": False,
                "diagnostics": {"second_opinion": {"local": "?", "cloud": text, "chosen": "local_uncertain"}}}


def test_disagreeing_recognisers_can_only_ask_on_a_device(tmp_path):
    settings = replace(Settings(), database=tmp_path / "d.db", frontend=tmp_path / "dist", max_mb=1)
    with TestClient(create_app(settings, DisagreeingEars)) as client:
        authorize(client, settings)
        token = client.post("/api/v1/devices", json={"name": "T9", "table_number": 9}).json()["token"]

        def turn(**data):
            files = {"audio": ("a.wav", data.pop("audio").encode())} if "audio" in data else None
            response = client.post("/api/v1/device/turn", data={"request_id": str(uuid.uuid4()), **data},
                                   files=files, headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 200, response.text
            return response.json()
        asked = turn(audio="two masala dosa")
        assert asked["cart"]["items"] == [] and asked["assistant_message"] == "Shall I add 2 × Masala Dosa?"
        done = turn(text="yes")
        assert [(i["item_id"], i["quantity"]) for i in done["cart"]["items"]] == [("masala-dosa", 2)]
        menu_question = turn(audio="what do you have")
        assert menu_question["cart"]["items"] and "heard" not in menu_question["assistant_message"]
