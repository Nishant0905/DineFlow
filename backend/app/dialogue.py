"""Plan-then-commit handling of natural, contextual and multi-step cart requests.

The existing grounded parser (``understanding.propose``) remains Stage 1 and handles the simple, well
tested requests. This layer only takes a turn when it adds something that parser cannot do safely:

* references to conversation memory ("two of those", "one of them", "remove the last one"),
* several instructions in one utterance ("add one dosa and remove one coffee"),
* self-corrections ("two coffees -- actually, make that three"),
* replacements ("replace it with a masala dosa") and "keep everything else the same".

Every utterance is first turned into a *plan* of structured operations. Corrections rewrite the plan
before anything touches the database, so only the final intent is executed: "two coffees, actually
three" adds three, never five. The finished plan is then validated against the live menu and executed
inside one SAVEPOINT -- all of it commits, or none of it does and the reply says so. Prices always come
from the menu rows via ``ordering.add``; this module never computes a total itself, and it can never
place, confirm or cancel an order (it has no operation for that).
"""
import re
from dataclasses import dataclass, field

from . import memory as mem
from .transaction_meaning import continuation
from . import spoken
from .recommend import names_joined as engine_names
from .substitution import PLACEHOLDER as SWAP_HOLE, resolve as substitute
from .language import STABLE_PREPARATIONS as STABLE
from .language import message
from .ordering import OrderProblem, add, cart, invalidate, set_line, stored_preparation
from .understanding import (GENERIC, INSTRUCTIONS, preparation_of, QUANTITIES, VOCABULARY, clause_breaks, has, matches, normalize,
                            normalized_aliases, phonetic_key, spoken_quantity)

MAX_CLAUSES = 8
CORRECTION_OPENERS = {"a", "an", "the", "make", "change", "actually", "wait", "sorry", "i", "it", "that", "one", "only",
                      "just", "ek", "एक", "ಒಂದು"}
OPS = ("add", "remove", "set", "modify", "replace", "keep")
INTENT = {"add": "ADD_ITEM", "remove": "REMOVE_ITEM", "set": "CHANGE_QUANTITY", "modify": "MODIFY_ITEM",
          "replace": "REMOVE_ITEM", "keep": "VIEW_CART"}
# Anything that is a question or a non-cart request: this layer declines and the legacy parser answers.
QUERY_CUES = ("price", "availability", "ingredients", "allergy", "recommend", "browse", "total", "cart",
              "status", "review", "compare", "help", "popular", "cheaper", "describe", "pairing", "similar",
              "light", "avoid_spicy", "finish", "staff_price_change", "hedge", "mention", "clear", "empty_negated",
              "budget", "veg", "nonveg", "vague_quantity", "status_query")
OP_STARTERS = ("add", "remove", "replace", "set_cue", "keep_rest", "add_soft", "another")
CONJUNCTION = r"and|but|then|plus|and then|and also|but also|aur|और|फिर|लेकिन|पर|lekin|phir|ಮತ್ತು|mattu|ಆದರೆ|ಹಾಗೂ|aadare"
LEADING_FILLER = re.compile(r"^(?:(?:and|but|also|then|so|okay|ok|oh|um|uh|hmm|please|और|फिर|ಮತ್ತು|ಆದರೆ)\s+)+")
PRONOUN_ONE = re.compile(r"(?:^| )(that|this|the|last|first|second|third|same|other|which|new|plain|another) one(?= |$)")
SPLIT_CUES = ("actually", "no wait", "wait", "i mean", "i meant", "sorry", "on second thought", "scratch that",
              "no no", "or rather", "नहीं नहीं", "अरे नहीं", "मेरा मतलब", "बल्कि", "ಇಲ್ಲ ಇಲ್ಲ", "ಅಲ್ಲಲ್ಲ")


KNOWN_WORDS = ("add", "add_soft", "remove", "quantity", "set_cue", "another", "ref_one", "ref_group", "ref_last",
               "revise", "revise_lead", "plain_choice", "all_of_them", "keep_rest", "replace", "mild", "extra_spicy",
               "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney", "spicy_plain", "first", "second", "third", "modify_cue", "reference")
KNOWN_PHRASES = sorted({phrase for key in KNOWN_WORDS for phrase in VOCABULARY[key]}, key=len, reverse=True)
FILLER = {"a", "an", "the", "of", "for", "me", "us", "to", "please", "also", "too", "more", "with", "and", "it",
          "one", "ones", "some", "i", "we", "you", "can", "could", "would", "will", "ll", "d", "s", "like", "just",
          "now", "then", "so", "okay", "ok", "yes", "fine", "sure", "that", "this", "is", "be", "on", "order",
          "my", "our", "same", "instead", "other", "mujhe", "मुझे", "हमें", "भी", "aur", "और", "ek", "ಮತ್ತು",
          "ನನಗೆ", "ನಮಗೆ", "ಇನ್ನೂ", "do", "kar", "karo", "दो", "करो", "कर", "ಮಾಡಿ",
          # Hindi postpositions/particles and Kannada case-marked pronouns that carry no dish information.
          "में", "से", "को", "का", "की", "के", "पर", "वाला", "वाली", "वाले", "ना", "ही", "तो", "है", "हैं", "जी",
          "mein", "se", "ko", "ka", "ki", "ke", "wala", "wali", "ಒಂದರಲ್ಲಿ", "ಅದರಲ್ಲಿ", "ಒಂದಕ್ಕೆ", "ಅದಕ್ಕೆ", "ಸ್ವಲ್ಪ",
          "ಜೊತೆ", "ಇದೆ"}


# A change BY an amount (relative): "reduce the dosas by two", "bump the coffee up by one".
RELATIVE_BY = re.compile(r"\b(reduce|decrease|lower|cut|increase|raise|bump)\b(?:(?!\bto\b).)*?\bby\b")
RAISE = {"increase", "raise", "bump"}
# "Reduce the coffee TO one" states the total; without it a counted reduction is relative (VOCABULARY["reduce"]).
REDUCE_TO = re.compile(r"(?:^| )(?:to|down to)(?: |$)")
# "One paneer tikka less" (how a model renders "ഒരു പനീർ ടിക്ക കുറയ്ക്ക്"): "less" closing the clause is a reduction;
# "less spicy" is a preparation and never matches.
LESS_AFTER = re.compile(r" (?:less|fewer)(?: please)?$")  # "One chai fewer please" too.
# "Take one masala dosa out", "take the coffee off": the particle closes the clause, the verb opens it. Never an addition.
SPLIT_REMOVAL = re.compile(r"(?:^| )(?:take|get|knock)(?: \S+){1,5} (?:out|off|away)(?: please)?$")
# "Leave it as it is", "let it be": the dish stays exactly as it was, so a planned ADDITION is withdrawn too. "Keep it"
# only withdraws a planned removal or change; after a planned addition it is unclear and asked.
STATUS_QUO = re.compile(r"(?:^| )(?:leave it|let it be|as it is|as it was|as is|रहने दो|रहने दीजिए|ಹಾಗೇ ಇರಲಿ)(?= |$)")
# A clause of nothing but hesitation ("..., oh sorry, make that two" leaves "oh"): no meaning of its own.
INTERJECTIONS = frozenset({"oh", "ah", "uh", "um", "umm", "hmm", "hm", "er", "erm", "well", "ok", "okay", "so", "yeah",
                           "oops", "whoops",
                           "please", "अरे", "अच्छा", "हम्म", "ಓ", "ಅಯ್ಯೋ"})
# "Remove everything except the coffee", "keep everything except the vada" (dialogue.exclusion_plan).
EXCEPT = re.compile(r"(?:^| )(?:except(?: for)?|other than|apart from|besides|but not|everything but|all but)(?= |$)"
                    r"|(?:^| )(?:को छोड़कर|को छोडकर|छोड़कर|छोडकर|के अलावा|के सिवा|सिवाय)(?= |$)|ಬಿಟ್ಟು")
EVERYTHING = re.compile(r"(?:^| )(?:everything|all|all of it|the whole order|the rest|whole order|सब|सब कुछ|बाकी सब"
                        r"|ಎಲ್ಲಾ|ಎಲ್ಲವನ್ನೂ|ಉಳಿದದ್ದು)(?= |$)")
KEEP_VERB = re.compile(r"(?:^| )(?:keep|leave|रखो|रख दो|ರಿಸಿ|ಇಟ್ಟುಕೊಳ್ಳಿ)(?= |$)")
# "Forget that last change", "undo that": withdraw exactly what the previous turn changed (Planner.undo).
UNDO = re.compile(r"(?:^| )(?:forget (?:that|it|the last(?: change| one)?|about it)|undo(?: that| it| the last(?: change)?)?"
                  r"|scratch that|take that back|cancel (?:that|the last change)|never mind|nevermind)(?= |$)")
NOT_THIS = re.compile(r"^(?:not|नहीं|ना|ಅಲ್ಲ)(?= )")
# "I said / asked for / ordered / wanted / meant plain dosa, not rava dosa": the words around the dish that was meant.
CLAIM_WORDS = frozenset({"said", "asked", "for", "wanted", "meant", "ordered", "told", "you", "what", "was", "only"})
# Words that only say "a dish" without naming one: "remove one item", "take off a thing".
GENERIC_DISH = frozenset({"item", "items", "thing", "things", "dish", "dishes", "something", "order"})


class LineChoice(OrderProblem):
    """Several preparations of one dish are in the cart and the request did not say which."""

    def __init__(self, item, instructions):
        super().__init__("ambiguous_line")
        self.item, self.instructions = item, instructions


class Hole(Exception):
    """The plan needs one dish choice from the customer before anything can be executed."""

    def __init__(self, options, kind="dish", ops=None):
        super().__init__(kind)
        self.options, self.kind, self.ops = list(options), kind, ops


@dataclass
class Mention:
    options: set
    quantity: int | None
    start: int
    end: int


@dataclass
class Clause:
    text: str
    correction: bool = False
    op: str | None = None
    mentions: list = field(default_factory=list)
    quantity: int | None = None
    instruction: str = ""
    reference: str | None = None  # "one", "group", "last", "ordinal" or None
    ordinal: int | None = None
    another: bool = False
    add_too: bool = False  # keep_count: "add" was said too ("actually add keep one masala dosa").
    query: bool = False
    refusal: bool = False  # Only refuses a dish ("no coffee for me"): set aside when the rest is a clear request
    bare: bool = False
    plain: bool = False  # "normal spice is fine": back to the standard preparation
    reduce: bool = False  # "reduce one coffee": a counted reduction, taken off the line (relative)
    instead_of: tuple = ()  # "I meant plain dosa, not masala dosa": the dish being corrected away
    status_quo: bool = False  # "leave it as it is": withdraw every planned change to the dish
    leftover: tuple = ()  # Words that are not operations, numbers, references or fillers -- maybe a dish we lack


