#!/usr/bin/env python3
"""Bounded evaluation of public CoSHE-500 samples. No training or local audio retention."""
import argparse
import importlib.util
import io
import json
import unicodedata
import wave
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SPEC = importlib.util.spec_from_file_location("voice_eval", Path(__file__).with_name("voice-eval.py"))
evaluation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluation)
DATASET = "Trelis/CoSHE-500"


def words(text):
    return "".join(char if unicodedata.category(char)[0] in "LMN" else " "
                   for char in unicodedata.normalize("NFC", text.casefold())).split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    opts = parser.parse_args()
    query = urlencode({"dataset": DATASET, "config": "default", "split": "eval", "offset": 0, "length": 5})
    with urlopen("https://datasets-server.huggingface.co/rows?" + query, timeout=30) as metadata:
        samples = json.load(metadata)["rows"]
    results = []
    for sample in samples:
        row = sample["row"]
        asset = Request(row["audio"][0]["src"], headers={"User-Agent": "DineFlow-local-evaluation"})
        with urlopen(asset, timeout=30) as recording:
            audio = recording.read(2_000_000)
        if len(audio) == 2_000_000:
            raise ValueError("Evaluation audio exceeds the sample size limit.")
        with wave.open(io.BytesIO(audio)) as pcm:
            seconds = round(pcm.getnframes() / pcm.getframerate(), 3)
        expected = words(row["transcription"])
        for mode in ("auto", "hi-IN"):
            answer = evaluation.smoke.request(opts.url, "/speech/transcribe", (mode, audio), multipart=True)
            text = answer.get("transcript", "")
            results.append({"row": sample["row_idx"], "seconds": seconds,
                            "mode": mode, "decode_locale": answer.get("language"), "code": answer.get("code"),
                            "needs_review": answer.get("needs_review"), "latency_ms": answer.get("transcription_ms"),
                            "words": len(expected), "edits": evaluation.edit_distance(expected, words(text))})
        print(f"Processed row {sample['row_idx']} ({seconds}s)", flush=True)
    opts.output.write_text(json.dumps({"dataset": DATASET, "license": "CC BY-NC 4.0", "rows": results},
                                      indent=2) + "\n")
    for mode in ("auto", "hi-IN"):
        rows = [row for row in results if row["mode"] == mode]
        print(mode, "WER", round(sum(row["edits"] for row in rows) / sum(row["words"] for row in rows), 3),
              "decoded", sum(row["decode_locale"] is not None for row in rows), "/", len(rows),
              "held", sum(row["needs_review"] is True for row in rows))


if __name__ == "__main__":
    main()
