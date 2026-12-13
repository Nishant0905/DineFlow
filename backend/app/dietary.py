"""Dietary intelligence: deterministic food facts, nutrition arithmetic, restrictions and constraint filtering
(docs/DIETARY_INTELLIGENCE.md).

Everything here is deterministic and reads only the restaurant's own menu data (menu_items.ingredients, allergens,
customizations, nutrition and food_info). Language understanding lives in diet_reading.py; this module never guesses:

* an unrecorded value is unknown, never zero, and never satisfies a numeric limit;
* a dish is "free of" an allergen only when the restaurant marked its allergen information complete and nothing
  recorded (ingredients, marinade, sauces, toppings, sides, potential allergens, cross-contact) mentions it;
* removing an ingredient is a *request* to the kitchen, never a claim that the dish is now safe.
"""
import contextvars
import re

# ---------------------------------------------------------------------------------------------------------------------
# Subjects: what a restriction or question is about, and the ingredient words that indicate it in recorded data.
# ---------------------------------------------------------------------------------------------------------------------
DAIRY_WORDS = ("milk", "milk solids", "yogurt", "yoghurt", "curd", "dahi", "butter", "ghee", "paneer", "cream",
               "cheese", "khoa", "malai", "buttermilk")
SUBJECT_WORDS = {
    "milk": DAIRY_WORDS,
    "lactose": DAIRY_WORDS,
    "yogurt": ("yogurt", "yoghurt", "curd", "dahi"),
    "butter": ("butter",),
    "ghee": ("ghee",),
    "paneer": ("paneer",),
    "peanuts": ("peanut", "peanuts", "groundnut", "groundnuts"),
    "cashews": ("cashew", "cashews"),
    "tree_nuts": ("cashew", "cashews", "almond", "almonds", "pistachio", "pistachios", "walnut", "walnuts", "nuts"),
    "gluten": ("wheat", "wheat flour", "maida", "atta", "semolina", "rava", "sooji", "suji", "barley", "rye"),
    "egg": ("egg", "eggs"),
    "sesame": ("sesame", "til", "gingelly"),
    "soy": ("soy", "soya", "soy sauce"),
    "mustard": ("mustard",),
    "coconut": ("coconut",),
    "onion": ("onion", "onions", "fried onions"),
    "garlic": ("garlic",),
    "sugar": ("sugar", "jaggery", "syrup", "sugar syrup"),
    "meat": ("chicken", "mutton", "lamb", "fish", "prawn", "prawns", "meat"),
    "chutney": ("chutney", "coconut chutney"),
    "oil": ("oil",),
}
# Recorded allergen words (menu_items.allergens) that name a subject.
ALLERGEN_ALIASES = {"milk": "milk", "dairy": "milk", "cashews": "cashews", "cashew": "cashews", "wheat": "gluten",
                    "gluten": "gluten", "peanuts": "peanuts", "peanut": "peanuts", "egg": "egg", "eggs": "egg",
                    "sesame": "sesame", "soy": "soy", "mustard": "mustard", "coconut": "coconut",
                    "tree nuts": "tree_nuts", "nuts": "tree_nuts"}
# Subjects that a restriction can be about, with the kitchen note that asks to leave them out.
REMOVAL_NOTE = {"milk": "no_dairy", "lactose": "no_dairy", "yogurt": "no_yogurt", "butter": "no_butter",
                "ghee": "no_ghee", "peanuts": "no_peanuts", "cashews": "no_cashews", "tree_nuts": "no_nuts",
                "onion": "no_onion", "garlic": "no_garlic", "sugar": "no_sugar", "chutney": "no_chutney",
                "egg": "no_egg", "sesame": "no_sesame"}
# Allergy subjects (a declared allergy needs kitchen verification when a dish conflicts or is unknown).
ALLERGENS = ("milk", "peanuts", "cashews", "tree_nuts", "gluten", "egg", "sesame", "soy", "mustard", "coconut")
JAIN_EXCLUDED = ("onion", "garlic", "potato", "ginger", "carrot", "beetroot", "radish")

