import pytest

from app.conversation import normalize, qty


@pytest.mark.parametrize(("text", "intent"), [
    ("Hello", "GREETING"), ("Show me the menu", "SHOW_MENU"),
    ("Do you have filter coffee?", "ASK_AVAILABILITY"),
    ("How much does Masala Dosa cost?", "ASK_PRICE"),
    ("What vegetarian food do you recommend?", "FILTER_VEGETARIAN"),
    ("Suggest non vegetarian", "FILTER_NON_VEGETARIAN"),
    ("What do you have under two hundred rupees?", "FILTER_BUDGET"),
    ("Show me desserts", "FILTER_CATEGORY"),
    ("What are the ingredients in Paneer Tikka?", "ASK_INGREDIENTS"),
    ("What is my total?", "GET_TOTAL"), ("Show my order", "VIEW_CART"),
    ("Can you help?", "REQUEST_HELP"), ("Blue skies today", "UNKNOWN_INTENT"),
])
def test_intents(send, text, intent):
    assert send(text)["intent"] == intent


@pytest.mark.parametrize("word", ["two", "दो", "do", "ಎರಡು", "eradu", "२", "೨", "２"])
def test_quantity_normalization(word):
    assert qty(normalize(word)) == 2


def test_combined_filters_and_recommendation_reference(send):
    result = send("I want something vegetarian under 200 rupees")
    items = result["recommended_items"]
    assert items and all(i["vegetarian"] and i["price_paise"] < 20000 for i in items)
    assert send("Give me the first one")["cart"]["items"][0]["item_id"] == items[0]["id"]
    assert all(not i["vegetarian"] for i in send("Non vegetarian suggestions")["recommended_items"])
    assert all(i["category"] == "desserts" for i in send("Desserts")["recommended_items"])


@pytest.mark.parametrize(("text", "lang", "expected"), [
    ("Give me one filter coffee", "en-IN", [("filter-coffee", 1)]),
    ("Give me two masala dosas and one filter coffee", "en-IN", [("masala-dosa", 2), ("filter-coffee", 1)]),
    ("दो मसाला डोसा और एक फ़िल्टर कॉफ़ी चाहिए", "hi-IN", [("masala-dosa", 2), ("filter-coffee", 1)]),
    ("ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಮತ್ತು ಒಂದು ಫಿಲ್ಟರ್ ಕಾಫಿ ಕೊಡಿ", "kn-IN", [("masala-dosa", 2), ("filter-coffee", 1)]),
    ("Teen masala dosa aur ek filter coffee chahiye", "hi-IN", [("masala-dosa", 3), ("filter-coffee", 1)]),
    ("Ondu veg biryani kodi", "kn-IN", [("veg-biryani", 1)]),
    ("Add one filttr coffee", "en-IN", [("filter-coffee", 1)]),
    ("Veg Biryani", "en-IN", [("veg-biryani", 1)]),
    ("I would like a masala dosa", "en-IN", [("masala-dosa", 1)]),
    ("I would like two idlis", "en-IN", [("idli", 2)]),
])
def test_add(send, text, lang, expected):
    result = send(text, lang)
    assert result["intent"] == "ADD_ITEM"
    assert [(line["item_id"], line["quantity"]) for line in result["cart"]["items"]] == expected


def test_change_customization_remove_and_totals(send):
    assert send("Give me two masala dosas and one filter coffee")["cart"]["total_paise"] == 29000
    changed = send("Make one dosa less spicy")
    assert changed["intent"] == "MODIFY_ITEM"
    assert [(l["item_id"], l["quantity"], l["instruction"]) for l in changed["cart"]["items"]] == [
        ("masala-dosa", 1, ""), ("filter-coffee", 1, ""), ("masala-dosa", 1, "mild")]
    assert send("Change coffee quantity to 3")["cart"]["total_paise"] == 39000
    assert send("Remove coffee")["cart"]["total_paise"] == 24000
    assert send("What is my total?")["assistant_message"] == "That comes to ₹240."
    assert send("clear my cart")["cart"]["items"] == []


