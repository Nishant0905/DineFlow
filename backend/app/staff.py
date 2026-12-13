"""Spoken staff assistance: a customer (or a screenless device) can always ask for a person.

A request is a row the staff screen polls; DineFlow does not page, ring or notify anyone else, and replies
never claim it does. At most one open request per session, so repeating "call a waiter" does not pile up.
Workflow: OPEN (new) -> attended (someone is on the way; still open) -> RESOLVED. Who attended and who resolved
are recorded from the signed-in staff account.
"""
from .database import now

REASONS = ("assistance", "confirmation", "allergy_rejected")
FIELDS = ("id", "session_id", "table_number", "reason", "language", "status", "created_at", "resolved_at",
          "attended_at", "attended_by", "resolved_by", "detail")


def request(db, session, language, reason="assistance", detail=""):
    """Open (or reuse) this session's request. Returns (row id, created). Caller owns the transaction."""
    if reason not in REASONS:
        raise ValueError(reason)
    open_row = db.execute("SELECT id FROM staff_requests WHERE session_id=? AND status='OPEN'",
                          (session["id"],)).fetchone()
    if open_row:
        if reason == "confirmation":
            db.execute("UPDATE staff_requests SET reason='confirmation' WHERE id=?", (open_row["id"],))
        return open_row["id"], False
    cursor = db.execute(
        "INSERT INTO staff_requests(session_id,table_number,reason,language,created_at,detail) VALUES (?,?,?,?,?,?)",
        (session["id"], session["table_number"], reason, language, now(), (detail or "")[:120]))
    return cursor.lastrowid, True


def view(row):
    keys = row.keys()
    return {key: row[key] if key in keys else None for key in FIELDS}


def open_requests(db):
    return [view(r) for r in db.execute("SELECT * FROM staff_requests WHERE status='OPEN' ORDER BY created_at")]


def attend(db, request_id, by):
    row = db.execute("SELECT * FROM staff_requests WHERE id=?", (request_id,)).fetchone()
    if row is None:
        return None
    if row["status"] == "OPEN" and not row["attended_at"]:
        db.execute("UPDATE staff_requests SET attended_at=?, attended_by=? WHERE id=?", (now(), by, request_id))
    return view(db.execute("SELECT * FROM staff_requests WHERE id=?", (request_id,)).fetchone())


def resolve(db, request_id, by=None):
    row = db.execute("SELECT * FROM staff_requests WHERE id=?", (request_id,)).fetchone()
    if row is None:
        return None
    if row["status"] == "OPEN":
        db.execute("UPDATE staff_requests SET status='RESOLVED', resolved_at=?, resolved_by=? WHERE id=?",
                   (now(), by, request_id))
    return view(db.execute("SELECT * FROM staff_requests WHERE id=?", (request_id,)).fetchone())
