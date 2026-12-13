import asyncio
from importlib.util import find_spec
from pathlib import Path

import pytest

from app.piper import _correct_pronunciation
from app.synthesis import LocalSynthesis

PIPER_FIXTURE = Path(__file__).resolve().parents[2] / "models/piper"
PIPER_RUNTIME_AVAILABLE = find_spec("sherpa_onnx") is not None and find_spec("piper_phonemize") is not None


@pytest.mark.parametrize(("raw", "corrected"), [
    ("jʊɹ tˈoʊɾəl ɪz lˈoʊ.", "jʊɹ tˈoʊtəl ɪz lˈoʊ."),
    ("jʊɹ ˈɔːɹdɚɹ ɪz ɹˈɛdi.", "jʊɹ ˈɔːɹdɚ ɪz ɹˈɛdi."),
    ("ðə tˈoʊɾəlz ɑːɹ lˈoʊ.", "ðə tˈoʊtəlz ɑːɹ lˈoʊ."),  # "totals" still matches as a prefix
    ("wʊd juː lˈaɪk tə plˈeɪs jʊɹ ˈɔːɹdɚ?", "wʊd juː lˈaɪk tə plˈeɪs jʊɹ ˈɔːɹdɚ?"),  # no following vowel word: untouched
    ("ɹˈɛdi.", "ɹˈɛdi."),  # unrelated text is untouched
    ("kwˈɔntᵻɾi ʌv", "kwˈɔntᵻti ʌv"),  # "quantity"
    ("ˈaɪɾəm ɪz", "ˈaɪtəm ɪz"),  # "item"
])
def test_en_us_pronunciation_overrides_apply_only_to_the_reported_words(raw, corrected):
    assert "".join(_correct_pronunciation(list(raw), "en-us")) == corrected


@pytest.mark.parametrize(("raw", "corrected"), [
    ("dˈəʊsɐɹ ænd", "dˈəʊsɐ ænd"),  # "dosa" before a vowel-initial word
    ("mɐzˈɑːlɐ dˈəʊsɐɹ ɪz", "mɐzˈɑːlɐ dˈəʊsɐ ɪz"),  # "masala dosa" before a vowel-initial word
    ("ˈɔːdɐɹ ɪz", "ˈɔːdɐ ɪz"),  # "order" before a vowel-initial word (non-rhotic route)
    ("pænˈiə tˈiːkɐ", "pænˈiəɹ tˈiːkɐ"),  # "paneer": RP drops the written r, restore it
    ("sˈæmbɑː ænd", "sˈæmbɑːɹ ænd"),  # "sambar": RP drops the written r, restore it
    ("dˈəʊsɐz", "dˈəʊsɐz"),  # plural "dosas" has no inserted r to begin with: untouched
])
def test_en_gb_pronunciation_overrides_apply_only_to_the_reported_words(raw, corrected):
    assert "".join(_correct_pronunciation(list(raw), "en-gb-x-rp")) == corrected


def test_pronunciation_overrides_are_locale_specific():
    # The en-us fix for "order" must not leak into en-gb-x-rp's different phonemes for it, and
    # vice versa -- each locale's table only matches its own phoneme inventory.
    assert "".join(_correct_pronunciation(list("ˈɔːdɐɹ ɪz"), "en-us")) == "ˈɔːdɐɹ ɪz"
    assert "".join(_correct_pronunciation(list("ɔːɹdɚɹ ɪz"), "en-gb-x-rp")) == "ɔːɹdɚɹ ɪz"


def test_pronunciation_overrides_default_to_unchanged_for_an_unknown_locale():
    assert "".join(_correct_pronunciation(list("tˈoʊɾəl"), "en-au")) == "tˈoʊɾəl"


REGIONAL_FALLBACK = ["ml-IN", "ta-IN", "te-IN", "gu-IN", "mr-IN", "bn-IN", "pa-IN", "od-IN"]


def test_capability_reports_nothing_when_no_engine_is_available(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis, "binary", None)
    assert synthesis.capability() == {"provider": None, "locales": [], "fallback_locales": [], "accent": None, "voice": None, "voice_model": None,
                                       "last_synthesis": {"provider": None, "latency_ms": None}}


def test_capability_reports_piper_and_espeak_together(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis, "binary", "/usr/bin/espeak-ng")
    monkeypatch.setattr(synthesis.piper, "capability", lambda: ["en-IN"])
    assert synthesis.capability() == {"provider": "piper+espeak-ng", "locales": ["en-IN", "hi-IN", "kn-IN"],
                                       "fallback_locales": REGIONAL_FALLBACK, "accent": "en-us", "voice": None, "voice_model": None,
                                       "last_synthesis": {"provider": None, "latency_ms": None}}


