from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings
from app.database import connection
from app.main import create_app


def authorize(client, settings, role="admin", username=None):
    """Sign a TestClient in as a staff member (bearer token, as a script would). Returns the token."""
    username = username or f"test-{role}"
    with connection(settings.database, write=True) as db:
        if not db.execute("SELECT 1 FROM staff_users WHERE username=?", (username,)).fetchone():
            auth.create_user(db, username, "correct horse battery", role)
    response = client.post("/api/v1/staff/login", json={"username": username, "password": "correct horse battery",
                                                        "issue_token": True})
    assert response.status_code == 200, response.text
    client.cookies.clear()  # Use only the bearer token, so tests don't depend on cookie handling.
    client.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return response.json()["token"]


@pytest.fixture
def settings(tmp_path):
    # Most tests exercise verified spoken consent placing an order directly (SPOKEN_DISPATCH=hold with a zero hold),
    # the path every other safeguard sits on. test_dispatch_hold.py covers the hold and the default "button" mode.
    return replace(Settings(), database=tmp_path / "test.db", frontend=tmp_path / "dist", provider="disabled", max_mb=1,
                   spoken_dispatch="hold", dispatch_hold_seconds=0)


@pytest.fixture
def client(settings):
    """Signed in as an administrator, because most tests drive the kitchen too. Authorization itself is
    tested with unauthenticated and role-limited clients in test_auth.py."""
    # Restaurant time unknown unless a test injects a clock (test_recommendations.py does, at fixed local times):
    # recommendations then rank without meal periods, which keeps these tests independent of the time of day.
    with TestClient(create_app(settings, clock=lambda: None)) as client:
        authorize(client, settings)
        yield client


@pytest.fixture
def sid(client):
    response = client.post("/api/v1/sessions", json={"table_number": 4})
    assert response.status_code == 201
    return response.json()["session_id"]


@pytest.fixture
def send(client, sid):
    def send(text, lang="en-IN", **extra):
        response = client.post("/api/v1/conversations/message",
                               json={"session_id": sid, "text": text, "language": lang, **extra})
        assert response.status_code == 200, response.text
        return response.json()
    return send
