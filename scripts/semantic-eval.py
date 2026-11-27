#!/usr/bin/env python3
"""Run held-out text through a disposable FastAPI app, with no speech or external services."""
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

CASES = Path(__file__).with_name("eval") / "semantic-heldout.json"
SCRIPT = {"en-IN": (0x41, 0x7A), "hi-IN": (0x900, 0x97F), "kn-IN": (0xC80, 0xCFF)}


def evaluate(client, legacy):
    rows = []
    for locale, cases in json.loads(CASES.read_text()).items():
        low, high = SCRIPT[locale]
        for intent, utterance, *checks in cases:
            check = checks[0] if checks else {}
            sid = client.post("/api/v1/sessions", json={"table_number": 12, "language": locale}).json()["session_id"]

            def send(text):
                body = {"session_id": sid, "text": text}
                if legacy:
                    body["language"] = locale
                response = client.post("/api/v1/conversations/message", json=body)
                response.raise_for_status()
                return response.json()

            for turn in check.get("before", []):
                send(turn)
            start = perf_counter()
            result = send(utterance)
            elapsed = (perf_counter() - start) * 1000
            cart = sorted([line["item_id"], line["quantity"], line["instruction"]] for line in result["cart"]["items"])
            if "cart" in check:
                check["cart"] = sorted(check["cart"])
            reply = result["assistant_message"]
            # IDs such as DF-0001 and rupee amounts are locale-independent.
            clean = reply.replace("DF-", "")
            language_ok = result["language"] == locale and any(low <= ord(c) <= high for c in clean)
            if locale != "en-IN":
                language_ok &= not any(c.isascii() and c.isalpha() for c in clean)
            entity_checks = check.get("items", [check["item"]] if "item" in check else [])
            menu = client.get("/api/v1/restaurants/1/menu").json()["items"] if entity_checks else []
            entities_ok = all(next(i for i in menu if i["id"] == key)["names"][locale] in reply for key in entity_checks)
            ordered = result["order"] is not None
            task_ok = (intent == result["intent"] and entities_ok and language_ok
                       and ("cart" not in check or cart == check["cart"])
                       and ("pending" not in check or result["requires_confirmation"] == check["pending"])
                       and ordered == check.get("ordered", False))
            rows.append({"locale": locale, "text": utterance, "intent": intent, "actual": result["intent"],
                         "language_ok": language_ok, "task_ok": task_ok, "entities_ok": entities_ok,
                         "cart_ok": cart == check["cart"] if "cart" in check else None,
                         "clarified": result["requires_clarification"], "cart": cart,
                         "ordered": ordered, "authorized": check.get("ordered", False),
                         "elapsed_ms": round(elapsed, 3), "reply": reply})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--legacy", action="store_true", help="Send a per-turn locale to reproduce the old client.")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    with TemporaryDirectory() as folder:
        settings = replace(Settings(), database=Path(folder) / "eval.db", provider="disabled")
        with TestClient(create_app(settings)) as client:
            rows = evaluate(client, args.legacy)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for locale in SCRIPT:
        data = [row for row in rows if row["locale"] == locale]
        print(locale, {key: sum(row[key] for row in data) for key in ("task_ok", "language_ok", "clarified")},
              f'intents {sum(r["intent"] == r["actual"] for r in data)}/{len(data)}',
              f'median {statistics.median(r["elapsed_ms"] for r in data):.2f} ms')


if __name__ == "__main__":
    main()