def test_capability_reports_espeak_alone(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis, "binary", "/usr/bin/espeak-ng")
    monkeypatch.setattr(synthesis.piper, "capability", lambda: [])
    assert synthesis.capability() == {"provider": "espeak-ng", "locales": ["en-IN", "hi-IN", "kn-IN"],
                                       "fallback_locales": REGIONAL_FALLBACK, "accent": None, "voice": None, "voice_model": None,
                                       "last_synthesis": {"provider": None, "latency_ms": None}}


def test_capability_reports_last_synthesis_latency_after_a_render(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis.piper, "model", lambda locale: "model.onnx" if locale == "en-IN" else None)
    monkeypatch.setattr(synthesis.piper, "render", lambda text, locale, model: b"PIPER-AUDIO")
    asyncio.run(synthesis.render("Your order is ready.", "en-IN"))
    report = synthesis.capability()["last_synthesis"]
    assert report["provider"] == "piper"
    assert isinstance(report["latency_ms"], int) and report["latency_ms"] >= 0


def test_render_prefers_piper_and_never_calls_espeak_when_it_succeeds(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis.piper, "model", lambda locale: "model.onnx" if locale == "en-IN" else None)
    monkeypatch.setattr(synthesis.piper, "render", lambda text, locale, model: b"PIPER-AUDIO")

    async def unreachable_espeak(text, language):
        raise AssertionError("eSpeak NG should not be invoked when Piper succeeds")

    monkeypatch.setattr(synthesis, "_espeak", unreachable_espeak)
    assert asyncio.run(synthesis.render("Your order is ready.", "en-IN")) == b"PIPER-AUDIO"


def test_render_falls_back_to_espeak_when_piper_raises(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis.piper, "model", lambda locale: "model.onnx" if locale == "en-IN" else None)

    def failing_render(text, locale, model):
        raise RuntimeError("corrupt model")

    monkeypatch.setattr(synthesis.piper, "render", failing_render)

    async def fallback_espeak(text, language):
        return b"ESPEAK-AUDIO"

    monkeypatch.setattr(synthesis, "_espeak", fallback_espeak)
    assert asyncio.run(synthesis.render("Your order is ready.", "en-IN")) == b"ESPEAK-AUDIO"
    assert synthesis.piper.disabled is True


def test_render_uses_espeak_for_locales_piper_does_not_cover(monkeypatch):
    synthesis = LocalSynthesis()
    monkeypatch.setattr(synthesis.piper, "model", lambda locale: None)

    async def fallback_espeak(text, language):
        assert language == "hi-IN"
        return b"ESPEAK-HINDI"

    monkeypatch.setattr(synthesis, "_espeak", fallback_espeak)
    assert asyncio.run(synthesis.render("आपका ऑर्डर तैयार है।", "hi-IN")) == b"ESPEAK-HINDI"


def test_render_returns_none_while_a_request_is_already_in_flight():
    synthesis = LocalSynthesis()

    async def run():
        await synthesis.worker.acquire()
        try:
            return await synthesis.render("Your order is ready.", "en-IN")
        finally:
            synthesis.worker.release()

    assert asyncio.run(run()) is None


@pytest.mark.skipif(
    not PIPER_RUNTIME_AVAILABLE or not (PIPER_FIXTURE / "model.onnx").is_file(),
    reason="sherpa-onnx, piper_phonemize and the downloaded Piper voice are only present for local verification",
)
def test_piper_voice_synthesizes_real_audio_for_english():
    synthesis = LocalSynthesis(str(PIPER_FIXTURE))
    audio = asyncio.run(synthesis.render("Welcome! What would you like to order?", "en-IN"))
    assert audio is not None
    assert audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"
    assert len(audio) > 44


def test_voice_folder_declares_its_accent_and_an_override_still_wins(tmp_path):
    from app.piper import PiperVoice
    (tmp_path / "voice.json").write_text('{"voice": "alba", "locale": "en-gb-x-rp"}', encoding="utf-8")
    alba = PiperVoice(str(tmp_path), 1)
    assert (alba.voice, alba.speech_locale) == ("alba", "en-gb-x-rp")
    assert PiperVoice(str(tmp_path), 1, "en-us").speech_locale == "en-us"
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    assert (PiperVoice(str(legacy), 1).voice, PiperVoice(str(legacy), 1).speech_locale) == ("us", "en-us")


def test_default_image_and_compose_select_alba_with_jenny_and_us_as_alternatives():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    script = (root / "scripts/fetch-piper-model.sh").read_text()
    assert 'dineflow_voice="${2:-alba}"' in script and "jenny)" in script and "us)" in script
    assert "ARG PIPER_VOICE=alba" in (root / "Dockerfile").read_text()
    assert "PIPER_VOICE: ${PIPER_VOICE:-alba}" in (root / "docker-compose.yml").read_text()
