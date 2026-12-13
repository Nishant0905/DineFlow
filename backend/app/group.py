"""Intelligent group ordering: structured group requirements and a deterministic meal planner (docs/GROUP_ORDERING.md).

Two pure parts, no database writes and no model calls:

* ``read(text, ...)`` turns a customer's words into structured *changes* to a group request (diners, budget, diet
  split, individual and group-wide restrictions, components such as drinks or starters, nutrition limits) and the
  follow-up signals (cheaper, replace a dish, accept, decline, a nutrition question).
* ``plan(req, items, ...)`` searches a bounded space of combinations of the restaurant's own available dishes, with
  integer-paise arithmetic, and returns up to three ranked plans plus the evidence (candidates, exclusions and why).

Every dish, price and nutrition value comes from ``menu_items``; quantities follow fixed, stated rules (one main per
diner, one starter plate per three diners, ...) and are always presented as estimates. Restrictions are assessed with
the dietary engine (``dietary.assess``), so allergy and intolerance logic is the same as for a single customer.
"""
import math
import re
from itertools import combinations, product

from . import dietary as D

MAX_DINERS = 30
MAX_LINE = 20  # cart_items.quantity CHECK(1..20)
SEARCH_LIMIT = 40_000  # evaluated combinations at most (bounded search; typically a few hundred)

# ---------------------------------------------------------------------------------------------------------------------
# Vocabulary (English, Hindi, Kannada and their common Latin-script forms). Kept here, by language, with the reader.
# ---------------------------------------------------------------------------------------------------------------------
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "a couple": 2, "couple": 2,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "che": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "barah": 12, "baarah": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दस": 10, "ग्यारह": 11, "बारह": 12,
    "ondu": 1, "eradu": 2, "mooru": 3, "naalku": 4, "nalku": 4, "aidu": 5, "aaru": 6, "elu": 7, "entu": 8,
    "ombattu": 9, "hattu": 10,
    "ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8, "ಒಂಬತ್ತು": 9,
    "ಹತ್ತು": 10, "ಒಬ್ಬರು": 1, "ಒಬ್ಬರಿಗೆ": 1, "ಇಬ್ಬರು": 2, "ಇಬ್ಬರಿಗೆ": 2, "ಮೂವರು": 3, "ನಾಲ್ವರು": 4, "ಐವರು": 5,
}
_NUM_ALT = "|".join(sorted(map(re.escape, NUMBER_WORDS), key=len, reverse=True))
NUM = rf"(\d{{1,2}}|{_NUM_ALT})"
PEOPLE = (r"(?:people|persons|person|of us|friends|guests|diners|members|pax|adults|colleagues|log|logon|logo|jan|"
          r"लोग|लोगों|लोगो|जन|ಜನ|ಜನರು|ಜನರಿಗೆ|ಮಂದಿ|ಸ್ನೇಹಿತರು)")
CHILDREN = r"(?:children|kids|child|bachche|bacche|बच्चे|बच्चों|ಮಕ್ಕಳು|ಮಕ್ಕಳಿಗೆ)"
ADULTS = r"(?:adults|adult|bade|बड़े|ವಯಸ್ಕರು)"
NONVEG = r"(?:non[ -]?veg(?:etarians?|etarian|gies)?|मांसाहारी|नॉन[ -]?वेज|ಮಾಂಸಾಹಾರಿ(?:ಗಳು)?|ನಾನ್[ -]?ವೆಜ್)"
VEG = r"(?:veg(?:etarians?|etarian|gies|an)?|शाकाहारी|वेज|ಸಸ್ಯಾಹಾರಿ(?:ಗಳು)?|ವೆಜ್)"
DRINK = r"(?:drinks?|beverages?|sodas?|lime sodas?|coffees?|chais?|teas?|ड्रिंक्स?|पेय|ಪಾನೀಯ(?:ಗಳು)?|ಡ್ರಿಂಕ್ಸ್?)"
STARTER = r"(?:starters?|appeti[sz]ers?|snacks to share|स्टार्टर्?स?|ಸ್ಟಾರ್ಟರ್(?:ಗಳು|ಸ್)?)"
DESSERT = r"(?:desserts?|sweets?|मिठाई|स्वीट|ಸಿಹಿ(?:ತಿಂಡಿ)?|ಡೆಸರ್ಟ್)"
SUGGEST = (r"(?:suggest|recommend|plan|propose|what should we|what can we|what do you|help us|combo|combination|"
           r"meal|lunch|dinner|breakfast|budget|within|under|feed|enough|share|सुझाव|बताइए|बताओ|बताइये|खाना|बजट|"
           r"ಸಲಹೆ|ಹೇಳಿ|ಊಟ|ಬಜೆಟ್|sujhav|batao|bataiye|khana)")
NEGATE = (r"(?:remove|no|without|skip|drop|minus|don t want|do not want|dont want|cancel|take off|take out|leave out|"
          r"हटा|हटाओ|नहीं चाहिए|बिना|ಬೇಡ|ತೆಗೆ)")
# Words that ask for a whole meal to be planned (not "something for two under ₹400", which the existing table-budget
# recommendation answers with one dish for the party: recommend.py, test_round4_conversation).
MEAL = (r"(?:meal|meals|lunch|dinner|breakfast|combo|combination|plan|feed|enough for|share|sharing|full order|"
        r"what should we (?:order|eat|get|have)|order for (?:all of us|us all|the table|everyone)|thali|"
        r"(?:suggest|recommend)\w* (?:some |a |the |good )?food|food for|something to eat|what to order|"
        r"खाना|भोजन|लंच|डिनर|ಊಟ|khana|bhojan)")
ACCEPT = re.compile(
    r"(?:^|\b)(?:add (?:that|this|it|them|those|everything|all of (?:it|that|them)|all|the (?:whole |full |complete )?"
    r"(?:meal|combo|combination|order|recommendation|suggestion|plan|lot)|the (?:first|second|third|original|"
    r"previous|earlier|last|other) (?:one|option|combination|combo|meal|plan|suggestion))"
    r"|(?:we ll|we will|i ll|i will|let s|lets) (?:take|have|go with|do) (?:it|that|this|them|the)"
    r"|(?:order|book|get us|go with|take) (?:that|this|it|the (?:first|second|third|original|previous) (?:one|option|"
    r"combination|combo|meal))|yes add|add everything you recommended|sounds good|perfect|let s do it|lets do it"
    r"|^(?:yes|yeah|yep|yup|ok|okay|sure|fine|done|great|alright|all right|please do|haan|haan ji|ha|ji|theek hai|"
    r"thik hai|हाँ|हां|जी|ठीक है|जोड़ दो|जोड़ दीजिए|ಹೌದು|ಸರಿ|ಸೇರಿಸಿ|houdu|sari)(?: please| ji| add| it| that| kar do|"
    r" kar dijiye| kardo| jod do| daal do| de do| chalega| theek hai| thik hai)*$"
    r"|^(?:add|jod|daal) (?:kar do|kar dijiye|do|dijiye)$|^chalega$"
    r"|जोड़ दो|जोड़ दीजिए|ऑर्डर कर दो|ಸೇರಿಸಿ|ಆರ್ಡರ್ ಮಾಡಿ)(?:\b|$)")
