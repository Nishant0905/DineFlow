"""One dietary turn: answer, recommend, note, or prepare an order (docs/DIETARY_INTELLIGENCE.md).

Called by conversation.converse only when diet_reading.relevant() says the words could need it, or when the session has
established a dietary restriction (Level 3). Three levels of awareness, as conversation behaviour (no screens):

1. Ordinary ordering: nothing here runs; no restriction exists; the reply is the stable release's reply.
2. An enquiry (calories, ingredients, "is it fried?"): answered from the restaurant's data; nothing is remembered as a
   restriction ("What is the lowest-calorie dessert?" restricts nothing afterwards).
3. A declared restriction ("I'm lactose intolerant", "I'm allergic to peanuts"): kept in the session context only
   (never another table's, never across sessions), applied to recommendations and to every dish added (ordering.add
   via dietary.ACTIVE), mentioned only when it changes something.

Numbers come from dietary.py arithmetic; the language model never computes them, and these replies are never
reworded by it (result["dietary_safety"]).
"""
import re
from dataclasses import dataclass, field
from time import time

from . import dietary as D
from . import notes as N
from . import spoken as spoken_forms
from .diet_reading import category_of, read
from .language import ASK_PREFIX, TERMS, message
from .ordering import cart, set_line, invalidate
from .recommend import names_joined, spoken_name

QUERY_TURNS = 3  # A follow-up refinement ("and less oily") within this many turns extends the previous request.
METHOD = {"steamed": ("steamed", "भाप में पका", "ಆವಿಯಲ್ಲಿ ಬೇಯಿಸಿದ್ದು"),
          "griddled": ("cooked on a griddle with a little oil", "तवे पर थोड़े तेल में बना", "ಕಾವಲಿಯಲ್ಲಿ ಸ್ವಲ್ಪ ಎಣ್ಣೆಯಲ್ಲಿ ಮಾಡಿದ್ದು"),
          "deep_fried": ("deep-fried", "तला हुआ", "ಕರಿದದ್ದು"),
          "shallow_fried": ("shallow-fried", "कम तेल में तला", "ಸ್ವಲ್ಪ ಎಣ್ಣೆಯಲ್ಲಿ ಕರಿದದ್ದು"),
          "grilled": ("grilled", "ग्रिल किया हुआ", "ಗ್ರಿಲ್ ಮಾಡಿದ್ದು"),
          "tandoor": ("cooked in the tandoor, not fried", "तंदूर में बना, तला नहीं", "ತಂದೂರಿನಲ್ಲಿ ಬೇಯಿಸಿದ್ದು, ಕರಿದದ್ದಲ್ಲ"),
          "simmered": ("simmered", "धीमी आँच पर पका", "ನಿಧಾನವಾಗಿ ಬೇಯಿಸಿದ್ದು"),
          "dum": ("slow-cooked dum style", "दम पर पका", "ದಮ್ ಶೈಲಿಯಲ್ಲಿ ಬೇಯಿಸಿದ್ದು"),
          "brewed": ("brewed", "ब्रू किया हुआ", "ತಯಾರಿಸಿದ ಪಾನೀಯ"),
          "stir_fried": ("stir-fried", "कड़ाही में भुना", "ಹುರಿದದ್ದು"), "baked": ("baked", "बेक किया", "ಬೇಕ್ ಮಾಡಿದ್ದು"),
          "none": ("served without cooking", "बिना पकाए परोसा", "ಬೇಯಿಸದೆ ಕೊಡುವುದು")}
NUTRIENT_KEYS = {"calories": "kcal", "protein": "protein_g", "fat": "fat_g", "carbs": "carbs_g", "fibre": "fibre_g",
                 "sugar": "sugar_g", "sodium": "sodium_mg"}
NUTRIENT_LABEL = {"kcal": ("calories", "कैलोरी", "ಕ್ಯಾಲೊರಿ"), "protein_g": ("protein", "प्रोटीन", "ಪ್ರೋಟೀನ್"),
                  "fat_g": ("fat", "वसा", "ಕೊಬ್ಬು"), "carbs_g": ("carbohydrates", "कार्बोहाइड्रेट", "ಕಾರ್ಬೋಹೈಡ್ರೇಟ್"),
                  "fibre_g": ("fibre", "फाइबर", "ಫೈಬರ್"), "sugar_g": ("sugar", "चीनी", "ಸಕ್ಕರೆ"),
                  "sodium_mg": ("sodium", "सोडियम", "ಸೋಡಿಯಂ"), "oil_ml": ("cooking oil", "तेल", "ಎಣ್ಣೆ")}
UNIT = {"kcal": "kcal", "protein_g": "g", "fat_g": "g", "carbs_g": "g", "fibre_g": "g", "sugar_g": "g", "sodium_mg": "mg",
        "oil_ml": "ml"}
# Kinds of food a customer may ask for that the menu might not have ("tandoori roti"): words for the kind, and the menu
# words or recorded facts that make a dish the same kind. Used only to pick an available alternative to mention.
FOOD_KINDS = {
    "bread": ("roti rotis chapati chapathi naan nan kulcha paratha parotta phulka bread puri poori bhatura bhakri "
              "रोटी चपाती नान पराठा पूरी ರೊಟ್ಟಿ ಚಪಾತಿ ನಾನ್ ಪರೋಟ", ("naan", "roti", "paratha", "kulcha", "bread")),
    "rice": ("rice pulao pulav biryani fried jeera khichdi चावल पुलाव ಅನ್ನ ಪುಲಾವ್ ಚಿತ್ರಾನ್ನ", ("biryani", "rice", "pulao")),
    "dosa": ("dosa dose uttapam uthappam appam pesarattu set डोसा ದೋಸೆ", ("dosa",)),
    "idli": ("idli idly इडली ಇಡ್ಲಿ", ("idli",)),
    "curry": ("curry masala gravy sabzi sabji korma kadai kadhai makhani dal daal sambar रसम सब्जी करी दाल ಸಾರು ಪಲ್ಯ",
              ("masala", "dal", "curry")),
    "hot_drink": ("tea chai coffee latte cappuccino espresso kaapi कॉफी चाय ಕಾಫಿ ಚಹಾ", ("coffee", "chai", "tea")),
    "cold_drink": ("juice lassi soda cola coke pepsi lemonade milkshake shake buttermilk chaas nimbu sharbat जूस लस्सी "
                   "ಜ್ಯೂಸ್ ಮಜ್ಜಿಗೆ", ("soda", "lime")),
    "dessert": ("ice cream kulfi halwa kheer payasam rasgulla jalebi cake mysore pak barfi ladoo laddu हलवा खीर "
                "ಪಾಯಸ ಹಲ್ವಾ", ("jamun", "kesari", "halwa")),
    "starter": ("kebab kabab pakora bhaji samosa cutlet 65 fries tikka manchurian chilli पकौड़ा समोसा ಬಜ್ಜಿ",
                ("tikka", "manchurian")),
    "noodles": ("noodles hakka chowmein chow mein नूडल्स ನೂಡಲ್ಸ್", ("manchurian",)),
}


@dataclass
class Pre:
    outcome: object = None          # dialogue.Outcome when this turn is answered here
    proceed: bool = False           # let the ordinary pipeline run (an order), with session restrictions applied
    suffix: list = field(default_factory=list)
    who: str | None = None
    diagnostics: dict = field(default_factory=dict)
    dietary_reply: bool = False


def L(language):
    return lambda key, **data: message(language, key, **data)


def lang_index(language):
    return {"hi-IN": 1, "kn-IN": 2}.get(language, 0)


def term(language, word):
    entry = TERMS.get(word)
    return entry[lang_index(language) - 1] if entry and lang_index(language) else word


def terms(language, words):
    return ", ".join(dict.fromkeys(term(language, w) for w in words))


def name(item, language):
    return spoken_name(item, language)


def profile(context, create=False):
    if create and "dietary" not in context:
        context["dietary"] = {"restrictions": [], "limits": {}, "acknowledged": []}
    return context.get("dietary")


