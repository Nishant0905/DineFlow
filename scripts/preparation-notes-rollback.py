#!/usr/bin/env python3
"""Make a database written by the real-world voice release readable by the a2121b4 release, and back again.

The a2121b4 code and screens know four preparation codes (mild, extra_spicy, no_onion, no_sugar). A cart or order
line with a newer code ("salted", "less_sugar", "ask:no_onion", ...) makes its conversation turn and kitchen screen
fail. Before starting a2121b4 on such a database:

    python3 scripts/preparation-notes-rollback.py down /path/to/dineflow.db

sets those notes aside in a side table (old code ignores it) and leaves the lines plain: an order's note moves to
the side table; an open cart's note is dropped, the line merged with any plain line of the same dish, and that cart
must be reviewed again (its version is bumped, so no stale consent or pending dispatch survives). After upgrading
again,

    python3 scripts/preparation-notes-rollback.py up /path/to/dineflow.db

puts the orders' notes back. Run it with the service stopped, on a backup copy first (docs/REAL_WORLD_VOICE.md).
Everything else the release added (menu columns, options, staff-added and archived dishes) is already compatible.
"""
import sqlite3
import sys

OLD = ("", "mild", "extra_spicy", "no_onion", "no_sugar")
SIDE = """CREATE TABLE IF NOT EXISTS preparation_notes_rollback (
    order_item_id INTEGER PRIMARY KEY, instruction TEXT NOT NULL)"""


def down(db):
    db.execute(SIDE)
    marks = ",".join("?" * len(OLD))
    moved = db.execute(f"SELECT id, instruction FROM order_items WHERE instruction NOT IN ({marks})", OLD).fetchall()
    db.executemany("INSERT OR REPLACE INTO preparation_notes_rollback VALUES (?, ?)", moved)
    db.executemany("UPDATE order_items SET instruction='' WHERE id=?", [(row[0],) for row in moved])
    carts = set()
    for line_id, sid, item, qty, price in db.execute(
            f"SELECT id, session_id, item_id, quantity, unit_price_paise FROM cart_items WHERE instruction NOT IN ({marks})",
            OLD).fetchall():
        plain = db.execute("SELECT id, quantity FROM cart_items WHERE session_id=? AND item_id=? AND instruction=''",
                           (sid, item)).fetchone()
        db.execute("DELETE FROM cart_items WHERE id=?", (line_id,))
        if plain:
            db.execute("UPDATE cart_items SET quantity=? WHERE id=?", (min(20, plain[1] + qty), plain[0]))
        else:
            db.execute("INSERT INTO cart_items VALUES (?, ?, ?, ?, ?, '')", (line_id, sid, item, qty, price))
        carts.add(sid)
    db.executemany("UPDATE carts SET version=version+1, pending_version=NULL, dispatch_at=NULL WHERE session_id=?",
                   [(sid,) for sid in carts])
    return f"{len(moved)} order line note(s) set aside; {len(carts)} open cart(s) simplified and to be reviewed again"


def up(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='preparation_notes_rollback'").fetchone():
        return "nothing to restore"
    rows = db.execute("SELECT order_item_id, instruction FROM preparation_notes_rollback").fetchall()
    db.executemany("UPDATE order_items SET instruction=? WHERE id=? AND instruction=''",
                   [(note, row_id) for row_id, note in rows])
    db.execute("DROP TABLE preparation_notes_rollback")
    return f"{len(rows)} order line note(s) restored"


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"down", "up"}:
        sys.exit(__doc__)
    connection = sqlite3.connect(sys.argv[2], isolation_level=None)
    connection.execute("BEGIN IMMEDIATE")
    try:
        print((down if sys.argv[1] == "down" else up)(connection))
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
