"""Structured, per-session conversation memory.

The memory lives inside the session's own ``context`` JSON, so it is isolated per table session by
construction: nothing here is ever read from, or written to, another session's row. It only records
*referential* facts -- what was mentioned, recommended, added or changed -- so that "two of those",
"one of them" or "remove the last one" can be resolved. The cart, the confirmation state and the
order status are deliberately *not* copied here: they are always read back from SQLite (the single
source of truth) by ``snapshot()``, so memory can never drift from the real order.
"""
import os
import time

VERSION = 1
LIMIT_MENTIONS = 8
LIMIT_EVENTS = 12
# After this much silence, referential memory is dropped: a different party may now be sitting at
# the table (especially with a shared table device), so "those" must not resolve to a stranger's dish.
TTL_SECONDS = int(os.getenv("CONTEXT_TTL_SECONDS", "900"))
# Keys of the legacy flat context that are also referential and must expire with the memory.
EXPIRING_KEYS = ("clarify", "recommendations", "last_item", "preferences")


def blank(language="en-IN"):
    return {"v": VERSION, "turn": 0, "updated": None, "language": language, "mentioned": [],
            "focus": [], "recommended": [], "lead": None, "events": [], "last_review": None}


def load(context, language="en-IN", now=None):
    """Return the session's memory, expiring stale referential context first."""
    now = time.time() if now is None else now
    memory = context.get("memory")
    if not isinstance(memory, dict) or memory.get("v") != VERSION:
        memory = blank(language)
    elif memory.get("updated") is not None and now - memory["updated"] > TTL_SECONDS:
        memory = {**blank(language), "turn": memory.get("turn", 0), "expired_at": now}
        for key in EXPIRING_KEYS:
            context.pop(key, None)
    context["memory"] = memory
    return memory


def touch(memory, language, now=None):
    memory["turn"] += 1
    memory["updated"] = time.time() if now is None else now
    memory["language"] = language
    memory.pop("expired_at", None)


def mention(memory, ids, *, focus=True):
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return
    memory["mentioned"] = [i for i in memory["mentioned"] if i not in ids][-(LIMIT_MENTIONS - len(ids)):] + ids
    memory["mentioned"] = memory["mentioned"][-LIMIT_MENTIONS:]
    if focus:
        memory["focus"] = ids


def recommend(memory, ids):
    memory["recommended"] = list(ids)
    memory["recommended_turn"] = memory["turn"]
    memory["lead"] = ids[0] if ids else None
    mention(memory, ids[:1])


def fresh_suggestions(memory):
    """Dishes DineFlow suggested in its previous reply ("try the masala dosa" -> "ok, one dosa"); otherwise none.
    (remember() touches the memory before recording a recommendation, so during the next turn the numbers match.)"""
    return list(memory.get("recommended") or []) if memory.get("recommended_turn") == memory.get("turn") else []


def just_added(memory):
    """Dishes the previous turn added ("two masala dosas" -> "and one more dosa"): the immediate context."""
    return [e["item"] for e in memory.get("events", []) if e["turn"] == memory.get("turn") and e["delta"] > 0]


def lines_key(lines):
    return {(line["item_id"], line["instruction"]): line["quantity"] for line in lines}


def record_diff(memory, before, after, order_hint=()):
    """Log every per-line quantity change between two cart snapshots as events.

    Recording the committed *diff*, rather than what any parser intended, means memory reflects what
    actually happened, whichever path (voice planner, legacy parser or cart buttons) changed the cart.
    """
    old, new = lines_key(before), lines_key(after)
    changes = []
    for key in dict.fromkeys([*old, *new]):
        delta = new.get(key, 0) - old.get(key, 0)
        if delta:
            changes.append({"turn": memory["turn"], "item": key[0], "instruction": key[1],
                            "delta": delta, "quantity": new.get(key, 0)})
    rank = {item: index for index, item in enumerate(order_hint)}
    changes.sort(key=lambda change: rank.get(change["item"], -1))
    memory["events"] = (memory["events"] + changes)[-LIMIT_EVENTS:]
    if changes:
        mention(memory, [change["item"] for change in changes])
    return changes


def last_addition(memory, lines):
    """The most recent still-present addition, for "remove the last one"."""
    present = lines_key(lines)
    for event in reversed(memory["events"]):
        if event["delta"] > 0:
            if present.get((event["item"], event["instruction"]), 0) <= 0:
                return None
            return event
    return None


def snapshot(memory, context, current_cart, state, order=None):
    """The full structured conversational context, derived where possible from the database."""
    return {
        "turn": memory["turn"], "language": memory["language"],
        "mentioned": memory["mentioned"], "focus": memory["focus"],
        "recommendation": {"items": memory["recommended"], "lead": memory["lead"]},
        "recent_events": memory["events"][-5:],
        "pending_clarification": context.get("clarify"),
        "preferences": context.get("preferences", {}),
        "last_review": memory["last_review"],
        "cart": {"version": current_cart["version"], "total_paise": current_cart["total_paise"],
                 "lines": [(l["item_id"], l["quantity"], l["instruction"]) for l in current_cart["items"]]},
        "confirmation": {"awaiting": bool(current_cart["requires_confirmation"]), "state": state},
        "order_status": order["status"] if order else None,
    }