def subject_label(language, subject):
    key = f"subject_{subject}"
    try:
        return message(language, key)
    except KeyError:
        return subject.replace("_", " ")


def quality_note(language, entries):
    qualities = {D.quality(item) for item in entries}
    if "demo_estimate" in qualities:
        return message(language, "d_demo")
    if "restaurant_estimate" in qualities:
        return message(language, "d_restaurant_estimate")
    return ""


def fmt(key, v, language):
    unit = UNIT[key]
    label = NUTRIENT_LABEL[key][lang_index(language)]
    return f"{D.number(v)} {unit}" if key == "kcal" else f"{D.number(v)} {unit} {label}"


def unit_phrase(item, language):
    n = item.get("nutrition") or {}
    size, unit = n.get("serving_size"), n.get("serving_unit")
    if not unit:
        return ""
    return message(language, "d_per_serving", unit=f"{D.number(size)} {unit}" if size not in (None, 1) else unit)


# ---------------------------------------------------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------------------------------------------------
def pre_turn(db, session, raw, language, items, current, context, memory, money, original=None):
    from .dialogue import Outcome, commit as commit_plan
    reading = read(raw, items)
    label = L(language)
    prof = profile(context)
    turn = memory.get("turn", 0)
    diag = {"activated": False, "reading": reading.summary()}
    pre = Pre(who=reading.who, diagnostics=diag)
    in_cart = {l["item_id"] for l in current["items"]}
    state_now = "AWAITING_CONFIRMATION" if current["requires_confirmation"] else ("CART_ACTIVE" if current["items"]
                                                                                  else "BROWSING")

    def done(intent, reply, state=None, kind="answer"):
        diag.update(activated=True, kind=kind)
        pre.outcome = Outcome(intent, reply, state or state_now)
        pre.dietary_reply = True
        return pre

    # A bare allergen after "Which allergen should I avoid?" answers that question.
    if prof and prof.get("ask_allergen") and not reading.declarations:
        from .diet_reading import subjects_in
        from .understanding import normalize
        found = [s for _, s in subjects_in(normalize(raw)) if s in D.ALLERGENS or s in ("lactose", "paneer")]
        if found:
            reading.declarations = [{"kind": "allergy", "subject": "milk" if s in ("lactose", "paneer") else s,
                                     "scope": "self", "who": None, "severe": False} for s in dict.fromkeys(found)]
            reading.recommend = reading.recommend or bool(prof.get("ask_allergen_recommend"))
    if prof:
        prof.pop("ask_allergen", None)
        recommend_after = prof.pop("ask_allergen_recommend", False)
    else:
        recommend_after = False

    # ------------------------------------------------------------------------------------------- reset / retractions
    if reading.reset:
        if prof:
            prof["restrictions"], prof["limits"] = [], {}
        return done("UNKNOWN_INTENT", label("d_reset"), kind="reset")
    if reading.retractions and prof:
        removed = []
        for kind, subject in reading.retractions:
            keep = []
            same = {subject, "lactose"} if subject in ("milk", "lactose") and kind != "allergy" else {subject}
            for r in prof["restrictions"]:
                if r["subject"] in same and (kind is None or r["kind"] == kind or
                                                (kind == "allergy" and r["kind"] in ("allergy", "intolerance"))):
                    removed.append(restriction_label(language, r))
                else:
                    keep.append(r)
            prof["restrictions"] = keep
        if removed:
            return done("UNKNOWN_INTENT", label("d_retracted", subject=names_joined(
                list(dict.fromkeys(removed)), language)), kind="retract")
    # ------------------------------------------------------------------------------------------------ declarations
    if reading.declarations:
        prof = profile(context, create=True)
        for d in reading.declarations:
            prof["restrictions"] = [r for r in prof["restrictions"] if not (
                r["subject"] == d["subject"] and r.get("who") == d.get("who") and
                (r["kind"] == d["kind"] or {r["kind"], d["kind"]} <= {"exclusion", "dislike", "intolerance", "allergy"}))]
            prof["restrictions"].append(d)
        diag["established"] = reading.declarations
        state = D.ACTIVE.get()
        if state is not None:
            state["restrictions"] = list(prof["restrictions"])
        cart_notes = apply_to_cart(db, session["id"], items, current, prof["restrictions"], language)
        acks = [acknowledge(d, language) for d in reading.declarations]
        acks = [a for a in dict.fromkeys(acks) if a]
        assigned = re.search(r"(?:is|are) for (?:me|him|her|them|my |मेरे|उसके|ಅವ)", reading.text)
        if assigned and reading.dishes:
            target_who = None if re.search(r"for me(?: |$)", reading.text) else reading.who
            mine = [l for l in current["items"] if l["item_id"] in reading.dishes]
            if mine:
                # "The idli is for her": that line gets her restrictions now.
                said = apply_to_cart(db, session["id"], items, {"items": mine}, prof["restrictions"], language,
                                     who=target_who)
                return done("MODIFY_ITEM", " ".join([*acks[:1], *said]) or label("d_noted_short"), kind="assign")
            reading.order = True
            pre.who = target_who
            state = D.ACTIVE.get()
            if state is not None:
                state["who"] = target_who
            from .dialogue import commit as commit_plan
            from .understanding import qty
            count = qty(reading.text) if len(reading.dishes) == 1 else None
            ops = [{"op": "add", "item": key, "qty": count if count and 1 <= count <= 20 else 1,
                    "instruction": N.join([c for _, c in reading.notes if not c.startswith("-")])}
                   for key in reading.dishes]
            diag.update(activated=True, kind="declare_and_order")
            outcome = commit_plan(db, session["id"], ops, items, current, memory, language, money, False, context)
            outcome.reply = " ".join([*acks[:1], outcome.reply])
            pre.outcome, pre.dietary_reply = outcome, True
            return pre
        if reading.question and not reading.order:
            reply = answer(db, session, reading, raw, items, current, context, memory, language, money, diag)
            if reply:
                return done("ASK_INGREDIENTS", " ".join([*acks[:1], *cart_notes, reply]), kind="declare_and_question")
        if reading.order:
            pre.proceed = True
            pre.suffix = acks + cart_notes
            diag.update(activated=True, kind="declare_and_order")
            return pre
        if reading.recommend or recommend_after or reading.constraints.get("goals") or any(
                k in reading.constraints for k in ("max_kcal", "min_protein_g", "max_fat_g", "max_price_paise")):
            reply = recommend(items, reading.constraints, prof, current, context, memory, language, money, turn, diag,
                              who=reading.who)
            others = [a for d, a in zip(reading.declarations, [acknowledge(d, language) for d in reading.declarations])
                      if d["scope"] == "other"]
            return done("RECOMMEND_FOOD", " ".join([*others[:1], *cart_notes, reply]), kind="declare_and_recommend")
        return done("UNKNOWN_INTENT", " ".join(acks + cart_notes) or label("d_noted_short"), kind="declare")
    if reading.ask_allergen:
        allergies = [r for r in (prof or {}).get("restrictions", []) if r["kind"] == "allergy"]
        if not allergies:
            p = profile(context, create=True)
            p["ask_allergen"] = True
            p["ask_allergen_recommend"] = reading.recommend
            return done("UNKNOWN_INTENT", label("d_ask_allergen"), kind="ask_allergen")
        reading.recommend = True
    # --------------------------------------------------------------------------------------------- continuing limits
    if reading.limits:
        prof = profile(context, create=True)
        prof["limits"].update(reading.limits)
        diag["established_limits"] = dict(reading.limits)
        if reading.recommend or reading.explicit_ask:
            reply = recommend(items, reading.constraints, prof, current, context, memory, language, money, turn, diag)
            return done("RECOMMEND_FOOD", reply, kind="limit_and_recommend")
        known = D.total([(items[l["item_id"]], l["quantity"]) for l in current["items"] if l["item_id"] in items], "kcal")
        if current["items"] and known["complete"]:
            return done("UNKNOWN_INTENT", label("d_noted_limit_cart", kcal=D.number(reading.limits["max_kcal"]),
                                                cart=D.number(known["known"])), kind="limit")
        return done("UNKNOWN_INTENT", label("d_noted_limit", kcal=D.number(reading.limits["max_kcal"])), kind="limit")
    # --------------------------------------------------------------------------------------------------- questions
    if reading.question:
        reply = answer(db, session, reading, raw, items, current, context, memory, language, money, diag)
        if reply:
            intent = {"availability": "ASK_AVAILABILITY", "nutrient": "ASK_INGREDIENTS"}.get(
                reading.question["kind"], "ASK_INGREDIENTS")
            if reading.question["kind"] == "can_without" and diag.get("cart_changed"):
                intent = "MODIFY_ITEM"
                state_now = "CART_ACTIVE"
            return done(intent, reply, kind=f'question:{reading.question["kind"]}')
    # ------------------------------------------------------------------------------- a diet named inside an order
    diets = reading.constraints.get("diets") or []
    if reading.order and diets and reading.dishes:
        unclear = []
        for key in reading.dishes:
            for diet in diets:
                effect = D.diet_effect(items[key], diet)
                if effect["status"] not in ("ok", "note"):
                    unclear.append((items[key], diet, effect))
        if unclear:
            # "One jain rava dosa" when Jain suitability is not recorded (or not possible): nothing is added on a guess.
            item, diet, effect = unclear[0]
            text = suitability(item, diet, effect, language)
            if item.get("available") and effect["status"] == "verify_soft":
                context["offer"] = {"ops": [{"op": "add", "item": item["id"], "qty": 1, "instruction": ""}],
                                    "kind": "suggestion", "at": time()}
                text += " " + label("d_offer_anyway")
            return done("ASK_INGREDIENTS", text, kind="diet_in_order")
        # Suitable (possibly by request: "Jain" -> no onion): added now with the kitchen notes, said back once.
        from .dialogue import commit as commit_plan
        from .understanding import qty
        count = qty(reading_text(raw))
        ops = []
        for key in reading.dishes:
            notes = [t for diet in diets for t in D.diet_effect(items[key], diet)["notes"]]
            ops.append({"op": "add", "item": key, "qty": count if count and 1 <= count <= 20 and len(reading.dishes) == 1
                        else 1, "instruction": N.join(notes)})
        diag.update(activated=True, kind="diet_in_order")
        pre.outcome = commit_plan(db, session["id"], ops, items, current, memory, language, money, False, context)
        pre.dietary_reply = True
        return pre
    # ------------------------------------------------------------------------------------------------ recommendation
    budget_only = (reading.constraints and set(reading.constraints) <= {"max_price_paise", "price_soft", "category"}
                   and not reading.declarations and not reading.notes and not reading.note_removals
                   and not (prof and (prof.get("restrictions") or prof.get("limits"))))
    if budget_only:
        return None  # A budget or menu question with nothing dietary: the stable recommender answers it as before.
    query = (prof or {}).get("query")
    fresh = query and turn - query.get("turn", -99) <= QUERY_TURNS
    refinement = fresh and reading.constraints and not reading.dishes and not reading.generic and (
        not reading.explicit_ask or re.match(r"^(?:and|also|but|only|just|something|anything|make it|now)\b",
                                             raw.strip().lower()))
    if reading.recommend or refinement or (reading.explicit_ask and prof and prof.get("restrictions")
                                           and not reading.dishes and not reading.question):
        constraints = dict(reading.constraints)
        if refinement:
            merged = dict(query["constraints"])
            merged["goals"] = list(dict.fromkeys([*(merged.get("goals") or []), *(constraints.get("goals") or [])]))
            merged["exclude"] = list(dict.fromkeys([*(merged.get("exclude") or []), *(constraints.get("exclude") or [])]))
            for k, v in constraints.items():
                if k not in ("goals", "exclude"):
                    merged[k] = v
            constraints = {k: v for k, v in merged.items() if v not in ([], None)}
        reply = recommend(items, constraints, prof or {}, current, context, memory, language, money, turn, diag)
        return done("RECOMMEND_FOOD", reply, kind="recommend")
    # --------------------------------------------------------------------------------------------- preparation notes
    planned = plan_notes(db, session, raw, reading, items, current, context, memory, language, money, diag)
    if planned is not None:
        if planned == "proceed":
            pre.proceed = True
            diag.update(activated=True, kind="notes_to_planner")
            return pre
        diag.update(activated=True, kind="notes")
        pre.outcome = planned
        return pre
    if reading.order and prof and prof.get("restrictions"):
        pre.proceed = True  # Level 3 order: the ordinary planner adds it; ordering.add attaches the notes.
        diag.update(activated=True, kind="order_with_restrictions")
        return pre
    return None


