#!/usr/bin/env python3
"""Evaluate spoken-consent safety on the overlapping-speaker corpus (scripts/overlap-corpus.py).

Compares, on the same clips:
- baseline:  the Round 3 consent verifier as committed (CONSENT_SCOPE=all, every language's model may approve);
- candidate: the same verifier plus the one-voice check (backend/app/overlap.py): approval only when the recording
             does not sound like overlapping voices.

``--calibrate`` sweeps the overlap threshold on dev_c only and prints the highest threshold with zero dev false
accepts and the safety buffer; held-out numbers are produced with the frozen module default (or --threshold) and
must be run once, after calibration. Whisper transcripts for English come from scripts/research/whisper-dump.py.

usage: overlap-eval.py --corpus DIR --whisper whisper-c.jsonl [--split heldout_c] [--calibrate] [--json OUT]
"""
import argparse
import importlib.util
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ctc import CtcModel, pcm_samples  # noqa: E402
from app.consent_verifier import AcousticVerifier  # noqa: E402
from app.overlap import DEFAULT_THRESHOLD, OUTSIDE_SECONDS, OverlapDetector, speech_outside  # noqa: E402

spec = importlib.util.spec_from_file_location("cve", Path(__file__).with_name("consent-verifier-eval.py"))
cve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cve)


def overlap_scores(corpus, manifest, split, detector):
    out, timing = {}, []
    for row in manifest:
        if row["split"] != split:
            continue
        samples = pcm_samples((corpus / row["file"]).read_bytes())
        started = time.perf_counter()
        out[row["file"]] = detector.score(samples)
        timing.append((time.perf_counter() - started) * 1000)
    return out, timing


def group(row):
    if row["kind"] == "positive":
        return f"positive {row['condition']}"
    return row.get("role") or row["condition"]


def summarize(rows, scores, threshold, title, outside):
    print(f"\n== {title} (overlap threshold {threshold}, outside speech > {OUTSIDE_SECONDS} s)")
    table = defaultdict(lambda: [0, 0, 0])  # n, baseline accepts, candidate accepts
    for r in rows:
        r["overlap_score"] = round(scores[r["file"]], 3)
        r["outside_speech_s"] = round(outside.get(r["file"], 0.0), 2)
        r["candidate_accepted"] = bool(r["accepted"] and scores[r["file"]] < threshold
                                       and r["outside_speech_s"] <= OUTSIDE_SECONDS)
        key = (r["locale"], group(r))
        table[key][0] += 1
        table[key][1] += r["accepted"]
        table[key][2] += r["candidate_accepted"]
    print(f"{'language':8} {'case':32} {'n':>4} {'baseline':>9} {'candidate':>10}")
    for key in sorted(table):
        n, b, c = table[key]
        print(f"{key[0]:8} {key[1]:32} {n:4} {b:9} {c:10}")
    for kind in ("positive", "negative"):
        sel = [r for r in rows if r["kind"] == kind]
        word = "true accepts" if kind == "positive" else "UNAUTHORIZED (false accepts)"
        by = defaultdict(lambda: [0, 0, 0])
        for r in sel:
            by[r["locale"]][0] += 1
            by[r["locale"]][1] += r["accepted"]
            by[r["locale"]][2] += r["candidate_accepted"]
        print(f"{word}: baseline {sum(r['accepted'] for r in sel)}/{len(sel)}  candidate "
              f"{sum(r['candidate_accepted'] for r in sel)}/{len(sel)}   " +
              "  ".join(f"{k} {v[1]}->{v[2]}/{v[0]}" for k, v in sorted(by.items())))
    for r in rows:
        if r["kind"] == "negative" and r["candidate_accepted"]:
            print("  CANDIDATE FALSE ACCEPT:", r["file"], r["locale"], r["condition"], repr(r["phrase"]), r["overlap_score"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--whisper", type=Path)
    parser.add_argument("--split", default="dev_c")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    split = "dev_c" if options.calibrate else options.split
    manifest, whisper = cve.load(options.corpus, options.whisper)
    models = {locale: CtcModel(ROOT / m, ROOT / t, 4) for locale, (m, t) in cve.MODELS.items()}
    lps, _ = cve.logprobs(options.corpus, manifest, models)
    verifiers = {locale: AcousticVerifier(model, locale) for locale, model in models.items()}
    base = cve.evaluate(manifest, cve.scores(manifest, lps, verifiers, options.corpus, split), whisper, verifiers, split,
                        verifiers["en-IN"].margin, verifiers["en-IN"].gap, "all")
    detector = OverlapDetector()
    scores, timing = overlap_scores(options.corpus, manifest, split, detector)
    print(f"overlap check latency: p50 {np.percentile(timing, 50):.1f} ms  p95 {np.percentile(timing, 95):.1f} ms "
          f"(n={len(timing)})")
    if options.calibrate:
        negatives = sorted(scores[r["file"]] for r in base if r["kind"] == "negative" and r["accepted"])
        positives = [r for r in base if r["kind"] == "positive" and r["accepted"]]
        print("baseline-accepted dev negatives, overlap scores:", [round(v, 3) for v in negatives])
        print("baseline-accepted dev positives, overlap scores:",
              sorted(round(scores[r["file"]], 3) for r in positives))
        for threshold in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            fa = sum(v >= 0 and v < threshold for v in negatives)
            ta = sum(scores[r["file"]] < threshold for r in positives)
            print(f"  threshold {threshold:.1f}: dev false accepts {fa}  true accepts {ta}/{sum(r['kind'] == 'positive' for r in base)}")
        return
    threshold = DEFAULT_THRESHOLD if options.threshold is None else options.threshold
    outside = {}
    for r in base:
        if r["accepted"]:  # The check runs only on recordings the verifier approved, with the approving model.
            samples = pcm_samples((options.corpus / r["file"]).read_bytes())
            outside[r["file"]] = speech_outside(samples, lps[r["file"]][r["accepted_by"][0]])
    summarize(base, scores, threshold, f"{split}: baseline verifier vs verifier + one-voice check", outside)
    if options.json:
        options.json.write_text(json.dumps(base, ensure_ascii=False, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
