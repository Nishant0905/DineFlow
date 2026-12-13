"""Reading dietary language: declarations, constraints, questions and preparation notes (docs/DIETARY_INTELLIGENCE.md).

Lexical and deterministic (no model call), over the vocabulary in language.DIET_WORDS. ``relevant`` is the cheap gate:
an ordinary order ("give me one masala dosa", "two coffees", "what's my total") never reaches the dietary pathway,
so its latency, wording and external calls are exactly those of the stable release.
"""
import re
from dataclasses import dataclass, field

from .language import DIET_WORDS, WORDS
from .dietary import ALLERGENS as ALLERGEN_SUBJECTS
from .understanding import budget, matches, normalize

PHRASES = {key: tuple(p for p in (normalize(x) for x in value.split("|") if ".*" not in x) if p)
           for key, value in DIET_WORDS.items()}
REGEXES = {key: [re.compile(normalize(x.replace(".*", " XWILDX ")).replace("xwildx", ".{1,40}?"))
                 for x in value.split("|") if ".*" in x] for key, value in DIET_WORDS.items()}
SUBJECTS = ("milk", "lactose", "yogurt", "butter", "ghee", "peanuts", "cashews", "tree_nuts", "gluten", "egg", "sesame",
            "soy", "mustard", "coconut", "onion", "garlic", "sugar", "meat", "paneer", "chutney")
NUMBER = r"(\d{1,4}(?:\s?\d{3})?)"
PREP_WORDS = {code: tuple(normalize(x) for x in WORDS[code].split("|")) for code in
              ("mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney")}
NEW_NOTES = {"no_garlic": "note_no_garlic", "less_oil": "note_less_oil", "no_butter": "note_no_butter",
             "no_ghee": "note_no_ghee", "no_yogurt": "note_no_yogurt", "no_dairy": "note_no_dairy",
             "no_peanuts": "note_no_peanuts", "no_cashews": "note_no_cashews", "no_nuts": "note_no_nuts",
             "no_egg": "note_no_egg", "no_chutney": "note_no_chutney", "extra_sugar": "note_extra_sugar",
             "less_salt": "note_less_salt", "no_sugar": "note_no_sugar_added"}


def spans(text, key):
    padded = f" {text} "
    found = []
    for phrase in PHRASES.get(key, ()):
        start = 0
        while True:
            at = padded.find(f" {phrase} ", start)
            if at < 0:
                break
            found.append((at, at + len(phrase), phrase))
            start = at + 1
    for pattern in REGEXES.get(key, ()):
        found += [(m.start() + 1, m.end() + 1, m.group()) for m in pattern.finditer(text)]
    return found


def has(text, key):
    return bool(spans(text, key))


def subjects_in(text):
    """[(position, subject)] in order of appearance (longest phrase wins on overlap)."""
    found = []
    for subject in SUBJECTS:
        for a, b, _ in spans(text, f"subj_{subject}"):
            found.append((a, b, subject))
    found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
    kept, end = [], -1
    for a, b, subject in found:
        if a >= end:
            kept.append((a, subject))
            end = b
    # "peanut allergy" also mentions "nut": prefer the specific subject.
    names = [s for _, s in kept]
    if "tree_nuts" in names and ("peanuts" in names or "cashews" in names):
        kept = [k for k in kept if k[1] != "tree_nuts"]
    if "milk" in names and "lactose" in names:
        kept = [k for k in kept if k[1] != "milk"]
    return kept


def preparation_notes(text):
    """[(position, code)] for every preparation note said, in order (latest wins for exclusive notes)."""
    found = []
    for code, phrases in PREP_WORDS.items():
        padded = f" {text} "
        for phrase in phrases:
            for m in re.finditer(rf"(?<= ){re.escape(phrase)}(?= )", padded):
                found.append((m.start(), m.end(), code))
    for code, key in NEW_NOTES.items():
        found += [(a, b, code) for a, b, _ in spans(text, key)]
    # "without onion and garlic" -> no_onion, no_garlic
    for m in re.finditer(r"(?:^| )(?:no|without|minus|skip|don t add|do not add|don t put|do not put|hold the|leave out|"
                         r"leave out the|bina|बिना) ((?:\S+ (?:and|or|,) )?\S+(?: and \S+)?)", text):
        for subject_at, subject in subjects_in(m.group(1)):
            code = {"onion": "no_onion", "garlic": "no_garlic", "butter": "no_butter", "ghee": "no_ghee",
                    "yogurt": "no_yogurt", "peanuts": "no_peanuts", "cashews": "no_cashews", "egg": "no_egg",
                    "chutney": "no_chutney", "milk": "no_dairy", "tree_nuts": "no_nuts"}.get(subject)
            if code:
                found.append((m.start(1) + subject_at, m.start(1) + subject_at + 1, code))
    found.sort()
    kept, end = [], -1
    for a, b, code in found:
        if a >= end or (kept and kept[-1][1] != code and a > kept[-1][0]):
            if not kept or kept[-1] != (a, code):
                kept.append((a, code))
            end = max(end, b)
    # "no extra chutney" / "no extra sugar" is taking that note back, not a new one.
    out = []
    for a, code in kept:
        before = text[max(0, a - 8):a]
        if code in ("extra_chutney", "extra_sugar", "extra_spicy") and re.search(r"(?:^| )(?:no|without|not)\s*$", before):
            out.append((a, "-" + code))
        else:
            out.append((a, code))
    # Exclusive duplicates at the same position (e.g. "no sugar" inside "no added sugar"): keep the more specific.
    dedup = {}
    for a, code in out:
        dedup.setdefault(a, code)
    return sorted(dedup.items())