# ---------------------------------------------------------------------------------------------------------------------
def acknowledge(d, language):
    label = L(language)
    subject = subject_label(language, d["subject"])
    if d["kind"] == "allergy":
        if d["scope"] == "other":
            who = re.sub(r"^my ", "your ", d.get("who") or "")
            return label("d_noted_allergy_other", who=who if who not in ("her", "him", "he", "she") else
                         {"her": "her", "she": "her"}.get(who, "him"), subject=subject)
        return label("d_noted_allergy", subject=subject)
    if d["kind"] == "intolerance":
        return label("d_noted_intolerance", subject=subject)
    if d["kind"] == "diet":
        return label("d_noted_diet", subject=subject)
    if d["kind"] == "exclusion":
        return label("d_noted_exclusion", subject=subject)
    if d["kind"] == "dislike":
        return label("d_noted_dislike", subject=subject)
    if d["kind"] == "preference" and d["subject"] == "low_oil":
        return label("d_noted_low_oil")
    return label("d_noted_short")


def apply_to_cart(db, sid, items, current, restrictions, language, who=None):
    """A restriction declared after dishes were added: their notes are updated now (never silently forgotten)."""
    said = []
    applicable = D.applicable(restrictions, who)
    changed = False
    for line in current["items"]:
        item = items.get(line["item_id"])
        if not item:
            continue
        verdict = D.assess(item, applicable)
        if verdict["status"] in ("impossible", "excluded"):
            why = ", ".join(sorted({w for r in verdict["reasons"] for w in (r["why"] or [])}))
            said.append(message(language, "d_cart_conflict", item=name(item, language), why=why))
            continue
        wanted = N.merge(line["instruction"], verdict["notes"])
        if wanted == line["instruction"]:
            continue
        from .ordering import stored_preparation, OrderProblem
        try:
            wanted = stored_preparation(item, wanted)
        except OrderProblem:
            continue
        if wanted == line["instruction"]:
            continue
        set_line(db, sid, line["item_id"], 0, line["unit_price_paise"], line["instruction"])
        existing = next((l for l in cart(db, sid)["items"] if l["item_id"] == line["item_id"]
                         and l["instruction"] == wanted), None)
        set_line(db, sid, line["item_id"], line["quantity"] + (existing["quantity"] if existing else 0),
                 line["unit_price_paise"], wanted)
        changed = True
        added = [t for t in N.split(wanted) if t not in N.split(line["instruction"])]
        visible = [t for t in added if not t.startswith(("allergy:", "intolerance:", "diet:"))] or added
        said.append(message(language, "d_cart_notes", item=name(item, language), notes=message(language, "|".join(visible))))
    if changed:
        invalidate(db, sid)
    return said


