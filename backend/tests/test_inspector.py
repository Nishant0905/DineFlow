"""Intelligence Inspector: records real execution, admin-only, optional, and never changes or breaks a turn."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import inspector as inspection
from app.database import connection
from app.main import create_app
from tests.conftest import authorize


@pytest.fixture
def inspected(settings):
    settings = replace(settings, inspector=True)
    with TestClient(create_app(settings, clock=lambda: None)) as client:
        authorize(client, settings)
        yield client, settings


def session(client, table=7):
    return client.post("/api/v1/sessions", json={"table_number": table}).json()["session_id"]


def say(client, sid, text, **extra):
    response = client.post("/api/v1/conversations/message",
                           json={"session_id": sid, "text": text, "language": "en-IN", **extra})
    assert response.status_code == 200, response.text
    return response.json()


def turns(client, sid):
    response = client.get(f"/api/v1/inspector/sessions/{sid}")
    assert response.status_code == 200, response.text
    return response.json()


def db_lines(settings, sid):
    with connection(settings.database) as db:
        return sorted((r["item_id"], r["quantity"], r["instruction"]) for r in
                      db.execute("SELECT item_id, quantity, instruction FROM cart_items WHERE session_id=?", (sid,)))


def test_disabled_by_default(client, sid):
    assert client.get("/api/v1/inspector/sessions").status_code == 404
    assert client.get("/api/v1/capabilities").json()["inspector"] is False
    result = client.post("/api/v1/conversations/message",
                         json={"session_id": sid, "text": "add one idli", "language": "en-IN"}).json()
    assert "diagnostics" not in result


def test_admin_only(inspected):
    client, settings = inspected
    sid = session(client)
    say(client, sid, "add one idli")
    authorize(client, settings, role="kitchen")
    assert client.get("/api/v1/inspector/sessions").status_code == 403
    assert client.get(f"/api/v1/inspector/sessions/{sid}").status_code == 403
    client.headers.pop("Authorization")
    assert client.get("/api/v1/inspector/sessions").status_code == 401


def test_compound_turn_records_plan_semantics_and_committed_diff(inspected):
    client, settings = inspected
    sid = session(client)
    say(client, sid, "two masala dosas and two filter coffees")
    result = say(client, sid, "remove one coffee and add one masala dosa")
    assert "diagnostics" not in result  # The customer's response is unchanged by inspection.
    record = turns(client, sid)["events"][-1]
    assert record["kind"] == "turn" and record["transcript"] == "remove one coffee and add one masala dosa"
    changes = {c["item_id"]: (c["before"], c["after"]) for c in record["committed_changes"]}
    assert changes == {"masala-dosa": (2, 3), "filter-coffee": (2, 1)}
    # The recorded "after" cart is what SQLite holds.
    assert sorted((l["item_id"], l["quantity"], l["instruction"]) for l in record["cart_after"]["lines"]) \
        == db_lines(settings, sid)
    assert record["cart_after"]["total_paise"] == result["cart"]["total_paise"]
    semantics = {(s["operation"], s["item_id"]): s["semantics"] for s in record["proposed_operations"]}
    assert semantics.get(("ADD_ITEM", "masala-dosa"), "").startswith("relative")
    assert semantics.get(("REMOVE_ITEM", "filter-coffee"), "").startswith("relative")
    assert record["processing"]["route"] == "local" and record["latency_ms"]["turn_total"] > 0


def test_absolute_quantity_is_labelled_absolute(inspected):
    client, _ = inspected
    sid = session(client)
    say(client, sid, "add two idlis")
    say(client, sid, "make it one idli")
    record = turns(client, sid)["events"][-1]
    assert [(c["item_id"], c["before"], c["after"]) for c in record["committed_changes"]] == [("idli", 2, 1)]
    assert any(s["semantics"].startswith("absolute") for s in record["proposed_operations"])


def test_rejected_request_commits_nothing_and_says_why(inspected):
    client, settings = inspected
    sid = session(client)
    say(client, sid, "add one paneer tikka without onion")  # Not a supported preparation for this dish.
    record = turns(client, sid)["events"][-1]
    assert record["committed_changes"] == [] and db_lines(settings, sid) == []
    assert record["validation"]["transaction_rejection"] == "unsupported_instruction"


def test_confirmation_and_order_commit_are_recorded_from_the_database(inspected):
    client, settings = inspected
    sid = session(client)
    say(client, sid, "add one masala dosa")
    review = say(client, sid, "confirm my order")
    assert review["requires_confirmation"]
    record = turns(client, sid)["events"][-1]
    assert record["confirmation"]["review_pending"] and record["confirmation"]["order_committed"] is False
    placed = say(client, sid, "Yes, confirm")
    record = turns(client, sid)["events"][-1]
    assert record["confirmation"]["order_committed"] is True
    assert record["confirmation"]["order"]["number"] == placed["order"]["number"]
    assert record["confirmation"]["consent"] == "on_screen_button"
    with connection(settings.database) as db:
        assert db.execute("SELECT number FROM orders WHERE session_id=?", (sid,)).fetchone()[0] == placed["order"]["number"]
    assert turns(client, sid)["live"]["last_order"]["number"] == placed["order"]["number"]


def test_staff_request_status_is_the_table_linked_row(inspected):
    client, _ = inspected
    sid = session(client, table=9)
    say(client, sid, "please call a waiter")
    record = turns(client, sid)["events"][-1]
    assert record["staff_request"]["table_number"] == 9 and record["staff_request"]["status"] == "OPEN"
    request_id = record["staff_request"]["id"]
    assert client.post(f"/api/v1/staff-requests/{request_id}/resolve",
                       headers={"x-requested-with": "dineflow"}).status_code == 200
    assert turns(client, sid)["live"]["staff_request"]["status"] == "RESOLVED"


def test_refused_turn_is_recorded_without_commit(inspected):
    client, _ = inspected
    sid = session(client)
    request_id = "6f1d7c2e-4c41-4c55-9d6b-0f5a2b9c1e11"
    say(client, sid, "add one idli", request_id=request_id)
    again = client.post("/api/v1/conversations/message",
                        json={"session_id": sid, "text": "add one idli", "language": "en-IN", "request_id": request_id})
    assert again.status_code == 409
    record = turns(client, sid)["events"][-1]
    assert record["kind"] == "refused" and record["refused"]["status"] == 409 and record["committed_changes"] == []


def test_sessions_are_isolated(inspected):
    client, _ = inspected
    first, second = session(client, 3), session(client, 5)
    say(client, first, "add one idli")
    say(client, second, "add one vada")
    assert all(e["transcript"] != "add one vada" for e in turns(client, first)["events"])
    listed = {s["session_id"]: s["table_number"] for s in client.get("/api/v1/inspector/sessions").json()["sessions"]}
    assert listed[first] == 3 and listed[second] == 5


def test_unavailable_dish_with_inspector_is_answered_not_a_server_error(inspected):
    """Off-script audit finding: diagnostics crashed on the unavailable-dish path (HTTP 500 with the inspector on)."""
    client, settings = inspected
    assert client.patch("/api/v1/admin/menu/gulab-jamun", json={"available": False},
                        headers={"x-requested-with": "dineflow"}).status_code == 200
    sid = session(client)
    result = say(client, sid, "one gulab jamun please")
    assert result["cart"]["items"] == [] and db_lines(settings, sid) == []
    record = turns(client, sid)["events"][-1]
    assert record["validation"]["transaction_rejection"] == "unavailable" and record["committed_changes"] == []


def test_a_diagnostics_crash_inside_the_turn_falls_back_to_the_plain_turn(inspected, monkeypatch):
    from app import conversation
    client, settings = inspected
    sid = session(client)
    original = conversation.meaning_diagnostics

    def broken(*args, **kwargs):
        raise RuntimeError("diagnostics broke inside the turn")
    monkeypatch.setattr(conversation, "meaning_diagnostics", broken)
    result = say(client, sid, "add two idlis")
    assert "diagnostics" not in result and db_lines(settings, sid) == [("idli", 2, "")]
    monkeypatch.setattr(conversation, "meaning_diagnostics", original)


def test_inspector_failure_never_breaks_ordering(inspected, monkeypatch):
    client, settings = inspected
    sid = session(client)

    def broken(*args, **kwargs):
        raise RuntimeError("diagnostics broke")
    monkeypatch.setattr(inspection, "turn_record", broken)
    result = say(client, sid, "add two idlis")
    assert [(l["item_id"], l["quantity"]) for l in result["cart"]["items"]] == [("idli", 2)]
    assert db_lines(settings, sid) == [("idli", 2, "")]


def test_nothing_secret_is_recorded(inspected):
    client, settings = inspected
    sid = session(client)
    say(client, sid, "add one masala dosa")
    say(client, sid, "confirm my order")
    with connection(settings.database) as db:
        challenge = json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?",
                                          (sid,)).fetchone()[0]).get("review_challenge")
    dumped = json.dumps(turns(client, sid))
    assert challenge and challenge not in dumped
    for word in ("api_key", "confirmation_receipt", "review_challenge", "Authorization"):
        assert word not in dumped


def test_voice_is_attributed_when_the_session_is_sent(inspected):
    client, _ = inspected
    sid = session(client)
    say(client, sid, "add one idli")
    client.post("/api/v1/speech/synthesize", json={"text": "Added one idli.", "language": "en-IN", "session_id": sid})
    voice = [e for e in turns(client, sid)["events"] if e["kind"] == "voice"]
    assert voice and voice[-1]["language"] == "en-IN" and "provider" in voice[-1]


def test_spoken_receipt_confirmation_is_labelled_from_the_request():
    from types import SimpleNamespace
    body = SimpleNamespace(source="local", text="Yes, confirm.", confirmation_receipt="123.abc")
    record = inspection.turn_record(body, {"intent": "CONFIRM_ORDER", "requires_confirmation": False,
                                           "dispatch": {"seconds": 12.0}}, channel="web", consent=None, before=None,
                                    after=None, names={}, staff=None, path={}, total_ms=1.0, voice=None)
    assert record["confirmation"]["consent"] == "spoken_with_server_receipt"
    assert "123.abc" not in str(record)  # The receipt itself is never recorded.
