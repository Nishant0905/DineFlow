"""Staff authentication and role-based authorization (docs/SECURITY.md, "Staff accounts").

- Passwords: scrypt (stdlib ``hashlib.scrypt``, N=2^14, r=8, p=1) with a per-user random salt.
- Sessions: a random token in an HttpOnly, SameSite=Strict cookie (or ``Authorization: Bearer`` for scripts);
  only its SHA-256 is stored, with an absolute expiry. Logout and deactivation revoke immediately.
- Cookie-authenticated writes must carry ``X-Requested-With: dineflow`` (a custom header cannot be sent
  cross-site without a CORS preflight, which this server never grants): defence in depth beside SameSite.
- Roles: ``admin`` (everything), ``kitchen`` (orders, availability, staff requests), ``service`` (read orders,
  staff requests, reset a table device for a new party). Customers never have accounts: a customer session is
  the capability, and table devices authenticate with their own tokens (backend/app/device.py).
- First run: with no staff accounts, a one-time setup code is printed to the server log; whoever can read the
  server's log creates the first administrator with it. No password is hardcoded.
- Demo: ``DINEFLOW_DEMO_STAFF=1`` (docker-compose.demo.yml) seeds clearly marked demo accounts with published
  passwords for local demonstrations. Without that variable, or with ``DINEFLOW_ENV=production``, every demo
  account is deactivated at startup, so a demo database cannot silently carry known passwords into another
  configuration.
"""
import base64
import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone

from .database import now

log = logging.getLogger("uvicorn.error")
ROLES = ("admin", "kitchen", "service")
PERMISSIONS = {
    "orders:read": {"admin", "kitchen", "service"},
    "orders:status": {"admin", "kitchen"},
    "menu:read": {"admin", "kitchen", "service"},
    "menu:availability": {"admin", "kitchen"},
    "menu:edit": {"admin"},
    "staff_requests": {"admin", "kitchen", "service"},
    "devices:manage": {"admin"},
    "devices:reset": {"admin", "service"},
    "inspector:read": {"admin"},
    "summary": {"admin"},
    "analytics:read": {"admin"},
    "users:manage": {"admin"},
}
COOKIE = "dineflow_staff"
SESSION_HOURS = 12
MIN_PASSWORD = 10
DEMO_PASSWORDS = {"admin": "demo-admin-pass", "kitchen": "demo-kitchen-pass", "service": "demo-service-pass"}
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return "scrypt${n}${r}${p}$".format(**SCRYPT) + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def check_password(password, stored):
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=32, n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, base64.b64decode(digest))


# Spend the same scrypt time for unknown usernames so response time doesn't reveal which accounts exist.
_DUMMY = hash_password(secrets.token_urlsafe(16))


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Throttle:
    """In-memory failed-attempt limiter: 5 failures per key lock it for 60 s. Single-process by design."""

    def __init__(self, limit=5, seconds=60):
        self.limit, self.seconds, self.failures = limit, seconds, {}

    def blocked(self, key):
        count, since = self.failures.get(key, (0, 0.0))
        if count >= self.limit and time.monotonic() - since < self.seconds:
            return True
        if count >= self.limit:
            self.failures.pop(key, None)
        return False

    def fail(self, key):
        count, since = self.failures.get(key, (0, time.monotonic()))
        self.failures[key] = (count + 1, since if count else time.monotonic())

    def clear(self, key):
        self.failures.pop(key, None)


def users_exist(db):
    return db.execute("SELECT 1 FROM staff_users WHERE active=1 AND demo=0 LIMIT 1").fetchone() is not None


def create_user(db, username, password, role, demo=False):
    if role not in ROLES:
        raise ValueError("role")
    cursor = db.execute(
        "INSERT INTO staff_users(username,password_hash,role,active,demo,created_at) VALUES (?,?,?,1,?,?)",
        (username, hash_password(password), role, int(demo), now()))
    return cursor.lastrowid


def prepare(db, demo, production):
    """Startup: reconcile demo accounts with the configuration. Returns a setup code when one is needed."""
    if demo and production:
        log.error("DINEFLOW_DEMO_STAFF is ignored because DINEFLOW_ENV=production.")
        demo = False
    if demo:
        for role, password in DEMO_PASSWORDS.items():
            name = f"demo-{role}"
            row = db.execute("SELECT id FROM staff_users WHERE username=?", (name,)).fetchone()
            if row:
                db.execute("UPDATE staff_users SET password_hash=?, role=?, active=1, demo=1 WHERE id=?",
                           (hash_password(password), role, row["id"]))
            else:
                create_user(db, name, password, role, demo=True)
        log.warning("DEMO STAFF ACCOUNTS ARE ENABLED (DINEFLOW_DEMO_STAFF=1). Their passwords are published in "
                    "docs/SECURITY.md. Never expose this configuration beyond a local demonstration.")
    else:
        disabled = db.execute("UPDATE staff_users SET active=0 WHERE demo=1 AND active=1").rowcount
        if disabled:
            db.execute("UPDATE staff_sessions SET revoked_at=? WHERE revoked_at IS NULL AND user_id IN "
                       "(SELECT id FROM staff_users WHERE demo=1)", (now(),))
            log.warning("Deactivated %d demo staff account(s) because demo mode is off.", disabled)
    if users_exist(db):
        return None
    code = "-".join(secrets.token_hex(3).upper() for _ in range(3))
    log.warning("No staff administrator exists yet. Open /kitchen and use this one-time setup code to create one: %s",
                code)
    return code


def login(db, username, password):
    row = db.execute("SELECT * FROM staff_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if row is None or not row["active"]:
        check_password(password, _DUMMY)
        return None
    if not check_password(password, row["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    stamp = datetime.now(timezone.utc)
    db.execute("INSERT INTO staff_sessions(token_hash,user_id,created_at,expires_at) VALUES (?,?,?,?)",
               (digest(token), row["id"], stamp.isoformat(timespec="seconds"),
                (stamp + timedelta(hours=SESSION_HOURS)).isoformat(timespec="seconds")))
    db.execute("UPDATE staff_users SET last_login=? WHERE id=?", (now(), row["id"]))
    return token, row


def authenticate(db, token):
    if not token:
        return None
    row = db.execute(
        """SELECT u.id, u.username, u.role, u.demo, s.expires_at FROM staff_sessions s
           JOIN staff_users u ON u.id=s.user_id
           WHERE s.token_hash=? AND s.revoked_at IS NULL AND u.active=1""", (digest(token),)).fetchone()
    if row is None or datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        return None
    return {"id": row["id"], "username": row["username"], "role": row["role"], "demo": bool(row["demo"])}


def logout(db, token):
    db.execute("UPDATE staff_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (now(), digest(token)))


def allowed(user, permission):
    return user is not None and user["role"] in PERMISSIONS[permission]


def user_view(row):
    return {"id": row["id"], "username": row["username"], "role": row["role"], "active": bool(row["active"]),
            "demo": bool(row["demo"]), "created_at": row["created_at"], "last_login": row["last_login"]}
