"""Self-corrections that swap one dish for another: "I meant plain dosa", "not masala, plain dosa", "make that plain",
"actually give me idli instead", "I meant the other one".

A correction names the *new* dish; the dish it replaces is resolved, in order, from:
1. an explicit "not <name>" ("not masala", "मसाला नहीं"),
2. the one cart dish of the same kind (masala dosa -> plain dosa: both are dosas),
3. the one dish added in the previous turn,
and otherwise DineFlow asks which dish to replace instead of guessing. The swap is one atomic plan (remove the old
line, add the new dish with the old quantity and, where the new dish supports it, the old preparation), committed
through ``dialogue.commit`` exactly like every other edit. Nothing here touches the database itself.
"""
import re

from . import memory as mem
from .understanding import GENERIC, NUMBERS, VOCABULARY, has, matches, normalize, normalized_aliases, spoken_quantity

# Cues that, on their own, mark a correction of what was ordered.
STRONG = ("i meant", "i mean", "meant", "instead", "rather", "make that", "make it", "change that to", "change it to",
          "switch that to", "switch it to", "the other one", "i said", "मेरा मतलब", "मतलब", "बल्कि", "की जगह",
          "के बदले", "matlab", "ki jagah", "ಬದಲು", "ಬದಲಿಗೆ", "ಅಂದರೆ", "andre", "badalu")
WEAK = ("actually", "sorry", "no", "nope", "oh", "wait", "नहीं", "अरे", "ಇಲ್ಲ", "nahi", "illa")
NEGATORS = ("not", "no", "nahi", "nahin", "नहीं", "ना", "ಅಲ್ಲ", "alla", "ಬೇಡ", "beda")
# Hindi and Kannada put the negation after the noun ("मसाला नहीं", "masala alla"); English never does.
POSTPOSITIONAL = ("nahi", "nahin", "नहीं", "ना", "ಅಲ್ಲ", "alla", "ಬೇಡ", "beda")
PLAIN = ("plain", "sada", "saada", "सादा", "ಖಾಲಿ", "khali", "regular", "normal")
PLACEHOLDER = "pending-choice"
KEEP = re.compile(r"(?:^| )(?:keep|retain)(?= |$)")
# A weak cue counts only at the start, followed by the correction: "No, a rava dosa", "Sorry, plain dosa".
LEAD = re.compile(r"^(?:(?:no|nope|not|nahi|nahin|नहीं|ಇಲ್ಲ|illa|actually|sorry|wait|oh|arre|अरे)\b[\s,.!-]*)+",
                  re.IGNORECASE)


def phrase_in(text, phrases):
    padded = f" {text} "
    return any(f" {p} " in padded for p in phrases)


def kind_words(item):
    """Words that say what kind of dish this is: the last word of each name ("Masala Dosa" -> dosa, "ದೋಸೆ")."""
    words = set()
    for name in item["names"].values():
        tokens = normalize(re.sub(r"\([^)]*\)", "", name)).split()
        if len(tokens) > 1:
            words.add(tokens[-1])
    return words


def same_kind(a, b, items):
    if any(a in group and b in group for group in GENERIC.values()):
        return True
    return bool(kind_words(items[a]) & kind_words(items[b])) if a in items and b in items else False


def alias_tokens(item):
    return {token for alias in normalized_aliases(tuple(item["aliases"])) for token in alias.split()}


COUNT_WORDS = {word for entry in NUMBERS for word in entry.split("|")} - {"another", "ಇನ್ನೊಂದು", "ಮತ್ತೊಂದು"}
REPLACED_LEAD = {"instead of", "in place of", "rather than"}
REPLACED_TAIL = {"ki jagah", "की जगह", "ke badle", "के बदले", "ಬದಲು", "ಬದಲಿಗೆ", "badalu", "badalige"}


def excluded_words(text, spans=()):
    """"not masala" / "masala nahi": the words naming the dish being corrected away from. Words inside a full dish
    mention ("plain dosa" in "not masala, plain dosa") belong to the new dish, never to the excluded one."""
    taken = lambda start: any(a <= start < b for a, b in spans)
    found = []
    negator = "|".join(map(re.escape, NEGATORS))
    for match in re.finditer(rf"(?:^| )(?:{negator})(?= )", text):
        words, position = [], match.end() + 1
        for word in text[position:].split()[:2]:
            if taken(position) or word in NEGATORS:
                break
            words.append(word)
            position += len(word) + 1
        if words:
            found.append(words)
    after = "|".join(map(re.escape, POSTPOSITIONAL))
    for match in re.finditer(rf"(?:^| )((?:\w+ )?\w+) (?:{after})(?= |$)", text):
        words = [w for w in match.group(1).split() if not taken(text.index(w, match.start()))]
        if words and not any(w in NEGATORS for w in words):
            found.append(words)
    return found


