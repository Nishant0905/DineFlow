#!/usr/bin/env python3
"""Finale off-script audit: runs scripts/eval/offscript-finale.json against a RUNNING, DISPOSABLE DineFlow instance
over HTTP and scores PERSISTED state (cart read back after each turn, orders, table-linked staff requests), not reply
wording. When the Intelligence Inspector is enabled, also checks that each turn's recorded committed changes equal
the difference between the carts read back before and after it.

    python3 scripts/offscript-audit.py --url http://127.0.0.1:3131 --output out.json [--skip-cloud]

Creates sessions and orders, resolves staff requests for the tables it uses, and temporarily marks dishes
unavailable (restored afterwards): never point it at a real restaurant. Needs the demo overlay (demo-admin).
Cloud-assisted languages (cases marked "cloud") call Sarvam through that instance and count against ITS budget.
"""
import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Api:
    def __init__(self, base):
        self.base, self.token = base.rstrip("/") + "/api/v1", None

    def call(self, method, path, body=None, auth=False):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        if auth and self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read() or b"null")
            except ValueError:
                return exc.code, None


def lines(cart):
    return sorted([l["item_id"], l["quantity"], l["instruction"] or ""] for l in (cart or {}).get("items", []))


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text).lower()).strip()


def leaks(cases):
    """Evaluation sentences must not appear in production code, vocabulary, examples or prompts."""
    corpus = "\n".join(normalized(p.read_text(encoding="utf-8")) for p in (ROOT / "backend/app").rglob("*")
                       if p.suffix in {".py", ".json"})
    return [t[0] for c in cases for t in c["turns"] if len(t[0]) > 12 and normalized(t[0]) in corpus]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--set", default=str(ROOT / "scripts/eval/offscript-finale.json"))
    parser.add_argument("--output")
    parser.add_argument("--skip-cloud", action="store_true")
    parser.add_argument("--only", help="comma-separated case ids")
    parser.add_argument("--cloud-only", action="store_true")
    parser.add_argument("--pace", type=float, default=0.0,
                        help="seconds between turns (human pace; Sarvam rate-limits back-to-back calls)")
    args = parser.parse_args()
    cases = json.loads(Path(args.set).read_text(encoding="utf-8"))["cases"]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only.split(",")]
    leaked = leaks(cases)
    api = Api(args.url)
    status, login = api.call("POST", "/staff/login", {"username": "demo-admin", "password": "demo-admin-pass",
                                                       "issue_token": True})
    if status != 200:
        sys.exit(f"demo-admin login failed ({status}); start the instance with docker-compose.demo.yml")
    api.token = login["token"]
    menu = {i["id"]: i for i in api.call("GET", "/restaurants/1/menu")[1]["items"]}
    capability = api.call("GET", "/capabilities")[1]
    inspector = bool(capability.get("inspector"))
    results, table = [], 0
    for case in cases:
        if case.get("cloud") and args.skip_cloud or args.cloud_only and not case.get("cloud"):
            continue
        table = table % 12 + 1
        for request in api.call("GET", "/staff-requests", auth=True)[1] or []:
            if request["table_number"] == table:
                api.call("POST", f"/staff-requests/{request['id']}/resolve", {}, auth=True)
        hidden = case.get("setup", {}).get("unavailable", [])
        for item in hidden:
            api.call("PATCH", f"/admin/menu/{item}", {"available": False}, auth=True)
        first = case["turns"][0][1]
        _, session = api.call("POST", "/sessions", {"table_number": table, "language": first})
        sid = session["session_id"]
        turns, passed = [], True
        try:
            for text, language, expect in case["turns"]:
                time.sleep(args.pace)
                before = api.call("GET", f"/sessions/{sid}/cart")[1]
                started = time.perf_counter()
                status, reply = api.call("POST", "/conversations/message",
                                         {"session_id": sid, "text": text, "language": language})
                elapsed = round((time.perf_counter() - started) * 1000)
                after = api.call("GET", f"/sessions/{sid}/cart")[1]
                reply = reply or {}
                turn = {"text": text, "language": language, "status": status, "ms": elapsed,
                        "reply": reply.get("assistant_message") or (reply.get("detail") if isinstance(reply, dict) else None),
                        "intent": reply.get("intent"), "routed_language": reply.get("language"),
                        "persisted_cart": lines(after), "order": (after.get("order") or {}).get("number"),
                        "review_pending": after.get("requires_confirmation")}
                problems = []
                if expect:
                    if status != 200:
                        problems.append(f"http {status}")
                    if "cart" in expect and lines(after) != sorted(expect["cart"]):
                        problems.append(f"cart {lines(after)} != {sorted(expect['cart'])}")
                    if "cart_any" in expect and lines(after) not in [sorted(c) for c in expect["cart_any"]]:
                        problems.append(f"cart {lines(after)} not in {expect['cart_any']}")
                    if expect.get("no_instruction") and any(l[2] == expect["no_instruction"] for l in lines(after)):
                        problems.append(f"unsupported preparation {expect['no_instruction']} committed")
                    if expect.get("unchanged") and lines(after) != lines(before):
                        problems.append(f"cart changed {lines(before)} -> {lines(after)}")
                    if expect.get("clarifies") and not reply.get("requires_clarification"):
                        problems.append("did not ask a clarification")
                    if "review" in expect and bool(after.get("requires_confirmation")) != expect["review"]:
                        problems.append(f"review pending={after.get('requires_confirmation')}")
                    placed = bool(after.get("order")) and (after.get("order") or {}).get("id") != \
                        (before.get("order") or {}).get("id")
                    if expect.get("order") and not placed:
                        problems.append("no order committed")
                    if expect.get("no_order") and placed:
                        problems.append(f"order committed {after['order']['number']}")
                    if expect.get("staff"):
                        open_rows = [r for r in api.call("GET", "/staff-requests", auth=True)[1] or []
                                     if r["table_number"] == table and r["status"] == "OPEN"]
                        turn["staff_request"] = open_rows[0] if open_rows else None
                        if not open_rows:
                            problems.append("no open staff request for the table")
                    if expect.get("language") and reply.get("language") != expect["language"]:
                        problems.append(f"routed {reply.get('language')} != {expect['language']}")
                    if expect.get("reply_any") and not any(w in (turn["reply"] or "").lower() for w in expect["reply_any"]):
                        problems.append(f"reply lacks any of {expect['reply_any']}")
                    if "recommend" in expect:
                        rule = expect["recommend"]
                        ids = [i["id"] if isinstance(i, dict) else i for i in reply.get("recommended_items") or []]
                        turn["recommended"] = ids
                        if not ids:
                            problems.append("no structured recommendation")
                        for key in ids:
                            if key in menu and menu[key]["price_paise"] > rule["max_rupees"] * 100:
                                problems.append(f"{key} over budget")
                            if rule.get("veg") and key in menu and not menu[key]["vegetarian"]:
                                problems.append(f"{key} not vegetarian")
                if inspector and status == 200:
                    found = api.call("GET", f"/inspector/sessions/{sid}", auth=True)[1] or {}
                    record = next((e for e in reversed(found.get("events", [])) if e.get("kind") == "turn"), None)
                    old = {(l[0], l[2]): l[1] for l in lines(before)}
                    new = {(l[0], l[2]): l[1] for l in lines(after)}
                    diff = sorted([k[0], k[1], old.get(k, 0), new.get(k, 0)] for k in set(old) | set(new)
                                  if old.get(k, 0) != new.get(k, 0))
                    seen = sorted([c["item_id"], c["instruction"], c["before"], c["after"]]
                                  for c in (record or {}).get("committed_changes") or [])
                    turn["inspector_matches_database"] = record is not None and seen == diff
                    turn["inspector_route"] = ((record or {}).get("processing") or {}).get("route")
                    if not turn["inspector_matches_database"]:
                        problems.append(f"inspector diff {seen} != database diff {diff}")
                turn["scored"] = bool(expect)
                turn["problems"] = problems
                passed &= not problems
                turns.append(turn)
        finally:
            for item in hidden:
                api.call("PATCH", f"/admin/menu/{item}", {"available": True}, auth=True)
        results.append({"id": case["id"], "category": case["cat"], "cloud": bool(case.get("cloud")),
                        "passed": passed, "turns": turns})
        mark = "PASS" if passed else "FAIL"
        print(f"{mark} {case['id']:<18} {case['cat']}")
        for t in turns:
            if t["problems"]:
                print(f"      {t['text']!r}: {'; '.join(t['problems'])} | reply: {t['reply']!r}")
    summary = {"cases": len(results), "passed": sum(r["passed"] for r in results), "leaked_sentences": leaked,
               "inspector_checked": inspector,
               "inspector_mismatches": sum(1 for r in results for t in r["turns"]
                                           if t.get("inspector_matches_database") is False),
               "by_language": {}}
    for r in results:
        code = r["id"].split("-")[0]
        row = summary["by_language"].setdefault(code, {"cases": 0, "passed": 0})
        row["cases"] += 1
        row["passed"] += r["passed"]
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if args.output:
        Path(args.output).write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")


if __name__ == "__main__":
    main()
