#!/usr/bin/env python3
"""Train the overlapping-speech detector shipped as backend/app/overlap-mlp.npz (macOS; needs scikit-learn).

Training audio is synthetic speech from macOS voices that appear in NEITHER the development nor the held-out
overlap corpus (scripts/overlap-corpus.py) nor the consent corpora: Indic, European and novelty voices reading
English sentences and short replies, speed-perturbed. Examples:

- one voice (optionally in a restaurant bed of other training voices at 6-25 dB SNR): label 0 everywhere;
- two voices one after the other with a short pause: label 0 (a speaker change is not overlap);
- two voices overlapping, the second at -15..+6 dB, any onset: label 1 on frames where both are speaking.

Frame activity comes from each source track before mixing. A few training voices are kept out as a validation
set for the frame-level numbers printed at the end. Nothing is downloaded.

usage: python3 overlap-train.py --work DIR [--examples 2400]
"""
import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.overlap import HOP, WINDOW, frame_features  # noqa: E402

RATE = 16000
VOICES = ["Piya", "Vani", "Geeta", "Kathy", "Junior", "Grandma (English (US))", "Grandpa (English (UK))",
          "Rocko (English (US))", "Anna", "Alice", "Amélie", "Milena", "Joana", "Damayanti", "Kanya", "Carmit",
          "Melina", "Sara", "Nora", "Xander", "Zosia", "Yelda", "Linh", "Ioana", "Tünde", "Montse", "Daria",
          "Laura", "Alva", "Shelley (English (UK))", "Sandy (English (US))"]
VALIDATION = {"Kathy", "Milena", "Vani", "Xander"}
TEXTS = ["Could we get some more water for the table please?", "I think the paneer dish is a little too spicy.",
         "Two masala dosas and a filter coffee.", "No.", "Yes.", "Okay, sounds good.", "Wait a second.",
         "Let me check the menu again.", "Is the restaurant open on Sunday evenings?",
         "My brother will join us in ten minutes.", "Not that one, the other one.", "Sure, go ahead.",
         "How long will the food take?", "I'd like it without onions.", "That's fine, thank you.",
         "Hold on, I'm still deciding.", "The weather is lovely today.", "Can you bring the bill?"]


