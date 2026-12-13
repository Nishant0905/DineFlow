import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .clock import parse_windows
from .language import descriptions
from .languages import CODES as LANGUAGE_CODES
from .seed import MEAL_PERIODS, PREPARATION_ADDITIONS, TAG_ADDITIONS, seed
from .food_data import DEMO_FOOD_INFO, DEMO_NUTRITION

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
    ingredients TEXT NOT NULL, allergens TEXT NOT NULL, customizations TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '', meal_periods TEXT NOT NULL DEFAULT '', serving_hours TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS restaurant_settings (
    restaurant_id INTEGER PRIMARY KEY REFERENCES restaurants(id), timezone TEXT NOT NULL,
    meal_periods TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schema_steps (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL);
-- Optional cloud provider spend (docs/SARVAM.md): counters only, never audio, text or keys.
CREATE TABLE IF NOT EXISTS provider_usage (
    month TEXT NOT NULL, service TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0,
    units INTEGER NOT NULL DEFAULT 0, cost_millipaise INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (month, service)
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
    version INTEGER NOT NULL DEFAULT 0, pending_version INTEGER, dispatch_at REAL,
    interruption_id TEXT, interruption_state TEXT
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
CREATE TABLE IF NOT EXISTS staff_requests (
    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES customer_sessions(id),
    table_number INTEGER NOT NULL, reason TEXT NOT NULL, language TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','RESOLVED')),
    created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS staff_requests_open ON staff_requests(status, created_at);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, restaurant_id INTEGER NOT NULL DEFAULT 1, table_number INTEGER,
    token_hash TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','REVOKED')),
    session_id TEXT REFERENCES customer_sessions(id), language TEXT NOT NULL DEFAULT 'auto',
    last_request_id TEXT, last_response TEXT, created_at TEXT NOT NULL, last_seen TEXT
);
CREATE TABLE IF NOT EXISTS staff_users (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','kitchen','service')), active INTEGER NOT NULL DEFAULT 1,
    demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, last_login TEXT
);
-- Kitchen allergy verification (docs/DIETARY_INTELLIGENCE.md): one row per placed order line that carries a declared
-- allergy with a known conflict or unknown information. The kitchen cannot start the order while any row is PENDING.
CREATE TABLE IF NOT EXISTS allergy_checks (
    id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    order_item_id INTEGER NOT NULL UNIQUE REFERENCES order_items(id), allergens TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','VERIFIED','REJECTED')),
    created_at TEXT NOT NULL, decided_at TEXT, decided_by TEXT, note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS allergy_checks_order ON allergy_checks(order_id, status);
-- Restaurant analytics (docs/ANALYTICS.md): one row per conversation turn, recorded since this release. Counters and
-- labels only: never transcripts, audio, names, table allergies or any customer detail. Additive (older releases ignore it).
CREATE TABLE IF NOT EXISTS analytics_events (
    id INTEGER PRIMARY KEY, restaurant_id INTEGER NOT NULL, session_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'web', voice INTEGER NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT '',
    route TEXT NOT NULL DEFAULT 'local', intent TEXT NOT NULL DEFAULT '', clarification INTEGER NOT NULL DEFAULT 0,
    dietary TEXT NOT NULL DEFAULT '', nutrition INTEGER NOT NULL DEFAULT 0, preparation INTEGER NOT NULL DEFAULT 0,
    grp TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS analytics_events_time ON analytics_events(restaurant_id, occurred_at);
CREATE TABLE IF NOT EXISTS staff_sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES staff_users(id),
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT
);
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
        migrate(db)
    with connection(path, write=True) as db:
        seed(db)


def migrate(db):
    """Additive, idempotent migrations for databases created by earlier releases."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(menu_items)")}
    if "tags" not in columns:
        db.execute("ALTER TABLE menu_items ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
    # Menu management (docs/MENU_MANAGEMENT.md): diet ('' = not stated, veg, non_veg, egg) and archiving. Additive with
    # defaults: an earlier release ignores both columns, and an archived dish is also stored unavailable, so a rolled-
    # back image never offers it.
    if "diet" not in columns:
        db.execute("ALTER TABLE menu_items ADD COLUMN diet TEXT NOT NULL DEFAULT ''")
    if "archived" not in columns:
        db.execute("ALTER TABLE menu_items ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
    for column in ("meal_periods", "serving_hours"):
        if column not in columns:
            db.execute(f"ALTER TABLE menu_items ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            if column == "meal_periods":
                # Only when the column is new: existing rows get the demo restaurant's configuration once. Later
                # staff edits (including clearing it) are never overwritten.
                db.executemany("UPDATE menu_items SET meal_periods=? WHERE id=?",
                               [(value, key) for key, value in MEAL_PERIODS.items()])
    db.execute("CREATE TABLE IF NOT EXISTS schema_steps (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if not db.execute("SELECT 1 FROM schema_steps WHERE name='tags_filling'").fetchone():
        # One-time additive step: the "filling" descriptor joins whatever tags each dish already has.
        for key, tag in TAG_ADDITIONS:
            row = db.execute("SELECT tags FROM menu_items WHERE id=?", (key,)).fetchone()
            if row and tag not in row[0].split("|"):
                db.execute("UPDATE menu_items SET tags=? WHERE id=?", ("|".join(filter(None, [row[0], tag])), key))
        db.execute("INSERT INTO schema_steps VALUES ('tags_filling', ?)", (now(),))
    if not db.execute("SELECT 1 FROM schema_steps WHERE name='preparation_options_2026_12'").fetchone():
        # One-time additive step (docs/REAL_WORLD_VOICE.md): the demo dishes gain the owner's preparation examples,
        # appended to whatever options staff already set. Data only; no column changes.
        for key, option in PREPARATION_ADDITIONS:
            row = db.execute("SELECT customizations FROM menu_items WHERE id=?", (key,)).fetchone()
            if row and option not in row[0].split("|"):
                db.execute("UPDATE menu_items SET customizations=? WHERE id=?",
                           ("|".join(filter(None, [row[0], option])), key))
        db.execute("INSERT INTO schema_steps VALUES ('preparation_options_2026_12', ?)", (now(),))
    if "languages" not in {row[1] for row in db.execute("PRAGMA table_info(restaurant_settings)")}:
        # Customer languages chosen by the administrator (languages.py); empty = the deployment default.
        db.execute("ALTER TABLE restaurant_settings ADD COLUMN languages TEXT NOT NULL DEFAULT ''")
    cart_columns = {row[1] for row in db.execute("PRAGMA table_info(carts)")}
    if "dispatch_at" not in cart_columns:
        db.execute("ALTER TABLE carts ADD COLUMN dispatch_at REAL")
    if "interruption_id" not in cart_columns:
        db.execute("ALTER TABLE carts ADD COLUMN interruption_id TEXT")
    if "interruption_state" not in cart_columns:
        db.execute("ALTER TABLE carts ADD COLUMN interruption_state TEXT")
    # Dietary intelligence (docs/DIETARY_INTELLIGENCE.md): optional JSON metadata per dish ('' = nothing recorded, which
    # always reads as unknown, never as zero or allergen-free) and a per-line snapshot of what the kitchen was told.
    # Additive with defaults: an earlier release ignores all three columns.
    columns = {row[1] for row in db.execute("PRAGMA table_info(menu_items)")}
    for column in ("nutrition", "food_info"):
        if column not in columns:
            db.execute(f"ALTER TABLE menu_items ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    if "details" not in {row[1] for row in db.execute("PRAGMA table_info(order_items)")}:
        db.execute("ALTER TABLE order_items ADD COLUMN details TEXT NOT NULL DEFAULT ''")
    if not db.execute("SELECT 1 FROM schema_steps WHERE name='dietary_demo_2026_12'").fetchone():
        # One-time data step: the demo dishes gain clearly labelled demonstration estimates, only where nothing was
        # recorded yet (a staff edit is never overwritten; prices, names and availability are not touched).
        for key, value in DEMO_NUTRITION.items():
            db.execute("UPDATE menu_items SET nutrition=? WHERE id=? AND nutrition=''", (json.dumps(value), key))
        for key, value in DEMO_FOOD_INFO.items():
            db.execute("UPDATE menu_items SET food_info=? WHERE id=? AND food_info=''", (json.dumps(value), key))
        db.execute("INSERT INTO schema_steps VALUES ('dietary_demo_2026_12', ?)", (now(),))
    columns = {row[1] for row in db.execute("PRAGMA table_info(staff_requests)")}
    for column in ("attended_at", "attended_by", "resolved_by", "detail"):
        if column not in columns:
            db.execute(f"ALTER TABLE staff_requests ADD COLUMN {column} TEXT")


def menu(db, restaurant=1, archived=False):
    """The restaurant's dishes, read fresh from the database on every call: a dish added, edited or archived on the
    Manage screen is what the very next voice turn, search, recommendation and cart see (no cache, no restart).

    Archived dishes are left out, except one still in some customer's cart (shown there as unavailable, so it can be
    removed and is never dispatched); ``archived=True`` (the Manage screen) lists them all."""
    aliases = {}
    for row in db.execute("SELECT item_id, alias FROM menu_item_aliases ORDER BY alias"):
        aliases.setdefault(row["item_id"], []).append(row["alias"])
    items = []
    hidden = "" if archived else " AND (archived=0 OR id IN (SELECT item_id FROM cart_items))"
    for row in db.execute(f"SELECT * FROM menu_items WHERE restaurant_id=?{hidden} ORDER BY rowid", (restaurant,)):
        item = dict(row)
        item["names"] = json.loads(item["names"])
        english = item["names"].get("en-IN") or item["id"]
        for code in LANGUAGE_CODES:  # A staff-added dish may have only an English name: it is said in English.
            item["names"].setdefault(code, english)
        item["archived"] = bool(item.get("archived"))
        item["diet"] = item.get("diet") or ("veg" if item["vegetarian"] else "non_veg")
        item["descriptions"] = descriptions(item["id"], item["description"])
        for key in ("ingredients", "allergens", "customizations", "tags", "meal_periods"):
            item[key] = item[key].split("|") if item[key] else []
        try:
            item["serving_windows"] = parse_windows(item["serving_hours"])
        except ValueError:
            item["serving_windows"] = []  # Validated on write; an unreadable legacy value never blocks ordering.
        item["available"] = bool(item["available"])
        item["vegetarian"] = bool(item["vegetarian"])
        item["aliases"] = aliases.get(item["id"], [])
        for key in ("nutrition", "food_info"):
            try:
                item[key] = json.loads(item.get(key) or "{}")
            except ValueError:
                item[key] = {}  # Validated on write; an unreadable legacy value reads as "nothing recorded".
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