def lex_numbers(text):
    from .multilingual import numbers_in
    return numbers_in(text, hindi=True, ones=True)


# --------------------------------------------------------------------------- segmentation

def segments(raw):
    """Split one utterance into clauses at sentence punctuation, revision cues and operation-led conjunctions."""
    pieces = [p for p in re.split(r"(?<!\d)[.,](?!\d)|[!?।;:]|\s[-–—]\s|…", raw) if p.strip()]
    clauses = []
    for piece in pieces:
        text = normalize(piece)
        if not text:
            continue
        cue = "|".join(map(re.escape, SPLIT_CUES))
        parts = [part.strip() for part in re.split(rf"(?:^| )(?=(?:{cue})(?: |$))", text) if part.strip()]
        for part in parts:
            clauses.extend(split_conjunctions(part))
    return clauses


def starts_with_op(text):
    text = LEADING_FILLER.sub("", text)
    first = text.split()[:4]
    return any(" ".join(first[:n]) in VOCABULARY[key] for key in (*OP_STARTERS, "revise")
               for n in range(1, len(first) + 1)) or (first[:1] == ["make"] and len(first) > 1)


def ends_with_op(text):
    words = text.split()
    return any(" ".join(words[-n:]) in VOCABULARY[key] for key in ("add", "remove", "replace")
               for n in range(1, min(4, len(words)) + 1))


def split_conjunctions(text):
    parts, start = [], 0
    for match in re.finditer(rf" (?:{CONJUNCTION}) ", text):
        left, right = text[start:match.start()], text[match.end():]
        if verb_tail(right):
            continue  # "एक इडली और दे दो" means "one more idli", not two separate requests.
        two_preparations = bool(instruction_of(left) and instruction_of(right.split(" and ")[0])
                                and instruction_of(left) != instruction_of(right.split(" and ")[0]))
        if left.strip() and (starts_with_op(right) or ends_with_op(left) or two_preparations):
            parts.append(left.strip())
            start = match.end()
    parts.append(text[start:].strip())
    return [p for p in parts if p]


# --------------------------------------------------------------------------- clause interpretation

def instruction_of(text):
    found = preparation_of(text)
    if not found and has(text, "spicy_plain") and not has(text, "avoid_spicy"):
        found = "extra_spicy"
    return found


def mentions_in(text, items, fuzzy):
    hits, ambiguous = matches(text, items, fuzzy)
    spans = sorted([(a, b, {key}) for a, b, key in hits] + [(a, b, set(ids)) for (a, b), ids in ambiguous.items()],
                   key=lambda span: span[0])
    found, last = [], 0
    for a, b, options in spans:
        prefix = text[last:a]
        count = spoken_quantity(text, PRONOUN_ONE.sub(r" \1", prefix))
        if count is None and prefix.split()[-1:] in (["a"], ["an"]):
            count = 1
        found.append(Mention(options, count, a, b))
        last = b
    if len(found) == 1 and found[0].quantity is None:
        found[0].quantity = spoken_quantity(text, text[found[0].end:])
    return found


def interpret(text, items):
    clause = Clause(text=text)
    text = LEADING_FILLER.sub("", text)
    words = text.split()
    if any(text == cue or text.startswith(cue + " ") for cue in VOCABULARY["revise"]):
        clause.correction = True
        cue = max((c for c in VOCABULARY["revise"] if text == c or text.startswith(c + " ")), key=len)
        text = LEADING_FILLER.sub("", text[len(cue):].strip())
        rest = text.split()
        if rest[:1] and rest[0] in VOCABULARY["revise_lead"] and (
                len(rest) == 1 or rest[1] in CORRECTION_OPENERS or rest[1] in QUANTITIES
                or has(" ".join(rest[1:]), "keep_line")):
            # "Actually no, keep it" / "sorry no, two": the "no" is part of the same correction cue, not a refusal.
            text = LEADING_FILLER.sub("", " ".join(rest[1:]))
    elif (words[:1] and words[0] in VOCABULARY["revise_lead"] and not instruction_of(" ".join(words[:2]))
          and words[1:2] not in (["need"], ["more"], ["thanks"], ["thank"], ["way"])
          and (len(words) == 1 or words[1] in CORRECTION_OPENERS or words[1] in QUANTITIES)):
        # "No, a coffee" / "no make it two" revise. "No coffee please" / "not coffee" (no pause, the dish straight
        # after the negation) refuse that dish: never read as a correction that swaps the last dish for it.
        # "No, a coffee" revises; "no need of coffee" / "no more chai" / "no thanks" refuse (never a replacement).
        clause.correction = True
        text = LEADING_FILLER.sub("", " ".join(words[1:]))
    clause.text = text
    if not text:
        return clause
    hits, ambiguous = matches(text, items, False)
    outside = text  # Cue words inside a dish name ("veg" in "veg biryani") are not cues.
    for a, b in sorted([*((a, b) for a, b, _ in hits), *ambiguous], reverse=True):
        outside = f"{outside[:a]} {outside[b:]}"
    outside = " ".join(outside.split())
    cues = [key for key in QUERY_CUES if has(outside, key)]
    if cues == ["budget"] and has(outside, "set_cue") and not has(outside, "recommend"):
        cues = []  # "Bump the coffee up to four" is a quantity, not a price ceiling.
    clause.query = bool(cues) and not has(outside, "keep_rest")
    clause.instruction = instruction_of(outside)
    clause.plain = not clause.instruction and has(outside, "plain_choice")
    from .understanding import NEGATED_REMOVAL
    if UNDO.search(text) and not hits and not ambiguous:
        clause.op = "undo"  # "Forget that last change": the previous turn's change, withdrawn (Planner.undo).
    elif has(text, "keep_rest"):
        clause.op = "keep"
    elif NEGATED_REMOVAL.search(text) and (hits or ambiguous) and not has(outside, "add"):
        # "कॉफ़ी मत हटाना, बस एक गुलाब जामुन जोड़ दो" / "don't remove the coffee, add a jamun": the dish stays; nothing
        # is planned for it, and the rest of the request is planned as usual.
        clause.op = "hold"
    elif (KEEP_COUNT.search(text) and (hits or ambiguous) and spoken_quantity(text, text) is not None
          and not any(has(outside, verb) for verb in ("remove", "replace", "set_cue"))):
        # "Actually I'd keep one masala dosa": how many of THAT dish stay. Never a correction or swap of another
        # dish (it replaced the cart's Rava Dosa on 3050, docs/REAL_WORLD_VOICE.md). With "add" too it is asked.
        clause.op = "keep_count"
        clause.add_too = has(outside, "add") or has(outside, "add_soft")
    elif (has(text, "keep_line") and not clause.instruction and spoken_quantity(text, text) is None
          and not any(has(text, verb) for verb in ("add", "add_soft", "remove", "replace", "set_cue"))):
        # "Remove the dosa, actually no, keep it": withdraws that planned change. Only as a correction (Planner.retain);
        # the correction mark can come from a separate cue clause ("actually no,"), applied later by merge_cues.
        clause.op = "retain"
        clause.status_quo = bool(STATUS_QUO.search(text)) and not re.search(r"\bleave it (?:out|off)\b", text)
    elif has(text, "replace") or (
            len(hits) + len(ambiguous) == 2 and re.search(r"^(?:please )?(?:change|switch|turn)(?= )", text)
            and re.search(r" (?:to|into) ", text) and not lex_numbers(text)):
        clause.op = "replace"  # "Change the chai to a lime soda": two dishes and no count is a swap.
    elif SPLIT_REMOVAL.search(text) and (hits or ambiguous) and not has(outside, "remove"):
        clause.op = "remove"  # "Take one masala dosa out" (the simple parser read "take ... one masala dosa" as an order)
    elif (re.search(r"^(?:please )?cancel (?:the |my |our |one |that )?", text) and (hits or ambiguous)
          and not re.search(r"(?:^| )(?:order|bill)(?= |$)", text) and not has(text, "negation")):
        clause.op = "remove"  # "Cancel the chicken tikka": a dish named is a removal, never the whole order.
    elif has(text, "remove") or (has(text, "negated_add") and clause.correction):
        # "Don't add any coffee" on its own changes nothing; only a correction ("actually, I don't
        # want the paneer tikka") turns a negated order into a removal.
        clause.op = "remove"
    elif has(text, "negated_add"):
        clause.query = True  # Never read a negated order as an addition; Stage 1 answers it.
        clause.refusal = not cues
    elif clause.instruction and not (has(text, "add") and not text.startswith("make")):
        clause.op = "modify"
    elif RELATIVE_BY.search(text):
        # "Reduce the dosas by two" / "increase the coffee by one": a change BY an amount is relative; "reduce it
        # to one" (below) is the absolute total.
        clause.op = "add" if RELATIVE_BY.search(text).group(1) in RAISE else "remove"
    elif (has(text, "set_cue") or has(text, "quantity")) and not has(text, "add"):
        clause.op = "set"
    elif has(text, "add") or has(text, "add_soft") or has(text, "another"):
        clause.op = "add"
    elif clause.instruction:
        clause.op = "add"
    clause.another = has(text, "another") or " one more " in f" {text} "
    clause.mentions = mentions_in(text, items, fuzzy=clause.op is not None)
    if clause.op != "remove" and any(w in {"no", "not", "never", "without", "nahi", "नहीं"}
                                     for m in clause.mentions for w in text[:m.start].split()[-2:]):
        clause.query = True  # "I meant no coffee": a refused dish is never added, swapped in or edited here.
        clause.refusal = not cues and clause.op in {None, "add"}
    stripped = text
    for m in reversed(clause.mentions):
        stripped = f"{stripped[:m.start]} {stripped[m.end:]}"
    unstripped = " ".join(stripped.split())
    stripped = PRONOUN_ONE.sub(r" \1", unstripped)
    if not clause.mentions:
        clause.quantity = spoken_quantity(text, stripped)
    if (clause.op in {None, "set"} and (has(text, "reduce") or LESS_AFTER.search(text)) and not RELATIVE_BY.search(text)
            and not REDUCE_TO.search(text)):
        # "Reduce one coffee", "एक डोसा कम कर दो", "ഒരു ടിക്ക കുറയ്ക്ക്": a counted reduction takes that many off the
        # line. With no count ("reduce the coffee") it stays a quantity change, which asks how many.
        counted = clause.quantity is not None or any(m.quantity is not None for m in clause.mentions)
        clause.op, clause.reduce = ("remove", True) if counted else ("set", False)
    if has(unstripped, "ref_last"):
        clause.reference = "last"
    else:
        clause.ordinal = next((i for i, w in enumerate(("first", "second", "third")) if has(stripped, w)), None)
        if clause.ordinal is not None:
            clause.reference = "ordinal"
        elif has(stripped, "ref_group"):
            clause.reference = "group"
        elif has(stripped, "ref_one"):
            clause.reference = "one"
    if clause.op == "hold":
        clause.query = clause.refusal = False  # A definite "leave it as it is", not a question or a refused order.
    remainder = f" {stripped} "
    for phrase in KNOWN_PHRASES:  # Longest first, across vocabularies: "चीनी नहीं" before "नहीं".
        remainder = remainder.replace(f" {phrase} ", " ")
    clause.leftover = tuple(w for w in remainder.split() if w not in FILLER and not w.isdecimal() and w not in QUANTITIES
                            and not (clause.reduce and w in {"less", "fewer"}))
    filler = {"a", "an", "the", "and", "aur", "और", "ಮತ್ತು", "mattu", "please", "plus", "with", "of", "more"}
    clause.bare = bool(clause.mentions) and all(
        token.isdecimal() or token in QUANTITIES or token in filler for token in stripped.split())
    return clause


