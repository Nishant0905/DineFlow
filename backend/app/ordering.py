import json
import time
from uuid import uuid4

from .database import now
from .device import review_id

STATUS_NEXT = {
    "NEW": ("ACCEPTED", "CANCELLED"),
    "ACCEPTED": ("PREPARING", "CANCELLED"),
    "PREPARING": ("READY", "CANCELLED"),
    "READY": ("COMPLETED",),
    "COMPLETED": (),
    "CANCELLED": (),
}


class OrderProblem(ValueError):
    pass


def cart(db, sid):
    rows = db.execute(
        """SELECT ci.*, m.names, m.available, m.price_paise AS current_price_paise
        FROM cart_items ci JOIN menu_items m ON m.id=ci.item_id
        WHERE ci.session_id=? ORDER BY ci.rowid""", (sid,),
    )
    items = []
    for row in rows:
        item = dict(row)
        item["names"] = json.loads(item["names"])
        item["available"] = bool(item["available"])
        item["line_total_paise"] = item["quantity"] * item["unit_price_paise"]
        del item["session_id"]
        items.append(item)
    version = db.execute("""SELECT c.version, c.pending_version, c.dispatch_at, c.interruption_state, s.state,
                            json_extract(s.context, '$.review_challenge') AS review_id
                            FROM carts c JOIN customer_sessions s ON s.id=c.session_id
                            WHERE c.session_id=?""", (sid,)).fetchone()
    result = {"items": items, "total_paise": sum(i["line_total_paise"] for i in items),
              "version": version["version"], "requires_confirmation": version["pending_version"] is not None}
    if (version["dispatch_at"] is not None and version["pending_version"] == version["version"]
            and version["interruption_state"] is None):
        result["dispatch_in"] = max(0.0, round(version["dispatch_at"] - time.time(), 1))
        result["confirmation_state"] = "holding"
        if version["review_id"]:
            result["hold_id"] = review_id(version["review_id"])
    elif version["pending_version"] is not None:
        result["confirmation_state"] = "awaiting_confirmation"
    elif version["interruption_state"]:
        result["confirmation_state"] = version["interruption_state"]
    elif version["state"] == "ORDER_CONFIRMED":
        result["confirmation_state"] = "dispatched"
    return result


def invalidate(db, sid, state=None):
    # Any change to the cart withdraws consent and any pending dispatch with it.
    db.execute("""UPDATE carts SET version=version+1, pending_version=NULL, dispatch_at=NULL, interruption_id=NULL,
               interruption_state=CASE WHEN ?='ORDER_CONFIRMED' THEN NULL
                   WHEN dispatch_at IS NOT NULL OR interruption_state IS NOT NULL THEN 'cancelled' END
               WHERE session_id=?""", (state, sid))
    state = state or ("CART_ACTIVE" if cart(db, sid)["items"] else "BROWSING")
    db.execute("UPDATE customer_sessions SET state=? WHERE id=?", (state, sid))


def set_line(db, sid, item_id, quantity, price, instruction=""):
    if not 0 <= quantity <= 20:
        raise OrderProblem("quantity")
    if quantity == 0:
        db.execute("DELETE FROM cart_items WHERE session_id=? AND item_id=? AND instruction=?",
                   (sid, item_id, instruction))
        return
    db.execute(
        """INSERT INTO cart_items VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(session_id, item_id, instruction)
        DO UPDATE SET quantity=excluded.quantity, unit_price_paise=excluded.unit_price_paise""",
        (str(uuid4()), sid, item_id, quantity, price, instruction),
    )


