"""Layer 3: context-aware recommendations and menu overviews, with transparent scoring.

    filter invalid items  ->  collect preferences  ->  meal-period context  ->  score  ->  pick 1-2  ->  short reply

Hard constraints (an item that fails one is never suggested): availability (including a configured serving
schedule), explicit vegetarian preference, explicit budget ceiling, explicit exclusions ("no paneer"), "nothing
spicy", and an explicitly requested course ("a drink", "dessert").

Ranking preferences (added up, each with a reason recorded for diagnostics): suitability for the current meal
period, light / filling preference, configured speciality, pairing with the cart, already in the cart, recently
suggested, genuine completed-order history. Nothing is inferred that the restaurant has not configured: a dish with
no meal periods is neutral for time of day, and "most popular" is only ever said with real sales data.

Time of day is a preference: paneer tikka at 10 AM is ranked lower, never refused (refusal is only the serving
schedule, a hard constraint the restaurant configures explicitly).
"""
import re
from dataclasses import dataclass, field

from .language import message

DRINKS = "beverages"
SWEETS = "desserts"
WEIGHTS = {"meal_period_match": 3.0, "meal_period_mismatch": -2.0, "portion_match": 3.0, "portion_conflict": -3.0,
           "speciality": 1.5, "pairs_with_cart": 1.5, "in_cart": -4.0, "recently_suggested": -1.0,
           "bestseller": 1.0, "drink_as_main_suggestion": -3.0, "dessert_before_meal": -1.5, "likes_spicy": 1.0}


def spoken_name(item, language):
    """How a dish is said in a sentence: the display name without serving notes ("Idli (2 pieces)" -> "Idli")."""
    return re.sub(r"\s*\([^)]*\)", "", item["names"][language]).strip()


@dataclass
class Ranked:
    item: dict
    score: float
    reasons: list = field(default_factory=list)


@dataclass
class Suggestion:
    reply: str
    items: list                       # menu item dicts in the order a reference ("the first one") resolves
    offer: list = field(default_factory=list)   # dialogue ops offered by "Would you like that?"
    diagnostics: dict = field(default_factory=dict)
    kind: str = "suggestion"                     # "choice": two alternatives were offered, not both


def hard_filter(item, preferences, request):
    """None if the item may be suggested, else the constraint it fails (for diagnostics)."""
    if not item["available"]:
        return "not served now" if item.get("off_schedule") else "unavailable"
    if preferences.get("vegetarian") is not None and preferences["vegetarian"] != item["vegetarian"]:
        return "diet"
    ceiling = preferences.get("maximum_price_paise")
    if ceiling is not None and item["price_paise"] > ceiling:
        return "budget"
    if preferences.get("avoid_spicy") and "spicy" in item["tags"]:
        return "spicy"
    if preferences.get("spice_preference") and preferences["spice_preference"] not in item["customizations"]:
        return "preparation"  # "A mild meal": only dishes the kitchen can actually make mild.
    words = " ".join([item["id"].replace("-", " "), *(n.casefold() for n in item["names"].values()),
                      *item["ingredients"]]).casefold()
    if any(term and term in words for term in preferences.get("exclude", ())):
        return "excluded"
    wanted = request.get("category") or preferences.get("category")
    if wanted and item["category"] != wanted:
        return "course"
    return None


def score(item, preferences, local, cart_ids, pairs_with_cart, recent, sold, request):
    ranked = Ranked(item, 0.0)

    def add(reason, weight=None):
        ranked.score += WEIGHTS[reason] if weight is None else weight
        ranked.reasons.append(reason)

    period = request.get("period") or (local.period if local and local.known else None)
    if period and item["meal_periods"]:
        add("meal_period_match" if period in item["meal_periods"] else "meal_period_mismatch")
    portion = preferences.get("portion")
    if portion:
        if portion in item["tags"]:
            add("portion_match")
        elif {"light", "filling"} - {portion} & set(item["tags"]):
            add("portion_conflict")
    if item.get("speciality"):
        add("speciality")
    if item["id"] in pairs_with_cart:
        add("pairs_with_cart")
    if item["id"] in cart_ids:
        add("in_cart")
    if item["id"] in recent:
        add("recently_suggested")
    if item["id"] in sold[:3]:
        add("bestseller")
    if preferences.get("likes_spicy") and "spicy" in item["tags"]:
        add("likes_spicy")
    wanted = request.get("category") or preferences.get("category")
    if item["category"] == DRINKS and wanted != DRINKS and not preferences.get("enough_food"):
        add("drink_as_main_suggestion")
    if item["category"] == SWEETS and wanted != SWEETS and not preferences.get("enough_food") and not cart_ids:
        add("dessert_before_meal")
    return ranked