def note_removals(text):
    """Codes the customer takes back: "regular spice is fine" -> mild/extra_spicy, "normal sugar", "skip the extra
    chutney", "remove the less spicy"."""
    removed = []
    if has(text, "note_regular"):
        if has(text, "spice_word") and not re.search(r"(?:less|extra|more|no|not) (?:spicy|spice)", text):
            removed += ["mild", "extra_spicy"]
        if has(text, "sugar_word") and not re.search(r"(?:less|extra|more|no|without) sugar", text):
            removed += ["less_sugar", "no_sugar", "extra_sugar", "sweet"]
        if re.search(r"(?:^| )(?:onion|onions) (?:is|are) (?:fine|ok|okay)", text) or "with onion" in text:
            removed.append("no_onion")
        if re.search(r"(?:^| )(?:normal|regular|usual) oil|oil is (?:fine|ok|okay)", text):
            removed.append("less_oil")
    for a, b, _ in spans(text, "note_cancel"):
        tail = text[b:b + 40]
        for _, code in preparation_notes(tail):
            removed.append(code.lstrip("-"))
    for _, code in preparation_notes(text):
        if code.startswith("-"):
            removed.append(code[1:])
    return list(dict.fromkeys(removed))


# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Reading:
    text: str = ""
    declarations: list = field(default_factory=list)
    retractions: list = field(default_factory=list)  # [(kind or None, subject or None)]
    reset: bool = False
    ask_allergen: bool = False
    limits: dict = field(default_factory=dict)        # continuing numeric limits ({"max_kcal": 600, "kcal_scope": ...})
    constraints: dict = field(default_factory=dict)   # this request's filters
    question: dict | None = None
    recommend: bool = False
    order: bool = False
    who: str | None = None
    notes: list = field(default_factory=list)          # [(position, code)]
    note_removals: list = field(default_factory=list)
    dishes: list = field(default_factory=list)         # exact dish ids named, in order
    generic: list = field(default_factory=list)        # [set of ids] for generic names ("dosa")
    unknown_phrase: str | None = None
    explicit_ask: bool = False

    def dietary(self):
        return bool(self.declarations or self.retractions or self.reset or self.ask_allergen or self.limits
                    or self.question or (self.recommend and self.constraints))

    def summary(self):
        return {k: v for k, v in self.__dict__.items() if v not in (None, [], {}, False, "") and k != "text"}


SELF_DECLARE = re.compile(r"(?:^| )(?:i m|i am|im|i ve|i have|i follow|i eat|i only eat|we re|we are|we follow|"
                          r"we have|my diet|मैं|हम|मुझे|ನಾನು|ನಾವು|ನನಗೆ|mujhe|main)(?= )")
QUESTION_START = re.compile(r"^(?:is|are|does|do|did|can|could|which|what|how|any|will|has|have|tell me|क्या|ಏನು|ಯಾವ)(?= )")


PRONOUNS = {"he", "she", "he s", "she s", "him", "her", "उसे", "उन्हें", "ಅವರಿಗೆ", "ಅವನಿಗೆ", "ಅವಳಿಗೆ"}


def who_of(text):
    # A named person ("my daughter") is preferred to a later pronoun ("... the idli is for her") that refers to them.
    other = sorted(spans(text, "other_marker"), key=lambda s: (s[2] in PRONOUNS, s[0]))
    if other and not re.search(r"(?:^| )(?:i m|i am|i have|mujhe|मुझे|ನನಗೆ|ನಾನು)(?= )", text[:other[0][0]]):
        phrase = other[0][2]
        return "other", phrase.replace("for ", "")
    if spans(text, "table_marker"):
        return "table", None
    return "self", None