def test_unavailable_item_gets_a_natural_decline(client, send):
    send("Give me one filter coffee")
    client.patch("/api/v1/admin/menu/filter-coffee", json={"available": False})
    assert send("Change coffee quantity to 2")["assistant_message"] == "Sorry, we don't have that today."


def test_natural_reply_phrasing_names_the_actual_result(send):
    added = send("Give me two masala dosas and one filter coffee")
    assert added["assistant_message"] == "I've added 2 × Masala Dosa, 1 × Filter Coffee. Your total is now ₹290."
    changed = send("Change coffee quantity to 3")
    assert changed["assistant_message"] == "Sure, I've changed the quantity of Filter Coffee to 3. Your total is now ₹390."
    modified = send("Make one dosa less spicy")
    assert modified["assistant_message"] == "Done, I've made that change to Masala Dosa. Your total is now ₹390."
    reduced = send("Remove one coffee")
    assert reduced["assistant_message"].startswith("Sure, I've changed the quantity of Filter Coffee to 2.")
    removed = send("Remove coffee")
    assert removed["assistant_message"] == "I've removed Filter Coffee from your order. Your total is now ₹240."


def test_previous_dish_reference_and_multiple_items(send):
    send("Give me masala dosa and paneer tikka")
    assert send("Make it less spicy")["cart"]["items"][-1]["instruction"] == "mild"
    assert send("Remove masala dosa and paneer tikka")["cart"]["items"] == []


def test_ambiguous_and_unknown(send):
    first = send("Give me two dosa")
    assert first["requires_clarification"]
    assert not first["cart"]["items"]
    assert send("Yes, confirm")["requires_clarification"]
    clarified = send("Rava Dosa")
    assert clarified["cart"]["items"][0]["quantity"] == 2
    assert set(i["item_id"] for i in send("Add one pizza")["cart"]["items"]) == {"rava-dosa"}


@pytest.mark.parametrize("text", ["Add -2 idli", "Add minus two idli", "Add zero idli", "Add 21 idli"])
def test_invalid_quantity(send, text):
    assert not send(text)["cart"]["items"]


def test_unavailable_and_atomic_add(client, send):
    assert client.patch("/api/v1/admin/menu/filter-coffee", json={"available": False}).status_code == 200
    assert not send("Give me idli and filter coffee")["cart"]["items"]
    assert "Unavailable" in send("Is filter coffee available?")["assistant_message"]


def test_unavailable_item_offers_a_genuinely_available_alternative(client, send):
    assert client.patch("/api/v1/admin/menu/paneer-butter-masala", json={"available": False}).status_code == 200
    reply = send("Give me paneer butter masala")
    assert not reply["cart"]["items"]
    assert "Paneer Tikka" in reply["assistant_message"]


def test_unavailable_item_alternative_prefers_the_cheapest_same_primary_ingredient_match(client, send):
    assert client.patch("/api/v1/admin/menu/veg-biryani", json={"available": False}).status_code == 200
    reply = send("Give me veg biryani")
    assert not reply["cart"]["items"]
    # Idli, Masala Dosa, Plain Dosa and Chicken Biryani all list "rice" first, same as Veg
    # Biryani; the cheapest of them, Idli, is offered.
    assert "Idli" in reply["assistant_message"]


def test_unavailable_item_with_no_available_alternative_at_all_stays_plain(client, send):
    others = ("idli", "medu-vada", "plain-dosa", "rava-dosa", "paneer-tikka", "gobi-manchurian",
             "chicken-tikka", "veg-biryani", "chicken-biryani", "paneer-butter-masala", "dal-tadka",
             "butter-naan", "filter-coffee", "masala-chai", "lime-soda", "gulab-jamun", "kesari-bath")
    for item_id in (*others, "masala-dosa"):
        assert client.patch(f"/api/v1/admin/menu/{item_id}", json={"available": False}).status_code == 200
    reply = send("Give me masala dosa")
    assert not reply["cart"]["items"]
    assert reply["assistant_message"] == "Sorry, we don't have that today."