def pairing_ids(item, items):
    keys = [t.removeprefix("pairs:") for t in item["tags"] if t.startswith("pairs:")]
    keys += [i["id"] for i in items.values() if f"pairs:{item['id']}" in i["tags"]]
    return [k for k in dict.fromkeys(keys) if k in items and k != item["id"]]


def rank(items, preferences, local, cart_ids, memory, sold, specialities, request):
    pairs_with_cart = {k for key in cart_ids if key in items for k in pairing_ids(items[key], items)}
    recent = set(memory.get("recommended", [])) if request.get("vary") else set()
    candidates, excluded = [], {}
    for item in items.values():
        reason = hard_filter(item, preferences, request)
        if reason:
            excluded[item["id"]] = reason
            continue
        candidates.append(score({**item, "speciality": item["id"] in specialities}, preferences, local, cart_ids,
                                pairs_with_cart, recent, sold, request))
    order = {key: i for i, key in enumerate(items)}
    candidates.sort(key=lambda r: (-r.score, order[r.item["id"]]))
    return candidates, excluded


def companion_for(lead, ranked, items, preferences, local, cart_ids):
    """One natural accompaniment the restaurant has configured as a pairing (a drink with breakfast or a snack,
    bread with a curry), only when the cart has nothing of that kind yet."""
    allowed = {r.item["id"]: r for r in ranked}
    period = local.period if local and local.known else None
    cart_categories = {items[k]["category"] for k in cart_ids if k in items}
    options = [allowed[k] for k in pairing_ids(lead, items) if k in allowed and k not in cart_ids]
    preferred = preferences.get("prefer", ())
    for option in sorted(options, key=lambda r: (not any(p in r.item["id"] for p in preferred), -r.score)):
        category = option.item["category"]
        if category == DRINKS and DRINKS not in cart_categories and period in {"breakfast", "snacks", None}:
            return option.item
        if category == "mains" and lead["category"] == "mains" and "bread" not in cart_categories:
            return option.item
    return None


PERIOD_PHRASE = {"breakfast": "this_morning", "lunch": "for_lunch", "snacks": "this_afternoon", "dinner": "this_evening"}


def names_joined(names, language, conjunction="and"):
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} {message(language, conjunction)} {names[-1]}"


