from uuid import uuid4

import pytest


def quantities(reply):
    return {line["item_id"]: line["quantity"] for line in reply["cart"]["items"]}


def turn(client, sid, text, **fields):
    response = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": text, **fields})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("transcript", [
    "Add 1 dosa, 1 masandosa, 1 panitika and 2 filter coffee. So, actually make it 3 filter coffee.",
    "Add 1 Dosa, 1 Mesandosa, 1 Panitika and 2 Filtrecofis. Actually, make it 3 Filtrecofis.",
    "Add 1 Dosa, 1 Messendoza, 1 Panitikar and 2 Fil Tracoffes. Actually, make it 3 Fil Tracoffes.",
])
@pytest.mark.parametrize("choice", ["The plain one", "The plane 1, please"])
def test_original_complex_request_is_staged_and_committed_once(client, sid, transcript, choice):
    result = turn(client, sid, transcript,
                  diagnostics=True)
    assert not quantities(result) and result["requires_clarification"]
    assert set(result["diagnostics"]["plan"]["options"]) == {"masala-dosa", "plain-dosa", "rava-dosa"}
    assert "3 × Filter Coffee" in result["assistant_message"]
    assert turn(client, sid, "Place my order")["requires_clarification"]
    assert not client.get("/api/v1/orders").json()
    result = turn(client, sid, choice)
    assert quantities(result) == {"plain-dosa": 1, "masala-dosa": 1, "paneer-tikka": 1, "filter-coffee": 3}
    assert not result["requires_clarification"]


def test_auto_preserves_cart_across_multiple_languages(client, sid):
    cases = [
        ("What do you recommend?", "en-IN", {}),
        ("एक मसाल दोसा ऐड करो", "hi-IN", {"masala-dosa": 1}),
        ("Actually make that three", "en-IN", {"masala-dosa": 3}),
        ("एक कॉफी भी जोड़ दो", "hi-IN", {"masala-dosa": 3, "filter-coffee": 1}),
        ("ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?", "kn-IN", {"masala-dosa": 3, "filter-coffee": 1}),
        ("Coffee", "kn-IN", {"masala-dosa": 3, "filter-coffee": 2}),
        ("Ek masala dosa add karo aur two filter coffee", "hi-IN", {"masala-dosa": 4, "filter-coffee": 4}),
    ]
    for text, language, expected in cases:
        result = turn(client, sid, text)
        assert result["language"] == language
        assert quantities(result) == expected


def test_revision_changes_the_pending_increment_and_negation_closes_review(client, sid):
    turn(client, sid, "Add two coffees")
    result = turn(client, sid, "Add two coffees, actually make that three")
    assert quantities(result) == {"filter-coffee": 5}
    assert turn(client, sid, "Review my order")["requires_confirmation"]
    assert not turn(client, sid, "Yes, wait, don't confirm yet")["requires_confirmation"]
    assert not turn(client, sid, "Yes, confirm")["order"]
    assert not client.get("/api/v1/orders").json()


def test_duplicate_turn_does_not_add_again(client, sid):
    request_id = str(uuid4())
    assert quantities(turn(client, sid, "Add coffee", request_id=request_id)) == {"filter-coffee": 1}
    response = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "Add coffee", "request_id": request_id,
    })
    assert response.status_code == 409
    repeat = turn(client, sid, "What's my total?")
    assert quantities(repeat) == {"filter-coffee": 1}


def test_explicit_mixed_mutations_are_atomic(client, sid):
    turn(client, sid, "Two Masala Dosas")
    result = turn(client, sid, "Add coffee and remove one Masala Dosa", diagnostics=True)
    assert quantities(result) == {"masala-dosa": 1, "filter-coffee": 1}
    assert [step["operation"] for step in result["diagnostics"]["plan"]["steps"]] == ["ADD_ITEM", "REMOVE_ITEM"]
    result = turn(client, sid, "Add coffee and remove two Masala Dosas")
    assert quantities(result) == {"masala-dosa": 1, "filter-coffee": 1}


def test_food_names_in_other_scripts_do_not_switch_an_established_locale(client, sid):
    turn(client, sid, "Please speak in Hindi")
    result = turn(client, sid, "ಮಸಾಲೆ ದೋಸೆ")
    assert result["language"] == "hi-IN"
    assert quantities(result) == {"masala-dosa": 1}


def test_unrelated_mutation_cannot_abandon_pending_clarification(client, sid):
    original = turn(client, sid, "One dosa")
    assert original["requires_clarification"]
    result = turn(client, sid, "Add filter coffee")
    assert result["requires_clarification"] and quantities(result) == {"filter-coffee": 1}
    assert turn(client, sid, "Place my order")["requires_clarification"]
    assert not turn(client, sid, "Yes, confirm")["order"]
    result = turn(client, sid, "The masala one")
    assert not result["requires_clarification"] and quantities(result) == {"masala-dosa": 1, "filter-coffee": 1}


def test_quoted_clear_instruction_does_not_delete_cart(client, sid):
    turn(client, sid, "One filter coffee")
    result = turn(client, sid, "What happens when I say clear my cart?")
    assert quantities(result) == {"filter-coffee": 1}
    assert quantities(turn(client, sid, "Please clear my cart")) == {}


def test_voice_consent_is_bound_to_review_and_session(client, sid, monkeypatch):
    async def recognized_consent(_audio, _language, *, review_pending, prior_language=None):
        assert review_pending
        return {"transcript": "Yes, confirm", "confirmation_confident": review_pending, "needs_review": False,
                "consent": {"decision": "approve" if review_pending else "none"}}

    monkeypatch.setattr(client.app.state.speech, "transcribe", recognized_consent)
    other = client.post("/api/v1/sessions", json={"table_number": 5}).json()["session_id"]
    for session in (sid, other):
        turn(client, session, "One idli")
        assert turn(client, session, "Review my order")["requires_confirmation"]
    receipt = client.post("/api/v1/speech/transcribe", data={"session_id": sid},
                          files={"audio": ("fixture.wav", b"fixture")}).json()["confirmation_receipt"]
    for target, text in ((other, "Yes, confirm"), (sid, "Yes, place my order")):
        denied = client.post("/api/v1/conversations/message", json={
            "session_id": target, "text": text, "source": "local", "confirmation_receipt": receipt,
        })
        assert denied.status_code == 422
    turn(client, sid, "Cancel confirmation")
    turn(client, sid, "Review my order")
    denied = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "Yes, confirm", "source": "local", "confirmation_receipt": receipt,
    })
    assert denied.status_code == 422
    assert client.get("/api/v1/orders").json() == []
    assert quantities(turn(client, sid, "What's my total?")) == {"idli": 1}
    assert quantities(turn(client, other, "What's my total?")) == {"idli": 1}


def test_bare_multi_item_order_keeps_both_known_and_ambiguous_mentions(client, sid):
    result = turn(client, sid, "One dosa and two filter coffees")
    assert result["requires_clarification"] and "2 × Filter Coffee" in result["assistant_message"]
    assert quantities(turn(client, sid, "The rava one")) == {"rava-dosa": 1, "filter-coffee": 2}