def test_allergy_uses_known_data(send):
    reply = send("I have an allergy to milk. Does Paneer Tikka contain it?")
    assert "milk" in reply["assistant_message"]
    assert "verify with staff" in reply["assistant_message"]


def test_explicit_confirmation_cancellation_and_idempotency(send, client):
    assert not send("Confirm my order")["requires_confirmation"]
    send("Add two masala dosas")
    assert not send("Yes, confirm")["order"]
    assert send("Confirm my order")["requires_confirmation"]
    for unclear in ("Yes", "Sure", "I cannot confirm", "Yes confirm maybe"):
        assert not send(unclear)["order"]
    assert not send("No, cancel")["requires_confirmation"]
    assert not send("Yes, confirm")["order"]
    assert "2 × Masala Dosa" in send("Confirm my order")["assistant_message"]
    confirmed = send("Yes, confirm")
    assert confirmed["order"]["status"] == "NEW"
    assert confirmed["conversation_state"] == "ORDER_CONFIRMED"
    assert send("Yes, confirm")["order"]["id"] == confirmed["order"]["id"]
    assert len(client.get("/api/v1/orders").json()) == 1


def test_version_and_snapshot_price(send, client):
    send("Give me coffee")
    send("Confirm my order")
    send("Add one idli")
    assert not send("Yes, confirm")["order"]
    send("Confirm my order")
    client.patch("/api/v1/admin/menu/filter-coffee", json={"price_paise": 5500})
    assert not send("Yes, confirm")["order"]
    assert send("Confirm my order")["cart"]["total_paise"] == 11500
    order = send("Yes, confirm")["order"]
    client.patch("/api/v1/admin/menu/filter-coffee", json={"price_paise": 7000})
    assert client.get(f'/api/v1/orders/{order["id"]}').json()["items"][0]["unit_price_paise"] == 5500


