"""Convert an utterance and read-only session facts into a grounded action."""
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

from pydantic import ValidationError

from .language import BUDGETS, NUMBERS, WORDS
from .schemas import ActionProposal, DishReference, MutationStep, RecommendationFilters
from .seed import CATEGORIES
from .semantic import SparseIntentModel

INSTRUCTIONS = ("mild", "extra_spicy", "no_onion", "no_sugar")
MUTATIONS = {"ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM"}


def normalize(value):
    chars = []
    for char in unicodedata.normalize("NFKC", value).casefold():
        if char == "\u093c":  # Devanagari loanwords are often written with or without nukta.
            continue
        if char == "&":
            chars.append(" and ")
        elif unicodedata.category(char) == "Nd":
            chars.append(str(unicodedata.decimal(char)))
        elif unicodedata.category(char)[0] in "LMN":
            chars.append(char)
        elif char not in "\u200b\u200c\u200d":
            chars.append(" ")
    return " ".join("".join(chars).split())


def spans(text, phrase):
    padded, needle = f" {text} ", f" {phrase} "
    start = padded.find(needle)
    while start >= 0:
        yield start, start + len(phrase)
        start = padded.find(needle, start + len(needle) - 1)


VOCABULARY = {key: tuple(map(normalize, values.split("|"))) for key, values in WORDS.items()}
QUANTITIES = {normalize(word): number for number, values in enumerate(NUMBERS) for word in values.split("|")}
GENERIC = {
    "generic_dosa": ("masala-dosa", "plain-dosa", "rava-dosa"),
    "generic_biryani": ("veg-biryani", "chicken-biryani"),
    "generic_paneer": ("paneer-tikka", "paneer-butter-masala"),
    "generic_chicken": ("chicken-tikka", "chicken-biryani"),
    "generic_tikka": ("paneer-tikka", "chicken-tikka"),
}


def has(text, word):
    padded = f" {text} "
    return any(f" {phrase} " in padded for phrase in VOCABULARY[word])


def qty(text):
    tokens = text.split()
    if "negative" in tokens or "minus" in tokens:
        return -1
    for phrase, count in (("half a dozen", 6), ("a couple", 2), ("a pair", 2)):
        if f" {phrase} " in f" {text} ":
            return count
    for token in reversed(tokens):
        if token.isdecimal():
            return min(int(token), 1000)
        if token in QUANTITIES:
            return QUANTITIES[token]
    return None


def budget(text):
    if not has(text, "budget"):
        return None
    bounds = [(a, b, phrase in VOCABULARY["inclusive"])
              for phrase in VOCABULARY["budget"] for a, b in spans(text, phrase)]
    candidates = [(m.start(), m.end(), int(m.group()))
                  for m in re.finditer(r"(?<!\S)\d{1,6}(?!\S)", text)]
    candidates.extend((a, b, value) for phrase, value in BUDGETS.items()
                      for a, b in spans(text, normalize(phrase)))
    if not candidates:
        return None
    (_, _, value), (_, _, inclusive) = min(
        ((candidate, bound) for candidate in candidates for bound in bounds),
        key=lambda pair: (max(pair[1][0] - pair[0][1], pair[0][0] - pair[1][1], 0),
                          -(pair[0][1] - pair[0][0]), -(pair[1][1] - pair[1][0])),
    )
    return value * 100 + int(inclusive)


@lru_cache(maxsize=256)
def normalized_aliases(aliases):
    names = frozenset(filter(None, map(normalize, aliases)))
    plurals = {f"{name}s" for name in names if re.search(r"[a-z]{3}$", name) and not name.endswith("s")}
    return names | plurals


FUZZY_STOP = frozenset({"please", "and", "aur", "और", "ಮತ್ತು", "mattu", "so", "actually",
                        *(word for key in ("add", "remove", "quantity", "correction") for phrase in VOCABULARY[key]
                          for word in phrase.split())})


def phonetic_key(text, minimum_consonants=6):
    key = text.replace(" ", "")
    if key.isascii():
        key = re.sub(r"(.)\1+", r"\1", key)
        if minimum_consonants == 5:
            key = key.replace("z", "s")
        consonants = re.sub(r"[aeiou]", "", key)
        if len(consonants) >= minimum_consonants:
            key = consonants
    else:
        key = key.replace("ड", "द")
    return key


