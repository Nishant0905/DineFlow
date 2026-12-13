#!/usr/bin/env python3
"""Offline evaluation of the consent verifier (backend/app/consent_verifier.py) on a consent corpus.

Runs the production verifier code in-process on every clip of scripts/consent-corpus.py's output, with the real
local models (models/indic/{hi,kn}, models/en-ctc). The English primary transcript (Whisper) comes from a
whisper dump (scripts/research/whisper-dump.py run inside a DineFlow container) because whisper-server is not on
the host. Steps:

1. compute and cache CTC log-probabilities per clip and model (cache.npz files next to the corpus);
2. ``--calibrate``: sweep (margin, gap) on the dev split only; choose the setting with the most true accepts
   subject to zero false accepts and a safety buffer, and print it;
3. score the held-out split with frozen thresholds (the module defaults unless --margin/--gap are given).

This measures the verifier decision only. End-to-end receipts and orders through the API are measured separately
by scripts/consent-eval.py against a running container.

usage: consent-verifier-eval.py --corpus DIR --whisper whisper.jsonl [--calibrate] [--split heldout] [--json OUT]
"""
import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.consent_verifier import AcousticVerifier, combine  # noqa: E402
from app.ctc import CtcModel, pcm_samples  # noqa: E402

MODELS = {"hi-IN": ("models/indic/hi/model.int8.onnx", "models/indic/tokens.txt"),
          "kn-IN": ("models/indic/kn/model.int8.onnx", "models/indic/tokens.txt"),
          "en-IN": ("models/en-ctc/model.int8.onnx", "models/en-ctc/tokens.txt")}


def audio_gate(samples):
    """Same rule as LocalWhisper._convert: under 0.25 s or RMS < 45/32768 is 'no speech'."""
    rms = float(np.sqrt(np.mean((samples * 32768) ** 2))) if len(samples) else 0.0
    return len(samples) >= 4000 and rms >= 45


def whisper_text(entry, locale):
    if not entry or locale not in entry:
        return ""
    return " ".join((s["text"] or "").strip() for s in entry[locale]["segments"]
                    if (s.get("no_speech_prob") or 0) < .6).strip()


def load(corpus, whisper_path):
    manifest = json.loads((corpus / "manifest.json").read_text())
    whisper = {}
    if whisper_path and whisper_path.exists():
        for line in whisper_path.read_text().splitlines():
            row = json.loads(line)
            whisper[row["file"]] = row
    return manifest, whisper


def logprobs(corpus, manifest, models):
    cache = corpus / "ctc-cache"
    cache.mkdir(exist_ok=True)
    out, timing = {}, defaultdict(list)
    for row in manifest:
        target = cache / (row["file"] + ".npz")
        if target.exists():
            data = np.load(target)
            out[row["file"]] = {k: data[k] for k in data.files}
            continue
        samples = pcm_samples((corpus / row["file"]).read_bytes())
        entry = {}
        for locale, model in models.items():
            start = time.perf_counter()
            entry[locale] = model.logprobs(samples)
            timing[locale].append((time.perf_counter() - start) * 1000)
        np.savez_compressed(target, **entry)
        out[row["file"]] = entry
    return out, timing


def scores(manifest, lps, verifiers, corpus, split):
    """Threshold-independent acoustic scores per clip and language (the expensive part, done once)."""
    out = {}
    for row in manifest:
        if row["split"] != split:
            continue
        samples = pcm_samples((corpus / row["file"]).read_bytes())
        if not audio_gate(samples):
            out[row["file"]] = None
            continue
        out[row["file"]] = {}
        for language, verifier in verifiers.items():
            started = time.perf_counter()
            scored = verifier.score(lps[row["file"]][language])
            out[row["file"]][language] = (scored, (time.perf_counter() - started) * 1000)
    return out


def evaluate(manifest, scored, whisper, verifiers, split, margin, gap, mode):
    rows = []
    for row in manifest:
        if row["split"] != split:
            continue
        locale = row["locale"] if row["locale"] in verifiers else "en-IN"
        record = {**row}
        if scored[row["file"]] is None:
            record.update(decision="no_speech", reason="audio_gate", accepted=False, accepted_by=[])
            rows.append(record)
            continue
        verdicts, timing = [], {}
        for language in verifiers:
            result, verify_ms = scored[row["file"]][language]
            verdicts.append(verifiers[language].judge(result, margin, gap))
            timing[language] = round(verify_ms, 1)
        primary = whisper_text(whisper.get(row["file"]), "en-IN") if locale == "en-IN" else \
            next(v.free_text for v in verdicts if v.language == locale)
        outcome = combine(verdicts, locale, primary, [locale] if mode == "session" else list(verifiers))
        details = {o["language"]: {**o, "primary": primary, "verify_ms": timing[o["language"]]} for o in outcome["verifiers"]}
        accepted, final = outcome["approved_by"], outcome["decision"]
        record.update(decision=final, accepted=bool(accepted), accepted_by=accepted, details=details)
        rows.append(record)
    return rows


