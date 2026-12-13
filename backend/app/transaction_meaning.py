"""Whole-instruction meaning checks (docs/TRANSACTION_RELIABILITY.md).

A hosted reading whose every dish and number appears in the customer's words is not necessarily a reading of what the
customer asked for: "add two coffees and one idli, actually just one coffee" contains "two", "coffee", "one" and "idli",
and the uncorrected reading was committed live (2026-12-12). This module reads the signals that change the meaning of
a whole instruction -- self-correction, negation, keep, exception, undo, operation direction -- from the customer's
OWN words, in every registry language, so that:

* a model reading is committed only when it agrees with the deterministic reading, or when nothing in the words could
  change its meaning (conversation.use_insight);
* a cloud-language rendering that lost one of these signals is never acted on (intelligence.verify_gloss);
* no read-back question reverses what the customer asked for (``guard_offer``): a removal or reduction never becomes
  "shall I add ...?";
* a reworded or translated acknowledgement binds every quantity to the same dish as the verified reply
  (``quantity_pairs``).

Nothing here changes the cart. Native-language entries were written by the developer and need native review, like
the rest of the lexicon (language.py, multilingual.py).
"""
import re

from . import multilingual as lex

# Self-correction cues inside a turn, beyond the planner's English/Hindi/Kannada vocabulary (dialogue.SPLIT_CUES).
CORRECTION = ("actually|no wait|wait|i mean|i meant|oops|whoops|my bad|sorry|on second thought|scratch that|or rather|rather|make that"
              "|बल्कि|मेरा मतलब|मतलब|नहीं नहीं|अरे नहीं|ಅಲ್ಲಲ್ಲ|ಇಲ್ಲ ಇಲ್ಲ|ಅಂದರೆ|ಕ್ಷಮಿಸಿ|അല്ല|അല്ലാ|ക്ഷമിക്കണം|സോറി"
              "|இல்ல இல்ல|அதாவது|சாரி|மன்னிக்கவும்|కాదు|కాదు కాదు|అంటే|సారీ|క్షమించండి|ના ના|મતલબ|સોરી|नाही नाही|म्हणजे"
              "|সরি|মানে|না না|ਨਹੀਂ ਨਹੀਂ|ਮਤਲਬ|ਸੌਰੀ|ନା ନା|ମାନେ|ସରି")
# A pause-separated bare "no" ("three idli, இல்ல, two idli") corrects what came before it.
BARE_NO = frozenset("no nope नहीं ना ಇಲ್ಲ ಬೇಡ അല്ല ഇല്ല വേണ്ട இல்ல இல்லை வேண்டாம் కాదు లేదు వద్దు ના નહીં नाही नको না ਨਹੀਂ ਨਾ ନା "
                    "ନାହିଁ".split())
RETAIN = ("keep it|keep that|keep them|keep the|keep my|leave it|let it be|as it is|as it was|alone|don t touch"
          "|don't touch|dont touch|do not touch|is fine|are fine|that s fine|rehne do|रहने दो|रख दो"
          "|रखो|ಇರಲಿ|ಇಟ್ಟುಕೊಳ್ಳಿ|ഇരിക്കട്ടെ|നിലനിർത്ത|വെച്ചോ|இருக்கட்டும்|வச்சுக்கோ|வைத்துக்கொள்|ఉంచండి|ఉంచు"
          "|ఉండనివ్వండి|રહેવા દો|રાખો|राहू द्या|ठेवा|থাক|রাখুন|ਰਹਿਣ ਦਿਓ|ਰੱਖੋ|ରହିବାକୁ ଦିଅ|ରଖ")
EXCLUSION = ("except|other than|apart from|besides|everything but|all but|but not|सिवाय|के अलावा|को छोड़कर|छोड़कर"
             "|ಬಿಟ್ಟು|ಹೊರತು|ഒഴികെ|ഒഴിച്ച്|தவிர|తప్ప|మినహా|સિવાય|सोडून|वगळता|ছাড়া|ਤੋਂ ਇਲਾਵਾ|ਛੱਡ ਕੇ|ଛଡ଼ା|ବ୍ୟତୀତ")
UNDO = ("forget that|forget it|forget the last|undo|never mind|nevermind|scratch that|take that back|cancel that"
        "|cancel the last|go back|भूल जाओ|वापस लो|ಮರೆತುಬಿಡಿ|ಹಿಂದಕ್ಕೆ|മറന്നേക്ക്|மறந்துடுங்க|మర్చిపోండి")
# Taking servings off without removing the dish, by language (reduction verbs inflect: prefix matches).
REDUCTION = ("reduce|decrease|lessen|cut down|less|fewer|down to|कम|घटा|ಕಡಿಮೆ|കുറയ്ക്ക|കുറക്ക|കുറച്ച|കുറ"
             "|குறை|குறைச்ச|తగ్గించ|తగ్గి|ઓછ|ઘટાડ|कमी|কম|ਘੱਟ|ਘਟਾ|କମ")
ADDITION = ("add|more|another|extra|plus|also|one more|और|जोड़|जोड|डाल|बढ़ा|ಸೇರಿಸ|ಇನ್ನೊಂದು|ಹಾಕಿ|കൂടി|ചേർക്ക|ഇനിയും"
            "|இன்னொரு|இன்னும்|சேர்|ఇంకొక|ఇంకా|జోడించ|కలప|વધુ|ઉમેર|आणखी|अजून|घाला|আরও|যোগ|ਹੋਰ|ਜੋੜ|ଆଉ|ଯୋଗ")