DECLINE = re.compile(r"^(?:no|nope|nah|not now|no thanks|no thank you|not yet|leave it|forget it|never mind|nevermind|"
                     r"nahi|nahin|नहीं|ना|ಬೇಡ|ಇಲ್ಲ|beda|illa)(?: thanks| thank you| please| ji)*$")
CHEAPER = re.compile(r"\b(?:cheaper|less expensive|lower (?:the )?(?:price|cost|bill)|reduce (?:the )?(?:price|cost|"
                     r"total|bill)|budget friendly|more economical|economical|cost less|सस्ता|सस्ते|कम दाम|कम पैसे|"
                     r"sasta|saste|ಅಗ್ಗ|ಕಡಿಮೆ ಬೆಲೆ|kam daam)\b")
OPTION_WORDS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "option one": 0, "option two": 1,
                "option three": 2, "pehla": 0, "पहला": 0, "दूसरा": 1, "ಮೊದಲ": 0, "ಎರಡನೇ": 1}
ORIGINAL = re.compile(r"\b(?:original|previous|earlier|the one before|first one you|first combination|"
                      r"पहले वाला|पहले वाली|ಮೊದಲಿನ|ಹಿಂದಿನ)\b")
NUTRITION_Q = re.compile(r"(?:calorie|kcal|protein|कैलोरी|प्रोटीन|ಕ್ಯಾಲೊರಿ|ಕ್ಯಾಲೋರಿ|ಪ್ರೋಟೀನ್)")
PRICE_Q = re.compile(r"\b(?:how much|what s the total|whats the total|what is the total|total|कितना|कितने का|ಎಷ್ಟು)\b")
KCAL = r"(?:k?cal(?:orie)?s?|कैलोरी|ಕ್ಯಾಲೊರಿ|ಕ್ಯಾಲೋರಿ)"
PER_PERSON = (r"(?:per (?:person|head|plate|diner)|each|a head|a person|apiece|for each|प्रति व्यक्ति|हर व्यक्ति|"
              r"हर एक|ಒಬ್ಬರಿಗೆ|ತಲಾ|ಪ್ರತಿ ವ್ಯಕ್ತಿ)")
TOTAL_WORDS = r"(?:in total|total|altogether|whole meal|entire meal|for the (?:whole |entire )?(?:table|group|meal))"
RUPEE = r"(?:rs\.?|inr|₹|rupees?|bucks|रुपये|रुपए|रुपया|रु\.?|ರೂಪಾಯಿ(?:ಗಳು)?|ರೂ\.?)"
THOUSAND = r"(?:thousand|hazaar|hazar|हज़ार|हजार|ಸಾವಿರ)"
WHO = (r"(?:(\d{1,2}|" + _NUM_ALT + r")|someone|somebody|my (?:friend|wife|husband|son|daughter|kid|child|mother|"
       r"father|brother|sister|colleague|partner|mom|dad)|one of (?:us|them))")
RESTRICTION_DIET = {"vegan": "vegan", "jain": "jain"}
EXCLUDE_SUBJECTS = {"dairy": "milk", "milk": "milk", "gluten": "gluten", "wheat": "gluten", "egg": "egg", "eggs": "egg",
                    "nuts": "tree_nuts", "peanuts": "peanuts", "peanut": "peanuts", "onion": "onion", "onions": "onion",
                    "garlic": "garlic", "cashews": "cashews", "cashew": "cashews", "soy": "soy", "sesame": "sesame",
                    "coconut": "coconut", "mustard": "mustard"}
GROUP_WIDE = re.compile(r"\b(?:we are all|we re all|all of us|everyone|everybody|whole table|whole group|nobody|none of "
                        r"us|for anyone|for everyone|sab(?:hi)?|सब|सभी|ಎಲ್ಲರೂ|ಎಲ್ಲರಿಗೂ)\b")


# Short acceptances in the cloud-assisted languages, read from the customer's own words only while a group
# recommendation is on offer (main.respond may hand conversation.converse a canonical reading that lost them, e.g.
# "ശരി, ചേർക്കൂ" read as "yes chicken"). Never used when the turn names a dish or a change.
ACCEPT_NATIVE = {
    "ml-IN": ("ശരി", "ചേർക്കൂ", "ചേർക്കുക", "അതെ", "ചേർത്തോളൂ"),
    "ta-IN": ("சரி", "சேர்த்துவிடுங்கள்", "சேருங்கள்", "சேர்க்கவும்", "ஆமாம்", "சேர்"),
    "te-IN": ("సరే", "అవును", "జోడించండి", "జోడించు", "కలపండి"),
    "mr-IN": ("हो", "जोडा", "ठीक आहे", "चालेल"),
    "bn-IN": ("হ্যাঁ", "ঠিক আছে", "যোগ করুন", "যোগ করো"),
    "gu-IN": ("હા", "ઉમેરો", "બરાબર", "ઠીક છે"),
    "pa-IN": ("ਹਾਂ", "ਜੋੜੋ", "ਠੀਕ ਹੈ", "ਪਾ ਦਿਓ"),
    "od-IN": ("ହଁ", "ଯୋଡ଼ନ୍ତୁ", "ଠିକ ଅଛି", "ମିଶାନ୍ତୁ"),
}
NATIVE_NEGATION = ("വേണ്ട", "இல்லை", "வேண்டாம்", "వద్దు", "కాదు", "नको", "না", "না", "ના", "ਨਹੀਂ", "ନା", "ନାହିଁ", "नहीं")


CHEAPER_NATIVE = ("చౌక", "తక్కువ ధర", "மலிவ", "விலை குறை", "കുറഞ്ഞ വില", "വില കുറ", "स्वस्त", "সস্তা", "কম দাম", "સસ્ત",
                  "ਸਸਤ", "ଶସ୍ତା")