NUTRIENTS = {  # key -> (unit, spoken name)
    "kcal": ("kcal", "calories"), "protein_g": ("g", "protein"), "carbs_g": ("g", "carbohydrates"),
    "fat_g": ("g", "fat"), "fibre_g": ("g", "fibre"), "sugar_g": ("g", "sugar"), "sodium_mg": ("mg", "sodium"),
    "oil_ml": ("ml", "cooking oil"),
}
QUALITY = ("restaurant_verified", "restaurant_estimate", "demo_estimate", "unknown")


def words_in(text, words):
    padded = f" {text} "
    return [w for w in words if f" {w} " in padded or (" " not in w and re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text))]


# ---------------------------------------------------------------------------------------------------------------------
# Food facts
# ---------------------------------------------------------------------------------------------------------------------
def info(item):
    return item.get("food_info") or {}


def recorded_ingredients(item):
    """Every ingredient the restaurant recorded for the dish, lower-case (ingredients column + food facts)."""
    facts = info(item)
    found = list(item.get("ingredients") or [])
    for key in ("main_ingredients", "marinade", "sauces", "toppings", "sides"):
        found += list(facts.get(key) or [])
    return [w.lower().strip() for w in found if w and w.strip()]


def mentions(ingredients, subject):
    keys = SUBJECT_WORDS.get(subject, (subject,))
    return [i for i in ingredients if words_in(i, keys)]


def contains(item, subject):
    """("yes" | "may" | "no" | "unknown", evidence). "no" only with complete allergen information."""
    facts = info(item)
    ingredients = recorded_ingredients(item)
    recorded = {ALLERGEN_ALIASES.get(a.lower().strip(), a.lower().strip()) for a in item.get("allergens") or []}
    hits = mentions(ingredients, subject)
    if subject in recorded or (subject == "lactose" and "milk" in recorded) or (
            subject == "tree_nuts" and "cashews" in recorded):
        hits = hits or [subject]
    flag = {"milk": "dairy", "lactose": "dairy", "gluten": "gluten", "egg": "egg"}.get(subject)
    if flag and facts.get(flag) is True:
        hits = hits or [subject]
    if subject == "lactose" and hits:
        if facts.get("lactose") == "none":
            hits = []
        elif facts.get("lactose") == "trace" or all(h in ("ghee",) for h in hits):
            return "may", hits  # Ghee: low lactose but not lactose-free; the customer decides with the kitchen.
    if subject == "meat":
        hits = hits or ([] if item.get("vegetarian") else ["non-vegetarian"])
    if hits:
        return "yes", hits
    potential = [p.lower() for p in facts.get("potential_allergens") or []]
    cross = [p.lower() for p in facts.get("cross_contact") or []]
    alias = lambda words: {ALLERGEN_ALIASES.get(w, w) for w in words}
    if subject in alias(potential) or (subject == "tree_nuts" and "cashews" in alias(potential)):
        return "may", ["may be present"]
    if subject in alias(cross):
        return "may", ["cross-contact"]
    if flag and facts.get(flag) is False and subject != "milk":
        return "no", []
    if subject == "meat" and item.get("vegetarian"):
        return "no", []
    if facts.get("allergen_info") == "complete":
        return "no", []
    if subject in ("onion", "garlic", "sugar", "chutney", "oil") and ingredients and facts:
        return "unknown", []
    return "unknown", []


def removable(item, subject):
    """"yes" (restaurant lists it as removable), "no" (fixed: fundamental or already incorporated), "unknown"."""
    facts = info(item)
    keys = SUBJECT_WORDS.get(subject, (subject,))
    present = mentions(recorded_ingredients(item), subject)
    if subject in ("milk", "lactose"):
        if any(words_in(f.lower(), keys) for f in facts.get("fixed") or []):
            return "no"
        if present and all(any(words_in(r.lower(), (p,)) or words_in(p, (r.lower(),)) for r in facts.get("removable") or [])
                           for p in present):
            return "yes"
        return "unknown" if present else "yes"
    if any(words_in(f.lower(), keys) for f in facts.get("fixed") or []):
        return "no"
    if any(words_in(r.lower(), keys) for r in facts.get("removable") or []):
        return "yes"
    if REMOVAL_NOTE.get(subject) and REMOVAL_NOTE[subject] in (item.get("customizations") or []):
        return "yes"  # The restaurant offers it as a preparation option ("no onion").
    return "unknown"


