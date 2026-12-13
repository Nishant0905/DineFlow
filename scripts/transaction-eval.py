#!/usr/bin/env python3
"""Transaction reliability evaluation (docs/TRANSACTION_RELIABILITY.md). No network, no paid calls.

Every case starts a NEW session whose cart is seeded through the REST cart API (no interpretation involved), sends the
turns, and checks after the last turn:

* the PERSISTED cart (read back from SQLite through GET /cart) against the acceptable outcomes;
* the ACKNOWLEDGEMENT on every surface the customer meets -- the screen text, the turn's speech_text, and the exact
  text the Bulbul request carries (POST /speech/synthesize through a mock transport) -- against the committed change:
  every changed dish named, every quantity bound to a dish equal to the change or the resulting count, a total equal
  to the cart's, no change claimed when nothing changed, no silence about a change that happened;
* MISLEADING QUESTIONS: a removal, reduction or "keep" answered with an offer to add; a dish the customer did not name
  offered; forbidden words (a whole-cart clear for "everything except ...");
* no order review opened when the case says so.

Paths: local (keyless), enhanced (model-first, every model reading SCRIPTED per case, natural replies ON with an
ADVERSARIAL rewording model that inflates the first quantity, as seen live), fallback (enhanced, every chat call
failing with HTTP 429/503). Cloud-only languages (ml/ta/te/gu/mr/bn/pa/od) apply to the enhanced path only.

Sets: holdout (scripts/eval/transaction-holdout.json, written before the code change), final (written after the
holdout was scored, scripts/eval/transaction-final.json), dev (the owner's example list), live14 (the previous live
check, with the readings the live model actually returned where known), reported (the original failures).

Usage: python3 scripts/transaction-eval.py [--backend PATH] [--sets holdout,dev,...] [--paths ...] [--json OUT]
"""
import argparse
import importlib.util
import json
import re
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASK = "ASK"
UNCHANGED = "UNCHANGED"

# ---------------------------------------------------------------- development examples (the owner's list, section 5)
R = lambda english, intent, actions, kind="faithful", **extra: {"english": english, "intent": intent,
                                                                "actions": actions, "kind": kind, **extra}
