#!/usr/bin/env python3
"""Held-out multi-turn conversation evaluation (text only, in-process, no speech or network).

Scores every step's cart (item, quantity and preparation) and whether a clarification was asked, per
category. A scenario passes only if every one of its steps passes. Synthetic text -- not a measure of
microphone or restaurant accuracy. Run from backend/:  PYTHONPATH=. python ../scripts/dialogue-eval.py
"""
import argparse
import json
import statistics
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

CASES = Path(__file__).with_name("eval") / "dialogue-heldout.json"


def run(client, cases):
    rows = []
    for category, scenarios in cases.items():
        if category.startswith("_"):
            continue
        for name, steps in scenarios.items():
            sid = client.post("/api/v1/sessions", json={"table_number": 7}).json()["session_id"]
            for index, (text, locale, cart, clarify) in enumerate(steps):
                start = perf_counter()
                response = client.post("/api/v1/conversations/message",
                                       json={"session_id": sid, "text": text, "language": locale, "diagnostics": True})
                elapsed = (perf_counter() - start) * 1000
                result = response.json()
                actual = sorted([l["item_id"], l["quantity"], l["instruction"]] for l in result["cart"]["items"])
                ok_cart = cart is None or actual == sorted(cart)
                ok_clarify = clarify is None or result["requires_clarification"] == clarify
                rows.append({"category": category, "scenario": name, "step": index, "text": text, "locale": locale,
                             "passed": ok_cart and ok_clarify and not result["order"], "expected": sorted(cart or []),
                             "actual": actual, "clarification": result["requires_clarification"],
                             "stage": result["diagnostics"].get("stage", "grounded_parser"), "reply": result["assistant_message"],
                             "elapsed_ms": round(elapsed, 2)})
    return rows


def report(rows):
    summary = {}
    for category in dict.fromkeys(r["category"] for r in rows):
        scenarios = {}
        for row in rows:
            if row["category"] == category:
                scenarios.setdefault(row["scenario"], []).append(row["passed"])
        summary[category] = (sum(all(v) for v in scenarios.values()), len(scenarios))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--output", type=Path)
    opts = parser.parse_args()
    cases = json.loads(opts.cases.read_text())
    with TemporaryDirectory() as tmp:
        settings = replace(Settings(), database=Path(tmp) / "eval.db", frontend=Path(tmp) / "dist", provider="disabled")
        with TestClient(create_app(settings)) as client:
            rows = run(client, cases)
    summary = report(rows)
    for category, (passed, total) in summary.items():
        print(f"{category:12} {passed}/{total} scenarios")
    passed, total = sum(p for p, _ in summary.values()), sum(t for _, t in summary.values())
    print(f"{'overall':12} {passed}/{total} scenarios; median step {statistics.median(r['elapsed_ms'] for r in rows):.2f} ms"
          f" (HTTP in-process); p95 {sorted(r['elapsed_ms'] for r in rows)[int(len(rows) * .95)]:.2f} ms")
    if opts.output:
        opts.output.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