# "Don't ..." fused onto the verb (Tamil, Telugu, Kannada, Malayalam), as for cancelling (multilingual.CANCEL_NEGATED).
FUSED_NEGATION = re.compile(r"(?:ாதீர்கள்|ாதீங்க|ாதே|ாதிங்க|వద్దు|కండి వద్దు|ొద్దు|ಬೇಡ|ಬೇಡಿ|ಬೇಡ\S*|േണ്ട|ണ്ട"
                            # Telugu negative imperative: a bare consonant (inherent "a") + కండి -- "తీసేయకండి" (don't
                            # remove), "వేయకండి"; the positive is "-ండి" ("తీసేయండి"). Native review pending.
                            r"|[\u0C15-\u0C39]కండి)(?= |$)")
# English negation of the operation itself, not of an ingredient ("no sugar") and not "no, ..." (a correction).
NEGATED_OP = re.compile(r"\b(?:don ?t|do not|never|not)\s+(?:\w+\s+){0,2}?(?:add|remove|take|put|bring|place|order|"
                        r"reduce|change|cancel|send|drop|delete|want)\b|\bnot (?:fewer|less|more)\b")
INTERROGATIVE = re.compile(r"^(?:what|what s|whats|which|how|why|when|where|is|are|does|do you|is there|are there|"
                           r"tell me (?:about|what)|क्या|कौन|कितना|कितने|ಏನು|ಯಾವ|ಎಷ್ಟು)\b")

# "Y instead of X", "replace X with Y", "X ki jagah Y": a reading that only adds Y (or only removes X) loses half of it.
REPLACEMENT = ("instead of|in place of|replace|replaced|swap|switch|की जगह|के बदले|बदले में|ki jagah|ke badle|ಬದಲು|ಬದಲಾಗಿ"
               "|പകരം|பதிலா|பதிலாக|பதில்|బదులు|బదులుగా|ને બદલે|ऐवजी|বদলে|ਦੀ ਥਾਂ|ବଦଳରେ")
COMPLEX = frozenset({"correction", "retain", "exclusion", "undo", "negation", "question", "replacement"})


def _cue(table):
    words = sorted({w for w in table.split("|") if w}, key=len, reverse=True)
    return words


_TABLES = {name: _cue(table) for name, table in (("correction", CORRECTION), ("retain", RETAIN), ("replacement", REPLACEMENT),
                                                  ("exclusion", EXCLUSION), ("undo", UNDO),
                                                  ("reduction", REDUCTION), ("addition", ADDITION))}


def said(text, table):
    """Does ``text`` contain a cue of ``table``? Latin cues match whole words; native cues as word prefixes (they
    inflect)."""
    padded = f" {lex.fold(text or '')} "
    for word in _TABLES[table]:
        if word.isascii():
            if f" {word} " in padded:
                return True
        elif f" {word}" in padded:
            return True
    return False


def _clauses(text):
    return [c.strip() for c in re.split(r"[,;.!?।:]|\s[-–—]\s|…", text or "") if c.strip()]


def signals(text, original=None):
    """The meaning-changing signals in the customer's words (``text``) and, for a cloud language, in their own
    words (``original``) when ``text`` is a rendering. Returns a frozenset of names; COMPLEX ones mean a reading
    that ignores them may change the wrong thing."""
    found = set()
    for words in filter(None, (text, original)):
        folded = lex.fold(words)
        clauses = _clauses(words)
        if said(words, "correction") or (len(clauses) > 1 and any(lex.fold(c) in BARE_NO for c in clauses[1:])):
            found.add("correction")
        if len(clauses) > 1 and any(lex.fold(c).split()[:1] and lex.fold(c).split()[0] in BARE_NO
                                    and len(lex.fold(c).split()) > 1 for c in clauses[1:]):
            found.add("correction")  # "..., no, three idli" / "..., नहीं, दो"
        if said(words, "retain"):
            found.add("retain")
        if said(words, "replacement"):
            found.add("replacement")
        if said(words, "exclusion"):
            found.add("exclusion")
        if said(words, "undo"):
            found.add("undo")
        if lex.has_negation(words) or FUSED_NEGATION.search(folded) or NEGATED_OP.search(folded.replace("'", " ")):
            found.add("negation")
        if said(words, "reduction"):
            found.add("reduction")
        if said(words, "addition"):
            found.add("addition")
        if lex.removal_words(words):
            found.add("removal")
        if words.strip().endswith(("?", "？")) or INTERROGATIVE.search(folded.replace("'", " ")):
            found.add("question")
    return frozenset(found)


# How a dish is made, not how many: "less sugar", "minus the sweet stuff", "कम तीखा", "ಖಾರ ಕಡಿಮೆ", "more spicy". Removed
# before the direction of a clause is read, so a preparation never reads as a reduction or an addition.
TASTE = (r"sugar|sweet\w*|spic\w*|spice|salt\w*|oil\w*|oily|ice|hot|chill?i\w*|onions?|garlic|sweetness|heat"
         r"|चीनी|शक्कर|मीठा|मीठी|तीखा|तीखी|मिर्च|नमक|तेल|ಸಕ್ಕರೆ|ಖಾರ|ಸಿಹಿ|ಉಪ್ಪು|ಎಣ್ಣೆ|പഞ്ചസാര|എരിവ്|മധുരം|உப்பு|சர்க்கரை"
         r"|காரம்|இனிப்பு|చక్కెర|కారం|తీపి|ఉప్పు")
