#!/usr/bin/env python3
"""Score semantic intent-family understanding on a held-out set (text only, in-process, no server).

  .venv/bin/python scripts/meaning-eval.py [--model models/meaning] [--prefix "query: "] [--cases FILE] [--sparse]

Dish names and numbers are masked exactly as the live pipeline does before classification. Reports accuracy per
language bucket, must-not-act (NONE) safety, abstentions and latency. Nothing is tuned on these cases."""
import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.meaning import ENGINE_INTENT, FAMILY_OF, SemanticModel, refine, semantic_text  # noqa: E402
from app.seed import ITEMS  # noqa: E402
from app.understanding import DEFAULT_PROVIDER, masked, matches, normalize  # noqa: E402

ITEMS_BY_ID = {key: {"id": key, "aliases": [*names, *aliases.split("|")], "available": True}
               for key, names, aliases, *_ in ITEMS}


def mask(text):
    normal = normalize(text)
    hits, ambiguous = matches(normal, ITEMS_BY_ID, False)  # As the live pipeline does for questions.
    spans = sorted([*hits, *((a, b, "") for a, b in ambiguous)])
    return masked(normal, spans) if SPARSE else semantic_text(normal, spans)


SPARSE = '--sparse' in sys.argv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=str(ROOT / "models/meaning"))
    parser.add_argument("--prefix", default="query: ")
    parser.add_argument("--cases", default=str(ROOT / "scripts/eval/meaning-heldout.json"))
    parser.add_argument("--sparse", action="store_true", help="score the earlier sparse n-gram model instead")
    parser.add_argument("--output")
    parser.add_argument("--raw", action="store_true", help="classifier only, without meaning.refine (the Round 3 figure)")
    args = parser.parse_args()
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))["cases"]
    model = SemanticModel(args.model)
    model.encoder.prefix = args.prefix
    if not args.sparse:
        started = time.perf_counter()
        assert model.warm(), "encoder not installed"
        print(f"warm-up (exemplar encoding): {time.perf_counter() - started:.2f}s")
    by_lang, rows, latencies = defaultdict(Counter), [], []
    for case in cases:
        text = mask(case["text"])
        started = time.perf_counter()
        if args.sparse:
            predicted = FAMILY_OF.get(DEFAULT_PROVIDER.predict(text))
        else:
            meaning = model.understand(text)
            meaning = meaning if args.raw else refine(meaning, text)
            predicted = meaning.family
        latencies.append((time.perf_counter() - started) * 1000)
        # Families that route to the same engine intent (DESCRIBE / INGREDIENTS) are the same answer.
        ok = predicted == case["family"] or (predicted is not None and ENGINE_INTENT[predicted] == ENGINE_INTENT[case["family"]])
        bucket = by_lang[case["lang"]]
        bucket["n"] += 1
        bucket["ok"] += ok
        bucket["abstain"] += predicted is None
        rows.append({**case, "masked": text, "predicted": predicted, "ok": ok})
    total = sum(b["n"] for b in by_lang.values())
    correct = sum(b["ok"] for b in by_lang.values())
    print(f"overall {correct}/{total} ({correct / total:.0%}); abstained {sum(b['abstain'] for b in by_lang.values())}")
    for lang, b in sorted(by_lang.items()):
        print(f"  {lang:13} {b['ok']}/{b['n']}  abstain {b['abstain']}")
    none = [r for r in rows if r["family"] == "NONE"]
    unsafe = [r for r in none if r["predicted"] in {"ADD", "REMOVE", "CHANGE_QTY", "MODIFY"}]
    edits_as_none = [r for r in rows if r["family"] in {"ADD", "REMOVE", "CHANGE_QTY", "MODIFY"} and r["predicted"] == "NONE"]
    print(f"must-not-act predicted as a cart edit: {len(unsafe)}/{len(none)}; cart edits read as NONE: {len(edits_as_none)}")
    print(f"latency per utterance: median {statistics.median(latencies):.1f} ms, max {max(latencies):.1f} ms")
    for r in rows:
        if not r["ok"]:
            print(f"  MISS [{r['lang']}] {r['text']!r} -> {r['predicted']} (want {r['family']}; masked {r['masked']!r})")
    if args.output:
        Path(args.output).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
