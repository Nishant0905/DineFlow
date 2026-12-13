"""Screenless device mode: registration, table assignment, authentication, turns, consent, recovery."""
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import authorize
from app.speech import SpeechProblem


class ScriptedEars:
    """Stands in for local ASR: the uploaded bytes are the transcript. "!" prefix = a confident decode."""

    def __init__(self, _settings):
        pass

    async def start(self):
        pass

    async def close(self):
        pass

    def capability(self):
        return {"available": True, "provider": "scripted"}

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        text = audio.decode()
        if text == "<noise>":
            raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")
        confident = text.startswith("!")
        text = text.lstrip("!")
        locale = "en-IN" if language == "auto" else language
        result = {"transcript": text, "language": locale, "provider": "scripted", "needs_review": not confident,
                  "confirmation_confident": confident and review_pending}
        if review_pending:
            result["consent"] = {"decision": "approve" if confident else "affirm_uncertain"}
        return result


@pytest.fixture
def app_client(settings):
    with TestClient(create_app(settings, ScriptedEars)) as client:
        authorize(client, settings)
        yield client


@pytest.fixture
def device(app_client):
    made = app_client.post("/api/v1/devices", json={"name": "Table 3 speaker", "table_number": 3})
    assert made.status_code == 201
    return made.json()


