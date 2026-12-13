import pytest

from app.speech import SpeechProblem, analyze_transcript


def recognition(text, *probabilities, no_speech=.01):
    return {"segments": [{"text": text, "no_speech_prob": no_speech,
                          "words": [{"word": token, "probability": p}
                                    for token, p in zip(text.split(), probabilities)]}]}


def test_whisper_word_confidence_only_decides_review_never_consent():
    medium = analyze_transcript(recognition("Yes confirm", .91, .57), "en-IN")
    assert not medium["needs_review"] and not medium["confirmation_confident"]
    strong = analyze_transcript(recognition("Yes confirm", .91, .98), "en-IN")
    # Consent comes only from the dedicated verifier (app.consent_verifier), never from transcription confidence.
    assert not strong["confirmation_confident"]
    assert strong["word_probability"] == {"mean": .945, "min": .91}


def test_unexpected_script_is_reviewed_but_kanglish_is_allowed():
    wrong = analyze_transcript(recognition("مسالے کافی", .94, .98), "kn-IN")
    assert wrong["needs_review"] and not wrong["confirmation_confident"]
    mixed = analyze_transcript(recognition("ಎರಡು Masala Dosa ಕೊಡಿ", .92, .95, .94, .92), "kn-IN")
    assert not mixed["needs_review"]


def test_dropped_speech_segment_blocks_confirmation():
    clear = recognition("Yes confirm", .91, .98)
    clear["segments"] += recognition("unsure", .9, no_speech=.7)["segments"]
    response = analyze_transcript(clear, "en-IN")
    assert not response["confirmation_confident"]


def test_speech_requires_a_nonempty_real_segment():
    with pytest.raises(SpeechProblem, match="No clear speech"):
        analyze_transcript(recognition("[music]", .96), "en-IN")


def test_local_indic_transcript_never_authorizes_final_consent():
    from time import monotonic

    from app.speech import analyze_indic

    result = analyze_indic("ಹೌದು, ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "kn-IN", monotonic())
    assert result["provider"] == "indic-conformer"
    assert not result["needs_review"]
    assert not result["confirmation_confident"]
    assert analyze_indic("لغة غير متوقعة", "kn-IN", monotonic())["needs_review"]


@pytest.mark.parametrize(("locale", "expected"), [("hi-IN", "फ़ॉर्मैट"), ("kn-IN", "ಸ್ವರೂಪ")])
def test_bad_audio_uses_the_sessions_locale(client, locale, expected):
    sid = client.post("/api/v1/sessions", json={"language": locale}).json()["session_id"]
    response = client.post("/api/v1/speech/transcribe", data={"session_id": sid},
                           files={"audio": ("fixture.wav", b"not audio", "audio/wav")})
    assert response.status_code == 415
    assert expected in response.json()["detail"]


def test_browser_confidence_is_not_final_consent(client, send, sid):
    send("One coffee", "hi-IN")
    send("ऑर्डर कन्फर्म करो", "hi-IN")
    response = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "हाँ, कन्फर्म", "source": "browser",
        "language": "hi-IN", "confirmation_confident": True,
    })
    assert response.status_code == 422 and "पुष्टि" in response.json()["detail"]
    assert not client.get("/api/v1/orders").json()


def test_spoken_rupee_amounts_are_localized():
    from app.language import speech_text

    assert speech_text("कुल ₹1,290.50 है।", "hi-IN") == "कुल 1290 रुपये 50 पैसे है।"
    assert speech_text("ಒಟ್ಟು ₹290.", "kn-IN") == "ಒಟ್ಟು 290 ರೂಪಾಯಿ."


def test_kannada_recovery_uses_acoustic_alternatives():
    from app.speech import kannada_candidate

    assert kannada_candidate({"language": "telugu"})
    assert kannada_candidate({"language": "bengali", "language_probabilities": {"kn": .07, "en": .03, "hi": .02}})
    assert not kannada_candidate({"language": "bengali", "language_probabilities": {"kn": .01, "hi": .2}})
    assert not kannada_candidate({"language": "japanese"})


