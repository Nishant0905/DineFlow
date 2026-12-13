"""Multiple preparation notes per cart line (docs/DIETARY_INTELLIGENCE.md, "Preparation notes").

A cart or order line's ``instruction`` column holds one token or several joined with "|" in a canonical order, so the
same set of notes is always the same line (cart_items keeps UNIQUE(session, dish, instruction)). A single legacy code
("mild", "ask:no_onion") is unchanged, so ordinary orders store exactly what earlier releases stored.

Token kinds:
  <code>              a preparation option the restaurant lists for the dish (stored as is)
  ask:<code>          a known request the dish does not list: the kitchen sees "kitchen to confirm"
  allergy:<subject>   a declared allergy, shown prominently on the ticket
  allergy_check:<s>   that allergy conflicts with (or is unknown for) this dish: kitchen verification required
  intolerance:<s>     a declared intolerance (e.g. lactose), noted for the kitchen
  diet:<diet>         a declared diet (jain, vegan) for the kitchen
"""
from .language import ASK_PREFIX, PREPARATION_CODES

# New preparation requests (beyond the restaurant's option codes). Each names what it is about, so a dish whose
# recorded recipe has that ingredient gets it as a kitchen request; a dish whose recorded facts mark the ingredient
# fixed refuses it (it cannot honestly be promised).
REQUEST_CODES = ("no_garlic", "less_oil", "no_butter", "no_ghee", "no_yogurt", "no_dairy", "no_peanuts",
                 "no_cashews", "no_nuts", "no_egg", "no_sesame", "no_chutney", "extra_sugar", "less_salt")
REQUEST_SUBJECT = {"no_garlic": "garlic", "no_butter": "butter", "no_ghee": "ghee", "no_yogurt": "yogurt",
                   "no_dairy": "milk", "no_peanuts": "peanuts", "no_cashews": "cashews", "no_nuts": "tree_nuts",
                   "no_egg": "egg", "no_sesame": "sesame", "no_chutney": "chutney", "no_onion": "onion",
                   "no_sugar": "sugar", "less_sugar": "sugar", "extra_sugar": "sugar"}
ALL_CODES = (*PREPARATION_CODES, *REQUEST_CODES)
FLAG_PREFIXES = ("allergy:", "allergy_check:", "intolerance:", "diet:")
# Notes that cannot be on the same line: the newest one said wins.
EXCLUSIVE = ({"mild", "extra_spicy"}, {"less_sugar", "no_sugar", "extra_sugar", "sweet"}, {"extra_chutney", "no_chutney"})
SEPARATOR = "|"
_ORDER = {code: n for n, code in enumerate(ALL_CODES)}


def split(instruction):
    return [t for t in (instruction or "").split(SEPARATOR) if t]


def code_of(token):
    return token[len(ASK_PREFIX):] if token.startswith(ASK_PREFIX) else token


def is_flag(token):
    return token.startswith(FLAG_PREFIXES)


def _rank(token):
    if is_flag(token):
        prefix = token.split(":", 1)[0]
        return (2 if prefix == "allergy" else 3 if prefix == "allergy_check" else 4, token)
    return (1, f"{_ORDER.get(code_of(token), 99):03}{token}")


def join(tokens):
    """Canonical instruction string for a set of tokens (deduplicated; exclusive notes resolved, latest wins)."""
    kept = []
    for token in tokens:
        if not token:
            continue
        code = code_of(token)
        for group in EXCLUSIVE:
            if code in group:
                kept = [t for t in kept if code_of(t) not in group or code_of(t) == code]
        kept = [t for t in kept if code_of(t) != code or is_flag(t)]
        kept.append(token)
    return SEPARATOR.join(sorted(dict.fromkeys(kept), key=_rank))


def merge(instruction, *more):
    tokens = split(instruction)
    for extra in more:
        tokens += split(extra) if isinstance(extra, str) else list(extra or [])
    return join(tokens)


def without(instruction, codes):
    """The instruction with the given preparation codes (approved or ask:) taken off; flags are never removed here."""
    return join([t for t in split(instruction) if is_flag(t) or code_of(t) not in set(codes)])


def preparations(instruction):
    return [t for t in split(instruction) if not is_flag(t)]


def flags(instruction, prefix=None):
    return [t for t in split(instruction) if is_flag(t) and (prefix is None or t.startswith(prefix + ":"))]


def verification_subjects(instruction):
    return [t.split(":", 1)[1] for t in flags(instruction, "allergy_check")]


class Impossible(ValueError):
    """A requested removal of an ingredient the restaurant recorded as fixed for this dish."""

    def __init__(self, code, ingredient):
        super().__init__(code)
        self.code, self.ingredient = code, ingredient


def store(item, token):
    """How one token is stored on ``item``'s line: as is, as "ask:<code>", or refused.

    Restaurant options listed for the dish are stored as is; the new requests are stored as is when the restaurant
    recorded the ingredient as removable (or the request needs no ingredient), and as "ask:" otherwise. A removal of an
    ingredient recorded as fixed raises Impossible. Returns None for a token that does not apply to the dish at all."""
    from . import dietary
    if is_flag(token):
        return token
    code = code_of(token)
    if code in item.get("customizations") or []:
        return code
    if code not in REQUEST_CODES:
        return token  # Existing option codes keep ordering.stored_preparation's own rules (caller).
    facts = dietary.info(item)
    if code == "less_oil":
        method, medium = facts.get("cooking_method"), facts.get("cooking_medium")
        oil = dietary.value(item, "oil_ml")
        if (oil == 0 and method not in ("deep_fried", "shallow_fried", "griddled")) or (
                medium == "none" and method in ("none", "brewed", "steamed")):
            return None  # Nothing to reduce: no oil recorded for this dish.
        return ASK_PREFIX + code  # Possible, never promised: the kitchen decides how much less.
    if code in ("extra_sugar", "less_salt"):
        subject = "sugar" if code == "extra_sugar" else None
        if subject and not dietary.mentions(dietary.recorded_ingredients(item), subject):
            return None
        return ASK_PREFIX + code
    subject = REQUEST_SUBJECT[code]
    state, evidence = dietary.contains(item, subject)
    if state == "no":
        return None  # The restaurant recorded the dish without it: no request needed.
    can = dietary.removable(item, subject)
    if state == "yes" and can == "no":
        raise Impossible(code, ", ".join(evidence) or subject)
    return code if can == "yes" and state == "yes" else ASK_PREFIX + code