# ---------------------------------------------------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------------------------------------------------
def recommend(items, constraints, prof, current, context, memory, language, money, turn, diag, who=None):
    from . import memory as mem
    label = L(language)
    restrictions = D.applicable(prof.get("restrictions"), who)
    c = dict(constraints)
    for diet in c.pop("diets", []) or []:
        restrictions = [*restrictions, D.restriction("diet", diet, "self")]
    for subject in c.get("exclude") or []:
        if subject in ("sugar",):
            c.setdefault("goals", []).append("low_sugar")
    limits = prof.get("limits") or {}
    if "max_kcal" in limits and "max_kcal" not in c:
        c["max_kcal"], c["kcal_scope"] = limits["max_kcal"], "meal"
    if prof.get("restrictions") and any(r["subject"] == "low_oil" for r in prof["restrictions"]):
        c.setdefault("goals", [])
        if "low_oil" not in c["goals"]:
            c["goals"].append("low_oil")
    cart_kcal = None
    if c.get("kcal_scope") == "meal":
        known = D.total([(items[l["item_id"]], l["quantity"]) for l in current["items"] if l["item_id"] in items], "kcal")
        cart_kcal = known["known"] if known["complete"] else None
        if not known["complete"]:
            c["kcal_scope"] = "dish"  # Unknown cart calories: never pretend to know what is left.
    in_cart = {l["item_id"] for l in current["items"]}
    suitable, excluded = D.candidates(items, c, restrictions, cart_kcal=cart_kcal)
    ranked = D.rank(suitable, c)
    fresh = [e for e in ranked if e[0]["id"] not in in_cart] or ranked
    chosen = fresh[:3]
    diag.update(constraints=c, restrictions=restrictions, candidates=[e[0]["id"] for e in ranked],
                excluded=excluded[:20], cart_kcal=cart_kcal)
    prof_store = context.setdefault("dietary", {"restrictions": [], "limits": {}, "acknowledged": []})
    prof_store["query"] = {"constraints": {k: v for k, v in constraints.items()}, "turn": turn}
    if not chosen:
        reply = label("d_none")
        closest = closest_miss(items, c, restrictions, cart_kcal, excluded, language, money)
        return f"{reply} {closest}".strip()
    shown = [describe_option(item, verdict, c, language, money) for item, verdict in chosen]
    reply = label("d_rec", options=names_joined(shown, language))
    extras = [f"{line}." for line in (note_option(item, verdict, language) for item, verdict in chosen) if line]
    ids = [item["id"] for item, _ in chosen]
    diag["recommended"] = ids
    context["recommendations"] = ids
    mem.recommend(memory, ids)
    if len(ids) == 1:
        context["offer"] = {"ops": [{"op": "add", "item": ids[0], "qty": 1, "instruction": ""}], "kind": "suggestion",
                            "at": time()}
    allergic = [r for r in restrictions if r["kind"] == "allergy"]
    if allergic:
        extras.append(label("d_rec_allergy", subject=names_joined(
            [subject_label(language, r["subject"]) for r in allergic], language)))
    numbers = any(k in c for k in ("max_kcal", "min_protein_g", "max_fat_g", "max_carbs_g")) or c.get("goals")
    q = quality_note(language, [item for item, _ in chosen]) if numbers else ""
    if c.get("kcal_scope") == "meal" and cart_kcal:
        extras.append(label("d_limit_left", left=D.number(c["max_kcal"] - cart_kcal), limit=D.number(c["max_kcal"])))
    return " ".join([reply, *extras, q]).strip()


def describe_option(item, verdict, c, language, money):
    parts = []
    goals = c.get("goals") or []
    if c.get("min_protein_g") or "high_protein" in goals:
        parts.append(fmt("protein_g", D.value(item, "protein_g"), language))
    if c.get("max_kcal") is not None or "low_calorie" in goals or "lighter" in goals:
        parts.append(fmt("kcal", D.value(item, "kcal"), language))
    if c.get("max_fat_g") is not None or "low_fat" in goals:
        parts.append(fmt("fat_g", D.value(item, "fat_g"), language))
    if c.get("max_carbs_g") is not None or "low_carb" in goals:
        parts.append(fmt("carbs_g", D.value(item, "carbs_g"), language))
    if "low_sugar" in goals and D.value(item, "sugar_g") is not None:
        parts.append(fmt("sugar_g", D.value(item, "sugar_g"), language))
    if "low_oil" in goals:
        method = (D.info(item).get("cooking_method"))
        if D.value(item, "oil_ml") is not None:
            parts.append(fmt("oil_ml", D.value(item, "oil_ml"), language))
        if method in METHOD:
            parts.append(METHOD[method][lang_index(language)])
    if c.get("max_price_paise"):
        parts.append(money(item["price_paise"]))
    shown = name(item, language)
    return f"{shown} ({', '.join(p for p in parts if p)})" if parts else shown


def note_option(item, verdict, language):
    """What the kitchen would be asked for, said once: "Chicken Tikka's usual recipe has yogurt; the kitchen can use
    lemon and spice marinade instead"."""
    requests = [t for t in verdict["notes"] if not N.is_flag(t)]
    if verdict["status"] != "note" or not requests:
        return ""
    why = terms(language, sorted({w for r in verdict["reasons"] for w in (r["why"] or []) if w not in ("not recorded",)}))
    for t in requests:
        subject = N.REQUEST_SUBJECT.get(N.code_of(t))
        sub = D.substitution(item, subject) if subject else None
        if sub:
            return message(language, "d_rec_usual", item=name(item, language), why=why or term(language, sub[0]),
                           replacement=sub[1])
    return message(language, "d_rec_request", item=name(item, language), why=why,
                   notes=message(language, "|".join(requests)))


def restriction_label(language, r):
    subject = subject_label(language, r["subject"])
    key = {"allergy": "r_allergy", "intolerance": "r_intolerance", "diet": "r_diet", "exclusion": "r_exclusion",
           "dislike": "r_exclusion"}.get(r["kind"])
    return message(language, key, subject=subject) if key else subject


def closest_miss(items, c, restrictions, cart_kcal, excluded, language, money):
    """Transparent alternative when nothing qualifies: the dish that fails only a soft or one numeric limit -- never
    one excluded for an allergy, a diet or an ingredient the customer cannot have."""
    hard = ("allergy", "contains", "diet", "not vegetarian", "suitability")
    best = None
    for entry in excluded:
        reasons = entry["reasons"]
        if any(any(h in r for h in hard) for r in reasons) or len(reasons) != 1 or "not recorded" in reasons[0]:
            continue
        if entry["id"] not in items:
            continue
        key = reasons[0]
        best = best or (items[entry["id"]], key)
    if not best:
        return ""
    item, why = best
    return message(language, "d_closest", item=name(item, language), why=why)


# ---------------------------------------------------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------------------------------------------------
def targets(reading, items, context, memory, current):
    ids = list(reading.dishes)
    for group in reading.generic:
        ids += sorted(group, key=lambda k: list(items).index(k) if k in items else 0)
    if not ids:
        focus = (memory.get("focus") or [])[-1:] or ([context["last_item"]] if context.get("last_item") else [])
        ids = [k for k in focus if k in items]
    return list(dict.fromkeys(ids))