def native_cheaper(text):
    return any(w in (text or "") for w in CHEAPER_NATIVE)


def native_accept(text):
    words = (text or "").replace(",", " ").replace("।", " ").replace(".", " ").split()
    if not words or len(words) > 4 or any(w in NATIVE_NEGATION for w in words):
        return False
    return any(w in phrases or any(w.startswith(p) for p in phrases if len(p) > 3)
               for phrases in ACCEPT_NATIVE.values() for w in words)


def number(word):
    if word is None:
        return None
    word = word.strip()
    if word.isdigit():
        return int(word)
    return NUMBER_WORDS.get(word)


def clean(text):
    """Lower case, rupee sign spaced, thousands separators removed, punctuation reduced to spaces."""
    t = (text or "").lower().replace("’", "'")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = t.replace("₹", " ₹ ").replace("'", " ")
    t = re.sub(r"[!?.;:,()\"“”\-–—/]+", " ", t)
    t = t.replace("non veg", "non-veg").replace("non vegetarian", "non-vegetarian")
    return re.sub(r"\s+", " ", t).strip()


def _amounts(t):
    """[(rupees, start, end)] for money amounts; numbers next to calories or grams are never money."""
    found = []
    for m in re.finditer(rf"{NUM}\s*{THOUSAND}(?:\s*(\d{{3}}|five hundred|पाँच सौ|पांच सौ))?", t):
        base = number(m.group(1))
        if base:
            extra = 500 if m.group(2) and not m.group(2).isdigit() else int(m.group(2) or 0)
            found.append((base * 1000 + extra, m.start(), m.end()))
    for m in re.finditer(r"\b(?:fifteen|twelve|eighteen|eleven|thirteen|fourteen|sixteen|seventeen|nineteen|twenty"
                         r"|ten) hundred\b", t):
        found.append((NUMBER_WORDS[m.group(0).split()[0]] * 100, m.start(), m.end()))
    for m in re.finditer(r"(?:डेढ़|dedh) (?:हज़ार|हजार|hazaar|hazar)", t):
        found.append((1500, m.start(), m.end()))
    for m in re.finditer(r"\d{2,6}", t):
        if any(a <= m.start() < b for _, a, b in found):
            continue
        after = t[m.end():m.end() + 14]
        before = t[max(0, m.start() - 24):m.start()]
        if re.match(rf"\s*(?:{KCAL}|g\b|grams?|gm\b|protein|people|persons|of us|log|ಜನ|लोग|{DRINK})", after):
            continue
        rupee = re.search(rf"{RUPEE}\s*$", before) or re.match(rf"\s*{RUPEE}", after)
        budgety = re.search(r"(?:budget|under|within|below|less than|up ?to|max(?:imum)?|around|about|spend|have|"
                            r"बजट|अंदर|तक|ಬಜೆಟ್|ಒಳಗೆ)\s*(?:of |is |to |rs )?$", before) or re.match(
            r"\s*(?:के अंदर|के भीतर|तक|से कम|ಒಳಗೆ|budget|बजट|ke andar|ke andar|tak|se kam|ke niche|ke bheetar)", after)
        if rupee or (budgety and int(m.group(0)) >= 50):
            found.append((int(m.group(0)), m.start(), m.end()))
    return sorted(found, key=lambda f: f[1])


def _restriction_count(m, t):
    who = m.group(1) if m.lastindex and m.group(1) else None
    if who:
        return number(who) or 1
    return 1


def restrictions_in(t, size=None):
    """(individual, group_wide): individual = [{kind, subject, count}], group-wide = [{kind, subject}]."""
    from .diet_reading import subjects_in
    individual, wide = [], []

    def add(kind, subject, count, span_text):
        if not subject:
            return
        if GROUP_WIDE.search(span_text) or (size and count >= size):
            if {"kind": kind, "subject": subject} not in wide:
                wide.append({"kind": kind, "subject": subject})
            return
        for r in individual:
            if r["kind"] == kind and r["subject"] == subject:
                r["count"] = max(r["count"], count)
                return
        individual.append({"kind": kind, "subject": subject, "count": count})

    for m in re.finditer(rf"(?:{WHO}|we are all|we re all|all of us|everyone|everybody)?\s*(?:of us |person |people |"
                         rf"persons |of them )?(?:is |are |has |have |got )?(?:severely |very |also )?(?:allergic to|"
                         rf"an? (?:\w+ )?allergy to|allergy to|allergies to) (?:the )?([a-z]+(?: (?:and|or) [a-z]+| [a-z]+)?)", t):
        words = m.group(2).split()
        subjects = [D.ALLERGEN_ALIASES.get(" ".join(words[:2]))] if len(words) > 1 and \
            D.ALLERGEN_ALIASES.get(" ".join(words[:2])) else [D.ALLERGEN_ALIASES.get(w) for w in words]
        for s in filter(None, subjects):
            add("allergy", s, _restriction_count(m, t), t[max(0, m.start() - 16):m.end()])
    for m in re.finditer(rf"(?:{WHO})?\s*(?:of us |person |people )?(?:has|have|with) an? ([a-z]+(?: [a-z]+)?) "
                         rf"allerg(?:y|ies)", t):
        s = D.ALLERGEN_ALIASES.get(m.group(2)) or D.ALLERGEN_ALIASES.get(m.group(2).split()[-1])
        add("allergy", s, _restriction_count(m, t), t[max(0, m.start() - 16):m.end()])
    for m in re.finditer(rf"(?:{WHO}|we are all|all of us|everyone)?\s*(?:of us |person |people )?(?:is |are )?"
                         rf"lactose[ -]intolerant", t):
        add("intolerance", "lactose", _restriction_count(m, t), t[max(0, m.start() - 16):m.end()])
    for m in re.finditer(rf"(?:{WHO}|nobody|none of us)?\s*(?:of us |person |people )?(?:doesn t|does not|don t|do not|"
                         rf"can t|cannot|can not|won t) (?:eat|have|take|drink) ([a-z]+)", t):
        subject = EXCLUDE_SUBJECTS.get(m.group(2))
        if subject:
            kind = "exclusion"
            add(kind, subject, _restriction_count(m, t), t[max(0, m.start() - 16):m.end()])
    for m in re.finditer(rf"(?:{WHO}|we are all|all of us|everyone)?\s*(?:of us |person |people )?(?:is |are )(vegan|"
                         rf"jain)s?\b", t):
        add("diet", RESTRICTION_DIET[m.group(2)], _restriction_count(m, t), t[max(0, m.start() - 16):m.end()])
    # Hindi / Kannada: "एक को मूंगफली से एलर्जी है", "ಒಬ್ಬರಿಗೆ ಕಡಲೆಕಾಯಿ ಅಲರ್ಜಿ".
    if re.search(r"एलर्जी|ಅಲರ್ಜಿ|allergy|allergic", t) and not individual and not wide:
        from .understanding import normalize
        subjects = [s for _, s in subjects_in(normalize(t)) if s in D.ALLERGENS]
        near = re.search(rf"(?:^|\s){NUM}\s*(?:को|ko|ಜನರಿಗೆ|of us|person|people)", t) or re.search(
            r"(ಒಬ್ಬರಿಗೆ|ಇಬ್ಬರಿಗೆ)", t)
        count = (number(near.group(1)) or 1) if near else 1
        for s in dict.fromkeys(subjects):
            add("allergy", s, count, t)
    if re.search(r"lactose|लैक्टोज|ಲ್ಯಾಕ್ಟೋಸ್", t) and not any(r["subject"] == "lactose" for r in individual + wide):
        add("intolerance", "lactose", 1, t)
    return individual, wide