def substitution(item, subject):
    subs = info(item).get("substitutions") or {}
    keys = SUBJECT_WORDS.get(subject, (subject,))
    for ingredient, replacement in subs.items():
        if words_in(ingredient.lower(), keys):
            return ingredient, replacement
    return None


def dairy_parts(item):
    return mentions(recorded_ingredients(item), "milk")


# ---------------------------------------------------------------------------------------------------------------------
# Nutrition arithmetic (never the language model's job)
# ---------------------------------------------------------------------------------------------------------------------
def value(item, key):
    """The recorded per-serving value, or None when not recorded (never 0 for unknown)."""
    nutrition = item.get("nutrition") or {}
    if nutrition.get("quality") == "unknown":
        return None
    raw = nutrition.get(key)
    return raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw >= 0 else None


def quality(item):
    nutrition = item.get("nutrition") or {}
    return nutrition.get("quality") if nutrition.get("quality") in QUALITY else ("unknown" if not nutrition else
                                                                               "restaurant_estimate")


def total(entries, key):
    """entries: [(item, servings)] -> {"known": sum of known values, "unknown": [ids], "complete": bool}."""
    known, unknown = 0.0, []
    for item, servings in entries:
        v = value(item, key)
        if v is None:
            unknown.append(item["id"])
        else:
            known += v * servings
    return {"known": round(known, 1), "unknown": unknown, "complete": not unknown}


def number(v):
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


# ---------------------------------------------------------------------------------------------------------------------
# Restrictions: what the customer established, and what that means for one dish
# ---------------------------------------------------------------------------------------------------------------------
# kind: allergy | intolerance | diet | exclusion | dislike | preference | limit
# subject: an allergen/ingredient subject, a diet (vegetarian, vegan, jain), a preference (low_oil, low_sugar), or for
# limits {"kcal_total": n} etc. scope: self | table | other (a named companion, applied only to their dishes).
def restriction(kind, subject, scope="self", who=None, severe=False):
    return {"kind": kind, "subject": subject, "scope": scope, "who": who, "severe": severe}


