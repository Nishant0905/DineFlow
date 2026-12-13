"""One-voice check on approved spoken consent (backend/app/overlap.py). Accuracy is measured on audio by
scripts/overlap-eval.py (docs/CONFIRMATION_RELIABILITY.md); these tests pin the wiring and the fail-closed rules."""
import io
import time
import wave

import numpy as np
import pytest

from app import overlap
from app.consent_verifier import AcousticVerifier, ConsentModels
from test_consent_verifier import CharCtc

RATE = 16000


def wav(samples):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()


def burst(seconds, at, total, rng):
    out = np.zeros(int(total * RATE))
    n = int(seconds * RATE)
    out[int(at * RATE):int(at * RATE) + n] = rng.standard_normal(n) * 0.2
    return out


def test_the_shipped_detector_loads_and_is_fast():
    detector = overlap.detector()
    assert detector is not None and overlap.WEIGHTS.stat().st_size < 400_000
    rng = np.random.default_rng(1)
    clip = burst(1.5, 0.3, 2.5, rng)
    started = time.perf_counter()
    value = detector.score(clip)
    assert 0.0 <= value <= 1.0 and (time.perf_counter() - started) < 0.5
    assert detector.score(np.zeros(RATE)) == 0.0  # No speech-level audio, nothing to judge.


def test_speech_outside_the_consent_words_is_measured():
    rng = np.random.default_rng(2)
    samples = burst(0.8, 0.5, 3.0, rng) + 0.0005 * rng.standard_normal(3 * RATE)
    frames = 75  # 40 ms CTC frames over 3 s
    lp = np.full((frames, 5), np.log(0.01))
    lp[:, 4] = np.log(0.96)  # blank
    lp[14:31, 0], lp[14:31, 4] = np.log(0.96), np.log(0.01)  # tokens from 0.56 s to 1.24 s
    assert overlap.speech_outside(samples, lp) < 0.05
    second = samples + burst(0.5, 2.2, 3.0, rng)  # someone else, after the consent
    assert overlap.speech_outside(second, lp) == pytest.approx(0.5, abs=0.06)
    no_tokens = np.full((frames, 5), np.log(0.01))
    no_tokens[:, 4] = 0.0
    assert overlap.speech_outside(samples, no_tokens) > 0.7  # Nothing decoded: all speech is unexplained.


@pytest.fixture
def models():
    model = CharCtc()
    consent = ConsentModels(indic=None, english_dir="", threads=1, scope="session")
    consent.verifiers["en-IN"] = AcousticVerifier(model, "en-IN")
    consent.missing.update({"hi-IN", "kn-IN"})
    lp = model.emit("yes confirm my order")
    samples = burst(len(lp) * 0.04 - 0.1, 0.0, len(lp) * 0.04, np.random.default_rng(3))
    return consent, lp, samples


def test_approval_needs_the_one_voice_check(models, monkeypatch):
    consent, lp, samples = models
    clear = {"overlap_score": 0.05, "outside_speech_s": 0.0, "overlap": False}
    monkeypatch.setattr(overlap, "detector", lambda: type("D", (), {"check": lambda self, s, l=None: clear})())
    assert consent.check(wav(samples), "en-IN", "Yes, confirm my order", {"en-IN": lp})["decision"] == "approve"
    two = {**clear, "overlap_score": 0.9, "overlap": True}
    monkeypatch.setattr(overlap, "detector", lambda: type("D", (), {"check": lambda self, s, l=None: two})())
    verdict = consent.check(wav(samples), "en-IN", "Yes, confirm my order", {"en-IN": lp})
    assert verdict["decision"] == "overlap" and verdict["approved_by"] == [] and verdict["phrase"] is None


def test_a_missing_detector_fails_closed(models, monkeypatch):
    consent, lp, samples = models
    monkeypatch.setattr(overlap, "detector", lambda: None)
    assert consent.check(wav(samples), "en-IN", "Yes, confirm my order", {"en-IN": lp})["decision"] == "overlap"


def test_the_check_only_runs_on_approvals(models, monkeypatch):
    consent, _, samples = models
    calls = []
    monkeypatch.setattr(overlap, "detector", lambda: calls.append(1))
    refusal = CharCtc().emit("no wait")
    assert consent.check(wav(samples), "en-IN", "No, wait", {"en-IN": refusal})["decision"] != "approve"
    assert calls == []  # Refusals are never second-guessed into anything else.


def test_the_check_names_its_reason():
    """The reason reaches diagnostics and decides whether a second spoken confirmation may follow
    (docs/SPOKEN_CONFIRMATION.md): only an overlap score, never a speaker change, can be retried by voice."""
    detector = overlap.detector()
    rng = np.random.default_rng(3)
    clip = burst(1.0, 0.5, 2.5, rng)
    frames = int(2.5 / 0.04)
    lp = np.full((frames, 3), -9.0)
    lp[:, 2] = 0.0  # Blank everywhere...
    lp[int(0.5 / 0.04):int(1.5 / 0.04), 0] = 1.0  # ...except a decoded token over the speech.
    assert detector.check(clip, lp, threshold=1.01)["overlap_reason"] is None
    assert detector.check(clip, lp, threshold=0.0)["overlap_reason"] == "overlap_score"
    spoken_after = clip + burst(1.0, 1.5, 2.5, rng)  # Speech well after the decoded words: a speaker change.
    verdict = detector.check(spoken_after, lp, threshold=0.0)
    assert verdict["overlap"] and verdict["overlap_reason"] == "speech_outside_consent"
    assert verdict["outside_sustained_s"] > 0.3  # A second person's words are sustained speech.


def test_isolated_noise_blips_are_not_sustained_speech():
    active = np.zeros(300, dtype=bool)
    active[50:150] = True  # One second of speech.
    active[200:260:6] = True  # Ten isolated 10 ms frames (a noise floor crossing the speech-level line).
    kept = overlap.sustained(active, overlap.SUSTAINED_FRAMES)
    assert kept[50:150].all() and not kept[150:].any()