# --------------------------------------------------------------------------- planning

def missing_dish(ops, lines):
    """The first dish a remove/set/modify step names that the cart does not hold (for "X isn't in your order")."""
    held = {line["item_id"] for line in lines}
    return next((op["item"] for op in ops if op["op"] in {"remove", "set", "modify"} and op["item"] not in held), None)


def family(key):
    """The generic names a dish shares with others ("biryani", "dosa", "paneer"): what "I meant X" can correct."""
    return {term for term, ids in GENERIC.items() if key in ids}


@dataclass
class Turn:
    clauses: list
    ops: list = field(default_factory=list)
    keep: bool = False
    touched: list = field(default_factory=list)  # items referenced so far in this utterance


def choose(text, options, items):
    """Resolve a customer's answer to a "which dish?" question, only if it singles out one option."""
    text = normalize(text)
    pool = {key: items[key] for key in options if key in items}
    hits, ambiguous = matches(text, pool, True)
    found = {key for _, _, key in hits} | set().union(*ambiguous.values()) if (hits or ambiguous) else set()
    if len(found) == 1:
        return next(iter(found))
    ordinal = next((i for i, w in enumerate(("first", "second", "third")) if has(text, w)), None)
    if ordinal is not None and ordinal < len(options):
        return options[ordinal]
    words = set(text.split()) - {"the", "one", "1", "please", "wala", "वाला", "वो", "ವಾಲಾ"}
    chosen = [key for key in pool if words and any(words <= set(alias.split())
                                                   for alias in normalized_aliases(tuple(pool[key]["aliases"])))]
    if len(chosen) == 1:
        return chosen[0]
    if not chosen and len(words) == 1:
        word = next(iter(words))
        if word.isascii() and len(sound := phonetic_key(word, 3)) >= 3:
            chosen = [key for key in pool if any(sound == phonetic_key(token, 3)
                                                 for alias in normalized_aliases(tuple(pool[key]["aliases"]))
                                                 for token in alias.split() if token.isascii())]
            if len(chosen) == 1:
                return chosen[0]
    return None


KEEP_COUNT = re.compile(r"(?:^| )(?:keep|retain|i ?d keep|i ll keep)(?= )")
HOLE_PLACEHOLDER = "pending-choice"  # The dish a "which one?" question will fill in (plan_with_hole).