def read(text, items=None, active=False, known_size=None):
    """Structured reading of one turn. Returns a dict with ``changes`` (request fields this turn sets) and signals.

    ``active``: a group plan is under discussion, so follow-up words ("make it cheaper", "add the first option",
    "remove the drinks") are read too. Without it, only a group request (a group size with something to plan) is."""
    t = clean(text)
    r = {"changes": {}, "relevant": False, "accept": False, "decline": False, "option": None, "original": False,
         "cheaper": False, "replace": [], "nutrition": False, "price": False, "text": t}
    ch = r["changes"]
    # ---- diners
    adults = re.search(rf"\b{NUM} {ADULTS}", t)
    kids = re.search(rf"\b{NUM} {CHILDREN}", t)
    size = None
    if adults or kids:
        ch["adults"] = number(adults.group(1)) if adults else None
        ch["children"] = number(kids.group(1)) if kids else 0
        size = (ch["adults"] or 0) + (ch["children"] or 0)
    counts = [number(m.group(1)) for m in re.finditer(rf"(?:^|\s){NUM} {PEOPLE}(?=\s|$)", t)]
    counts += [number(m.group(1)) for m in re.finditer(
        rf"(?:\bwe are|\bwe re|\bthere are|\bthere will be|party of|group of|table for|table of|family of) {NUM}\b"
        rf"(?! (?:drinks|items|dishes|plates))", t)]
    counts += [number(m.group(1)) for m in re.finditer(
        rf"\b(?:meal|lunch|dinner|breakfast|food|order|combo|something|enough|feed) for {NUM}\b"
        rf"(?! (?:drinks|rupees|rs|₹))", t)]
    counts += [number(m.group(1)) for m in re.finditer(rf"(?:हम|ನಾವು) {NUM}(?=\s|$)", t)]
    counts = [c for c in counts if c and c > 1]  # "one of us is vegan" describes a diner, not the group.
    if counts and not size:
        size = max(counts)
    if active and not size:
        m = re.search(rf"\b(?:enough for|make it for|make that for|for|now) {NUM}(?: instead| now)?\b(?! (?:{DRINK}|"
                      rf"rupees|rs|₹|{KCAL}))", t) or re.search(rf"\bmake it {NUM}\b(?! (?:{DRINK}|rupees|rs))", t)
        if m:
            size = number(m.group(1))
    if size:
        ch["size"] = max(1, min(size, 99))
    # ---- diet split
    nonveg = re.search(rf"\b{NUM} (?:of us |of them |people |persons |are |is |eat |want |prefer )*{NONVEG}", t)
    t_wo = t[:nonveg.start()] + t[nonveg.end():] if nonveg else t
    veg = re.search(rf"\b{NUM} (?:of us |of them |people |persons |are |is |eat |want |prefer )*{VEG}(?=\s|$)", t_wo)
    if nonveg:
        ch["nonveg"] = number(nonveg.group(1))
    if veg:
        ch["veg"] = number(veg.group(1))
    if not nonveg and not re.search(NONVEG, t) and (
            re.search(rf"\b(?:{VEG}) (?:meal|lunch|dinner|food|combo|order|thali|खाना|ಊಟ)", t)
            or re.search(rf"\b(?:all|entire|whole|complete|completely|fully|purely|pure|only|everyone|everybody|"
                         rf"all of us|सब|सभी|सिर्फ|पूरा|ಎಲ್ಲಾ|ಎಲ್ಲರೂ|ಪೂರ್ತಿ)(?: \S+){{0,4}} {VEG}(?=\s|$)", t)
            or re.search(rf"\b(?:make|keep) (?:it|everything|the (?:entire |whole )?(?:meal|order)) {VEG}(?=\s|$)", t)):
        ch["all_veg"] = True
    elif nonveg or re.search(rf"\b(?:some|include|add|with) {NONVEG}", t):
        ch["all_veg"] = False
    # ---- budget
    amounts = _amounts(t)
    if amounts:
        rupees, a, b = amounts[-1]
        per = re.match(rf"\s*(?:\S+\s*)?{PER_PERSON}", t[b:b + 24]) or re.search(rf"{PER_PERSON}\s*(?:of |is )?"
                                                                                 rf"(?:rs )?$", t[max(0, a - 20):a])
        ch["budget_paise"] = rupees * 100
        ch["budget_kind"] = "per_person" if per else "total"
    # ---- components
    for key, pattern in (("drinks", DRINK), ("starters", STARTER), ("dessert", DESSERT)):
        if re.search(rf"\b{NEGATE} (?:the |any |all |our |all the )?(?:\S+ )?{pattern}", t) or re.search(
                rf"\b{pattern} (?:हटा|हटाओ|नहीं चाहिए|ಬೇಡ)", t) or re.search(rf"\bno {pattern}", t):
            ch[key] = False
        elif re.search(rf"\b{pattern}", t):
            ch[key] = True
    m = re.search(rf"\b{NUM} {DRINK}", t)
    if m and ch.get("drinks") is not False:
        ch["drinks"], ch["drink_count"] = True, number(m.group(1))
    if re.search(rf"\b(?:share|sharing|shared) (?:some |a few |the )?{STARTER}|\b{STARTER} to share\b", t):
        ch["starters"] = True
    if re.search(r"\b(?:only|just) (?:the )?(?:starters|appetizers|snacks)\b", t):
        ch["mains"] = False
    # ---- nutrition goals and limits
    p = re.search(rf"(?:\b{NUM} (?:of us |people |persons |of them )?(?:want|wants|need|needs|would like|like|prefer)?"
                  rf" ?(?:something |dishes |food )?)?(?:high|more|extra|lots of|rich in|good) (?:in )?protein", t)
    if p:
        ch["protein"] = number(p.group(1)) if p.group(1) else "all"
    k = re.search(rf"(?:under|below|less than|within|max(?:imum)?|up ?to|at most) (\d{{2,5}}) ?{KCAL}", t)
    if k:
        span = t[k.end():k.end() + 32] + " " + t[max(0, k.start() - 24):k.start()]
        if re.search(TOTAL_WORDS, span):
            ch["kcal_total"] = int(k.group(1))
        else:
            ch["kcal_person"] = int(k.group(1))
    # ---- restrictions
    individual, wide = restrictions_in(t, ch.get("size") or known_size)
    if individual:
        ch["individual"] = individual
    if wide:
        ch["group_wide"] = wide
    # ---- relevance
    has_request = bool(re.search(MEAL, t)) or any(k in ch for k in (
        "veg", "nonveg", "all_veg", "drinks", "starters", "dessert", "protein", "individual", "group_wide",
        "kcal_person", "kcal_total", "children", "adults"))
    dishes = []
    if items:
        from .multilingual import dishes_in
        dishes = sorted(dishes_in(text, items))
    if not active:
        # A group request needs diners and something to plan; "we are four, give us four chicken biryanis" (dishes
        # named with no planning words) stays an ordinary order.
        ordering_named = dishes and not re.search(SUGGEST, t) and "budget_paise" not in ch
        r["relevant"] = bool(ch.get("size") and has_request and not ordering_named)
        return r
    # ---- follow-ups (a plan is under discussion)
    r["cheaper"] = bool(CHEAPER.search(t))
    if dishes and re.search(r"\b(?:replace|swap|change|instead of|substitute|something else|other than|don t want|"
                            r"do not want|dont want|no|without|remove|drop|skip|not the|बदल|हटा|ಬದಲು|ಬೇಡ)\b", t):
        r["replace"] = dishes
    if re.search(rf"\badd (?:a |an |one |some )?{STARTER}", t):
        ch["starters"] = True
    r["nutrition"] = bool(NUTRITION_Q.search(t)) and not any(k in ch for k in ("protein", "kcal_person", "kcal_total"))
    r["price"] = bool(PRICE_Q.search(t)) and not ch and not r["nutrition"]
    changed = bool(ch) or r["cheaper"] or r["replace"]
    r["decline"] = bool(DECLINE.search(t)) and not changed
    r["accept"] = bool(ACCEPT.search(t)) and not changed and not r["decline"]
    if r["accept"]:
        r["original"] = bool(ORIGINAL.search(t))
        r["option"] = next((i for w, i in OPTION_WORDS.items() if re.search(rf"\b{w}\b", t)), None)
    r["relevant"] = bool(changed or r["accept"] or r["decline"] or r["nutrition"] or r["price"])
    return r


