#!/usr/bin/env python3
"""Run frozen AUTO text/cart scenarios against a disposable application."""
import argparse
import json
import statistics
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=Path(__file__).parent / "eval/release-independent.json")
    opts = parser.parse_args()

    def post(path, body):
        request = Request(opts.url + "/api/v1" + path, json.dumps(body).encode(),
                          {"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            return json.load(response)

    rows = []
    scenarios = json.loads(opts.cases.read_text())
    for scenario, steps in scenarios.items():
        session = post("/sessions", {"table_number": 12})["session_id"]
        for text, language, cart, clarify in steps:
            result = post("/conversations/message", {"session_id": session, "text": text, "diagnostics": True})
            actual = {}
            for line in result["cart"]["items"]:
                item = line["item_id"]
                actual[item] = actual.get(item, 0) + line["quantity"]
            expected = {"language": language, "cart": cart, "clarification": clarify, "order": False}
            outcome = {"language": result["language"], "cart": actual,
                       "clarification": result["requires_clarification"], "order": bool(result["order"])}
            rows.append({"scenario": scenario, "text": text, "expected": expected, "actual": outcome,
                         "diagnostics": result["diagnostics"], "passed": outcome == expected})
    opts.output.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    for scenario in scenarios:
        steps = [row for row in rows if row["scenario"] == scenario]
        print(scenario, sum(row["passed"] for row in steps), "/", len(steps))
    print("Median backend conversation ms", statistics.median(
        row["diagnostics"]["timing_ms"]["through_response"] for row in rows))
    return int(not all(row["passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
