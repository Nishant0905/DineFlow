#!/usr/bin/env python3
"""Compare resident CPU intent models over the same held-out paraphrases.

The MiniLM benchmark takes an ONNX export and tokenizer from the upstream model.
Run with numpy, onnxruntime and tokenizers installed in an isolated environment.
"""
import argparse
import json
import resource
import statistics
from pathlib import Path
from time import perf_counter

from app.seed import ITEMS
from app.semantic import SparseIntentModel, examples
from app.understanding import masked, matches, normalize


class MiniLM:
    def __init__(self, model, tokenizer):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(96)
        session = ort.SessionOptions()
        session.intra_op_num_threads = 2
        session.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(model), session, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.model.get_inputs()}
        rows = examples(normalize)
        self.labels = [label for label, _ in rows]
        self.matrix = np.stack([self.embed(text) for _, text in rows])

    def embed(self, text):
        token = self.tokenizer.encode(text)
        data = {"input_ids": token.ids, "attention_mask": token.attention_mask, "token_type_ids": token.type_ids}
        encoded = self.model.run(None, {key: self.np.array([data[key]], dtype="int64") for key in self.inputs})[0]
        vector = encoded[0].mean(axis=0)
        return vector / self.np.linalg.norm(vector)

    def scores(self, text):
        scores = {}
        for label, score in zip(self.labels, self.matrix @ self.embed(text)):
            scores[label] = max(scores.get(label, 0), float(score))
        return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)

    def predict(self, text):
        (label, score), (_, rival) = self.scores(text)[:2]
        return label if score >= .39 and score - rival >= .025 else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--minilm", type=Path)
    p.add_argument("--tokenizer", type=Path)
    opts = p.parse_args()
    start = perf_counter()
    if opts.minilm:
        model = MiniLM(opts.minilm, opts.tokenizer)
        size = opts.minilm.stat().st_size + opts.tokenizer.stat().st_size
    else:
        model = SparseIntentModel(normalize)
        size = (Path(__file__).resolve().parents[1] / "backend/app/intent_examples.json").stat().st_size
    startup = (perf_counter() - start) * 1000
    menu = {key: {"id": key, "aliases": [*names, *aliases.split("|")]} for key, names, aliases, *_ in ITEMS}
    rows = json.loads((Path(__file__).with_name("eval") / "semantic-heldout.json").read_text())
    known = {label for label, _ in examples(normalize)}
    report = {"model_bytes": size, "startup_ms": round(startup, 1), "locales": {}}
    for locale, cases in rows.items():
        timing, predictions = [], []
        for wanted, utterance, *_ in cases:
            if wanted not in known:
                continue
            text = normalize(utterance)
            query = masked(text, matches(text, menu, False)[0])
            start = perf_counter()
            guess = model.predict(query)
            timing.append((perf_counter() - start) * 1000)
            predictions.append((wanted, guess, utterance))
        mixed = [(want, guess) for want, guess, phrase in predictions if locale != "en-IN" and phrase.isascii()
                 or "masala dosa" in phrase.casefold() and locale == "kn-IN"]
        report["locales"][locale] = {
            "correct": sum(w == (g or "UNKNOWN_INTENT") for w, g, _ in predictions), "count": len(predictions),
            "abstained": sum(g is None for _, g, _ in predictions),
            "mixed_correct": sum(w == g for w, g in mixed), "mixed_count": len(mixed),
            "median_ms": round(statistics.median(timing), 3), "max_ms": round(max(timing), 3),
        }
    report["peak_rss_native_units"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