def answer(db, session, reading, raw, items, current, context, memory, language, money, diag):
    from . import memory as mem
    q = reading.question
    label = L(language)
    kind = q["kind"]
    ids = targets(reading, items, context, memory, current)
    prof = profile(context) or {}
    if kind == "availability":
        return availability(reading, items, prof, context, memory, language, money, diag)
    if kind == "nutrient":
        return nutrient_answer(q, ids, reading, items, current, context, memory, language, money, diag)
    if kind == "compare":
        return compare_answer(q, reading, ids if (reading.dishes or reading.generic) else [], items, prof, language, diag)
    if not ids:
        return label("d_which_dish")
    mem.mention(memory, ids[:1])
    context["last_item"] = ids[0]
    out = []
    allergies = {r["subject"] for r in prof.get("restrictions", []) if r["kind"] == "allergy"}
    for key in ids[:3]:
        item = items[key]
        n = name(item, language)
        facts = D.info(item)
        if kind == "contains":
            for subject in q["subjects"]:
                state, evidence = D.contains(item, subject)
                s = subject_label(language, subject)
                where = terms(language, evidence) if evidence else ""
                if state == "yes":
                    out.append(label("d_contains_yes", item=n, subject=s, where=where))
                elif state == "may":
                    out.append(label("d_contains_may", item=n, subject=s, where=where))
                elif state == "no":
                    out.append(label("d_contains_no", item=n, subject=s))
                else:
                    out.append(label("d_contains_unknown", item=n, subject=s))
                if subject in allergies or (subject in D.ALLERGENS and state != "no" and allergies):
                    out.append(label("d_verify_hint"))
                elif state in ("yes", "may", "no"):
                    out.append(facts_quality(item, language))
        elif kind == "ingredients":
            parts = list(dict.fromkeys(D.recorded_ingredients(item)))
            out.append(label("d_ingredients", item=n, ingredients=terms(language, parts) if parts else "—"))
            if facts.get("allergen_info") in ("partial", "unknown") or not facts:
                out.append(label("d_incomplete"))
        elif kind == "allergens":
            known = list(item.get("allergens") or [])
            maybe = [*(facts.get("potential_allergens") or []), *(facts.get("cross_contact") or [])]
            out.append(label("d_allergens", item=n, allergens=terms(language, known + [f"{m}?" for m in maybe]))
                       if known or maybe else label("d_allergens_none", item=n))
            if facts.get("allergen_info") != "complete":
                out.append(label("d_incomplete"))
        elif kind == "method":
            method = facts.get("cooking_method")
            out.append(label("d_method", item=n, method=METHOD[method][lang_index(language)]) if method in METHOD
                       else label("d_method_unknown", item=n))
        elif kind == "marinade":
            marinade = facts.get("marinade")
            out.append(label("d_marinade", item=n, marinade=terms(language, marinade)) if marinade
                       else label("d_marinade_none", item=n))
        elif kind == "flour":
            if facts.get("flour"):
                out.append(label("d_flour", item=n, flour=facts["flour"]))
            elif any("atta" in i or "whole wheat" in i for i in D.recorded_ingredients(item)):
                out.append(label("d_flour", item=n, flour="atta (whole wheat flour)"))
            elif any("maida" in i or "refined" in i for i in D.recorded_ingredients(item)):
                out.append(label("d_flour", item=n, flour="maida (refined wheat flour)"))
            elif any("wheat" in i for i in D.recorded_ingredients(item)):
                out.append(label("d_flour_wheat", item=n))
            else:
                out.append(label("d_flour_unknown", item=n))
        elif kind == "base":
            base = facts.get("base") or (", ".join(facts.get("main_ingredients") or []))
            out.append(label("d_base", item=n, base=base) if base else label("d_flour_unknown", item=n))
        elif kind in ("describe", "difference"):
            method = facts.get("cooking_method")
            text = item["descriptions"][language] if item.get("descriptions") else item.get("description", "")
            out.append(f"{n}: {text}".rstrip(".") + (f" ({METHOD[method][lang_index(language)]})" if method in METHOD
                                                     and kind == "difference" else "") + ".")
        elif kind == "suitable":
            for diet in q["diets"]:
                out.append(suitability(item, diet, D.diet_effect(item, diet), language))
            out.append(facts_quality(item, language))
        elif kind == "can_without":
            out.append(can_without(db, session, q["codes"], item, current, context, language, diag))
    return " ".join(o for o in out if o)


def facts_quality(item, language):
    """Ingredient or diet facts that are not restaurant-verified are said to be so (with a staff referral)."""
    quality = D.info(item).get("quality") or "unknown"
    if quality == "restaurant_verified":
        return ""
    return message(language, "d_estimate_facts" if quality == "restaurant_estimate" else "d_demo_facts")


def suitability(item, diet, effect, language):
    """Whether a dish suits a diet, from recorded facts only; unknown is said as unknown, with a staff referral."""
    label = L(language)
    n, d = name(item, language), subject_label(language, diet)
    status = effect["status"]
    if status == "ok":
        return label("d_suits", item=n, diet=d)
    if status == "note":
        return label("d_suits_with", item=n, diet=d, notes=message(language, "|".join(
            t for t in effect["notes"] if not N.is_flag(t))))
    if status in ("excluded", "impossible"):
        why = [w for w in (effect["why"] or []) if w not in ("not recorded",)]
        return label("d_suits_no", item=n, diet=d, why=terms(language, list(dict.fromkeys(why))) or d)
    return label("d_suits_unknown", item=n, diet=d)


def can_without(db, session, codes, item, current, context, language, diag):
    label = L(language)
    n = name(item, language)
    out, wanted = [], []
    for code in codes:
        note = message(language, code)
        subject = N.REQUEST_SUBJECT.get(code)
        try:
            stored = N.store(item, code)
        except N.Impossible as exc:
            out.append(label("d_can_no", item=n, note=note, ingredient=term(language, exc.ingredient)))
            continue
        if stored is None:
            out.append(label("d_can_absent", item=n, subject=subject_label(language, subject or code)))
            continue
        if code in item.get("customizations", []) and not stored.startswith(ASK_PREFIX):
            out.append(label("d_can_yes", item=n, note=note))
        else:
            sub = D.substitution(item, subject) if subject else None
            if sub:
                out.append(label("d_can_sub", item=n, note=note, replacement=sub[1]))
            elif not stored.startswith(ASK_PREFIX):
                out.append(label("d_can_yes", item=n, note=note))
            else:
                out.append(label("d_can_ask", item=n, note=note))
        wanted.append(stored)
    if wanted:
        lines = [l for l in current["items"] if l["item_id"] == item["id"]]
        if len(lines) == 1:
            line = lines[0]
            new = N.merge(line["instruction"], wanted)
            if new != line["instruction"]:
                sid = session["id"]
                set_line(db, sid, item["id"], 0, line["unit_price_paise"], line["instruction"])
                set_line(db, sid, item["id"], line["quantity"], line["unit_price_paise"], new)
                invalidate(db, sid)
                diag["cart_changed"] = True
                out = [label("d_line_notes", item=n, notes=message(language, new))]
        elif not lines and item.get("available"):
            context["offer"] = {"ops": [{"op": "add", "item": item["id"], "qty": 1, "instruction": N.join(wanted)}],
                                "kind": "suggestion", "at": time()}
            out.append(label("d_offer_that_way"))
    return " ".join(out)


def nutrient_answer(q, ids, reading, items, current, context, memory, language, money, diag):
    label = L(language)
    keys = [NUTRIENT_KEYS[n] for n in q["nutrients"] if n in NUTRIENT_KEYS] or ["kcal"]
    prof = profile(context) or {}
    limit = (prof.get("limits") or {}).get("max_kcal")
    lines = current["items"]
    entries = None
    if q.get("target") == "cart" or (q.get("target") == "that" and lines and changed_last_turn(memory)):
        if q.get("target") == "that":
            touched = {e["item"] for e in memory.get("events", []) if e.get("turn") == memory.get("turn")}
            chosen = [l for l in lines if l["item_id"] in touched] or lines
        else:
            chosen = lines
        if not chosen:
            return label("d_empty_order")
        entries = [(items[l["item_id"]], l["quantity"]) for l in chosen if l["item_id"] in items]
    elif q.get("target") == "that" and not ids and lines:
        entries = [(items[l["item_id"]], l["quantity"]) for l in lines if l["item_id"] in items]
    if entries is not None:
        out = []
        for key in keys:
            t = D.total(entries, key)
            what = NUTRIENT_LABEL[key][lang_index(language)]
            if t["complete"]:
                out.append(label("d_cart_total", value=fmt(key, t["known"], language)))
            else:
                missing = names_joined([name(items[k], language) for k in dict.fromkeys(t["unknown"])], language)
                out.append(label("d_cart_partial", value=fmt(key, t["known"], language), items=missing, what=what))
            diag.setdefault("calculations", []).append({"nutrient": key, "entries": [(i["id"], s) for i, s in entries],
                                                         **t})
            if key == "kcal" and limit and t["complete"]:
                total_all = D.total([(items[l["item_id"]], l["quantity"]) for l in lines if l["item_id"] in items], "kcal")
                if total_all["complete"]:
                    left = limit - total_all["known"]
                    out.append(label("d_limit_left", left=D.number(left), limit=D.number(limit)) if left >= 0
                               else label("d_limit_over", over=D.number(-left), limit=D.number(limit)))
        out.append(quality_note(language, [i for i, _ in entries]))
        return " ".join(o for o in out if o)
    if not ids:
        return label("d_which_dish")
    from . import memory as mem
    mem.mention(memory, ids[:1])
    context["last_item"] = ids[0]
    servings = q.get("servings") or 1
    if not q.get("servings") and len(ids) == 1:
        from .understanding import normalize, qty
        count = qty(normalize(raw_without_numbers(reading)))
        servings = count if count and 1 < count <= 20 else 1
    out, used = [], []
    for key_id in ids[:3]:
        item = items[key_id]
        vals, unknown = [], []
        for key in keys:
            v = D.value(item, key)
            if v is None:
                unknown.append(NUTRIENT_LABEL[key][lang_index(language)])
            else:
                vals.append(fmt(key, v * servings, language))
        n = name(item, language)
        if vals:
            per = unit_phrase(item, language) if servings == 1 else ""
            text = ", ".join(vals) + (f" {per}" if per else "")
            out.append(label("d_value_servings", count=servings, item=n, values=text) if servings > 1
                       else label("d_value", item=n, values=text) + ".")
            used.append(item)
        if unknown:
            out.append(label("d_unknown_value", what=names_joined(unknown, language), item=n))
    out.append(quality_note(language, used))
    diag.setdefault("calculations", []).append({"dishes": ids[:3], "nutrients": keys, "servings": servings})
    return " ".join(o for o in out if o)