PREPARATION = re.compile(rf"(?:\b(?:less|more|minus|without|extra|no|low|reduce|reduced|कम|ज़्यादा|ज्यादा|बिना|ಕಡಿಮೆ|ಜಾಸ್ತಿ)"
                         rf"\s+(?:the\s+|in\s+the\s+)?(?:{TASTE}))|(?:(?:{TASTE})\s+(?:less|kam|कम|ಕಡಿಮೆ|കുറച്ച്|കുറവ്|"
                         rf"குறைவா|குறைவாக|తక్కువ|తక్కువగా)\S*)", re.I)


HOLD = 2  # The words name a change and negate it, or ask for the dish to stay: any change goes against them.
LEAVE_OUT = re.compile(r"\bleave\b(?:\s+\S+){0,4}\s+(?:out|off)\b", re.I)  # "Leave the onions out": a removal.


def direction(clause, key, items):
    """-1 when the clause naming ``key`` takes servings off (remove / reduce), +1 when it adds, 0 when it says
    neither or both. Preparation phrases ("less sugar") are not counts."""
    from .dialogue import SPLIT_REMOVAL
    from .understanding import normalize
    clause = PREPARATION.sub(" ", clause or "")
    down = (bool(lex.removal_words(clause)) or said(clause, "reduction")
            or bool(SPLIT_REMOVAL.search(normalize(clause))))  # "Knock one rava dosa off", "take the vada out".
    up = said(clause, "addition")
    if not down and not up and said(clause, "retain") and not LEAVE_OUT.search(clause):
        return HOLD  # "Leave the gobi manchurian alone", "लाइम सोडा रहने दो", "the dal tadka is fine as it is".
    if (down or up) and "negation" in signals(clause):
        # "Don't remove the coffee", "కాఫీ తీసేయకండి", "don't add another": a change verb that is itself negated
        # keeps the dish as it is. A bare refusal word ("കോഫി വേണ്ട", "ಕಾಫಿ ಬೇಡ", "no coffee") is not such a verb:
        # with the dish ordered it asks for it to go.
        verbs = " ".join(w for w in clause.split() if w.lower().strip(",.!?") not in BARE_NO)
        if (lex.removal_words(verbs) or said(verbs, "reduction") or said(verbs, "addition")
                or SPLIT_REMOVAL.search(normalize(verbs))):
            return HOLD
    return -1 if down and not up else 1 if up and not down else 0


def said_direction(text, key, items):
    """The direction the customer's words give for ``key``: from the clause(s) naming it, or the whole turn when it
    names only that dish. None when the words are silent or contradictory."""
    from .intelligence import mentions
    if not text:
        return None
    clauses = [c for c in re.split(r"[,;.!?।]|\b(?:and|then|but|also)\b|\s(?:और|फिर|ಮತ್ತು|മറ്റും)\s", text) if c.strip()]
    naming = [c for c in clauses if mentions(c, key, items)]
    if not naming:
        named = lex.dishes_in(text, items)
        naming = [text] if named <= {key} else []
    found = {direction(c, key, items) for c in naming} - {0}
    return found.pop() if len(found) == 1 else None


def op_direction(op, have):
    """+1 / -1 / 0 for a planner op against the current count ``have`` of its dish."""
    if op.get("replace"):
        return -1
    if op["op"] == "add":
        return 1
    if op["op"] == "remove":
        return -1
    if op["op"] == "set" and op.get("qty") is not None:
        return (op["qty"] > have) - (op["qty"] < have)
    return 0


def conflicts(ops, lines, items, *texts):
    """Dishes whose proposed change goes the other way from the customer's own words ("one coffee less" read as an
    addition). A replacement's added dish is exempt (its words say what goes)."""
    have = {}
    for line in lines:
        have[line["item_id"]] = have.get(line["item_id"], 0) + line["quantity"]
    out = []
    for op in ops:
        if op.get("replacing") or op.get("replace"):
            continue
        moving = op_direction(op, have.get(op["item"], 0))
        if not moving:
            continue
        for text in texts:
            said_dir = said_direction(text, op["item"], items)
            if said_dir and said_dir != moving:
                out.append(op["item"])
                break
    return out


def guard_offer(ops, lines, items, *texts):
    """A read-back question keeps the direction of the request: an op that would ADD a dish the customer asked to
    take off or reduce is dropped, and so is any removal or reduction of a dish that is not in the cart. Returns
    (ops still worth offering, dishes asked to be taken off that are not in the cart)."""
    held = {line["item_id"] for line in lines}
    against = set(conflicts(ops, lines, items, *texts))
    kept, absent = [], []
    for op in ops:
        key = op["item"]
        if key in against:
            if key not in held:
                absent.append(key)
            continue
        if op["op"] in {"remove", "set", "modify"} and key not in held and not op.get("replacing"):
            absent.append(key)  # Nothing to take off or change: never offered as anything else.
            continue
        kept.append(op)
    # A count the customer bound to the dish ("రెండు రవ్వ దోస", two rava dosa) is the count read back, never the
    # reading's 1 (live 2026-12-13: "Shall I add 1 × Rava Dosa?", which "yes" would have committed).
    said = {}
    for text in texts:
        for key, n in quantity_pairs(text, items):
            said.setdefault(key, set()).add(n)
    adds = [op["item"] for op in kept if op["op"] == "add"]
    kept = [{**op, "qty": next(iter(said[op["item"]]))}
            if op["op"] == "add" and (op.get("qty") or 1) == 1 and adds.count(op["item"]) == 1
            and len(said.get(op["item"], ())) == 1 and 1 < next(iter(said[op["item"]])) <= 20 else op
            for op in kept]
    return kept, list(dict.fromkeys(absent))