@lru_cache(maxsize=256)
def fuzzy_keys(aliases):
    return frozenset(key for alias in normalized_aliases(aliases) for minimum in (5, 6)
                     if len(key := phonetic_key(alias, minimum)) >= 5)


def matches(text, items, fuzzy):
    hits = {}
    for item in items.values():
        for alias in normalized_aliases(tuple(item["aliases"])):
            for interval in spans(text, alias):
                hits.setdefault(interval, set()).add(item["id"])
    selected, claimed = [], []
    ambiguous_hits = {}
    for a, b in sorted(hits, key=lambda hit: (-(hit[1] - hit[0]), hit)):
        if any(b > left and a < right for left, right in claimed):
            continue
        claimed.append((a, b))
        if len(hits[a, b]) == 1:
            selected.append((a, b, next(iter(hits[a, b]))))
        else:
            ambiguous_hits.setdefault((a, b), set()).update(hits[a, b])
    for term, ids in GENERIC.items():
        for phrase in VOCABULARY[term]:
            for left, right in spans(text, phrase):
                if all(right <= a or left >= b for a, b in claimed):
                    options = {item["id"] for item in items.values()
                               if item.get("available", True) and (item["id"] in ids or
                                   any(list(spans(alias, phrase)) for alias in normalized_aliases(tuple(item["aliases"]))))}
                    if options:
                        ambiguous_hits.setdefault((left, right), set()).update(options)
    if not fuzzy:
        return sorted(selected), ambiguous_hits
    tokens = list(re.finditer(r"\S+", text))
    scores = {}
    for start, token in enumerate(tokens):
        for end in range(start, min(start + 3, len(tokens))):
            a, b = token.start(), tokens[end].end()
            words = text[a:b].split()
            if any(word in QUANTITIES or word.isdecimal() or word in FUZZY_STOP for word in words):
                break
            if any(b > left and a < right for left, right in claimed):
                break
            overlapping = [(left, right) for left, right in ambiguous_hits if b > left and a < right]
            if any(a > left or b < right or (a, b) == (left, right) for left, right in overlapping):
                continue
            candidates = {phonetic_key(text[a:b], minimum) for minimum in (5, 6)}
            candidates = {key for key in candidates if len(key) >= 5}
            if not candidates:
                continue
            ranked = {}
            for item in items.values():
                quality = max((SequenceMatcher(None, candidate, key, autojunk=False).ratio()
                               for candidate in candidates
                               for key in fuzzy_keys(tuple(item["aliases"]))
                               if candidate[0] == key[0] and abs(len(candidate) - len(key)) <= 4), default=0)
                if quality >= .82 or (any(len(candidate) == 5 for candidate in candidates) and quality >= .8):
                    ranked[item["id"]] = quality
            if ranked:
                scores[a, b] = ranked
    for (a, b), ranked in sorted(scores.items(), key=lambda pair: (-max(pair[1].values()), pair[0])):
        if any(b > left and a < right for left, right in claimed):
            continue
        best = max(ranked.values())
        close = {key for key, score in ranked.items() if best - score < .065}
        claimed.append((a, b))
        for left, right in list(ambiguous_hits):
            if a <= left and right <= b:
                generic = ambiguous_hits.pop((left, right))
                if len(close) > 1:
                    close.update(generic)
        if len(close) == 1:
            selected.append((a, b, next(iter(close))))
        else:
            ambiguous_hits[a, b] = close
    return sorted(selected), ambiguous_hits


def intent_for(text, instruction, price_limit, category, exact):
    for token, intent in (
        ("status", "CHECK_ORDER_STATUS"), ("review", "REQUEST_CONFIRMATION"),
        ("allergy", "ASK_INGREDIENTS"), ("ingredients", "ASK_INGREDIENTS"),
        ("remove", "REMOVE_ITEM"),
    ):
        if has(text, token) and not (token == "ingredients" and category and not exact):
            return intent
    if instruction:
        return "ADD_ITEM" if exact and ordering_signal(text) else "MODIFY_ITEM"
    if has(text, "total") and price_limit is None:
        return "GET_TOTAL"
    if has(text, "quantity") or text.startswith("change ") and " to " in text and qty(text) is not None:
        return "CHANGE_QUANTITY"
    if price_limit is not None:
        return "FILTER_BUDGET"
    for token, intent in (("price", "ASK_PRICE"), ("availability", "ASK_AVAILABILITY")):
        if has(text, token):
            return intent
    if exact and not has(text, "recommend") and not has(text, "browse"):
        return "ADD_ITEM"
    if has(text, "nonveg"):
        return "FILTER_NON_VEGETARIAN"
    if has(text, "veg"):
        return "FILTER_VEGETARIAN"
    if category:
        return "FILTER_CATEGORY"
    for token, intent in (("recommend", "RECOMMEND_FOOD"), ("browse", "SHOW_MENU"),
                          ("cart", "VIEW_CART"), ("help", "REQUEST_HELP")):
        if has(text, token):
            return intent
    if exact or ordering_signal(text):
        return "ADD_ITEM"
    return "GREETING" if has(text, "hello") else "UNKNOWN_INTENT"