def reading_text(raw):
    from .understanding import normalize
    return normalize(raw)


def raw_without_numbers(reading):
    return ""


def changed_last_turn(memory):
    return any(e.get("turn") == memory.get("turn") for e in memory.get("events", []))


def compare_answer(q, reading, ids, items, prof, language, diag):
    label = L(language)
    key = NUTRIENT_KEYS.get(q["nutrient"], "kcal")
    what = NUTRIENT_LABEL[key][lang_index(language)]
    more = q["direction"] == "more"
    if len(ids) >= 2:
        known = [(items[k], D.value(items[k], key)) for k in ids if k in items]
        missing = [i for i, v in known if v is None]
        present = [(i, v) for i, v in known if v is not None]
        out = []
        if len(present) >= 2:
            values = ", ".join(f"{name(i, language)} {fmt(key, v, language) if key == 'kcal' else D.number(v) + ' ' + UNIT[key]}"
                               for i, v in present)
            best = (max if more else min)(present, key=lambda e: e[1])
            if all(v == best[1] for _, v in present):
                out.append(label("d_compare_tie", what=what, values=values))
            else:
                out.append(label("d_compare", winner=name(best[0], language), direction=label("more" if more else "less"),
                                 what=what, values=values))
        for i in missing:
            out.append(label("d_unknown_value", what=what, item=name(i, language)))
        out.append(quality_note(language, [i for i, _ in present]))
        diag.setdefault("calculations", []).append({"compare": [(i["id"], v) for i, v in known], "nutrient": key})
        return " ".join(o for o in out if o)
    # Across the menu ("which dish has the least fat?", "the lowest-calorie dessert"): available dishes with values.
    pool = [i for i in items.values() if i.get("available") and not i.get("archived")
            and (not q.get("category") or i["category"] == q["category"]) and D.value(i, key) is not None]
    restrictions = D.applicable(prof.get("restrictions"))
    pool = [i for i in pool if D.assess(i, restrictions)["status"] not in ("impossible", "excluded")
            and not any(r["restriction"]["kind"] == "allergy" for r in D.assess(i, restrictions)["reasons"])]
    if not pool:
        return label("d_none")
    best = (max if more else min)(pool, key=lambda i: D.value(i, key))
    diag.setdefault("calculations", []).append({"menu_extreme": best["id"], "nutrient": key})
    value = fmt(key, D.value(best, key), language)
    return " ".join([label("d_menu_extreme", item=name(best, language), direction=label("most" if more else "least"),
                           what=what, value=value), quality_note(language, [best])]).strip()


# ---------------------------------------------------------------------------------------------------------------------
# Availability and unknown dishes
# ---------------------------------------------------------------------------------------------------------------------
def availability(reading, items, prof, context, memory, language, money, diag):
    from . import memory as mem
    from .advice import alternative
    label = L(language)
    restrictions = D.applicable(prof.get("restrictions"))
    from .diet_reading import FILLER, unknown_dish_phrase
    words = [w for w in reading.text.split() if w not in FILLER and not w.isdecimal()]
    phrase = " ".join(words) if 0 < len(words) <= 4 else ""
    if (reading.dishes or reading.generic) and phrase:
        # "Do you have cold coffee?": a word no matched dish has means that dish was not what was asked for.
        ids = targets(reading, items, context, memory, {"items": []})
        known = set()
        for key in ids:
            item = items[key]
            known |= {w for n in item["names"].values() for w in n.lower().split()}
            known |= {w for a in item.get("aliases") or [] for w in a.lower().split()}
        extra = [w for w in phrase.split() if w not in known and w not in FILLER and len(w) > 2]
        if extra and ids:
            alt = next((items[k] for k in ids if items[k].get("available") and suits(items[k], restrictions)), None)
            diag["unknown_dish"] = {"phrase": phrase, "alternative": alt["id"] if alt else None}
            if alt:
                mem.mention(memory, [alt["id"]])
                context["last_item"] = alt["id"]
                return label("d_unknown_dish_alt", dish=phrase, alt=name(alt, language))
            return label("d_unknown_dish", dish=phrase)
    if reading.dishes and not restrictions:
        return ""  # "Is filter coffee available?": the stable answer (with its alternative) is kept as it was.
    if reading.dishes or reading.generic:
        ids = targets(reading, items, context, memory, {"items": []})
        if len(ids) == 1 or reading.dishes:
            item = items[ids[0]]
            mem.mention(memory, [item["id"]])
            context["last_item"] = item["id"]
            if item["available"]:
                return label("d_available", item=name(item, language), price=money(item["price_paise"]))
            alt = alternative(item, items)
            if alt and suits(alt, restrictions):
                mem.mention(memory, [alt["id"]])
                context["last_item"] = alt["id"]
                return label("d_unavailable_alt", item=name(item, language), alt=name(alt, language))
            return label("d_unavailable", item=name(item, language))
        shown = [f"{name(items[k], language)} {money(items[k]['price_paise'])}" for k in ids if items[k]["available"]]
        if shown:
            mem.mention(memory, [k for k in ids if items[k]["available"]], focus=False)
            return label("d_available_generic", items=names_joined(shown, language))
        return label("d_unavailable", item=names_joined([name(items[k], language) for k in ids], language))
    phrase = reading.unknown_phrase or ""
    if not phrase:
        return ""  # "What all do you have?": the stable menu overview answers it.
    # A near spelling of a dish we have ("paneer tika"): answer about that dish.
    from .understanding import matches, normalize
    fuzzy = matches(normalize(phrase), items, True)[0]
    if fuzzy:
        item = items[fuzzy[0][-1]]
        mem.mention(memory, [item["id"]])
        context["last_item"] = item["id"]
        if item["available"]:
            return label("d_similar", item=name(item, language), price=money(item["price_paise"]))
        return label("d_unavailable", item=name(item, language))
    alt = similar_kind(phrase, items, restrictions)
    diag["unknown_dish"] = {"phrase": phrase, "alternative": alt["id"] if alt else None}
    if alt:
        mem.mention(memory, [alt["id"]])
        context["last_item"] = alt["id"]
        return label("d_unknown_dish_alt", dish=phrase, alt=name(alt, language))
    return label("d_unknown_dish", dish=phrase)


def suits(item, restrictions):
    verdict = D.assess(item, restrictions)
    return verdict["status"] not in ("impossible", "excluded") and not any(
        r["restriction"]["kind"] == "allergy" for r in verdict["reasons"])