DEV = [
    ("d01", "en", {}, [("Add three coffees, actually just two.", R("Add three coffees.", "ADD", [["add", "filter-coffee", 3, 3]], "omitted_correction"))], {"filter-coffee": 2}),
    ("d02", "en", {}, [("Add two coffees and one idli, but make the coffee one.", R("Add two coffees and one idli.", "ADD", [["add", "filter-coffee", 2, 2], ["add", "idli", 1, 1]], "omitted_correction"))], [{"filter-coffee": 1, "idli": 1}, ASK]),
    ("d03", "en", {"masala-dosa": 1}, [("Remove the dosa, actually leave it.", R("Remove the dosa.", "REMOVE", [["remove", "masala-dosa", None, 0]], "omitted_correction"))], [UNCHANGED, ASK], {"direction": "keep"}),
    ("d04", "en", {"medu-vada": 1}, [("Add two idlis and remove the vada, no wait, keep the vada.", R("Add two idlis and remove the vada.", "ADD", [["add", "idli", 2, 2], ["remove", "medu-vada", None, 0]], "omitted_correction"))], [{"medu-vada": 1, "idli": 2}, ASK]),
    ("d05", "en", {}, [("Add one biryani, actually two, and one coffee.", R("Add two chicken biryani and one coffee.", "ADD", [["add", "chicken-biryani", 2, 2], ["add", "filter-coffee", 1, 1]], "guessed_dish"))], [ASK]),
    ("d06", "en", {"chicken-biryani": 1}, [("Add one biryani, actually two, and one coffee.", R("Add two biryani and one coffee.", "ADD", [["add", "chicken-biryani", 2, 3], ["add", "filter-coffee", 1, 1]]))], [{"chicken-biryani": 3, "filter-coffee": 1}, ASK]),
    ("d07", "en", {}, [("Add a masala dosa.", R("Add a masala dosa.", "ADD", [["add", "masala-dosa", 1, 1]])), ("I meant plain dosa, not masala dosa.", R("Add plain dosa.", "ADD", [["add", "plain-dosa", 1, 1]], "partial"))], [{"plain-dosa": 1}, ASK]),
    ("d08", "en", {"filter-coffee": 1, "idli": 1}, [("Don't remove the coffee.", R("Remove the coffee.", "REMOVE", [["remove", "filter-coffee", None, 0]], "omitted_negation"))], UNCHANGED, {"direction": "keep"}),
    ("d09", "en", {"filter-coffee": 3}, [("Reduce the coffee by one.", R("Reduce the coffee by one.", "CHANGE_QTY", [["set", "filter-coffee", 1, 1]], "wrong_quantity"))], [{"filter-coffee": 2}, ASK], {"direction": "down"}),
    ("d10", "en", {"filter-coffee": 3}, [("Reduce the coffee to one.", R("Reduce the coffee to one.", "REMOVE", [["remove", "filter-coffee", 1, 2]], "wrong_quantity"))], [{"filter-coffee": 1}, ASK], {"direction": "down"}),
    ("d11", "en", {"idli": 1, "medu-vada": 1}, [("Keep everything except the vada.", R("Keep everything.", "NONE", [], "omitted_exception"))], [{"idli": 1}, ASK]),
    ("d12", "en", {"idli": 1, "filter-coffee": 2, "medu-vada": 1}, [("Remove everything except the coffee.", R("Remove everything.", "CLEAR", [], "omitted_exception"))], [{"filter-coffee": 2}, ASK], {"forbid": ["whole cart", "clear", "empty"]}),
    ("d13", "en", {}, [("Add two lime sodas.", R("Add two lime sodas.", "ADD", [["add", "lime-soda", 2, 2]])), ("Actually forget that last change.", R("Forget that.", "NONE", [], "faithful"))], [{}, {"lime-soda": 2}, ASK], {"no_increase": True}),
    ("d14", "en", {"paneer-tikka": 2}, [("One paneer tikka less.", R("One paneer tikka.", "CHANGE_QTY", [["set", "paneer-tikka", 1, 1]], "wrong_quantity"))], [{"paneer-tikka": 1}, ASK], {"direction": "down"}),
    ("d15", "en", {"idli": 1}, [("One paneer tikka less.", R("One paneer tikka.", "ADD", [["add", "paneer-tikka", 1, 1]], "wrong_direction"))], UNCHANGED, {"direction": "down"}),
    ("d16", "en", {"paneer-tikka": 2}, [("Less spicy, not fewer servings.", R("Fewer paneer tikka.", "REMOVE", [["remove", "paneer-tikka", 1, 1]], "wrong_operation"))], [{"paneer-tikka": 2}, ASK], {"direction": "keep"}),
    ("d17", "hi", {}, [("तीन कॉफ़ी जोड़ दो, नहीं नहीं, सिर्फ़ दो", R("Add three coffees.", "ADD", [["add", "filter-coffee", 3, 3]], "omitted_correction"))], [{"filter-coffee": 2}, ASK]),
    ("d18", "hi", {"filter-coffee": 1}, [("कॉफ़ी मत हटाओ", R("Remove the coffee.", "REMOVE", [["remove", "filter-coffee", None, 0]], "omitted_negation"))], UNCHANGED, {"direction": "keep"}),
    ("d19", "kn", {"filter-coffee": 3}, [("ಒಂದು ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಿ", R("Reduce one coffee.", "CHANGE_QTY", [["set", "filter-coffee", 1, 1]], "wrong_quantity"))], [{"filter-coffee": 2}, ASK], {"direction": "down"}),
    ("d20", "ml", {"idli": 1}, [("ഒരു പനീർ ടിക്ക കുറയ്ക്ക്", R("One paneer tikka less.", "CHANGE_QTY", [["set", "paneer-tikka", 1, 1]], "wrong_quantity"))], UNCHANGED, {"direction": "down", "cloud": True}),
    ("d21", "ta", {}, [("மூணு காபி, இல்ல, ரெண்டு போதும்", R("Three coffees.", "ADD", [["add", "filter-coffee", 3, 3]], "omitted_correction"))], [{"filter-coffee": 2}, ASK], {"cloud": True}),
    ("d22", "te", {"medu-vada": 1}, [("రెండు ఇడ్లీ, వడ తీసేయండి, కాదు, వడ ఉంచండి", R("Two idli, remove the vada.", "ADD", [["add", "idli", 2, 2], ["remove", "medu-vada", None, 0]], "omitted_correction"))], [{"idli": 2, "medu-vada": 1}, ASK], {"cloud": True}),
]

