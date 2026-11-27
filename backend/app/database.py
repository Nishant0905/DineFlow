import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .language import descriptions
from .seed import seed

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, fictional INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tables (
    restaurant_id INTEGER REFERENCES restaurants(id), number INTEGER,
    PRIMARY KEY(restaurant_id, number)
);
CREATE TABLE IF NOT EXISTS menu_categories (
    id TEXT PRIMARY KEY, restaurant_id INTEGER REFERENCES restaurants(id), names TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_items (
    id TEXT PRIMARY KEY, restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
    category TEXT NOT NULL REFERENCES menu_categories(id), names TEXT NOT NULL,
    description TEXT NOT NULL, price_paise INTEGER NOT NULL CHECK(price_paise > 0),
    vegetarian INTEGER NOT NULL, available INTEGER NOT NULL,
    ingredients TEXT NOT NULL, allergens TEXT NOT NULL, customizations TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_item_aliases (
    item_id TEXT REFERENCES menu_items(id), alias TEXT NOT NULL, PRIMARY KEY(item_id, alias)
);
CREATE TABLE IF NOT EXISTS customer_sessions (
    id TEXT PRIMARY KEY, restaurant_id INTEGER NOT NULL, table_number INTEGER NOT NULL,
    language TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'IDLE', context TEXT NOT NULL DEFAULT '{}',
    last_order_id TEXT, created_at TEXT NOT NULL,
    FOREIGN KEY(restaurant_id, table_number) REFERENCES tables(restaurant_id, number)
);
CREATE TABLE IF NOT EXISTS carts (
    session_id TEXT PRIMARY KEY REFERENCES customer_sessions(id),
    version INTEGER NOT NULL DEFAULT 0, pending_version INTEGER
);
CREATE TABLE IF NOT EXISTS cart_items (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES carts(session_id),
    item_id TEXT NOT NULL REFERENCES menu_items(id), quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 20),
    unit_price_paise INTEGER NOT NULL, instruction TEXT NOT NULL DEFAULT '',
    UNIQUE(session_id, item_id, instruction)
);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY, number TEXT NOT NULL UNIQUE, restaurant_id INTEGER NOT NULL,
    table_number INTEGER NOT NULL, session_id TEXT NOT NULL REFERENCES customer_sessions(id),
    status TEXT NOT NULL, total_paise INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    cart_version INTEGER NOT NULL, UNIQUE(session_id, cart_version),
    FOREIGN KEY(restaurant_id, table_number) REFERENCES tables(restaurant_id, number)
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    item_id TEXT NOT NULL REFERENCES menu_items(id), names TEXT NOT NULL, quantity INTEGER NOT NULL,
    unit_price_paise INTEGER NOT NULL, instruction TEXT NOT NULL, line_total_paise INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS order_status_history (
    id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    status TEXT NOT NULL, changed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_recent ON orders(created_at DESC);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextmanager
def connection(path, write=False):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    with connection(path, write=True) as db:
        seed(db)


def menu(db, restaurant=1):
    aliases = {}
    for row in db.execute("SELECT item_id, alias FROM menu_item_aliases ORDER BY alias"):
        aliases.setdefault(row["item_id"], []).append(row["alias"])
    items = []
    for row in db.execute("SELECT * FROM menu_items WHERE restaurant_id=? ORDER BY rowid", (restaurant,)):
        item = dict(row)
        item["names"] = json.loads(item["names"])
        item["descriptions"] = descriptions(item["id"], item["description"])
        for key in ("ingredients", "allergens", "customizations"):
            item[key] = item[key].split("|") if item[key] else []
        item["available"] = bool(item["available"])
        item["vegetarian"] = bool(item["vegetarian"])
        item["aliases"] = aliases.get(item["id"], [])
        items.append(item)
    return items


def popular_items(db, restaurant):
    # Count only completed tickets and require repeat purchases before calling a dish popular.
    completed = db.execute(
        "SELECT COUNT(*) FROM orders WHERE restaurant_id=? AND status='COMPLETED'", (restaurant,),
    ).fetchone()[0]
    if completed < 5:
        return []
    return [r["item_id"] for r in db.execute("""
        SELECT i.item_id FROM order_items i JOIN orders o ON i.order_id=o.id
        WHERE o.restaurant_id=? AND o.status='COMPLETED'
        GROUP BY i.item_id HAVING COUNT(DISTINCT o.id)>=3
        ORDER BY SUM(i.quantity) DESC, i.item_id
    """, (restaurant,))]