def effect(item, r):
    """What one restriction means for one dish:
    {"status": "ok" | "note" | "conflict" | "impossible" | "verify" | "excluded", "notes": [...], "why": ...}

    ok: nothing to do. note: the dish can be requested a recorded way (notes attached). verify: an allergy with a known
    or possible conflict or unknown information -- allowed only through kitchen verification. impossible: the
    ingredient is fundamental or already incorporated. excluded: a diet the dish does not meet (vegetarian, vegan)."""
    kind, subject = r["kind"], r["subject"]
    if kind == "diet":
        return diet_effect(item, subject)
    if kind in ("preference", "limit"):
        return {"status": "ok", "notes": [], "why": None}
    if kind == "allergy":
        state, evidence = contains(item, subject)
        flag = [f"allergy:{subject}"]
        if state == "no":
            return {"status": "ok", "notes": flag, "why": None}
        if state == "yes":
            can = removable(item, subject)
            note = REMOVAL_NOTE.get(subject)
            if can == "no":
                return {"status": "impossible", "notes": flag, "why": evidence}
            return {"status": "verify", "notes": flag + [f"allergy_check:{subject}"] + ([note] if note else []),
                    "why": evidence}
        # "may" (potential / cross-contact) or "unknown": verification, never an assurance.
        note = REMOVAL_NOTE.get(subject) if state == "may" and evidence != ["cross-contact"] else None
        return {"status": "verify", "notes": flag + [f"allergy_check:{subject}"] + ([note] if note else []),
                "why": evidence or ["not recorded"]}
    if kind == "intolerance" and subject == "lactose":
        state, evidence = contains(item, "lactose")
        if state == "no" or (state == "unknown" and not dairy_parts(item)):
            return {"status": "ok", "notes": [], "why": None} if state == "no" else \
                {"status": "ok", "notes": ["intolerance:lactose"], "why": ["not recorded"]}
        can = removable(item, "milk")
        if can == "no":
            return {"status": "impossible", "notes": ["intolerance:lactose"], "why": evidence}
        notes = []
        for part in dict.fromkeys(dairy_parts(item)):
            for subject_word, code in (("yogurt", "no_yogurt"), ("butter", "no_butter"), ("ghee", "no_ghee")):
                if words_in(part, SUBJECT_WORDS[subject_word]):
                    notes.append(code)
        return {"status": "note", "notes": list(dict.fromkeys(notes + ["no_dairy", "intolerance:lactose"])),
                "why": evidence}
    if kind in ("intolerance", "exclusion", "dislike"):
        state, evidence = contains(item, subject)
        if state in ("no", "unknown") and not (state == "unknown" and kind == "intolerance"):
            return {"status": "ok", "notes": [], "why": None}
        note = REMOVAL_NOTE.get(subject)
        if state == "may":
            return {"status": "note", "notes": [note] if note else [], "why": evidence}
        can = removable(item, subject)
        if can == "no":
            return {"status": "impossible", "notes": [], "why": evidence}
        notes = [note] if note else []
        if kind == "intolerance":
            notes.append(f"intolerance:{subject}")
        return {"status": "note", "notes": notes, "why": evidence}
    return {"status": "ok", "notes": [], "why": None}


def diet_effect(item, diet):
    facts = info(item)
    if diet == "vegetarian":
        if item.get("diet") in ("non_veg", "egg") or not item.get("vegetarian"):
            return {"status": "excluded", "notes": [], "why": ["not vegetarian"]}
        return {"status": "ok", "notes": [], "why": None}
    if diet == "vegan":
        if item.get("diet") in ("non_veg", "egg") or not item.get("vegetarian"):
            return {"status": "excluded", "notes": [], "why": ["not vegetarian"]}
        if facts.get("vegan") is True:
            return {"status": "ok", "notes": ["diet:vegan"], "why": None}
        dairy = dairy_parts(item)
        if dairy and removable(item, "milk") != "no":
            return {"status": "note", "notes": ["no_dairy", "diet:vegan"], "why": dairy}
        if dairy or facts.get("vegan") is False:
            return {"status": "impossible", "notes": [], "why": dairy or ["not vegan"]}
        return {"status": "verify_soft", "notes": ["diet:vegan"], "why": ["not recorded"]}
    if diet == "jain":
        if not item.get("vegetarian"):
            return {"status": "excluded", "notes": [], "why": ["not vegetarian"]}
        if facts.get("jain") is True:
            return {"status": "ok", "notes": ["diet:jain"], "why": None}
        bad = [i for i in recorded_ingredients(item) if words_in(i, JAIN_EXCLUDED)]
        # Onion and garlic can be left out only where the restaurant says so; other Jain-excluded ingredients (root
        # vegetables, ...) are part of the dish. Unknown removability is unknown, never "isn't Jain".
        allium = [s for s in ("onion", "garlic") if any(words_in(b, SUBJECT_WORDS[s]) for b in bad)]
        other = [b for b in bad if not words_in(b, ("onion", "onions", "fried onions", "garlic"))]
        if (facts.get("jain") is False and not facts.get("jain_on_request")) or other or \
                any(removable(item, s) == "no" for s in allium):
            return {"status": "impossible", "notes": [], "why": bad or ["not Jain-compatible"]}
        if allium and all(removable(item, s) == "yes" for s in allium):
            return {"status": "note", "notes": [REMOVAL_NOTE[s] for s in allium] + ["diet:jain"], "why": bad}
        if allium:
            return {"status": "verify_soft", "notes": ["diet:jain"], "why": bad}
        return {"status": "verify_soft", "notes": ["diet:jain"], "why": ["not recorded"]}
    return {"status": "ok", "notes": [], "why": None}