def clause_breaks(text):
    return [match for match in re.finditer(r" (?:and|और|aur|ಮತ್ತು|mattu|ಹಾಗೂ|haagu) ", text)
            if not (match.group().strip() in {"और", "aur"} and text[:match.start()].split()[-1:] in (["एक"], ["ek"]))]
def missing_clause(text, hits):
    """Reject partial mutations when a conjunction introduces a dish we could not match."""
    cuts = clause_breaks(text)
    start = 0
    for end, following in [(m.start(), m.end()) for m in cuts] + [(len(text), len(text))]:
        if cuts and not any(a < end and b > start for a, b, _ in hits):
            return True
        start = following
    return False


def spoken_quantity(raw, text):
    if re.search(r"(?:^|\s)[−-]\s*\d|\d[.,]\d", raw):
        return -1
    # Hindi “दो” can be the number two or the imperative in “हटा दो”.
    return qty(re.sub(r"(?:^| )(?:दे|कर|हटा|निकाल|डाल|रख|जोड़|de|kar|hata|nikal|daal|rakh) (?:दो|do)(?= |$)", " ", text))



ITEM_QUERIES = {"ASK_PRICE", "ASK_AVAILABILITY", "ASK_INGREDIENTS", "COMPARE_DISHES"}
RECOMMENDATIONS = {
    "SHOW_MENU", "RECOMMEND_FOOD", "ASK_POPULAR", "FILTER_VEGETARIAN",
    "FILTER_NON_VEGETARIAN", "FILTER_BUDGET", "FILTER_CATEGORY",
}
SEMANTIC_INTENTS = ITEM_QUERIES | {
    "RECOMMEND_FOOD", "ASK_POPULAR", "ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY",
    "GET_TOTAL", "VIEW_CART", "REQUEST_CONFIRMATION", "CHECK_ORDER_STATUS", "UNKNOWN_INTENT",
}
DEFAULT_PROVIDER = SparseIntentModel(normalize)


def masked(text, hits):
    for a, b, _ in reversed(hits):
        text = f"{text[:a]} dish {text[b:]}"
    return " ".join("amount" if token.isdecimal() or token in QUANTITIES else token for token in text.split())


def ordering_signal(text):
    padded = f" {text} "
    return (any(f" {alias} " in padded for alias in VOCABULARY["add"] if alias != "order")
            or text.startswith(("order ", "please order "))) and not has(text, "mention")


