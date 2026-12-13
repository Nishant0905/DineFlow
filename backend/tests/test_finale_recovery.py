"""Finale off-script audit fixes (docs/HACKATHON_EVALUATION.md). Sentences differ from the frozen audit set
(scripts/eval/offscript-finale.json) on purpose: these pin the behaviour, the audit measures generalization."""
import pytest


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


@pytest.mark.parametrize("text,lang", [
    ("can jain customers eat the rava dosa", "en-IN"), ("is your gobi manchurian vegan", "en-IN"),
    ("does the veg biryani have nuts", "en-IN"), ("how many calories does the masala chai have", "en-IN"),
    ("क्या पनीर टिक्का जैन लोगों के लिए ठीक है", "hi-IN"), ("ರವೆ ದೋಸೆ ಜೈನ ಆಹಾರಕ್ಕೆ ಸರಿಯೇ", "kn-IN"),
])
def test_dietary_suitability_is_never_guessed(send, text, lang):
    result = send(text, lang)
    assert result["intent"] == "ASK_INGREDIENTS" and lines(result) == []
    # Only recorded ingredients/allergens, then a referral to staff in the customer's language.
    assert any(word in result["assistant_message"] for word in ("staff", "स्टाफ", "ಸಿಬ್ಬಂದಿ"))
    assert "good choice" not in result["assistant_message"].lower()


def test_allergy_question_without_a_dish_refers_to_staff(send):
    result = send("my daughter can't have peanuts, what is safe here", "en-IN")
    assert lines(result) == [] and "staff" in result["assistant_message"]


def test_dietary_word_on_an_order_adds_nothing(send):
    # Changed deliberately by the dietary-intelligence release (brief section 8, docs/DIETARY_INTELLIGENCE.md): when the
    # restaurant has recorded how a dish is made Jain (Rava Dosa: onion is removable), "one jain rava dosa" is added with
    # that kitchen note instead of being refused. A dish whose Jain suitability is not recorded still adds nothing and
    # refers to staff: that original expectation is kept, below.
    result = send("one jain rava dosa", "en-IN")
    assert lines(result) == [("rava-dosa", 1, "no_onion|diet:jain")]


def test_dietary_word_on_an_order_with_unrecorded_suitability_adds_nothing(client, send):
    assert client.patch("/api/v1/admin/menu/rava-dosa", json={"food_info": {}, "customizations": []}).status_code == 200
    result = send("one jain rava dosa", "en-IN")
    assert lines(result) == [] and "staff" in result["assistant_message"]


def test_coconut_is_not_a_nut_question(send):
    assert lines(send("two idli please")) == [("idli", 2, "")]


def test_a_changed_budget_is_used_and_changes_nothing(client, send):
    menu = {i["id"]: i for i in client.get("/api/v1/restaurants/1/menu").json()["items"]}
    send("anything nice under 250 rupees?")
    result = send("actually, make it under 70")
    assert lines(result) == [] and result["recommended_items"]
    assert all(menu[i["id"]]["price_paise"] <= 7000 for i in result["recommended_items"])


def test_hindi_bare_hundred_is_a_budget(client, send):
    menu = {i["id"]: i for i in client.get("/api/v1/restaurants/1/menu").json()["items"]}
    result = send("सौ रुपये के अंदर क्या मिलेगा", "hi-IN")
    assert result["recommended_items"]
    assert all(menu[i["id"]]["price_paise"] <= 10000 for i in result["recommended_items"])


def test_two_hundred_still_wins_over_hundred(client, send):
    menu = {i["id"]: i for i in client.get("/api/v1/restaurants/1/menu").json()["items"]}
    result = send("दो सौ रुपये से कम में कुछ बताइए", "hi-IN")
    assert any(menu[i["id"]]["price_paise"] > 10000 for i in result["recommended_items"])


def test_party_statement_does_not_block_a_group_order(send):
    result = send("we're six people, three paneer tikka, two dal tadka and six butter naan")
    assert lines(result) == [("butter-naan", 6, ""), ("dal-tadka", 2, ""), ("paneer-tikka", 3, "")]


def test_party_statement_alone_changes_nothing(send):
    assert lines(send("there are five of us")) == []


def test_could_someone_come_calls_staff_for_the_table(client, send, sid):
    result = send("could somebody come to help us")
    assert result["intent"] == "CALL_STAFF" and lines(result) == []
    rows = client.get("/api/v1/staff-requests").json()
    assert [(r["table_number"], r["status"]) for r in rows] == [(4, "OPEN")]