def stored_preparation(item, instruction):
    """The preparation a cart line stores for ``instruction`` on ``item`` (docs/REAL_WORLD_VOICE.md).

    An option the restaurant lists for the dish is stored as is. A known option it does not list ("biryani without
    onion" when only mild/extra spicy are offered) is stored as "ask:<code>": the kitchen sees it marked "kitchen to
    confirm" and nobody promises it. Anything else is refused.

    Several notes ("less spicy|no_onion|extra_chutney", docs/DIETARY_INTELLIGENCE.md) are stored token by token in
    canonical order (notes.join); a note that does not apply to the dish is left off and reported for this turn
    (notes are never silently invented); removing an ingredient the restaurant recorded as fixed is refused."""
    from . import notes
    instruction = instruction or ""
    tokens = notes.split(instruction)
    if len(tokens) > 1 or any(notes.is_flag(t) or notes.code_of(t) in notes.REQUEST_CODES for t in tokens):
        kept = []
        for token in tokens:
            if notes.is_flag(token):
                kept.append(token)
                continue
            try:
                stored = notes.store(item, token)
            except notes.Impossible as exc:
                DROPPED_NOTES.get([]).append({"item": item["id"], "code": exc.code, "why": "fixed",
                                              "ingredient": exc.ingredient})
                raise OrderProblem("impossible_instruction") from exc
            if stored is not None and notes.code_of(stored) not in notes.REQUEST_CODES:
                try:
                    stored = _single_preparation(item, notes.code_of(stored) if stored.startswith("ask:") else stored)
                except OrderProblem:
                    stored = None
            if stored is None:
                DROPPED_NOTES.get([]).append({"item": item["id"], "code": notes.code_of(token), "why": "not_applicable"})
            else:
                kept.append(stored)
        return notes.join(kept)
    return _single_preparation(item, instruction)


# Notes left off this turn because they did not apply to the dish (reported in the reply; conversation.converse).
import contextvars as _contextvars  # noqa: E402
DROPPED_NOTES = _contextvars.ContextVar("dropped_notes", default=None)


def _single_preparation(item, instruction):
    from .language import ASK_PREFIX, PREPARATION_SUBJECTS
    if not instruction or instruction in item["customizations"]:
        return instruction
    code = instruction.removeprefix(ASK_PREFIX)
    if code in item["customizations"]:
        return code
    ingredients = item.get("ingredients") or []
    ingredients = ingredients.split("|") if isinstance(ingredients, str) else ingredients
    words = {word for ingredient in ingredients for word in ingredient.lower().split()}
    if words & set(PREPARATION_SUBJECTS.get(code, ())):
        return ASK_PREFIX + code
    raise OrderProblem("unsupported_instruction")


def add(db, sid, item, quantity, instruction=""):
    if not item["available"]:
        raise OrderProblem("unavailable")
    from . import dietary, notes
    try:
        required = dietary.notes_for(item)  # Empty unless this session established a dietary restriction.
    except dietary.DietaryConflict as exc:
        raise OrderProblem("dietary_conflict") from exc
    instruction = stored_preparation(item, notes.merge(instruction, required) if required else instruction)
    previous = next((i for i in cart(db, sid)["items"]
                     if i["item_id"] == item["id"] and i["instruction"] == instruction), None)
    set_line(db, sid, item["id"], quantity + (previous["quantity"] if previous else 0),
             item["price_paise"], instruction)


def verification_subjects(instruction):
    from .notes import verification_subjects as subjects
    return subjects(instruction)


def line_snapshot(db, line):
    """What this line meant when it was placed (historical snapshot): the dish's recorded ingredients and allergen
    facts and the notes. Written only for lines with notes, so an ordinary ticket stays ordinary. Later menu edits never
    change it."""
    if not line["instruction"]:
        return ""
    row = db.execute("SELECT ingredients, allergens, food_info FROM menu_items WHERE id=?", (line["item_id"],)).fetchone()
    if not row:
        return ""
    try:
        facts = json.loads(row["food_info"] or "{}")
    except ValueError:
        facts = {}
    keep = {k: facts[k] for k in ("marinade", "sauces", "toppings", "sides", "potential_allergens", "cross_contact",
                                  "allergen_info", "substitutions", "quality") if k in facts}
    return json.dumps({"ingredients": [x for x in row["ingredients"].split("|") if x],
                       "allergens": [x for x in row["allergens"].split("|") if x], **keep}, ensure_ascii=False)