@pytest.mark.parametrize(("locale", "add", "review", "final"), [
    ("hi-IN", "दो मसाला डोसा", "ऑर्डर कन्फर्म करो", "हाँ, कन्फर्म"),
    ("kn-IN", "ಎರಡು ಮಸಾಲೆ ದೋಸೆ", "ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "ಹೌದು, ದೃಢೀಕರಿಸಿ"),
])
def test_regional_confirmation(send, locale, add, review, final):
    assert send(add, locale)["cart"]["total_paise"] == 24000
    assert send(review, locale)["requires_confirmation"]
    assert send(final, locale)["order"]


def test_unknown_addition_does_not_partially_update_cart(send):
    assert not send("Give me idli and pizza")["cart"]["items"]


def test_hindi_give_command_does_not_set_quantity_to_two(send):
    assert send("मसाला डोसा दे दो", "hi-IN")["cart"]["items"][0]["quantity"] == 1


def test_conflicting_menu_aliases_require_clarification(client, send):
    client.patch("/api/v1/admin/menu/idli", json={"names": {"en-IN": "Filter Coffee"}})
    result = send("Give me filter coffee")
    assert result["requires_clarification"] and not result["cart"]["items"]


def test_ambiguous_edit_retires_pending_confirmation(send):
    send("Add masala dosa and plain dosa")
    assert send("Confirm my order")["requires_confirmation"]
    result = send("Remove dosa")
    assert result["requires_clarification"] and not result["cart"]["requires_confirmation"]
    send("What is my total?")
    assert not send("Yes, confirm")["order"]


def test_two_homophone_in_unambiguous_order_slot(send):
    result = send("Give me to masala doses and one filtr coffee.")
    assert result["cart"]["total_paise"] == 29000


@pytest.mark.parametrize(("utterance", "locale"), [
    ("I don't want two masala dosas", "en-IN"),
    ("दो मसाला डोसा नहीं चाहिए", "hi-IN"),
    ("Eradu masala dosa beda", "kn-IN"),
    ("Yesterday I said two masala dosas on the phone", "en-IN"),
])
def test_non_order_mentions_do_not_mutate(send, utterance, locale):
    assert not send(utterance, locale)["cart"]["items"]


def test_ampersand_keeps_grounding_atomic(send):
    assert not send("Add 1 idli & 1 pizza")["cart"]["items"]
    assert send("2 masala dosa & 1 filter coffee", "hi-IN")["cart"]["total_paise"] == 29000


def test_native_bounds_and_targeted_cart_edits(send):
    result = send("2 ಜನರಿಗೆ ನೂರೈವತ್ತು ರೂಪಾಯಿಗಿಂತ ಕಡಿಮೆ ಸಸ್ಯಾಹಾರಿ ತೋರಿಸಿ", "kn-IN")
    assert result["intent"] == "FILTER_BUDGET"
    assert result["recommended_items"]
    assert all(i["price_paise"] < 15000 for i in result["recommended_items"])
    send("ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಮತ್ತು ಒಂದು ಫಿಲ್ಟರ್ ಕೊಫಿ ಕೊಡಿ", "kn-IN")
    assert send("ಕಾಫಿಯ ಪ್ರಮಾಣ ಮೂರು ಮಾಡಿ", "kn-IN")["cart"]["total_paise"] == 39000
    assert send("एक डोसे में मिर्च कम रखें", "hi-IN")["cart"]["items"][-1]["instruction"] == "mild"
    assert send("एक फ़िल्टर कॉफ़ी हटा दीजिए", "hi-IN")["cart"]["total_paise"] == 34000


def test_regional_consent_is_exact_and_requires_current_review(send):
    send("Ondu idli kodi", "kn-IN")
    assert send("ಹೌದು, ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "kn-IN")["order"] is None
    assert send("order drudhikarisi", "kn-IN")["cart"]["requires_confirmation"]
    assert send("ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ maybe", "kn-IN")["order"] is None
    assert send("ಹೌದು, ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "kn-IN")["order"]


def test_hindi_loanword_nukta_spelling_is_normalized(send):
    send("एक फ़िल्टर कॉफ़ी दीजिए", "hi-IN")
    assert send("मेरा ऑर्डर कन्फ़र्म करो", "hi-IN")["cart"]["requires_confirmation"]


def test_conversation_locale_is_persistent_and_switch_explicit(client):
    base = "/api/v1"
    sid = client.post(base + "/sessions", json={"language": "hi-IN"}).json()["session_id"]

    def send(text):
        return client.post(base + "/conversations/message", json={"session_id": sid, "text": text}).json()

    assert send("Mujhe two masala dosa chahiye.")["cart"]["total_paise"] == 24000
    hindi = send("કુદરતી ભૂલ coffee")
    assert hindi["language"] == "hi-IN" and "समझ नहीं आया" in hindi["assistant_message"]
    assert client.patch(f"{base}/sessions/{sid}/language", json={"language": "kn-IN"}).status_code == 200
    kannada = send("ಒಟ್ಟು ಎಷ್ಟು?")
    assert kannada["language"] == "kn-IN" and "ಒಟ್ಟು" in kannada["assistant_message"]
    assert kannada["cart"]["total_paise"] == 24000


def test_followups_are_grounded_and_keep_diet_budget_and_spice(send):
    initial = send("Recommend a mild vegetarian meal under ₹200")
    assert initial["recommended_items"]
    assert all(i["vegetarian"] and i["price_paise"] < 20000 and "mild" in i["customizations"]
               for i in initial["recommended_items"])
    cheaper = send("Anything cheaper?")
    assert cheaper["recommended_items"]
    assert all(i["price_paise"] < initial["recommended_items"][0]["price_paise"] and i["vegetarian"]
               and "mild" in i["customizations"] for i in cheaper["recommended_items"])
    # Round 3 suggests one or two dishes by default, so the follow-up may list a single cheaper dish.
    index = min(1, len(cheaper["recommended_items"]) - 1)
    expected = cheaper["recommended_items"][index]["id"]
    selected = send(f"I'll take the {('first', 'second')[index]} one")
    assert selected["cart"]["items"][0]["item_id"] == expected
    assert send("Actually, make that three.")["cart"]["items"][0]["quantity"] == 3
    assert send("Add another one.")["cart"]["items"][0]["quantity"] == 4
    assert send("Make mine less spicy.")["cart"]["items"][0]["instruction"] == "mild"


def test_clarification_retains_quantity_and_other_line_but_not_consent(send):
    result = send("I will have a couple of dosas and a coffee")
    assert result["requires_clarification"] and not result["cart"]["items"]
    assert send("How much is rava dosa?")["requires_clarification"]
    assert not send("Yes, confirm")["order"]
    assert send("I like the sound of masala dosa.")["requires_clarification"]
    resolved = send("Plain dosa")
    assert not resolved["requires_clarification"]
    assert {(line["item_id"], line["quantity"]) for line in resolved["cart"]["items"]} == {
        ("plain-dosa", 2), ("filter-coffee", 1),
    }


@pytest.mark.parametrize("phrase", [
    "My last order had coffee", "I want to know about coffee", "I might order coffee later",
    "I don't think I'd like coffee", "Don't remove coffee", "Don't clear my cart",
])
def test_passive_and_negative_mentions_never_mutate(send, phrase):
    added = send("One masala dosa")
    result = send(phrase)
    assert result["cart"] == added["cart"]
    assert result["order"] is None


def test_there_is_no_sales_claim_until_completed_orders_exist(client, send):
    result = send("Suggest me your bestseller")
    assert result["intent"] == "ASK_POPULAR"
    assert "house specialties" in result["assistant_message"]
    for _ in range(5):
        send("Three chai")
        send("Confirm my order")
        order = send("Yes, confirm")["order"]
        for status in ("ACCEPTED", "PREPARING", "READY", "COMPLETED"):
            assert client.patch(f'/api/v1/orders/{order["id"]}/status', json={"status": status}).status_code == 200
    result = send("Which dish is the bestseller?")
    assert [i["id"] for i in result["recommended_items"]] == ["masala-chai"]
    assert "completed orders" in result["assistant_message"]


def test_an_intent_provider_cannot_propose_consent_or_unlisted_actions(client, settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from conftest import authorize

    class Provider:
        def predict(self, text):
            return "CONFIRM_ORDER"

    with TestClient(create_app(settings, intent_provider=Provider())) as guarded:
        authorize(guarded, settings)
        sid = guarded.post("/api/v1/sessions", json={}).json()["session_id"]

        def send(text):
            return guarded.post("/api/v1/conversations/message", json={"session_id": sid, "text": text}).json()

        send("Add coffee")
        assert send("Confirm my order")["requires_confirmation"]
        assert not send("I agree to something")["order"]
        assert not guarded.get("/api/v1/orders").json()


def test_alternative_quantities_require_a_new_answer_before_mutation(send):
    send("One chai")
    send("Confirm my order")
    unclear = send("Add two or three filter coffees")
    assert unclear["requires_clarification"] and not unclear["requires_confirmation"]
    assert [line["item_id"] for line in unclear["cart"]["items"]] == ["masala-chai"]
    assert not send("Yes, confirm")["order"]
    fixed = send("three")
    assert [(line["item_id"], line["quantity"]) for line in fixed["cart"]["items"]] == [
        ("masala-chai", 1), ("filter-coffee", 3),
    ]
    assert not fixed["requires_clarification"]


def test_recommendation_references_do_not_cross_sessions(client, send):
    # Round 3 response policy: one or two suggestions by default, not three (docs/RECOMMENDATIONS.md).
    assert 1 <= len(send("What's your specialty?")["recommended_items"]) <= 2
    other = client.post("/api/v1/sessions", json={}).json()["session_id"]
    result = client.post("/api/v1/conversations/message", json={
        "session_id": other, "text": "I'll take the second one",
    }).json()
    assert not result["cart"]["items"]
    assert result["order"] is None


def test_fractional_quantity_does_not_turn_into_the_last_digit(send):
    result = send("Add 1.5 masala dosas")
    assert not result["cart"]["items"]
    assert "quantity" in result["assistant_message"]