def suggest(items, preferences, local, cart_ids, memory, language, money, *, sold=(), specialities=(), request=None):
    """A concise, grounded recommendation: one lead (plus a configured companion), or two options when the customer
    is choosing by a preference such as "light"."""
    request = request or {}
    label = lambda key, **data: message(language, key, **data)
    ranked, excluded = rank(items, preferences, local, cart_ids, memory, list(sold), specialities, request)
    portion = preferences.get("portion")
    if portion and any(portion in r.item["tags"] for r in ranked):
        ranked = [r for r in ranked if portion in r.item["tags"]]  # "Something light": only dishes marked light.
    if request.get("special") and any(r.item["id"] in specialities for r in ranked):
        # "What's today's special?": the configured specialities that fit, still ordered by the time of day.
        ranked = [r for r in ranked if r.item["id"] in specialities]
        request = {**request, "count": request.get("count") or 1}
    diagnostics = {"local_time": local.describe() if local else None, "preferences": dict(preferences),
                   "request": dict(request),
                   "ranking": [{"item": r.item["id"], "score": round(r.score, 2), "reasons": r.reasons}
                               for r in ranked[:6]],
                   "excluded": excluded}
    if not ranked:
        return Suggestion(nothing_fits(items, preferences, excluded, language, money), [], [], diagnostics)
    if request.get("split_spice"):
        split = for_each_person(items, preferences, local, cart_ids, memory, sold, specialities, request, language)
        if split:
            split.diagnostics = diagnostics
            return split
    if request.get("table_budget_paise") and preferences.get("party"):
        combo = table_combination(ranked, items, preferences, local, cart_ids, request, language, money)
        if combo:
            combo.diagnostics = diagnostics
            return combo
    wanted = request.get("count")
    when = label(PERIOD_PHRASE[local.period]) if local and local.known and local.period in PERIOD_PHRASE else ""
    budget = preferences.get("maximum_price_paise") is not None
    if wanted and wanted > 2 and len(ranked) > 2:
        chosen = [r.item for r in ranked[:min(wanted, 6)]]
        listing = names_joined([priced(i, language, money) if budget else spoken_name(i, language) for i in chosen],
                               language)
        return Suggestion(label("suggest_list", items=listing, when=when), chosen, [], diagnostics)
    lead = ranked[0].item
    choosing = (preferences.get("portion") == "light" or wanted == 2 or request.get("vary")) and not request.get("special")
    if choosing and len(ranked) > 1 and ranked[1].score >= ranked[0].score - 2:
        second = ranked[1].item
        names = [spoken_name(lead, language), spoken_name(second, language)]
        reply = label("suggest_two", first=names[0], second=names[1], when=when)
        if preferences.get("portion") == "light" and "light" in lead["tags"] and "light" in second["tags"]:
            reply += " " + label("both_light")
        if budget:
            reply += " " + label("two_prices", first=names[0], first_price=money(lead["price_paise"]),
                                 second=names[1], second_price=money(second["price_paise"]))
        choice = [{"op": "add", "item": i["id"], "qty": 1, "instruction": ""} for i in (lead, second)]
        return Suggestion(reply, [lead, second], choice, diagnostics, kind="choice")
    companion = None if request.get("category") else companion_for(lead, ranked, items, preferences, local, cart_ids)
    if companion:
        reply = label("suggest_pair", item=spoken_name(lead, language), companion=spoken_name(companion, language),
                      when=when)
        chosen = [lead, companion]
    else:
        reply = label("suggest_one", item=spoken_name(lead, language), when=when)
        chosen = [lead]
    if budget:
        reply += " " + label("its_price", price=money(sum(i["price_paise"] for i in chosen)))
    elif "filling" in lead["tags"] and preferences.get("portion") == "filling":
        reply += " " + label("its_filling")
    reply += " " + label("would_you_like")
    offer = [{"op": "add", "item": i["id"], "qty": max(1, int(preferences.get("party") or 1)) if i is lead else 1,
              "instruction": ""} for i in chosen]
    return Suggestion(reply, chosen, offer, diagnostics)


def for_each_person(items, preferences, local, cart_ids, memory, sold, specialities, request, language):
    """Two people, two spice preferences: the best spicy dish for one and the best non-spicy dish for the other.
    "Spicy" is the kitchen's own tag on the standard preparation (seed.TAGS); nothing is inferred."""
    from . import spoken
    plain = {k: v for k, v in preferences.items() if k not in {"avoid_spicy", "likes_spicy"}}
    hot, _ = rank(items, {**plain, "likes_spicy": True}, local, cart_ids, memory, sold, specialities, request)
    mild, _ = rank(items, {**plain, "avoid_spicy": True}, local, cart_ids, memory, sold, specialities, request)
    hot = next((r.item for r in hot if "spicy" in r.item["tags"] and r.item["category"] != DRINKS), None)
    mild = next((r.item for r in mild if r.item["category"] != DRINKS and (hot is None or r.item["id"] != hot["id"])),
                None)
    if not hot or not mild:
        return None
    other, me = (hot, mild) if request["split_spice"]["other"] == "spicy" else (mild, hot)
    who = request["split_spice"].get("person", "your friend") if language == "en-IN" else ""
    reply = message(language, "split_spice", person=who, other=spoken_name(other, language), other_note=message(
        language, "spicy_note" if other is hot else "mild_note"), me=spoken_name(me, language),
        me_note=message(language, "spicy_note" if me is hot else "mild_note"))
    reply += " " + message(language, "add_both")
    offer = [{"op": "add", "item": i["id"], "qty": 1, "instruction": ""} for i in (other, me)]
    return Suggestion(reply, [other, me], offer)


