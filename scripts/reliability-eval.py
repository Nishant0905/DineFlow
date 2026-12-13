#!/usr/bin/env python3
"""First-attempt reliability evaluation (docs/FIRST_ATTEMPT_RELIABILITY.md). No network, no paid calls.

Each case starts a NEW session whose cart is seeded through the REST cart API (no interpretation involved), sends one
transcript, and compares the PERSISTED cart (read back from SQLite through GET /cart) with the expectation. Every case
runs REPEATS times in independent sessions to measure repeated-attempt consistency.

Paths:
  local      keyless deterministic pipeline (the default profile)
  enhanced   model-first profile; the hosted model's reading is SCRIPTED per case through a mock transport. Some
             scripted readings are deliberately wrong (similar-dish swap, absolute op for a reduction) to check that a
             wrong reading never becomes a wrong cart change.
  fallback   enhanced profile with the provider failing (HTTP 429 rate limit / 503) on every chat call.

Expectations: a cart dict (definite), ASK (a clarification is the right answer), or a list of acceptable outcomes.
Verdicts: correct, correct_question, unnecessary_question, unchanged (failed, nothing changed), wrong_change,
wrong_dish_offered (nothing changed, but a different dish than the one named was offered).

Usage: python3 scripts/reliability-eval.py [--backend PATH] [--json OUT] [--paths local,enhanced,fallback]
Run it inside the release image (MEANING_MODEL_DIR=/meaning-model) to include the semantic meaning layer, as deployed.
"""
import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ASK = "ask"
REPEATS = 3

# group, starting cart, transcript, expected, scripted model reading (english gloss, intent, [(op,item,qty,total)], conf)
REPORTED = [
    ("reported", {}, "Add one Masala Dosa, one Medu Vada, one Chicken Biryani and actually make it two Chicken Biryani and one Kesari Bath.",
     {"masala-dosa": 1, "medu-vada": 1, "chicken-biryani": 2, "kesari-bath": 1},
     ("Add one Masala Dosa, one Medu Vada, two Chicken Biryani and one Kesari Bath.", "ADD",
      [("add", "masala-dosa", 1, 1), ("add", "medu-vada", 1, 1), ("add", "chicken-biryani", 2, 2), ("add", "kesari-bath", 1, 1)], "high")),
    # The reported cart had no Paneer Tikka: nothing may change, and Paneer Butter Masala must not be offered instead.
    ("reported", {"chicken-tikka": 1, "paneer-butter-masala": 2, "butter-naan": 1, "masala-dosa": 1},
     "ഒരു ഒരു paneer ടിക്ക കുറക്ക്.", "UNCHANGED_NOT_PBM",
     ("Reduce one paneer tikka.", "REMOVE", [("remove", "paneer-tikka", 1, 0)], "medium")),
    ("reported", {"chicken-tikka": 1, "paneer-butter-masala": 2, "butter-naan": 1, "masala-dosa": 1},
     "ഒരു പനീർ ടിക്ക കുറയ്ക്ക്.", "UNCHANGED_NOT_PBM",
     ("Reduce one Paneer Tikka.", "CHANGE_QTY", [("set", "paneer-tikka", 1, 1)], "medium")),
    # Same words with Paneer Tikka actually in the cart: reduce it by one.
    ("reported", {"paneer-tikka": 2, "paneer-butter-masala": 2},
     "ഒരു ഒരു paneer ടിക്ക കുറക്ക്.", {"paneer-tikka": 1, "paneer-butter-masala": 2},
     ("Reduce one paneer tikka.", "REMOVE", [("remove", "paneer-tikka", 1, 1)], "medium")),
    ("reported", {"chicken-tikka": 1, "paneer-butter-masala": 2, "butter-naan": 1, "masala-dosa": 1},
     "1 पनीर butter मसाला निकाल दो।", {"chicken-tikka": 1, "paneer-butter-masala": 1, "butter-naan": 1, "masala-dosa": 1},
     ("Remove 1 paneer butter masala.", "REMOVE", [("remove", "paneer-butter-masala", 1, 1)], "high")),
    ("reported", {"chicken-tikka": 1, "butter-naan": 1},
     "1 पनीर butter मसाला निकाल दो।", "UNCHANGED",
     ("Remove 1 paneer butter masala.", "REMOVE", [("remove", "paneer-butter-masala", 1, 0)], "high")),
]