def numbers_with(text, unit_key, window=3):
    """[(value, start, end)] for numbers within ``window`` words of a unit word ("300 calories", "20 g of protein")."""
    out = []
    units = spans(text, unit_key)
    for m in re.finditer(r"(?<!\S)(\d{1,4})(?:\s?(?:g|gm|gms|grams|gram|kcal|cal))?(?!\S)", text):
        for a, b, _ in units:
            gap = text[m.end():a] if a >= m.end() else text[b:m.start()]
            if len(gap.split()) <= window and not re.search(r"\d", gap):
                out.append((int(m.group(1)), m.start(), m.end()))
                break
    for m in re.finditer(r"(?<!\S)(\d{1,4})(g|gm|kcal|cal)(?!\S)", text):
        for a, b, _ in units:
            gap = text[m.end():a] if a >= m.end() else text[b:m.start()]
            if len(gap.split()) <= window and not re.search(r"\d", gap):
                out.append((int(m.group(1)), m.start(), m.end()))
                break
    return out


def direction_near(text, start, end):
    """"max" | "min" | None for a number at [start, end)."""
    before, after = text[max(0, start - 30):start], text[end:end + 30]
    if re.search(r"(?:at least|atleast|minimum|min|more than|over|above|कम से कम|ಕನಿಷ್ಠ)\s+(?:\S+\s+)?$", before):
        return "min"
    if re.search(r"(?:under|below|less than|within|max|maximum|at most|up to|upto|no more than|not more than|"
                 r"limit of|limit is|only have|have only|i have|only|remaining|left|budget of)\s+(?:\S+\s+)?$", before):
        return "max"
    if re.search(r"^\s*(?:\S+\s+){0,2}(?:से कम|के अंदर|तक|ಕ್ಕಿಂತ ಕಡಿಮೆ|ಒಳಗೆ|or less|or under|max|remaining|left)", after):
        return "max"
    if re.search(r"^\s*(?:\S+\s+){0,2}(?:or more|plus|minimum|से ज्यादा|ಕ್ಕಿಂತ ಹೆಚ್ಚು)", after):
        return "min"
    return None


CATEGORIES = {"beverages": "beverages", "desserts": "desserts", "starters": "starters", "mains": "mains",
              "breakfast": "breakfast"}


def category_of(text):
    from .understanding import has as word
    for key in ("beverages", "desserts", "starters", "mains", "breakfast"):
        if word(text, key):
            return key
    if re.search(r"(?:^| )(?:drink|drinks|beverage|beverages|juice|पीने|ಕುಡಿಯಲು)(?= |$)", text):
        return "beverages"
    if re.search(r"(?:^| )(?:dessert|desserts|sweet dish|something sweet|मीठा|ಸಿಹಿ)(?= |$)", text):
        return "desserts"
    return None