def refused(raw, item, items):
    """True when a negator shares a phrase (between punctuation) with the dish and is not aimed at another dish:
    "no coffee please", "I meant no coffee", "कॉफ़ी नहीं" -- but not "No, a rava dosa" or "plain dosa, not masala"."""
    for piece in re.split(r"[,.;:!?।]|\s[-–—]\s", raw):
        text = normalize(piece)
        hits, _ = matches(text, {item["id"]: item}, False)
        if not hits or not any(w in NEGATORS for w in text.split()):
            continue
        spans = [(a, b) for a, b, _ in matches(text, items, False)[0]]
        aimed = [words for words in excluded_words(text, spans) if words]
        if not aimed or any(set(words) <= alias_tokens(item) for words in aimed):
            return True
        # Every negator in this phrase is aimed at some other dish ("plain dosa not masala"): not a refusal.
    return False


def resolve(raw, language, items, lines, memory, context):
    """Return None (not a dish substitution), ("ops", ops) to commit, or ("ask", options, ops) to ask which dish."""
    text = normalize(raw)
    if not text:
        return None
    strong, weak = phrase_in(text, STRONG), phrase_in(text, WEAK) or text.split()[0] in VOCABULARY["revise_lead"]
    if not (strong or weak):
        return None
    if any(has(text, key) for key in ("remove", "keep_rest", "keep_line", "clear", "call_staff")) or KEEP.search(text):
        return None  # "Actually I'd keep one masala dosa" says how many stay; it never swaps another dish.
    if not strong and any(has(text, key) for key in ("add", "add_soft", "another")):
        return None  # "Actually, I'll also have a plain dosa" adds; only a clear correction swaps.
    if has(text, "negated_add"):
        return None  # "No need of coffee", "don't want the dosa": a refusal is never a swap.
    quantity_cue = re.search(r"\b(?:make|change) (?:it|that|them|those) (?:to )?(\S+)", text)
    if quantity_cue and (quantity_cue.group(1) in COUNT_WORDS or quantity_cue.group(1).isdigit()):
        return None  # "Make it two (of those)": a quantity, not a different dish.
    if not strong and not LEAD.match(raw.strip()):
        return None  # A weak cue must lead the correction ("No, a rava dosa"), not sit inside a sentence.
    in_cart = list(dict.fromkeys(line["item_id"] for line in lines))
    if not in_cart:
        return None
    full, _ = matches(text, items, False)
    negated = excluded_words(text, [(a, b) for a, b, _ in full])
    for a, b, _ in full:  # "Instead of idli, give plain dosa", "idli की जगह plain dosa": the dish being replaced.
        lead, tail = " ".join(text[:a].split()[-2:]), text[b:].split()
        if lead in REPLACED_LEAD or " ".join(tail[:2]) in REPLACED_TAIL or tail[:1] and tail[0] in REPLACED_TAIL:
            negated.append(text[a:b].split())
    rest = text
    for words in negated:  # The excluded dish ("not masala") is not the new one.
        rest = re.sub(rf"(?:^| ){re.escape(' '.join(words))}(?= |$)", " ", rest)
    hits, ambiguous = matches(" ".join(rest.split()), items, True)
    new_ids = list(dict.fromkeys(key for _, _, key in hits))
    if len(new_ids) > 1 or (ambiguous and not new_ids):
        return None
    old_ids = None
    if new_ids:
        new = new_ids[0]
    elif phrase_in(text, ("the other one", "other one", "दूसरा वाला", "doosra wala")):
        return other_one(items, lines, in_cart, memory, context)
    elif phrase_in(text, PLAIN):
        return plain_variant(items, lines, in_cart, memory)
    else:
        return None
    new_words = {w for alias in normalized_aliases(tuple(items[new]["aliases"])) for w in alias.split()}
    if any(set(words) & new_words for words in negated if words) or refused(raw, items[new], items):
        return None  # "I meant no coffee", "no coffee please": the named dish is the one being refused.
    if not strong:
        remainder = normalize(LEAD.sub("", raw.strip(), count=1))
        if any(w in NEGATORS for w in remainder.split()):
            return None
    if negated:
        old_ids = [key for key in in_cart if key != new and any(set(w) <= alias_tokens(items[key]) for w in negated)]
        if len(old_ids) > 1:
            old_ids = [key for key in old_ids if same_kind(key, new, items)] or old_ids
    recent = [e["item"] for e in memory.get("events", []) if e["turn"] == memory.get("turn") and e["delta"] > 0]
    recent = [key for key in dict.fromkeys(recent) if key in in_cart and key != new]
    if not old_ids:
        old_ids = [key for key in in_cart if key != new and same_kind(key, new, items)]
        if len(old_ids) > 1 and len([key for key in old_ids if key in recent]) == 1:
            old_ids = [key for key in old_ids if key in recent]  # "No, a rava dosa" right after a plain dosa.
    if not old_ids:
        old_ids = recent
    if not old_ids:
        return None
    if not strong and not negated and not any(same_kind(key, new, items) for key in old_ids):
        # "No, a coffee" right after adding chai is a correction; with no shared kind, only the last turn counts.
        recent = {e["item"] for e in memory.get("events", []) if e["turn"] == memory.get("turn") and e["delta"] > 0}
        old_ids = [key for key in old_ids if key in recent]
        if not old_ids:
            return None
    count = spoken_quantity(text, rest)
    if not strong and not negated:
        # A weak cue ("actually, masala dosa") clearly corrects only what the previous turn added. A same-kind dish
        # ordered earlier may be swapped, or the customer may want both: read the swap back, change nothing
        # (docs/REAL_WORLD_VOICE.md, a Rava Dosa was replaced on 3050 by "actually ... masala dosa").
        latest = [key for key in old_ids if key in recent]
        if latest:
            old_ids = latest
        elif len(old_ids) == 1:
            return "offer", old_ids, swap(old_ids[0], new, count, items, lines)
        else:
            return None
    if len(old_ids) > 1:
        return "ask", old_ids, swap(PLACEHOLDER, new, count, items, lines)
    return "ops", swap(old_ids[0], new, count, items, lines)