def classify(text, hits, ambiguous, bare, instruction, ceiling, category, provider):
    if text in VOCABULARY["confirm"]:
        return "CONFIRM_ORDER"
    if text.removeprefix("please ").removesuffix(" please") in VOCABULARY["clear"]:
        return "CLEAR_CART"
    if text in VOCABULARY["small_talk"]:
        return "SMALL_TALK"
    if text in VOCABULARY["cancel"]:
        return "CANCEL_CONFIRMATION"
    if has(text, "status_query") and (has(text, "meal_reference") or has(text, "cart")) and not hits:
        return "CHECK_ORDER_STATUS"
    if has(text, "empty_negated"):
        return "UNKNOWN_INTENT"
    if has(text, "staff_price_change"):
        return "UNKNOWN_INTENT"
    if has(text, "compare"):
        return "COMPARE_DISHES"
    if has(text, "popular"):
        return "ASK_POPULAR"
    if has(text, "finish"):
        return "REQUEST_CONFIRMATION"
    if has(text, "cheaper"):
        return "RECOMMEND_FOOD"

    # Preserve established explicit intents. Resolve general browsing and weak matches with sentence similarity.
    definite = bare or bool(hits or ambiguous) and ordering_signal(text)
    legacy = intent_for(text, instruction, ceiling, category, definite)
    if has(text, "negated_add"):
        return "REMOVE_ITEM" if legacy == "REMOVE_ITEM" else "UNKNOWN_INTENT"
    if legacy in MUTATIONS and has(text, "hedge"):
        return "UNKNOWN_INTENT"
    if legacy == "ADD_ITEM":
        if not bare and not instruction and has(text, "another") and not (hits or ambiguous):
            return "ADD_ITEM"
        if not bare and not (hits or ambiguous):
            legacy = "UNKNOWN_INTENT"
    if legacy == "MODIFY_ITEM" and not (hits or ambiguous or has(text, "reference")):
        if has(text, "recommend") or has(text, "veg") or ceiling is not None:
            instruction = ""
            legacy = intent_for(text, instruction, ceiling, category, definite)
    if legacy == "ASK_PRICE" and not hits and not ambiguous:
        if has(text, "aggregate"):
            return "GET_TOTAL"
        if not has(text, "reference"):
            legacy = "UNKNOWN_INTENT"
    if legacy == "FILTER_CATEGORY" and has(text, "open_choice"):
        legacy = "RECOMMEND_FOOD"
    if legacy not in {"UNKNOWN_INTENT", "SHOW_MENU", "RECOMMEND_FOOD", "VIEW_CART"}:
        return legacy
    if legacy == "SHOW_MENU" and any(f" {alias} " in f" {text} " for alias in ("menu", "मेन्यू", "मेनू", "ಮೆನು")):
        return legacy
    if provider is None:
        provider = DEFAULT_PROVIDER
    predicted = provider.predict(masked(text, hits))
    if predicted in ITEM_QUERIES and not hits and not ambiguous and not has(text, "reference"):
        predicted = None
    if predicted in MUTATIONS and (has(text, "hedge") or has(text, "mention") or not hits and not ambiguous
                                  and not any(has(text, key) for key in ("reference", "first", "second", "third"))):
        predicted = None
    if predicted == "UNKNOWN_INTENT" and legacy != "UNKNOWN_INTENT":
        predicted = None
    return predicted if predicted in SEMANTIC_INTENTS else legacy


def quantities(raw, text, hits):
    actions = []
    last_end = 0
    cuts = clause_breaks(text)
    for a, b, key in hits:
        start = max((m.end() for m in cuts if last_end <= m.start() and m.end() <= a), default=last_end)
        prefix = text[start:a]
        count = spoken_quantity(raw, prefix)
        if count is None and prefix.split()[-1:] in (["a"], ["an"]):
            count = 1
        if count is None and re.search(r"(?:^| )(?:give|get|bring) me to $", prefix):
            count = 2
        if len(hits) == 1 and count is None:
            suffix = re.sub(r"(?:^| )(?:दे दो|de do)(?= |$)", " ", text[b:])
            count = spoken_quantity(raw, suffix)
        actions.append((key, count))
        last_end = b
    return actions


def quantity_uncertain(text):
    if has(text, "vague_quantity"):
        return True
    return any(qty(before) is not None and qty(after) is not None
               for before, after in (text.split(f" {joiner} ", 1)
                                     for joiner in ("or", "या", "ಅಥವಾ") if f" {joiner} " in text))