def table_combination(ranked, items, preferences, local, cart_ids, request, language, money):
    """"Something for two under 400": a dish (and, where the kitchen pairs one, a drink) for everyone, within the
    table's total. The total is computed from menu prices and said with the suggestion."""
    from . import spoken
    party, ceiling = int(preferences["party"]), request["table_budget_paise"]
    food = [r.item for r in ranked if r.item["category"] not in {DRINKS, SWEETS}]
    for lead in food:
        companion = companion_for(lead, ranked, items, preferences, local, cart_ids)
        for chosen in ([lead, companion] if companion else [], [lead]):
            if chosen and party * sum(i["price_paise"] for i in chosen) <= ceiling:
                total = party * sum(i["price_paise"] for i in chosen)
                said = names_joined([spoken.counted(party, i, language) for i in chosen], language)
                reply = message(language, "table_combo", party=spoken.number(party, language), items=said,
                                total=money(total)) + " " + message(language, "would_you_like")
                offer = [{"op": "add", "item": i["id"], "qty": party, "instruction": ""} for i in chosen]
                return Suggestion(reply, chosen, offer)
    return None


def priced(item, language, money):
    return f"{spoken_name(item, language)} ({money(item['price_paise'])})"


def nothing_fits(items, preferences, excluded, language, money):
    label = lambda key, **data: message(language, key, **data)
    reasons = set(excluded.values())
    available = [i for i in items.values() if i["available"]]
    if "budget" in reasons and available:
        cheapest = min(available, key=lambda i: i["price_paise"])
        return label("nothing_in_budget", item=spoken_name(cheapest, language), price=money(cheapest["price_paise"]))
    return label("nothing_fits")


def overview(items, preferences, local, language, money, category_names, *, request=None):
    """A short spoken overview of what can be ordered now: the current meal period's dishes first, then drinks,
    then the other courses by name. Respects hard preferences (veg, budget, exclusions)."""
    request = request or {}
    label = lambda key, **data: message(language, key, **data)
    period = request.get("period") or (local.period if local and local.known else None)
    orderable = [i for i in items.values() if hard_filter(i, preferences, {"category": request.get("category")}) is None]
    if not orderable:
        return Suggestion(nothing_fits(items, preferences, {i["id"]: hard_filter(i, preferences, {})
                                                              for i in items.values()}, language, money), [])
    budget = preferences.get("maximum_price_paise") is not None
    show = (lambda i: priced(i, language, money)) if budget else (lambda i: spoken_name(i, language))
    if request.get("category"):
        chosen = orderable[:6]
        return Suggestion(label("overview_course", course=category_names[request["category"]][language].lower()
                                if language == "en-IN" else category_names[request["category"]][language],
                                items=names_joined([show(i) for i in chosen], language)), chosen)
    timely = [i for i in orderable if period and period in i["meal_periods"]]
    when = label(PERIOD_PHRASE[period]) if period in PERIOD_PHRASE else ""
    if request.get("period") and not timely:
        return Suggestion(label("overview_none_for_period", period=label(f"period_{period}")), [])
    if timely:
        food = [i for i in timely if i["category"] != DRINKS][:6]
        drinks = [i for i in timely if i["category"] == DRINKS][:2]
        # Spoken like a waiter: "We've got idli, medu vada, dosa and kesari bath this morning" -- dishes of one kind
        # are named once ("dosa", not three dosas), at most five names, no descriptions, prices only on a budget.
        names = names_joined(grouped(food, language, show, budget)[:5], language)
        if drinks:
            reply = label("overview_now_drinks", when=when or label("right_now"), items=names, drinks=names_joined(
                [show(i) if budget else casual(i, language) for i in drinks], language))
        else:
            reply = label("overview_now", when=when or label("right_now"), items=names)
        others = [c for c in category_names if any(i["category"] == c for i in orderable)
                  and not any(i["category"] == c for i in food + drinks)]
        if others and not request.get("period"):
            reply += " " + label("overview_also", courses=capitalized(names_joined(
                [category_names[c][language].lower() if language == "en-IN" else category_names[c][language]
                 for c in others], language)))
        return Suggestion(reply, food + drinks)
    # No meal-period context (time unknown, outside every period, or no metadata): courses with examples.
    parts = []
    for course in category_names:
        examples = [show(i) for i in orderable if i["category"] == course][:2]
        if examples:
            name = category_names[course][language]
            parts.append(label("course_examples", course=name.lower() if language == "en-IN" else name,
                               items=names_joined(examples, language, "or")))
    chosen = [i for i in orderable][:6]
    return Suggestion(label("overview_courses", courses="; ".join(parts)) + " " + label("what_would_you_like"), chosen)