class Planner:
    def __init__(self, items, lines, memory, context, language):
        self.items, self.lines, self.memory, self.context, self.language = items, lines, memory, context, language
        self.in_cart = [l["item_id"] for l in lines]
        self.placed = {}  # Dishes of this session's placed (not cancelled) orders: never changed by a correction here.

    # -- reference resolution ------------------------------------------------------------------
    def resolve_generic(self, options, turn, op=None, clause=None):
        """Pick the one option the conversation is plainly about, or raise a Hole to ask.

        A NEW request for a generic dish ("give me one dosa") is not settled by the cart or by an earlier dish in the
        conversation (docs/REAL_WORLD_VOICE.md: a Rava Dosa ordered several dishes earlier was added again without a
        question). Only this same request, or a dish DineFlow suggested in its previous reply, settles it there. A
        continuation ("another dosa", "one more", "that one") and every change to existing lines (remove, set,
        modify) still refer to what is in the cart and in focus."""
        options = {key for key in options if key in self.items}
        new_request = op == "add" and not (clause is not None and (clause.another or clause.reference
                                                                  or continuation(clause.text)))
        pools = ((turn.touched, [*mem.fresh_suggestions(self.memory), *mem.just_added(self.memory)]) if new_request
                 else (turn.touched, self.in_cart, self.memory["focus"], self.memory["mentioned"]))
        for pool in pools:
            narrowed = [key for key in dict.fromkeys(pool) if key in options]
            if len(narrowed) == 1:
                return narrowed[0]
            if len(narrowed) > 1:
                raise Hole(narrowed)
        raise Hole(sorted(options, key=lambda key: list(self.items).index(key)))

    def implicit(self, clause, turn, op):
        """Targets for a clause that names no dish: "two of those", "make one of them less spicy"."""
        if clause.reference is None and clause.leftover and set(clause.leftover) <= GENERIC_DISH:
            # "Remove one item": no dish named and no reference word. Only a single-dish cart makes it clear.
            dishes = list(dict.fromkeys(self.in_cart))
            if op in {"remove", "set", "modify"} and len(dishes) == 1:
                return [(dishes[0], None, None)]
            raise Hole(dishes, kind="reference")
        if clause.reference is None and clause.leftover:
            # "Make the dal mild": a partial name narrows the dishes in play; anything else ("also add a
            # pizza") is a dish we do not have, and must never be guessed to mean the last dish.
            known = list(dict.fromkeys([*turn.touched, *self.in_cart, *self.memory["focus"]]))
            partial = [key for key in known if key in self.items and set(clause.leftover) <= {
                token for alias in normalized_aliases(tuple(self.items[key]["aliases"])) for token in alias.split()}]
            if len(partial) == 1:
                return [(partial[0], None, None)]
            if len(partial) > 1:
                raise Hole(partial, kind="reference")
            raise Hole([], kind="unmatched")
        if clause.reference == "last":
            event = mem.last_addition(self.memory, self.lines)
            if not event:
                raise Hole(list(dict.fromkeys(self.in_cart)), kind="reference")
            return [(event["item"], None, event)]
        if clause.reference == "ordinal":
            pending = self.context.get("clarify") or {}
            options = pending.get("ids") or self.memory["recommended"] or self.context.get("recommendations", [])
            if clause.ordinal < len(options) and options[clause.ordinal] in self.items:
                return [(options[clause.ordinal], None, None)]
            raise Hole(options or self.in_cart, kind="reference")
        everything = clause.reference == "group" and has(clause.text, "all_of_them")
        pool = (list(dict.fromkeys(turn.touched)) if everything else turn.touched[-1:]) or self.memory["focus"]
        if clause.reference == "one":
            pool = pool[-1:]
        if everything and op == "modify" and len(pool) > 1:
            return [(key, None, None) for key in pool]
        if not pool and clause.reference is None and len(set(self.in_cart)) == 1:
            pool = self.in_cart[:1]
        # The dish still to be chosen (plan_with_hole) is a valid referent: "two dosas, less spicy" -> which dosa?,
        # and the answer must keep both the two and the less spicy (docs/REAL_WORLD_VOICE.md).
        pool = [key for key in dict.fromkeys(pool) if key in self.items or key == HOLE_PLACEHOLDER]
        if op in {"remove", "set"}:
            pool = [key for key in pool if key in self.in_cart or key in turn.touched] or pool
        if op == "modify" and clause.instruction:
            pool = [key for key in pool if key == HOLE_PLACEHOLDER
                    or clause.instruction in self.items[key]["customizations"]] or pool
        if len(pool) == 1:
            return [(pool[0], None, None)]
        raise Hole(pool or list(dict.fromkeys(self.in_cart)), kind="reference")

    def targets(self, clause, turn, op):
        if clause.mentions:
            found = []
            for m in clause.mentions:
                key = next(iter(m.options)) if len(m.options) == 1 else self.resolve_generic(m.options, turn, op, clause)
                found.append((key, m.quantity, None))
            return found
        return self.implicit(clause, turn, op)

    # -- plan construction ----------------------------------------------------------------------
    def plan(self, clauses):
        turn = Turn(clauses)
        previous_op = None
        for index, clause in enumerate(clauses):
            if clause.op is None and clause.mentions:
                # A bare list continues the previous operation; verb-final Hindi/Kannada takes the next one.
                following = next((c.op for c in clauses[index + 1:] if c.op), None)
                clause.op = previous_op if previous_op in {"add", "remove"} and clause.bare else (
                    following if following in {"add", "remove"} and clause.bare and not clause.correction else None)
                if clause.op is None and (clause.bare or not clause.correction):
                    clause.op = "add" if clause.bare and not clause.correction else None
            if clause.op == "keep":
                turn.keep = True
                continue
            if clause.op == "keep_count":
                self.keep_count(clause, turn)
                continue
            if clause.op == "hold":
                # "Don't remove the coffee": nothing is planned for it; it may still be referred to ("... and add one").
                turn.touched.extend(key for m in clause.mentions if len(m.options) == 1 for key in m.options)
                continue
            if clause.op == "undo":
                self.undo(clause, turn)
                continue
            if clause.op == "retain":
                self.retain(clause, turn)
                continue
            planned = {op["item"] for op in turn.ops if op["op"] == "add"}
            if (clause.op == "set" and clause.mentions and not clause.correction and turn.ops
                    and all(len(m.options) == 1 and next(iter(m.options)) in planned for m in clause.mentions)):
                # "Add two coffees and one idli, but make the coffee one": a total for a dish planned in this same
                # request revises that plan; it is not a second change after the first.
                clause.correction = True
            if clause.correction or (clause.op == "set" and not clause.mentions and turn.ops):
                self.revise(clause, turn)
            else:
                self.extend(clause, turn)
            previous_op = clause.op or previous_op
        return turn

    def extend(self, clause, turn):
        op = clause.op
        if op is None:
            raise Hole([], kind="unparsed")
        if op == "replace":
            return self.replace(clause, turn)
        for key, count, event in self.targets(clause, turn, op):
            count = count if count is not None else clause.quantity
            if op == "add":
                instruction = clause.instruction or (self.inherited(key) if clause.another else "")
                turn.ops.append({"op": "add", "item": key, "qty": count or 1, "instruction": instruction})
            elif op == "remove":
                if clause.reduce and count is None:
                    raise Hole([], kind="quantity")  # "Reduce one dosa and the coffee": by how many, for the coffee?
                if event:
                    turn.ops.append({"op": "remove", "item": key, "qty": count or event["delta"],
                                     "instruction": event["instruction"]})
                else:
                    turn.ops.append({"op": "remove", "item": key, "qty": count,
                                     "instruction": clause.instruction or None})
            elif op == "set":
                if count is None:
                    raise Hole([], kind="quantity")
                turn.ops.append({"op": "set", "item": key, "qty": count, "instruction": None})
            elif op == "modify":
                turn.ops.append({"op": "modify", "item": key, "qty": count, "instruction": clause.instruction,
                                 "from": None})
            turn.touched.append(key)

    def replace(self, clause, turn):
        """"Replace X with Y", "swap X for Y", "Y instead of X", "X ki jagah Y", "X badalu Y"."""
        text = clause.text
        old, new = [], []
        connector = re.search(r" (?:with|for|by|to) ", text)
        instead_of = re.search(r" instead of ", text)
        regional = re.search(r" (?:की जगह|के बदले|ki jagah|ke badle|ಬದಲು|ಬದಲಾಗಿ|badalu|badalaagi) ", f" {text} ")
        for m in clause.mentions:
            key = next(iter(m.options)) if len(m.options) == 1 else self.resolve_generic(m.options, turn)
            if instead_of:
                (new if m.start < instead_of.start() else old).append((key, m.quantity))
            elif regional:
                (old if m.start < regional.start() else new).append((key, m.quantity))
            elif connector:
                (old if m.start < connector.start() else new).append((key, m.quantity))
            else:
                new.append((key, m.quantity))
        if not new:
            raise Hole([], kind="unparsed")
        if not old:
            source = Clause(text=clause.text, reference=clause.reference or "one")
            old = [(key, None) for key, _, _ in self.implicit(source, turn, "remove")]
        for key, count in old:
            # "Remove the paneer tikka and replace it with a dosa": it is already being removed.
            if not any(op["op"] == "remove" and op["item"] == key for op in turn.ops):
                turn.ops.append({"op": "remove", "item": key, "qty": count, "instruction": None, "replace": True})
            turn.touched.append(key)
        for key, count in new:
            turn.ops.append({"op": "add", "item": key, "qty": count, "instruction": clause.instruction,
                             "replacing": [k for k, _ in old]})
            turn.touched.append(key)

    def revise(self, clause, turn):
        """Apply a correction to the plan so that only the final intent is executed."""
        if clause.instead_of and clause.mentions:
            return self.correct_dish(clause, turn)
        last = turn.ops[-1] if turn.ops else None
        if last is None:
            return self.revise_committed(clause, turn)
        if clause.op == "remove" and not clause.mentions and clause.leftover:
            # "Add a dal tadka and two naans, actually no more dal": the unnamed dish is one planned in this turn
            # ("dal" is a word of "Dal Tadka"): withdraw that addition, never the line already in the cart. A word
            # that names no planned dish is not guessed at.
            words = set(clause.leftover)
            planned = [op for op in turn.ops if op["op"] == "add" and words & {
                w for name in (*self.items[op["item"]]["names"].values(), *self.items[op["item"]].get("aliases", ()))
                for w in normalize(name).split()}]
            if len(planned) == 1:
                turn.ops.remove(planned[0])
                return None
            raise Hole([], kind="unparsed")
        if clause.op == "remove" and clause.mentions:
            # "Actually, remove the paneer tikka": cancel the planned addition rather than the cart's.
            for key, count, _ in self.targets(clause, turn, "remove"):
                planned = [op for op in turn.ops if op["op"] == "add" and op["item"] == key]
                if not planned:
                    turn.ops.append({"op": "remove", "item": key, "qty": count, "instruction": None})
                    continue
                for op in reversed(planned):
                    take = op["qty"] if count is None else min(count, op["qty"])
                    op["qty"] -= take
                    count = None if count is None else count - take
                    if count == 0:
                        break
                turn.ops = [op for op in turn.ops if not (op["op"] == "add" and op["qty"] == 0)]
            return None
        if clause.op == "replace" or (clause.mentions and clause.op in {None, "add", "set"}
                                       and not any(key in {op["item"] for op in turn.ops}
                                                   for m in clause.mentions for key in m.options)):
            if clause.op == "replace":
                return self.replace(clause, turn)
            # "Two masala dosas -- no, rava dosas": the dish itself is what is being corrected. "A veg biryani and a
            # lime soda, sorry, I meant chicken biryani" corrects the planned dish of the same kind, not the last one.
            key, count, _ = self.targets(clause, turn, "add")[0]
            kin = [op for op in turn.ops if op["op"] == "add" and family(op["item"]) & family(key)]
            last = kin[0] if len(kin) == 1 else last
            last["item"] = key
            if count is not None or clause.quantity is not None:
                last["qty"] = count if count is not None else clause.quantity
            if clause.instruction:
                last["instruction"] = clause.instruction
            turn.touched.append(key)
            return None
        if clause.mentions:
            # "Add two coffees and a dosa, actually three coffees": revise that dish's planned quantity.
            for key, count, _ in self.targets(clause, turn, "add"):
                target = next((op for op in reversed(turn.ops) if op["item"] == key), None)
                count = count if count is not None else clause.quantity
                if target is None:
                    op = clause.op or "add"
                    if op == "set" and key not in self.in_cart:
                        # "...one chicken biryani, actually make it two chicken biryani and one kesari bath": against the
                        # evolving plan a dish neither planned nor in the cart goes from nothing to that total, which is
                        # an addition. A dish already in the cart keeps the absolute meaning (its total becomes N).
                        op = "add"
                    turn.ops.append({"op": op, "item": key, "qty": count or 1, "instruction": clause.instruction})
                    continue
                if count is not None:
                    target["qty"] = count
                if clause.instruction:
                    target["instruction"] = clause.instruction
            return None
        if clause.op in {"add"} and not clause.quantity and not clause.instruction:
            return self.extend(clause, turn)
        changed = False
        if clause.plain and last["op"] in {"add", "modify"} and not clause.mentions:
            if last["op"] == "add":
                last["instruction"] = ""
            else:
                turn.ops.remove(last)
            return None
        if clause.quantity is not None:
            if last["op"] == "modify":
                last["qty"] = clause.quantity
            else:
                last["qty"] = clause.quantity
            changed = True
        if clause.instruction:
            if last["op"] in {"add", "modify"}:
                last["instruction"] = clause.instruction
                changed = True
        if not changed:
            if clause.op in {"add", "remove", "modify", "set"}:
                return self.extend(clause, turn)
            raise Hole([], kind="unparsed")
        return None

    def keep_count(self, clause, turn):
        """"Keep one masala dosa": the named dish ends at that count (asked first), anything else is untouched."""
        for m in clause.mentions:
            key = next(iter(m.options)) if len(m.options) == 1 else self.resolve_generic(m.options, turn, "set", clause)
            wanted = m.quantity if m.quantity is not None else clause.quantity
            have = sum(l["quantity"] for l in self.lines if l["item_id"] == key)
            if clause.add_too:
                # "Actually add keep one masala dosa": add another, or keep what is there? One question, no change.
                raise Hole([key], kind="add_or_keep", ops=[{"op": "add", "item": key, "qty": wanted or 1,
                                                             "instruction": ""}])
            if wanted is None or wanted == have:
                turn.keep = True
                turn.touched.append(key)
                continue
            op = ({"op": "add", "item": key, "qty": wanted, "instruction": ""} if not have
                  else {"op": "set", "item": key, "qty": wanted, "instruction": None})
            raise Hole([key], kind="keep_offer", ops=[op])

    def retain(self, clause, turn):
        """"Remove the rava dosa -- actually no, keep it": drop the planned change to that dish; nothing else moves."""
        if not clause.correction:
            raise Hole([], kind="unparsed")
        keys = [key for key, _, _ in self.targets(clause, turn, "remove")] if clause.mentions else turn.touched[-1:]
        if not keys:
            raise Hole([], kind="unparsed")
        if clause.status_quo:
            # "Add one more veg biryani, no, leave it as it is": the dish stays as it was; nothing planned for it runs.
            turn.ops = [op for op in turn.ops if op["item"] not in keys]
            return
        if any(op["item"] in keys and op["op"] == "add" for op in turn.ops) and not any(
                op["item"] in keys and op["op"] in {"remove", "set", "modify"} for op in turn.ops):
            raise Hole([], kind="unparsed")  # "Add a coffee, no, keep it": keep the addition, or keep things as they were?
        turn.ops = [op for op in turn.ops if not (op["item"] in keys and op["op"] in {"remove", "set", "modify"})]

    def undo(self, clause, turn):
        """"Forget that last change": the previous turn's change, withdrawn line by line. Earlier in the same request
        it withdraws what this request planned so far. Nothing recorded: ask."""
        if turn.ops:
            turn.ops = []
            return
        recent = [e for e in self.memory["events"] if e["turn"] == self.memory["turn"]]
        present = mem.lines_key(self.lines)
        if not recent:
            raise Hole([], kind="unparsed")
        for event in reversed(recent):
            key, instruction, delta = event["item"], event["instruction"], event["delta"]
            if delta > 0:
                if present.get((key, instruction), 0) < delta:
                    raise Hole([], kind="unparsed")  # Changed again since: undoing could remove someone else's.
                turn.ops.append({"op": "remove", "item": key, "qty": delta, "instruction": instruction})
            elif delta < 0:
                turn.ops.append({"op": "add", "item": key, "qty": -delta, "instruction": instruction})
            turn.touched.append(key)

    def correct_dish(self, clause, turn):
        """"I meant plain dosa, not masala dosa": the dish named after "not" becomes the other one -- in this request's
        plan, else the servings the previous turn added, else (nothing to correct) it is a plain order of the new dish."""
        new, _, _ = self.targets(clause, turn, "add")[0]
        count = clause.mentions[0].quantity
        for old in clause.instead_of:
            planned = [op for op in turn.ops if op["op"] == "add" and op["item"] == old]
            if planned:
                for op in planned:
                    op["item"] = new
                    op["qty"] = count or op["qty"]
                turn.touched.append(new)
                return
            event = next((e for e in reversed(self.memory["events"]) if e["turn"] == self.memory["turn"]
                          and e["item"] == old and e["delta"] > 0), None)
            if event:
                turn.ops.append({"op": "remove", "item": old, "qty": event["delta"], "instruction": event["instruction"],
                                 "replace": True})
                turn.ops.append({"op": "add", "item": new, "qty": count or event["delta"],
                                 "instruction": event["instruction"], "replacing": [old]})
                turn.touched.extend([old, new])
                return
            if old in self.in_cart and len(turn.ops) == 0:
                # "Not veg biryani, I wanted chicken biryani" about a dish ordered earlier: most likely a swap, but it
                # could be "add the other one too". Read the swap back as a question; "yes" makes it. The new dish
                # takes the servings of the old one unless a count was said ("replace the coffees": both of them).
                servings = sum(l["quantity"] for l in self.lines if l["item_id"] == old)
                raise Hole([], kind="replace_offer", ops=[
                    {"op": "remove", "item": old, "qty": None, "instruction": None, "replace": True},
                    {"op": "add", "item": new, "qty": count or servings or 1, "instruction": clause.instruction or "",
                     "replacing": [old]}])
            if old in self.in_cart:
                raise Hole([], kind="unparsed")  # Ordered earlier, not just now: replace it, or add the other one too?
        if len(turn.ops) == 0 and new == next(iter(clause.instead_of), None):
            raise Hole([], kind="unparsed")
        placed = [old for old in clause.instead_of if old in self.placed]
        if placed and len(turn.ops) == 0:
            # The dish being corrected away was already placed: a placed order changes only through the staff-bounded
            # cancellation flow. Say so, and ask before adding the dish that was meant (it would be charged as well).
            raise Hole([], kind="placed_swap", ops=[
                {"op": "add", "item": new, "qty": count or self.placed[placed[0]], "instruction": clause.instruction or "",
                 "replacing_placed": placed[0]}])
        if new in self.in_cart and len(turn.ops) == 0 and not count:
            # "I said plain dosa, not rava dosa" when the order already has the plain dosa and no rava dosa: nothing
            # was wrong, so nothing is added twice.
            raise Hole([], kind="swap_already", ops=[{"op": "add", "item": new, "replacing_placed": clause.instead_of[0]}])
        turn.ops.append({"op": "add", "item": new, "qty": count or 1, "instruction": clause.instruction})
        turn.touched.append(new)

    def revise_committed(self, clause, turn):
        """A correction of the previous turn ("actually, make that three" after "add two coffees")."""
        recent = [e for e in self.memory["events"] if e["turn"] == self.memory["turn"]]
        additions = [e for e in recent if e["delta"] > 0]
        present = mem.lines_key(self.lines)
        if clause.mentions or clause.op in {"remove", "replace"} or not additions:
            if clause.op in {"add", "remove", "set", "modify", "replace"}:
                return self.extend(clause, turn)
            if clause.mentions and additions:
                event = additions[-1]
                key, count, _ = self.targets(clause, turn, "add")[0]
                turn.ops.append({"op": "remove", "item": event["item"], "qty": event["delta"],
                                 "instruction": event["instruction"]})
                turn.ops.append({"op": "add", "item": key, "qty": count or clause.quantity or event["delta"],
                                 "instruction": clause.instruction or event["instruction"]})
                turn.touched.append(key)
                return None
            raise Hole([], kind="unparsed")
        event = additions[-1]
        line_qty = present.get((event["item"], event["instruction"]), 0)
        if clause.quantity is not None and not clause.instruction:
            moved = [e for e in recent if e["item"] == event["item"] and e["delta"] < 0]
            if moved:  # The previous turn moved items between preparations: correct how many moved.
                turn.ops.append({"op": "modify", "item": event["item"], "qty": clause.quantity - event["delta"],
                                 "instruction": event["instruction"], "from": moved[-1]["instruction"],
                                 "adjust": True})
            else:
                turn.ops.append({"op": "set", "item": event["item"], "instruction": event["instruction"],
                                 "qty": line_qty - event["delta"] + clause.quantity})
            turn.touched.append(event["item"])
            return None
        if clause.instruction:
            turn.ops.append({"op": "modify", "item": event["item"], "qty": event["delta"],
                             "instruction": clause.instruction, "from": event["instruction"]})
            turn.touched.append(event["item"])
            return None
        raise Hole([], kind="unparsed")

    def inherited(self, key):
        """Preparation for "another coffee": the single existing line's, else plain, else the most recent."""
        lines = [l for l in self.lines if l["item_id"] == key]
        if len(lines) == 1:
            return lines[0]["instruction"]
        if not lines or any(not l["instruction"] for l in lines):
            return ""
        recent = next((e for e in reversed(self.memory["events"]) if e["item"] == key and e["delta"] > 0), None)
        return recent["instruction"] if recent else lines[-1]["instruction"]