def similar_kind(phrase, items, restrictions):
    words = set(phrase.lower().split())
    kinds = [k for k, (vocab, _) in FOOD_KINDS.items() if words & set(vocab.split())]
    if not kinds:
        return None
    pool = [i for i in items.values() if i.get("available") and not i.get("archived") and suits(i, restrictions)]

    def kind_match(item, kind):
        names = " ".join(item["names"].values()).lower()
        return any(w in names for w in FOOD_KINDS[kind][1])
    for kind in kinds:
        matched = [i for i in pool if kind_match(i, kind)]
        if matched:
            # Prefer a shared cooking style ("tandoori roti" -> a tandoor bread), then the cheapest.
            method = "tandoor" if {"tandoori", "tandoor", "तंदूरी", "ತಂದೂರಿ"} & words else None
            matched.sort(key=lambda i: (D.info(i).get("cooking_method") != method if method else False, i["price_paise"]))
            return matched[0]
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Preparation notes: several notes, per-serving notes, taking a note back
# ---------------------------------------------------------------------------------------------------------------------
SPLIT = re.compile(r"(?:^| )(?:one|1|ek|एक|ಒಂದು) (?:with|without|of them|of those|no|less|extra|regular|normal)")


def plan_notes(db, session, raw, reading, items, current, context, memory, language, money, diag):
    """Ops for turns with notes the ordinary planner does not represent: several notes on one dish, a note the
    restaurant options do not cover (less oil, no garlic, no dairy, ...), different notes per serving, or taking a note
    back. Returns an Outcome, "proceed" (let the ordinary planner run), or None (not a notes turn)."""
    from .dialogue import Outcome, commit as commit_plan
    from .understanding import normalize, qty
    text = normalize(raw)
    codes = [c for _, c in reading.notes]
    removals = reading.note_removals
    new_codes = [c for c in codes if not c.startswith("-") and c in N.REQUEST_CODES]
    plain_codes = [c for c in codes if not c.startswith("-")]
    label = L(language)
    lines = current["items"]
    if current["requires_confirmation"]:
        return None  # During a review the ordinary pipeline decides (a change withdraws the review there).
    # -------------------------------------------------------------------------- taking notes back on an existing line
    if removals and not plain_codes or (removals and not (reading.dishes or reading.generic)
                                        and not new_codes and len(plain_codes) <= len(removals)):
        candidates = [l for l in lines if set(N.code_of(t) for t in N.preparations(l["instruction"])) & set(removals)]
        if reading.dishes:
            candidates = [l for l in candidates if l["item_id"] in reading.dishes] or candidates
        if not candidates:
            return None
        line = candidates[-1] if len(candidates) > 1 else candidates[0]
        item = items[line["item_id"]]
        new = N.without(line["instruction"], removals)
        if plain_codes:
            new = N.merge(new, [c for c in plain_codes if c not in removals])
        ops = [{"op": "modify", "item": line["item_id"], "qty": None, "instruction": new, "from": line["instruction"],
                "exact": True}]
        outcome = commit_plan(db, session["id"], ops, items, current, memory, language, money, False, context)
        after = next((l for l in cart(db, session["id"])["items"] if l["item_id"] == item["id"] and l["instruction"] == new),
                     None)
        if after is not None:
            outcome.reply = label("d_line_notes", item=name(item, language), notes=message(language, new)) \
                if N.preparations(new) else label("d_line_plain", item=name(item, language))
        return outcome
    if not plain_codes:
        return None
    from .language import STABLE_PREPARATIONS
    beyond_stable = [c for c in plain_codes if c not in STABLE_PREPARATIONS]
    if not beyond_stable and (len(set(plain_codes)) < 2 or SPLIT.search(text) or
                              re.search(r"(?:^| )(?:one|two|three|some) of (?:them|those|these|the)(?= |$)", text)):
        return None  # Everything said is one of the restaurant's options: the stable planner handles it as before.
    dishes = list(reading.dishes)
    # ----------------------------------------------------------------------------------- notes with no dish named
    if not dishes and not reading.generic:
        focus = [k for k in ((memory.get("focus") or [])[-1:] or [context.get("last_item")]) if k]
        target = [l for l in lines if focus and l["item_id"] == focus[-1]] or (lines[-1:] if len(lines) == 1 else [])
        if not target:
            return None
        line = target[-1]
        new = N.merge(line["instruction"], plain_codes)
        if new == line["instruction"]:
            return None
        ops = [{"op": "modify", "item": line["item_id"], "qty": None, "instruction": new, "from": line["instruction"],
                "exact": True}]
        return commit_notes(db, session, ops, items, current, memory, language, money, context, line["item_id"], new)
    if reading.generic and not dishes:
        options = sorted(set().union(*reading.generic), key=lambda k: list(items).index(k))
        in_cart_options = [l for l in lines if l["item_id"] in options]
        modifying = re.search(r"(?:^| )(?:make|keep|change|turn|prepare|बनाओ|ಮಾಡಿ)(?= )", text)
        if modifying and len({l["item_id"] for l in in_cart_options}) == 1:
            dishes = [in_cart_options[0]["item_id"]]
        else:
            # "Give me one dosa, less spicy, no onions and extra chutney": which dosa? The notes wait with the question.
            count = qty(text)
            context["clarify"] = {"ids": options, "intent": "ADD_ITEM", "instruction": N.join(plain_codes),
                                  "references": [], "quantity": count if count and 1 <= count <= 20 else None,
                                  "needs_quantity": False}
            names = [name(items[k], language) for k in options]
            return Outcome("ADD_ITEM", label("clarify", items=", ".join(names)), "CLARIFICATION_REQUIRED")
    if len(dishes) > 1:
        # Notes for several dishes: each note goes with the dish said just before it ("dosa less spicy and coffee no
        # sugar"). Left to the planner when only one ordinary option per dish was said.
        if not new_codes and all(len(v) <= 1 for v in notes_by_dish(text, reading, items).values()):
            return None
        ops = []
        for key, found in notes_by_dish(text, reading, items).items():
            count = None
            ops.append({"op": "add", "item": key, "qty": count, "instruction": N.join(found)})
        return commit_notes(db, session, ops, items, current, memory, language, money, context, None, None)
    key = dishes[0]
    item = items[key]
    modifying = re.search(r"(?:^| )(?:make|keep|change|turn|prepare|बनाओ|ಮಾಡಿ)(?= )", text) and \
        any(l["item_id"] == key for l in lines)
    from .dialogue import self_corrected  # noqa: F401 (same reading of "actually" as the planner)
    count = qty(re.sub(r"(?:^| )(?:one|1|ek|एक|ಒಂದು) (?:with|without|of them|no|less|extra|regular|normal).*", "", text)) \
        if SPLIT.search(text) else qty(text)
    if SPLIT.search(text):
        # "two coffees, one without sugar and one with extra sugar" / "two coffees, one with extra sugar": each "one ..."
        # is one serving with its own notes; servings not described stay as the dish comes.
        groups = split_servings(text, reading)
        total = count or len(groups)
        if groups and total >= len(groups):
            ops = [{"op": "add", "item": key, "qty": 1, "instruction": N.join(group)} for group in groups]
            if total > len(groups):
                ops.append({"op": "add", "item": key, "qty": total - len(groups), "instruction": ""})
            merged = {}
            for op in ops:
                merged.setdefault(op["instruction"], {**op, "qty": 0})["qty"] += op["qty"]
            return commit_notes(db, session, list(merged.values()), items, current, memory, language, money, context,
                                None, None)
    if modifying:
        line = [l for l in lines if l["item_id"] == key][-1]
        new = N.merge(line["instruction"], plain_codes)
        ops = [{"op": "modify", "item": key, "qty": None, "instruction": new, "from": line["instruction"],
                "exact": True}]
        return commit_notes(db, session, ops, items, current, memory, language, money, context, key, new)
    ops = [{"op": "add", "item": key, "qty": count if count and 1 <= count <= 20 else 1, "instruction": N.join(plain_codes)}]
    return commit_notes(db, session, ops, items, current, memory, language, money, context, None, None)


