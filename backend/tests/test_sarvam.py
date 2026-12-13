"""Optional Sarvam providers, against a mocked HTTP transport (no network, no real key). docs/SARVAM.md."""
import asyncio
import base64
import io
import json
import logging
import wave
from dataclasses import replace

import httpx
import pytest

from app.config import Settings
from app.database import initialize
from app.sarvam import Budget, CloudAssistedSpeech, CloudAssistedSynthesis, speech_factory
from app.speech import LocalWhisper, SpeechProblem

KEY = "sk_test_NOT_A_REAL_KEY_123"
def _wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(16000)
        out.writeframes(b"\1\0" * 16000)  # 1 s of 16 kHz PCM
    return buffer.getvalue()


WAV = _wav()


class FakeLocal:
    def __init__(self, settings, outcome="ok"):
        self.outcome, self.calls = outcome, []

    async def start(self): ...
    async def close(self): ...

    def capability(self):
        return {"provider": "local", "available": True, "message": "ok"}

    async def _convert(self, audio, folder):
        return WAV

    @staticmethod
    def _format(audio):
        return "wav"

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        self.calls.append(review_pending)
        if self.outcome != "ok":
            raise SpeechProblem(422, self.outcome, "local problem")
        return {"transcript": "one idli", "language": "en-IN", "provider": "local", "needs_review": False,
                "confirmation_confident": review_pending}