def corrected_add(raw, text, language, items, in_cart, context, provider):
    initial = text.split()[0]
    if not ordering_signal(text) and not (initial in QUANTITIES or initial.isdecimal()):
        return None
    separators = "|".join(map(re.escape, sorted(VOCABULARY["correction"], key=len, reverse=True)))
    marker = re.search(rf" (?P<cue>{separators}) ", text)
    if not marker:
        return None
    before, after = text[:marker.start()], text[marker.end():]
    if re.search(r"(?:^|\s)[−-]\s*\d|\d[.,]\d", raw):
        return ActionProposal(intent="ADD_ITEM", language=language), "quantity"
    base, problem = propose(before, language, items, in_cart, context, None, provider, corrections=False)
    if problem or base.intent != "ADD_ITEM" or not base.references:
        return None
    if len(clause_breaks(after)) or any(has(after, word) for word in ("negated_add", "review", "clear")):
        return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    hits, ambiguous = matches(after, items, False)
    if not hits and not ambiguous:
        # Recover the name of an existing target when a revision repeats the
        # same pronunciation. A fuzzy match cannot introduce a replacement dish.
        prior = {ref.item_id: items[ref.item_id] for ref in base.references}
        hits, ambiguous = matches(after, prior, True)
    if ambiguous:
        return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    refs = list(base.references)
    leftover = masked(after, hits)
    correction_filler = set("dish amount make it that to no please just only instead rather कर दो दीजिए देना ಮಾಡಿ ಕೊಡಿ".split())
    removal_filler = {word for phrase in VOCABULARY["remove"] for word in phrase.split()}
    if not set(leftover.split()) <= correction_filler | removal_filler:
        return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    if has(after, "remove"):
        if len(hits) == 1 and any(ref.item_id == hits[0][2] for ref in refs):
            return base.model_copy(update={"references": tuple(ref for ref in refs if ref.item_id != hits[0][2])}), None
        return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    count = spoken_quantity(raw, after)
    if len(hits) > 1 or (count is None and not hits):
        return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    if count is not None and not 1 <= count <= 20:
        return ActionProposal(intent="ADD_ITEM", language=language), "quantity"
    if hits:
        key = hits[0][2]
        targets = [i for i, ref in enumerate(refs) if ref.item_id == key]
        if len(targets) > 1:
            return ActionProposal(intent="ADD_ITEM", language=language), "clarify_quantity"
        index = targets[0] if targets else len(refs) - 1
        if not targets and base.requires_clarification:
            return ActionProposal(intent="ADD_ITEM", language=language), "unknown_item"
    else:
        index = len(refs) - 1
        key = refs[index].item_id
        # A bare new number can be attached to the last resolved dish only if that dish was last spoken.
        previous_hits, previous_unknown = matches(before, items, True)
        if previous_unknown and max(previous_unknown)[0] > previous_hits[-1][0]:
            return ActionProposal(intent="ADD_ITEM", language=language), "clarify_quantity"
    refs[index] = DishReference(item_id=key, quantity=count or (refs[index].quantity if key == refs[index].item_id else 1))
    return base.model_copy(update={"references": tuple(refs)}), None


def mixed_mutations(raw, text, language, items, in_cart, context, provider):
    """Only split at a conjunction followed by an explicit operation."""
    cues = tuple(sorted({phrase for word in ("add", "remove", "quantity") for phrase in VOCABULARY[word]},
                        key=len, reverse=True))
    starts = [(cut.start(), cut.end()) for cut in clause_breaks(text)
              if any(f"{text[cut.end():]} ".startswith(f"{cue} ") for cue in cues)]
    if not starts:
        return None
    spans_to_parse = zip([0, *(end for _, end in starts)], [*(start for start, _ in starts), len(text)])
    failure = ActionProposal(intent="ADD_ITEM", language=language)
    if len(starts) >= 8 or re.search(r"(?:^|\s)[−-]\s*\d|\d[.,]\d", raw):
        return failure, "quantity"
    steps = []
    for start, end in spans_to_parse:
        proposal, problem = propose(text[start:end], language, items, in_cart, context, None, provider,
                                    corrections=False, split_actions=False)
        if (problem or proposal.intent not in MUTATIONS or proposal.requires_clarification
                or not 1 <= len(proposal.references) <= 12):
            return failure, problem or "unknown_item"
        steps.append(MutationStep(operation=proposal.intent, references=proposal.references,
                                  instruction=proposal.instruction))
    return ActionProposal(intent=steps[0].operation, language=language, steps=tuple(steps)), None


