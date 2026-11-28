#!/usr/bin/env python3
"""Benchmark pretrained SpeechBrain language identification on the existing fixtures."""
import argparse
import json
import resource
import statistics
import time
from pathlib import Path

import torch
import torchaudio
from speechbrain.inference.classifiers import EncoderClassifier

MODEL = "speechbrain/lang-id-voxlingua107-ecapa"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--model-dir", type=Path, help="Use an already downloaded directory for the pinned revision.")
    args = parser.parse_args()
    torch.set_num_threads(3)
    start = time.perf_counter()
    model_dir = str(args.model_dir.resolve()) if args.model_dir else None
    classifier = EncoderClassifier.from_hparams(
        source=model_dir or MODEL, savedir=args.cache, revision=args.revision, run_opts={"device": "cpu"},
        overrides={"pretrained_path": model_dir} if model_dir else {},
    )
    startup = time.perf_counter() - start
    rows = []
    for locale in ("en-IN", "hi-IN", "kn-IN"):
        paths = sorted(args.fixtures.glob(f"heldout-{locale}-*.wav"))
        if not paths:
            parser.error(f"No held-out audio was found for {locale}.")
        for path in paths:
            waveform, rate = torchaudio.load(path)
            if rate != 16000:
                waveform = torchaudio.functional.resample(waveform, rate, 16000)
            start = time.perf_counter()
            with torch.inference_mode():
                _, score, _, labels = classifier.classify_batch(waveform.mean(dim=0, keepdim=True))
            predicted = labels[0].partition(":")[0].strip()
            rows.append({"locale": locale, "fixture": path.stem, "predicted": predicted,
                         "seconds": round(waveform.size(-1) / 16000, 3),
                         "model_log_score": round(float(score.item()), 5),
                         "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                         "passed": predicted == locale.split("-")[0]})
        group = [row for row in rows if row["locale"] == locale]
        print(locale, sum(row["passed"] for row in group), "/", len(group),
              "median ms", statistics.median(row["latency_ms"] for row in group), flush=True)
    args.output.write_text(json.dumps({"model": MODEL, "revision": args.revision, "startup_seconds": startup,
                                      "rss_native_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                      "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