def applicable(restrictions, who=None):
    """Restrictions that apply to a dish ordered for ``who`` (None = the speaker / the table)."""
    out = []
    for r in restrictions or []:
        if r["kind"] in ("preference", "limit"):
            continue
        if r["scope"] == "table" or (r["scope"] == "self" and who is None) or (r["scope"] == "other" and who
                                                                                 and who == r.get("who")):
            out.append(r)
    return out


def assess(item, restrictions):
    """Combined effect of all applicable restrictions on one dish (worst status wins; notes merged in order)."""
    order = ("ok", "verify_soft", "note", "verify", "impossible", "excluded")
    status, notes, reasons = "ok", [], []
    for r in restrictions:
        e = effect(item, r)
        if order.index(e["status"]) > order.index(status):
            status = e["status"]
        notes += e["notes"]
        if e["status"] != "ok":
            reasons.append({"restriction": r, **e})
    return {"status": status, "notes": list(dict.fromkeys(notes)), "reasons": reasons}


# ---------------------------------------------------------------------------------------------------------------------
# Constraint filtering and ranking
# ---------------------------------------------------------------------------------------------------------------------
# constraints: {"max_kcal", "min_protein_g", "max_fat_g", "max_carbs_g", "max_sugar_g", "max_price_paise",
#               "price_soft", "kcal_scope" ("dish" | "meal"), "category", "goals": [...], "exclude": [subjects]}
NUMERIC = (("max_kcal", "kcal", "max"), ("min_protein_g", "protein_g", "min"), ("max_fat_g", "fat_g", "max"),
           ("max_carbs_g", "carbs_g", "max"), ("max_sugar_g", "sugar_g", "max"))
GOAL_KEYS = {"high_protein": ("protein_g", True), "low_fat": ("fat_g", False), "low_calorie": ("kcal", False),
             "low_carb": ("carbs_g", False), "low_oil": ("oil_ml", False), "low_sugar": ("sugar_g", False),
             "lighter": ("kcal", False)}
HIGH_PROTEIN_MIN = 10  # g per serving: below this a dish is not offered as "high protein" (ranking only above it).


def candidates(items, constraints, restrictions, cart_kcal=None, exclude_ids=()):
    """Deterministic filter. Returns (suitable [(item, assessment)], excluded [{id, reasons}])."""
    suitable, excluded = [], []
    goals = constraints.get("goals") or []
    for item in items.values():
        reasons = []
        if not item.get("available") or item.get("archived"):
            continue  # Never offered; not worth reporting.
        if item["id"] in exclude_ids:
            continue
        if constraints.get("category") and item["category"] != constraints["category"]:
            continue
        if constraints.get("max_price_paise") and not constraints.get("price_soft") \
                and item["price_paise"] > constraints["max_price_paise"]:
            reasons.append("over budget")
        for key, nutrient, direction in NUMERIC:
            limit = constraints.get(key)
            if limit is None:
                continue
            if key == "max_kcal" and constraints.get("kcal_scope") == "meal" and cart_kcal is not None:
                limit = limit - cart_kcal
            v = value(item, nutrient)
            if v is None:
                reasons.append(f"{NUTRIENTS[nutrient][1]} not recorded")
            elif (direction == "max" and v > limit) or (direction == "min" and v < limit):
                reasons.append(f"{NUTRIENTS[nutrient][1]} {number(v)} {NUTRIENTS[nutrient][0]}")
        for goal in goals:
            nutrient, _ = GOAL_KEYS.get(goal, (None, None))
            if nutrient and value(item, nutrient) is None:
                reasons.append(f"{NUTRIENTS[nutrient][1]} not recorded")
            if goal == "high_protein" and (value(item, "protein_g") or 0) < HIGH_PROTEIN_MIN \
                    and value(item, "protein_g") is not None:
                reasons.append(f"protein {number(value(item, 'protein_g'))} g")
        for subject in constraints.get("exclude") or []:
            state, _ = contains(item, subject)
            if state in ("yes", "may") and removable(item, subject) != "yes":
                reasons.append(f"contains {subject}")
        verdict = assess(item, restrictions)
        if verdict["status"] in ("impossible", "excluded"):
            reasons.append("; ".join(f'{r["restriction"]["subject"]}: {", ".join(r["why"] or [])}'
                                     for r in verdict["reasons"] if r["status"] in ("impossible", "excluded")))
        elif verdict["status"] == "verify" and any(r["restriction"]["kind"] == "allergy" and r["status"] == "verify"
                                                   for r in verdict["reasons"]):
            # Recommendations never include a dish with a known, possible or unrecorded allergen conflict.
            reasons.append("allergy: " + "; ".join(
                f'{r["restriction"]["subject"]} ({", ".join(r["why"] or [])})' for r in verdict["reasons"]
                if r["restriction"]["kind"] == "allergy"))
        elif verdict["status"] == "verify_soft":
            reasons.append("diet suitability not recorded")
        if reasons:
            excluded.append({"id": item["id"], "reasons": reasons})
        else:
            suitable.append((item, verdict))
    return suitable, excluded