# ---------------------------------------------------------------------------------------------------------------------
# Request state
# ---------------------------------------------------------------------------------------------------------------------
def new_request():
    return {"size": None, "adults": None, "children": 0, "veg": None, "nonveg": None, "all_veg": False,
            "budget_paise": None, "budget_kind": None, "mains": True, "drinks": None, "drink_count": None,
            "starters": None, "dessert": None, "protein": None, "kcal_person": None, "kcal_total": None,
            "individual": [], "group_wide": [], "exclude": [], "cap_paise": None}


def merge(req, changes):
    """Apply this turn's changes; everything not mentioned is kept (budget and restrictions are never forgotten)."""
    req = {**new_request(), **req}
    for key, value in changes.items():
        if key == "individual":
            for new in value:
                same = next((r for r in req["individual"] if r["kind"] == new["kind"] and r["subject"] == new["subject"]),
                            None)
                if same:
                    same["count"] = new["count"]
                else:
                    req["individual"].append(dict(new))
        elif key == "group_wide":
            req["group_wide"] = [*req["group_wide"], *[w for w in value if w not in req["group_wide"]]]
        else:
            req[key] = value
    if "size" in changes and "veg" not in changes and "nonveg" not in changes and req["size"]:
        # "Make it enough for five" after "three veg, two non-veg for four": the split is kept where it still fits.
        if (req["veg"] or 0) + (req["nonveg"] or 0) > req["size"]:
            req["veg"], req["nonveg"] = None, None
    if changes.get("all_veg"):
        req["nonveg"], req["veg"] = None, None
    if changes.get("drinks") is False:
        req["drink_count"] = None
    if "budget_paise" in changes:
        req["cap_paise"] = None  # A new budget replaces an earlier "make it cheaper" ceiling.
    if req["size"] is None and (req["veg"] or req["nonveg"]):
        req["size"] = (req["veg"] or 0) + (req["nonveg"] or 0)
    return req


def budget_total(req):
    if not req.get("budget_paise"):
        return None
    if req.get("budget_kind") == "per_person" and req.get("size"):
        return req["budget_paise"] * req["size"]
    return req["budget_paise"]


# ---------------------------------------------------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------------------------------------------------
def serving_unit(item):
    return str((item.get("nutrition") or {}).get("serving_unit") or "").lower()


def is_side(item, items):
    """A bread or accompaniment: sold by the piece and named as another dish's pairing (Butter Naan)."""
    return serving_unit(item) in ("piece", "pieces") and any(
        f"pairs:{item['id']}" in (other.get("tags") or []) for other in items.values() if other["id"] != item["id"])


def needs_side(item, items):
    """A curry served by the bowl that the restaurant pairs with a bread (Paneer Butter Masala + Butter Naan)."""
    if serving_unit(item) != "bowl":
        return None
    for tag in item.get("tags") or []:
        if tag.startswith("pairs:") and tag[6:] in items and is_side(items[tag[6:]], items):
            return tag[6:]
    return None


ROLE_CATEGORIES = {"main": ("mains", "breakfast"), "starter": ("starters",), "drink": ("beverages",),
                   "dessert": ("desserts",)}
SIDE_PER_BOWL = 2  # Breads per curry bowl (stated as an estimate).


def role_of(item, items):
    for role, categories in ROLE_CATEGORIES.items():
        if item.get("category") in categories:
            if role == "main" and (is_side(item, items) or serving_unit(item) in ("piece", "pieces")):
                return "side"
            return role
    return None