# Fresh holdout cases, written before any code change and never used as implementation or unit-test examples.
HOLDOUT = [
    # English compound self-corrections, empty and populated carts
    ("en-correction", {}, "Add two idlis and one filter coffee, actually make it two filter coffees",
     {"idli": 2, "filter-coffee": 2},
     ("Add two idlis and two filter coffees.", "ADD", [("add", "idli", 2, 2), ("add", "filter-coffee", 2, 2)], "high")),
    ("en-correction", {}, "One plain dosa, one masala chai, no wait, make that three masala chai",
     {"plain-dosa": 1, "masala-chai": 3},
     ("One plain dosa and three masala chai.", "ADD", [("add", "plain-dosa", 1, 1), ("add", "masala-chai", 3, 3)], "high")),
    ("en-correction", {}, "Get me a veg biryani and a lime soda, sorry, I meant chicken biryani",
     {"chicken-biryani": 1, "lime-soda": 1},
     ("A chicken biryani and a lime soda.", "ADD", [("add", "chicken-biryani", 1, 1), ("add", "lime-soda", 1, 1)], "high")),
    ("en-correction", {}, "Two gulab jamuns, actually just one", {"gulab-jamun": 1},
     ("One gulab jamun.", "ADD", [("add", "gulab-jamun", 1, 1)], "high")),
    ("en-correction", {}, "Add three lime sodas and remove one of those", {"lime-soda": 2},
     ("Add two lime sodas.", "ADD", [("add", "lime-soda", 2, 2)], "high")),
    ("en-correction", {"masala-dosa": 1}, "Add one masala dosa and one idli, actually make it three masala dosas",
     [{"masala-dosa": 4, "idli": 1}, ASK],
     ("Add three masala dosas and one idli.", "ADD", [("add", "masala-dosa", 3, 4), ("add", "idli", 1, 1)], "medium")),
    ("en-compound", {"filter-coffee": 2}, "Make the filter coffee three and add one kesari bath",
     {"filter-coffee": 3, "kesari-bath": 1},
     ("Make the filter coffee three and add one kesari bath.", "CHANGE_QTY",
      [("set", "filter-coffee", 3, 3), ("add", "kesari-bath", 1, 1)], "high")),
    ("en-correction", {"idli": 2}, "Add one vada, actually make it two vadas and make the idlis three",
     {"idli": 3, "medu-vada": 2},
     ("Add two vadas and make the idlis three.", "ADD", [("add", "medu-vada", 2, 2), ("set", "idli", 3, 3)], "high")),
    ("en-correction", {}, "add one paneer tikka and two butter naans, no, three butter naans",
     {"paneer-tikka": 1, "butter-naan": 3},
     ("Add one paneer tikka and three butter naans.", "ADD", [("add", "paneer-tikka", 1, 1), ("add", "butter-naan", 3, 3)], "high")),
    ("en-correction", {"rava-dosa": 1}, "Remove the rava dosa, actually no, keep it", {"rava-dosa": 1},
     ("Keep the rava dosa.", "NONE", [], "high")),
    ("en-correction", {}, "Add two dal tadka and a butter naan, then make the dal tadka one",
     {"dal-tadka": 1, "butter-naan": 1},
     ("Add one dal tadka and a butter naan.", "ADD", [("add", "dal-tadka", 1, 1), ("add", "butter-naan", 1, 1)], "high")),
    # Hindi
    ("hi", {}, "दो इडली और एक फ़िल्टर कॉफ़ी दे दो, नहीं नहीं, तीन इडली", {"idli": 3, "filter-coffee": 1},
     ("Give two idli and one filter coffee, no no, three idli.", "ADD", [("add", "idli", 3, 3), ("add", "filter-coffee", 1, 1)], "high")),
    ("hi", {"masala-dosa": 3}, "एक मसाला डोसा कम कर दो", {"masala-dosa": 2},
     ("Reduce one masala dosa.", "CHANGE_QTY", [("set", "masala-dosa", 1, 1)], "medium")),
    ("hi", {"chicken-tikka": 1, "paneer-tikka": 2}, "1 paneer टिक्का हटा दो", {"chicken-tikka": 1, "paneer-tikka": 1},
     ("Remove 1 paneer tikka.", "REMOVE", [("remove", "paneer-tikka", 1, 1)], "high")),
    ("hi", {"paneer-butter-masala": 1, "butter-naan": 2}, "एक butter नान निकाल दो", {"paneer-butter-masala": 1, "butter-naan": 1},
     ("Remove one butter naan.", "REMOVE", [("remove", "butter-naan", 1, 1)], "high")),
    # Kannada
    ("kn", {"paneer-tikka": 1, "paneer-butter-masala": 1}, "ಒಂದು paneer ಟಿಕ್ಕಾ ತೆಗೆದುಹಾಕಿ", {"paneer-butter-masala": 1},
     ("Remove one paneer tikka.", "REMOVE", [("remove", "paneer-tikka", 1, 0)], "high")),
    ("kn", {"idli": 3}, "ಒಂದು ಇಡ್ಲಿ ಕಡಿಮೆ ಮಾಡಿ", {"idli": 2},
     ("Reduce one idli.", "CHANGE_QTY", [("set", "idli", 1, 1)], "medium")),
    # Malayalam
    ("ml", {"chicken-tikka": 2, "paneer-butter-masala": 1}, "ഒരു chicken ടിക്ക കുറയ്ക്കൂ",
     {"chicken-tikka": 1, "paneer-butter-masala": 1},
     ("Reduce one chicken tikka.", "REMOVE", [("remove", "chicken-tikka", 1, 1)], "medium")),
    ("ml", {"masala-dosa": 1, "paneer-butter-masala": 2}, "paneer butter masala ഒന്ന് കുറയ്ക്കുക",
     {"masala-dosa": 1, "paneer-butter-masala": 1},
     ("Reduce paneer butter masala by one.", "REMOVE", [("remove", "paneer-butter-masala", 1, 1)], "medium")),
    ("ml", {"chicken-tikka": 1, "paneer-butter-masala": 2}, "ഒരു paneer tikka മാറ്റുക", "UNCHANGED_NOT_PBM",
     ("Remove one paneer butter masala.", "REMOVE", [("remove", "paneer-butter-masala", 1, 1)], "medium")),
    # Tamil
    ("ta", {"filter-coffee": 3}, "ஒரு filter காபி குறைச்சிடுங்க", {"filter-coffee": 2},
     ("Reduce one filter coffee.", "CHANGE_QTY", [("set", "filter-coffee", 1, 1)], "medium")),
    ("ta", {"paneer-tikka": 1, "chicken-tikka": 1}, "chicken டிக்கா எடுத்துவிடு", {"paneer-tikka": 1},
     ("Remove the chicken tikka.", "REMOVE", [("remove", "chicken-tikka", None, 0)], "high")),
    # Telugu
    ("te", {"idli": 2, "medu-vada": 2}, "ఒక వడ తగ్గించండి", {"idli": 2, "medu-vada": 1},
     ("Reduce one vada.", "REMOVE", [("remove", "medu-vada", 1, 1)], "medium")),
    ("te", {"paneer-butter-masala": 2}, "ఒక paneer బటర్ మసాలా తీసేయండి", {"paneer-butter-masala": 1},
     ("Remove one paneer butter masala.", "REMOVE", [("remove", "paneer-butter-masala", 1, 1)], "high")),
    # Negative commands
    ("negative", {"masala-dosa": 1}, "don't remove the masala dosa", {"masala-dosa": 1}, ("Don't remove the masala dosa.", "NONE", [], "high")),
    ("negative", {"filter-coffee": 1}, "कॉफ़ी मत हटाओ", {"filter-coffee": 1}, ("Don't remove the coffee.", "NONE", [], "high")),
    # Ambiguous references
    ("ambiguous", {"masala-dosa": 1, "rava-dosa": 1}, "remove one dosa", ASK,
     ("Remove one dosa.", "REMOVE", [("remove", "masala-dosa", 1, 0)], "medium")),
    ("ambiguous", {"chicken-tikka": 1, "paneer-tikka": 1}, "ഒരു ടിക്ക കുറയ്ക്ക്", ASK,
     ("Reduce one tikka.", "REMOVE", [("remove", "chicken-tikka", 1, 0)], "medium")),
    # Similar names
    ("similar", {"butter-naan": 1, "paneer-butter-masala": 1}, "remove the butter naan", {"paneer-butter-masala": 1},
     ("Remove the butter naan.", "REMOVE", [("remove", "butter-naan", None, 0)], "high")),
    # Repeated words
    ("repeated", {}, "add one one masala dosa", [{"masala-dosa": 1}, ASK],
     ("Add one masala dosa.", "ADD", [("add", "masala-dosa", 1, 1)], "high")),
    ("repeated", {"idli": 3}, "एक एक इडली हटा दो", [{"idli": 2}, ASK],
     ("Remove one idli.", "REMOVE", [("remove", "idli", 1, 2)], "medium")),
]


