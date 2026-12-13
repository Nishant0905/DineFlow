"""Screenless table devices: registration, table assignment, authentication and per-device sessions.

A device authenticates with a random bearer token issued once at registration (only its SHA-256 is stored).
Staff assign it to a table; the device then always talks to that table's current session for it. A turn's
response is cached under the device's idempotency key so a retried upload after a dropped connection gets the
same answer instead of re-applying the action. No hardware is implied by this module: the reference client
(scripts/device-client.py) simulates one from WAV files.
"""
import hashlib
import json
import secrets
from uuid import uuid4

from .database import now

CUES = {"listening", "thinking", "done", "question", "confirm", "ordered", "error", "staff"}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def register(db, name, table_number=None, language="auto"):
    token = secrets.token_urlsafe(32)
    device_id = str(uuid4())
    db.execute("""INSERT INTO devices(id,name,table_number,token_hash,language,created_at)
               VALUES (?,?,?,?,?,?)""", (device_id, name, table_number, digest(token), language, now()))
    return device_id, token


def authenticate(db, token):
    if not token:
        return None
    row = db.execute("SELECT * FROM devices WHERE token_hash=? AND status='ACTIVE'", (digest(token),)).fetchone()
    if row:
        db.execute("UPDATE devices SET last_seen=? WHERE id=?", (now(), row["id"]))
    return row


def view(row):
    return {"id": row["id"], "name": row["name"], "table_number": row["table_number"], "status": row["status"],
            "language": row["language"], "session_id": row["session_id"], "created_at": row["created_at"],
            "last_seen": row["last_seen"]}


def assign(db, device_id, table_number):
    """Moving a device to another table always starts a fresh session there (never carries a cart across)."""
    db.execute("UPDATE devices SET table_number=?, session_id=NULL, last_request_id=NULL, last_response=NULL "
               "WHERE id=?", (table_number, device_id))


def revoke(db, device_id):
    db.execute("UPDATE devices SET status='REVOKED', session_id=NULL WHERE id=?", (device_id,))


def cached(device, request_id):
    if request_id and device["last_request_id"] == request_id and device["last_response"]:
        return json.loads(device["last_response"])
    return None


def remember(db, device_id, request_id, response):
    db.execute("UPDATE devices SET last_request_id=?, last_response=? WHERE id=?",
               (request_id, json.dumps(response, ensure_ascii=False), device_id))


def cue(result):
    """One audible cue per response, so a screenless customer hears the state without reading anything."""
    if result.get("error"):
        return "error"
    if result.get("intent") == "CALL_STAFF":
        return "staff"
    if result.get("intent") == "CONFIRM_ORDER" and result.get("order"):
        return "ordered"
    if result.get("requires_clarification"):
        return "question"
    if result.get("cart", {}).get("requires_confirmation"):
        return "confirm"
    return "done"


def review_id(challenge):
    """Public, non-reversible name for the private review challenge; changes whenever the review does."""
    return hashlib.sha256(("review:" + challenge).encode()).hexdigest()[:16]