# --------------------------------------------------------------------------- execution

def select_line(lines, key, instruction, memory, single=True):
    candidates = [l for l in lines if l["item_id"] == key]
    if instruction is not None:
        candidates = [l for l in candidates if l["instruction"] == instruction]
    if not candidates:
        raise OrderProblem("missing_line")
    if not single or len(candidates) == 1:
        return candidates
    # Two preparations of the same dish ("plain" and "no sugar"): ask by voice rather than guess.
    raise LineChoice(key, [l["instruction"] for l in candidates])


def keep_other_notes(item, current, wanted):
    """A line with several notes or dietary flags (docs/DIETARY_INTELLIGENCE.md): "make it less spicy" adds to its other
    notes instead of replacing them, and "make it plain" keeps what the customer's declared restrictions require (an
    intolerance or allergy note is never dropped by a spice change). Lines with one ordinary option are unchanged."""
    from . import notes
    from .dietary import required_notes
    tokens = notes.split(current)
    if wanted and "|" not in wanted:
        # "One masala dosa with extra chutney" then "make it extra spicy too": the chutney stays. A note of the same
        # kind still replaces the old one ("mild" -> "extra spicy", notes.EXCLUSIVE). Found by the fresh final set
        # (p-04, 2026-12-13); f479c6a replaced the whole instruction, because a line could hold only one note then.
        return notes.merge(current, [wanted])
    if len(tokens) <= 1 and not any(notes.is_flag(t) or notes.code_of(t) not in STABLE for t in tokens):
        return wanted
    if not wanted:
        keep = [t for t in tokens if notes.is_flag(t) or t in required_notes(item)]
        return notes.join(keep)
    return wanted


def execute(db, sid, ops, items, memory):
    removed = {}
    for op in ops:
        lines = cart(db, sid)["items"]
        item = items[op["item"]]
        count = op.get("qty")
        if count is not None and not 1 <= count <= 20 and not op.get("adjust"):
            raise OrderProblem("quantity")
        if op["op"] == "add":
            if count is None:
                count = sum(removed.get(k, 0) for k in op.get("replacing", ())) or 1
            add(db, sid, item, count, op["instruction"])
        elif op["op"] == "remove":
            targets = select_line(lines, op["item"], op["instruction"], memory, single=count is not None)
            if count is None:
                for line in targets:
                    set_line(db, sid, line["item_id"], 0, line["unit_price_paise"], line["instruction"])
                removed[op["item"]] = sum(l["quantity"] for l in targets)
            else:
                line = targets[0]
                if count > line["quantity"]:
                    raise OrderProblem("quantity")
                set_line(db, sid, line["item_id"], line["quantity"] - count, line["unit_price_paise"], line["instruction"])
                removed[op["item"]] = count
        elif op["op"] == "set":
            line = select_line(lines, op["item"], op["instruction"], memory)[0]
            if not item["available"] and count > line["quantity"]:
                raise OrderProblem("unavailable")
            set_line(db, sid, line["item_id"], count, line["unit_price_paise"], line["instruction"])
        elif op["op"] == "modify":
            instruction = stored_preparation(item, op["instruction"])
            if not item["available"]:
                raise OrderProblem("unavailable")
            if op.get("adjust"):
                source, destination = (op["from"], instruction) if count >= 0 else (instruction, op["from"])
                count = abs(count)
                if count == 0:
                    continue
            else:
                source, destination = op.get("from"), instruction
            candidates = [l for l in lines if l["item_id"] == op["item"] and l["instruction"] != destination]
            if source is not None:
                candidates = [l for l in candidates if l["instruction"] == source]
            if not candidates:
                if any(l["item_id"] == op["item"] for l in lines):
                    continue  # Already prepared that way.
                raise OrderProblem("missing_line")
            line = next((l for l in candidates if not l["instruction"]), None) if len(candidates) > 1 else candidates[0]
            if line is None:
                raise OrderProblem("ambiguous_line")
            moving = line["quantity"] if count is None else count
            if moving > line["quantity"] or moving < 1:
                raise OrderProblem("quantity")
            if not op.get("exact"):
                destination = keep_other_notes(item, line["instruction"], destination)
            if destination == line["instruction"]:
                continue
            set_line(db, sid, line["item_id"], line["quantity"] - moving, line["unit_price_paise"], line["instruction"])
            existing = next((l for l in lines if l["item_id"] == op["item"] and l["instruction"] == destination), None)
            set_line(db, sid, line["item_id"], moving + (existing["quantity"] if existing else 0),
                     line["unit_price_paise"], destination)


# --------------------------------------------------------------------------- replies

def join(parts, language):
    if len(parts) <= 1:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} {message(language, 'and')} {parts[-1]}"


