"""Overlapping-speech check for spoken consent (docs/CONFIRMATION_RELIABILITY.md, "Overlapping speakers").

A consent recording is only trusted when it sounds like one person. This module estimates, frame by frame, the
probability that two or more voices are active at once, with a small multilayer perceptron (about 40k weights,
numpy only) over log-spectral features. It does not identify anyone: it never compares voices with enrolled
speakers, stores nothing, and answers one question about one recording.

It was trained on synthetic mixtures of macOS voices that appear in neither the development nor the held-out
overlap evaluation (scripts/research/overlap-train.py). It is a screening step: when it is unsure, spoken consent
is not accepted and the customer is asked to use the deliberate button confirmation instead.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np

RATE = 16000
WINDOW, HOP, N_FFT = 512, 160, 1024
LOW_BINS = slice(4, 65)  # 62-1000 Hz at 15.6 Hz: resolves the harmonics of two simultaneous pitches
MELS = 40
CONTEXT = (-6, -3, 0, 3, 6)
SMOOTH = 25  # frames (250 ms) averaged before taking the clip maximum
WEIGHTS = Path(__file__).with_name("overlap-mlp.npz")
# Frozen after development-split calibration (scripts/overlap-eval.py --calibrate, dev_c only): the lowest
# overlap score among dev recordings the verifier wrongly approved (and that the outside-speech rule below did not
# already catch) was 0.365; clean single-voice consent scored 0.04-0.49. 0.25 keeps a margin below every dev
# conflict at the price of sending most noisy consent to the button.
DEFAULT_THRESHOLD = 0.25
# Speech-level audio this long outside the approved words (from 0.3 s before the first decoded token to 0.4 s
# after the last) is someone else talking before/after the consent: a speaker change, not overlap. Dev: clean
# consent <= 0.16 s; conflicts 0.39-1.38 s.
OUTSIDE_SECONDS = 0.3
# Second spoken confirmation (spoken demonstration mode only, docs/SPOKEN_CONFIRMATION.md, Round 6). Both limits above
# were calibrated on dry synthetic speech. In a reverberant room one speaker's own echo fills in the harmonics the
# score looks for: single-speaker consent was flagged 86-100% of the time (RT60 0.3-0.6 s). A deliberate second
# "Yes, confirm" in a fresh recording is therefore accepted with an overlap score below RECHECK_OVERLAP_CEILING
# (just above the highest dev single-speaker score in any room, 0.86; dev conflicts reached 0.98), and with
# sustained speech outside the consent words within RECHECK_OUTSIDE_SECONDS.
RECHECK_OVERLAP_CEILING = 0.87
RECHECK_OUTSIDE_SECONDS = 0.3
# Sustained = runs of at least 100 ms. With a 30 dB noise floor (a fan, room hum) and a second or two of silence after
# the words, isolated 10 ms noise frames cross the speech-level line and added up past 0.3 s although nobody spoke;
# a second person's words are sustained.
SUSTAINED_FRAMES = 10


@lru_cache(maxsize=1)
def _mel():
    def hz_to_mel(f):
        return 2595 * np.log10(1 + f / 700)

    points = 700 * (10 ** (np.linspace(hz_to_mel(60), hz_to_mel(7600), MELS + 2) / 2595) - 1)
    bins = np.fft.rfftfreq(N_FFT, 1 / RATE)
    bank = np.zeros((MELS, len(bins)))
    for i in range(MELS):
        lo, mid, hi = points[i:i + 3]
        bank[i] = np.clip(np.minimum((bins - lo) / (mid - lo), (hi - bins) / (hi - mid)), 0, None)
    return bank


def frame_features(samples):
    """(frames, dims) features at a 10 ms hop. Level-invariant: each frame's spectrum is relative to its own
    peak, plus one feature for the frame's energy relative to the loud part of the recording."""
    x = np.asarray(samples, dtype=np.float64)
    if len(x) < WINDOW:
        x = np.pad(x, (0, WINDOW - len(x)))
    count = 1 + (len(x) - WINDOW) // HOP
    index = np.arange(WINDOW)[None, :] + HOP * np.arange(count)[:, None]
    power = np.abs(np.fft.rfft(x[index] * np.hanning(WINDOW), N_FFT)) ** 2 + 1e-10
    low = 10 * np.log10(power[:, LOW_BINS])
    mel = 10 * np.log10(power @ _mel().T + 1e-10)
    energy = 10 * np.log10(power.sum(1))
    low = np.clip(low - low.max(1, keepdims=True), -60, 0) / 60
    mel = np.clip(mel - mel.max(1, keepdims=True), -60, 0) / 60
    level = np.clip(energy - np.percentile(energy, 95), -60, 0)[:, None] / 60
    frame = np.concatenate([low, mel, level], axis=1)
    padded = np.pad(frame, ((max(map(abs, CONTEXT)),) * 2, (0, 0)), mode="edge")
    offset = max(map(abs, CONTEXT))
    return np.concatenate([padded[offset + c: offset + c + count] for c in CONTEXT], axis=1), energy