def rank(suitable, constraints):
    goals = list(constraints.get("goals") or [])
    if constraints.get("min_protein_g") and "high_protein" not in goals:
        goals.append("high_protein")
    if constraints.get("max_kcal") is not None and not goals:
        goals.append("low_calorie")
    if constraints.get("max_fat_g") is not None and "low_fat" not in goals:
        goals.append("low_fat")

    def key(entry):
        item, verdict = entry
        score = []
        for goal in goals:
            nutrient, higher = GOAL_KEYS.get(goal, (None, None))
            if not nutrient:
                continue
            v = value(item, nutrient)
            v = (float("inf") if not higher else float("-inf")) if v is None else v
            score.append(-v if higher else v)
        soft_over = (constraints.get("price_soft") and constraints.get("max_price_paise")
                     and item["price_paise"] > constraints["max_price_paise"])
        # Fewer kitchen requests first (a dish that needs nothing changed is the simpler answer), then price.
        return (bool(soft_over), *score, verdict["status"] != "ok", item["price_paise"])
    return sorted(suitable, key=key)


# ---------------------------------------------------------------------------------------------------------------------
# Turn-scoped state for ordering.add: the session's applicable restrictions, so every cart addition this turn (whatever
# layer planned it) carries the right kitchen notes. Set by conversation.converse; empty for ordinary customers.
# ---------------------------------------------------------------------------------------------------------------------
ACTIVE = contextvars.ContextVar("dietary_active", default=None)


def begin(restrictions, acknowledged=(), who=None):
    state = {"restrictions": list(restrictions or []), "acknowledged": set(acknowledged), "who": who,
             "applied": [], "conflicts": []}
    ACTIVE.set(state)
    return state


def end():
    ACTIVE.set(None)


def notes_for(item):
    """Notes the session's restrictions require on ``item`` (ordering.add). Raises DietaryConflict for a dish the
    customer has not yet been told is incompatible (impossible / excluded), once; a repeated explicit request is
    honoured with the restriction noted for the kitchen."""
    state = ACTIVE.get()
    if not state or not state["restrictions"]:
        return []
    verdict = assess(item, applicable(state["restrictions"], state.get("who")))
    if verdict["status"] in ("impossible", "excluded") and item["id"] not in state["acknowledged"]:
        state["conflicts"].append({"id": item["id"], **verdict})
        raise DietaryConflict(item["id"])
    if verdict["notes"] or verdict["status"] != "ok":
        state["applied"].append({"id": item["id"], **verdict})
    return verdict["notes"]


class DietaryConflict(ValueError):
    pass


def required_notes(item):
    """Notes the session's declared restrictions require on this dish (no conflict raised): kept when a customer
    changes or clears the line's other preparation notes."""
    state = ACTIVE.get()
    if not state or not state.get("restrictions"):
        return []
    return assess(item, applicable(state["restrictions"], state.get("who")))["notes"]