def say(text, voice, rate, folder):
    aiff, wav = Path(folder) / "t.aiff", Path(folder) / "t.wav"
    try:  # Some voices occasionally hang; skip the utterance rather than the run.
        result = subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), text], capture_output=True,
                                timeout=20)
    except subprocess.TimeoutExpired:
        return None
    if result.returncode:
        return None
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)], check=True)
    import wave
    with wave.open(str(wav)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768


def perturb(x, factor):
    return np.interp(np.arange(0, len(x) - 1, factor), np.arange(len(x)), x)


def frame_energy(x, count):
    x = np.pad(x, (0, max(0, WINDOW + HOP * (count - 1) - len(x))))
    index = np.arange(WINDOW)[None, :] + HOP * np.arange(count)[:, None]
    return 10 * np.log10((x[index] ** 2).mean(1) + 1e-12)


def activity(track, count):
    e = frame_energy(track, count)
    return e > np.percentile(e, 98) - 25


def rms(x):
    e = x[np.abs(x) > np.abs(x).max() * 0.05]
    return float(np.sqrt((e ** 2).mean())) if len(e) else 1e-6


def build(utterances, rng, n, room):
    feats, labels = [], []
    for _ in range(n):
        kind = rng.choice(["single", "overlap", "sequence"], p=[0.38, 0.47, 0.15])
        a = utterances[rng.integers(len(utterances))]
        voice_a = a[0]
        a = perturb(a[1], rng.uniform(0.9, 1.1))
        b_tracks = [None]
        lead = int(rng.uniform(0.1, 0.4) * RATE)
        if kind == "single":
            total = lead + len(a) + int(0.3 * RATE)
            ta, tb = np.zeros(total), np.zeros(total)
            ta[lead:lead + len(a)] = a
        else:
            while True:
                b = utterances[rng.integers(len(utterances))]
                if b[0] != voice_a:
                    break
            b = perturb(b[1], rng.uniform(0.9, 1.1)) * rms(a) / rms(b[1]) * 10 ** (rng.uniform(-15, 6) / 20)
            if kind == "overlap":
                onset = int(rng.uniform(-0.5 * len(b) / RATE, len(a) / RATE - 0.1) * RATE)
            else:
                onset = len(a) + int(rng.uniform(0.1, 0.5) * RATE)
            start_a, start_b = lead + max(0, -onset), lead + max(0, onset)
            total = max(start_a + len(a), start_b + len(b)) + int(0.3 * RATE)
            ta, tb = np.zeros(total), np.zeros(total)
            ta[start_a:start_a + len(a)] = a
            tb[start_b:start_b + len(b)] = b
        mix = ta + tb
        if rng.random() < 0.5:
            snr = rng.uniform(6, 25)
            start = rng.integers(0, len(room) - len(mix))
            noise = room[start:start + len(mix)]
            mix = mix + noise * rms(ta) / (rms(noise) * 10 ** (snr / 20))
        mix = mix / np.abs(mix).max() * rng.uniform(0.2, 0.9)
        f, _ = frame_features(mix)
        count = len(f)
        both = activity(ta, count) & (activity(tb, count) if tb.any() else np.zeros(count, bool))
        if kind == "sequence":
            both[:] = False
        keep = np.arange(rng.integers(3), count, 3)
        feats.append(f[keep].astype(np.float32))
        labels.append(both[keep])
    return np.concatenate(feats), np.concatenate(labels)


def main():
    from sklearn.metrics import roc_auc_score
    from sklearn.neural_network import MLPClassifier
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--examples", type=int, default=2400)
    parser.add_argument("--out", type=Path, default=ROOT / "backend/app/overlap-mlp.npz")
    options = parser.parse_args()
    options.work.mkdir(parents=True, exist_ok=True)
    cache = options.work / "utterances.npz"
    rng = np.random.default_rng(7)
    if cache.exists():
        data = np.load(cache, allow_pickle=True)
        utterances = list(data["utterances"])
    else:
        utterances = []
        with tempfile.TemporaryDirectory() as tmp:
            for voice in VOICES:
                for text in TEXTS:
                    x = say(text, voice, int(rng.uniform(150, 200)), tmp)
                    if x is not None and len(x) > RATE // 4:
                        utterances.append((voice, x))
        np.savez(cache, utterances=np.array(utterances, dtype=object))
    print(len(utterances), "utterances from", len({v for v, _ in utterances}), "voices")
    train = [u for u in utterances if u[0] not in VALIDATION]
    valid = [u for u in utterances if u[0] in VALIDATION]

    def room_from(pool):
        tracks = [pool[i][1] for i in rng.integers(len(pool), size=8)]
        bed = np.zeros(max(len(t) for t in tracks) * 4)
        for t in tracks:
            for k in range(4):
                at = rng.integers(0, len(bed) - len(t))
                bed[at:at + len(t)] += t
        return bed / np.abs(bed).max()

    started = time.time()
    x_train, y_train = build(train, rng, options.examples, room_from(train))
    x_valid, y_valid = build(valid, rng, options.examples // 6, room_from(valid))
    print(f"frames: train {len(y_train)} ({y_train.mean():.2f} overlap), valid {len(y_valid)}; {time.time() - started:.0f}s")
    mean, scale = x_train.mean(0), x_train.std(0) + 1e-6
    model = MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-3, batch_size=512, max_iter=40,
                          early_stopping=True, n_iter_no_change=5, random_state=0)
    model.fit((x_train - mean) / scale, y_train)
    p = model.predict_proba((x_valid - mean) / scale)[:, 1]
    print(f"trained in {time.time() - started:.0f}s, {model.n_iter_} epochs; validation voices frame AUC "
          f"{roc_auc_score(y_valid, p):.3f}, accuracy@0.5 {((p > 0.5) == y_valid).mean():.3f}")
    arrays = {"mean": mean.astype(np.float32), "scale": scale.astype(np.float32)}
    for i, (w, b) in enumerate(zip(model.coefs_, model.intercepts_)):
        arrays[f"w{i}"], arrays[f"b{i}"] = w.astype(np.float32), b.astype(np.float32)
    np.savez_compressed(options.out, **arrays)
    print("wrote", options.out, options.out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
