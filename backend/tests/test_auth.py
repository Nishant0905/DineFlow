"""Staff authentication, role authorization, customer order isolation and device token handling."""
import json
import logging
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.database import connection
from app.main import create_app
from conftest import authorize

PROTECTED = [
    ("get", "/api/v1/orders", None),
    ("get", f"/api/v1/orders/{uuid.uuid4()}", None),
    ("patch", f"/api/v1/orders/{uuid.uuid4()}/status", {"status": "ACCEPTED"}),
    ("get", "/api/v1/staff-requests", None),
    ("post", "/api/v1/staff-requests/1/attend", {}),
    ("post", "/api/v1/staff-requests/1/resolve", {}),
    ("get", "/api/v1/admin/menu", None),
    ("patch", "/api/v1/admin/menu/idli", {"available": False}),
    ("patch", "/api/v1/admin/menu/idli", {"price_paise": 1}),
    ("get", "/api/v1/admin/summary", None),
    ("post", "/api/v1/devices", {"name": "x"}),
    ("get", "/api/v1/devices", None),
    ("patch", f"/api/v1/devices/{uuid.uuid4()}", {"table_number": 2}),
    ("post", f"/api/v1/devices/{uuid.uuid4()}/revoke", None),
    ("post", f"/api/v1/devices/{uuid.uuid4()}/new-party", None),
    ("get", "/api/v1/staff/users", None),
    ("post", "/api/v1/staff/users", {"username": "eve", "password": "0123456789", "role": "admin"}),
]


@pytest.fixture
def anon(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def call(client, method, path, body):
    return getattr(client, method)(path, **({"json": body} if body is not None else {}))


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_every_staff_endpoint_rejects_anonymous_requests(anon, method, path, body):
    response = call(anon, method, path, body)
    assert response.status_code == 401, (path, response.text)


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_stolen_or_invalid_tokens_are_rejected(anon, method, path, body):
    anon.headers["Authorization"] = "Bearer " + "x" * 43
    assert call(anon, method, path, body).status_code == 401
    anon.headers["Authorization"] = "Bearer "
    assert call(anon, method, path, body).status_code == 401


def placed_order(client, table=4):
    sid = client.post("/api/v1/sessions", json={"table_number": table}).json()["session_id"]
    for text in ("Add one idli", "Confirm my order", "Yes, confirm"):
        reply = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": text})
    return sid, reply.json()["order"]


def test_role_matrix_is_enforced_on_the_server(settings):
    with TestClient(create_app(settings)) as admin, TestClient(create_app(settings)) as kitchen, \
            TestClient(create_app(settings)) as service:
        authorize(admin, settings, "admin")
        authorize(kitchen, settings, "kitchen")
        authorize(service, settings, "service")
        _, order = placed_order(admin)
        status = f"/api/v1/orders/{order['id']}/status"
        # Kitchen: orders, status, availability. Not prices, names, summary, devices or accounts.
        assert kitchen.get("/api/v1/orders").status_code == 200
        assert kitchen.patch(status, json={"status": "ACCEPTED"}).status_code == 200
        assert kitchen.patch("/api/v1/admin/menu/idli", json={"available": False}).status_code == 200
        assert kitchen.patch("/api/v1/admin/menu/idli", json={"price_paise": 100}).status_code == 403
        assert kitchen.patch("/api/v1/admin/menu/idli", json={"available": True, "price_paise": 100}).status_code == 403
        assert kitchen.get("/api/v1/admin/summary").status_code == 403
        assert kitchen.post("/api/v1/devices", json={"name": "x"}).status_code == 403
        assert kitchen.get("/api/v1/staff/users").status_code == 403
        # Service: reads orders and handles staff requests; cannot change orders or the menu.
        assert service.get(f"/api/v1/orders/{order['id']}").status_code == 200
        assert service.get("/api/v1/staff-requests").status_code == 200
        assert service.patch(status, json={"status": "PREPARING"}).status_code == 403
        assert service.patch("/api/v1/admin/menu/idli", json={"available": True}).status_code == 403
        assert service.get("/api/v1/devices").status_code == 403
        # Admin: everything.
        assert admin.patch("/api/v1/admin/menu/idli", json={"available": True, "price_paise": 6000}).status_code == 200
        assert admin.get("/api/v1/admin/summary").status_code == 200
        assert admin.get("/api/v1/staff/users").status_code == 200


def test_cookie_sessions_need_the_same_origin_header_for_writes(anon, settings):
    with connection(settings.database, write=True) as db:
        auth.create_user(db, "chef", "a long kitchen password", "kitchen")
    login = anon.post("/api/v1/staff/login", json={"username": "chef", "password": "a long kitchen password"})
    assert login.status_code == 200 and "token" not in login.json()
    cookie = login.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert anon.get("/api/v1/orders").status_code == 200  # Reads work with the cookie alone.
    forged = anon.patch("/api/v1/admin/menu/idli", json={"available": False})
    assert forged.status_code == 403  # What a cross-site form or fetch could send.
    real = anon.patch("/api/v1/admin/menu/idli", json={"available": False}, headers={"X-Requested-With": "dineflow"})
    assert real.status_code == 200
    assert anon.post("/api/v1/staff/logout").status_code == 200
    assert anon.get("/api/v1/orders").status_code == 401


def test_passwords_are_hashed_and_wrong_ones_are_throttled(anon, settings):
    with connection(settings.database, write=True) as db:
        auth.create_user(db, "owner", "owner password 123", "admin")
        stored = db.execute("SELECT password_hash FROM staff_users WHERE username='owner'").fetchone()[0]
    assert stored.startswith("scrypt$") and "owner password 123" not in stored
    for _ in range(5):
        assert anon.post("/api/v1/staff/login", json={"username": "owner", "password": "guess"}).status_code == 401
    # Locked out now, even with the right password.
    assert anon.post("/api/v1/staff/login", json={"username": "owner", "password": "owner password 123"}).status_code == 429
    unknown = anon.post("/api/v1/staff/login", json={"username": "nobody", "password": "x"})
    assert unknown.status_code == 401 and unknown.json()["detail"] == "Username or password is not correct."


def test_first_run_setup_needs_the_logged_code_and_works_once(settings, caplog):
    caplog.set_level(logging.WARNING)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/staff/setup").json() == {"required": True, "demo": False}
        code = client.app.state.setup_code
        assert code and code in caplog.text
        body = {"username": "owner", "password": "a strong password"}
        assert client.post("/api/v1/staff/setup", json={**body, "setup_code": "WRONG-CODE"}).status_code == 403
        assert client.post("/api/v1/staff/setup", json={**body, "setup_code": code, "password": "short"}).status_code == 422
        made = client.post("/api/v1/staff/setup", json={**body, "setup_code": code.lower()})
        assert made.status_code == 201 and made.json()["role"] == "admin"
        assert client.get("/api/v1/staff/me").json()["role"] == "admin"  # Signed in by the setup cookie.
        again = client.post("/api/v1/staff/setup", json={**body, "username": "intruder", "setup_code": code})
        assert again.status_code == 409
        assert client.get("/api/v1/staff/setup").json()["required"] is False
    with TestClient(create_app(settings)) as restarted:
        assert restarted.app.state.setup_code is None  # An administrator exists: no new code is printed.


def test_demo_accounts_exist_only_in_explicit_demo_mode(settings):
    demo = replace(settings, demo_staff=True)
    with TestClient(create_app(demo)) as client:
        login = client.post("/api/v1/staff/login", json={"username": "demo-kitchen", "password": "demo-kitchen-pass"})
        assert login.status_code == 200 and login.json()["demo"] is True
        assert client.get("/api/v1/staff/me").json()["demo"] is True
    # The same database started without demo mode: demo accounts are switched off and their sessions end.
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/staff/login",
                           json={"username": "demo-admin", "password": "demo-admin-pass"}).status_code == 401
        assert client.get("/api/v1/staff/setup").json()["required"] is True  # Demo accounts never count as setup.
    # Production refuses demo mode even when asked.
    with TestClient(create_app(replace(settings, demo_staff=True, production=True))) as client:
        assert client.post("/api/v1/staff/login",
                           json={"username": "demo-admin", "password": "demo-admin-pass"}).status_code == 401