@pytest.mark.parametrize(("text", "needs_review"), [
    ("ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?", False),
    ("ಎಷ್ಟು ಆಯಿತು", False),
    ("ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು ಒಂದು ಕಾಫಿ ಕೊಡಿ", True),
    ("ಒಂದು ಕಾಫಿ ಕೊಡಿ", True),
    ("ಹೌದು ದೃಢೀಕರಿಸಿ", True),
])
def test_uncertain_acoustics_allow_only_exact_read_only_recovery(monkeypatch, text, needs_review):
    import asyncio
    import io
    import wave

    from app.config import Settings
    from app.speech import LocalWhisper

    recording = io.BytesIO()
    with wave.open(recording, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        out.writeframes(b"\x01\x00" * 16000)
    audio = recording.getvalue()

    async def run():
        router = LocalWhisper(Settings())
        monkeypatch.setattr(router, "capability", lambda: {"available": True})
        monkeypatch.setattr(router.indic, "capability", lambda: ["kn-IN"])
        monkeypatch.setattr(router.indic, "model", lambda locale: "model" if locale == "kn-IN" else None)
        monkeypatch.setattr(router.indic, "decode", lambda *_: (text, None))

        async def convert(contents, folder):
            return audio

        async def whisper(normalized, language, *, detect_only):
            assert detect_only
            return {"language": "telugu"}

        monkeypatch.setattr(router, "_convert", convert)
        monkeypatch.setattr(router, "_whisper", whisper)
        try:
            return await router.transcribe(audio, "auto", review_pending=True)
        finally:
            await router.close()

    result = asyncio.run(run())
    assert result["language"] == "kn-IN"
    assert result["needs_review"] == needs_review
    assert not result["confirmation_confident"]


def recovered_kannada(monkeypatch, text, detection, *, prior_language=None):
    import asyncio
    import io
    import wave

    from app.config import Settings
    from app.speech import LocalWhisper

    recording = io.BytesIO()
    with wave.open(recording, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        out.writeframes(b"\x01\x00" * 16000)
    audio = recording.getvalue()

    async def run():
        router = LocalWhisper(Settings())
        monkeypatch.setattr(router, "capability", lambda: {"available": True})
        monkeypatch.setattr(router.indic, "capability", lambda: ["kn-IN"])
        monkeypatch.setattr(router.indic, "model", lambda locale: "model" if locale == "kn-IN" else None)
        monkeypatch.setattr(router.indic, "decode", lambda *_: (text, None))

        async def convert(contents, folder):
            return audio

        async def whisper(normalized, language, *, detect_only, probabilities=False):
            return detection

        monkeypatch.setattr(router, "_convert", convert)
        monkeypatch.setattr(router, "_whisper", whisper)
        try:
            return await router.transcribe(audio, "auto", review_pending=True, prior_language=prior_language)
        finally:
            await router.close()

    return asyncio.run(run())


@pytest.mark.parametrize(("text", "detection"), [
    ("ಸಸ್ಯಾಹಾರಿ ಆಯ್ಕೆಗಳನ್ನು ತೋರಿಸಿ", {"language": "telugu"}),  # "show vegetarian options" -- a real failing eval case
    ("ಪನೀರ್ ಟಿಕ್ಕಾ ಬೆಲೆ ಎಷ್ಟು", {"language": "telugu"}),  # names a dish but asks its price, not an order
    ("ದಯವಿಟ್ಟು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", {"language": "telugu"}),  # "please confirm order" -- reviews the cart, does not place it
])
def test_recovered_kannada_grounded_read_only_queries_are_trusted(monkeypatch, text, detection):
    result = recovered_kannada(monkeypatch, text, detection)
    assert result["needs_review"] is False
    assert not result["confirmation_confident"]


def test_recovered_kannada_bare_dish_mention_stays_conservative(monkeypatch):
    # "paneer tikka" alone, no verb and no question word, is ambiguous -- a bare dish name is a
    # real ADD_ITEM once routed (see understanding.py), so this must not be auto-trusted just
    # because it's grounded in real menu vocabulary.
    result = recovered_kannada(monkeypatch, "ಪನೀರ್ ಟಿಕ್ಕಾ", {"language": "telugu"})
    assert result["needs_review"] is True


def test_recovered_kannada_mutation_needs_corroboration_beyond_grounding(monkeypatch):
    weak_detection = {"language": "bengali", "language_probabilities": {"kn": .4, "hi": .3, "en": .2}}
    result = recovered_kannada(monkeypatch, "ಒಂದು ಕಾಫಿ ಕೊಡಿ", weak_detection)
    assert result["needs_review"] is True

    strong_detection = {"language": "bengali", "language_probabilities": {"kn": .9, "hi": .3, "en": .2}}
    result = recovered_kannada(monkeypatch, "ಒಂದು ಕಾಫಿ ಕೊಡಿ", strong_detection)
    assert result["needs_review"] is False
    assert not result["confirmation_confident"]

    result = recovered_kannada(monkeypatch, "ಒಂದು ಕಾಫಿ ಕೊಡಿ", weak_detection, prior_language="kn-IN")
    assert result["needs_review"] is False
    assert not result["confirmation_confident"]

    result = recovered_kannada(monkeypatch, "ಒಂದು ಕಾಫಿ ಕೊಡಿ", weak_detection, prior_language="en-IN")
    assert result["needs_review"] is True


def test_recovered_kannada_confirmation_is_never_trusted_regardless_of_corroboration(monkeypatch):
    strong_detection = {"language": "bengali", "language_probabilities": {"kn": .95, "hi": .02, "en": .01}}
    result = recovered_kannada(monkeypatch, "ಹೌದು ದೃಢೀಕರಿಸಿ", strong_detection, prior_language="kn-IN")
    assert result["needs_review"] is True
    assert not result["confirmation_confident"]


def test_kannada_margin_requires_kannada_to_be_the_outright_top_language(monkeypatch):
    from app.speech import kannada_margin

    assert kannada_margin({"language_probabilities": {"kn": .5, "hi": .4, "en": .1}}) == pytest.approx(.1)
    assert kannada_margin({"language_probabilities": {"kn": .3, "hi": .5, "en": .2}}) == 0.0
    assert kannada_margin({}) == 0.0


def test_watchdog_restarts_whisper_after_it_dies_on_its_own(monkeypatch):
    import asyncio as aio

    from app.config import Settings
    from app.speech import LocalWhisper

    class FakeProcess:
        def __init__(self):
            self.returncode = None

    async def run():
        router = LocalWhisper(Settings())
        restarted = aio.Event()

        async def start():
            restarted.set()

        monkeypatch.setattr(router, "start", start)
        router.process = FakeProcess()
        router.ready = True
        router.startup = None

        # Still running: no restart.
        assert not await router._check_process()
        assert not restarted.is_set()

        # Died on its own: restart, and mark not-ready so a slow relaunch isn't reported ready.
        router.process.returncode = -9
        assert await router._check_process()
        assert restarted.is_set()
        assert not router.ready

    aio.run(run())


def test_watchdog_does_not_restart_a_deliberate_stop_or_failed_startup(monkeypatch):
    import asyncio as aio

    from app.config import Settings
    from app.speech import LocalWhisper

    class FakeProcess:
        def __init__(self, returncode):
            self.returncode = returncode

    async def run():
        router = LocalWhisper(Settings())
        calls = []
        monkeypatch.setattr(router, "start", lambda: calls.append(1))

        # A deliberate stop already set ready False before returncode flips.
        router.process, router.ready, router.startup = FakeProcess(0), False, None
        assert not await router._check_process()

        # A startup attempt still in flight should not be treated as an unexpected death.
        pending = aio.get_event_loop().create_future()
        router.process, router.ready, router.startup = FakeProcess(1), True, pending
        assert not await router._check_process()
        pending.cancel()

        assert calls == []

    aio.run(run())
