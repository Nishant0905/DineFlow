"""Finale fallback audit: when Sarvam cannot be used (timeout, rate limit, server error, rejected key, budget
exhausted), a cloud-assisted turn changes nothing and says so truthfully; the same session keeps working locally in
English; and the Intelligence Inspector reports the real fallback reason. Mocked transport: no network, no key."""
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.intelligence import Advisor
from app.main import create_app
from app.sarvam import SarvamClient
from conftest import authorize
from test_intelligence import KEY, Chat


def build(tmp_path, status, budget=5):
    settings = replace(Settings(), database=tmp_path / "f.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="selective", sarvam_budget_rupees=budget, inspector=True,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(Chat(status=status))), "selective")
    return settings, advisor


@pytest.mark.parametrize("status,reason", [("timeout", "timeout"), (429, "rate_limited"), (503, None),
                                           (401, None), (200, "budget_reached")])
def test_cloud_language_turn_without_sarvam_is_truthful_and_commits_nothing(tmp_path, status, reason):
    settings, advisor = build(tmp_path, status, budget=0 if reason == "budget_reached" else 5)
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 6}).json()["session_id"]
        said = client.post("/api/v1/conversations/message",
                           json={"session_id": sid, "text": "இரண்டு இட்லி கொடுங்க", "language": "ta-IN"})
        assert said.status_code == 200
        result = said.json()
        assert result["cart"]["items"] == [] and result.get("order") is None
        assert "Tamil" in result["assistant_message"] and "staff" in result["assistant_message"]
        assert not any(word in result["assistant_message"].lower() for word in ("added", "sent", "placed"))
        persisted = client.get(f"/api/v1/sessions/{sid}/cart").json()
        assert persisted["items"] == [] and persisted["order"] is None
        record = client.get(f"/api/v1/inspector/sessions/{sid}").json()["events"][-1]
        assert record["committed_changes"] == []
        assert record["processing"]["route"] == "local_after_cloud_unavailable"
        assert record["processing"]["insight_received"] is False
        if reason:
            assert record["processing"]["fallback_reason"] == reason
        else:
            assert record["processing"]["fallback_reason"]  # e.g. http_503 / a key rejection label
        assert "sk_test" not in str(record)
        # The same session still orders locally in English.
        english = client.post("/api/v1/conversations/message",
                              json={"session_id": sid, "text": "two idli please", "language": "en-IN"}).json()
        assert [(l["item_id"], l["quantity"]) for l in english["cart"]["items"]] == [("idli", 2)]


def test_dispatch_is_idempotent_across_a_retried_confirmation(tmp_path):
    """A retried "Yes, confirm" (same request id, e.g. after a network drop) never places a second order."""
    settings = replace(Settings(), database=tmp_path / "r.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0)
    with TestClient(create_app(settings, clock=lambda: None)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 2}).json()["session_id"]
        send = lambda text, **extra: client.post("/api/v1/conversations/message", json={
            "session_id": sid, "text": text, "language": "en-IN", **extra})
        send("one masala dosa")
        send("confirm my order")
        request_id = "0b1c4f0e-7d0a-4e5e-9a55-9c2c0c3f7a10"
        first = send("Yes, confirm", request_id=request_id)
        again = send("Yes, confirm", request_id=request_id)
        assert first.status_code == 200 and first.json()["order"]
        assert again.status_code == 409
        orders = [o for o in client.get("/api/v1/orders").json() if o["table_number"] == 2]
        assert len(orders) == 1


def test_restart_keeps_cart_and_order(tmp_path):
    settings = replace(Settings(), database=tmp_path / "s.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0)
    with TestClient(create_app(settings, clock=lambda: None)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
        client.post("/api/v1/conversations/message",
                    json={"session_id": sid, "text": "two filter coffee", "language": "en-IN"})
    with TestClient(create_app(settings, clock=lambda: None)) as client:  # A new process on the same database.
        cart = client.get(f"/api/v1/sessions/{sid}/cart").json()
        assert [(l["item_id"], l["quantity"]) for l in cart["items"]] == [("filter-coffee", 2)]