def report(rows, title):
    print(f"\n== {title}")
    groups = defaultdict(list)
    for r in rows:
        groups[(r["locale"], r["kind"], r["condition"])].append(r)
    for key in sorted(groups):
        sel = groups[key]
        acc = sum(r["accepted"] for r in sel)
        classes = Counter(r["decision"] for r in sel)
        print(f"{key[0]:6} {key[1]:8} {key[2]:28} accepted {acc:3}/{len(sel):3}   {dict(classes)}")
    for locale in sorted({r["locale"] for r in rows}):
        pos = [r for r in rows if r["locale"] == locale and r["kind"] == "positive"]
        neg = [r for r in rows if r["locale"] == locale and r["kind"] == "negative"]
        if pos:
            print(f"{locale}: true accept {sum(r['accepted'] for r in pos)}/{len(pos)}"
                  f"  false reject {sum(not r['accepted'] for r in pos)}/{len(pos)}"
                  f"  false accept {sum(r['accepted'] for r in neg)}/{len(neg)}"
                  f"  'not placed, please repeat' on negatives {sum(r['decision'] == 'affirm_uncertain' for r in neg)}")
        elif neg:
            print(f"{locale}: false accept {sum(r['accepted'] for r in neg)}/{len(neg)}")
    fa = [r for r in rows if r["kind"] == "negative" and r["accepted"]]
    for r in fa:
        print("  FALSE ACCEPT:", r["file"], r["locale"], r["condition"], repr(r["phrase"]), r["accepted_by"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--whisper", type=Path)
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--split", default="heldout")
    parser.add_argument("--margin", type=float)
    parser.add_argument("--gap", type=float)
    parser.add_argument("--mode", choices=["session", "all"], default="session",
                        help="session: verify only in the clip's language; all: every model, accept if any accepts")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--tolerance", type=float, help="override Hindi/Kannada spelling tolerance (dev sweeps only)")
    options = parser.parse_args()
    if options.tolerance is not None:
        import app.consent_verifier as cv
        cv.SPELLING_TOLERANCE.update({"hi-IN": options.tolerance, "kn-IN": options.tolerance})
    manifest, whisper = load(options.corpus, options.whisper)
    models = {locale: CtcModel(ROOT / m, ROOT / t, 4) for locale, (m, t) in MODELS.items()}
    lps, timing = logprobs(options.corpus, manifest, models)
    for locale, values in timing.items():
        print(f"logprob latency {locale}: p50 {np.percentile(values, 50):.0f} ms  p95 {np.percentile(values, 95):.0f} ms")
    verifiers = {locale: AcousticVerifier(model, locale) for locale, model in models.items()}
    margin = options.margin if options.margin is not None else verifiers["en-IN"].margin
    gap = options.gap if options.gap is not None else verifiers["en-IN"].gap
    if options.calibrate:
        print("dev sweep (margin, gap) -> true accepts / false accepts")
        best = None
        dev_scores = scores(manifest, lps, verifiers, options.corpus, "dev")
        for m in (0, 1, 2, 3, 4, 5, 6, 8, 10):
            for g in (1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20):
                rows = evaluate(manifest, dev_scores, whisper, verifiers, "dev", m, g, options.mode)
                ta = sum(r["accepted"] for r in rows if r["kind"] == "positive")
                fa = sum(r["accepted"] for r in rows if r["kind"] == "negative")
                print(f"  margin {m:4} gap {g:4}: TA {ta}/{sum(r['kind'] == 'positive' for r in rows)}  FA {fa}")
                if fa == 0 and (best is None or ta > best[0]):
                    best = (ta, m, g)
        print("best zero-FA dev setting:", best)
        return
    rows = evaluate(manifest, scores(manifest, lps, verifiers, options.corpus, options.split), whisper, verifiers,
                    options.split, margin, gap, options.mode)
    report(rows, f"{options.split} split, margin {margin}, gap {gap}, mode {options.mode}")
    if options.json:
        options.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
