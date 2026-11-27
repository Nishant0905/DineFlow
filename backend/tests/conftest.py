from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return replace(Settings(), database=tmp_path / "test.db", frontend=tmp_path / "dist", provider="disabled", max_mb=1)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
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