def allergy_checks(db, oid):
    return [dict(r) for r in db.execute("""SELECT id, order_item_id, allergens, status, created_at, decided_at,
                                         decided_by, note FROM allergy_checks WHERE order_id=? ORDER BY id""", (oid,))]


def order_view(db, oid):
    row = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not row:
        return None
    result = dict(row)
    del result["session_id"], result["cart_version"]
    result["items"] = []
    checks = {c["order_item_id"]: c for c in allergy_checks(db, oid)}
    for row in db.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (oid,)):
        item = dict(row)
        item["names"] = json.loads(item["names"])
        details = item.pop("details", "")
        if details:
            item["details"] = json.loads(details)
        if item["id"] in checks:
            item["allergy_check"] = checks[item["id"]]
        result["items"].append(item)
    if checks:
        result["allergy_verification"] = ("PENDING" if any(c["status"] == "PENDING" for c in checks.values())
                                          else "REJECTED" if any(c["status"] == "REJECTED" for c in checks.values())
                                          else "VERIFIED")
    return result


def review_cart(db, sid):
    current = cart(db, sid)
    if not current["items"]:
        return "empty", current
    if any(not i["available"] for i in current["items"]):
        invalidate(db, sid)
        return "cart_unavailable", cart(db, sid)
    if any(i["unit_price_paise"] != i["current_price_paise"] for i in current["items"]):
        db.executemany("UPDATE cart_items SET unit_price_paise=? WHERE id=?",
                       [(i["current_price_paise"], i["id"]) for i in current["items"]])
        invalidate(db, sid)
        return "prices_changed", cart(db, sid)
    return None, current


def finalize(db, session):
    sid = session["id"]
    current = cart(db, sid)
    if current.get("confirmation_state") in {"recording", "processing"}:
        return "review_first", None
    if not current["requires_confirmation"]:
        if not current["items"] and session["last_order_id"]:
            return "already", order_view(db, session["last_order_id"])
        return "review_first", None
    pending = db.execute("SELECT pending_version FROM carts WHERE session_id=?", (sid,)).fetchone()[0]
    if pending != current["version"]:
        invalidate(db, sid)
        return "review_first", None
    problem, current = review_cart(db, sid)
    if problem:
        return problem, None
    oid = str(uuid4())
    sequence = db.execute("SELECT COALESCE(MAX(rowid), 0)+1 FROM orders").fetchone()[0]
    stamp = now()
    db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 'NEW', ?, ?, ?, ?)",
               (oid, f"DF-{sequence:04}", session["restaurant_id"], session["table_number"], sid,
                current["total_paise"], stamp, stamp, current["version"]))
    for i in current["items"]:
        line_id = db.execute(
            """INSERT INTO order_items
            (order_id,item_id,names,quantity,unit_price_paise,instruction,line_total_paise,details)
            VALUES (?,?,?,?,?,?,?,?)""",
            (oid, i["item_id"], json.dumps(i["names"], ensure_ascii=False), i["quantity"],
             i["unit_price_paise"], i["instruction"], i["line_total_paise"], line_snapshot(db, i)),
        ).lastrowid
        checks = verification_subjects(i["instruction"])
        if checks:
            # Allergy verification (docs/DIETARY_INTELLIGENCE.md): this line cannot be prepared until authorized
            # kitchen staff record the outcome. Created in the same transaction as the order, so it is never missed.
            db.execute("INSERT INTO allergy_checks (order_id, order_item_id, allergens, created_at) VALUES (?,?,?,?)",
                       (oid, line_id, "|".join(checks), stamp))
    db.execute("INSERT INTO order_status_history(order_id,status,changed_at) VALUES (?,'NEW',?)", (oid, stamp))
    db.execute("DELETE FROM cart_items WHERE session_id=?", (sid,))
    invalidate(db, sid, "ORDER_CONFIRMED")
    db.execute("UPDATE customer_sessions SET last_order_id=? WHERE id=?", (oid, sid))
    return "placed", order_view(db, oid)