def active_frames(energy):
    """Frames carrying speech-level energy (not the silence or quiet noise around an utterance)."""
    return energy > max(np.percentile(energy, 95) - 30, np.percentile(energy, 10) + 6)


class OverlapDetector:
    def __init__(self, weights=WEIGHTS, threshold=DEFAULT_THRESHOLD):
        data = np.load(weights)
        self.layers = [(data[f"w{i}"], data[f"b{i}"]) for i in range(len(data.files) // 2 - 1)]
        self.mean, self.scale = data["mean"], data["scale"]
        self.threshold = threshold

    def frame_probabilities(self, samples):
        features, energy = frame_features(samples)
        h = (features - self.mean) / self.scale
        for i, (w, b) in enumerate(self.layers):
            h = h @ w + b
            if i < len(self.layers) - 1:
                h = np.maximum(h, 0)
        return 1 / (1 + np.exp(-h[:, 0])), energy

    def score(self, samples):
        """Highest 250 ms average overlap probability over the speech-active part of the recording."""
        p, energy = self.frame_probabilities(samples)
        active = active_frames(energy)
        if active.sum() < 5:
            return 0.0
        p = np.where(active, p, 0.0)
        weight = np.convolve(active.astype(float), np.ones(SMOOTH), "same")
        smooth = np.convolve(p, np.ones(SMOOTH), "same") / np.maximum(weight, 1)
        return float(smooth[weight >= SMOOTH / 2].max(initial=0.0))

    def check(self, samples, logprobs=None, threshold=None):
        """One-voice check for an approved consent recording. ``logprobs``: the approving CTC model's frame
        log-probabilities, to locate the consent words; without them only the overlap score is used."""
        value = self.score(samples)
        outside = speech_outside(samples, logprobs) if logprobs is not None else 0.0
        # Speech outside the consent words is the stronger signal (a speaker change), so it is reported first.
        reason = ("speech_outside_consent" if outside > OUTSIDE_SECONDS
                  else "overlap_score" if value >= (self.threshold if threshold is None else threshold) else None)
        sustained = speech_outside(samples, logprobs, min_run=SUSTAINED_FRAMES) if logprobs is not None else 0.0
        return {"overlap_score": round(value, 3), "outside_speech_s": round(outside, 2),
                "outside_sustained_s": round(sustained, 2), "overlap": reason is not None, "overlap_reason": reason}


def sustained(active, min_run):
    """Only runs of at least ``min_run`` consecutive active frames: drops isolated noise-floor blips."""
    if min_run <= 1:
        return active
    out = np.zeros_like(active)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], active.astype(int), [0]])))
    for start, end in zip(edges[::2], edges[1::2]):
        if end - start >= min_run:
            out[start:end] = True
    return out


def speech_outside(samples, logprobs, before=0.3, after=0.4, min_run=1):
    """Seconds of speech-level audio outside the span where the CTC model decoded any token (blank = last
    column). No decoded token at all counts as everything outside. ``min_run`` > 1 counts only sustained speech."""
    _, energy = frame_features(samples)
    active = sustained(active_frames(energy), min_run)
    tokens = np.nonzero(logprobs.argmax(1) != logprobs.shape[1] - 1)[0]
    if len(tokens) == 0:
        return float(active.sum() * HOP / RATE)
    per_frame = len(samples) / RATE / logprobs.shape[0]
    start, end = tokens[0] * per_frame - before, (tokens[-1] + 1) * per_frame + after
    times = np.arange(len(active)) * HOP / RATE
    return float((((times < start) | (times > end)) & active).sum() * HOP / RATE)


@lru_cache(maxsize=1)
def detector():
    return OverlapDetector() if WEIGHTS.is_file() else None