def _status_ok(item, restrictions, allow_notes):
    """(acceptable, notes, why). Allergies need recorded absence (status ok); intolerances and exclusions accept a
    recorded way of preparing the dish (notes) for an individual's own dish; diets must be met."""
    if not restrictions:
        return True, [], None
    verdict = D.assess(item, restrictions)
    status = verdict["status"]
    if status == "ok":
        return True, verdict["notes"], None
    if status in ("note", "verify_soft") and allow_notes and not any(
            r["restriction"]["kind"] == "allergy" for r in verdict["reasons"]):
        return True, verdict["notes"], None
    why = []
    for reason in verdict["reasons"]:
        r = reason["restriction"]
        if r["kind"] == "allergy":
            evidence = ", ".join(reason.get("why") or [])
            why.append(f"{r['subject'].replace('_', ' ')} allergy: " + (
                "allergen information not recorded" if "not recorded" in evidence else f"contains or may contain "
                f"{evidence or r['subject']}"))
        elif reason["status"] == "excluded":
            why.append(f"not {r['subject']}")
        else:
            why.append(f"{r['kind']} {r['subject'].replace('_', ' ')}: {', '.join(reason.get('why') or [])}".strip(": "))
    return False, [], "; ".join(why)


def _restriction(kind, subject):
    return D.restriction(kind, subject, "table")