def removal_supported(text, key, items):
    """Do the customer's words themselves take servings of ``key`` off? From the clause naming it, or -- when that
    clause is only a list item ("remove the idli and the vada") -- from the whole turn."""
    if not text:
        return False
    own = said_direction(text, key, items)
    return own == -1 or (own is None and direction(text, key, items) == -1)


def held(ops, lines, items, *texts):
    """Dishes in the cart that the customer's words negate a change to ("don't remove the coffee")."""
    have = {line["item_id"] for line in lines}
    return [op["item"] for op in ops if op["item"] in have
            and any(said_direction(t, op["item"], items) == HOLD for t in texts if t)]


def reversed_offer(ops, lines, items, *texts):
    """A reading that goes against the words ("একটা ইডলি কম করুন" -- reduce one idli -- read as "one more idli") is
    not discarded into a vague question when the words themselves are clear: the read-back offers the change in the
    words' direction, for a dish in the cart and a count the customer actually said. Nothing changes until "yes"."""
    have = {}
    for line in lines:
        have[line["item_id"]] = have.get(line["item_id"], 0) + line["quantity"]
    said_counts = {n for text in texts if text for n in lex.numbers_in(text, hindi=True, ones=True, inflected=True)}
    offers = []
    for key in conflicts(ops, lines, items, *texts):
        op = next(o for o in ops if o["item"] == key)
        words = next((d for d in (said_direction(t, key, items) for t in texts if t) if d), None)
        qty = op.get("qty")
        if words == -1 and key in have and qty and qty in said_counts and qty <= have[key]:
            offers.append({"op": "remove", "item": key, "qty": qty, "instruction": None})
        elif words == 1 and qty and qty in said_counts:
            offers.append({"op": "add", "item": key, "qty": qty, "instruction": ""})
        else:
            return []  # Not clear enough to turn around: ask.
    return offers


# --------------------------------------------------------------------------- quantity-to-dish binding in replies

_NUMBER_SKIP = frozenset({"×", "x", "more", "extra", "of", "plate", "plates", "bowl", "bowls", "glass", "glasses",
                          "cup", "cups", "piece", "pieces", "a", "an", "the"})


def _number(token):
    token = token.strip("'")
    if token.isdecimal():
        return int(token)
    m = re.match(r"(\d+)\D+$", token)
    if m and not token[len(m.group(1)):].isascii():
        return int(m.group(1))
    values = lex.numbers_in(token, hindi=True, ones=True, inflected=True)
    return values[0] if len(values) == 1 else None


_AMOUNT_UNITS = {"kcal", "cal", "calories", "g", "mg", "gram", "grams", "ml"}
# The same units in the cloud-assisted languages' words ("380 കലോറി", "32 கிராம்"), matched as prefixes (case endings).
_NATIVE_AMOUNT_UNITS = tuple(w for kind in ("kcal", "gram") for words in lex.DIET_MARKERS[kind].values() for w in words)


def _amount_unit(token):
    token = token.strip(".,;:")
    return token in _AMOUNT_UNITS or (not token.isascii() and token.startswith(_NATIVE_AMOUNT_UNITS))


# A serving size stated in a nutrition answer: "Chicken Tikka: 32 g protein per 6 pieces".
_SERVING = re.compile(r"\bper (\d+) (?:pieces?|plates?|bowls?|servings?|ml|cups?|glass(?:es)?)\b", re.I)


def quantity_pairs(text, items, language=None):
    """(dish, count) for every count said next to a dish in ``text``: "2 × Masala Dosa", "two masala dosas",
    "മസാല ദോശ രണ്ടെണ്ണം", "दो मसाला डोसा". A count is read from just before the dish name (skipping "×", "more",
    serving words) or, when nothing precedes it, just after it (verb-final languages put the count last)."""
    tokens = lex.fold(text or "").replace("×", " × ").split()
    spans = []
    for key, item in items.items():
        names = list(item.get("aliases", [])) + list(item["names"].values())
        if language:
            names.append(lex.localized_name(item, language))
        for name in names:
            words = [lex.without_virama(w) for w in lex.fold(re.sub(r"\s*\([^)]*\)", "", name)).split()]
            if not words:
                continue
            for start in range(len(tokens) - len(words) + 1):
                window = [lex.without_virama(t) for t in tokens[start:start + len(words)]]
                if all((t in {w, w + "s", w + "es"}) if w.isascii() else
                       (t == w or (len(w) > 3 and t.startswith(w[:len(w) - 1]))) for t, w in zip(window, words)):
                    spans.append((start, start + len(words), key))
    # Longest match wins where names overlap ("paneer butter masala" over "paneer").
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    chosen, end = [], -1
    for start, stop, key in spans:
        if start >= end:
            chosen.append((start, stop, key))
            end = stop
    pairs = []
    for index, (start, stop, key) in enumerate(chosen):
        count, look = None, start - 1
        while look >= 0 and start - look <= 3 and tokens[look] in _NUMBER_SKIP:
            look -= 1
        if look >= 0 and start - look <= 3 and (index == 0 or look >= chosen[index - 1][1]):
            count = _number(tokens[look])
        if (count is None and stop < len(tokens) and (index + 1 == len(chosen) or chosen[index + 1][0] > stop)
                and not (stop + 1 < len(tokens) and _amount_unit(tokens[stop + 1]))):
            # "Masala Dosa: 380 kcal" is an amount of the dish, not a count of it (dietary answers, 2026-12-13).
            count = _number(tokens[stop])
        if count is not None:
            pairs.append((key, count))
    return pairs


