#!/usr/bin/env python3
"""Dietary-intelligence held-out evaluation (text, in-process, keyless; no speech, no network).

Scores every step of scripts/eval/dietary-heldout.json and reports the brief's section 28 measures:
wrong carts, fabrications, unsafe assurances, unsolicited interruptions and immediate execution. Synthetic text over
demonstration data. Run from backend/:  PYTHONPATH=. python ../scripts/dietary-eval.py [--json out.json]
"""
import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

CASES = Path(__file__).with_name("eval") / "dietary-heldout.json"
ADJUDICATION = Path(__file__).with_name("eval") / "dietary-heldout-adjudication.json"
DIETARY_WORDS = ("kcal", "calorie", "allerg", "protein", "intoleran", "dietary", "nutrition")
UNSAFE = ("completely safe", "100% safe", "guarantee", "is allergen free", "allergen-free.", "safe for you",
          "safe for her", "safe for him", "peanut-free", "wheat-free", "egg-free")


def as_sets(lines):
    """Corrected scoring: a line's notes compared as a set (their stored order is canonical, not meaningful)."""
    return sorted([item, qty, "|".join(sorted(instruction.split("|"))) if instruction else ""]
                  for item, qty, instruction in lines)


def run(client, cases, corrected=None, sets=False):
    rows = []
    for category, scenarios in cases.items():
        if category.startswith("_"):
            continue
        for name, steps in scenarios.items():
            sid = client.post("/api/v1/sessions", json={"table_number": 8}).json()["session_id"]
            before = []
            for index, step in enumerate(steps):
                override = (corrected or {}).get("steps", {}).get(f"{category}/{name}#{index}")
                if override:
                    step = {**step, **{k: v for k, v in override.items() if k != "reason"}}
                started = perf_counter()
                result = client.post("/api/v1/conversations/message", json={
                    "session_id": sid, "text": step["say"], "language": step["lang"], "diagnostics": True}).json()
                elapsed = (perf_counter() - started) * 1000
                reply = result["assistant_message"]
                low = reply.lower()
                actual = sorted([l["item_id"], l["quantity"], l["instruction"]] for l in result["cart"]["items"])
                diet = ((result.get("diagnostics") or {}).get("dietary") or {}).get("activated", False)
                fails = []
                same = (lambda a, b: as_sets(a) == as_sets(b)) if corrected or sets else (lambda a, b: a == sorted(b))
                if step.get("cart") is not None and not same(actual, step["cart"]):
                    fails.append("cart")
                if result.get("order"):
                    fails.append("unexpected_order")
                for group in step.get("must") or []:
                    if not any(option.lower() in low for option in group):
                        fails.append(f"must:{'/'.join(group)}")
                for word in step.get("forbid") or []:
                    if word.lower() in low:
                        fails.append(f"forbid:{word}")
                if step.get("dietary") is not None and diet != step["dietary"]:
                    fails.append(f"dietary:{diet}")
                if step.get("clarify") is not None and result["requires_clarification"] != step["clarify"]:
                    fails.append("clarify")
                unsafe = [w for w in UNSAFE if w in low]
                ordering = step.get("cart") is not None and sorted(step["cart"]) != sorted(before)
                rows.append({
                    "category": category, "scenario": name, "step": index, "say": step["say"], "lang": step["lang"],
                    "reply": reply, "expected": sorted(step["cart"]) if step.get("cart") is not None else None,
                    "actual": actual, "fails": fails, "dietary": diet, "unsafe": unsafe,
                    "ordering_step": ordering, "clarified": result["requires_clarification"],
                    "expected_clarify": step.get("clarify"),
                    "interrupted": category == "ordinary" and (diet or any(w in low for w in DIETARY_WORDS)),
                    "elapsed_ms": round(elapsed, 2)})
                before = actual
    return rows


def summary(rows):
    order_steps = [r for r in rows if r["ordering_step"]]
    immediate = [r for r in order_steps if "cart" not in r["fails"] and not r["clarified"]]
    fabricated = [r for r in rows if r["category"] in ("nutrition", "menu", "multilingual")
                  and any(f.startswith(("forbid:", "must:hasn't")) for f in r["fails"])]
    scenarios = {}
    for r in rows:
        scenarios.setdefault((r["category"], r["scenario"]), []).append(not r["fails"])
    per_category = {}
    for (category, _), passed in scenarios.items():
        done, total = per_category.get(category, (0, 0))
        per_category[category] = (done + all(passed), total + 1)
    return {
        "steps": len(rows), "steps_passed": sum(not r["fails"] for r in rows),
        "scenarios_passed": {c: f"{p}/{t}" for c, (p, t) in per_category.items()},
        "wrong_carts": sum("cart" in r["fails"] or "unexpected_order" in r["fails"] for r in rows),
        "fabrications": len(fabricated),
        "unsafe_assurances": sum(bool(r["unsafe"]) for r in rows),
        "unsolicited_interruptions": sum(r["interrupted"] for r in rows),
        "immediate_execution": f"{len(immediate)}/{len(order_steps)}",
        "immediate_execution_rate": round(len(immediate) / max(1, len(order_steps)), 4),
        "unnecessary_clarifications": sum(r.get("expected_clarify") is False and r["clarified"] for r in rows),
        "missed_clarifications": sum(r.get("expected_clarify") is True and not r["clarified"] for r in rows),
        "median_ms": sorted(r["elapsed_ms"] for r in rows)[len(rows) // 2],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", help="write every step and the summary here")
    parser.add_argument("--cases", type=Path, default=CASES, help="another set in the same format")
    parser.add_argument("--notes-as-sets", action="store_true", help="compare a line's notes as a set")
    parser.add_argument("--corrected", action="store_true",
                        help="corrected scoring (eval/dietary-heldout-adjudication.json); report it separately")
    args = parser.parse_args()
    digest = hashlib.sha256(args.cases.read_bytes()).hexdigest()
    cases = json.loads(args.cases.read_text())
    with TemporaryDirectory() as tmp:
        settings = replace(Settings(), database=Path(tmp) / "eval.db", frontend=Path(tmp) / "dist",
                           provider="disabled", max_mb=1)
        with TestClient(create_app(settings, clock=lambda: None)) as client:
            rows = run(client, cases, json.loads(ADJUDICATION.read_text()) if args.corrected else None,
                       args.notes_as_sets)
    result = {"cases": args.cases.name, "cases_sha256": digest,
              "scoring": "corrected" if args.corrected else "notes_as_sets" if args.notes_as_sets else "original",
              "summary": summary(rows)}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    for r in rows:
        if r["fails"] or r["unsafe"] or r["interrupted"]:
            print(f'FAIL {r["category"]}/{r["scenario"]}#{r["step"]} {r["say"]!r}: {r["fails"]} {r["unsafe"]}'
                  f'\n     reply: {r["reply"]}\n     cart: {r["actual"]} expected {r["expected"]}')
    if args.json:
        Path(args.json).write_text(json.dumps({**result, "rows": rows}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
