"""Dietary facts in cloud-assisted replies (docs/DIETARY_INTELLIGENCE.md, "Multilingual acknowledgements").

A dietary reply is composed in English from the restaurant's records and, for a cloud-assisted language, translated by
the hosted model (intelligence.Advisor.localize). The general checks there keep numbers, prices, dishes and what
happened; they did not keep an allergen's name: a live Malayalam rendering of "Noted: peanut allergy..." said "noted
the current allergy information" while the order still carried the flag (2026-12-13). This module adds:

- ``problem``: a rendering must still name every allergen and restriction (in its own text, in the target language's
  words, and in its literal back-translation), the allergy itself, every preparation request, the calorie and gram
  units, the demonstration-estimate disclosure and the kitchen verification. Otherwise it is retried once and then
  shown in English (the verified reply), never shown without the warning.
- ``template``: a reply made only of allergy acknowledgements and disclosures is spoken from hand-written sentences
  (multilingual.DIET_TEMPLATES) with no model call at all.
- ``glossary``: the words the model is asked to use for those facts.
"""
import re

from . import multilingual as lex
from .language import MESSAGES

# English forms in the verified reply -> what the back-translation may say for the same fact.
SUBJECTS = {
    "peanut": (r"peanuts?", r"peanuts?|groundnuts?"),
    "cashew": (r"cashews?", r"cashews?"),
    "tree nut": (r"tree nuts?|nuts", r"nuts?|dry fruits?"),
    "milk": (r"milk|dairy", r"milk|dairy"),
    "lactose": (r"lactose", r"lactose|milk|dairy"),
    "gluten": (r"gluten|wheat", r"gluten|wheat"),
    "egg": (r"eggs?", r"eggs?"),
    "sesame": (r"sesame", r"sesame|til"),
    "soy": (r"soy|soya", r"soy|soya"),
    "mustard": (r"mustard", r"mustard"),
    "coconut": (r"coconut", r"coconut"),
    "Jain": (r"jain", r"jain"),
    "vegan": (r"vegan", r"vegan"),
    "vegetarian": (r"vegetarian", r"vegetarian|veg"),
}
# Preparation requests: checked on the back-translation (their native words vary too much to list safely).
PREPARATIONS = {
    "onion": r"onions?", "garlic": r"garlic", "sugar": r"sugar|sweet", "yogurt": r"yogh?urt|curd", "butter": r"butter",
    "ghee": r"ghee|clarified butter", "oil": r"oil", "salt": r"salt", "chutney": r"chutney",
}
DEMO = re.compile(r"\bdemonstration\b", re.I)
BACK_DEMO = re.compile(r"\b(demo\w*|estimat\w*|approximat\w*|sample|indicative)\b", re.I)
VERIFY = re.compile(r"\b(verif\w*|checks?)\b", re.I)
BACK_VERIFY = re.compile(r"\b(verif\w*|check\w*|confirm\w*|inspect\w*|examin\w*|ensur\w*|review\w*)\b", re.I)
KITCHEN = re.compile(r"\b(kitchen|chefs?|cooks?)\b", re.I)
KCAL = re.compile(r"\bkcal\b", re.I)
GRAMS = re.compile(r"\d\s?g\b")


def _plain(english, items):
    """The reply without dish names: "Butter Naan" names a dish, not a butter request."""
    for item in sorted(items.values(), key=lambda i: -len(i["names"]["en-IN"])):
        english = re.sub(re.escape(item["names"]["en-IN"]), " ", english, flags=re.I)
    return english


def material(english, items):
    """The dietary facts in a verified English reply that a translation must keep."""
    plain = _plain(english, items)
    found = lambda pattern: re.search(rf"\b(?:{pattern})\b", plain, re.I) is not None
    return {
        "subjects": [s for s, (en, _) in SUBJECTS.items() if found(en)],
        "preparations": [p for p, pattern in PREPARATIONS.items() if found(pattern)],
        "allergy": found(r"allerg\w*"),
        "demo": DEMO.search(plain) is not None,
        "verify": VERIFY.search(plain) is not None and KITCHEN.search(plain) is not None,
        "kcal": KCAL.search(plain) is not None,
        "grams": GRAMS.search(plain) is not None,
    }


