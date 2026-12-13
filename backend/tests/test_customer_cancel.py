"""A customer can cancel its own just-placed order by voice or text, only while the kitchen has not started it."""
import pytest

from app import ordering


def place(send):
    send("Add one idli")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    assert order and order["status"] == "NEW"
    return order


@pytest.mark.parametrize(("text", "lang"), [("Cancel my order", "en-IN"), ("I want to cancel my order", "en-IN"),
                                            ("ऑर्डर कैंसल करो", "hi-IN"), ("ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ", "kn-IN")])
def test_a_new_order_can_be_cancelled_by_its_own_session(client, send, text, lang):
    order = place(send)
    reply = send(text, lang)
    assert reply["intent"] == "CANCEL_ORDER" and reply["order"]["status"] == "CANCELLED"
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "CANCELLED"  # The kitchen sees it.
    assert send(text, lang)["order"]["status"] == "CANCELLED"  # Saying it again changes nothing.


def test_the_placed_reply_says_how_to_cancel(send):
    send("Add one idli")
    send("Confirm my order")
    assert "cancel my order" in send("Yes, confirm")["assistant_message"]


def test_after_the_kitchen_accepts_cancellation_is_a_staff_decision(client, send):
    order = place(send)
    client.patch(f"/api/v1/orders/{order['id']}/status", json={"status": "ACCEPTED"})
    reply = send("Cancel my order")
    assert reply["order"]["status"] == "ACCEPTED" and "call staff" in reply["assistant_message"]


def test_after_the_window_cancellation_is_a_staff_decision(send, monkeypatch):
    place(send)
    monkeypatch.setattr(ordering, "CUSTOMER_CANCEL_SECONDS", -1)
    reply = send("Cancel my order")
    assert reply["order"]["status"] == "NEW" and "call staff" in reply["assistant_message"]


def test_cancel_during_a_review_only_cancels_the_review(client, send):
    send("Add one idli")
    send("Confirm my order")
    reply = send("Cancel the order")
    assert not reply["order"] and not reply["cart"]["requires_confirmation"] and reply["cart"]["items"]
    assert client.get("/api/v1/orders").json() == []


def test_another_session_cannot_cancel_it(client, send):
    order = place(send)
    other = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
    reply = client.post("/api/v1/conversations/message", json={"session_id": other, "text": "Cancel my order"}).json()
    assert not reply.get("order")
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"


def test_with_no_order_there_is_nothing_to_cancel(send):
    reply = send("Cancel my order")
    assert reply["intent"] == "CANCEL_ORDER" and not reply["order"]


def test_concurrent_customer_cancel_and_kitchen_accept_have_one_outcome(client):
    """Both run in write transactions (BEGIN IMMEDIATE): whichever commits first wins, and the other side is told
    the truth. The customer never hears "cancelled" for an order the kitchen accepted, and vice versa."""
    import concurrent.futures
    for table in range(1, 9):
        sid = client.post("/api/v1/sessions", json={"table_number": table}).json()["session_id"]
        talk = lambda text: client.post("/api/v1/conversations/message",
                                        json={"session_id": sid, "text": text, "language": "en-IN"}).json()
        talk("Add one idli")
        talk("Confirm my order")
        order = talk("Yes, confirm")["order"]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            cancel = pool.submit(talk, "Cancel my order")
            accept = pool.submit(client.patch, f"/api/v1/orders/{order['id']}/status", json={"status": "ACCEPTED"})
        final = client.get(f"/api/v1/orders/{order['id']}").json()["status"]
        if final == "CANCELLED":
            assert accept.result().status_code == 409 and cancel.result()["order"]["status"] == "CANCELLED"
        else:
            assert final == "ACCEPTED" and accept.result().status_code == 200
            assert "call staff" in cancel.result()["assistant_message"]