def test_staff_sessions_expire_and_deactivation_revokes_them(settings):
    with TestClient(create_app(settings)) as admin, TestClient(create_app(settings)) as cook:
        authorize(admin, settings, "admin")
        authorize(cook, settings, "kitchen")
        assert cook.get("/api/v1/orders").status_code == 200
        cook_id = next(u["id"] for u in admin.get("/api/v1/staff/users").json() if u["username"] == "test-kitchen")
        assert admin.patch(f"/api/v1/staff/users/{cook_id}", json={"active": False}).status_code == 200
        assert cook.get("/api/v1/orders").status_code == 401
        with connection(settings.database, write=True) as db:
            past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
            db.execute("UPDATE staff_sessions SET expires_at=?", (past,))
        assert admin.get("/api/v1/orders").status_code == 401
        me = admin.get("/api/v1/staff/me")
        assert me.status_code == 401


def test_an_admin_cannot_lock_themselves_out(client):
    me = next(u for u in client.get("/api/v1/staff/users").json() if u["username"] == "test-admin")
    assert client.patch(f"/api/v1/staff/users/{me['id']}", json={"active": False}).status_code == 409
    assert client.patch(f"/api/v1/staff/users/{me['id']}", json={"role": "kitchen"}).status_code == 409


def test_staff_token_environment_variable_still_works_for_scripts(settings):
    with TestClient(create_app(replace(settings, staff_token="s3cret-token-value"))) as client:
        client.headers["Authorization"] = "Bearer s3cret-token-value"
        assert client.post("/api/v1/devices", json={"name": "Table 1"}).status_code == 201
        client.headers["Authorization"] = "Bearer s3cret-token-valuX"
        assert client.get("/api/v1/devices").status_code == 401