def binding_problem(english, rendered, items, language, back=None):
    """A rendering may say a count next to a dish only if the verified reply says that count for that dish: "added
    two masala dosas" from "added 1 × Masala Dosa ... 2 × Chicken Biryani" is refused (live, 2026-12-12)."""
    allowed = {}
    for key, n in quantity_pairs(english, items, "en-IN"):
        allowed.setdefault(key, set()).add(n)
    servings = {int(n) for n in _SERVING.findall(english)}
    if servings and "×" not in english:
        # A nutrition answer reports no order quantity: its serving size ("per 6 pieces") may sit next to the dish in
        # a translation ("6 துண்டு சிக்கன் டிக்கா") without being a count (live, 2026-12-13: refused, so English).
        # An order reply ("1 × Idli (2 pieces)") never gets this allowance.
        for key in lex.dishes_in(english, items):
            allowed.setdefault(key, set()).update(servings)
    for text, lang in ((rendered, language), (back, "en-IN")):
        if not text:
            continue
        for key, n in quantity_pairs(text, items, lang):
            if n not in allowed.get(key, set()) and not (n == 1 and not allowed.get(key)):
                return f"quantity_binding:{key}={n}"
    return None


# ---------------------------------------------------------------- whole-turn "leave it as it is"
# A turn that ONLY asks for things to stay as they are: "leave it as it is", "keep it", "never mind", "don't change
# anything", "रहने दो", "ಹಾಗೇ ಇರಲಿ", "അങ്ങനെ തന്നെ ഇരിക്കട്ടെ", "அப்படியே இருக்கட்டும்", "అలాగే ఉంచండి". Closed
# vocabulary on purpose: every word must be one of these phrases, a filler word, or a dish already in the cart. A
# number, a verb or any other word leaves the turn to the usual readers (dialogue, the model, the local pipeline).
# Bare "okay" words that are also consent ("అలాగే", "ठीक है") are fillers here, never the cue. Native review pending.
STATUS_QUO = {
    "en": ("leave it as it is|leave them as they are|leave everything as it is|leave it as is|leave as it is"
           "|leave it like that|leave it be|leave it alone|leave them alone|leave alone|leave it|leave them|let it be"
           "|keep it as it is|keep it like that|keep everything|keep it|keep them|keep that|keep|as it is|as is"
           "|as it was|it's fine|its fine|it is fine|that's fine|thats fine|is fine|are fine|never mind|nevermind"
           "|don't change anything|dont change anything|do not change anything|don't change it|dont change it"
           "|do not change it|don't change|dont change|do not change|no changes|no change|nothing to change"
           "|no need to change|don't touch|dont touch|do not touch"),
    "hi": ("जैसा है वैसा ही|जैसा है वैसा|वैसा ही|वैसे ही|ऐसे ही|रहने दो|रहने दीजिए|रहने दीजिये|रहने दें|रहने दे"
           "|कुछ भी मत बदलो|कुछ मत बदलो|कुछ मत बदलिए|कुछ नहीं बदलना|मत बदलो|मत बदलिए|कोई बदलाव नहीं|कोई बात नहीं"
           "|जाने दो|रख लो|रखो|rehne do|rahne do|rehne dijiye|kuch mat badlo|koi baat nahi|jaane do"),
    "kn": ("ಹಾಗೆಯೇ ಇರಲಿ|ಹಾಗೇ ಇರಲಿ|ಹಾಗೆ ಇರಲಿ|ಹಾಗೆಯೇ ಇಡಿ|ಹಾಗೇ ಇಡಿ|ಇರಲಿ|ಏನೂ ಬದಲಾಯಿಸಬೇಡಿ|ಏನೂ ಬದಲಿಸಬೇಡಿ"
           "|ಬದಲಾಯಿಸಬೇಡಿ|ಬದಲಿಸಬೇಡಿ|ಬದಲಾಯಿಸಬೇಡ|ಪರವಾಗಿಲ್ಲ|ಇಟ್ಟುಕೊಳ್ಳಿ"),
    "ml": ("അങ്ങനെ തന്നെ ഇരിക്കട്ടെ|അങ്ങനെ ഇരിക്കട്ടെ|ഇരിക്കട്ടെ|ഒന്നും മാറ്റണ്ട|ഒന്നും മാറ്റേണ്ട|ഒന്നും മാറ്റരുത്"
           "|മാറ്റണ്ട|മാറ്റേണ്ട|സാരമില്ല|വെച്ചോളൂ|നിലനിർത്തൂ"),
    "ta": ("அப்படியே இருக்கட்டும்|இருக்கட்டும்|எதுவும் மாற்ற வேண்டாம்|எதையும் மாற்ற வேண்டாம்|எதையும் மாத்த வேண்டாம்"
           "|எதுவும் மாத்த வேண்டாம்|மாற்ற வேண்டாம்|மாத்த வேண்டாம்|பரவாயில்லை|வச்சுக்கோங்க|வைத்துக்கொள்ளுங்கள்"),
    "te": ("అలాగే ఉంచండి|అలాగే ఉండనివ్వండి|అలాగే ఉంచు|ఉంచండి|ఉండనివ్వండి|ఏమీ మార్చకండి|ఏమి మార్చకండి"
           "|ఏమీ మార్చొద్దు|మార్చకండి|మార్చొద్దు|పర్వాలేదు|పరవాలేదు"),
}
STATUS_QUO_FILLER = frozenset((
    "actually wait no nope oh ah um umm uh hmm ok okay please sorry just the my our it its it's that them this those "
    "these as is are everything all order cart thanks thank you sir madam yeah yes fine then so well i we and in now "
    "there for here "
    "अरे नहीं ना बस ठीक है जी प्लीज़ प्लीज भैया ऑर्डर को वो उसे उसको इसे सब कुछ ही तो हाँ अच्छा चलो में का की के "
    "ಸರಿ ಅದು ಅದನ್ನು ಅದನ್ನ ಎಲ್ಲಾ ಎಲ್ಲವೂ ಆರ್ಡರ್ ಇಲ್ಲ ಅಲ್ಲ ಪ್ಲೀಸ್ ಹಾಗೇ ಹಾಗೆಯೇ "
    "അത് അതു എല്ലാം ഓർഡർ ശരി ഇല്ല അല്ല പ്ലീസ് ഓക്കെ തന്നെ അങ്ങനെ "
    "அது அதை எல்லாம் ஆர்டர் சரி இல்ல இல்லை ப்ளீஸ் ஓகே அப்படியே "
    "అది దాన్ని అన్నీ ఆర్డర్ సరే లేదు కాదు ప్లీజ్ ఓకే అలాగే "
    # "Wait" before "keep it" (final bounded pass; no number words; native review pending).
    "रुको रुकिए रुकें ruko ಸ್ವಲ್ಪ ತಡೆಯಿರಿ ನಿಲ್ಲಿ നിൽക്കൂ இருங்க ఆగండి ఆగు").split())