def plan(req, items, period=None, cart_total=0, prefer_cheaper=False, limit=3):
    """Up to ``limit`` plans (best first) and evidence. Pure; never touches the database.

    A plan: {"lines": [{item, qty, instruction, role, for, price}], "total": paise, "score": n}."""
    size = max(1, min(int(req.get("size") or 1), MAX_DINERS))
    diag = {"diners": size, "candidates": {}, "excluded": [], "slots": [], "rules": [], "evaluated": 0}
    wide = [_restriction(w["kind"], w["subject"]) for w in req.get("group_wide") or []]
    if req.get("all_veg"):
        wide.append(_restriction("diet", "vegetarian"))
    individual = [_restriction(r["kind"], r["subject"]) for r in req.get("individual") or []]
    restricted = min(size, sum(int(r.get("count") or 1) for r in req.get("individual") or []))
    shared_restrictions = wide + [r for r in individual if r["kind"] in ("allergy", "intolerance", "exclusion")]
    veg_n = 0 if req.get("all_veg") else int(req.get("veg") or 0)
    nonveg_n = 0 if req.get("all_veg") else int(req.get("nonveg") or 0)
    if veg_n + nonveg_n > size:
        veg_n, nonveg_n = min(veg_n, size), max(0, size - min(veg_n, size))
    excluded_ids = set(req.get("exclude") or [])
    budget = budget_total(req)
    cap = req.get("cap_paise")
    ceiling = min(x for x in (budget, cap) if x) if (budget or cap) else None
    room = None if ceiling is None else ceiling - cart_total

    # ---------------------------------------------------------------- eligible dishes, with every exclusion explained
    usable = {}
    for item in items.values():
        role = role_of(item, items)
        if role is None:
            continue
        name = item["names"].get("en-IN", item["id"])
        if not item.get("available") or item.get("archived"):
            diag["excluded"].append({"item": item["id"], "name": name, "why": "not available now"})
            continue
        if item["id"] in excluded_ids:
            diag["excluded"].append({"item": item["id"], "name": name, "why": "the customer asked to replace it"})
            continue
        usable[item["id"]] = (item, role)

    def fits_period(item):
        return not period or not item.get("meal_periods") or period in item["meal_periods"]

    def kcal(item):
        return (item.get("nutrition") or {}).get("kcal")

    def protein(item):
        return (item.get("nutrition") or {}).get("protein_g")

    # ---------------------------------------------------------------- slots: who needs a main, under what rules
    slots = []  # {"label", "count", "restrictions", "diet", "protein"}
    protein_n = size if req.get("protein") == "all" else min(size, int(req.get("protein") or 0))
    if req.get("mains", True):
        base = list(wide)
        remaining = size
        if restricted:
            # Who they are among the vegetarians is unknown: their dish is chosen so it suits either (vegetarian when
            # the table has vegetarians), and they take a non-vegetarian place in the count so no vegetarian is ever
            # left with a non-vegetarian dish.
            diet = [_restriction("diet", "vegetarian")] if (veg_n or req.get("all_veg")) and not any(
                w["subject"] == "vegetarian" for w in base) else []
            slots.append({"label": "restricted", "count": restricted, "restrictions": base + individual + diet,
                          "nonveg": False, "notes_allowed": True})
            remaining -= restricted
            unknown_n = max(0, size - veg_n - nonveg_n)
            left = restricted
            for kind in ("nonveg", "unknown", "veg"):
                if kind == "nonveg":
                    taken = min(nonveg_n, left)
                    nonveg_n -= taken
                elif kind == "unknown":
                    taken = min(unknown_n, left)
                    unknown_n -= taken
                else:
                    taken = min(veg_n, left)
                    veg_n -= taken
                left -= taken
            diag["rules"].append("restricted diners' dishes meet every individual restriction"
                                 + (" and are vegetarian, since which diners they are is unknown" if diet else ""))
        veg_n, nonveg_n = min(veg_n, remaining), min(nonveg_n, max(0, remaining - min(veg_n, remaining)))
        other = remaining - veg_n - nonveg_n
        if veg_n:
            slots.append({"label": "vegetarian", "count": veg_n,
                          "restrictions": base + [_restriction("diet", "vegetarian")], "nonveg": False})
        if nonveg_n:
            slots.append({"label": "non-vegetarian", "count": nonveg_n, "restrictions": base, "nonveg": True})
        if other:
            slots.append({"label": "any", "count": other, "restrictions": base, "nonveg": False})
        # Protein goals go to the first slots that can take them (diners are not invented: counts only).
        left = protein_n
        for slot in sorted(slots, key=lambda s: s["label"] == "restricted"):  # Unrestricted diners first.
            slot["protein"] = min(left, slot["count"])
            left -= slot["protein"]
    diag["slots"] = [{"label": s["label"], "count": s["count"], "protein": s.get("protein", 0),
                      "restrictions": [f"{r['kind']}:{r['subject']}" for r in s["restrictions"]]} for s in slots]

    # ---------------------------------------------------------------- per-slot main options
    def unit_options(slot, want_protein):
        options = []
        for item, role in usable.values():
            if role != "main":
                continue
            ok, notes, why = _status_ok(item, slot["restrictions"], slot.get("notes_allowed", False))
            name = item["names"].get("en-IN", item["id"])
            if not ok:
                diag["excluded"].append({"item": item["id"], "name": name, "why": why, "for": slot["label"]})
                continue
            if req.get("kcal_person"):
                value = kcal(item)
                if value is None or value > req["kcal_person"]:
                    diag["excluded"].append({"item": item["id"], "name": name, "for": slot["label"],
                                             "why": "calories not recorded" if value is None else
                                             f"{value} kcal is over the {req['kcal_person']} kcal per-person limit"})
                    continue
            if want_protein:
                value = protein(item)
                if value is None or value < D.HIGH_PROTEIN_MIN:
                    diag["excluded"].append({"item": item["id"], "name": name, "for": f"{slot['label']} (protein)",
                                             "why": "protein not recorded" if value is None else
                                             f"{value} g protein is below {D.HIGH_PROTEIN_MIN} g"})
                    continue
            side = needs_side(item, items)
            side_item = None
            if side:
                side_item = usable.get(side, (None,))[0]
                if side_item is None:
                    diag["excluded"].append({"item": item["id"], "name": name, "for": slot["label"],
                                             "why": f"its pairing {items[side]['names'].get('en-IN', side)} is "
                                                    f"not available"})
                    continue
                side_ok, side_notes, side_why = _status_ok(side_item, slot["restrictions"],
                                                           slot.get("notes_allowed", False))
                if not side_ok:
                    diag["excluded"].append({"item": item["id"], "name": name, "for": slot["label"],
                                             "why": f"its bread: {side_why}"})
                    continue
            score = 10.0
            tags = item.get("tags") or []
            score += 2 if "filling" in tags else 0
            score -= 2 if "light" in tags else 0
            score += 2 if fits_period(item) else -6
            # A full meal: the mains category outside breakfast (or when the time is unknown), breakfast dishes at
            # breakfast. Dishes with recorded serving information rank slightly above those without.
            if item.get("category") == ("breakfast" if period == "breakfast" else "mains"):
                score += 3
            score += 1 if serving_unit(item) else 0
            if slot["nonveg"]:
                score += 4 if item.get("diet") == "non_veg" or not item.get("vegetarian") else 0
            if want_protein:
                score += min(8.0, (protein(item) or 0) / 4)
            price = item["price_paise"] + (side_item["price_paise"] * SIDE_PER_BOWL if side_item else 0)
            options.append({"item": item, "notes": notes, "side": side_item,
                            "side_notes": side_notes if side_item else [], "score": score, "price": price})
        options.sort(key=lambda o: (-o["score"], o["price"], o["item"]["id"]))
        return options[:5]

    def slot_choices(slot):
        """Ways to serve a slot of n diners: one dish for all, or two dishes split as evenly as possible."""
        choices = []
        groups = []
        if slot.get("protein"):
            groups.append((slot["protein"], unit_options(slot, True)))
        if slot["count"] - slot.get("protein", 0) > 0:
            groups.append((slot["count"] - slot.get("protein", 0), unit_options(slot, False)))
        per_group = []
        for count, options in groups:
            ways = [[(o, count)] for o in options]
            if count >= 2:
                a = math.ceil(count / 2)
                ways += [[(x, a), (y, count - a)] for x, y in combinations(options[:4], 2)]
            if count > MAX_LINE:
                ways = [w for w in ways if all(q <= MAX_LINE for _, q in w)]
            per_group.append(ways)
        for combo in product(*per_group):
            choices.append([part for way in combo for part in way])
        return choices

    slot_ways = []
    for slot in slots:
        ways = slot_choices(slot)
        diag["candidates"][slot["label"]] = sorted({o["item"]["id"] for way in ways for o, _ in way})
        if not ways:
            diag["infeasible"] = f"no available main dish suits the {slot['label']} diners"
            return [], diag
        slot_ways.append([("slot", slot, w) for w in ways])

    # ---------------------------------------------------------------- shared components
    any_veg = bool(veg_n or req.get("all_veg") or (restricted and (req.get("veg") or req.get("all_veg"))))

    def shared(role, label):
        options = []
        for item, item_role in usable.values():
            if item_role != role:
                continue
            ok, notes, why = _status_ok(item, shared_restrictions, False)
            if not ok:
                diag["excluded"].append({"item": item["id"], "name": item["names"].get("en-IN", item["id"]),
                                         "for": f"{label} (shared)", "why": why})
                continue
            score = 3 + (1 if fits_period(item) else -3)
            options.append({"item": item, "score": score, "price": item["price_paise"], "notes": notes})
        options.sort(key=lambda o: (-o["score"], o["price"], o["item"]["id"]))
        diag["candidates"][label] = [o["item"]["id"] for o in options]
        return options

    extras = []  # list of alternatives per component: [[(item, qty, role), ...], ...]
    if req.get("starters"):
        plates = max(1, math.ceil(size / 3))
        diag["rules"].append(f"starters: one plate per three diners, shared ({plates})")
        options = shared("starter", "starters")
        veg_only = [o for o in options if o["item"].get("vegetarian")]
        ways = []
        for o in (veg_only if any_veg else options)[:4]:
            ways.append([(o, plates, "starter")])
        if any_veg and plates >= 2 and (nonveg_n or not req.get("veg")) and not req.get("all_veg"):
            nonveg_opts = [o for o in options if not o["item"].get("vegetarian")][:2]
            for v in veg_only[:2]:
                for n in nonveg_opts:
                    ways.append([(v, plates - plates // 2, "starter"), (n, plates // 2, "starter")])
        if not ways:
            diag["infeasible"] = "no available starter suits everyone at the table"
            return [], diag
        extras.append([("extra", None, w) for w in ways])
    if req.get("drinks"):
        count = int(req.get("drink_count") or size)
        diag["rules"].append(f"drinks: {count}" + (" as asked" if req.get("drink_count") else ", one per diner"))
        options = shared("drink", "drinks")[:3]
        if not options:
            diag["infeasible"] = "no available drink suits everyone at the table"
            return [], diag
        extras.append([("extra", None, [(o, min(count, MAX_LINE), "drink")]) for o in options])
    if req.get("dessert"):
        diag["rules"].append(f"desserts: one per diner ({size})")
        options = shared("dessert", "desserts")[:3]
        if not options:
            diag["infeasible"] = "no available dessert suits everyone at the table"
            return [], diag
        extras.append([("extra", None, [(o, min(size, MAX_LINE), "dessert")]) for o in options])
    if not slots and not extras:
        diag["infeasible"] = "nothing to plan"
        return [], diag
    if req.get("mains", True):
        diag["rules"].insert(0, "mains: one per diner; a curry bowl comes with "
                                f"{SIDE_PER_BOWL} breads (estimates, not restaurant serving data)")

    # ---------------------------------------------------------------- bounded search
    results = []
    cheapest = None
    spaces = [*slot_ways, *extras]
    total_space = math.prod(len(s) for s in spaces)
    if total_space > SEARCH_LIMIT:
        # Keep the best few alternatives per component until the space is within bounds (deterministic).
        keep = max(2, int(SEARCH_LIMIT ** (1 / max(1, len(spaces)))))
        spaces = [s[:keep] for s in spaces]
    diag["search_space"] = math.prod(len(s) for s in spaces)
    for combo in product(*spaces):
        diag["evaluated"] += 1
        lines, score, dishes = {}, 0.0, set()
        for kind, slot, way in combo:
            if kind == "slot":
                for option, qty in way:
                    item = option["item"]
                    instruction = "|".join(option["notes"])
                    key = (item["id"], instruction)
                    lines.setdefault(key, {"item": item["id"], "qty": 0, "instruction": instruction, "role": "main",
                                           "for": slot["label"], "price": item["price_paise"],
                                           "checks": slot["restrictions"],
                                           "notes_allowed": slot.get("notes_allowed", False)})
                    lines[key]["qty"] += qty
                    if lines[key]["for"] != slot["label"]:
                        lines[key]["for"] = "shared slots"
                    if option["side"] is not None:
                        side = option["side"]
                        side_instruction = "|".join(option["side_notes"])
                        skey = (side["id"], side_instruction)
                        lines.setdefault(skey, {"item": side["id"], "qty": 0, "instruction": side_instruction,
                                                "role": "side", "for": slot["label"], "price": side["price_paise"],
                                                "checks": slot["restrictions"],
                                                "notes_allowed": slot.get("notes_allowed", False)})
                        lines[skey]["qty"] += qty * SIDE_PER_BOWL
                    score += option["score"] * qty
                    dishes.add(item["id"])
            else:
                for option, qty, role in way:
                    item = option["item"]
                    instruction = "|".join(option.get("notes") or [])
                    key = (item["id"], instruction)
                    lines.setdefault(key, {"item": item["id"], "qty": 0, "instruction": instruction, "role": role,
                                           "for": "everyone", "price": item["price_paise"],
                                           "checks": shared_restrictions, "notes_allowed": False})
                    lines[key]["qty"] += qty
                    score += option["score"]
                    dishes.add(item["id"])
        if any(line["qty"] > MAX_LINE for line in lines.values()):
            continue
        total = sum(line["qty"] * line["price"] for line in lines.values())
        if req.get("kcal_total"):
            values = [(items[l["item"]].get("nutrition") or {}).get("kcal") for l in lines.values()]
            if any(v is None for v in values) or sum(v * l["qty"] for v, l in zip(values, lines.values())) > \
                    req["kcal_total"]:
                continue
        score += 1.5 * len(dishes)  # Variety: a table shares more than one dish.
        if cheapest is None or total < cheapest:
            cheapest = total
        if room is not None and total > room:
            continue
        ordered = sorted(lines.values(), key=lambda l: (("main", "side", "starter", "drink", "dessert").index(l["role"]),
                                                        l["item"], l["instruction"]))
        results.append({"lines": ordered, "total": total, "score": round(score, 2),
                        "signature": tuple(sorted(dishes))})
    diag["cheapest_paise"] = cheapest
    diag["room_paise"] = room
    if prefer_cheaper:
        results.sort(key=lambda p: (p["total"], -p["score"]))
    else:
        results.sort(key=lambda p: (-p["score"], p["total"]))
    chosen, seen = [], set()
    for p in results:
        if p["signature"] in seen:
            continue
        seen.add(p["signature"])
        p.pop("signature")
        chosen.append(p)
        if len(chosen) >= limit:
            break
    for p in chosen:
        p["notes"] = [{"item": l["item"], "instruction": l["instruction"]} for l in p["lines"] if l["instruction"]]
    seen_ex, unique = set(), []
    for e in diag["excluded"]:
        key = (e["item"], e.get("for"), e["why"])
        if key not in seen_ex:
            seen_ex.add(key)
            unique.append(e)
    diag["excluded"] = unique[:40]
    if not chosen and cheapest is not None:
        diag["infeasible"] = "over_budget"
    return chosen, diag


def nutrition(plan_, items):
    """Totals for a plan, honestly incomplete: {kcal, protein_g, missing: [ids], demo: bool, per_serving: {...}}."""
    out = {"kcal": 0, "protein_g": 0.0, "missing": [], "demo": False, "per_serving": {}}
    for line in plan_["lines"]:
        item = items.get(line["item"])
        n = (item or {}).get("nutrition") or {}
        if n.get("kcal") is None or n.get("protein_g") is None:
            out["missing"].append(line["item"])
            continue
        out["kcal"] += n["kcal"] * line["qty"]
        out["protein_g"] += n["protein_g"] * line["qty"]
        out["per_serving"][line["item"]] = {"kcal": n["kcal"], "protein_g": n["protein_g"]}
        if n.get("quality") in ("demo_estimate", "restaurant_estimate"):
            out["demo"] = True
    out["protein_g"] = round(out["protein_g"], 1)
    return out


def revalidate(plan_, items, ceiling=None, cart_total=0):
    """Problems with executing ``plan_`` now: [{item, why}] (empty = still valid), and the lines with current notes.

    Re-checks what the plan was built on: availability, the price it quoted, the budget against the cart as it is
    now, and every restriction the line was chosen under (with the restaurant's current dish facts)."""
    problems, lines = [], []
    for line in plan_["lines"]:
        item = items.get(line["item"])
        if item is None or not item.get("available") or item.get("archived"):
            problems.append({"item": line["item"], "why": "unavailable"})
            continue
        if item["price_paise"] != line["price"]:
            problems.append({"item": line["item"], "why": "price_changed", "was": line["price"],
                             "now": item["price_paise"]})
            continue
        ok, notes, why = _status_ok(item, line.get("checks") or [], line.get("notes_allowed", False))
        if not ok:
            problems.append({"item": line["item"], "why": "restriction", "detail": why})
            continue
        lines.append({**line, "instruction": "|".join(notes)})
    total = sum(l["qty"] * l["price"] for l in plan_["lines"])
    if not problems and ceiling is not None and cart_total + total > ceiling:
        problems.append({"item": None, "why": "over_budget", "total": cart_total + total, "ceiling": ceiling})
    return problems, lines