def capitalized(text):
    return text[:1].upper() + text[1:]


def casual(item, language):
    """A dish name as said in conversation: lower case in English ("medu vada"), unchanged elsewhere."""
    name = spoken_name(item, language)
    return name.lower() if language == "en-IN" else name


def grouped(food, language, show, budget):
    """Names for an overview, with dishes of the same kind collapsed to the kind ("masala/plain/rava dosa" -> dosa)."""
    from .substitution import kind_words
    kinds = {}
    for item in food:
        words = kind_words(item)
        same = lambda w: [o for o in food if w in kind_words(o)]
        # Only true variants collapse: "dosa" for three vegetarian dosas, never "tikka" for paneer and chicken.
        key = next((w for w in sorted(words) if len(same(w)) > 1
                    and len({o["vegetarian"] for o in same(w)}) == 1), None)
        kinds.setdefault(key or item["id"], []).append(item)
    names = []
    for key, members in kinds.items():
        if len(members) == 1 or budget:
            names.extend(show(i) if budget else casual(i, language) for i in members)
        else:
            tokens = spoken_name(members[0], language).split()
            names.append(tokens[-1].lower() if language == "en-IN" else tokens[-1])
    return names


LIGHT_APPETITE = re.compile(r"(?:^| )(?:not|nothing|no|don t want anything|isn t)(?: really| very| that| too| so| a| very)*"
                            r" (?:hungry|heavy|filling|big|much|rich|oily|full)(?= |$)|small appetite|just a bite"
                            r"|zyada bhook nahi|ज़्यादा भूख नहीं|ज्यादा भूख नहीं|भूख कम|ಹೆಚ್ಚು ಹಸಿವಿಲ್ಲ|hasivu illa")
NEGATED_SPICY = re.compile(r"(?:^| )(?:not|nothing|no|without|don t want anything)(?: too| very| that| so)* (?:spicy|hot)(?= |$)")
PER_PERSON = re.compile(r"\b(?:each|per person|per head|apiece|har ek|प्रति व्यक्ति|ಒಬ್ಬರಿಗೆ)\b")
OTHER_PERSON = r"(?:my |our )?(?:friend|wife|husband|son|daughter|kid|kids|child|mother|mom|father|dad|partner|brother|sister|colleague|he|she|they|dost|दोस्त|ಸ್ನೇಹಿತ)"
SPICY_WORD = r"(?:spicy|hot|teekha|तीखा|ಖಾರ)"


def person(phrase):
    """The other diner as English speech would refer to them: "your wife", "him", "them"."""
    words = phrase.split()
    for word in words:
        if word in {"he", "she", "they"}:
            return {"he": "him", "she": "her", "they": "them"}[word]
        if re.fullmatch(OTHER_PERSON, word) and word not in {"my", "our", "dost", "दोस्त", "ಸ್ನೇಹಿತ"}:
            return f"your {word}"
    return "your friend"


def split_spice(text):
    """"My friend wants something spicy and I don't" -> {"other": "spicy", "self": "mild"} (and the reverse)."""
    other_spicy = re.search(rf"{OTHER_PERSON}(?: \w+){{0,3}} (?:want|wants|like|likes|love|loves|prefer|prefers|need|needs)"
                            rf"(?: \w+){{0,2}} {SPICY_WORD}", text)
    self_not = re.search(r"(?:^| )(?:i|me|mine|for me)(?: \w+){0,2} (?:don t|do not|dont|can t|cannot|not|no)(?= |$)"
                         r"|(?:^| )but not me(?= |$)|(?:^| )i don t(?= |$)", text)
    if other_spicy and self_not and self_not.start() > other_spicy.start():
        return {"other": "spicy", "self": "mild", "person": person(other_spicy.group(0))}
    self_spicy = re.search(rf"(?:^| )i (?:want|like|love|prefer|need)(?: \w+){{0,2}} {SPICY_WORD}", text)
    other_not = re.search(rf"{OTHER_PERSON}(?: \w+){{0,2}} (?:doesn t|does not|don t|can t|cannot)", text)
    if self_spicy and other_not and other_not.start() > self_spicy.start():
        return {"other": "mild", "self": "spicy", "person": person(other_not.group(0))}
    return None