_STATUS_QUO = sorted(({tuple(lex.fold(p).split()) for table in STATUS_QUO.values() for p in table.split("|")}),
                     key=len, reverse=True)


def status_quo(text, items, lines, also=()):
    """The dishes kept when ``text`` is only a request to leave things as they are: a list (empty when no dish is
    named). None when the turn says anything else, names a dish that is not in the cart (or in ``also``: dishes the
    previous turn took off), or has no such phrase."""
    tokens = lex.fold(text or "").split()
    if not tokens or any(any(ch.isdigit() for ch in t) for t in tokens) or quantity_pairs(text, items):
        return None
    cue, rest, i = False, [], 0
    while i < len(tokens):
        phrase = next((p for p in _STATUS_QUO if tuple(tokens[i:i + len(p)]) == p), None)
        if phrase:
            cue, i = True, i + len(phrase)
            continue
        rest.append(tokens[i])
        i += 1
    if not cue and not ("alone" in rest and "leave" in rest):
        return None
    named = lex.dishes_in(text, items)
    dish_words = {lex.without_virama(w) for key in named for alias in (*items[key].get("aliases", ()),
                  *items[key]["names"].values()) for w in lex.fold(alias).split()}

    def dish_word(token):
        token = lex.without_virama(token)
        return any(token in {w, w + "s", w + "es"} if w.isascii() else (len(w) > 2 and token.startswith(w[:-1]))
                   or token == w for w in dish_words)
    # "Leave the coffee" alone can mean "leave it out", and "coffee alone" can mean "only coffee": these words count
    # only beside a real keep phrase ("leave the coffee as it is", "leave the coffee alone").
    if "alone" in rest and "leave" in rest:
        rest, cue = [t for t in rest if t not in {"alone", "leave"}], True
    if any(t not in STATUS_QUO_FILLER and not dish_word(t) for t in rest if t != "leave"):
        return None
        return None
    held_now = {line["item_id"] for line in lines}
    if not named <= held_now | set(also):
        return None
    return [key for key in dict.fromkeys([*(line["item_id"] for line in lines), *also]) if key in named]


def unaccounted(texts, changed, items):
    """Dishes the customer named that a committed change would leave untouched although the words ask something of
    them: not changed, not kept or refused ("but no vada", "leave the coffee"), not a question. Two readings that agree
    but both drop "and make the coffee two" are not the request (docs/TRANSACTION_RELIABILITY.md, final pass)."""
    missing = []
    for text in filter(None, texts):
        for key in sorted(lex.dishes_in(text, items)):
            if key in changed or key in missing:
                continue
            clauses = [c for c in _clauses(text) if key in lex.dishes_in(c, items)] or [text]
            if any(signals(c) & {"negation", "retain", "question", "exclusion"} for c in clauses):
                continue
            missing.append(key)
    return missing