def read(raw, items, focus=None):
    """Read one utterance. ``items``: the live menu {id: item}."""
    text = normalize(raw)
    r = Reading()
    r.text = text
    selected, ambiguous, *_ = matches(text, items, False)
    r.dishes = list(dict.fromkeys(k for *_, k in selected))
    r.generic = [set(ids) for ids in ambiguous.values()] if isinstance(ambiguous, dict) else []
    # Subjects are read with dish names masked: "chicken biryani" names a dish, not the subject "meat".
    unmasked = text
    for a, b, *_ in [*selected, *((a, b) for a, b in (ambiguous or {}))]:
        text = text[:a] + " " * (b - a) + text[b:]
    subjects = subjects_in(re.sub(r" +", " ", text))
    text = unmasked
    subject_names = [s for _, s in subjects]
    scope, who = who_of(text)
    r.who = who if scope == "other" else None
    if spans(text, "for_other") and not spans(text, "for_self"):
        named = spans(text, "for_other")[0][2].replace("for ", "")
        if named not in PRONOUNS or not r.who:  # "for her" refers back to "my daughter" when she was named.
            r.who = named
    # ----------------------------------------------------------------------------------------- retractions / reset
    if has(text, "reset_profile"):
        r.reset = True
    negated_declaration = re.search(r"(?:^| )(?:i m not|i am not|im not|we re not|we are not|not anymore|no longer|"
                                    r"actually i m not|actually i am not|मैं .{0,20}नहीं हूं|ನಾನು .{0,20}ಅಲ್ಲ)(?= |$)", text)
    can_eat = re.search(r"(?:^|(?<!what)(?<!which)(?<!where) )(?:i can eat|i can have|i can take|is fine now|"
                        r"i m fine with|i am fine with|i m ok with|i am ok with|i m okay with|i am okay with|"
                        r"fine with|no problem with|is fine for me|are fine for me|"
                        r"is okay now|are fine now|forget (?:the|my|about)|ignore (?:the|my)|remove my|cancel my)(?= |$)",
                        text)
    # ------------------------------------------------------------------------------------------------ declarations
    allergy = [s for s in spans(text, "allergic")]
    question_shape = bool(QUESTION_START.search(text)) or raw.strip().endswith("?")
    if allergy and not r.reset:
        near = [s for a, s in subjects if s not in ("meat", "paneer", "chutney", "sugar", "onion", "garlic")]
        allergy_q = re.search(r"(?:any|which|what) allerg|allergens? (?:in|info)|for allergies", text)
        if (negated_declaration or can_eat) and near:
            r.retractions += [("allergy", s) for s in near]
        elif near and not allergy_q:
            subject_map = {"lactose": "milk", "yogurt": "milk", "butter": "milk", "ghee": "milk"}
            for s in dict.fromkeys(subject_map.get(s, s) for s in near):
                r.declarations.append({"kind": "allergy", "subject": s, "scope": scope, "who": r.who,
                                       "severe": has(text, "severe")})
        elif not near and not allergy_q and SELF_DECLARE.search(text) and not question_shape:
            r.ask_allergen = True  # "I have a food allergy": which one? (one concise question)
    if has(text, "allergen_free"):
        r.ask_allergen = True
        r.recommend = True
    if has(text, "intolerant"):
        subject = "lactose" if any(s in ("lactose", "milk", "yogurt", "butter", "ghee") for s in subject_names) or \
            "lactose" in text else ("gluten" if "gluten" in subject_names else next(iter(subject_names), None))
        if subject:
            if negated_declaration or can_eat:
                r.retractions.append(("intolerance", subject))
            else:
                r.declarations.append({"kind": "intolerance", "subject": subject, "scope": scope, "who": r.who,
                                       "severe": False})
    elif "lactose" in subject_names and re.search(r"(?:lactose free|no lactose|avoid lactose|without lactose)", text):
        r.declarations.append({"kind": "intolerance", "subject": "lactose", "scope": scope, "who": r.who,
                               "severe": False})
    declaring = bool(SELF_DECLARE.search(text)) and not question_shape
    for diet in ("vegan", "jain"):
        if has(text, diet):
            continuing = declaring or re.search(rf"(?:follow|eat|am|m|are|re) (?:a |an |strict |strictly )?{diet}", text)
            if (negated_declaration or can_eat) and continuing:
                r.retractions.append(("diet", diet))
            elif continuing:
                r.declarations.append({"kind": "diet", "subject": diet, "scope": scope, "who": r.who,
                                       "severe": False})
            else:
                r.constraints.setdefault("diets", []).append(diet)
    if has(text, "vegetarian_self"):
        r.declarations.append({"kind": "diet", "subject": "vegetarian", "scope": scope, "who": r.who, "severe": False})
    elif negated_declaration and re.search(r"vegetarian|veg(?= |$)", text):
        r.retractions.append(("diet", "vegetarian"))
    # Exclusions and dislikes: "I don't eat eggs", "I can't eat gluten", "I'm avoiding sugar", "I don't like garlic".
    exclusion = re.search(r"(?:^| )(?:i don t eat|i do not eat|i can t eat|i cannot eat|i can not eat|i avoid|"
                          r"i m avoiding|i am avoiding|i don t take|i do not take|i can t have|i cannot have|"
                          r"we don t eat|we do not eat|we avoid|i m off|i am off|avoid (?:\S+ )?in my food|"
                          r"(?:she|he|they|daughter|son|wife|husband|friend|kid|child|mother|father|mom|dad) "
                          r"(?:can t|cannot|can not|doesn t|does not|don t) (?:have|eat|take)|"
                          r"keep (?:\S+ )?out of my food|no (?:\S+ )?in my food|नहीं खाता|नहीं खाती|नहीं खाते|"
                          r"ತಿನ್ನುವುದಿಲ್ಲ|ತಿನ್ನಲ್ಲ|nahi khata|nahi khati)(?= |$)", text)
    dislike = re.search(r"(?:^| )(?:i don t like|i do not like|i hate|not a fan of|पसंद नहीं|ಇಷ್ಟವಿಲ್ಲ)(?= |$)", text)
    if (exclusion or dislike) and not has(text, "intolerant") and not allergy:
        if dislike and re.search(r"oily|greasy|fried food|तेल|ಎಣ್ಣೆ", text):
            r.declarations.append({"kind": "preference", "subject": "low_oil", "scope": scope, "who": r.who,
                                   "severe": False})
        else:
            for s in dict.fromkeys(subject_names):
                if s == "meat":
                    r.declarations.append({"kind": "diet", "subject": "vegetarian", "scope": scope, "who": r.who,
                                           "severe": False})
                elif s in ALLERGEN_SUBJECTS and not dislike and re.search(r"(?:can t|cannot|can not) (?:have|eat)", text):
                    # "can't have peanuts" about a food allergen: handled with allergy care (verified, never assured).
                    r.declarations.append({"kind": "allergy", "subject": s, "scope": scope, "who": r.who,
                                           "severe": False})
                elif s not in ("paneer",):
                    r.declarations.append({"kind": "dislike" if dislike else "exclusion",
                                           "subject": "lactose" if s == "lactose" else s, "scope": scope,
                                           "who": r.who, "severe": False})
    if (negated_declaration or can_eat) and not r.retractions and subject_names and not r.declarations:
        r.retractions += [(None, s) for s in dict.fromkeys(subject_names)]
    if re.search(r"(?:i m|i am|we re|we are) (?:not )?(?:vegan|jain)", text) and negated_declaration:
        r.declarations = [d for d in r.declarations if d["kind"] != "diet"]
    # ------------------------------------------------------------------------------------------------- constraints
    masked = text
    kcal = numbers_with(text, "calories")
    protein = numbers_with(text, "protein")
    fat = numbers_with(text, "fat")
    carbs = numbers_with(text, "carbs")
    for found in (kcal, protein, fat, carbs):
        for _, a, b in found:
            masked = masked[:a] + " " * (b - a) + masked[b:]
    soft = has(text, "soft")
    for value, a, b in kcal:
        direction = direction_near(text, a, b) or ("max" if not question_shape or has(text, "under") else None)
        if direction == "max":
            target = {"max_kcal": value}
            if has(text, "remaining") or has(text, "limit_continuing"):
                r.limits.update({"max_kcal": value, "kcal_scope": "meal"})
            else:
                target["kcal_scope"] = "meal" if has(text, "per_meal") else "dish"
                r.constraints.update(target)
            if soft:
                r.constraints["kcal_soft"] = True
    for value, a, b in protein:
        if direction_near(text, a, b) in ("min", None):
            r.constraints["min_protein_g"] = value
    for value, a, b in fat:
        if direction_near(text, a, b) in ("max", None):
            r.constraints["max_fat_g"] = value
    for value, a, b in carbs:
        if direction_near(text, a, b) in ("max", None):
            r.constraints["max_carbs_g"] = value
    goals = []
    if (has(text, "protein") and (has(text, "high") or re.search(r"protein (?:rich|packed)|rich in protein", text))
            and not protein) or (has(text, "gym") and not protein):
        goals.append("high_protein")
    elif has(text, "protein") and not protein and not question_shape:
        goals.append("high_protein")
    if has(text, "fat") and (has(text, "low") or "fat free" in text) and not fat:
        goals.append("low_fat")
    if has(text, "carbs") and has(text, "low") and not carbs:
        goals.append("low_carb")
    if has(text, "low_oil_phrase") and not r.dishes:
        goals.append("low_oil")
    if has(text, "low_cal_phrase") and has(text, "calories") or re.search(r"low (?:calorie|cal)", text):
        goals.append("low_calorie")
    if (has(text, "light_compare") or has(text, "healthy") or has(text, "diet_generic")) and not r.dishes:
        goals.append("lighter")
    if re.search(r"(?:low|less|no) sugar|sugar free|without sugar|avoid(?:ing)? sugar", text) and not r.dishes:
        goals.append("low_sugar")
    if goals:
        r.constraints["goals"] = list(dict.fromkeys(goals))
    money = budget(masked)
    if money:
        r.constraints["max_price_paise"] = (money // 100) * 100
        if soft:
            r.constraints["price_soft"] = True
    category = category_of(text)
    if category and (r.constraints or goals or r.declarations or r.ask_allergen):
        r.constraints["category"] = category
    excluded = []
    if re.search(r"(?:^| )(?:without|no|free of|free from|avoid)(?= )", text) and not (r.dishes or r.generic):
        excluded = [s for s in subject_names if s not in ("meat",)]
        if "dairy free" in text or "lactose free" in text:
            excluded.append("milk")
    if excluded and not r.declarations:
        r.constraints["exclude"] = list(dict.fromkeys(excluded))
    if re.search(r"(?:^| )(?:vegetarian|veg|शाकाहारी|ಸಸ್ಯಾಹಾರಿ)(?= |$)", text) and not re.search(r"non veg", text) \
            and not any(d["subject"] == "vegetarian" for d in r.declarations):
        r.constraints.setdefault("diets", []).append("vegetarian")
    if r.constraints.get("diets") == [] or (list(r.constraints) == ["diets"] and r.constraints["diets"] == ["vegetarian"]
                                             and not goals):
        # Plain "vegetarian options": the existing recommendation engine answers it as before.
        r.constraints.pop("diets", None)
    # --------------------------------------------------------------------------------------------------- questions
    nutrient_words = [k for k in ("calories", "protein", "fat", "carbs", "fibre", "sodium") if has(text, k)]
    if "sugar_content" in text or re.search(r"how much sugar|sugar (?:content|in)", text):
        nutrient_words.append("sugar")
    superlative = re.search(r"(?:^| )(?<!at )(?:lowest|least|highest|most|fewest)(?= )", text) \
        and nutrient_words and not r.dishes
    comparing = (superlative or has(text, "compare_which")) and (has(text, "more_than") or has(text, "less_than")
                                                or has(text, "light_compare")) and (nutrient_words or has(text, "light_compare"))
    if comparing:
        nutrient = (nutrient_words or ["calories"])[0]
        direction = "less" if (has(text, "less_than") or re.search(r"lighter|lightest|healthier|less heavy", text)) \
            else "more"
        if re.search(r"heavier|heaviest", text):
            direction = "more"
        r.question = {"kind": "compare", "nutrient": nutrient, "direction": direction, "category": category}
    elif nutrient_words and (has(text, "how_many") or question_shape or re.search(
            r"(?:calories|protein|fat|carbs|nutrition) (?:in|of|for)|(?:^| )(?:calorie|calories|kcal) (?:count|value)", text)
            or has(text, "nutrition")) and not (r.constraints.get("goals") and has(text, "what_can_i_eat")) \
            and not any(k in r.constraints for k in ("max_kcal", "min_protein_g", "max_fat_g", "max_carbs_g")):
        servings = None
        m = re.search(r"(?:^| )(\d{1,2}|one|two|three|four|five|six) (?:servings|serving|plates|plate|portions|portion|"
                      r"pieces|cups|glasses)", " ".join(re.sub(r"[^\w\s]", " ", raw.lower()).split()))
        if m:
            servings = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m.group(1)) or int(m.group(1))
        target = "cart" if has(text, "my_order") or re.search(r"(?:^| )(?:in total|altogether|total)(?= |$)", text) \
            else ("that" if has(text, "this_dish") and not r.dishes else None)
        r.question = {"kind": "nutrient", "nutrients": nutrient_words, "target": target, "servings": servings}
    elif has(text, "nutrition") and (r.dishes or has(text, "this_dish")):
        r.question = {"kind": "nutrient", "nutrients": ["calories", "protein", "carbs", "fat"], "target": None,
                      "servings": None}
    elif has(text, "can_without") and (r.dishes or has(text, "this_dish") or r.generic):
        codes = [c for _, c in preparation_notes(text) if not c.startswith("-")]
        if codes:
            r.question = {"kind": "can_without", "codes": codes}
    if r.question is None and not r.declarations:
        dish_ref = r.dishes or r.generic or has(text, "this_dish")
        if (has(text, "method_q") or (question_shape and re.search(
                r"(?:^| )(?:fried|deep fried|grilled|baked|steamed|roasted|oily|greasy)(?: |$)", text))) and dish_ref:
            r.question = {"kind": "method"}
        elif has(text, "marinade_q") and (dish_ref or question_shape):
            r.question = {"kind": "marinade"}
        elif has(text, "flour_q") and question_shape and dish_ref and not has(text, "subj_gluten"):
            r.question = {"kind": "flour"}
        elif has(text, "batter_q") and question_shape and dish_ref:
            r.question = {"kind": "base"}
        elif re.search(r"difference between|different from|फर्क|अंतर|ವ್ಯತ್ಯಾಸ", text) and len(r.dishes) >= 1:
            r.question = {"kind": "difference"}
        elif has(text, "ingredients_q") and dish_ref and not has(text, "allergic"):
            r.question = {"kind": "ingredients"}
        elif subject_names and question_shape and dish_ref and (has(text, "contains_q") or re.search(
                r"(?:^| )(?:is|are|does|do|any)(?= )", text)) and not has(text, "allergic"):
            r.question = {"kind": "contains", "subjects": [s for s in dict.fromkeys(subject_names)
                                                           if s not in ("meat",) or True]}
        elif re.search(r"(?:any|which|what) allergens?|allergens? (?:in|info)", text) and dish_ref:
            r.question = {"kind": "allergens"}
        elif re.search(r"^(?:what is|what s|what are|tell me about|describe)(?= )", text) and r.dishes \
                and len(text.split()) <= len(" ".join(items[r.dishes[0]]["names"]["en-IN"].split()).split()) + 4:
            r.question = {"kind": "describe"}
    similar_ask = re.search(r"(?:^| )(?:similar|like the|instead of|alternative|alternatives|same as|close to)(?= |$)",
                            text)
    if r.question is None and not r.declarations and not r.constraints and not similar_ask and (
            has(text, "availability_q") or re.search(
            r"(?:^| )(?:is|are) (.{2,40}) available(?: |$)", text) or (
            question_shape and not r.dishes and not r.generic and (has(text, "flour_q") or has(text, "ingredients_q")
                                                                   or has(text, "method_q")))):
        r.question = {"kind": "availability"}
        if not r.dishes and not r.generic:
            r.unknown_phrase = unknown_dish_phrase(text)
            if not r.unknown_phrase:
                r.question = None
    # ------------------------------------------------------------------------------------------- recommendations
    explicit = has(text, "what_can_i_eat") or has(text, "gym") or has(text, "healthy") or has(text, "availability_q")
    numeric = any(k in r.constraints for k in ("max_kcal", "min_protein_g", "max_fat_g", "max_carbs_g"))
    r.explicit_ask = bool(explicit)
    notes_only = bool(preparation_notes(text)) and not explicit and not numeric
    asks = explicit or (r.constraints and not (r.dishes or r.generic) and not r.question and not notes_only)
    r.recommend = r.recommend or bool(asks and (r.constraints or r.declarations or goals) and not r.question)
    if re.search(r"(?:what s|what is|anything|something|which (?:dishes|ones?) (?:are|is)) safe|safe for (?:me|us|him|her)",
                 text) and not r.dishes:
        r.recommend, r.explicit_ask = True, True
    elif r.declarations and has(text, "what_can_i_eat"):
        r.recommend = True
    # "Is the paneer butter masala ok for someone who is lactose intolerant?": an enquiry about a hypothetical person is
    # a question about the dish, never a restriction kept for this table (brief: Level 2 never becomes Level 3).
    if r.declarations and question_shape and (r.dishes or r.generic) and re.search(
            r"(?:^| )(?:someone|somebody|anyone|anybody|a person|people|person|customers|guests|those|kids|children)"
            r"(?: |$)", text) and not SELF_DECLARE.search(text):
        subjects = [d["subject"] for d in r.declarations if d["kind"] in ("allergy", "intolerance", "exclusion")]
        diets = [d["subject"] for d in r.declarations if d["kind"] == "diet"]
        r.declarations = []
        r.question = ({"kind": "contains", "subjects": list(dict.fromkeys(subjects))} if subjects
                      else {"kind": "suitable", "diets": diets} if diets else r.question)
        r.order = False
    # "I'm allergic to milk. Does Paneer Tikka contain it?": "it" is what was just declared.
    if r.declarations and not r.question and (r.dishes or r.generic) and re.search(
            r"(?:contain|contains|have|has|use|uses|got) (?:it|that|them|any)(?: |$)|(?:is|are) (?:it|that|they) in ", text):
        subjects = [d["subject"] for d in r.declarations if d["kind"] in ("allergy", "intolerance", "exclusion")]
        if subjects:
            r.question = {"kind": "contains", "subjects": list(dict.fromkeys(subjects))}
            r.order = False
    # A diet named with a dish as a question ("is the gobi manchurian vegan?", "ರವೆ ದೋಸೆ ಜೈನ ಆಹಾರಕ್ಕೆ ಸರಿಯೇ"): a
    # suitability question about that dish, answered from its recorded facts -- never an order or a restriction.
    if r.constraints.get("diets") and (r.dishes or r.generic) and not r.question and (
            question_shape or raw.strip().endswith("?") or re.search(
                r"(?:^| )(?:can|could) \S+(?: \S+)? (?:eat|have)|suitable|ok for|okay for|fine for|good for|"
                r"ठीक है|सही है|चलेगा|ಸರಿಯೇ|ಸರಿ ಇದೆಯೇ|ಆಗುತ್ತದೆಯೇ|ಹೊಂದುತ್ತದೆಯೇ", text)):
        r.question = {"kind": "suitable", "diets": list(r.constraints["diets"])}
        r.recommend = False
    # --------------------------------------------------------------------------------------------- preparation notes
    r.notes = preparation_notes(text)
    r.note_removals = note_removals(text)
    r.order = bool(r.dishes or r.generic) and (has(text, "order_verb") or not (question_shape or r.declarations)) \
        and r.question is None and not re.search(r"(?:is|are) for (?:me|him|her|my )", text)
    return r


