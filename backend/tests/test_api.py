import concurrent.futures
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import create_app
from conftest import authorize
from app.speech import LocalWhisper, SpeechProblem


def test_health_and_menu(client):
    for path in ["/health", "/api/v1/health"]:
        result = client.get(path).json()
        assert result["status"] == "ok"
        assert not result["speech"]["available"]
    assert client.get("/api/v1/restaurants").json()[0]["name"] == "The Bengaluru Kitchen"
    assert len(client.get("/api/v1/restaurants/1/menu").json()["items"]) == 18
    assert client.get("/api/v1/restaurants/2/menu").status_code == 404
    assert client.get("/api/v1/missing").status_code == 404
    assert client.get("/openapi.json").status_code == 200


def test_cart_isolation_invalid_input_and_mutation(client, sid, send):
    url = f"/api/v1/sessions/{sid}/cart/items"
    other = client.post("/api/v1/sessions", json={"table_number": 6}).json()["session_id"]
    assert client.post("/api/v1/sessions", json={"table_number": 25}).status_code == 404
    assert client.post("/api/v1/sessions", json={"table_number": "4"}).status_code == 422
    assert client.get(f"/api/v1/sessions/{uuid4()}/cart").status_code == 404
    assert client.post(url, json={"item_id": "idli", "quantity": -1}).status_code == 422
    assert client.post(url, json={"item_id": "../dosa"}).status_code == 422
    assert client.post(url, json={"item_id": "idli", "instruction": "mild"}).status_code == 409
    line = client.post(url, json={"item_id": "idli", "quantity": 2}).json()["items"][0]["id"]
    assert client.delete(f"/api/v1/sessions/{other}/cart/items/{line}").status_code == 404
    assert client.get(f"/api/v1/sessions/{other}/cart").json()["items"] == []
    send("Confirm my order")
    assert client.patch(url + "/" + line, json={"quantity": 3}).json()["total_paise"] == 18000
    assert not send("Yes, confirm")["order"]
    assert client.delete(url + "/" + line).json()["total_paise"] == 0


def test_status_and_persistence(client, send, settings):
    send("Add coffee")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    path = f'/api/v1/orders/{order["id"]}'
    assert client.patch(path + "/status", json={"status": "READY"}).status_code == 409
    for status in ("ACCEPTED", "PREPARING", "READY"):
        assert client.patch(path + "/status", json={"status": status}).json()["status"] == status
    assert send("Is my order ready?")["order"]["status"] == "READY"
    with TestClient(create_app(settings)) as restarted:
        authorize(restarted, settings)  # Staff sessions survive a restart (stored hashed in SQLite).
        assert restarted.get(path).json()["status"] == "READY"
        assert restarted.get("/api/v1/admin/summary").json()["confirmed_value_paise"] == 5000
    assert client.patch(path + "/status", json={"status": "COMPLETED"}).status_code == 200


def test_cancelled_excluded_and_availability_revalidated(client, send):
    send("Add coffee")
    send("Confirm my order")
    client.patch("/api/v1/admin/menu/filter-coffee", json={"available": False})
    assert not send("Yes, confirm")["order"]
    client.patch("/api/v1/admin/menu/filter-coffee", json={"available": True})
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    client.patch(f'/api/v1/orders/{order["id"]}/status', json={"status": "CANCELLED"})
    summary = client.get("/api/v1/admin/summary").json()
    assert summary["confirmed_count"] == summary["confirmed_value_paise"] == 0
    assert summary["status_counts"] == {"CANCELLED": 1}


def test_confirmation_concurrency_and_speech_confidence(client, send, sid, monkeypatch):
    send("Add idli")
    send("Confirm my order")
    body = {"session_id": sid, "text": "Yes, confirm", "source": "local"}
    assert client.post("/api/v1/conversations/message", json=body).status_code == 422
    assert not client.get("/api/v1/orders").json()

    assert client.post("/api/v1/conversations/message", json={**body, "confirmation_confident": True}).status_code == 422
    assert not client.get("/api/v1/orders").json()

    async def recognized_consent(_audio, _language, *, review_pending, prior_language=None):
        assert review_pending
        return {"transcript": "Yes, confirm", "confirmation_confident": review_pending, "needs_review": False,
                "consent": {"decision": "approve" if review_pending else "none"}}

    monkeypatch.setattr(client.app.state.speech, "transcribe", recognized_consent)
    token = client.post("/api/v1/speech/transcribe", data={"session_id": sid},
                        files={"audio": ("fixture.wav", b"fixture")}).json()["confirmation_receipt"]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: client.post("/api/v1/conversations/message",
                                  json={**body, "confirmation_receipt": token}), range(2)))
    assert all(response.status_code == 200 for response in responses)
    assert len({response.json()["order"]["id"] for response in responses}) == 1
    assert len(client.get("/api/v1/orders").json()) == 1


def test_audio_validation(client):
    path = "/api/v1/speech/transcribe"
    assert client.post(path, files={"audio": ("x.wav", b"")}).json()["code"] == "no_speech"
    assert client.post(path, files={"audio": ("x.exe", b"test")}).status_code == 415
    wav = b"RIFF\x00\x00\x00\x00WAVE"
    assert client.post(path, files={"audio": ("x.wav", wav)}).status_code == 503
    assert client.post(path, data={"language": "xx"}, files={"audio": ("x.wav", wav)}).status_code == 422
    assert client.post(path, files={"audio": ("x.wav", wav + bytes(1024 * 1024))}).status_code == 413
    chunked = client.post("/api/v1/sessions", content=iter([b"x" * 9000, b"x" * 9000]),
                          headers={"content-type": "application/json"})
    assert chunked.status_code == 413


def test_speech_error_and_missing_binary(settings):
    class FailingWhisper(LocalWhisper):
        async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
            raise SpeechProblem(504, "speech_timeout", "Transcription timed out.")

    with TestClient(create_app(settings, FailingWhisper)) as client:
        result = client.post("/api/v1/speech/transcribe", files={"audio": ("x.webm", b"test")})
        assert result.status_code == 504 and result.json()["code"] == "speech_timeout"
    with TestClient(create_app(replace(settings, provider="local", binary="dineflow-missing-binary"))) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert not client.get("/api/v1/capabilities").json()["speech"]["available"]


def test_concurrent_customers_can_finalize_independent_orders(client):
    from concurrent.futures import ThreadPoolExecutor

    def order(item):
        session = client.post("/api/v1/sessions", json={"table_number": 6}).json()["session_id"]
        def turn(text):
            return client.post("/api/v1/conversations/message", json={"session_id": session, "text": text}).json()
        turn(f"Add {item}")
        assert turn("Confirm my order")["requires_confirmation"]
        return turn("Yes, confirm")["order"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(order, ["idli", "filter coffee"])
    assert first["number"] != second["number"]
    assert [first["items"][0]["item_id"], second["items"][0]["item_id"]] == ["idli", "filter-coffee"]