def propose(raw, language, items, in_cart, context, pending, provider=None, *, corrections=True, split_actions=True):
    text = normalize(raw)
    if corrections and text and not pending and text not in VOCABULARY["confirm"]:
        revision = corrected_add(raw, text, language, items, in_cart, context, provider)
        if revision is not None:
            return revision
    if split_actions and not pending and len(text.split()) >= 5:
        plan = mixed_mutations(raw, text, language, items, in_cart, context, provider)
        if plan is not None:
            return plan
    if pending and pending.get("needs_quantity") and len(text.split()) == 1:
        count = spoken_quantity(raw, text)
        if count is not None:
            intent = pending["intent"]
            if not 1 <= count <= 20:
                return ActionProposal(intent=intent, language=language), "quantity"
            refs = pending["references"]
            if len(refs) == 1 and refs[0]["item_id"] in items:
                return ActionProposal(intent=intent, language=language, instruction=pending["instruction"],
                                      references=(DishReference(item_id=refs[0]["item_id"], quantity=count),),
                                      resolves_pending=True), None
    instruction = next((i for i in INSTRUCTIONS if has(text, i)), "")
    ceiling = budget(text)
    category = next((c for c in CATEGORIES if has(text, c)), None)
    fuzzy = ceiling is None and bool(instruction or any(
        has(text, key) for key in ("add", "remove", "quantity", "price", "availability", "ingredients")
    ))
    hits, ambiguous_hits = matches(text, items, fuzzy)
    ambiguous = set().union(*ambiguous_hits.values())
    # Dish names alone (with an optional quantity) remain an ordering shorthand.
    mention_spans = sorted([*hits, *((left, right, "") for left, right in ambiguous_hits)])
    bare = bool(mention_spans) and all(
        token.isdecimal() or token in QUANTITIES or token in {"a", "an", "and", "aur", "और", "ಮತ್ತು", "mattu", "please"}
        for token in masked(text, mention_spans).split() if token not in {"dish", "amount"}
    )
    intent = classify(text, hits, ambiguous, bare, instruction, ceiling, category, provider)
    if pending and not hits and not ambiguous and not has(text, "negated_add"):
        words = set(text.split()) - {"the", "one", "1", "please", "wala", "वाला"}
        choices = [key for key in pending["ids"] if key in items and words and any(
            words <= set(alias.split()) for alias in normalized_aliases(tuple(items[key]["aliases"]))
        )]
        if not choices and len(words) == 1:
            # Accept a homophone only when it singles out a pending choice.
            word = next(iter(words))
            if word.isascii() and len(sound := phonetic_key(word, 3)) >= 3:
                choices = [key for key in pending["ids"] if key in items and any(
                    sound == phonetic_key(token, 3)
                    for alias in normalized_aliases(tuple(items[key]["aliases"])) for token in alias.split()
                    if token.isascii()
                )]
        if len(choices) == 1 and intent == "UNKNOWN_INTENT":
            hits = [(0, len(text), choices[0])]
            intent = "ADD_ITEM"
    if intent not in MUTATIONS | ITEM_QUERIES | {"UNKNOWN_INTENT"}:
        ambiguous.clear()
    if intent == "UNKNOWN_INTENT" and has(text, "another") and not has(text, "hedge") and not has(text, "negated_add"):
        intent = "ADD_ITEM"
    if intent == "UNKNOWN_INTENT" and ambiguous:
        leftovers = text
        for term in GENERIC:
            for phrase in VOCABULARY[term]:
                leftovers = re.sub(r"(?:^| )" + re.escape(phrase) + r"(?= |$)", " ", leftovers)
        if all(token in QUANTITIES or token.isdecimal() for token in leftovers.split()):
            intent = "ADD_ITEM"

    count = spoken_quantity(raw, text) if intent in MUTATIONS else None
    unresolved_quantity = None
    if intent in MUTATIONS and len(ambiguous_hits) == 1:
        a, b = next(iter(ambiguous_hits))
        extracted = quantities(raw, text, sorted([*hits, (a, b, "")]))
        unresolved_quantity = next(q for key, q in extracted if not key)
        actions = [(key, q) for key, q in extracted if key]
    else:
        actions = quantities(raw, text, hits) if intent in MUTATIONS else [(key, None) for _, _, key in hits]
    existing = context.get("last_item")
    options = pending["ids"] if pending and pending.get("ids") else context.get("recommendations", [])
    ordinal = next((i for i, word in enumerate(("first", "second", "third")) if has(text, word)), None)
    if (not actions and not ambiguous and ordinal is not None and not has(text, "negated_add")
            and not has(text, "hedge") and intent in MUTATIONS | ITEM_QUERIES | {"UNKNOWN_INTENT"}):
        if intent == "UNKNOWN_INTENT" and (has(text, "add") or has(text, "reference") and has(text, "another")
                                            or text in (
            *VOCABULARY["first"], *VOCABULARY["second"], *VOCABULARY["third"]
        )):
            intent = "ADD_ITEM"
        if intent in MUTATIONS | ITEM_QUERIES and ordinal < len(options) and options[ordinal] in items:
            actions = [(options[ordinal], count)]

    resolves_pending = bool(pending and len(actions) == 1 and actions[0][0] in pending["ids"]
                            and intent == "ADD_ITEM" and not ordering_signal(text))
    if resolves_pending:
        intent, instruction = pending["intent"], pending["instruction"]
        key, selected_quantity = actions[0]
        actions = [(ref["item_id"], ref["quantity"]) for ref in pending.get("references", []) if ref["item_id"] in items]
        actions.append((key, selected_quantity if selected_quantity is not None else pending.get("quantity")))
        ambiguous.clear()
    elif intent in MUTATIONS | ITEM_QUERIES:
        if intent in MUTATIONS - {"ADD_ITEM"}:
            had_generic = bool(ambiguous)
            ambiguous &= in_cart
            if not actions and not ambiguous and not had_generic and ordinal is None:
                if len(in_cart) == 1 or existing in in_cart and (has(text, "reference") or intent == "CHANGE_QUANTITY"):
                    actions = [(existing if existing in in_cart else next(iter(in_cart)), count)]
                elif intent != "REMOVE_ITEM" or has(text, "reference"):
                    ambiguous = in_cart.copy()
            if len(ambiguous) == 1 and not actions:
                actions = [(ambiguous.pop(), unresolved_quantity if ambiguous_hits else count)]
        elif (not actions and not ambiguous and ordinal is None and has(text, "reference") and existing in items
              and (not has(text, "another") or existing in in_cart)):
            actions = [(existing, count)]
        elif not actions and not ambiguous and intent == "ADD_ITEM" and has(text, "another"):
            if len(in_cart) == 1:
                actions = [(next(iter(in_cart)), count or 1)]
            else:
                ambiguous = in_cart.copy()

    base = ActionProposal(intent=intent, language=language)
    if intent == "UNKNOWN_INTENT":
        return base, None
    if intent in MUTATIONS and (len(ambiguous_hits) > 1 or (ambiguous and hits and
           missing_clause(text, [*hits, *((a, b, "") for a, b in ambiguous_hits)]))):
        return base, "unknown_item"
    if intent in MUTATIONS and not hits and ambiguous and not ambiguous_hits:
        unresolved_quantity = count
    if intent in MUTATIONS and actions and hits and missing_clause(text, hits) and not ambiguous:
        return base, "unknown_item"
    if intent in MUTATIONS and (any(q is not None and not 1 <= q <= 20 for _, q in actions)
                                or not actions and count is not None and not 1 <= count <= 20
                                or unresolved_quantity is not None and not 1 <= unresolved_quantity <= 20):
        return base, "quantity"
    if intent in MUTATIONS and (quantity_uncertain(text) or
            (intent == "CHANGE_QUANTITY" and count is None and not any(q for _, q in actions))):
        return ActionProposal(intent=intent, language=language, instruction=instruction,
                              references=tuple(DishReference(item_id=key) for key, _ in actions),
                              requires_clarification=True, needs_quantity=True), None
    if intent == "ASK_INGREDIENTS" and not actions and not ambiguous and has(text, "allergy"):
        return base, "allergy"
    if intent == "COMPARE_DISHES" and len({key for key, _ in actions}) < 2:
        return base, "compare_which"
    if intent in MUTATIONS | ITEM_QUERIES and not actions and not ambiguous:
        return ActionProposal(intent=intent, language=language, requires_clarification=True), None

    vegetarian = False if has(text, "nonveg") else True if has(text, "veg") else None
    try:
        return ActionProposal(
            intent=intent, language=language, instruction=instruction,
            references=tuple(DishReference(item_id=key, quantity=q) for key, q in actions),
            requires_clarification=bool(ambiguous), options=tuple(sorted(ambiguous)),
            unresolved_quantity=unresolved_quantity if ambiguous else None,
            filters=RecommendationFilters(
                vegetarian=vegetarian, category=category,
                maximum_price_paise=ceiling - 1 if ceiling is not None and ceiling > 0 else ceiling,
                spice_preference=instruction if instruction in {"mild", "extra_spicy"} else None,
            ),
            cheaper=has(text, "cheaper"),
            resolves_pending=resolves_pending,
        ), None
    except ValidationError:
        return ActionProposal(intent="UNKNOWN_INTENT", language=language), "unknown"