def extract(text, items, has, vocabulary, budget, quantity_words):
    """Preferences and request shape stated in this utterance (normalised text). Returns (updates, request).

    ``updates`` merge into the session's remembered preferences; ``request`` only shapes this turn's answer.
    Exclusions are limited to words the menu actually uses (dish-name words and configured ingredients), so
    "no paneer" excludes paneer dishes but "no, thanks" excludes nothing."""
    from .language import PARTY_WORDS
    updates, request = {}, {}
    split = split_spice(text)
    if split:
        request["split_spice"] = split  # "My friend wants something spicy and I don't": one dish for each.
    elif has(text, "avoid_spicy") or NEGATED_SPICY.search(text):
        updates["avoid_spicy"], updates["likes_spicy"] = True, False
    elif has(text, "likes_spicy"):
        updates["likes_spicy"], updates["avoid_spicy"] = True, False
    if LIGHT_APPETITE.search(text):
        updates["portion"] = "light"  # "Not that hungry", "nothing too heavy": never the filling dish.
    elif has(text, "light") and not has(text, "filling"):
        updates["portion"] = "light"
    elif has(text, "filling"):
        updates["portion"] = "filling"
    if has(text, "nonveg"):
        updates["vegetarian"] = False
    elif has(text, "veg"):
        updates["vegetarian"] = True
    ceiling = budget(text)
    if ceiling is not None and ceiling > 0:
        updates["maximum_price_paise"] = ceiling - 1 if ceiling % 100 == 0 else ceiling - 1
    if has(text, "enough_food"):
        updates["enough_food"] = True
    match = re.search(rf"(?:for|we are|we re|hum|ನಾವು)\s+(\w+)\s+{PARTY_WORDS}|(\w+)\s+of us|(\w+)\s+{PARTY_WORDS}", text)
    if match:
        word = next(g for g in match.groups() if g)
        count = int(word) if word.isdecimal() else quantity_words.get(word)
        if count and 1 < count <= 20:
            updates["party"] = count
    if updates.get("party") and updates.get("maximum_price_paise") is not None and not PER_PERSON.search(text):
        # "Something for two people under 400": the ceiling is for the whole table, not for each dish.
        request["table_budget_paise"] = updates["maximum_price_paise"]
        updates["maximum_price_paise"] = updates["maximum_price_paise"] // updates["party"]
    terms = {w for i in items.values() for w in [*" ".join(i["ingredients"]).split(), *i["id"].split("-")] if len(w) > 2}
    tokens = text.split()
    cues = {w for phrase in vocabulary["exclusion_cue"] for w in phrase.split()}
    excluded = [t for i, t in enumerate(tokens) if t.rstrip("s") in terms or t in terms
                if any(tok in cues for tok in tokens[max(0, i - 3):i])]
    if excluded:
        updates["exclude"] = sorted({t if t in terms else t.rstrip("s") for t in excluded})
    preferred = [t for i, t in enumerate(tokens) if t in {"coffee", "chai", "tea", "soda"}
                 and any(tok in {"prefer", "like", "love", "rather"} for tok in tokens[max(0, i - 3):i])
                 and not any(tok in cues for tok in tokens[max(0, i - 3):i])]
    if preferred:
        updates["prefer"] = ["chai" if p == "tea" else p for p in preferred]
    for period in ("breakfast", "lunch", "dinner", "snacks"):
        if has(text, f"period_{period}"):
            request["period"] = period
            break
    if has(text, "more_options"):
        request["vary"] = True
    if has(text, "special"):
        request["special"] = True
    return updates, request


def merge(preferences, updates):
    for key, value in updates.items():
        if key in {"exclude", "prefer"}:
            preferences[key] = sorted(set(preferences.get(key, [])) | set(value))
        else:
            preferences[key] = value
    return preferences