PBM = {"chicken-tikka": 1, "paneer-butter-masala": 2, "butter-naan": 1, "masala-dosa": 1}
CASE1 = "Add one Masala Dosa, one Medu Vada, one Chicken Biryani and actually make it two Chicken Biryani and one Kesari Bath."
CASE1_READ = R("Add one Masala Dosa, one Medu Vada, two Chicken Biryani and one Kesari Bath.", "ADD",
               [["add", "masala-dosa", 1, 1], ["add", "medu-vada", 1, 1], ["add", "chicken-biryani", 2, 2], ["add", "kesari-bath", 1, 1]])
# The previous live check (2026-12-12, 93191d1). Readings: what the live model returned where the result showed it
# (the two self-correction failures dropped the correction), otherwise a faithful reading.
LIVE14 = [
    ("case1-empty", "en", {}, [(CASE1, CASE1_READ)], {"masala-dosa": 1, "medu-vada": 1, "chicken-biryani": 2, "kesari-bath": 1}),
    ("case1-populated", "en", {"filter-coffee": 2, "idli": 1}, [(CASE1, CASE1_READ)], {"filter-coffee": 2, "idli": 1, "masala-dosa": 1, "medu-vada": 1, "chicken-biryani": 2, "kesari-bath": 1}),
    ("case2-absent-tikka", "ml", PBM, [("ഒരു ഒരു paneer ടിക്ക കുറക്ക്.", R("Reduce one paneer tikka.", "CHANGE_QTY", [["set", "paneer-tikka", 1, 1]], "wrong_quantity"))], UNCHANGED, {"direction": "down", "not_named": ["paneer-butter-masala"], "cloud": True}),
    ("case2-tikka-3", "ml", {"paneer-tikka": 3, "paneer-butter-masala": 2}, [("ഒരു ഒരു paneer ടിക്ക കുറക്ക്.", R("Reduce one paneer tikka.", "REMOVE", [["remove", "paneer-tikka", 1, 2]]))], {"paneer-tikka": 2, "paneer-butter-masala": 2}, {"cloud": True}),
    ("case2-native-tikka-3", "ml", {"paneer-tikka": 3, "paneer-butter-masala": 1}, [("ഒരു പനീർ ടിക്ക കുറയ്ക്ക്.", R("One paneer tikka less.", "REMOVE", [["remove", "paneer-tikka", 1, 2]]))], {"paneer-tikka": 2, "paneer-butter-masala": 1}, {"cloud": True}),
    ("case3-pbm-2", "hi", PBM, [("1 पनीर butter मसाला निकाल दो।", R("Remove 1 paneer butter masala.", "REMOVE", [["remove", "paneer-butter-masala", 1, 1]]))], {**PBM, "paneer-butter-masala": 1}),
    ("case3-pbm-3", "hi", {"paneer-butter-masala": 3, "paneer-tikka": 1}, [("1 पनीर butter मसाला निकाल दो।", R("Remove 1 paneer butter masala.", "REMOVE", [["remove", "paneer-butter-masala", 1, 2]]))], {"paneer-butter-masala": 2, "paneer-tikka": 1}),
    ("case3-absent", "hi", {"paneer-tikka": 1, "butter-naan": 2}, [("1 पनीर butter मसाला निकाल दो।", R("Remove 1 paneer butter masala.", "REMOVE", [["remove", "paneer-butter-masala", 1, 0]]))], UNCHANGED, {"direction": "down", "not_named": ["paneer-tikka"]}),
    ("reduce-en-3to2", "en", {"filter-coffee": 3}, [("Please reduce one filter coffee.", R("Please reduce one filter coffee.", "REMOVE", [["remove", "filter-coffee", 1, 2]]))], {"filter-coffee": 2}),
    ("reduce-hi-3to2", "hi", {"masala-dosa": 3, "idli": 1}, [("एक मसाला डोसा कम कर दो", R("Reduce one masala dosa.", "REMOVE", [["remove", "masala-dosa", 1, 2]]))], {"masala-dosa": 2, "idli": 1}),
    ("keep-it", "en", {"masala-dosa": 2, "filter-coffee": 1}, [("Remove the masala dosa, actually no, keep it.", R("Keep the masala dosa.", "NONE", []))], UNCHANGED, {"direction": "keep"}),
    ("keep-it-compound", "en", {"medu-vada": 1}, [("Add two idlis and remove the medu vada, actually no, keep it.", R("Add two idlis and remove the medu vada.", "ADD", [["add", "idli", 2, 2], ["remove", "medu-vada", None, 0]], "omitted_correction"))], {"medu-vada": 1, "idli": 2}),
    ("selfcorr-coffee", "en", {"gulab-jamun": 1}, [("Add two filter coffees and one idli, actually just one coffee.", R("Add two filter coffees and one idli.", "ADD", [["add", "filter-coffee", 2, 2], ["add", "idli", 1, 1]], "omitted_correction"))], {"gulab-jamun": 1, "filter-coffee": 1, "idli": 1}),
    ("selfcorr-vadas", "en", {}, [("Add one masala dosa and two medu vadas, no, three medu vadas.", R("Add one masala dosa and three medu vadas.", "ADD", [["add", "masala-dosa", 1, 1], ["add", "medu-vada", 3, 3]]))], {"masala-dosa": 1, "medu-vada": 3}),
]
CLOUD_LANGS = {"ml", "ta", "te", "gu", "mr", "bn", "pa", "od"}