def turn(client, token, *, audio=None, text=None, request_id=None, speak=False):
    data = {"request_id": str(request_id or uuid.uuid4()), "speak": str(speak).lower()}
    if text is not None:
        data["text"] = text
    files = {"audio": ("a.wav", audio.encode())} if audio is not None else None
    response = client.post("/api/v1/device/turn", data=data, files=files,
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    return response.json()


def test_token_is_shown_once_and_only_its_hash_is_stored(app_client, device, settings):
    import sqlite3
    assert len(device["token"]) >= 40
    listed = app_client.get("/api/v1/devices").json()
    assert "token" not in listed[0] and listed[0]["table_number"] == 3
    stored = sqlite3.connect(settings.database).execute("SELECT token_hash FROM devices").fetchone()[0]
    assert device["token"] not in stored and len(stored) == 64


def test_unknown_missing_or_revoked_token_is_refused(app_client, device):
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": device["token"]}):
        assert app_client.get("/api/v1/device/state", headers=headers).status_code == 401
    app_client.post(f"/api/v1/devices/{device['id']}/revoke")
    assert app_client.get("/api/v1/device/state",
                          headers={"Authorization": f"Bearer {device['token']}"}).status_code == 401


def test_unassigned_device_cannot_order(app_client):
    loose = app_client.post("/api/v1/devices", json={"name": "spare"}).json()
    response = app_client.post("/api/v1/device/turn", data={"request_id": str(uuid.uuid4()), "text": "Add one idli"},
                               headers={"Authorization": f"Bearer {loose['token']}"})
    assert response.status_code == 409


def test_spoken_order_flow_with_audible_cues_and_one_kitchen_ticket(app_client, device):
    token = device["token"]
    added = turn(app_client, token, audio="Add two idlis and one filter coffee")
    assert added["cue"] == "done" and added["cart"]["total_paise"] > 0
    assert sorted((i["item_id"], i["quantity"]) for i in added["cart"]["items"]) == [("filter-coffee", 1), ("idli", 2)]
    review = turn(app_client, token, audio="Confirm my order")
    assert review["cue"] == "confirm" and review["cart"]["requires_confirmation"]
    placed = turn(app_client, token, audio="!Yes, confirm my order")
    assert placed["cue"] == "ordered" and placed["order"]["number"]
    orders = app_client.get("/api/v1/orders").json()
    assert len(orders) == 1 and orders[0]["table_number"] == 3


def test_unconfident_spoken_consent_never_orders_and_points_to_staff(app_client, device):
    token = device["token"]
    turn(app_client, token, audio="Add one idli")
    turn(app_client, token, audio="Confirm my order")
    heard = turn(app_client, token, audio="Yes, confirm my order")
    assert heard["cue"] == "error" and heard["error"] == "uncertain_confirmation"
    assert "call staff" in heard["assistant_message"] and "tap" not in heard["assistant_message"]
    assert heard["transcript"] == "Yes, confirm my order"
    assert app_client.get("/api/v1/orders").json() == []
    staff = turn(app_client, token, audio="Call staff")
    assert staff["cue"] == "staff"
    assert app_client.get("/api/v1/staff-requests").json()[0]["reason"] == "confirmation"


def test_typed_device_text_can_never_confirm(app_client, device):
    token = device["token"]
    turn(app_client, token, text="Add one idli")
    turn(app_client, token, text="Confirm my order")
    refused = turn(app_client, token, text="Yes, confirm my order")
    assert refused["cue"] == "error"
    assert app_client.get("/api/v1/orders").json() == []


def test_retried_turn_replays_instead_of_reapplying(app_client, device):
    token, request_id = device["token"], uuid.uuid4()
    first = turn(app_client, token, audio="Add one masala dosa", request_id=request_id)
    again = turn(app_client, token, audio="Add one masala dosa", request_id=request_id)
    assert again["replayed"] and again["cart"] == first["cart"]
    state = app_client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["cart"]["items"] == [{"item_id": "masala-dosa", "quantity": 1, "instruction": ""}]
    assert state["last_request_id"] == str(request_id)


def test_retried_confirmation_produces_exactly_one_order(app_client, device):
    token, request_id = device["token"], uuid.uuid4()
    turn(app_client, token, audio="Add one idli")
    turn(app_client, token, audio="Confirm my order")
    first = turn(app_client, token, audio="!Yes, confirm my order", request_id=request_id)
    second = turn(app_client, token, audio="!Yes, confirm my order", request_id=request_id)
    assert first["order"]["number"] == second["order"]["number"]
    assert len(app_client.get("/api/v1/orders").json()) == 1


def test_speech_problem_is_spoken_and_changes_nothing(app_client, device):
    token = device["token"]
    turn(app_client, token, audio="Add one idli")
    problem = turn(app_client, token, audio="<noise>")
    assert problem["cue"] == "error" and problem["assistant_message"]
    state = app_client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["cart"]["items"][0]["quantity"] == 1


def test_recovery_state_comes_from_the_database(app_client, device):
    token = device["token"]
    turn(app_client, token, audio="Add two coffees")
    state = app_client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["cart"]["items"] == [{"item_id": "filter-coffee", "quantity": 2, "instruction": ""}]
    assert state["device"]["table_number"] == 3 and state["order"] is None


def test_new_party_and_reassignment_never_carry_a_cart(app_client, device):
    token, headers = device["token"], {"Authorization": f"Bearer {device['token']}"}
    first = turn(app_client, token, audio="Add one idli")
    app_client.post("/api/v1/device/new-party", headers=headers)
    fresh = app_client.get("/api/v1/device/state", headers=headers).json()
    assert fresh["session_id"] != first["session_id"] and fresh["cart"]["items"] == []
    turn(app_client, token, audio="Add one vada")
    moved = app_client.patch(f"/api/v1/devices/{device['id']}", json={"table_number": 8}).json()
    assert moved["table_number"] == 8
    after = app_client.get("/api/v1/device/state", headers=headers).json()
    assert after["cart"]["items"] == [] and after["device"]["table_number"] == 8
    assert app_client.patch(f"/api/v1/devices/{device['id']}", json={"table_number": 99}).status_code == 404


def test_two_devices_are_isolated(app_client, device):
    other = app_client.post("/api/v1/devices", json={"name": "t5", "table_number": 5}).json()
    turn(app_client, device["token"], audio="Add one idli")
    mine = turn(app_client, other["token"], audio="Add one coffee")
    assert [i["item_id"] for i in mine["cart"]["items"]] == ["filter-coffee"]


def test_staff_token_protects_device_management(settings):
    with TestClient(create_app(replace(settings, staff_token="s3cret"), ScriptedEars)) as client:
        assert client.post("/api/v1/devices", json={"name": "x", "table_number": 2}).status_code == 401
        assert client.get("/api/v1/devices", headers={"Authorization": "Bearer wrong"}).status_code == 401
        made = client.post("/api/v1/devices", json={"name": "x", "table_number": 2},
                           headers={"Authorization": "Bearer s3cret"})
        assert made.status_code == 201
        # A device token is not a staff token.
        assert client.get("/api/v1/devices",
                          headers={"Authorization": f"Bearer {made.json()['token']}"}).status_code == 401


def test_turn_requires_exactly_one_input(app_client, device):
    headers = {"Authorization": f"Bearer {device['token']}"}
    data = {"request_id": str(uuid.uuid4())}
    assert app_client.post("/api/v1/device/turn", data=data, headers=headers).status_code == 422
    both = app_client.post("/api/v1/device/turn", data={**data, "text": "hi"},
                           files={"audio": ("a.wav", b"Add one idli")}, headers=headers)
    assert both.status_code == 422


# --- Physical confirmation gesture (simulated: no hardware exists) -------------------------------------------

def gesture(client, token, kind="confirm_triple_press", review_id=None, request_id=None):
    body = {"request_id": str(request_id or uuid.uuid4()), "gesture": kind}
    if review_id is not None:
        body["review_id"] = review_id
    return client.post("/api/v1/device/gesture", json=body, headers={"Authorization": f"Bearer {token}"})


def reviewed(client, token):
    turn(client, token, audio="Add one idli")
    review = turn(client, token, audio="Confirm my order")
    assert review["cue"] == "confirm" and review["confirmation"]["gesture"] == "confirm_triple_press"
    return review["confirmation"]["review_id"]


def test_review_offers_the_gesture_and_a_triple_press_places_exactly_one_order(app_client, device):
    token = device["token"]
    review_id = reviewed(app_client, token)
    request_id = uuid.uuid4()
    placed = gesture(app_client, token, review_id=review_id, request_id=request_id)
    assert placed.status_code == 200 and placed.json()["cue"] == "ordered" and placed.json()["order"]["number"]
    assert placed.json()["confirmation"] is None
    retry = gesture(app_client, token, review_id=review_id, request_id=request_id)
    assert retry.json()["replayed"] and retry.json()["order"] == placed.json()["order"]
    # A fresh gesture (or a replayed old review id) after placement finds nothing to confirm.
    assert gesture(app_client, token, review_id=review_id).status_code == 409
    assert len(app_client.get("/api/v1/orders").json()) == 1


def test_gesture_without_an_active_review_does_nothing(app_client, device):
    token = device["token"]
    turn(app_client, token, audio="Add one idli")
    refused = gesture(app_client, token, review_id="0" * 16)
    assert refused.status_code == 409 and refused.json()["code"] == "gesture_no_review"
    assert refused.json()["cue"] == "error" and "Nothing was sent" in refused.json()["assistant_message"]
    assert app_client.get("/api/v1/orders").json() == []


def test_gesture_for_an_older_cart_is_refused_after_any_change(app_client, device):
    token = device["token"]
    old = reviewed(app_client, token)
    turn(app_client, token, audio="Add one filter coffee")  # Changing the cart ends that review.
    assert gesture(app_client, token, review_id=old).json()["code"] == "gesture_no_review"
    new = turn(app_client, token, audio="Confirm my order")["confirmation"]["review_id"]
    assert new != old
    stale = gesture(app_client, token, review_id=old)
    assert stale.status_code == 409 and stale.json()["code"] == "gesture_stale_review"
    assert gesture(app_client, token).json()["code"] == "gesture_stale_review"  # No review id at all.
    assert app_client.get("/api/v1/orders").json() == []


def test_gesture_expires_and_is_refused_while_the_review_is_still_playing(app_client, device, settings):
    import json as jsonlib
    import time

    from app.database import connection
    token = device["token"]
    review_id = reviewed(app_client, token)
    sid = app_client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"}).json()["session_id"]

    def patch_context(**values):
        with connection(settings.database, write=True) as db:
            context = jsonlib.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0])
            context.update(values)
            db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (jsonlib.dumps(context), sid))

    patch_context(review_playback_until=time.time() + 30)
    assert gesture(app_client, token, review_id=review_id).json()["code"] == "gesture_during_playback"
    patch_context(review_playback_until=0, review_issued_at=time.time() - settings.gesture_seconds - 1)
    assert gesture(app_client, token, review_id=review_id).json()["code"] == "gesture_expired"
    assert app_client.get("/api/v1/orders").json() == []


