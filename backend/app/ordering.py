import json
from uuid import uuid4

from .database import now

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
    version = db.execute("SELECT version, pending_version FROM carts WHERE session_id=?", (sid,)).fetchone()
    return {"items": items, "total_paise": sum(i["line_total_paise"] for i in items),
            "version": version["version"], "requires_confirmation": version["pending_version"] is not None}


def invalidate(db, sid, state=None):
    db.execute("UPDATE carts SET version=version+1, pending_version=NULL WHERE session_id=?", (sid,))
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


def add(db, sid, item, quantity, instruction=""):
    if not item["available"]:
        raise OrderProblem("unavailable")
    if instruction and instruction not in item["customizations"]:
        raise OrderProblem("unsupported_instruction")
    previous = next((i for i in cart(db, sid)["items"]
                     if i["item_id"] == item["id"] and i["instruction"] == instruction), None)
    set_line(db, sid, item["id"], quantity + (previous["quantity"] if previous else 0),
             item["price_paise"], instruction)


def order_view(db, oid):
    row = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not row:
        return None
    result = dict(row)
    del result["session_id"], result["cart_version"]
    result["items"] = []
    for row in db.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (oid,)):
        item = dict(row)
        item["names"] = json.loads(item["names"])
        result["items"].append(item)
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
    db.executemany(
        """INSERT INTO order_items
        (order_id,item_id,names,quantity,unit_price_paise,instruction,line_total_paise)
        VALUES (?,?,?,?,?,?,?)""",
        [(oid, i["item_id"], json.dumps(i["names"], ensure_ascii=False), i["quantity"],
          i["unit_price_paise"], i["instruction"], i["line_total_paise"]) for i in current["items"]],
    )
    db.execute("INSERT INTO order_status_history(order_id,status,changed_at) VALUES (?,'NEW',?)", (oid, stamp))
    db.execute("DELETE FROM cart_items WHERE session_id=?", (sid,))
    invalidate(db, sid, "ORDER_CONFIRMED")
    db.execute("UPDATE customer_sessions SET last_order_id=? WHERE id=?", (oid, sid))
    return "placed", order_view(db, oid)


def update_status(db, oid, target):
    order = order_view(db, oid)
    if not order or target == order["status"]:
        return order
    if target not in STATUS_NEXT[order["status"]]:
        raise OrderProblem("Invalid kitchen status transition.")
    stamp = now()
    db.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?", (target, stamp, oid))
    db.execute("INSERT INTO order_status_history(order_id,status,changed_at) VALUES (?,?,?)", (oid, target, stamp))
    return order_view(db, oid)