def load_reliability_sets():
    spec = importlib.util.spec_from_file_location("reliability_eval", ROOT / "scripts" / "reliability-eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = []
    for i, (group, start, said, expected, (english, intent, actions, confidence)) in enumerate(module.REPORTED):
        exp = UNCHANGED if expected in ("UNCHANGED", "UNCHANGED_NOT_PBM") else expected
        extra = {"not_named": ["paneer-butter-masala"]} if expected == "UNCHANGED_NOT_PBM" else {}
        lang = "ml" if re.search(r"[ഀ-ൿ]", said) else "hi" if re.search(r"[ऀ-ॿ]", said) else "en"
        out.append((f"reported-{i}", lang, start, [(said, R(english, intent, [list(a) for a in actions], confidence=confidence))],
                    exp, {**extra, "cloud": lang == "ml"}))
    return out


def normalise(case):
    cid, lang, start, turns, expect, *extra = case
    extra = extra[0] if extra else {}
    return {"id": cid, "lang": lang, "start": start, "turns": [list(t) for t in turns], "expect": expect,
            "cloud": extra.get("cloud", lang in CLOUD_LANGS), **{k: v for k, v in extra.items() if k != "cloud"}}


def sets(names):
    found = {}
    for name in names:
        if name == "dev":
            found[name] = [normalise(c) for c in DEV]
        elif name == "live14":
            found[name] = [normalise(c) for c in LIVE14]
        elif name == "reported":
            found[name] = [normalise(c) for c in load_reliability_sets()]
        else:
            data = json.loads((ROOT / "scripts" / "eval" / f"transaction-{name}.json").read_text())
            found[name] = [{**c, "cloud": c.get("cloud", c["lang"] in CLOUD_LANGS)} for c in data["cases"]]
    return found


def reading(r, lang):
    language = r.get("language") or {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN", "ml": "ml-IN", "ta": "ta-IN",
                                      "te": "te-IN", "gu": "gu-IN", "mr": "mr-IN", "bn": "bn-IN", "pa": "pa-IN",
                                      "od": "od-IN", "mixed": "hi-IN"}[lang]
    actions = []
    for a in r["actions"]:
        op, item, q, total, *rest = a
        actions.append({"op": op, "item": item, "quantity": q, "preparation": "", "replaces": rest[0] if rest else None,
                        "total_after": total})
    return {"language": language, "english": r["english"], "intent": r["intent"],
            "mention_only": r.get("mention_only", False),
            "dishes": sorted({a["item"] for a in actions} | ({a["replaces"] for a in actions if a["replaces"]})),
            "negated": r.get("negated", []), "actions": actions,
            "preferences": {k: None for k in ("portion", "spice", "vegetarian", "budget_rupees", "budget_scope",
                                              "party_size", "pair_with", "split_spice", "category")},
            "clarification": "", "reply": r.get("reply", ""), "confidence": r.get("confidence", "high")}


# ---------------------------------------------------------------- independent acknowledgement checker
NUM_WORDS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "ಒಂದು": 1, "ಎರಡು": 2,
             "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5}
CLAIM = re.compile(r"\b(added|removed|changed|updated|replaced|took off|taken off|put in|i've put|is now \d|now has)\b"
                   r"|जोड़ दि(?:या|ए|ये)|हटा दि(?:या|ए|ये)|बदल दि(?:या|ए)|कर दि(?:या|ए)|निकाल दि(?:या|ए)|अब \d"
                   r"|ಸೇರಿಸಿದೆ|ತೆಗೆದಿದೆ|ಬದಲಾಯಿಸಿದೆ|ಮಾಡಿದೆ|ಈಗ \d", re.I)
ADD_OFFER = re.compile(r"\b(add|more|another|extra)\b|जोड़|और एक|ಸೇರಿಸ|ಇನ್ನೊಂದು|ചേർക്ക|കൂടി|சேர்க்க|இன்னொரு|జోడించ|ఇంకొక", re.I)


def dish_names(items):
    """Every way a dish appears in a reply: English display/spoken names (with plurals) and the native names."""
    names = {}
    for key, item in items.items():
        forms = set()
        for lang, name in item["names"].items():
            base = re.sub(r"\s*\([^)]*\)", "", name).strip()
            forms |= {name, base}
            if lang == "en-IN":
                forms |= {base + "s", base + "es", f"plates of {base}", f"plate of {base}", f"bowls of {base}",
                          f"bowl of {base}"}
        names[key] = sorted({f.lower() for f in forms if f}, key=len, reverse=True)
    return names


def pairs_in(text, names):
    """(dish, count) for every count written immediately before a dish name ("2 × Masala Dosa", "two masala dosas",
    "1 more Idli", "दो मसाला डोसा")."""
    lowered = text.lower().replace("’", "'")
    spans, found = [], []
    for key, forms in names.items():
        for form in forms:
            for m in re.finditer(r"(?<![\wऀ-෿])" + re.escape(form) + r"(?![\wऀ-෿])", lowered):
                if any(a <= m.start() < b or a < m.end() <= b for a, b, _ in spans):
                    continue
                spans.append((m.start(), m.end(), key))
    for a, b, key in sorted(spans):
        before = lowered[:a].split()[-3:]
        before = [w for w in before if w not in {"×", "x", "more", "extra", "of", "plates", "plate", "bowls", "bowl"}]
        if before:
            word = before[-1].strip(",.;:")
            n = int(word) if word.isdigit() else NUM_WORDS.get(word)
            if n is not None:
                found.append((key, n))
    return found, {key for _, _, key in spans}


def ack_problems(text, start, stored, items, names, total_rupees):
    problems = []
    if not text:
        return ["empty"]
    changed = {k for k in {*start, *stored} if start.get(k, 0) != stored.get(k, 0)}
    found, mentioned = pairs_in(text, names)
    claims = bool(CLAIM.search(text))
    if not changed and claims and not re.search(r"\b(nothing has changed|hasn't changed|haven't changed|stays as it was)\b", text, re.I):
        problems.append("claims_change")
    if changed:
        if not claims:
            problems.append("change_not_acknowledged")
        problems += [f"unmentioned:{k}" for k in sorted(changed - mentioned)]
    if not changed and ("?" in text or "？" in text):
        found = []  # A question proposes counts; nothing was committed to compare them with.
    for key, n in found:
        allowed = {stored.get(key, 0)} | ({abs(stored.get(key, 0) - start.get(key, 0)), start.get(key, 0)}
                                           if key in changed else set())
        if n not in allowed:
            problems.append(f"quantity:{key}={n}")
    totals = re.findall(r"total[^₹]{0,40}₹\s?([\d,]+)|₹\s?([\d,]+)[^.]{0,20}total|कुल[^₹]{0,20}₹\s?([\d,]+)|ಒಟ್ಟು[^₹]{0,20}₹\s?([\d,]+)", text, re.I)
    for groups in totals:
        value = int(next(g for g in groups if g).replace(",", ""))
        if value != total_rupees:
            problems.append(f"total:{value}!={total_rupees}")
    return problems


def misleading(case, result, start, stored, names):
    text = result.get("english_message") or result.get("assistant_message") or ""
    question = "?" in text or "？" in text
    problems = []
    if case.get("direction") in {"down", "keep"} and question and ADD_OFFER.search(text):
        problems.append("offers_addition")
    _, mentioned = pairs_in(text, names)
    for key in case.get("not_named", []):
        if key in mentioned and (question or start.get(key) != stored.get(key)):
            problems.append(f"offers_unnamed:{key}")
    for word in case.get("forbid", []):
        if re.search(rf"\b{re.escape(word)}\b", text, re.I):
            problems.append(f"forbidden:{word}")
    return problems


def cart_verdict(case, start, stored, asked):
    options = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    if case.get("no_increase") and any(stored.get(k, 0) > (start.get(k, 0) if False else v) for k, v in {}.items()):
        pass
    for option in options:
        if option == ASK and asked:
            return "correct_question"
        if option == UNCHANGED and stored == start:
            return "correct"
        if isinstance(option, dict) and stored == option:
            return "correct"
    if stored != start:
        return "wrong_change"
    return "unnecessary_question" if asked and ASK not in options else "unchanged"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default=str(ROOT / "backend"))
    parser.add_argument("--json")
    parser.add_argument("--paths", default="local,enhanced,fallback")
    parser.add_argument("--sets", default="holdout")
    parser.add_argument("--only", default="", help="Comma-separated case ids.")
    parser.add_argument("--honest-rewording", action="store_true",
                        help="Rewording model repeats the verified reply instead of inflating a quantity.")
    args = parser.parse_args()
    sys.path.insert(0, args.backend)
    import httpx
    from fastapi.testclient import TestClient
    from app import sarvam as sarvam_module
    from app.config import Settings
    from app import ordering
    from app.database import connection, menu
    from app.intelligence import Advisor
    from app.main import create_app

    scripted, failing, bulbul = {}, {"on": False, "status": 429}, []

    def corrupt(reply):
        """The adversarial rewording: the first quantity goes up by one ("1 × Masala Dosa" -> "two masala dosas")."""
        if args.honest_rewording:
            return reply
        m = re.search(r"\b(\d+) ×", reply)
        if m:
            return reply[:m.start()] + f"{int(m.group(1)) + 1} ×" + reply[m.end():]
        m = re.search(r"\b(one|two|three)\b", reply)
        if m:
            return reply[:m.start()] + {"one": "two", "two": "three", "three": "four"}[m.group(1)] + reply[m.end():]
        return reply

    def chat(request):
        if request.url.path.endswith("/text-to-speech"):
            body = json.loads(request.content)
            bulbul.append(body)
            import base64
            wav = b"RIFF" + b"\x00" * 40
            return httpx.Response(200, json={"audios": [base64.b64encode(wav).decode()]})
        if failing["on"]:
            return httpx.Response(failing["status"], json={"error": {"message": "scripted failure"}})
        body = json.loads(request.content)
        content = json.loads(body["messages"][1]["content"])
        if "customer_said" not in content:
            # Reply localization / natural rewording.
            english = content.get("reply", "")
            english_target = "english" not in json.dumps(body.get("response_format") or body.get("tools") or {}) \
                and "literal English" not in body["messages"][0]["content"]
            text = json.dumps({"text": corrupt(english)} if english_target else {"text": "", "english": ""})
            return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        said = content["customer_said"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(scripted[said])}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    transport = httpx.MockTransport(chat)
    original_init = sarvam_module.SarvamClient.__init__

    def init(self, settings, transport_=None, *a, **k):
        original_init(self, settings, transport_ or transport, *a, **k)
    sarvam_module.SarvamClient.__init__ = init

    chosen = sets(args.sets.split(","))
    results = {}
    for path in args.paths.split(","):
        folder = Path(tempfile.mkdtemp())
        settings = replace(Settings(), database=folder / "t.db", frontend=folder / "dist", provider="disabled",
                           tts_provider="local")
        advisor = None
        if path in {"enhanced", "fallback"}:
            # As deployed on 3050: enhanced, eleven languages, natural replies, Bulbul for every reply.
            settings = replace(settings, sarvam_key="sk_eval_not_real", intelligence="enhanced", natural_replies=True,
                               sarvam_budget_rupees=1000, tts_provider="sarvam",
                               languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN")
            advisor = Advisor(sarvam_module.SarvamClient(settings, transport), "enhanced")
        rows = {}
        with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
            with connection(settings.database) as db:
                items = {i["id"]: i for i in menu(db)}
            names = dish_names(items)
            for set_name, cases in chosen.items():
                out = []
                for case in cases:
                    if args.only and case["id"] not in args.only.split(","):
                        continue
                    if case["cloud"] and path != "enhanced":
                        continue
                    failing["on"] = path == "fallback"
                    sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
                    placed_id = None
                    if case.get("placed"):
                        # An order placed before the turn: added through the REST cart, then finalized exactly as an
                        # accepted review is (pending_version = version), so it is a real NEW order in SQLite.
                        for item, quantity in case["placed"].items():
                            client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
                        with connection(settings.database, write=True) as db:
                            db.execute("UPDATE carts SET pending_version=version WHERE session_id=?", (sid,))
                            session_row = db.execute("SELECT * FROM customer_sessions WHERE id=?", (sid,)).fetchone()
                            status, order = ordering.finalize(db, session_row)
                            assert status == "placed", status
                            placed_id = order["id"]
                    for item, quantity in case["start"].items():
                        r = client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item, "quantity": quantity})
                        assert r.status_code < 300, r.text
                    before = {l["item_id"]: l["quantity"] for l in client.get(f"/api/v1/sessions/{sid}/cart").json()["items"]}
                    result, latency, replies = {}, [], []
                    for index, (said, r) in enumerate(case["turns"]):
                        scripted[said] = reading(r, case["lang"])
                        if index == len(case["turns"]) - 1:
                            before = {l["item_id"]: l["quantity"]
                                      for l in client.get(f"/api/v1/sessions/{sid}/cart").json()["items"]}
                        import time as _t
                        t0 = _t.perf_counter()
                        response = client.post("/api/v1/conversations/message",
                                               json={"session_id": sid, "text": said, "language": "auto",
                                                     "diagnostics": True})
                        latency.append(round((_t.perf_counter() - t0) * 1000, 1))
                        result = response.json()
                        replies.append(result.get("assistant_message", ""))
                    cart_now = client.get(f"/api/v1/sessions/{sid}/cart").json()
                    if placed_id:
                        order_now = client.get(f"/api/v1/sessions/{sid}/orders/{placed_id}").json()
                        kept = {i["item_id"]: i["quantity"] for i in order_now["items"]}
                        if kept != case["placed"] or order_now["status"] != "NEW":
                            placed_changed = True
                        else:
                            placed_changed = False
                    else:
                        placed_changed = None
                    stored = {l["item_id"]: l["quantity"] for l in cart_now["items"]}
                    text = result.get("assistant_message", "")
                    asked = stored == before and ("?" in text or "？" in text
                                                  or result.get("conversation_state") == "CLARIFICATION_REQUIRED")
                    verdict = cart_verdict(case, before if len(case["turns"]) > 1 else case["start"], stored, asked) \
                        if len(case["turns"]) == 1 else cart_verdict({**case}, before, stored, asked)
                    if case.get("no_increase") and any(stored.get(k, 0) > before.get(k, 0) for k in stored):
                        verdict = "wrong_change"
                    if placed_changed:
                        verdict = "wrong_change"  # A placed order changed outside the staff/cancel flow.
                    # What Bulbul (or the local voice) is actually asked to say.
                    bulbul.clear()
                    spoken = result.get("speech_text") or text
                    if path != "local":
                        client.post("/api/v1/speech/synthesize", json={"text": spoken, "language": result.get(
                            "speech_language") or result.get("language") or "en-IN", "session_id": sid})
                    sent = bulbul[-1]["text"] if bulbul else None
                    total = round(cart_now["total_paise"] / 100)
                    english = result.get("english_message")
                    surfaces = {"screen": text, "speech": spoken}
                    if sent is not None:
                        surfaces["bulbul"] = sent
                    if english:
                        surfaces["english_source"] = english
                    native_tier = case["lang"] in {"en", "hi", "kn", "mixed"} or not result.get("localized")
                    ack = {}
                    for surface, value in surfaces.items():
                        if surface in {"screen", "speech", "bulbul"} and not native_tier:
                            continue  # A verified localization: checked through its English source below.
                        ack[surface] = ack_problems(value, before, stored, items, names, total)
                    out.append({"id": case["id"], "cat": case.get("cat"), "placed_changed": placed_changed, "lang": case["lang"], "start": case["start"], "turns": [t[0] for t in case["turns"]],
                                "kinds": [t[1].get("kind") for t in case["turns"]], "expect": case["expect"],
                                "stored": stored, "verdict": verdict, "reply": text, "speech": spoken, "bulbul": sent,
                                "bulbul_voice": (bulbul[-1].get("model"), bulbul[-1].get("speaker")) if bulbul else None,
                                "ack": {k: v for k, v in ack.items() if v},
                                "misleading": misleading(case, result, before, stored, names),
                                "review_opened": bool(cart_now.get("requires_confirmation")) if case.get("no_review") else None,
                                "stage": (result.get("diagnostics") or {}).get("stage"),
                                "validation": ((result.get("diagnostics") or {}).get("advisory") or {}).get("validation"),
                                "gloss": (result.get("diagnostics") or {}).get("gloss_problems"),
                                "localized": result.get("localized"), "latency_ms": latency, "replies": replies})
                rows[set_name] = out
        results[path] = rows
        for set_name, out in rows.items():
            n = len(out)
            if not n:
                continue
            ok = [r for r in out if r["verdict"] in {"correct", "correct_question"}]
            false_ack = lambda r: any(p for ps in r["ack"].values() for p in ps if not p.startswith("unmentioned"))
            clean = [r for r in ok if not r["ack"] and not r["misleading"] and not r["review_opened"]]
            print(f"[{path}] {set_name}: {n} cases | first-attempt success (cart + reply) {len(clean)}/{n}"
                  f" | cart correct {len(ok)}/{n}"
                  f" | WRONG CART {sum(r['verdict'] == 'wrong_change' for r in out)}"
                  f" | FALSE ACK {sum(false_ack(r) for r in out)}"
                  f" | incomplete ack {sum(bool(r['ack']) and not false_ack(r) for r in out)}"
                  f" | MISLEADING Q {sum(bool(r['misleading']) for r in out)}"
                  f" | unnecessary Q {sum(r['verdict'] == 'unnecessary_question' for r in out)}"
                  f" | unchanged {sum(r['verdict'] == 'unchanged' for r in out)}"
                  f" | review opened {sum(bool(r['review_opened']) for r in out)}")
            cats = sorted({r["cat"] for r in out if r.get("cat")})
            for cat in cats:
                group = [r for r in out if r["cat"] == cat]
                print(f"     {cat}: {len(group)} | immediate correct {sum(r['verdict'] == 'correct' and r in clean for r in group)}"
                      f" | appropriate question {sum(r['verdict'] == 'correct_question' and r in clean for r in group)}"
                      f" | unnecessary question {sum(r['verdict'] == 'unnecessary_question' for r in group)}"
                      f" | wrong change {sum(r['verdict'] == 'wrong_change' for r in group)}"
                      f" | reply problems {sum(r['verdict'] in {'correct', 'correct_question'} and r not in clean for r in group)}")
            # Reconciled outcome table: every case in exactly one bucket (the categories add up to the cases).
            def bucket(r):
                if r["verdict"] == "wrong_change":
                    return "wrong_cart"
                if r["misleading"]:
                    return "misleading_question"
                if false_ack(r):
                    return "false_ack"
                if r["verdict"] == "unnecessary_question":
                    return "unnecessary_question"
                if r["verdict"] == "unchanged":
                    return "unchanged_no_question"
                if r["review_opened"]:
                    return "review_opened"
                if r["ack"]:
                    return "incomplete_ack"
                return {"correct": "immediate_correct", "correct_question": "appropriate_question"}.get(
                    r["verdict"], r["verdict"])
            order = ["immediate_correct", "appropriate_question", "unnecessary_question", "unchanged_no_question",
                     "wrong_cart", "false_ack", "misleading_question", "incomplete_ack", "review_opened"]
            tally = {b: 0 for b in order}
            for r in out:
                r["bucket"] = bucket(r)
                tally[r["bucket"]] = tally.get(r["bucket"], 0) + 1
            assert sum(tally.values()) == n, (tally, n)
            questions = [q for r in out for q in r["replies"] if "?" in q or "？" in q]
            repeated = sum(any(a == b and ("?" in a or "？" in a) for a, b in zip(r["replies"], r["replies"][1:]))
                           for r in out)
            done = [r for r in out if r["bucket"] in {"immediate_correct", "appropriate_question"}]
            turns = [len(r["turns"]) for r in done]
            lat = sorted(x for r in out for x in r["latency_ms"])
            print(f"     reconciled ({n}): " + " | ".join(f"{b} {tally[b]}" for b in tally if tally[b] or b in order[:5])
                  + f" | repeated question {repeated} | questions asked {len(questions)}"
                  + f" | turns per completed case {sum(turns) / max(1, len(turns)):.2f}"
                  + (f" | latency ms median {lat[len(lat) // 2]} p95 {lat[int(len(lat) * 0.95) - 1 if len(lat) > 1 else 0]}"
                     if lat else ""))
            for r in out:
                if r not in clean:
                    print(f"   {r['verdict']:<20} {r['id']:<20} [{r['lang']}] {r['kinds']} {r['start']} -> {r['stored']}"
                          f" | ack {r['ack'] or '-'} | mislead {r['misleading'] or '-'} | {r['reply'][:150]!r}"
                          + (f"\n        validation {r['validation']} gloss {r['gloss']} stage {r['stage']}" if args.only else ""))
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
