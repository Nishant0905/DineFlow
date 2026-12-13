#!/usr/bin/env python3
"""Make a database written by the dietary-intelligence release readable by the f479c6a release, and back again.

f479c6a knows eight preparation codes (mild, extra_spicy, no_onion, less_sugar, no_sugar, salted, sweet, extra_chutney)
and "ask:<one of those>". This release stores more: several notes per line joined by "|", new kitchen requests
("ask:less_oil", "no_yogurt", ...) and dietary flags ("allergy:peanuts", "allergy_check:peanuts",
"intolerance:lactose", "diet:jain"). f479c6a cannot read those lines, and it has no kitchen allergy verification.

    python3 scripts/dietary-rollback.py check /path/to/dineflow.db   # what "down" would do; changes nothing
    python3 scripts/dietary-rollback.py down  /path/to/dineflow.db
    python3 scripts/dietary-rollback.py up    /path/to/dineflow.db

"down" REFUSES while any order that is still open (not COMPLETED or CANCELLED) has an allergy check or dietary notes:
f479c6a would show that ticket without its allergy verification or its notes, so the kitchen could prepare it unsafely.
Staff finish or cancel those orders first. Otherwise it sets every newer order-line note aside in a side table (old code
ignores it) and leaves those historical lines with the part f479c6a can show (one of its own options, or plain); open
carts with such notes are simplified the same way and their version is bumped, so they must be reviewed again (no
stale consent or pending dispatch survives). Menu nutrition / food facts columns, order_items.details and the
allergy_checks table stay: f479c6a never reads them. "up" puts the order notes back after upgrading again.
Run with the service stopped, on a copy first (docs/DIETARY_INTELLIGENCE.md#rollback). Never on the only backup.
"""
import sqlite3
import sys

STABLE = ("mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney")
READABLE = {"", *STABLE, *(f"ask:{c}" for c in STABLE)}
SIDE = """CREATE TABLE IF NOT EXISTS dietary_notes_rollback (
    order_item_id INTEGER PRIMARY KEY, instruction TEXT NOT NULL)"""
OPEN = ("NEW", "ACCEPTED", "PREPARING", "READY")


def simplest(instruction):
    """The part of a newer note f479c6a can show: its first own option (a spice level before a sugar level), else ''."""
    for token in instruction.split("|"):
        if token in READABLE:
            return token
    return ""


def blockers(db):
    marks = ",".join("?" * len(OPEN))
    checks = db.execute(f"""SELECT o.number, a.status FROM allergy_checks a JOIN orders o ON o.id=a.order_id
                            WHERE o.status IN ({marks})""", OPEN).fetchall() if table(db, "allergy_checks") else []
    noted = [row for row in db.execute(f"""SELECT o.number, i.instruction FROM order_items i JOIN orders o
                                           ON o.id=i.order_id WHERE o.status IN ({marks})""", OPEN).fetchall()
             if row[1] not in READABLE]
    return checks, noted


def table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def check(db):
    checks, noted = blockers(db)
    orders = [r for r in db.execute("SELECT id, instruction FROM order_items").fetchall() if r[1] not in READABLE]
    carts = [r for r in db.execute("SELECT id, instruction FROM cart_items").fetchall() if r[1] not in READABLE]
    return (f"open orders with allergy checks: {len(checks)}; open orders with newer notes: {len(noted)}; "
            f"order lines to set aside: {len(orders)}; open cart lines to simplify: {len(carts)}")


def down(db):
    checks, noted = blockers(db)
    if checks or noted:
        numbers = sorted({row[0] for row in checks + noted})
        raise SystemExit("Refused: finish or cancel these open orders first (allergy verification or dietary notes "
                         f"that f479c6a cannot show): {', '.join(numbers)}")
    db.execute(SIDE)
    moved = [r for r in db.execute("SELECT id, instruction FROM order_items").fetchall() if r[1] not in READABLE]
    db.executemany("INSERT OR REPLACE INTO dietary_notes_rollback VALUES (?, ?)", moved)
    db.executemany("UPDATE order_items SET instruction=? WHERE id=?", [(simplest(note), rid) for rid, note in moved])
    carts = set()
    for line_id, sid, item, qty, price, note in [r for r in db.execute(
            "SELECT id, session_id, item_id, quantity, unit_price_paise, instruction FROM cart_items").fetchall()
            if r[5] not in READABLE]:
        target = simplest(note)
        same = db.execute("SELECT id, quantity FROM cart_items WHERE session_id=? AND item_id=? AND instruction=? "
                          "AND id<>?", (sid, item, target, line_id)).fetchone()
        db.execute("DELETE FROM cart_items WHERE id=?", (line_id,))
        if same:
            db.execute("UPDATE cart_items SET quantity=? WHERE id=?", (min(20, same[1] + qty), same[0]))
        else:
            db.execute("INSERT INTO cart_items (id, session_id, item_id, quantity, unit_price_paise, instruction) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (line_id, sid, item, qty, price, target))
        carts.add(sid)
    db.executemany("UPDATE carts SET version=version+1, pending_version=NULL, dispatch_at=NULL WHERE session_id=?",
                   [(sid,) for sid in carts])
    return f"{len(moved)} order line note(s) set aside; {len(carts)} open cart(s) simplified and to be reviewed again"


def up(db):
    if not table(db, "dietary_notes_rollback"):
        return "nothing to restore"
    rows = db.execute("SELECT order_item_id, instruction FROM dietary_notes_rollback").fetchall()
    db.executemany("UPDATE order_items SET instruction=? WHERE id=?", [(note, row_id) for row_id, note in rows])
    db.execute("DROP TABLE dietary_notes_rollback")
    return f"{len(rows)} order line note(s) restored"


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"check", "down", "up"}:
        sys.exit(__doc__)
    connection = sqlite3.connect(sys.argv[2], isolation_level=None)
    connection.execute("BEGIN IMMEDIATE")
    try:
        print({"check": check, "down": down, "up": up}[sys.argv[1]](connection))
        connection.execute("COMMIT" if sys.argv[1] != "check" else "ROLLBACK")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