FILLER = {"any", "some", "a", "an", "the", "please", "here", "today", "now", "tonight", "also", "by", "chance",
          "do", "you", "have", "serve", "guys", "got", "is", "there", "are", "available", "of", "make", "it", "on",
          "menu", "your", "in", "stock", "kya", "hai", "aapke", "paas", "milega", "milegi", "आपके", "पास", "है",
          "क्या", "मिलेगा", "मिलेगी", "ಇದೆಯಾ", "ಸಿಗುತ್ತಾ", "ಇದೆಯೇ", "ಸಿಗುತ್ತದೆಯಾ", "ನಿಮ್ಮಲ್ಲಿ", "ನಿಮ್ಮ", "ಹತ್ತಿರ",
          "can", "i", "get", "we", "something", "like", "called", "dish", "item", "food", "that", "made", "with",
          "from", "or", "atta", "maida", "flour", "ingredients", "ingredient", "what", "how", "cooked", "prepared",
          "fried", "grilled", "does", "contain", "contains"}
NOT_A_DISH = {"what", "which", "else", "anything", "everything", "options", "option", "for", "me", "us", "to", "eat",
              "drink", "good", "nice", "special", "specials", "recommend", "veg", "vegetarian", "non", "breakfast",
              "lunch", "dinner", "starters", "starter", "mains", "desserts", "dessert", "beverages", "drinks", "sweet",
              "spicy", "light", "menu", "time", "table", "wifi", "water", "bill", "seat", "seats", "toilet", "washroom",
              "space", "room", "parking", "card", "upi", "change", "offer", "offers", "discount", "my", "order", "cart",
              "total", "it", "this", "those", "these", "them", "more", "else", "kuch", "क्या", "ಏನು", "all", "foods",
              "items", "dishes", "stuff", "things", "else", "today s", "left", "ready", "fresh", "hot", "cold",
              "खाने", "खाना", "में", "पीने", "लिए", "आज", "ಊಟ", "ತಿನ್ನಲು", "ಕುಡಿಯಲು", "ಇವತ್ತು", "ಏನಿದೆ", "khane", "mein",
              "khana", "peene", "aaj"}