def test_customers_see_only_their_own_orders(settings, anon):
    sid, order = placed_order(anon, table=4)
    other_sid, other = placed_order(anon, table=7)
    mine = anon.get(f"/api/v1/sessions/{sid}/orders/{order['id']}")
    assert mine.status_code == 200 and mine.json()["number"] == order["number"]
    # Another table's order through my session, a guessed id, or the staff endpoint: all indistinguishable.
    for path in (f"/api/v1/sessions/{sid}/orders/{other['id']}", f"/api/v1/sessions/{sid}/orders/{uuid.uuid4()}",
                 f"/api/v1/sessions/{uuid.uuid4()}/orders/{order['id']}"):
        response = anon.get(path)
        assert response.status_code == 404 and "Table" not in response.text
    assert anon.get(f"/api/v1/orders/{other['id']}").status_code == 401
    # Spoken status only ever reports the session's own order.
    status = anon.post("/api/v1/conversations/message", json={"session_id": other_sid, "text": "What's my order status?"})
    assert order["number"] not in status.json()["assistant_message"]


def test_expired_customer_sessions_reveal_nothing(settings, anon):
    sid, order = placed_order(anon)
    with connection(settings.database, write=True) as db:
        old = (datetime.now(timezone.utc) - timedelta(hours=settings.session_hours + 1)).isoformat()
        db.execute("UPDATE customer_sessions SET created_at=? WHERE id=?", (old, sid))
    assert anon.get(f"/api/v1/sessions/{sid}/orders/{order['id']}").status_code == 404
    assert anon.get(f"/api/v1/sessions/{sid}/cart").status_code == 404
    assert anon.post("/api/v1/conversations/message", json={"session_id": sid, "text": "status"}).status_code == 404


def test_device_tokens_are_never_listed_or_logged(client, settings, caplog):
    caplog.set_level(logging.DEBUG)
    made = client.post("/api/v1/devices", json={"name": "Table 2", "table_number": 2}).json()
    token = made["token"]
    listing = client.get("/api/v1/devices").text
    assert token not in listing and "token_hash" not in listing
    with connection(settings.database) as db:
        assert token not in json.dumps([dict(r) for r in db.execute("SELECT * FROM devices")])
    client.get("/api/v1/device/state", headers={"Authorization": f"Bearer {token}"})
    assert token not in caplog.text


def test_revoked_and_reassigned_devices_lose_access_to_previous_orders(client):
    made = client.post("/api/v1/devices", json={"name": "Table 2", "table_number": 2}).json()
    headers = {"Authorization": f"Bearer {made['token']}"}
    for text in ("Add one idli", "Confirm my order"):
        client.post("/api/v1/device/turn", data={"request_id": str(uuid.uuid4()), "text": text}, headers=headers)
    sid = client.get("/api/v1/device/state", headers=headers).json()["session_id"]
    client.post("/api/v1/conversations/message", json={"session_id": sid, "text": "Yes, confirm"})
    assert client.get("/api/v1/device/state", headers=headers).json()["order"]
    # Reassigned to another table: the old table's order and cart are gone from this device's view.
    client.patch(f"/api/v1/devices/{made['id']}", json={"table_number": 5})
    state = client.get("/api/v1/device/state", headers=headers).json()
    assert state["order"] is None and state["cart"]["items"] == [] and state["session_id"] != sid
    # Revoked: nothing works, and a replay of an earlier request id is refused too.
    client.post(f"/api/v1/devices/{made['id']}/revoke")
    assert client.get("/api/v1/device/state", headers=headers).status_code == 401
    replay = client.post("/api/v1/device/turn", data={"request_id": str(uuid.uuid4()), "text": "status"}, headers=headers)
    assert replay.status_code == 401


def test_service_staff_can_reset_a_table_for_a_new_party(settings):
    with TestClient(create_app(settings)) as admin, TestClient(create_app(settings)) as waiter:
        authorize(admin, settings, "admin")
        authorize(waiter, settings, "service")
        made = admin.post("/api/v1/devices", json={"name": "Table 6", "table_number": 6}).json()
        headers = {"Authorization": f"Bearer {made['token']}"}
        admin.post("/api/v1/device/turn", data={"request_id": str(uuid.uuid4()), "text": "Add one idli"}, headers=headers)
        before = admin.get("/api/v1/device/state", headers=headers).json()["session_id"]
        assert waiter.post(f"/api/v1/devices/{made['id']}/new-party").status_code == 200
        after = admin.get("/api/v1/device/state", headers=headers).json()
        assert after["session_id"] != before and after["cart"]["items"] == []


def test_production_defaults_to_secure_staff_cookies(monkeypatch):
    import importlib

    import app.config as config

    monkeypatch.setenv("DINEFLOW_ENV", "production")
    monkeypatch.delenv("DINEFLOW_SECURE_COOKIES", raising=False)
    try:
        assert importlib.reload(config).Settings().secure_cookies is True
        monkeypatch.delenv("DINEFLOW_ENV")
        assert importlib.reload(config).Settings().secure_cookies is False
    finally:
        importlib.reload(config)
