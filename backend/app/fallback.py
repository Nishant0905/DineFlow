"""Optional Stage 3: a constrained proposer for requests every deterministic stage failed to understand.

Disabled by default -- DineFlow ships no language model and has no dependency on one. A provider is any
object with ``propose(utterance, language, menu, cart, focus) -> dict | None`` returning JSON-shaped data:

    {"kind": "order_change" | "other", "actions": [{"op": "add|remove|set|modify",
     "item": "<menu id>", "quantity": 1-20 | null, "preparation": "" | "mild" | ...}]}

A provider can only *propose*. ``validate`` (Stage 4) rejects anything that is not a well-formed edit of
real, available menu items and real cart lines, and the result then goes through exactly the same
atomic ``dialogue.commit`` as every other edit: prices come from menu rows, the cart version is bumped,
and any pending review is invalidated. There is no action for confirming, cancelling or placing an
order, for prices or totals, or for anything outside the session's own cart.
"""
from time import perf_counter

from .language import PREPARATION_CODES

OPS = {"add", "remove", "set", "modify"}
PREPARATIONS = {"", *PREPARATION_CODES}  # language.PREPARATION_CODES
MAX_ACTIONS = 6
MAX_WORDS = 40


def schema(items):
    """JSON schema for grammar-constrained decoding: menu ids are an enum, so ids cannot be invented."""
    return {
        "type": "object", "additionalProperties": False, "required": ["kind", "actions"],
        "properties": {
            "kind": {"enum": ["order_change", "other"]},
            "actions": {"type": "array", "maxItems": MAX_ACTIONS, "items": {
                "type": "object", "additionalProperties": False,
                "required": ["op", "item", "quantity", "preparation"],
                "properties": {"op": {"enum": sorted(OPS)}, "item": {"enum": sorted(items)},
                               "quantity": {"anyOf": [{"type": "integer", "minimum": 1, "maximum": 20},
                                                      {"type": "null"}]},
                               "preparation": {"enum": sorted(PREPARATIONS)}}}},
        },
    }


def validate(proposal, items, lines):
    """Stage 4: turn an untrusted proposal into planner operations, or reject it entirely."""
    if not isinstance(proposal, dict) or proposal.get("kind") != "order_change":
        return None
    actions = proposal.get("actions")
    if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS:
        return None
    in_cart = {line["item_id"] for line in lines}
    ops = []
    for action in actions:
        if not isinstance(action, dict) or set(action) - {"op", "item", "quantity", "preparation"}:
            return None
        op, key = action.get("op"), action.get("item")
        quantity, preparation = action.get("quantity"), action.get("preparation") or ""
        if op not in OPS or key not in items or preparation not in PREPARATIONS:
            return None
        if quantity is not None and (type(quantity) is not int or not 1 <= quantity <= 20):
            return None
        if preparation and preparation not in items[key]["customizations"]:
            return None
        if op == "add" and not items[key]["available"]:
            return None
        if op in {"remove", "set", "modify"} and key not in in_cart:
            return None
        if op == "set" and quantity is None:
            return None
        if op == "modify" and not preparation:
            return None
        ops.append({"op": op, "item": key, "qty": quantity if op != "add" else (quantity or 1),
                    "instruction": preparation if op in {"add", "modify"} else None, **({"from": None} if op == "modify" else {})})
    return ops


def eligible(text):
    return bool(text) and len(text.split()) <= MAX_WORDS


def consult(provider, raw, language, items, lines, memory):
    """Ask the provider; return (ops or None, latency_ms). Provider errors never reach the customer."""
    started = perf_counter()
    try:
        proposal = provider.propose(raw, language, items, lines, memory.get("focus", []))
    except Exception:  # noqa: BLE001 -- an optional model must fail closed, never break ordering.
        proposal = None
    return validate(proposal, items, lines), round((perf_counter() - started) * 1000, 1)