def unknown_dish_phrase(text):
    words = [w for w in text.split() if w not in FILLER and not w.isdecimal()]
    phrase = " ".join(words).strip()
    if not phrase or len(phrase) > 40 or len(words) > 4 or any(w in NOT_A_DISH for w in words):
        return None
    return phrase


def relevant(raw):
    """Cheap gate: could this utterance need the dietary pathway? (False for every ordinary order.)"""
    text = normalize(raw)
    keys = ("allergic", "intolerant", "calories", "protein", "fat", "carbs", "fibre", "sodium", "nutrition",
            "vegan", "jain", "vegetarian_self", "gym", "healthy", "diet_generic", "light_compare", "low_oil_phrase",
            "ingredients_q", "method_q", "marinade_q", "allergen_free", "reset_profile", "availability_q",
            "subj_lactose", "subj_peanuts", "subj_cashews", "subj_gluten", "subj_egg", "subj_sesame", "subj_garlic",
            "subj_butter", "subj_ghee", "subj_yogurt", "note_less_oil", "note_no_dairy", "note_extra_sugar",
            "split_servings", "can_without", "difference_q", "flour_q", "batter_q")
    if any(has(text, k) for k in keys) or note_removals(text):
        return True
    if QUESTION_START.search(text) and re.search(r"(?:^| )(?:fried|deep fried|grilled|baked|steamed|roasted|oily|greasy)"
                                                 r"(?: |$)", text):
        return True
    if re.search(r"(?:^| )(?:i don t eat|i do not eat|i can t eat|i cannot eat|i m avoiding|i am avoiding|"
                 r"i don t like|i hate|avoiding|nahi khata|नहीं खाता|ತಿನ್ನುವುದಿಲ್ಲ)(?= |$)", text):
        return True
    if re.search(r"(?:^| )(?:is|are) .{2,40} available(?: |$)", text):
        return True
    notes = [c for _, c in preparation_notes(text)]
    return len(notes) >= 2 or any(c.startswith("-") for c in notes)