def describe_changes(before, after, ops, items, language, money):
    old, new = mem.lines_key(before), mem.lines_key(after)
    order = list(dict.fromkeys([op["item"] for op in ops]))
    set_items = {op["item"] for op in ops if op["op"] == "set"}
    label = lambda key, **data: message(language, key, **data)
    name = lambda key: items[key]["names"][language]
    added, removed, fragments = [], [], []
    for key in order:
        keys = [k for k in dict.fromkeys([*old, *new]) if k[0] == key]
        was, now = sum(old.get(k, 0) for k in keys), sum(new.get(k, 0) for k in keys)
        deltas = {k[1]: new.get(k, 0) - old.get(k, 0) for k in keys if new.get(k, 0) != old.get(k, 0)}
        if not deltas:
            continue
        if key in set_items and len(deltas) == 1:
            fragments.append(label("chg_set", item=name(key), quantity=now))
        elif was == now:
            for instruction, delta in deltas.items():
                if delta > 0:
                    fragments.append(label("chg_modified", items=spoken.line(delta, items[key], language),
                                           instruction=preparation(language, instruction)))
        elif now > was:
            gained = [(i, d) for i, d in deltas.items() if d > 0]
            special = [(i, d) for i, d in gained if i]
            if len(gained) == 1 and special:
                added.append(spoken.line(now - was, items[key], language, special[0][0],
                                         preparation(language, special[0][0])))
            elif special:  # "3 × Filter Coffee (1 with no sugar)" / "three filter coffees, one with no sugar"
                plain = spoken.line(now - was, items[key], language)
                display = plain + " (" + ", ".join(f"{d} {preparation(language, i)}" for i, d in special) + ")"
                said = spoken.speech_for(plain) + ", " + ", ".join(
                    f"{spoken.number(d, language)} {spoken.preparation(i, language, preparation(language, i))}"
                    for i, d in special)
                added.append(spoken._record(display, said))
            else:
                added.append(spoken.line(now - was, items[key], language))
        elif now == 0:
            removed.append(name(key))
        else:
            lost = [i for i, d in deltas.items() if d < 0]
            single = len(lost) == 1 and len(keys) > 1
            removed.append(spoken.line(was - now, items[key], language, lost[0] if single else "",
                                       preparation(language, lost[0]) if single else ""))
    if removed:
        fragments.insert(0, label("chg_removed", items=spoken_join(removed, language)))
    if added:
        fragments.append(label("chg_added", items=spoken_join(added, language)))
    return fragments


# --------------------------------------------------------------------------- entry point

@dataclass
class Outcome:
    intent: str
    reply: str
    state: str
    references: list = field(default_factory=list)
    ops: list = field(default_factory=list)

    def steps(self):
        """The committed plan in the same shape as the simple parser's compound ``steps``."""
        operation = {"add": "ADD_ITEM", "remove": "REMOVE_ITEM", "set": "CHANGE_QUANTITY", "modify": "MODIFY_ITEM"}
        return [{"operation": operation[op["op"]], "instruction": op.get("instruction") or "",
                 "references": [{"item_id": op["item"], "quantity": op.get("qty")}]} for op in self.ops]


PARTY_ONLY = re.compile(r"^(?:so |ok |okay |hi |hello )?(?:there are |there re |we are |we re |it s |its |table for |"
                        r"for )?(?:the |all )?(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten) "
                        r"(?:of us|people|persons|guests|adults)$|^(?:we are|we re) (?:\d{1,2}|two|three|four|five|six|"
                        r"seven|eight|nine|ten)(?: people| of us)?$")


def worth_planning(clauses, planner):
    """Only take a turn when this layer adds something the simple parser cannot do safely."""
    if len(clauses) > MAX_CLAUSES or any(c.query for c in clauses):
        return False
    actionable = [c for c in clauses if c.op or c.mentions or c.correction]
    if not actionable or any(c.op is None and not c.mentions and not c.correction for c in clauses):
        return False
    if len(clauses) > 1 or any(c.correction or c.op in {"replace", "keep", "keep_count"} for c in clauses):
        return True
    clause = clauses[0]
    if clause.op in {"add", "remove"} and (RELATIVE_BY.search(clause.text) or clause.reduce):
        return True  # "Reduce the dosas by two", "reduce one dosa": the simple parser reads the amount as the new total.
    if (clause.op in {"remove", "set", "modify"} and not clause.mentions and clause.reference is None
            and clause.leftover and set(clause.leftover) <= GENERIC_DISH):
        return True  # "Remove one item": ask which one unless the cart has a single dish.
    if clause.another or clause.reference in {"last", "group", "one"} and not clause.mentions:
        return True
    if clause.op in {"remove", "set"} and clause.mentions:
        named = [next(iter(m.options)) for m in clause.mentions if len(m.options) == 1]
        lines = [l["item_id"] for l in planner.lines]
        # "Remove the coffee without sugar", or a dish that is in the cart in two preparations.
        if (clause.op == "remove" and clause.instruction) or any(lines.count(key) > 1 for key in named):
            return True
    if clause.op is not None and not clause.mentions and clause.reference is None and planner.memory["focus"]:
        return clause.op in {"add", "modify"} and (clause.quantity is not None or bool(clause.instruction))
    generic = [m for m in clause.mentions if len(m.options) > 1]
    # The simple parser already narrows "the dosa" to the cart for remove/modify/set; only an *add* of a
    # generic name ("one more dosa") needs conversation memory to avoid a needless "which dosa?".
    if generic and clause.op == "add":
        known = set(planner.in_cart) | set(planner.memory["focus"])
        return all(len(m.options & known) == 1 for m in generic)
    return False


def verb_tail(text):
    """True when nothing but operation words / fillers remain ("दे दो", "add karo", "please")."""
    for key in ("add", "remove", "add_soft", "quantity", "set_cue", "another"):
        for phrase in sorted(VOCABULARY[key], key=len, reverse=True):
            text = re.sub(rf"(?:^| ){re.escape(phrase)}(?= |$)", " ", f" {text} ")
    return not [w for w in text.split() if w not in {"please", "a", "an", "the", "one", "ek", "एक", "ಒಂದು"}]


def unmatched_part(clause):
    """A conjunction that introduces something we could not match ("1 idli & 1 pizza"): never act on part."""
    start = 0
    parts = []
    for match in clause_breaks(clause.text):
        parts.append((start, match.start()))
        start = match.end()
    parts.append((start, len(clause.text)))
    if len(parts) == 1:
        return False
    return any(not any(m.start < b and m.end > a for m in clause.mentions) and not verb_tail(clause.text[a:b])
               for a, b in parts)


def understood_fully(raw, items):
    """Does the deterministic reading account for every part of the request? Every clause is an operation, a list
    continuing one, or a correction of one; no clause is a question or a refusal, and no word is left that is not a
    dish, a number, an operation, a reference or a filler. Only then does the planner's reading outrank a hosted
    model's contradicting one (conversation.use_insight)."""
    clauses = merge_cues([interpret(segment, items) for segment in segments(raw)])
    if not clauses or len(clauses) > MAX_CLAUSES:
        return False
    for clause in clauses:
        if clause.query or clause.refusal:
            return False
        if clause.op is None and not clause.mentions and not clause.correction:
            return False
        split = {"take", "get", "knock", "out", "off", "away"} if SPLIT_REMOVAL.search(clause.text) else set()
        if clause.leftover and not set(clause.leftover) <= GENERIC_DISH | INTERJECTIONS | split:
            return False
    return True


def exclusion_plan(raw, items, before):
    """"Remove everything except the coffee" / "keep everything except the vada": ops for the cart, or None when the
    words are not exactly that. Every excepted dish must be in the cart; one "except" per request."""
    text = normalize(raw)
    marker = EXCEPT.search(text)
    if not marker or len(EXCEPT.findall(text)) > 1 or not EVERYTHING.search(text):
        return None
    hits, ambiguous = matches(text, items, False)
    if ambiguous or not hits:
        return None
    named = list(dict.fromkeys(key for *_, key in hits))
    held = list(dict.fromkeys(l["item_id"] for l in before))
    if any(key not in held for key in named):
        return None
    words = f" {text} "
    keep = bool(KEEP_VERB.search(text)) and not has(text, "remove")
    remove = has(text, "remove") or bool(SPLIT_REMOVAL.search(text)) or has(text, "clear") or bool(
        re.search(r" (?:take|get rid of|cancel|drop|delete|clear)(?= )", words))
    if keep == remove:
        return None
    targets = named if keep else [key for key in held if key not in named]
    return [{"op": "remove", "item": key, "qty": None, "instruction": None} for key in targets]


def stage_one_failed(intent, problem):
    """Stage 1 did not read a cart edit at all, or read one and could not ground it."""
    return intent not in {"ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM"} or problem in {
        "unknown_item", "unknown"}


def self_corrected(raw, items):
    """Does the customer correct themselves within this turn ("..., actually just one coffee", "..., no, keep it")?"""
    return any(c.correction or c.op == "retain" for c in merge_cues([interpret(s, items) for s in segments(raw)]))