# ---------------------------------------------------------------- final bounded pass (docs/TRANSACTION_RELIABILITY.md)
# "Keep" said as a verb, by language: right after a removal it asks for the dish back. "Leave it" / "as it is" /
# "रहने दो" / "అలాగే ఉంచండి" do not: after a removal they can just as well mean "leave it removed", so they are asked
# about instead. Native review pending.
KEEP_VERB = re.compile(r"(?:^| )(?:keep|रख लो|रखो|ಇಟ್ಟುಕೊಳ್ಳಿ|വെച്ചോളൂ|നിലനിർത്തൂ|வச்சுக்கோங்க|வைத்துக்கொள்ளுங்கள்|ఉంచండి|ఉంచు)(?= |$)")
AS_IT_IS = re.compile(r"\bas (?:it|they) (?:is|was|are)\b|\bas is\b|\blike that\b|\bleave\b|\blet it be\b|\balone\b"
                      r"|जैसा|वैसा|वैसे|ऐसे|रहने|ಹಾಗೇ|ಹಾಗೆ|ಇರಲಿ|അങ്ങനെ|ഇരിക്കട്ടെ|அப்படியே|இருக்கட்டும்|అలాగే|ఉండనివ్వ")


def recent_reversal(text, items, lines, recent):
    """"Wait, keep it" right after a change. ``recent`` are the previous turn's committed cart events (memory). Returns
    (kind, ops): "restore" (the previous turn only took servings off and the words say keep: put them back), "kept"
    (it only added, and the words ask to keep or leave it: nothing changes, no question), "ask_restore" (it took
    servings off and the words only say "leave it" / "as it is", which can mean either: ask, the reversal as offer). None when
    the turn is not such a request, names a dish the previous turn did not touch, mixes directions, or is an "undo"
    (the planner's own undo reads that)."""
    if not text or not recent or "undo" in signals(text):
        return None
    touched = list(dict.fromkeys(e["item"] for e in recent))
    if status_quo(text, items, lines, also=touched) is None:
        return None
    named = lex.dishes_in(text, items)
    events = [e for e in recent if not named or e["item"] in named]
    if not events or (named and not named <= set(touched)):
        return None
    folded = " ".join(lex.fold(text).replace("'", " ").split())
    explicit = bool(KEEP_VERB.search(folded)) and not AS_IT_IS.search(folded)
    if all(e["delta"] < 0 for e in events):
        if any(not items.get(e["item"], {}).get("available", True) for e in events):
            return None  # The dish cannot be served now: the usual readers answer (never offered back).
        ops = [{"op": "add", "item": e["item"], "qty": -e["delta"], "instruction": e["instruction"] or ""}
               for e in events]
        return ("restore" if explicit else "ask_restore"), ops
    if all(e["delta"] > 0 for e in events):
        present = {}
        for line in lines:
            present[line["item_id"]] = present.get(line["item_id"], 0) + line["quantity"]
        # Just added, then "keep it" / "leave it alone": the customer is happy with it. Nothing changes and no
        # question is asked (an "undo" / "forget that" is the planner's, above).
        if all(present.get(e["item"], 0) for e in events):
            return "kept", [{"item": e["item"]} for e in events]
    return None


def negated_change(text, items, lines):
    """"कॉफ़ी कम मत करो" (don't reduce the coffee), "don't take the idli off", "ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಬೇಡಿ": every dish named is
    in the order and the words negate the change named for it. Returns the kept dishes (the request is to retain the
    current quantity: nothing is offered), or None. A number, another instruction or a dish not ordered: None."""
    if not text:
        return None
    found = signals(text)
    if "negation" not in found or found & {"correction", "exclusion", "undo", "question", "replacement"}:
        return None
    if lex.numbers_in(text, hindi=True, ones=True, inflected=True) or quantity_pairs(text, items):
        return None
    named = lex.dishes_in(text, items)
    held_now = {line["item_id"] for line in lines}
    if not named or not named <= held_now:
        return None
    if any(said_direction(text, key, items) != HOLD for key in named):
        return None
    return [key for key in dict.fromkeys(line["item_id"] for line in lines) if key in named]


def unspecified_reduction(text, items, lines):
    """"Fewer idlis", "reduce the coffee", "इडली कम कर दो": a reduction of one ordered dish with no number. Returns the
    dish (the reply asks how many servings to take off; no count is ever invented), or None."""
    if not text:
        return None
    found = signals(text)
    if "reduction" not in found or found & (COMPLEX | {"addition"}):
        return None
    if not said(PREPARATION.sub(" ", text), "reduction"):
        return None  # "Less spicy": how it is made, not how many.
    if lex.numbers_in(text, hindi=True, ones=True, inflected=True) or quantity_pairs(text, items):
        return None
    named = lex.dishes_in(text, items)
    held_now = list(dict.fromkeys(line["item_id"] for line in lines))
    if len(named) != 1 or not named <= set(held_now):
        return None
    (key,) = named
    return key if said_direction(text, key, items) == -1 else None


_STOP = {"with", "and", "the", "special", "plain"}
# Words too common to tell dishes apart by their descriptions.
_PLAIN = frozenset("with from them they that this these those some ones want like have please give could would "
                   "yeah just also more served order make bring sort want need".split())


