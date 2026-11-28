#!/usr/bin/env python3
"""Compare a pinned pretrained Whisper checkpoint and its adapter on the same acoustic files."""
import argparse
import json
import statistics
import time
import unicodedata
from pathlib import Path

import numpy as np
import soundfile
import torch
from peft import PeftModel
from transformers import WhisperForConditionalGeneration, WhisperProcessor


def tokens(text):
    return "".join(char if unicodedata.category(char)[0] in "LMN" else " "
                   for char in unicodedata.normalize("NFKC", text.casefold())).split()


def edits(left, right):
    previous = list(range(len(right) + 1))
    for i, wanted in enumerate(left, 1):
        current = [i]
        for j, found in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (wanted != found)))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, help="Existing scripts/eval/commands.json")
    parser.add_argument("audio", type=Path)
    parser.add_argument("adapter", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--device", default="mps")
    args = parser.parse_args()
    torch.set_num_threads(3)
    model_id = "openai/whisper-base"
    processor = WhisperProcessor.from_pretrained(model_id, revision=args.revision, local_files_only=True)
    base = WhisperForConditionalGeneration.from_pretrained(model_id, revision=args.revision, local_files_only=True)
    model = PeftModel.from_pretrained(base, args.adapter).to(args.device).eval()
    rows = []
    cases = json.loads(args.cases.read_text())
    for column, (language, locale) in enumerate((("en", "en-IN"), ("hi", "hi-IN"), ("kn", "kn-IN"))):
        for case, _, _, *prompts in cases:
            samples, rate = soundfile.read(args.audio / f"heldout-{locale}-{case}.wav", dtype="float32")
            if rate != 16000:
                samples = np.interp(np.arange(0, len(samples), rate / 16000), np.arange(len(samples)), samples)
            features = processor.feature_extractor(samples, sampling_rate=16000, return_tensors="pt",
                                                    return_attention_mask=True).to(args.device)
            expected = tokens(prompts[column])
            for mode in ("base", "adapter"):
                start = time.perf_counter()
                with torch.inference_mode():
                    if mode == "base":
                        with model.disable_adapter():
                            output = model.generate(**features, language=language, task="transcribe", max_new_tokens=64)
                    else:
                        output = model.generate(**features, language=language, task="transcribe", max_new_tokens=64)
                    text = processor.batch_decode(output, skip_special_tokens=True)[0].strip()
                actual = tokens(text)
                rows.append({"locale": locale, "case": case, "mode": mode, "expected": prompts[column],
                             "transcript": text, "word_edits": edits(expected, actual), "words": len(expected),
                             "character_edits": edits("".join(expected), "".join(actual)),
                             "characters": len("".join(expected)), "latency_ms": round((time.perf_counter() - start) * 1000)})
        args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        for mode in ("base", "adapter"):
            group = [row for row in rows if row["locale"] == locale and row["mode"] == mode]
            print(locale, mode,
                  "WER", round(sum(row["word_edits"] for row in group) / sum(row["words"] for row in group), 3),
                  "CER", round(sum(row["character_edits"] for row in group) / sum(row["characters"] for row in group), 3),
                  "median ms", statistics.median(row["latency_ms"] for row in group), flush=True)


if __name__ == "__main__":
    main()