# Spoken consent can be followed by a short hold before the kitchen sees anything (DISPATCH_HOLD_SECONDS): the
# reviewed cart and hold deadline persist in SQLite; no order row is created until dispatch.
def hold(db, session, seconds):
    """Start the pre-dispatch hold for a reviewed cart. Same checks as ``finalize``; returns (key, seconds)."""
    sid = session["id"]
    current = cart(db, sid)
    if not current["requires_confirmation"]:
        return ("already" if not current["items"] and session["last_order_id"] else "review_first"), None
    pending = db.execute("SELECT pending_version FROM carts WHERE session_id=?", (sid,)).fetchone()[0]
    if pending != current["version"]:
        invalidate(db, sid)
        return "review_first", None
    problem, current = review_cart(db, sid)
    if problem:
        return problem, None
    db.execute("UPDATE carts SET dispatch_at=COALESCE(dispatch_at, ?) WHERE session_id=?", (time.time() + seconds, sid))
    return "dispatch_pending", seconds


def holding(db, sid):
    row = db.execute("SELECT dispatch_at FROM carts WHERE session_id=?", (sid,)).fetchone()
    return row is not None and row["dispatch_at"] is not None


def stop_hold(db, sid):
    """Withdraw a pending dispatch: the consent is spent, the cart stays as it was and needs a new review."""
    changed = db.execute("""UPDATE carts SET dispatch_at=NULL, pending_version=NULL, interruption_id=NULL,
                           interruption_state='cancelled' WHERE session_id=? AND (dispatch_at IS NOT NULL
                           OR interruption_state IN ('recording', 'processing'))""", (sid,)).rowcount
    return bool(changed)


def interrupt_hold(db, session, recording_id, hold_id=None):
    """Consume the confirmation before recording, in the same write lock used for dispatch."""
    sid = session["id"]
    context = json.loads(session["context"])
    row = db.execute("SELECT interruption_id, interruption_state FROM carts WHERE session_id=?", (sid,)).fetchone()
    if row["interruption_id"] == recording_id and row["interruption_state"] in {"recording", "processing"}:
        return True  # Retry after a lost acknowledgement.
    challenge = context.get("review_challenge")
    if hold_id is not None and (not challenge or hold_id != review_id(challenge)):
        return False
    changed = db.execute("""UPDATE carts SET dispatch_at=NULL, pending_version=NULL,
                           interruption_id=?, interruption_state='recording'
                           WHERE session_id=? AND dispatch_at>? AND pending_version=version""",
                         (recording_id, sid, time.time())).rowcount
    if changed:
        for key in ("review_challenge", "review_issued_at", "review_playback_until", "consent_recheck"):
            context.pop(key, None)
        db.execute("UPDATE customer_sessions SET state='CART_ACTIVE', context=? WHERE id=?", (json.dumps(context), sid))
    return bool(changed)


def advance_interruption(db, sid, recording_id, before, after):
    return bool(db.execute("""UPDATE carts SET interruption_state=? WHERE session_id=?
                              AND interruption_id=? AND interruption_state=?""",
                           (after, sid, recording_id, before)).rowcount)


def dispatch_due(db, sid=None, at=None):
    """Place every held order whose deadline has passed (or just ``sid``'s). Runs inside the caller's write
    transaction; ``finalize`` re-validates the reviewed cart version, so a hold can only ever produce the order the
    customer heard reviewed, exactly once. Returns [(session id, key, order)]."""
    at = time.time() if at is None else at
    rows = db.execute("SELECT session_id FROM carts WHERE dispatch_at<=? AND interruption_state IS NULL"
                      + (" AND session_id=?" if sid else ""), (at, sid) if sid else (at,)).fetchall()
    placed = []
    for row in rows:
        session = db.execute("SELECT * FROM customer_sessions WHERE id=?", (row["session_id"],)).fetchone()
        db.execute("UPDATE carts SET dispatch_at=NULL WHERE session_id=?", (row["session_id"],))
        key, order = finalize(db, session)
        context = json.loads(session["context"])
        for name in ("review_challenge", "review_issued_at", "review_playback_until"):
            context.pop(name, None)
        context["dispatched"] = {"key": key, "order_id": order["id"] if order else None, "at": at}
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), row["session_id"]))
        placed.append((row["session_id"], key, order))
    return placed