def test_spoken_consent_while_the_review_is_playing_is_not_trusted(app_client, device, settings):
    import json as jsonlib
    import time

    from app.database import connection
    token = device["token"]
    reviewed(app_client, token)
    sid = app_client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"}).json()["session_id"]
    with connection(settings.database, write=True) as db:
        context = jsonlib.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0])
        context["review_playback_until"] = time.time() + 30
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (jsonlib.dumps(context), sid))
    # Even a "confident" decode could be the assistant's own voice through the speaker.
    heard = turn(app_client, token, audio="!Yes, confirm my order")
    assert heard["cue"] == "error" and "still reading" in heard["assistant_message"]
    assert app_client.get("/api/v1/orders").json() == []


def test_cancel_gesture_ends_the_review_without_ordering(app_client, device):
    token = device["token"]
    review_id = reviewed(app_client, token)
    cancelled = gesture(app_client, token, kind="cancel_double_press")
    assert cancelled.status_code == 200 and cancelled.json()["intent"] == "CANCEL_CONFIRMATION"
    assert not cancelled.json()["cart"]["requires_confirmation"]
    assert gesture(app_client, token, review_id=review_id).status_code == 409
    assert app_client.get("/api/v1/orders").json() == []


def test_one_device_cannot_confirm_another_tables_review(app_client, device):
    other = app_client.post("/api/v1/devices", json={"name": "Table 8", "table_number": 8}).json()
    review_id = reviewed(app_client, device["token"])
    # The other device knows (or guesses) the review id, but it only ever reaches its own table's session.
    stolen = gesture(app_client, other["token"], review_id=review_id)
    assert stolen.status_code == 409 and stolen.json()["code"] == "gesture_no_review"
    assert app_client.get("/api/v1/orders").json() == []