class Server:
    """Scripted Sarvam responses; records every request it receives."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def __call__(self, request):
        self.requests.append(request)
        status, body = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if status == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(status, json=body)


OK = (200, {"transcript": "ಎರಡು ಮಸಾಲೆ ದೋಸೆ", "language_code": "kn-IN", "language_probability": 0.97})


@pytest.fixture
def settings(tmp_path):
    initialize(tmp_path / "s.db")
    return replace(Settings(), database=tmp_path / "s.db", provider="hybrid", sarvam_key=KEY, sarvam_budget_rupees=5)


def build(settings, server, outcome="ok"):
    speech = CloudAssistedSpeech(settings, local_factory=lambda s: FakeLocal(s, outcome),
                                 transport=httpx.MockTransport(server))
    speech.keyterms = lambda: ["Masala Dosa", "ಮಸಾಲೆ ದೋಸೆ", "Masala Dosa"]
    return speech


def run(coro):
    return asyncio.run(coro)


def test_local_is_the_default_and_cloud_needs_explicit_configuration():
    assert isinstance(speech_factory(replace(Settings(), provider="local", sarvam_key=KEY)), LocalWhisper)
    assert isinstance(speech_factory(replace(Settings(), provider="hybrid")), CloudAssistedSpeech)


def test_hybrid_sends_nothing_when_local_speech_succeeds(settings):
    server = Server(OK)
    result = run(build(settings, server).transcribe(b"audio", "auto"))
    assert result["provider"] == "local" and server.requests == []


def test_hybrid_asks_sarvam_only_when_local_cannot_and_never_grants_consent(settings):
    server = Server(OK)
    speech = build(settings, server, "uncertain_language")
    result = run(speech.transcribe(b"audio", "auto"))
    assert result["provider"] == "sarvam" and result["language"] == "kn-IN"
    assert result["confirmation_confident"] is False and result["diagnostics"]["local_problem"] == "uncertain_language"
    request = server.requests[0]
    assert request.url.path == "/speech-to-text" and request.headers["api-subscription-key"] == KEY
    body = request.content.decode("utf-8", "replace")
    assert 'name="language_code"\r\n\r\nunknown' in body and 'name="model"\r\n\r\nsaaras:v4' in body
    assert '["Masala Dosa", "ಮಸಾಲೆ ದೋಸೆ"]' in body  # Menu keyterms, de-duplicated, one JSON field.


def test_hybrid_does_not_upload_when_local_heard_no_speech(settings):
    server = Server(OK)
    with pytest.raises(SpeechProblem) as problem:
        run(build(settings, server, "no_speech").transcribe(b"audio", "auto"))
    assert problem.value.code == "no_speech" and server.requests == []


def test_a_pending_review_is_always_transcribed_locally(settings):
    server = Server(OK)
    speech = build(replace(settings, provider="sarvam"), server)
    result = run(speech.transcribe(b"audio", "en-IN", review_pending=True))
    assert result["provider"] == "local" and speech.local.calls == [True] and server.requests == []


def test_sarvam_mode_falls_back_to_local_and_blocks_a_rejected_key(settings):
    server = Server((403, {"error": {"code": "invalid_api_key_error"}}))
    speech = build(replace(settings, provider="sarvam"), server)
    first = run(speech.transcribe(b"audio", "auto"))
    assert first["provider"] == "local" and first["diagnostics"]["cloud_fallback"] == "invalid_key"
    run(speech.transcribe(b"audio", "auto"))
    assert len(server.requests) == 1  # Not retried with a key known to be rejected.
    assert speech.capability()["cloud"]["blocked"] == "invalid_key"


@pytest.mark.parametrize("responses, reason, calls", [
    ([(402, {"error": {"code": "insufficient_quota_error"}})], "insufficient_credit", 1),
    ([(503, {}), (503, {})], "http_503", 2),
    ([(429, {}), (429, {})], "rate_limited", 2),
    ([("timeout", None)], "timeout", 1),
])
def test_provider_errors_fall_back_to_local(settings, responses, reason, calls):
    server = Server(*responses)
    result = run(build(replace(settings, provider="sarvam"), server).transcribe(b"audio", "auto"))
    assert result["provider"] == "local" and result["diagnostics"]["cloud_fallback"] == reason
    assert len(server.requests) == calls


def test_a_transient_error_is_retried_once(settings):
    server = Server((503, {}), OK)
    result = run(build(replace(settings, provider="sarvam"), server).transcribe(b"audio", "auto"))
    assert result["provider"] == "sarvam" and len(server.requests) == 2


def test_rejected_keyterms_are_dropped_not_fatal(settings):
    server = Server((400, {"error": {"message": "bad keyterms"}}), OK)
    speech = build(replace(settings, provider="sarvam"), server)
    assert run(speech.transcribe(b"audio", "auto"))["provider"] == "sarvam"
    assert "keyterms" not in server.requests[1].content.decode("utf-8", "replace")


def test_budget_stops_cloud_use_and_survives_restarts(settings):
    assert not Budget(settings.database, 0).allows(1)
    budget = Budget(settings.database, 1)  # ₹1 = 100,000 millipaise; one second costs ~817.
    server = Server(OK)
    speech = build(replace(settings, provider="sarvam", sarvam_budget_rupees=1), server)
    for _ in range(3):
        run(speech.transcribe(b"audio", "auto"))
    summary = Budget(settings.database, 1).summary()
    assert summary["services"]["stt"]["requests"] == 3 and 0 < summary["estimated_rupees"] < 1
    budget.record("stt", 0, 100_000)  # Pretend the month's allowance is gone.
    result = run(speech.transcribe(b"audio", "auto"))
    assert result["provider"] == "local" and result["diagnostics"]["cloud_fallback"] == "budget_reached"
    assert len(server.requests) == 3


def test_without_a_key_nothing_is_sent(settings):
    server = Server(OK)
    result = run(build(replace(settings, provider="sarvam", sarvam_key=""), server).transcribe(b"audio", "auto"))
    assert result["diagnostics"]["cloud_fallback"] == "not_configured" and server.requests == []


def test_the_key_never_appears_in_capability_diagnostics_or_logs(settings, caplog):
    caplog.set_level(logging.DEBUG)
    server = Server((403, {}))
    speech = build(replace(settings, provider="sarvam"), server)
    result = run(speech.transcribe(b"audio", "auto"))
    exposed = json.dumps([speech.capability(), result]) + caplog.text + repr(settings)
    assert KEY not in exposed


class FakeVoice:
    def __init__(self):
        self.calls = []

    def capability(self):
        return {"provider": "piper"}

    async def render(self, text, language):
        self.calls.append(language)
        return b"RIFF-local"

    async def speak(self, text, language, fallback_reason=None):
        return await self.render(text, language), {"language": language, "provider": "piper",
                                                   "fallback_reason": fallback_reason}

    def identity(self, language):
        return {"provider": "piper"}


def test_bulbul_voices_every_language_including_english_with_local_fallback(settings):
    """Final voice round: English uses the same Bulbul v3 "shubh" voice as the regional languages, sent as en-IN --
    the male voice the owner heard when an English reply was spoken in a Malayalam or Gujarati session."""
    cloud_wav = b"RIFF" + b"\0" * 60
    server = Server((200, {"request_id": "r", "audios": [base64.b64encode(cloud_wav).decode()]}))
    local = FakeVoice()
    voice = CloudAssistedSynthesis(local, settings, transport=httpx.MockTransport(server))
    assert run(voice.render("नमस्ते", "hi-IN")) == cloud_wav
    assert json.loads(server.requests[0].content) == {"text": "नमस्ते", "language_code": "hi-IN", "model": "bulbul:v3",
                                                        "speaker": "shubh"}
    assert run(voice.render("Hello", "en-IN")) == cloud_wav
    assert json.loads(server.requests[1].content) == {"text": "Hello", "language_code": "en-IN", "model": "bulbul:v3",
                                                        "speaker": "shubh"}
    assert voice.identity("en-IN") == {"provider": "sarvam", "model": "bulbul:v3", "voice": "shubh"}
    assert voice.capability()["cloud"]["english_voice"] == "bulbul" and "en-IN" in voice.capability()["cloud"]["locales"]
    server.responses = [(500, {})]
    assert run(voice.render("Hello", "en-IN")) == b"RIFF-local"  # Keyless local voice whenever Bulbul fails.
    assert run(voice.render("ನಮಸ್ಕಾರ", "kn-IN")) == b"RIFF-local" and local.calls == ["en-IN", "kn-IN"]
    assert KEY not in json.dumps(voice.capability())


def test_alba_remains_an_optional_english_voice(settings):
    server = Server((200, {"request_id": "r", "audios": [base64.b64encode(b"RIFF" + b"\0" * 60).decode()]}))
    local = FakeVoice()
    voice = CloudAssistedSynthesis(local, replace(settings, sarvam_english_voice="alba"),
                                   transport=httpx.MockTransport(server))
    assert run(voice.render("Hello", "en-IN")) == b"RIFF-local" and server.requests == []
    assert voice.identity("en-IN") == {"provider": "piper"} and "en-IN" not in voice.capability()["cloud"]["locales"]
    assert run(voice.render("നമസ്കാരം", "ml-IN")) != b"RIFF-local"  # Regional languages stay on Bulbul.


def test_changing_the_english_voice_never_serves_audio_cached_for_the_old_one(settings):
    from app.synthesis import CachedSynthesis
    server = Server((200, {"request_id": "r", "audios": [base64.b64encode(b"RIFF" + b"\0" * 60).decode()]}))
    alba = CachedSynthesis(CloudAssistedSynthesis(FakeVoice(), replace(settings, sarvam_english_voice="alba"),
                                                  transport=httpx.MockTransport(server)))
    bulbul = CloudAssistedSynthesis(FakeVoice(), settings, transport=httpx.MockTransport(server))
    run(alba.speak("Your order is ready.", "en-IN"))
    old_key = next(iter(alba.entries))
    alba.inner = bulbul  # Same process, same cache, new voice configuration.
    audio, info = run(alba.speak("Your order is ready.", "en-IN"))
    assert info["cache"] == "miss" and info["voice"] == "shubh" and len(server.requests) == 1
    assert len(alba.entries) == 2 and old_key in alba.entries and audio.startswith(b"RIFF")