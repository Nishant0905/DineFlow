import pytest

from app.speech import SpeechProblem, analyze_transcript


def recognition(text, *probabilities, no_speech=.01):
    return {"segments": [{"text": text, "no_speech_prob": no_speech,
                          "words": [{"word": token, "probability": p}
                                    for token, p in zip(text.split(), probabilities)]}]}


def test_local_confidence_gates_confirmation_separately():
    medium = analyze_transcript(recognition("Yes confirm", .91, .57), "en-IN")
    assert not medium["needs_review"] and not medium["confirmation_confident"]
    strong = analyze_transcript(recognition("Yes confirm", .91, .98), "en-IN")
    assert strong["confirmation_confident"]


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


@pytest.mark.parametrize(("text", "probabilities", "expected"), [
    ("हाँ कन्फर्म", (.95, .98), True),
    ("हाँ कन्फर्म", (.96, .42), False),
    ("हाँ लेकिन अभी नहीं", (.98, .97, .96, .98), False),
    ("नहीं", (.98,), False),
])
def test_regional_consent_requires_exact_whisper_corroboration(text, probabilities, expected):
    from app.speech import matching_consent

    corroboration = analyze_transcript(recognition(text, *probabilities), "hi-IN")
    assert matching_consent({"transcript": "हाँ, कन्फर्म।"}, corroboration) == expected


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
        monkeypatch.setattr(router.indic, "recognize", lambda *_: text)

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
