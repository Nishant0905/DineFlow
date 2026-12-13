"""Spoken staff assistance: always reachable, never changes the cart, never places an order."""
import pytest


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


@pytest.mark.parametrize("text,lang", [
    ("Can you call a waiter?", "en-IN"), ("I need staff please", "en-IN"), ("waiter please", "en-IN"),
    ("वेटर को बुलाओ", "hi-IN"), ("स्टाफ को बुलाइए", "hi-IN"), ("staff ko bulao", "hi-IN"),
    ("ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ", "kn-IN"), ("ವೇಟರ್ ಕರೆಯಿರಿ", "kn-IN"),
])
def test_spoken_staff_request_opens_one_request_and_keeps_cart(client, send, text, lang):
    send("Add two idlis")
    result = send(text, lang)
    assert result["intent"] == "CALL_STAFF"
    assert "4" in result["assistant_message"]
    assert lines(result) == [("idli", 2, "")]
    assert result.get("order") is None
    open_requests = client.get("/api/v1/staff-requests").json()
    assert [(r["table_number"], r["reason"], r["status"]) for r in open_requests] == [(4, "assistance", "OPEN")]


def test_repeating_the_request_does_not_pile_up(client, send):
    first = send("Call a waiter")
    again = send("Call a waiter")
    assert first["assistant_message"] != again["assistant_message"]
    assert "already" in again["assistant_message"]
    assert len(client.get("/api/v1/staff-requests").json()) == 1


def test_request_during_review_is_for_confirmation_and_places_nothing(client, send):
    send("Add one masala dosa")
    send("Confirm my order")
    result = send("Call staff")
    assert result["intent"] == "CALL_STAFF"
    assert result.get("order") is None
    assert "Nothing has been sent to the kitchen" in result["assistant_message"]
    assert client.get("/api/v1/staff-requests").json()[0]["reason"] == "confirmation"
    assert client.get("/api/v1/orders").json() == []


def test_negated_request_does_not_call_staff(client, send):
    result = send("No need to call a waiter")
    assert result["intent"] != "CALL_STAFF"
    assert client.get("/api/v1/staff-requests").json() == []


def test_resolve_clears_request_and_a_new_call_opens_another(client, send):
    send("Call a waiter")
    request_id = client.get("/api/v1/staff-requests").json()[0]["id"]
    resolved = client.post(f"/api/v1/staff-requests/{request_id}/resolve").json()
    assert resolved["status"] == "RESOLVED" and resolved["resolved_at"]
    assert client.post(f"/api/v1/staff-requests/{request_id}/resolve").json()["status"] == "RESOLVED"
    assert client.get("/api/v1/staff-requests").json() == []
    assert "already" not in send("Call a waiter")["assistant_message"]
    assert client.post("/api/v1/staff-requests/999999/resolve").status_code == 404


def test_requests_are_per_session(client, send):
    send("Call a waiter")
    other = client.post("/api/v1/sessions", json={"table_number": 7}).json()["session_id"]
    reply = client.post("/api/v1/conversations/message",
                        json={"session_id": other, "text": "Call a waiter", "language": "en-IN"}).json()
    assert "already" not in reply["assistant_message"]
    assert sorted(r["table_number"] for r in client.get("/api/v1/staff-requests").json()) == [4, 7]


def test_pending_question_survives_a_staff_call(send):
    asked = send("Add a dosa")
    assert asked["requires_clarification"]
    send("Call a waiter")
    assert lines(send("Masala dosa")) == [("masala-dosa", 1, "")]