# A customer may cancel its own order by voice only while the kitchen has not accepted it, and only this long
# after placing it (the "placed" reply promises two minutes). Afterwards it is a staff decision.
CUSTOMER_CANCEL_SECONDS = 120


def customer_cancel(db, sid, oid):
    """("order_cancelled" | "order_cancel_too_late" | "no_order", order). Only the session's own last order."""
    from datetime import datetime, timezone
    order = order_view(db, oid) if oid else None
    if not order:
        return "no_order", None
    if order["status"] == "CANCELLED":
        return "order_cancelled", order
    placed = datetime.fromisoformat(order["created_at"])
    placed = placed if placed.tzinfo else placed.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - placed).total_seconds()
    if order["status"] != "NEW" or age > CUSTOMER_CANCEL_SECONDS:
        return "order_cancel_too_late", order
    return "order_cancelled", update_status(db, oid, "CANCELLED")


def update_status(db, oid, target):
    order = order_view(db, oid)
    if not order or target == order["status"]:
        return order
    if target not in STATUS_NEXT[order["status"]]:
        raise OrderProblem("Invalid kitchen status transition.")
    if target in ("PREPARING", "READY", "COMPLETED") and order.get("allergy_verification") == "PENDING":
        # An order with an unresolved allergy verification never becomes a normal preparation ticket.
        raise OrderProblem("Record the allergy verification before preparing this order.")
    stamp = now()
    db.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?", (target, stamp, oid))
    db.execute("INSERT INTO order_status_history(order_id,status,changed_at) VALUES (?,?,?)", (oid, target, stamp))
    return order_view(db, oid)


def verify_allergy(db, check_id, outcome, user, note=""):
    """Record a kitchen allergy verification (authorized staff only; main.py checks the role). VERIFIED means the kitchen
    confirmed it can prepare the line for the declared allergy, considering ingredients, preparation and cross-contact.
    REJECTED means it cannot: the line is flagged and a staff request is opened so a person offers an alternative."""
    row = db.execute("SELECT * FROM allergy_checks WHERE id=?", (check_id,)).fetchone()
    if not row:
        return None
    if row["status"] != "PENDING":
        raise OrderProblem("This allergy verification was already recorded.")
    order = db.execute("SELECT * FROM orders WHERE id=?", (row["order_id"],)).fetchone()
    if order["status"] in ("CANCELLED", "COMPLETED"):
        raise OrderProblem("This order is closed.")
    stamp = now()
    db.execute("UPDATE allergy_checks SET status=?, decided_at=?, decided_by=?, note=? WHERE id=? AND status='PENDING'",
               (outcome, stamp, user, note[:200], check_id))
    if outcome == "REJECTED":
        line = db.execute("SELECT names FROM order_items WHERE id=?", (row["order_item_id"],)).fetchone()
        dish = json.loads(line["names"]).get("en-IN", "")
        session = db.execute("SELECT language FROM customer_sessions WHERE id=?", (order["session_id"],)).fetchone()
        # The existing staff workflow carries the follow-up: a person goes to the table with an alternative. Only the
        # dish and the allergen are written (no customer conversation).
        db.execute("""INSERT INTO staff_requests (session_id, table_number, reason, language, status, created_at, detail)
                   VALUES (?, ?, 'allergy_rejected', ?, 'OPEN', ?, ?)""",
                   (order["session_id"], order["table_number"], session["language"] if session else "en-IN", stamp,
                    f'{dish}: kitchen cannot accommodate {row["allergens"].replace("|", ", ")} allergy'))
    return order_view(db, row["order_id"])