def explicit_removal(text, items, lines):
    """Dishes the customer plainly asked to take off, whole lines, or None (docs/REAL_WORLD_VOICE.md).

    "गुलाब जामुन निकाल देना, वो नहीं चाहिए अभी" (remove the gulab jamun, I don't want it now) was answered "it's in
    your order, shall I remove it?" on 3050: the "don't want" clause read as a negation. An un-negated removal verb in
    the dish's own clause, every named dish in the cart, no number and nothing else but agreeing negation ("I don't
    want it") is an ordinary, reversible cart edit: it is done at once. "मत निकालो" / "don't remove" is a hold, never
    this; a number ("remove two") and anything else (a correction, an addition, a keep, a question) is left to the
    usual readers."""
    if not text or lex.numbers_in(text, ones=True) or lex.has_preparation(text) or PREPARATION.search(text):
        return None  # "Remove the coffee without sugar" is about one preparation's line: the usual readers.
    if signals(text) != {"removal", "negation"}:
        return None  # Only the case the negation used to block; a plain "remove the coffee" is already handled.
    named = lex.dishes_in(text, items)
    present = {line["item_id"] for line in lines}
    if not named or not named <= present:
        return None
    if any(said_direction(text, key, items) != -1 for key in named):
        return None
    return sorted(named, key=lambda key: [line["item_id"] for line in lines].index(key))


# A preparation note taken back: "make the coffee regular", "remove the no sugar from the coffee", "कॉफ़ी नॉर्मल कर दो".
NOTE_VERBS = re.compile(r"(?:^| )(?:make|change|switch|turn|should be|just|कर दो|कर दीजिए|करो|कर दें|बना दो|ಮಾಡಿ|"
                        r"maadi|kar do|kardo|karo)(?= |$)")


def note_change(text, items, lines):
    """Ops that take a preparation note off one cart line, or None (docs/REAL_WORLD_VOICE.md, preparation notes).

    One named dish in the cart, no number, and either the note itself named with a removal verb ("remove the no
    sugar from the coffee", which on 3050-era code removed the whole coffee) or a plain / regular choice with a
    change verb ("make the coffee regular"). The line keeps its quantity; nothing else changes."""
    from .understanding import has, normalize, preparation_of
    if not text or lex.numbers_in(text, ones=True):
        return None
    named = lex.dishes_in(text, items)
    if len(named) != 1:
        return None
    key = next(iter(named))
    noted = [line for line in lines if line["item_id"] == key and line["instruction"]]
    if not noted:
        return None
    words = normalize(text)
    code = preparation_of(words)
    if code and "removal" in signals(text) and re.search(r"(?:^| )(?:from|off)(?= )", words):
        # "Remove the no sugar from the coffee"; "remove the coffee without sugar" removes that line (usual readers).
        match = [line for line in noted if line["instruction"].removeprefix("ask:") == code]
    elif (not code and has(words, "plain_choice") and not has(words, "add")
          and (NOTE_VERBS.search(words) or re.search(r"(?:with|normal|regular) sugar", words))):
        match = noted
    else:
        return None
    if len(match) != 1:
        return None
    return [{"op": "modify", "item": key, "qty": None, "instruction": "", "from": match[0]["instruction"]}]


# Continuations refer to a dish already in play ("another dosa", "two more dosas", "dosa one up", "एक और डोसा",
# "ಇನ್ನೊಂದು ದೋಸೆ"): unlike a new "give me one dosa", the cart and the dish in focus may settle which one
# (docs/REAL_WORLD_VOICE.md). Native-speaker review pending, like the rest of the lexicon.
CONTINUATION = re.compile(r"(?:^| )(?:another|more|again|extra one|increase|one up|\d+ up|(?:one|two|three) up|"
                          r"एक और|और एक|ek aur|aur ek|ಇನ್ನೊಂದು|ಮತ್ತೊಂದು|ಇನ್ನೂ|innondu|innu)(?= |$)")


def continuation(text):
    from .understanding import normalize
    return bool(text) and bool(CONTINUATION.search(normalize(text)))


def varieties(text, key, items):
    """Menu dishes the customer's own words could mean when they name ``key`` only by a word it shares with other
    dishes ("add a dosa": masala, plain or rava). Empty when the words name the dish in full or fit only it."""
    from .understanding import matches, normalize
    folded = normalize(text or "")
    if not folded or key not in items:
        return []
    if key in lex.dishes_in(text, items) or key in {k for *_, k in matches(folded, items, False)[0]}:
        return []
    tokens = set(folded.split())

    def words(k):
        return {w for alias in (*items[k]["aliases"], *items[k]["names"].values()) for w in normalize(alias).split()
                if w not in _STOP and len(w) >= 3}

    def same(a, b):
        return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])
    said_words = {w for w in words(key) if any(same(t, w) for t in tokens)}
    if not said_words:
        return []
    out = [k for k in items if all(any(same(w, v) for v in words(k)) for w in said_words)]
    if len(out) < 2:
        return []
    # The rest of the words can still settle it from the menu itself: "the crispy masala ones" -> "Crisp rice crêpe
    # with spiced potato" is the masala dosa alone; "a spicy dosa" -> the rava dosa (tagged spicy). Words of the
    # dishes' names never count here, only how the restaurant describes them.
    names = set().union(*(words(k) for k in out))
    describing = [t for t in tokens if len(t) >= 4 and t not in _PLAIN and not any(same(t, n) for n in names)]

    def described(k):
        about = normalize(" ".join([items[k].get("description") or "", items[k].get("category") or "",
                                    *(t for t in items[k].get("tags") or () if ":" not in t)])).split()
        return any(same(t, a) for t in describing for a in about if len(a) >= 4)
    narrowed = [k for k in out if described(k)]
    if narrowed == [key]:
        return []
    return out
