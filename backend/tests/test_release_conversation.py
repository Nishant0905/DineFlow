from uuid import uuid4


def quantities(reply):
    return {line["item_id"]: line["quantity"] for line in reply["cart"]["items"]}


def turn(client, sid, text, **fields):
    response = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": text, **fields})
    assert response.status_code == 200, response.text
    return response.json()


def test_original_complex_request_is_staged_and_committed_once(client, sid):
    result = turn(client, sid, "Add 1 dosa, 1 masandosa, 1 panitika and 2 filter coffee. So, actually make it 3 filter coffee.",
                  diagnostics=True)
    assert not quantities(result) and result["requires_clarification"]
    assert set(result["diagnostics"]["plan"]["options"]) == {"masala-dosa", "plain-dosa", "rava-dosa"}
    assert "3 × Filter Coffee" in result["assistant_message"]
    assert turn(client, sid, "Place my order")["requires_clarification"]
    assert not client.get("/api/v1/orders").json()
    result = turn(client, sid, "The plain one")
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