def swap(old, new, count, items, lines):
    """Remove every line of ``old``; add ``new`` with the old quantity (unless one was said) and preparation."""
    old_lines = [line for line in lines if line["item_id"] == old]
    preparations = {line["instruction"] for line in old_lines}
    keep = next(iter(preparations)) if len(preparations) == 1 else ""
    if keep and keep not in items[new]["customizations"]:
        keep = ""
    return [{"op": "remove", "item": old, "qty": None, "instruction": None, "replace": True},
            {"op": "add", "item": new, "qty": count, "instruction": keep, "replacing": [old]}]


def other_one(items, lines, in_cart, memory, context):
    """"I meant the other one" after a choice between two dishes, one of which was then added."""
    offered = [key for key in (memory.get("recommended") or context.get("recommendations") or []) if key in items]
    if len(offered) == 2:
        chosen = [key for key in offered if key in in_cart]
        if len(chosen) == 1:
            other = next(key for key in offered if key != chosen[0])
            return "ops", swap(chosen[0], other, None, items, lines)
    recent = [e["item"] for e in reversed(memory.get("events", [])) if e["delta"] > 0 and e["item"] in in_cart]
    return "ask_which", list(dict.fromkeys(recent))[:3] or in_cart[:3], None


def plain_variant(items, lines, in_cart, memory):
    """"Make that plain": the plain version of the dish in focus (masala dosa -> plain dosa) when the menu has one,
    otherwise the standard preparation of a line that has a special one."""
    focus = [key for key in reversed(memory.get("focus") or []) if key in in_cart] or in_cart[-1:]
    if len(set(focus)) != 1 and len(in_cart) != 1:
        return "ask_which", in_cart[:3], None
    key = focus[0] if focus else in_cart[0]
    plain = [other for other in items if other != key and same_kind(other, key, items)
             and any(normalize(n).split()[:1] and normalize(n).split()[0] in PLAIN for n in items[other]["names"].values())]
    if len(plain) == 1:
        return "ops", swap(key, plain[0], None, items, lines)
    special = [line for line in lines if line["item_id"] == key and line["instruction"]]
    if len(special) == 1:
        return "ops", [{"op": "modify", "item": key, "qty": None, "instruction": "", "from": special[0]["instruction"]}]
    return None


def same_but(raw, items, lines, memory):
    """"Can I have the same thing but without the spicy stuff?": the dish in focus with another preparation. Whether
    that changes the existing line or adds more is the customer's call, so it is always asked."""
    text = normalize(raw)
    if not phrase_in(text, ("same thing", "same again", "the same", "same but", "same one", "वही", "वैसा ही", "ಅದೇ")):
        return None
    from .dialogue import instruction_of
    instruction = instruction_of(text)
    if not instruction:
        return None
    event = mem.last_addition(memory, lines)
    key = event["item"] if event else (lines[-1]["item_id"] if len({l["item_id"] for l in lines}) == 1 else None)
    if key is None or key not in items or instruction not in items[key]["customizations"]:
        return None
    count = event["delta"] if event else sum(l["quantity"] for l in lines if l["item_id"] == key)
    source = event["instruction"] if event else None
    change = [{"op": "modify", "item": key, "qty": count, "instruction": instruction, "from": source}]
    more = [{"op": "add", "item": key, "qty": count, "instruction": instruction}]
    return key, count, instruction, change, more
