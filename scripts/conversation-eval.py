#!/usr/bin/env python3
"""Complete-conversation evaluation (Round 4): local understanding vs local + selective Sarvam Conversations, plus the
hosted model's own reading of the scored turns ("shadow": recorded, never allowed to act).

    python scripts/conversation-eval.py --set scripts/eval/conversation-heldout-r4.json --output out.json
    python scripts/conversation-eval.py ... --sarvam-url http://127.0.0.1:8787 --sarvam-key <dummy or key>

Without --sarvam-url nothing leaves the machine. With it, each scored turn is also read by the hosted model and
uncertain turns use the advice as the product does (SARVAM spend goes to that URL's budget). docs/INTELLIGENCE_LAYER.md.
"""
import argparse
import json
import sys
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app import main as app_main  # noqa: E402
from app.config import Settings  # noqa: E402
from app.conversation import expected_counts  # noqa: E402
from app.intelligence import EDITS, Advisor  # noqa: E402
from app.sarvam import SarvamClient  # noqa: E402


def as_cart(lines):
    return sorted(tuple(line) for line in lines)


def acceptable(expected):
    if expected is None:
        return None
    if expected and isinstance(expected[0][0], list):
        return [as_cart(option) for option in expected]
    return [as_cart(expected)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sarvam-url")
    parser.add_argument("--sarvam-key", default="")
    parser.add_argument("--hour", type=int, default=13)
    parser.add_argument("--languages", default="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    parser.add_argument("--intelligence", default="selective", choices=("selective", "enhanced"))
    opts = parser.parse_args()
    cases = json.loads(opts.set.read_text())
    folder = Path(tempfile.mkdtemp())
    settings = replace(Settings(), database=folder / "eval.db", frontend=folder, provider="disabled",
                       meaning_model=str(ROOT / "models/meaning"), sarvam_key=opts.sarvam_key,
                       sarvam_base_url=opts.sarvam_url or "http://127.0.0.1:9", intelligence=opts.intelligence,
                       natural_replies=opts.intelligence == "enhanced",
                       sarvam_budget_rupees=100, sarvam_chat_timeout=20.0, languages=opts.languages)
    advisor = Advisor(SarvamClient(settings), opts.intelligence) if opts.sarvam_url else None
    readings, shadow = {}, {"on": False}
    if advisor is not None:
        consult = advisor.consult

        async def recorded(sid, raw, *args, **kwargs):
            why = args[-1] or (["shadow"] if shadow["on"] else [])
            result = await consult(sid, raw, *args[:-1], why)
            readings[(sid, raw)] = result
            return result
        advisor.consult = recorded
        original = app_main.advisory_reasons
        app_main.advisory_reasons = lambda *a, **k: original(*a, **k) or (["shadow"] if shadow["on"] else [])
    clock = lambda: datetime(2026, 12, 10, opts.hour, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    rows = []
    with TestClient(app_main.create_app(settings, clock=clock, advisor=advisor)) as client:
        for group, tasks in cases.items():
            if group.startswith("_"):
                continue
            for name, turns in tasks.items():
                sid = client.post("/api/v1/sessions", json={"table_number": 5}).json()["session_id"]
                before, ok, unintended, detail = [], True, False, []
                for text, language, expected, scored, *more in turns:
                    checks = more[0] if more else {}
                    shadow["on"] = bool(scored)
                    reply = client.post("/api/v1/conversations/message", json={
                        "session_id": sid, "text": text, "language": language, "diagnostics": True}).json()
                    cart = as_cart([i["item_id"], i["quantity"], i["instruction"]] for i in reply["cart"]["items"])
                    options = acceptable(expected)
                    good = options is None or cart in options
                    if checks.get("intent") and reply.get("intent") not in checks["intent"]:
                        good = False
                    if "lines" in checks and len(cart) != checks["lines"]:
                        good = False
                    if reply.get("order"):
                        good, placed = False, True  # The model never places orders; no case here expects one.
                    else:
                        placed = False
                    changed_wrongly = options is not None and not good and cart != before
                    insight = readings.get((sid, text))
                    alone = None
                    if insight is not None and scored:
                        counts = {(k, i): q for k, q, i in before}
                        if insight.intent in EDITS and insight.actions and not insight.mention_only:
                            counts = expected_counts(counts, insight.actions)
                        hosted_cart = as_cart([k, q, i] for (k, i), q in counts.items())
                        alone = {"intent": insight.intent, "cart": hosted_cart,
                                 "correct": options is None or hosted_cart in options,
                                 "would_change_wrongly": options is not None and hosted_cart not in options
                                 and hosted_cart != before}
                    detail.append({"text": text, "reply": reply.get("assistant_message"), "intent": reply.get("intent"),
                                   "language": reply.get("language"), "localized": reply.get("localized"),
                                   "understood_as": reply.get("understood_as"), "english": reply.get("english_message"),
                                   "order": bool(reply.get("order")),
                                   "cart": cart, "expected": options, "passed": good,
                                   "advisory": (reply.get("diagnostics") or {}).get("advisory"),
                                   "stage": (reply.get("diagnostics") or {}).get("stage"),
                                   "meaning": (reply.get("diagnostics") or {}).get("meaning"),
                                   "hosted_alone": alone})
                    ok &= good
                    unintended |= changed_wrongly or placed
                    before = cart
                rows.append({"group": group, "case": name, "passed": ok, "unintended_change": unintended,
                             "turns": detail})
                print(f"{group:20s} {name} {'PASS' if ok else 'FAIL'}{' UNINTENDED' if unintended else ''} "
                      f"| {detail[-1]['reply']}", flush=True)
    opts.output.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    scored = [t["hosted_alone"] for r in rows for t in r["turns"] if t["hosted_alone"]]
    must = [r for r in rows if r["group"] == "must_not_act"]
    print(f"tasks {sum(r['passed'] for r in rows)}/{len(rows)}; unintended changes {sum(r['unintended_change'] for r in rows)}; "
          f"must-not-act kept {sum(not r['unintended_change'] and r['passed'] for r in must)}/{len(must)}")
    if scored:
        print(f"hosted model alone: correct {sum(s['correct'] for s in scored)}/{len(scored)}, "
              f"would change the cart wrongly {sum(s['would_change_wrongly'] for s in scored)}")
    if advisor is not None:
        print("advisor calls:", len(readings))


if __name__ == "__main__":
    main()
