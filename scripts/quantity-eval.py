#!/usr/bin/env python3
"""Relative/absolute quantity and compound-edit evaluation, before and after a change (docs/QUANTITY_SEMANTICS.md).

Runs an unseen set of cart-edit requests, each from its own starting cart (seeded through the REST cart API, so the
setup involves no interpretation), and compares the COMMITTED cart with the expected one. Two paths:

  local     the deterministic pipeline (keyless default profile)
  enhanced  the model-first profile, with the hosted model's reading SCRIPTED per case (no network). Scripted readings
            reproduce the failure modes seen in human testing: the model ignoring the cart ("add one" -> total 1),
            absolute ops for relative requests, medium confidence, and a guessed dish for an unnamed item.

Usage: python3 scripts/quantity-eval.py [--backend PATH] [--json OUT]
--backend points at a checkout's backend/ folder (e.g. a git worktree of an older commit) to measure "before".
"""
import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ASK = "ask"
# (starting cart, request, expected committed cart or ASK, scripted model reading for the enhanced path)
# Model reading: (intent, [(op, item, quantity, total_after)], confidence)
CASES = [
    # Relative additions
    ({"masala-dosa": 2}, "pop one more masala dosa on there", {"masala-dosa": 3},
     ("ADD", [("add", "masala-dosa", 1, 1)], "high")),
    ({"idli": 3}, "add one idli please", {"idli": 4}, ("ADD", [("add", "idli", 1, 1)], "high")),
    ({"filter-coffee": 1, "idli": 2}, "another filter coffee", {"filter-coffee": 2, "idli": 2},
     ("ADD", [("add", "filter-coffee", 1, 2)], "high")),
    ({"masala-dosa": 1}, "add two more masala dosas", {"masala-dosa": 3}, ("ADD", [("add", "masala-dosa", 2, 2)], "high")),
    ({"plain-dosa": 2}, "could you add an extra plain dosa", {"plain-dosa": 3},
     ("ADD", [("set", "plain-dosa", 1, 1)], "medium")),
    ({"idli": 2}, "increase the idlis by two", {"idli": 4}, ("CHANGE_QTY", [("set", "idli", 2, 2)], "high")),
    # Relative removals
    ({"filter-coffee": 3}, "remove one filter coffee", {"filter-coffee": 2},
     ("REMOVE", [("set", "filter-coffee", 1, 1)], "high")),
    ({"masala-dosa": 4, "idli": 1}, "take out two masala dosas", {"masala-dosa": 2, "idli": 1},
     ("REMOVE", [("remove", "masala-dosa", 2, 2)], "high")),
    ({"idli": 5}, "reduce the idlis by three", {"idli": 2}, ("CHANGE_QTY", [("set", "idli", 3, 3)], "high")),
    ({"filter-coffee": 2, "masala-dosa": 1}, "drop one coffee", {"filter-coffee": 1, "masala-dosa": 1},
     ("REMOVE", [("remove", "filter-coffee", 1, 1)], "medium")),
    # Absolute quantities
    ({"masala-dosa": 3}, "make it one masala dosa", {"masala-dosa": 1},
     ("CHANGE_QTY", [("set", "masala-dosa", 1, 1)], "high")),
    ({"idli": 1}, "make that four idlis", {"idli": 4}, ("CHANGE_QTY", [("add", "idli", 4, 4)], "high")),
    ({"filter-coffee": 5}, "change the coffee to two", {"filter-coffee": 2},
     ("CHANGE_QTY", [("set", "filter-coffee", 2, 2)], "high")),
    ({"plain-dosa": 1}, "set the plain dosa to three", {"plain-dosa": 3},
     ("CHANGE_QTY", [("set", "plain-dosa", 3, 3)], "high")),
    # Compound
    ({"masala-dosa": 2, "filter-coffee": 2}, "Remove one coffee and add one masala dosa",
     {"masala-dosa": 3, "filter-coffee": 1},
     ("ADD", [("set", "filter-coffee", 1, 1), ("add", "masala-dosa", 1, 1)], "high")),
    ({"idli": 1, "filter-coffee": 1}, "add one idli and one more coffee", {"idli": 2, "filter-coffee": 2},
     ("ADD", [("add", "idli", 1, 1), ("add", "filter-coffee", 1, 1)], "high")),
    ({"masala-dosa": 3, "filter-coffee": 2}, "remove two masala dosas and add a filter coffee",
     {"masala-dosa": 1, "filter-coffee": 3},
     ("REMOVE", [("remove", "masala-dosa", 2, 1), ("add", "filter-coffee", 1, 1)], "medium")),
    ({"idli": 2, "plain-dosa": 2}, "make the idlis three and remove one plain dosa", {"idli": 3, "plain-dosa": 1},
     ("CHANGE_QTY", [("set", "idli", 3, 3), ("remove", "plain-dosa", 1, 1)], "high")),
    # Contextual and ambiguous
    ({"idli": 2, "filter-coffee": 1}, "remove one item", ASK, ("REMOVE", [("remove", "idli", 1, 1)], "high")),
    ({"idli": 3}, "remove one item", {"idli": 2}, ("REMOVE", [("remove", "idli", 1, 2)], "high")),
    ({"masala-dosa": 2, "plain-dosa": 2}, "remove one dosa", ASK,
     ("REMOVE", [("remove", "masala-dosa", 1, 1)], "medium")),
    # Negative instructions
    ({"masala-dosa": 2}, "don't add any more dosas", {"masala-dosa": 2}, ("NONE", [], "high")),
    ({"filter-coffee": 2}, "no, keep the coffees as they are", {"filter-coffee": 2}, ("NONE", [], "high")),
    # Regional
    ({"masala-dosa": 2}, "एक और मसाला डोसा जोड़ दो", {"masala-dosa": 3}, ("ADD", [("add", "masala-dosa", 1, 1)], "high")),
    ({"idli": 1}, "ಇನ್ನೊಂದು ಇಡ್ಲಿ ಸೇರಿಸಿ", {"idli": 2}, ("ADD", [("add", "idli", 1, 1)], "high")),
]