def native_has(text, words):
    """Is one of ``words`` in ``text``? Words of three or more characters may carry a case ending or sit inside a
    compound ("നിലക്കടലയുടെ"); shorter ones ("તલ") must stand at a word start and not run into another letter."""
    for word in words:
        for match in re.finditer(re.escape(word), text):
            start, end = match.span()
            if len(word) >= 3:
                return True
            before = text[start - 1] if start else " "
            after = text[end] if end < len(text) else " "
            if not before.isalpha() and not (after.isalpha() and after.isascii()):
                return True
    return False


def problem(english, text, back, language, items):
    """Why a rendering loses a dietary fact (None: it keeps them all)."""
    if language not in lex.DIET_LANGS:
        return None
    facts = material(english, items)
    back = back or ""
    latin = lambda pattern, where: re.search(rf"\b(?:{pattern})\b", where, re.I) is not None
    for subject in facts["subjects"]:
        en, back_pattern = SUBJECTS[subject]
        if not (native_has(text, lex.DIET_TERMS[subject][language]) or latin(en, text)):
            return f"dietary_fact:{subject}"
        if not latin(back_pattern, back):
            return f"dietary_fact:{subject}"
    for preparation in facts["preparations"]:
        if not latin(PREPARATIONS[preparation], back):
            return f"dietary_fact:{preparation}"
    if facts["allergy"] and not ((native_has(text, lex.DIET_MARKERS["allergy"][language]) or latin(r"allerg\w*", text))
                                 and latin(r"allerg\w*", back)):
        return "dietary_fact:allergy"
    if facts["demo"] and not ((native_has(text, lex.DIET_MARKERS["demo"][language]) or latin(r"demo\w*", text))
                              and BACK_DEMO.search(back)):
        return "dietary_fact:demonstration_estimate"
    if facts["verify"] and not (BACK_VERIFY.search(back) and KITCHEN.search(back)):
        return "dietary_fact:kitchen_verification"
    if facts["kcal"] and not (KCAL.search(text) or native_has(text, lex.DIET_MARKERS["kcal"][language])):
        return "dietary_fact:kcal"
    if facts["grams"] and not (GRAMS.search(text) or native_has(text, lex.DIET_MARKERS["gram"][language])):
        return "dietary_fact:grams"
    return None


def glossary(english, language, items):
    """Target-language words for the dietary facts in ``english`` (added to the localization glossary)."""
    if language not in lex.DIET_LANGS:
        return {}
    facts = material(english, items)
    words = {subject: lex.DIET_TERMS[subject][language][0] for subject in facts["subjects"]}
    for phrase, table in lex.DIET_GLOSSARY.items():
        if re.search(rf"\b{re.escape(phrase)}\b", english, re.I):
            words[phrase] = table[language]
    return words


# --------------------------------------------------------------------------------------------------------------------
# Hand-written sentences
# --------------------------------------------------------------------------------------------------------------------
_PATTERNS = {}


def _pattern(key):
    if key not in _PATTERNS:
        parts = re.split(r"(\{\w+\})", MESSAGES[key][0])
        _PATTERNS[key] = re.compile("".join(f"(?P<{p[1:-1]}>.+?)" if re.fullmatch(r"\{\w+\}", p) else re.escape(p)
                                            for p in parts) + r"(?:\s+|$)")
    return _PATTERNS[key]


def _list(value):
    return [part.strip() for part in re.split(r",\s*|\s+and\s+", value) if part.strip()]


def _fill(name, value, language, items):
    if name == "subject":
        subjects = {s.lower(): s for s in lex.DIET_TERMS}
        parts = [subjects.get(part.lower()) for part in _list(value)]
        return None if not parts or None in parts else ", ".join(lex.DIET_TERMS[p][language][0] for p in parts)
    if name in ("item", "items"):
        by_name = {i["names"]["en-IN"]: i for i in items.values()}
        parts = [by_name.get(part) for part in (_list(value) if name == "items" else [value.strip()])]
        return None if not parts or None in parts else ", ".join(lex.localized_name(i, language) for i in parts)
    return None


def template(english, language, items):
    """The reply in ``language`` from hand-written sentences, if every sentence of it has one; otherwise None."""
    table = lex.DIET_TEMPLATES.get(language)
    if not table:
        return None
    text, position, out = english.strip(), 0, []
    while position < len(text):
        for key, native in table.items():
            match = _pattern(key).match(text, position)
            if match is None or not match.group(0).strip():
                continue
            values = {name: _fill(name, value, language, items) for name, value in match.groupdict().items()}
            if None in values.values():
                continue
            out.append(native.format(**values))
            position = match.end()
            break
        else:
            return None
    return " ".join(out) if out else None