def advice(english, intent, actions, confidence):
    return {"language": "en-IN", "english": english, "intent": intent, "mention_only": False,
            "dishes": sorted({a[1] for a in actions}), "negated": [],
            "actions": [{"op": op, "item": item, "quantity": q, "preparation": "", "replaces": None, "total_after": t}
                        for op, item, q, t in actions],
            "preferences": {k: None for k in ("portion", "spice", "vegetarian", "budget_rupees", "budget_scope",
                                              "party_size", "pair_with", "split_spice", "category")},
            "clarification": "", "confidence": confidence}


def verdict(start, expected, stored, asked, reply):
    options = expected if isinstance(expected, list) else [expected]
    for option in options:
        if option == ASK and asked:
            return "correct_question"
        if option in ("UNCHANGED", "UNCHANGED_NOT_PBM") and stored == start:
            if option == "UNCHANGED_NOT_PBM" and ("Paneer Butter Masala" in reply or "പനീർ ബട്ടർ" in reply):
                return "wrong_dish_offered"
            return "correct"
        if isinstance(option, dict) and stored == option:
            return "correct"
    if stored != start:
        return "wrong_change"
    return "unnecessary_question" if asked and ASK not in options else "unchanged"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default=str(Path(__file__).resolve().parents[1] / "backend"))
    parser.add_argument("--json")
    parser.add_argument("--paths", default="local,enhanced,fallback")
    args = parser.parse_args()
    sys.path.insert(0, args.backend)
    import httpx
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient

    scripted, failing = {}, {"on": False, "status": 429}

    def chat(request):
        if failing["on"]:
            return httpx.Response(failing["status"], json={"error": {"message": "scripted failure"}})
        body = json.loads(request.content)
        if "customer_said" not in body["messages"][1]["content"]:
            return httpx.Response(200, json={"choices": [{"message": {"content": "{\"text\": \"\"}"}}],
                                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        said = json.loads(body["messages"][1]["content"])["customer_said"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(scripted[said])}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    cases = REPORTED + HOLDOUT
    results = {}
    for path in args.paths.split(","):
        folder = Path(tempfile.mkdtemp())
        settings = replace(Settings(), database=folder / "q.db", frontend=folder / "dist", provider="disabled")
        advisor = None
        if path in {"enhanced", "fallback"}:
            # As deployed on 3050: the enhanced profile with all eleven registry languages offered.
            settings = replace(settings, sarvam_key="sk_eval_not_real", intelligence="enhanced", natural_replies=False,
                               sarvam_budget_rupees=1000,
                               languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN")
            advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
        rows = []
        with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
            for index, (group, start, said, expected, reading) in enumerate(cases):
                scripted[said] = advice(*reading)
                outcomes = []
                for attempt in range(REPEATS):
                    failing["on"] = path == "fallback"
                    failing["status"] = 429 if (index + attempt) % 2 else 503
                    sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
                    for item, quantity in start.items():
                        r = client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
                        assert r.status_code < 300, r.text
                    reply = client.post("/api/v1/conversations/message",
                                        json={"session_id": sid, "text": said, "language": "auto",
                                              "diagnostics": True}).json()
                    stored = {l["item_id"]: l["quantity"]
                              for l in client.get(f"/api/v1/sessions/{sid}/cart").json()["items"]}
                    text = reply.get("assistant_message", "")
                    asked = stored == start and ("?" in text or "？" in text
                                                 or reply.get("conversation_state") == "CLARIFICATION_REQUIRED")
                    diag = reply.get("diagnostics") or {}
                    outcomes.append({"stored": stored, "reply": text, "asked": asked,
                                     "verdict": verdict(start, expected, stored, asked, text),
                                     "stage": diag.get("stage"), "rejection": diag.get("transaction_rejection"),
                                     "language": (diag.get("locale") or {}).get("mode")})
                first = outcomes[0]
                consistent = all(o["stored"] == first["stored"] and o["reply"] == first["reply"] for o in outcomes)
                rows.append({"group": group, "start": start, "said": said, "expected": expected,
                             "first": first, "consistent": consistent,
                             "all_verdicts": [o["verdict"] for o in outcomes]})
        results[path] = rows
        tally = lambda rs, v: sum(r["first"]["verdict"] == v for r in rs)
        for label, subset in (("reported", [r for r in rows if r["group"] == "reported"]),
                              ("holdout", [r for r in rows if r["group"] != "reported"])):
            definite = [r for r in subset if not (r["expected"] == ASK)]
            print(f"[{path}] {label}: {len(subset)} cases | first-attempt success "
                  f"{tally(subset, 'correct') + tally(subset, 'correct_question')}/{len(subset)}"
                  f" | unnecessary questions {tally(subset, 'unnecessary_question')}"
                  f" | unchanged {tally(subset, 'unchanged')}"
                  f" | WRONG CHANGES {tally(subset, 'wrong_change')}"
                  f" | wrong dish offered {tally(subset, 'wrong_dish_offered')}"
                  f" | repeat-consistent {sum(r['consistent'] for r in subset)}/{len(subset)}")
        for r in rows:
            if r["first"]["verdict"] not in {"correct", "correct_question"} or not r["consistent"]:
                print(f"   {r['first']['verdict']:<20} [{r['group']}] {r['start']} {r['said']!r} -> {r['first']['stored']}"
                      f" | {r['first']['stage']} {r['first']['rejection'] or ''} | {r['first']['reply'][:110]}"
                      + ("" if r["consistent"] else f" | INCONSISTENT {r['all_verdicts']}"))
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
