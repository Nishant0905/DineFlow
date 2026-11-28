#!/usr/bin/env python3
"""Measure transcript-only cart effects. This can create tickets on a disposable instance."""
import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--url", required=True)
    args = parser.parse_args()

    def post(path, data):
        request = Request(args.url + "/api/v1" + path, json.dumps(data).encode(),
                          {"Content-Type": "application/json"})
        return json.load(urlopen(request, timeout=20))

    def session():
        return post("/sessions", {"table_number": 11})["session_id"]

    def turn(sid, text, language):
        return post("/conversations/message", {"session_id": sid, "text": text,
                                               "language": language, "diagnostics": True}) if text.strip() else {}

    def cart(result):
        value = result.get("cart")
        return None if value is None else sorted((row["item_id"], row["quantity"], row["instruction"])
                                                 for row in value["items"])

    def refs(result):
        return Counter(ref["item_id"] for ref in result.get("diagnostics", {}).get("plan", {}).get("references", []))

    cases = {case: (intent, canonical) for case, intent, canonical, *_ in json.loads(args.cases.read_text())}
    rows = json.loads(args.comparison.read_text())
    for locale in ("en-IN", "hi-IN", "kn-IN"):
        for model in ("base", "adapter"):
            reference, candidate = session(), session()
            exact = entities = expected_entities = 0
            group = [row for row in rows if row["locale"] == locale and row["mode"] == model]
            for row in group:
                intent, canonical = cases[row["case"]]
                expected = turn(reference, canonical, locale)
                actual = turn(candidate, row["transcript"], locale)
                exact += (actual.get("intent") == intent and cart(actual) == cart(expected)
                          and bool(actual.get("order")) == bool(expected.get("order"))
                          and actual.get("requires_clarification") == expected.get("requires_clarification"))
                want = refs(expected)
                if want:
                    expected_entities += 1
                    entities += want == refs(actual)
            print(locale, model, f"typed transcript task/cart {exact}/{len(group)}",
                  f"exact entity sets {entities}/{expected_entities}")


if __name__ == "__main__":
    main()