def notes_by_dish(text, reading, items):
    from .understanding import matches
    selected = sorted(matches(text, items, False)[0])
    out = {}
    for n, (a, b, key) in enumerate(selected):
        end = selected[n + 1][0] if n + 1 < len(selected) else len(text)
        segment = text[a:end]
        from .diet_reading import preparation_notes
        out.setdefault(key, [])
        out[key] += [c for _, c in preparation_notes(segment) if not c.startswith("-")]
    return out


def split_servings(text, reading):
    """"two coffees, one without sugar and one with extra sugar" -> [["no_sugar"], ["extra_sugar"]]."""
    from .diet_reading import preparation_notes
    parts = re.split(r"(?:^| )(?:and )?(?:one|1|ek|एक|ಒಂದು|the other|other one|another)(?= )", text)
    groups = []
    for part in parts[1:]:
        found = [c for _, c in preparation_notes(part) if not c.startswith("-")]
        groups.append(found)
    return groups


def commit_notes(db, session, ops, items, current, memory, language, money, context, key, new):
    from .dialogue import commit as commit_plan
    outcome = commit_plan(db, session["id"], ops, items, current, memory, language, money, False, context)
    if key and new is not None:
        line = next((l for l in cart(db, session["id"])["items"] if l["item_id"] == key and l["instruction"] == new), None)
        if line is not None:
            outcome.reply = message(language, "d_line_notes", item=name(items[key], language),
                                    notes=message(language, new))
    return outcome


# ---------------------------------------------------------------------------------------------------------------------
# After the turn: say what the restrictions did to the dishes just added (once), conflicts, limits
# ---------------------------------------------------------------------------------------------------------------------
def post_turn(state, db, sid, items, language, money, before, context, reply, memory):
    """Returns (reply, changed_reply?, diagnostics)."""
    from .ordering import DROPPED_NOTES
    label = L(language)
    out_diag = {}
    after = cart(db, sid)
    old = {(l["item_id"], l["instruction"]): l["quantity"] for l in before["items"]}
    added = [l for l in after["items"] if l["quantity"] > old.get((l["item_id"], l["instruction"]), 0)]
    extra = []
    replaced = None
    prof = profile(context)
    if state and state.get("conflicts") and not added:
        conflict = state["conflicts"][-1]
        item = items[conflict["id"]]
        reasons = [r for r in conflict["reasons"] if r["status"] in ("impossible", "excluded")]
        r = reasons[0]
        subject = restriction_label(language, r["restriction"])
        if r["status"] == "excluded":
            text = label("d_conflict_diet", item=name(item, language), subject=subject_label(language, r["restriction"]["subject"]))
        else:
            why = list(dict.fromkeys(r["why"] or []))
            if lang_index(language) and any(w in TERMS for w in why):
                # Hindi/Kannada: the restaurant's free-text component ("tomato butter gravy with cashews") is English;
                # the translated ingredient ("काजू") already says why, and the allergy is named in the same sentence.
                why = [w for w in why if w in TERMS]
            text = label("d_conflict", item=name(item, language), why=terms(language, why), subject=subject)
        restrictions = D.applicable(prof.get("restrictions") if prof else [], state.get("who"))
        alt = None
        from .advice import similar
        for candidate in similar(item, items, limit=6):
            if suits(candidate, restrictions) and D.assess(candidate, restrictions)["status"] in ("ok", "note"):
                alt = candidate
                break
        if alt:
            context["offer"] = {"ops": [{"op": "add", "item": alt["id"], "qty": 1, "instruction": ""}],
                                "kind": "suggestion", "at": time()}
            text += " " + label("d_conflict_alt", alt=name(alt, language))
        else:
            text += " " + label("d_conflict_insist", subject=subject)
        if prof is not None:
            prof.setdefault("acknowledged", [])
            if item["id"] not in prof["acknowledged"]:
                prof["acknowledged"].append(item["id"])
        replaced = text
        out_diag["conflict"] = {"item": item["id"], "status": r["status"], "why": r["why"]}
    for line in added:
        item = items.get(line["item_id"])
        if not item:
            continue
        tokens = N.split(line["instruction"])
        requests = [t for t in tokens if not N.is_flag(t)]
        checks = [t.split(":", 1)[1] for t in tokens if t.startswith("allergy_check:")]
        allergy = [t.split(":", 1)[1] for t in tokens if t.startswith("allergy:")]
        derived = state and any(a["id"] == item["id"] for a in state.get("applied", []))
        if derived:
            info = next(a for a in state["applied"] if a["id"] == item["id"])
            why = sorted({w for r in info["reasons"] for w in (r["why"] or []) if w not in ("not recorded",
                                                                                          "may be present")})
            dietary_requests = [t for t in requests if N.code_of(t) in ("no_yogurt", "no_dairy", "no_butter", "no_ghee",
                                                                       "no_peanuts", "no_cashews", "no_nuts", "no_egg",
                                                                       "no_onion", "no_garlic", "no_sugar", "less_oil",
                                                                       "no_chutney", "no_sesame")]
            if dietary_requests:
                said = message(language, "|".join(dietary_requests))
                if said not in reply:
                    extra.append(label("d_after_notes", item=name(item, language), notes=said))
                if why and any(r["status"] == "note" for r in info["reasons"]):
                    extra.append(label("d_after_usual", why=terms(language, why)))
                for t in dietary_requests:
                    subject = N.REQUEST_SUBJECT.get(N.code_of(t))
                    sub = D.substitution(item, subject) if subject else None
                    if sub:
                        extra.append(label("d_after_sub", replacement=sub[1], ingredient=term(language, sub[0])))
                        break
            soft = [r for r in info["reasons"] if r["status"] == "verify_soft"]
            for r in soft:
                extra.append(label("d_after_diet_unknown", item=name(item, language),
                                   subject=subject_label(language, r["restriction"]["subject"])))
        for subject in checks:
            extra.append(label("d_after_allergy", subject=subject_label(language, subject), item=name(item, language)))
        if allergy and not checks and derived:
            extra.append(label("d_after_allergy_ok", subject=names_joined([subject_label(language, s) for s in allergy],
                                                                           language)))
    for dropped in (DROPPED_NOTES.get() or []):
        item = items.get(dropped["item"])
        if not item:
            continue
        if dropped["why"] == "fixed":
            replaced = replaced or label("d_can_no", item=name(item, language), note=message(language, dropped["code"]),
                                         ingredient=term(language, dropped.get("ingredient") or ""))
        elif any(l["item_id"] == item["id"] for l in added):
            extra.append(label("d_dropped_note", note=message(language, dropped["code"]), item=name(item, language)))
    # Continuing limits: a cart change that breaks a strict limit is said, never silently accepted.
    limits = (prof or {}).get("limits") or {}
    if limits.get("max_kcal") and after["version"] != before["version"] and after["items"]:
        t = D.total([(items[l["item_id"]], l["quantity"]) for l in after["items"] if l["item_id"] in items], "kcal")
        if t["complete"] and t["known"] > limits["max_kcal"]:
            extra.append(label("d_limit_over_order", total=D.number(t["known"]), limit=D.number(limits["max_kcal"])))
        elif not t["complete"]:
            extra.append(label("d_limit_unknown_order", limit=D.number(limits["max_kcal"]), items=names_joined(
                [name(items[k], language) for k in dict.fromkeys(t["unknown"])], language)))
        out_diag["limit_check"] = {"limit_kcal": limits["max_kcal"], **t}
    if limits.get("max_price_paise") and after["version"] != before["version"] and \
            after["total_paise"] > limits["max_price_paise"]:
        extra.append(label("d_budget_over_order", total=money(after["total_paise"]), limit=money(limits["max_price_paise"])))
    if replaced is not None:
        return replaced, True, out_diag
    if extra:
        return " ".join([reply, *dict.fromkeys(extra)]), True, out_diag
    return reply, False, out_diag