def merge_cues(clauses):
    """"Two coffees, no wait, three": a clause that is only a revision cue marks the next one. A clause of nothing but
    hesitation ("oh") is dropped; "..., I meant plain dosa, not masala dosa" joins its "not" clause."""
    merged, carry, hesitated, refused = [], False, False, None
    for clause in clauses:
        if (clause.op is None and len(clause.mentions) >= 2 and len(clause.mentions[-1].options) == 1
                and clause.text[:clause.mentions[-1].start].split()[-1:] == ["not"]
                and all(len(m.options) == 1 for m in clause.mentions)
                and set(clause.leftover) <= CLAIM_WORDS):
            # "I said plain dosa not rava dosa" / "plain dosa not rava dosa" in one breath: the dish after "not" is the
            # one being corrected away; the rest is what was meant (Planner.correct_dish).
            refused_key = clause.mentions[-1].options
            clause.mentions = clause.mentions[:-1]
            clause.correction, clause.instead_of, clause.leftover = True, tuple(refused_key), ()
            clause.query = clause.refusal = False
        if not clause.text:
            carry = carry or clause.correction
            continue
        if (not clause.op and not clause.mentions and not clause.correction
                and set(clause.text.split()) <= INTERJECTIONS):
            hesitated = True
            continue
        if (merged and merged[-1].mentions and clause.mentions and not clause.op
                and (merged[-1].correction or (merged[-1].op is None and not merged[-1].query
                                               and set(merged[-1].leftover) <= CLAIM_WORDS
                                               and all(len(m.options) == 1 for m in merged[-1].mentions)))
                and NOT_THIS.search(clause.text) and all(len(m.options) == 1 for m in clause.mentions)
                and not set(clause.text.split()[1:]) - {w for m in clause.mentions
                                                        for w in clause.text[m.start:m.end].split()} - {"the", "a", "an"}):
            # "I meant plain dosa, not masala dosa" / "I said plain dosa, not rava dosa" / "plain dosa, not rava dosa".
            merged[-1].instead_of = tuple(key for m in clause.mentions for key in m.options)
            merged[-1].correction, merged[-1].leftover = True, ()
            continue
        if (not merged and clause.mentions and not clause.op and NOT_THIS.search(clause.text)
                and all(len(m.options) == 1 for m in clause.mentions)):
            # "Not veg biryani, I wanted chicken biryani": the dish that was wrong comes first; the next clause names
            # the one meant (dialogue.Planner.correct_dish). Held until that clause arrives.
            refused = clause
            continue
        if refused is not None:
            if clause.mentions and not clause.op and set(clause.leftover) <= {"wanted", "want", "meant", "asked",
                                                                                "for", "ordered", "said"}:
                clause.correction, clause.instead_of = True, tuple(k for m in refused.mentions for k in m.options)
                clause.leftover = ()
                refused = None
            else:
                merged.append(refused)
                refused = None
        if (hesitated and clause.mentions and not clause.op
                and {k for m in clause.mentions for k in m.options}
                & {k for c in merged for m in c.mentions for k in m.options}):
            # "Two lime sodas, er, one lime soda": after a hesitation, the same dish said again is a self-repair.
            clause.correction = True
        hesitated = False
        if carry:
            clause.correction = True
            carry = False
        merged.append(clause)
    if refused is not None:
        merged.append(refused)
    return merged


def handle(db, sid, raw, language, items, before, context, memory, money, pending=None, legacy_intent=None):
    """Plan and execute a contextual cart request, or return None to defer to the simple parser."""
    planner = Planner(items, before["items"], memory, context, language)
    planner.placed = {row[0]: row[1] for row in db.execute(
        """SELECT oi.item_id, SUM(oi.quantity) FROM orders o JOIN order_items oi ON oi.order_id=o.id
        WHERE o.session_id=? AND o.status != 'CANCELLED' GROUP BY oi.item_id""", (sid,))}
    label = lambda key, **data: message(language, key, **data)
    if pending and pending.get("line_options") is not None:
        text = normalize(raw)
        pick = "" if has(text, "plain_choice") else instruction_of(text)
        if not pick and not has(text, "plain_choice"):
            pick = None
        if pick is None or pick not in pending["line_options"]:
            return None
        ops = [{**op, "instruction": pick} if op.get("instruction") == LINE_PLACEHOLDER else dict(op)
               for op in pending["plan"]]
        return commit(db, sid, ops, items, before, memory, language, money, pending.get("keep", False), context)
    if pending and pending.get("plan") is not None:
        choice = choose(raw, pending["ids"], items)
        if choice is None:
            return None
        ops = [dict(op) for op in pending["plan"]]
        hole = pending["hole"]
        for op in ops:
            if op.get("item") == hole:
                op["item"] = choice
            if hole in op.get("replacing", ()):
                op["replacing"] = [choice if key == hole else key for key in op["replacing"]]
        if any(op["op"] == "add" and op["item"] == choice and op.get("replacing") == [choice] for op in ops):
            return Outcome("ADD_ITEM", label("already_that", item=items[choice]["names"][language]),
                           resting_state(before["items"]))
        return commit(db, sid, ops, items, before, memory, language, money, pending.get("keep", False), context)
    text = normalize(raw)
    if not text or text in VOCABULARY["confirm"] or text in VOCABULARY["cancel"]:
        return None
    from .multilingual import cancel_order_words
    if cancel_order_words(raw) and not matches(text, items, False)[0]:
        return None  # "Oh wait, cancel my order": a placed order is cancelled only by the staff-bounded flow.
    swapped = substitute(raw, language, items, before["items"], memory, context)
    if swapped is not None:
        kind, options, *ops = swapped
        if kind == "ops":
            return commit(db, sid, options, items, before, memory, language, money, False, context)
        if kind == "offer":
            import time as clock
            plan = [{**op, "qty": op["qty"] or sum(l["quantity"] for l in before["items"] if l["item_id"] == options[0])
                     } if op["op"] == "add" else op for op in ops[0]]
            context["offer"] = {"ops": plan, "kind": "edit", "at": clock.time(), "version": before["version"]}
            return Outcome("UNKNOWN_INTENT", label("offer_replace", old=items[options[0]]["names"][language],
                                                   new=items[plan[1]["item"]]["names"][language]),
                           resting_state(before["items"]))
        names = engine_names([items[key]["names"][language] for key in options if key in items], language, "or")
        if kind == "ask" and ops and ops[0]:
            new = next(op["item"] for op in ops[0] if op["op"] == "add")
            context["clarify"] = {"ids": list(options), "intent": "REMOVE_ITEM", "instruction": "", "references": [],
                                  "quantity": None, "needs_quantity": False, "plan": ops[0], "hole": SWAP_HOLE,
                                  "keep": False}
            return Outcome("REMOVE_ITEM", label("which_replace", item=items[new]["names"][language], items=names),
                           "CLARIFICATION_REQUIRED")
        if options:
            return Outcome("UNKNOWN_INTENT", label("which_reference", items=names), resting_state(before["items"]))
    excluded = exclusion_plan(raw, items, before["items"])
    if excluded is not None:
        if not excluded:
            return Outcome("VIEW_CART", label("no_net_change", total=money(before["total_paise"])),
                           resting_state(before["items"]))
        return commit(db, sid, excluded, items, before, memory, language, money, False, context)
    if EXCEPT.search(normalize(raw)) and EVERYTHING.search(normalize(raw)):
        # "Everything except ..." that could not be read exactly (a dish not in the cart, an unclear verb): never a
        # partial change, never a whole-cart clear.
        return Outcome("UNKNOWN_INTENT", label("correction_unclear"), resting_state(before["items"]))
    clauses = merge_cues([interpret(segment, items) for segment in segments(raw)])
    if len(clauses) > 1:
        # "There are four of us, two chicken biryani and ...": a clause that only says how many are at the table
        # is context (recommend.extract keeps the party size), not a request the planner must refuse to plan.
        party = [c for c in clauses if c.op is None and not c.mentions and not c.correction and not c.query
                 and PARTY_ONLY.match(c.text.strip())]
        if party and len(party) < len(clauses):
            clauses = [c for c in clauses if c not in party]
    if not clauses:
        return None
    refusals = [c for c in clauses if c.refusal and c.mentions]
    set_aside = bool(refusals) and len(refusals) < len(clauses)
    if set_aside:
        # "No coffee for me, just one masala chai": the refusal changes nothing; plan the rest. If the same dish is
        # both refused and asked for, defer (Stage 1 asks) rather than guess.
        refused = {key for c in refusals for m in c.mentions for key in m.options}
        clauses = [c for c in clauses if not c.refusal]
        if any(set(m.options) & refused for c in clauses for m in c.mentions) or any(c.query for c in clauses):
            return None
    if any(unmatched_part(c) for c in clauses):
        return None
    if set_aside and all(c.mentions and c.op in {"add", "set", None} for c in clauses):
        for c in clauses:
            c.op = "add" if c.op in {None, "set"} and not any(
                key in {l["item_id"] for l in before["items"]} for m in c.mentions for key in m.options) else c.op
    elif not worth_planning(clauses, planner):
        # Stage 1 owns simple single requests. Take one over only when it is unambiguously a cart edit
        # naming a dish and Stage 1 did not read it as a cart edit at all ("let me have a coffee too").
        clause = clauses[0]
        single = (len(clauses) == 1 and clause.op in {"add", "remove", "set"} and clause.mentions and not clause.query
                  and all(len(m.options) == 1 for m in clause.mentions) and legacy_intent is not None)
        legacy = legacy_intent()[0] if single else None
        # The simple parser read the opposite direction ("take one masala dosa out" as an order, "bring the chai down
        # to two" as an addition): the planner's reading of the verb decides.
        opposite = single and ((clause.op in {"remove", "set"} and legacy == "ADD_ITEM")
                               or (clause.op == "add" and legacy == "REMOVE_ITEM"))
        if not (single and (opposite or stage_one_failed(*legacy_intent()))):
            return None
    try:
        turn = planner.plan(clauses)
    except Hole as hole:
        if hole.kind == "replace_offer":
            import time as clock
            context["offer"] = {"ops": hole.ops, "kind": "edit", "at": clock.time(), "version": before["version"]}
            old, new = hole.ops[0]["item"], hole.ops[1]["item"]
            return Outcome("UNKNOWN_INTENT", label("offer_replace", old=items[old]["names"][language],
                                                   new=items[new]["names"][language]),
                           resting_state(before["items"]))
        if hole.kind in {"add_or_keep", "keep_offer"}:
            import time as clock
            from .conversation import offer_text
            context["offer"] = {"ops": hole.ops, "kind": "edit", "at": clock.time(), "version": before["version"]}
            key = hole.ops[0]["item"]
            if hole.kind == "keep_offer":
                return Outcome("UNKNOWN_INTENT", offer_text(hole.ops, items, language, before["items"]),
                               resting_state(before["items"]))
            have = sum(l["quantity"] for l in before["items"] if l["item_id"] == key)
            return Outcome("UNKNOWN_INTENT", label(
                "add_or_keep", have=spoken.counted(have, items[key], language) if have else
                f'0 × {items[key]["names"][language]}',
                more=spoken.counted(hole.ops[0]["qty"], items[key], language)), resting_state(before["items"]))
        if hole.kind == "placed_swap":
            import time as clock
            add_op = {k: v for k, v in hole.ops[0].items() if k != "replacing_placed"}
            context["offer"] = {"ops": [add_op], "kind": "edit", "at": clock.time(), "version": before["version"]}
            return Outcome("UNKNOWN_INTENT", label("placed_swap", old=items[hole.ops[0]["replacing_placed"]]["names"][language],
                                                   new=items[add_op["item"]]["names"][language]),
                           resting_state(before["items"]))
        if hole.kind == "swap_already":
            return Outcome("VIEW_CART", label("swap_already", new=items[hole.ops[0]["item"]]["names"][language],
                                              old=items[hole.ops[0]["replacing_placed"]]["names"][language]),
                           resting_state(before["items"]), [hole.ops[0]["item"]])
        if hole.kind in {"unparsed"}:
            if any(c.correction for c in clauses) and any(c.op or c.mentions for c in clauses if not c.correction):
                # The customer corrected part of a request and the correction could not be followed. The simple parser
                # cannot see corrections and would execute the uncorrected words ("remove the dosa, actually no, keep
                # it" removed the dosa), so nothing changes and the customer is asked to restate it.
                return Outcome("UNKNOWN_INTENT", label("correction_unclear"), resting_state(before["items"]))
            return None
        if hole.kind == "unmatched":
            reply = label("unknown_item") + (f" {label('plan_unchanged')}" if len(clauses) > 1 else "")
            return Outcome("ADD_ITEM", reply, resting_state(before["items"]))
        if hole.kind == "quantity":
            return Outcome("CHANGE_QUANTITY", label("clarify_quantity"), "CART_ACTIVE" if before["items"] else "BROWSING")
        options = [key for key in hole.options if key in items]
        if not options:
            return Outcome("UNKNOWN_INTENT", label("no_reference"), "CART_ACTIVE" if before["items"] else "BROWSING")
        names = engine_names([items[key]["names"][language] for key in options], language, "or")
        staged = plan_with_hole(clauses, planner, options)
        if staged is not None:
            ops, placeholder, keep = staged
            context["clarify"] = {"ids": options, "intent": "ADD_ITEM", "instruction": "", "references": [],
                                  "quantity": None, "needs_quantity": False, "plan": ops, "hole": placeholder,
                                  "keep": keep}
            reply = label("plan_clarify" if len(ops) > 1 else "clarify", items=names)
            return Outcome(INTENT[ops[0]["op"]] if ops else "ADD_ITEM", reply, "CLARIFICATION_REQUIRED")
        return Outcome("UNKNOWN_INTENT", label("which_reference", items=names),
                       "CART_ACTIVE" if before["items"] else "BROWSING")
    if not turn.ops:
        state = "CART_ACTIVE" if before["items"] else "BROWSING"
        summary = label("cart", items=summarize(before["items"], language),
                        total=money(before["total_paise"])) if before["items"] else label("empty")
        reply = label("kept", summary=summary) if turn.keep else label("no_net_change", total=money(before["total_paise"]))
        return Outcome("VIEW_CART" if turn.keep else "ADD_ITEM", reply, state, turn.touched)
    return commit(db, sid, turn.ops, items, before, memory, language, money, turn.keep, context)