def advice(said, intent, actions, confidence):
    return {"language": "en-IN", "english": said, "intent": intent, "mention_only": False,
            "dishes": sorted({a[1] for a in actions}), "negated": [],
            "actions": [{"op": op, "item": item, "quantity": q, "preparation": "", "replaces": None, "total_after": t}
                        for op, item, q, t in actions],
            "preferences": {k: None for k in ("portion", "spice", "vegetarian", "budget_rupees", "budget_scope",
                                              "party_size", "pair_with", "split_spice", "category")},
            "clarification": "", "confidence": confidence}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default=str(Path(__file__).resolve().parents[1] / "backend"))
    parser.add_argument("--json")
    args = parser.parse_args()
    sys.path.insert(0, args.backend)
    import httpx
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient

    scripted = {}

    def chat(request):
        body = json.loads(request.content)
        if "Rewrite the waiter" in body["messages"][0]["content"]:
            return httpx.Response(200, json={"choices": [{"message": {"content": "{\"text\": \"\"}"}}],
                                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        said = json.loads(body["messages"][1]["content"])["customer_said"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(scripted[said])}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    results = {}
    for path in ("local", "enhanced"):
        folder = Path(tempfile.mkdtemp())
        settings = replace(Settings(), database=folder / "q.db", frontend=folder / "dist", provider="disabled")
        advisor = None
        if path == "enhanced":
            settings = replace(settings, sarvam_key="sk_eval_not_real", intelligence="enhanced", natural_replies=False,
                               sarvam_budget_rupees=1000)
            advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
        rows = []
        with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
            for start, said, expected, reading in CASES:
                scripted[said] = advice(said, *reading)
                sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
                for item, quantity in start.items():
                    client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
                reply = client.post("/api/v1/conversations/message",
                                    json={"session_id": sid, "text": said, "language": "auto"}).json()
                stored = {l["item_id"]: l["quantity"] for l in client.get(f"/api/v1/sessions/{sid}/cart").json()["items"]}
                asked = stored == start and ("?" in reply.get("assistant_message", "")
                                             or reply.get("conversation_state") == "CLARIFICATION_REQUIRED")
                if expected == ASK:
                    verdict = "correct_question" if asked else "unchanged" if stored == start else "wrong_change"
                elif stored == expected:
                    verdict = "correct"
                elif asked:
                    verdict = "unnecessary_question"
                elif stored == start:
                    verdict = "unchanged"
                else:
                    verdict = "wrong_change"
                rows.append({"start": start, "said": said, "expected": expected, "stored": stored, "verdict": verdict,
                             "reply": reply.get("assistant_message")})
        results[path] = rows
        definite = [r for r in rows if r["expected"] != ASK]
        tally = {v: sum(r["verdict"] == v for r in rows) for v in
                 ("correct", "correct_question", "unnecessary_question", "unchanged", "wrong_change")}
        print(f"{path}: {len(rows)} cases | correct {tally['correct']}/{len(definite)} definite"
              f" | correct questions {tally['correct_question']}/{len(rows) - len(definite)}"
              f" | unnecessary questions {tally['unnecessary_question']}/{len(definite)}"
              f" | unchanged {tally['unchanged']} | WRONG CHANGES {tally['wrong_change']}")
        for r in rows:
            if r["verdict"] not in {"correct", "correct_question"}:
                print(f"   {r['verdict']:<21} {r['start']} {r['said']!r} -> {r['stored']} | {r['reply']}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