def test_gesture_needs_a_valid_device_token_and_well_formed_request(app_client, device):
    assert gesture(app_client, "forged-token", review_id="0" * 16).status_code == 401
    bad = app_client.post("/api/v1/device/gesture", json={"request_id": str(uuid.uuid4()), "gesture": "long_press"},
                          headers={"Authorization": f"Bearer {device['token']}"})
    assert bad.status_code == 422  # An ordinary push-to-talk press is not a confirmation gesture.


def test_concurrent_devices_keep_independent_carts_and_orders(app_client):
    import concurrent.futures
    tables = [2, 5, 9, 11]
    tokens = [app_client.post("/api/v1/devices", json={"name": f"T{t}", "table_number": t}).json()["token"]
              for t in tables]
    dishes = ["idli", "masala dosa", "filter coffee", "medu vada"]

    def session(token, dish):
        turn(app_client, token, text=f"Add two {dish}")
        review = turn(app_client, token, text="Confirm my order")
        return gesture(app_client, token, review_id=review["confirmation"]["review_id"]).json()

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        results = list(pool.map(session, tokens, dishes))
    assert all(r["cue"] == "ordered" for r in results)
    orders = app_client.get("/api/v1/orders").json()
    assert sorted(o["table_number"] for o in orders) == tables
    for order in orders:
        assert len(order["items"]) == 1 and order["items"][0]["quantity"] == 2