def plan_with_hole(clauses, planner, options):
    """Re-plan with a placeholder dish so the whole request can wait for one answer, then run as a unit."""
    placeholder = HOLE_PLACEHOLDER
    original = planner.resolve_generic
    original_implicit = planner.implicit
    used = []

    def stand_in(opts, turn, op=None, clause=None):
        try:
            return original(opts, turn, op, clause)
        except Hole as hole:
            if used or set(hole.options) != set(options):
                raise
            used.append(True)
            return placeholder

    def implicit_stand_in(clause, turn, op):
        try:
            return original_implicit(clause, turn, op)
        except Hole as hole:
            if used or set(hole.options) != set(options):
                raise
            used.append(True)
            return [(placeholder, None, None)]

    planner.resolve_generic, planner.implicit = stand_in, implicit_stand_in
    try:
        turn = planner.plan([Clause(**{**c.__dict__, "mentions": [Mention(set(m.options), m.quantity, m.start, m.end)
                                                                  for m in c.mentions]}) for c in clauses])
    except Hole:
        return None
    finally:
        planner.resolve_generic, planner.implicit = original, original_implicit
    if not used or any(op["op"] == "set" and op["item"] == placeholder for op in turn.ops):
        return None
    return turn.ops, placeholder, turn.keep


def summarize(lines, language):
    return spoken.listing([spoken.line(l["quantity"], {"id": l["item_id"], "names": l["names"]}, language,
                                       l["instruction"], message(language, l["instruction"]) if l["instruction"] else "")
                           for l in lines], language)


def resulting_lines(before, after, ops):
    """Committed lines worth restating after a change: every dish the plan touched that is still in the cart, when
    the change alone does not already say its final count (a relative change to a dish that was there before, or
    several dishes changed in one turn). Empty when the reply is already unambiguous."""
    touched = list(dict.fromkeys(op["item"] for op in ops))
    had = {key for key in touched if any(l["item_id"] == key for l in before)}
    relative = any(op["op"] in {"add", "remove"} and op["item"] in had and not op.get("replace") and not op.get("replacing")
                   for op in ops)
    if not relative and len(touched) < 2:
        return []
    if not relative and all(op["op"] == "set" or op.get("replace") or op.get("replacing") for op in ops):
        return []
    return [l for key in touched for l in after if l["item_id"] == key]


def spoken_join(parts, language):
    """``join`` for the screen, recording the spoken list ("two dosas and one coffee") for speech."""
    display = join(parts, language)
    if len(parts) > 1:
        said = [spoken.speech_for(p) for p in parts]
        spoken._record(display, f"{', '.join(said[:-1])} {message(language, 'and')} {said[-1]}")
    return display


def resting_state(lines):
    return "CART_ACTIVE" if lines else "BROWSING"


LINE_PLACEHOLDER = "pending-line"


def preparation(language, instruction):
    """How a preparation reads after a dish name: "plain", "less spicy", "with no sugar"."""
    if not instruction:
        return message(language, "plain")
    return message(language, f"with_{instruction}") if instruction in {"no_onion", "no_sugar"} else message(language, instruction)


def commit(db, sid, ops, items, before, memory, language, money, keep=False, context=None):
    """Validate and execute the whole plan atomically; describe exactly what was committed."""
    from .advice import alternative  # Local import: advice depends on the same menu helpers.

    label = lambda key, **data: message(language, key, **data)
    intent = INTENT[ops[0]["op"]]
    if any(op["item"] not in items for op in ops):
        return Outcome(intent, label("unknown_item"), resting_state(before["items"]))
    db.execute("SAVEPOINT dialogue_plan")
    try:
        execute(db, sid, ops, items, memory)
    except LineChoice as exc:
        db.execute("ROLLBACK TO dialogue_plan")
        db.execute("RELEASE dialogue_plan")
        for op in ops:
            if op["item"] == exc.item and op.get("instruction") is None and op["op"] in {"remove", "set"}:
                op["instruction"] = LINE_PLACEHOLDER
        if context is not None:
            context["clarify"] = {"ids": [exc.item], "intent": intent, "instruction": "", "references": [],
                                  "quantity": None, "needs_quantity": False, "plan": ops, "hole": None,
                                  "line_options": exc.instructions, "keep": keep}
        name = items[exc.item]["names"][language]
        options = join([f"{name} ({preparation(language, i)})" for i in exc.instructions], language)
        return Outcome(intent, label("which_line", items=options), "CLARIFICATION_REQUIRED")
    except OrderProblem as exc:
        db.execute("ROLLBACK TO dialogue_plan")
        db.execute("RELEASE dialogue_plan")
        problem = str(exc)
        reply = label(problem)
        absent = missing_dish(ops, before["items"])
        if problem == "missing_line" and absent:
            reply = label("missing_named", item=items[absent]["names"][language])
        if problem == "unavailable":
            failed = next((items[op["item"]] for op in ops if not items[op["item"]]["available"]), None)
            suggestion = alternative(failed, items) if failed else None
            if suggestion:
                reply = label("unavailable_alternative", alternative=suggestion["names"][language])
        elif problem == "ambiguous_line":
            key = next((op["item"] for op in ops if len({l["instruction"] for l in before["items"]
                                                        if l["item_id"] == op["item"]}) > 1), None)
            if key:
                reply = label("which_line", items=join([
                    f'{items[key]["names"][language]} ({label(l["instruction"]) if l["instruction"] else label("plain")})'
                    for l in before["items"] if l["item_id"] == key], language))
        if len(ops) > 1:
            reply = f"{reply} {label('plan_unchanged')}"
        return Outcome(intent, reply, resting_state(before["items"]))
    db.execute("RELEASE dialogue_plan")
    after = cart(db, sid)
    if mem.lines_key(after["items"]) != mem.lines_key(before["items"]):
        invalidate(db, sid)
        after = cart(db, sid)
    fragments = describe_changes(before["items"], after["items"], ops, items, language, money)
    total = money(after["total_paise"])
    if (len(ops) == 2 and ops[0]["op"] == "remove" and ops[0].get("replace") and ops[1]["op"] == "add"
            and ops[1].get("replacing") == [ops[0]["item"]]):
        # "Sure, I've changed the masala dosa to two plain dosas": a swap reads as one change, not two.
        old, new = ops[0]["item"], ops[1]["item"]
        gained = sum(l["quantity"] for l in after["items"] if l["item_id"] == new) - sum(
            l["quantity"] for l in before["items"] if l["item_id"] == new)
        if gained > 0 and not any(l["item_id"] == old for l in after["items"]):
            instruction = ops[1].get("instruction") or ""
            changed = spoken.line(gained, items[new], language, instruction,
                                  preparation(language, instruction) if instruction else "")
            return Outcome("REMOVE_ITEM", label("replaced", old=spoken.spoken_dish(items[old], language),
                                                new=changed, total=total),
                           resting_state(after["items"]), [old, new], ops)
    resulting = resulting_lines(before["items"], after["items"], ops)
    if fragments and resulting:
        # The change ("added 1 × Masala Dosa") and the committed result ("you now have 3 × Masala Dosa") are never
        # confused: the result is read from the cart after the commit, not computed from what was asked.
        reply = label("done_changes_result", changes=join(fragments, language),
                      result=spoken_join([spoken.line(l["quantity"], {"id": l["item_id"], "names": l["names"]}, language,
                                                      l["instruction"], preparation(language, l["instruction"])
                                                      if l["instruction"] else "") for l in resulting], language),
                      total=total)
    else:
        reply = (label("done_changes", changes=join(fragments, language), total=total) if fragments
                 else label("no_net_change", total=total))
    if keep:
        reply = f"{reply} {label('keep_rest')}"
    return Outcome(intent, reply, resting_state(after["items"]), list(dict.fromkeys(op["item"] for op in ops)), ops)
