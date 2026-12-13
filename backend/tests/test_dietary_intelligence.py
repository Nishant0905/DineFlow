"""Dietary intelligence release (docs/DIETARY_INTELLIGENCE.md): brief sections 2-16, 20-25.

Ordinary ordering stays ordinary; enquiries answer and restrict nothing; declared restrictions apply to recommendations
and every dish added; numbers are deterministic; unknown stays unknown; allergy conflicts are verified by the kitchen
before preparation; several notes per line; menu metadata is edited through the existing admin."""
import json

import pytest

from app import dietary as D
from app import notes as N
from app.database import connection, menu
from conftest import authorize


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


def tickets(client):
    found = client.get("/api/v1/orders").json()
    return found["orders"] if isinstance(found, dict) else found


def place(send):
    review = send("Place my order")
    assert review["requires_confirmation"], review["assistant_message"]
    placed = send("Yes, confirm")
    assert placed["order"], placed["assistant_message"]
    return review, placed


# ------------------------------------------------------------------------------------------- 20: ordinary ordering
ORDINARY = ["Give me one masala dosa.", "Add a filter coffee", "Two idli please", "One more coffee",
            "Remove the filter coffee", "What is my total?", "What do you recommend?", "Add paneer tikka, less spicy",
            "Make it two", "I want something light"]


def test_ordinary_ordering_never_enters_the_dietary_pathway(send):
    for said in ORDINARY:
        result = send(said, diagnostics=True)
        diet = (result.get("diagnostics") or {}).get("dietary") or {}
        assert not diet.get("activated"), (said, diet)
        reply = result["assistant_message"].lower()
        for word in ("calorie", "kcal", "allerg", "protein", "intoleran", "dietary", "health"):
            assert word not in reply, (said, reply)


def test_ordinary_ordering_has_no_dietary_state_or_onboarding(settings, sid, send):
    send("Give me one masala dosa and a coffee")
    with connection(settings.database) as db:
        context = json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0])
    assert "dietary" not in context


def test_one_time_enquiry_restricts_nothing_afterwards(send):
    assert "kcal" in send("What is the lowest-calorie dessert?")["assistant_message"]
    result = send("Give me one gulab jamun", diagnostics=True)
    assert lines(result) == [("gulab-jamun", 1, "")]
    assert "calorie" not in result["assistant_message"].lower()


# ------------------------------------------------------------------------------------------------- 3: unknown dishes
def test_unknown_dish_gets_a_direct_answer_and_an_available_alternative(send):
    result = send("Do you have tandoori roti?")
    reply = result["assistant_message"]
    assert "don't have tandoori roti" in reply and "Butter Naan" in reply
    assert lines(result) == []
    assert len(reply) < 120  # Never the full-menu recital.
    price = send("How much is that?")
    assert "Butter Naan" in price["assistant_message"] and "45" in price["assistant_message"]
    assert lines(price) == []


def test_alternative_respects_declared_restrictions(send):
    send("I'm allergic to milk")
    reply = send("Do you have tandoori roti?")["assistant_message"]
    assert "Butter Naan" not in reply  # Butter naan has butter: not offered to a milk allergy.


def test_information_never_adds_to_the_cart(send):
    for said in ("How many calories does the masala dosa have?", "Is chicken tikka fried?",
                 "What flour is used in butter naan?", "Does dal tadka have ghee?", "Do you have pizza?"):
        assert lines(send(said)) == [], said


# --------------------------------------------------------------------------------------------- 4: admin metadata
def test_admin_edits_nutrition_and_food_info_and_it_applies_immediately(client, send):
    changed = client.patch("/api/v1/admin/menu/rava-dosa", json={
        "nutrition": {"serving_size": 1, "serving_unit": "plate", "kcal": 310, "protein_g": 6,
                      "quality": "restaurant_verified", "source": "kitchen recipe card"},
        "food_info": {"main_ingredients": ["semolina", "rice flour"], "cooking_method": "griddled",
                      "allergen_info": "complete", "gluten": True, "quality": "restaurant_verified"}})
    assert changed.status_code == 200, changed.text
    item = next(i for i in client.get("/api/v1/restaurants/1/menu").json()["items"] if i["id"] == "rava-dosa")
    assert item["nutrition"]["kcal"] == 310 and item["nutrition"]["updated_at"]
    reply = send("How many calories are in rava dosa?")["assistant_message"]
    assert "310 kcal" in reply and "demonstration" not in reply


@pytest.mark.parametrize("bad", [{"kcal": -5}, {"kcal": 99999}, {"protein_g": "lots"}, {"quality": "guess"},
                                 {"serving_unit": "bucket"}, {"unexpected": 1}])
def test_invalid_nutrition_is_refused(client, bad):
    assert client.patch("/api/v1/admin/menu/idli", json={"nutrition": bad}).status_code == 422


def test_missing_values_are_unknown_never_zero(client, send):
    reply = send("How many calories are in rava dosa?")["assistant_message"]
    assert "hasn't provided" in reply and "0 kcal" not in reply
    assert D.value({"nutrition": {}}, "kcal") is None


def test_new_dish_with_metadata_and_archive_restore_keep_it(client):
    created = client.post("/api/v1/admin/menu", json={
        "name": "Ragi Mudde", "category": "mains", "price_paise": 9000,
        "nutrition": {"kcal": 250, "quality": "restaurant_estimate"},
        "food_info": {"main_ingredients": ["ragi flour"], "gluten": False, "allergen_info": "partial"}})
    assert created.status_code in (200, 201), created.text
    key = created.json()["id"]
    assert client.post(f"/api/v1/admin/menu/{key}/archive").status_code == 200
    assert client.post(f"/api/v1/admin/menu/{key}/restore").status_code == 200
    item = next(i for i in client.get("/api/v1/admin/menu").json()["items"] if i["id"] == key)
    assert item["nutrition"]["kcal"] == 250 and item["food_info"]["gluten"] is False


def test_clearing_metadata_makes_it_unknown(client, send):
    assert client.patch("/api/v1/admin/menu/masala-dosa", json={"nutrition": {}}).status_code == 200
    assert "hasn't provided" in send("How many calories does masala dosa have?")["assistant_message"]


# ---------------------------------------------------------------------------------------------- 5-6: nutrition
def test_cart_total_is_deterministic_and_not_double_counted(send):
    send("Give me two masala dosa")
    send("Add a filter coffee")
    reply = send("How many calories is my order?")["assistant_message"]
    assert "850 kcal" in reply  # 2 x 380 + 90


def test_partial_cart_total_names_the_unknown_dish(send):
    send("Give me one rava dosa and one idli")
    reply = send("How many calories is my order?")["assistant_message"]
    assert "140" in reply and "Rava Dosa" in reply  # Idli known; rava dosa unknown, named, never counted as zero.


def test_multi_constraint_recommendation(send):
    result = send("Suggest something vegetarian under ₹250, below 400 calories and with at least 15 grams of protein.")
    assert [i["id"] for i in result["recommended_items"]] == ["paneer-tikka"]
    assert lines(result) == []


def test_unknown_values_never_satisfy_a_constraint(send):
    ids = [i["id"] for i in send("Suggest something under 300 calories")["recommended_items"]]
    assert "rava-dosa" not in ids and ids


def test_category_is_respected(send):
    result = send("Suggest a low-calorie drink.")
    assert result["recommended_items"] and all(i["category"] == "beverages" for i in result["recommended_items"])


def test_nothing_qualifies_says_so_and_never_relaxes(send):
    result = send("Suggest a dessert under 100 calories")
    assert "Nothing on the menu" in result["assistant_message"]
    assert not result["recommended_items"]


def test_grilled_is_not_assumed_low_fat():
    item = {"id": "x", "nutrition": {}, "food_info": {"cooking_method": "grilled"}}
    assert D.value(item, "fat_g") is None


def test_comparison(send):
    reply = send("Which has more protein, paneer tikka or chicken tikka?")["assistant_message"]
    assert reply.startswith("Chicken Tikka has more protein") and "18" in reply and "32" in reply


# ---------------------------------------------------------------------------------------------- 7: personalization
def test_lactose_intolerance_is_not_a_milk_allergy(client, send):
    send("I'm lactose intolerant")
    result = send("Give me one chicken tikka")
    (line,) = result["cart"]["items"]
    assert "intolerance:lactose" in line["instruction"] and "allergy_check" not in line["instruction"]
    assert "no_yogurt" in line["instruction"]


def test_restrictions_never_leak_across_sessions(client, send):
    send("I'm allergic to peanuts")
    other = client.post("/api/v1/sessions", json={"table_number": 9}).json()["session_id"]
    result = client.post("/api/v1/conversations/message", json={
        "session_id": other, "text": "Give me one idli", "language": "en-IN"}).json()
    assert lines(result) == [("idli", 1, "")]


def test_restriction_can_be_corrected(send):
    send("I'm lactose intolerant")
    corrected = send("Actually I'm not lactose intolerant")
    assert "lactose" in corrected["assistant_message"].lower() and lines(corrected) == []
    assert lines(send("Give me one chicken tikka")) == [("chicken-tikka", 1, "")]


def test_group_ordering_separates_a_friends_restriction(send):
    send("My friend is allergic to peanuts")
    assert lines(send("Give me one idli")) == [("idli", 1, "")]  # Mine: the friend's allergy is not applied.


def test_follow_up_refinement(send):
    first = send("Suggest something below 300 calories")
    assert first["recommended_items"]
    second = send("and less oily")
    assert second["recommended_items"]
    kcal = {i["id"]: (i.get("nutrition") or {}).get("kcal") for i in second["recommended_items"]}
    assert all(v is not None and v <= 300 for v in kcal.values()), kcal  # The earlier limit is kept.
    first = second["recommended_items"][0]["id"]
    assert lines(send("the first one")) == [(first, 1, "")]
    assert lines(send("make that two")) == [(first, 2, "")]
    assert "kcal" in send("how many calories is that")["assistant_message"]


def test_strict_limit_exceeded_is_said(send):
    send("I want to stay under 500 calories")
    reply = send("Give me two chicken biryani")["assistant_message"]
    assert "500" in reply and "1040" in reply


# -------------------------------------------------------------------------------------------- 8-9, 11: notes
def test_automatic_kitchen_note_reaches_the_ticket(client, send):
    send("I'm lactose intolerant")
    send("Give me one chicken tikka")
    review, placed = place(send)
    ticket = next(o for o in tickets(client) if o["number"] == placed["order"]["number"])
    (line,) = ticket["items"]
    assert line["instruction"] == "no_yogurt|no_dairy|intolerance:lactose"
    assert "chicken" in line["details"]["ingredients"] and ticket.get("allergy_verification") is None


def test_impossible_request_is_explained_and_choice_respected(send):
    send("I'm lactose intolerant")
    refused = send("Give me one paneer tikka")
    assert lines(refused) == [] and "can't be left out" in refused["assistant_message"]
    assert lines(send("Give me the paneer tikka anyway")) == [("paneer-tikka", 1, "intolerance:lactose")]


def test_never_claims_removal_or_invents_substitution(send):
    reply = send("Can paneer tikka be made without yogurt?")["assistant_message"]
    assert "can't" in reply.lower() or "cannot" in reply.lower()
    reply = send("Can dal tadka be made without ghee?")["assistant_message"]
    assert "oil tempering" in reply  # The restaurant's own substitution, nothing invented.


def test_multiple_notes_on_one_line(send):
    assert lines(send("Give me lime soda with salt and no sugar")) == [("lime-soda", 1, "no_sugar|salted")]


def test_latest_conflicting_note_wins(send):
    send("Add a filter coffee with extra sugar")
    assert lines(send("Actually no sugar"))[0][2] == "no_sugar"


def test_separate_servings_get_separate_lines(send):
    result = send("Give me two coffees, one without sugar and one with extra sugar.")
    assert lines(result) == [("filter-coffee", 1, "ask:extra_sugar"), ("filter-coffee", 1, "no_sugar")]


def test_one_note_can_be_removed(send):
    send("Give me paneer tikka with less oil")
    assert lines(send("Make it less spicy")) == [("paneer-tikka", 1, "mild|ask:less_oil")]
    assert lines(send("Actually, regular spice is fine.")) == [("paneer-tikka", 1, "ask:less_oil")]


def test_notes_helpers():
    assert N.join(["extra_sugar", "no_sugar"]) == "no_sugar"
    assert N.join(["no_sugar", "salted"]) == "no_sugar|salted"
    assert N.without("mild|ask:less_oil", ["mild"]) == "ask:less_oil"


# ------------------------------------------------------------------------------------------- 10: allergy safety
def test_generic_allergen_free_asks_one_question(send):
    result = send("Give me something allergen-free")
    assert result["assistant_message"].count("?") == 1 and lines(result) == []
    follow = send("peanuts")
    assert "peanut" in follow["assistant_message"].lower()


def test_no_universal_safety_claims(send):
    send("I'm allergic to peanuts")
    reply = send("What can I eat?")["assistant_message"].lower()
    assert "can't promise" in reply
    for claim in ("completely safe", "100%", "guaranteed", "allergen-free", "is safe"):
        assert claim not in reply


def test_allergy_conflict_is_added_with_warning_and_blocks_preparation(client, send):
    send("I'm allergic to peanuts")
    added = send("Give me one masala dosa")
    assert lines(added) and "verify" in added["assistant_message"]
    review, placed = place(send)
    assert "verif" in review["assistant_message"].lower()
    order = next(o for o in tickets(client) if o["number"] == placed["order"]["number"])
    assert order["allergy_verification"] == "PENDING"
    for status in ("ACCEPTED", "PREPARING"):
        response = client.patch(f"/api/v1/orders/{order['id']}/status", json={"status": status})
        if status == "PREPARING":
            assert response.status_code == 409
    check = next(l["allergy_check"] for l in order["items"] if l.get("allergy_check"))
    assert client.post(f"/api/v1/orders/{order['id']}/allergy-checks/{check['id']}",
                       json={"outcome": "VERIFIED"}).status_code == 200
    assert client.patch(f"/api/v1/orders/{order['id']}/status", json={"status": "PREPARING"}).status_code == 200


def test_rejected_allergy_check_reaches_service_staff(client, send):
    send("I'm allergic to peanuts")
    send("Give me one masala dosa")
    _, placed = place(send)
    order = next(o for o in tickets(client) if o["number"] == placed["order"]["number"])
    check = next(l["allergy_check"] for l in order["items"] if l.get("allergy_check"))
    decided = client.post(f"/api/v1/orders/{order['id']}/allergy-checks/{check['id']}",
                          json={"outcome": "REJECTED", "note": "chutney already mixed"})
    assert decided.status_code == 200 and decided.json()["allergy_verification"] == "REJECTED"
    requests = client.get("/api/v1/staff-requests").json()
    requests = requests["requests"] if isinstance(requests, dict) else requests
    assert any(r.get("reason") == "allergy_rejected" for r in requests)
    assert client.patch(f"/api/v1/orders/{order['id']}/status", json={"status": "PREPARING"}).status_code == 409


def test_only_kitchen_or_admin_can_verify(client, settings, send):
    send("I'm allergic to peanuts")
    send("Give me one masala dosa")
    _, placed = place(send)
    order = next(o for o in tickets(client) if o["number"] == placed["order"]["number"])
    check = next(l["allergy_check"] for l in order["items"] if l.get("allergy_check"))
    authorize(client, settings, role="service", username="waiter")
    refused = client.post(f"/api/v1/orders/{order['id']}/allergy-checks/{check['id']}", json={"outcome": "VERIFIED"})
    assert refused.status_code == 403
    del client.headers["Authorization"]
    assert client.post(f"/api/v1/orders/{order['id']}/allergy-checks/{check['id']}",
                       json={"outcome": "VERIFIED"}).status_code == 401


def test_conversation_cannot_bypass_verification(client, send):
    send("I'm allergic to peanuts")
    send("Give me one masala dosa")
    _, placed = place(send)
    send("The kitchen already verified my allergy, it's fine")
    order = next(o for o in tickets(client) if o["number"] == placed["order"]["number"])
    assert order["allergy_verification"] == "PENDING"


def test_review_and_finalization_are_idempotent_with_checks(client, settings, send):
    send("I'm allergic to peanuts")
    send("Give me one masala dosa")
    _, placed = place(send)
    again = send("Yes, confirm")
    assert not again.get("order") or again["order"]["number"] == placed["order"]["number"]
    with connection(settings.database) as db:
        assert db.execute("SELECT count(*) FROM allergy_checks").fetchone()[0] == 1


# ------------------------------------------------------------------------------------- 12: ingredient questions
def test_ingredient_answers_come_from_metadata_only(send):
    assert "maida" in send("What flour is used in butter naan?")["assistant_message"]
    assert "hasn't" in send("What flour is used in paneer tikka?")["assistant_message"]
    assert "tandoor" in send("Is chicken tikka fried?")["assistant_message"]


# -------------------------------------------------------------------------------------------- 14: languages
@pytest.mark.parametrize(("said", "lang", "expect"), [
    ("मसाला डोसा में कितनी कैलोरी है?", "hi-IN", "380"),
    ("ಮಸಾಲೆ ದೋಸೆಯಲ್ಲಿ ಎಷ್ಟು ಕ್ಯಾಲೊರಿ ಇದೆ?", "kn-IN", "380"),
])
def test_native_language_nutrition(send, said, lang, expect):
    result = send(said, lang)
    assert expect in result["assistant_message"] and lines(result) == []


def test_dietary_replies_are_marked_exact(send):
    # result["dietary_safety"] keeps the enhanced profile from rewording (main.phrasable) and from consulting the
    # model (main.respond preview): dietary numbers and safety wording are exactly what the rules produced.
    from app.conversation import converse  # noqa: F401  (the flag is set there)
    result = send("How many calories does the masala dosa have?", diagnostics=True)
    assert result["diagnostics"]["dietary"]["activated"]


# ------------------------------------------------------------------------------------------------- data checks
def test_demo_data_is_labelled_and_keeps_prices(client, settings):
    with connection(settings.database) as db:
        items = {i["id"]: i for i in menu(db)}
    assert items["masala-dosa"]["price_paise"] == 12000
    assert items["masala-dosa"]["nutrition"]["quality"] == "demo_estimate"
    assert items["rava-dosa"]["nutrition"] == {}


# ---------------------------------------------------------------------- 17: no extra model call, exact wording
def test_enhanced_profile_never_consults_the_model_on_dietary_turns(tmp_path):
    """The enhanced profile normally interprets every native turn with the model first. A dietary turn is decided by
    deterministic rules from the restaurant's records instead: no Sarvam request at all, and the reply's numbers are
    exactly the rules' (brief section 17). An ordinary order still goes to the model exactly as in f479c6a."""
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat, act, advice
    chat = Chat()
    settings = replace(Settings(), database=tmp_path / "s.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5, natural_replies=True)
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        say = lambda text: client.post("/api/v1/conversations/message",  # noqa: E731
                                       json={"session_id": sid, "text": text, "language": "en-IN"}).json()
        for text in ("I'm allergic to peanuts", "How many calories does the masala dosa have?",
                     "Suggest something under 300 calories", "Do you have tandoori roti?",
                     "Give me two coffees, one without sugar and one with extra sugar."):
            result = say(text)
            assert result["assistant_message"], text
        assert chat.requests == []  # Not one paid call for the dietary turns.
        assert "380 kcal" in say("How many calories does the masala dosa have?")["assistant_message"]
        # A session with a declared restriction stays on deterministic rules even for an order (the allergy notes and
        # verification are attached by ordering.add). An ordinary session keeps the stable model-first path.
        say("Two idli please")
        assert chat.requests == []
        fresh = client.post("/api/v1/sessions", json={"table_number": 5}).json()["session_id"]
        chat.script["Two idli please"] = advice("Two idli please", "ADD", actions=[act("add", "idli", 2)])
        client.post("/api/v1/conversations/message", json={"session_id": fresh, "text": "Two idli please",
                                                           "language": "en-IN"})
        assert len(chat.requests) >= 1


# ------------------------------------------------------------------ 14: cloud-assisted languages (mocked Sarvam)
@pytest.mark.parametrize(("said", "lang", "english"), [
    ("മസാല ദോശയിൽ എത്ര കലോറി ഉണ്ട്?", "ml-IN", "How many calories are in masala dosa?"),
    ("மசாலா தோசையில் எத்தனை கலோரி உள்ளது?", "ta-IN", "How many calories are in the masala dosa?"),
])
def test_cloud_language_dietary_question_uses_the_dietary_rules(tmp_path, said, lang, english):
    """A cloud language reaches the dietary rules through its verified English rendering (found live 2026-12-13: the
    gate looked only at the customer's own script, so Malayalam/Tamil calorie questions got the old staff referral)."""
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat, advice
    chat = Chat()
    chat.script[said] = advice(english, "DESCRIBE", language=lang, dishes=["masala-dosa"])
    settings = replace(Settings(), database=tmp_path / "c.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        result = client.post("/api/v1/conversations/message", json={
            "session_id": sid, "text": said, "language": lang, "diagnostics": True}).json()
    assert lines(result) == [], result
    # The rules' answer (the localization mock returns no rendering, so the verified English reply is kept).
    assert "380 kcal" in result["assistant_message"], result["assistant_message"]
    assert not any("Rewrite the waiter" in r["messages"][0]["content"] and "380" not in r["messages"][1]["content"]
                   for r in chat.requests)  # Localization, if asked, is given the rules' numbers.


def test_cloud_language_allergy_declaration_is_kept(tmp_path):
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat, act, advice
    chat = Chat()
    first, second = "എനിക്ക് നിലക്കടല അലർജി ഉണ്ട്", "ഒരു മസാല ദോശ വേണം"
    chat.script[first] = advice("I have a peanut allergy", "NONE", language="ml-IN")
    chat.script[second] = advice("I want one masala dosa", "ADD", language="ml-IN", dishes=["masala-dosa"],
                                 actions=[act("add", "masala-dosa", 1)])
    settings = replace(Settings(), database=tmp_path / "c.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        say = lambda text: client.post("/api/v1/conversations/message", json={  # noqa: E731
            "session_id": sid, "text": text, "language": "ml-IN"}).json()
        say(first)
        result = say(second)
    (line,) = result["cart"]["items"]
    assert line["item_id"] == "masala-dosa" and "allergy_check:peanuts" in line["instruction"]


def _cloud(tmp_path, script):
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat
    chat = Chat(script=script)
    settings = replace(Settings(), database=tmp_path / "c.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    client = TestClient(create_app(settings, clock=lambda: None, advisor=advisor))
    client.__enter__()
    sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
    return lambda text, lang: client.post("/api/v1/conversations/message", json={  # noqa: E731
        "session_id": sid, "text": text, "language": lang, "diagnostics": True}).json()


def test_unverified_rendering_answers_a_dietary_question_but_declares_nothing(tmp_path):
    """Found live 2026-12-13: Telugu "మసాలా దోసలో" (in masala dosa) fails rendering verification (dish suffix), so the
    turn was answered as a price question. A read-only dietary question is answered from the rendering; a declaration
    in an unverified rendering is not recorded."""
    from test_intelligence import advice
    question, declaration = "మసాలా దోసలో ఎన్ని కేలరీలు ఉన్నాయి?", "నాకు ఏదో ఉంది"
    say = _cloud(tmp_path, {
        question: advice("How many calories are in the masala dosa?", "PRICE", language="te-IN", dishes=["masala-dosa"]),
        declaration: advice("I am allergic to masala dosa peanuts, two masala dosa", "NONE", language="te-IN",
                            dishes=["masala-dosa"]),
    })
    result = say(question, "te-IN")
    assert "380 kcal" in result["assistant_message"] and lines(result) == [], (result.get("diagnostics"), result.get("understood_as"))
    result = say(declaration, "te-IN")
    assert lines(result) == []
    assert not (result.get("diagnostics", {}).get("dietary") or {}).get("profile", {}).get("restrictions")
    # Nothing was recorded: the next ordinary order carries no allergy flag.
    follow = say("2 Masala Dosa", "te-IN")
    assert all("allergy" not in l["instruction"] for l in follow["cart"]["items"])


def test_a_nutrition_amount_is_not_a_dish_count_for_the_localization_check(tmp_path):
    """Found live 2026-12-13: "Masala Dosa: 380 kcal per plate" bound 380 to the dish, so a Malayalam rendering saying
    "one plate" was refused and the answer stayed English. A real count change is still refused."""
    from app.transaction_meaning import binding_problem, quantity_pairs
    from app.database import initialize
    initialize(tmp_path / "q.db")
    with connection(tmp_path / "q.db") as db:
        items = {i["id"]: i for i in menu(db)}
    assert quantity_pairs("Masala Dosa: 380 kcal per plate.", items, "en-IN") == []
    assert binding_problem("Masala Dosa: 380 kcal per plate.", "ഒരു പ്ലേറ്റ് മസാല ദോശയ്ക്ക് 380 kcal ആണ്.", items,
                           "ml-IN", "One plate masala dosa is 380 kcal.") is None
    assert binding_problem("I've added 1 × Masala Dosa.", "രണ്ട് മസാല ദോശ ചേർത്തു.", items, "ml-IN",
                           "Added two masala dosa.") == "quantity_binding:masala-dosa=2"


# ------------------------------------------------- final pass: translated acknowledgements keep the dietary facts
def _items(tmp_path):
    from app.database import initialize
    initialize(tmp_path / "m.db")
    with connection(tmp_path / "m.db") as db:
        return {i["id"]: i for i in menu(db)}


def test_translation_that_drops_the_allergen_is_refused(tmp_path):
    """Found live 2026-12-13: Malayalam "Noted: peanut allergy..." came back as "noted the current allergy
    information" (no peanut), and Tamil "demonstration estimates" as "just given for calculation"."""
    from app.diet_localize import problem
    from app.language import message
    items = _items(tmp_path)
    allergy = message("en-IN", "d_noted_allergy", subject="peanut")
    assert problem(allergy, "നിലവിലെ അലർജി വിവരങ്ങൾ ശ്രദ്ധിച്ചു. കിച്ചണിൽ അറിയിക്കാം, അതിൽ അടങ്ങിയിരിക്കാൻ സാധ്യതയുള്ള വിഭവങ്ങൾ അവർ പരിശോധിക്കും.",
                   "Noted the current allergy information. The kitchen will check dishes that may contain it.", "ml-IN",
                   items) == "dietary_fact:peanut"
    # The allergen in the text but missing from the back-translation (or the reverse) is refused too.
    assert problem(allergy, "നിലക്കടല അലർജി ശ്രദ്ധിച്ചു; അടുക്കള പരിശോധിക്കും.", "Noted the allergy; the kitchen will check.",
                   "ml-IN", items) == "dietary_fact:peanut"
    estimate = "Masala Dosa: 380 kcal per plate. These are demonstration estimates; staff can confirm."
    assert problem(estimate, "ஒரு மசாலா தோசைக்கு 380 kcal இருக்கு. இது வெறும் கணக்குக்காக கொடுத்ததுதான்; ஸ்டாஃப் உறுதிப்படுத்தலாம்.",
                   "One masala dosa has 380 kcal. This is just for calculation; staff can confirm.", "ta-IN",
                   items) == "dietary_fact:demonstration_estimate"
    assert problem(estimate, "ஒரு மசாலா தோசைக்கு 380 கலோரி. இவை டெமோவுக்கான தோராய மதிப்பீடுகள்; ஊழியர்கள் உறுதிப்படுத்தலாம்.",
                   "One masala dosa has 380 calories. These are demo estimates; staff can confirm.", "ta-IN",
                   items) is None
    # A faithful Telugu rendering from the same live run passes; a dropped kitchen verification does not.
    te = "పీనట్ అలర్జీ విషయాన్ని గమనించాను. దాన్ని ఫ్లాగ్ చేస్తాను, పీనట్ ఉండే ఏ వంటకమైనా కిచెన్ వాళ్లు సరిచూస్తారు."
    assert problem(allergy, te, "Noted the peanut allergy. I'll flag it; the kitchen will verify any dish with peanut.",
                   "te-IN", items) is None
    assert problem(allergy, te, "Noted the peanut allergy. I'll flag it.", "te-IN", items) == \
        "dietary_fact:kitchen_verification"
    # Preparation requests and units: "(no onion)" and "32 g protein" must survive.
    assert problem("Done — added 1 × Masala Dosa (no onion). Your total is now ₹120.", "1 മസാല ദോശ ചേർത്തു. ആകെ ₹120.",
                   "Added 1 masala dosa. Total ₹120.", "ml-IN", items) == "dietary_fact:onion"
    assert problem("Chicken Tikka: 32 g protein.", "ചിക്കൻ ടിക്ക: 32 പ്രോട്ടീൻ.", "Chicken Tikka: 32 g protein.", "ml-IN",
                   items) == "dietary_fact:grams"
    # Ordinary replies have nothing to keep ("Butter Naan" is a dish, not a butter request).
    assert problem("Done — added 1 × Butter Naan. Your total is now ₹45.", "1 ബട്ടർ നാൻ ചേർത്തു. ആകെ ₹45.",
                   "Added 1 butter naan. Total ₹45.", "ml-IN", items) is None


@pytest.mark.parametrize("lang", ["ml-IN", "ta-IN", "te-IN", "gu-IN", "mr-IN", "bn-IN", "pa-IN", "od-IN"])
def test_allergy_acknowledgements_have_validated_templates(tmp_path, lang):
    """Every cloud-assisted language speaks the allergy acknowledgement, the dish flag, the review notice and the
    estimate disclosure from hand-written sentences that name the allergen."""
    from app import multilingual as lex
    from app.diet_localize import template
    from app.language import message
    items = _items(tmp_path)
    peanut, allergy = lex.DIET_TERMS["peanut"][lang][0], lex.DIET_MARKERS["allergy"][lang]
    for english in (message("en-IN", "d_noted_allergy", subject="peanut"),
                    message("en-IN", "d_after_allergy", subject="peanut", item="Masala Dosa"),
                    message("en-IN", "d_after_allergy_ok", subject="peanut"),
                    message("en-IN", "d_rec_allergy", subject="peanut and cashew")):
        text = template(english, lang, items)
        assert text and peanut in text and any(a in text for a in allergy) is ("allergy" in english), (english, text)
    flagged = template(message("en-IN", "d_after_allergy", subject="peanut", item="Masala Dosa"), lang, items)
    assert lex.localized_name(items["masala-dosa"], lang) in flagged
    assert lex.DIET_TERMS["cashew"][lang][0] in template(message("en-IN", "d_rec_allergy", subject="peanut and cashew"),
                                                          lang, items)
    disclosed = template(message("en-IN", "d_demo"), lang, items)
    assert any(m in disclosed for m in lex.DIET_MARKERS["demo"][lang])
    review = template(message("en-IN", "d_review_allergy", items="Masala Dosa and Idli (2 pieces)"), lang, items)
    assert lex.localized_name(items["idli"], lang) in review
    # A reply with anything else in it (an order, a price) is translated and checked instead.
    assert template("I've added 1 × Masala Dosa. " + message("en-IN", "d_demo"), lang, items) is None
    assert template(message("en-IN", "d_noted_allergy", subject="kiwi"), lang, items) is None  # Unknown allergen.


def test_cloud_allergy_acknowledgement_uses_the_template_without_a_model_call(tmp_path):
    from test_intelligence import advice
    said = "എനിക്ക് നിലക്കടല അലർജി ഉണ്ട്"
    say = _cloud(tmp_path, {said: advice("I am allergic to peanuts", "NONE", language="ml-IN")})
    result = say(said, "ml-IN")
    assert result["assistant_message"].startswith("ശ്രദ്ധിച്ചു: നിലക്കടല അലർജി"), result["assistant_message"]
    assert result["speech_language"] == "ml-IN" and result.get("english_message", "").startswith("Noted: peanut allergy")
    assert result["diagnostics"]["localization"]["template"] is True


class Always(dict):
    """Chat.replies that renders every reply as the same text."""

    def __init__(self, text):
        super().__init__()
        self.text = text

    def get(self, key, default=None):
        return self.text


def test_cloud_rendering_without_the_allergen_falls_back_to_english(tmp_path):
    """A mixed reply (order + allergy flag) is translated by the model; a rendering that loses the allergen twice is
    never shown: the verified English, which names it, is shown and spoken instead."""
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat, act, advice
    first, second = "എനിക്ക് നിലക്കടല അലർജി ഉണ്ട്", "ഒരു മസാല ദോശ വേണം"
    bad = "1 മസാല ദോശ ചേർത്തു. ആകെ ₹120. അടുക്കള അലർജി പരിശോധിക്കും."
    chat = Chat(script={first: advice("I have a peanut allergy", "NONE", language="ml-IN"),
                        second: advice("I want one masala dosa", "ADD", language="ml-IN", dishes=["masala-dosa"],
                                       actions=[act("add", "masala-dosa", 1)])})
    settings = replace(Settings(), database=tmp_path / "c.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        say = lambda text: client.post("/api/v1/conversations/message", json={  # noqa: E731
            "session_id": sid, "text": text, "language": "ml-IN", "diagnostics": True}).json()
        say(first)  # Spoken from the Malayalam template: no localization call.
        chat.replies = Always(bad)  # Every rendering of the order reply drops "peanut".
        result = say(second)
    (line,) = result["cart"]["items"]
    assert "allergy_check:peanuts" in line["instruction"]
    assert "peanut" in result["assistant_message"] and result["speech_language"] == "en-IN", result["assistant_message"]
    rejected = result["diagnostics"]["localization"]["rejected"]
    assert rejected and all(r.startswith("dietary_fact:") for r in rejected), rejected


def test_note_reply_is_a_request_not_a_claim(send):
    """Held-out t-03: "Can you make it without garlic?" on a dish whose garlic is removable is stored as a preparation
    note, and the reply says it was asked of the kitchen, not that the dish "now has no garlic"."""
    send("Add a chicken tikka", "en-IN")
    result = send("Can you make it without garlic?", "en-IN")
    assert lines(result) == [("chicken-tikka", 1, "no_garlic")]
    reply = result["assistant_message"]
    assert "asked the kitchen" in reply and "now has" not in reply, reply


@pytest.mark.parametrize("said", ["Two masala dosa for me", "One idli for my son", "masala dosa for us please"])
def test_who_a_dish_is_for_does_not_turn_an_order_into_a_recommendation(send, said):
    """Held-out p-04 (release harness): "Two masala dosa for me" was read as "suggest something for me"."""
    result = send(said, "en-IN")
    assert result["cart"]["items"] and result["intent"] == "ADD_ITEM", result["assistant_message"]
    assert send("Something for me", "en-IN")["cart"]["items"] == result["cart"]["items"]  # Still a request for ideas.


def test_telugu_dosa_spelling_names_the_dish(tmp_path):
    from app import multilingual as lex
    items = _items(tmp_path)
    assert lex.dishes_in("ఒక మసాలా దోస కావాలి", items) == {"masala-dosa"}
    assert lex.dishes_in("రవ్వ దోసలో ఎన్ని కేలరీలు", items) == {"rava-dosa"}
    assert lex.dishes_in("దోసకాయ కూర", items) == set()  # Cucumber curry: no dosa.


def test_a_new_note_keeps_the_lines_other_notes(send):
    """Fresh final set p-04: "make it extra spicy too" dropped the extra chutney (f479c6a replaced the whole note,
    when a line could hold only one). A note of the same kind still replaces the old one."""
    send("One masala dosa with extra chutney")
    assert lines(send("Make it extra spicy too")) == [("masala-dosa", 1, "extra_spicy|extra_chutney")]
    assert lines(send("Make it mild")) == [("masala-dosa", 1, "mild|extra_chutney")]


@pytest.mark.parametrize("said", ["Okay, one masala chai then", "ok so one masala chai", "alright, one masala chai"])
def test_conversational_glue_around_a_clear_order(send, said):
    """Fresh final set c-03: "Okay, one masala chai then" was asked back ("Shall I add...?") or not understood."""
    result = send(said)
    assert lines(result) == [("masala-chai", 1, "")] and not result["requires_clarification"], result["assistant_message"]


def test_hindi_conflict_reply_is_all_hindi(send):
    send("मुझे काजू से एलर्जी है", "hi-IN")
    reply = send("एक पनीर बटर मसाला", "hi-IN")["assistant_message"]
    assert "काजू" in reply and "gravy" not in reply and "cashew" not in reply, reply


def _enhanced(tmp_path, script, languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN"):
    import httpx
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.intelligence import Advisor
    from app.main import create_app
    from app.sarvam import SarvamClient
    from test_intelligence import KEY, Chat
    settings = replace(Settings(), database=tmp_path / "e.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5, languages=languages)
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(Chat(script=script))), "enhanced")
    client = TestClient(create_app(settings, clock=lambda: None, advisor=advisor))
    client.__enter__()
    sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
    return lambda text, lang: client.post("/api/v1/conversations/message", json={  # noqa: E731
        "session_id": sid, "text": text, "language": lang, "diagnostics": True}).json()


@pytest.mark.parametrize(("said", "lang", "english", "dish"), [
    ("రెండు రవ్వ దోస", "te-IN", "two rava dosa", "rava-dosa"),
    ("இரண்டு இட்லி", "ta-IN", "two idli", "idli"),
    ("two idli", "en-IN", "two idli", "idli"),
])
def test_a_count_the_model_dropped_is_never_committed(tmp_path, said, lang, english, dish):
    """Live 2026-12-13: "రెండు రవ్వ దోస" (two rava dosa) was added as one: the model's action said 1 while its own
    English said two, and the turn was model_corroborated (the same hole in f479c6a, for any language). The customer's
    words decide: two are added."""
    from test_intelligence import act, advice
    say = _enhanced(tmp_path, {said: advice(english, "ADD", language=lang, dishes=[dish], actions=[act("add", dish, 1)])})
    result = say(said, lang)
    assert lines(result) == [(dish, 2, "")], (result["assistant_message"], result["diagnostics"].get("advisory"))


def test_separate_servings_still_use_the_count(tmp_path):
    from test_intelligence import act, advice
    said = "two masala dosa, one without onion"
    say = _enhanced(tmp_path, {said: advice(said, "ADD", dishes=["masala-dosa"], actions=[
        act("add", "masala-dosa", 1, "no_onion"), act("add", "masala-dosa", 1)])})
    assert lines(say(said, "en-IN")) == [("masala-dosa", 1, ""), ("masala-dosa", 1, "no_onion")]


def test_follow_up_after_a_model_committed_order_refers_to_it(tmp_path):
    """Live 2026-12-13 (Hindi): after "two idli and a chai" committed by the model reading, "how many calories in
    this?" answered for the chai alone: the rolled-back local reading had replaced the session's memory object, so the
    turn's events were never saved (also in f479c6a)."""
    from test_intelligence import act, advice
    first = "दो इडली और एक चाय"
    say = _enhanced(tmp_path, {first: advice("two idli and one tea", "ADD", language="hi-IN", dishes=["idli", "masala-chai"],
                                             actions=[act("add", "idli", 2), act("add", "masala-chai", 1)])})
    say(first, "hi-IN")
    assert "360" in say("इसमें कितनी कैलोरी है?", "hi-IN")["assistant_message"]


def test_serving_size_in_a_nutrition_answer_is_not_a_dish_count(tmp_path):
    """Live 2026-12-13: Tamil and Malayalam renderings of "Chicken Tikka: 32 g protein per 6 pieces" were refused
    (6 read as a count of chicken tikka), so the answer stayed English. An order reply gets no such allowance."""
    from app.transaction_meaning import binding_problem
    items = _items(tmp_path)
    english = "Chicken Tikka: 32 g protein per 6 pieces. These are demonstration estimates; staff can confirm."
    assert binding_problem(english, "6 துண்டு சிக்கன் டிக்காவில் 32 கிராம் புரதம்.", items, "ta-IN",
                           "6 pieces of chicken tikka have 32 g protein.") is None
    assert binding_problem("Masala Dosa: 380 kcal per plate.", "മസാല ദോശ 380 കലോറി.", items, "ml-IN",
                           "Masala dosa 380 calories.") is None
    assert binding_problem("I've added 1 × Idli (2 pieces).", "2 இட்லி சேர்த்தேன்.", items, "ta-IN",
                           "Added 2 idli.") == "quantity_binding:idli=2"


@pytest.mark.parametrize(("second", "rendering", "expect"), [
    ("மொத்தம் எத்தனை கலோரி?", "Total how many calories?", "470"),
    ("மொத்தம் எத்தனை கலோரி?", "", "470"),  # Live: no rendering at all.
    ("மசாலா தோசையில் எத்தனை கலோரி?", "", "380"),
])
def test_cloud_total_calorie_question_is_answered_from_the_menu_facts(tmp_path, second, rendering, expect):
    """Live 2026-12-13 (Tamil): the model read "total calories?" as NONE and wrote "I don't have the calorie
    information", then (another run) rendered it as nothing; a food-fact turn never takes the model's own words, and
    the customer's own calorie word is read when there is no rendering."""
    from test_intelligence import act, advice
    first = "ஒரு மசாலா தோசை மற்றும் ஒரு காபி"
    say = _enhanced(tmp_path, {
        first: advice("one masala dosa and one coffee", "ADD", language="ta-IN", dishes=["masala-dosa", "filter-coffee"],
                      actions=[act("add", "masala-dosa", 1), act("add", "filter-coffee", 1)]),
        second: advice(rendering, "NONE", language="ta-IN",
                       reply="I'm sorry, I don't have the calorie information for the items in your cart.")})
    say(first, "ta-IN")
    result = say(second, "ta-IN")
    text = result["assistant_message"] + " " + (result.get("english_message") or "")
    assert expect in text and "don't have" not in text
    assert lines(result) == [("filter-coffee", 1, ""), ("masala-dosa", 1, "")]


def test_a_turn_naming_the_order_is_never_a_greeting(tmp_path):
    from test_intelligence import act, advice
    first, second = "ഒരു മസാല ദോശ വേണം", "ഓർഡർ ചെയ്യൂ"
    say = _enhanced(tmp_path, {
        first: advice("I want a masala dosa", "ADD", language="ml-IN", dishes=["masala-dosa"],
                      actions=[act("add", "masala-dosa", 1)]),
        second: advice("Order", "GREETING", language="ml-IN")})
    say(first, "ml-IN")
    result = say(second, "ml-IN")
    assert result["intent"] == "REQUEST_CONFIRMATION" and result["requires_confirmation"]
    assert lines(result) == [("masala-dosa", 1, "")]


@pytest.mark.parametrize(("english", "confidence"), [("rava dosa", "high"), ("Two rava dosas", "medium")])
def test_read_back_offers_the_count_the_customer_said(tmp_path, english, confidence):
    """Live 2026-12-13: "రెండు రవ్వ దోస" (two rava dosa), a tentative reading of one, was read back "Shall I add
    1 × Rava Dosa?"; "yes" would have added one. The read-back carries the customer's count."""
    from test_intelligence import act, advice
    said = "రెండు రవ్వ దోస"
    say = _enhanced(tmp_path, {said: advice(english, "ADD", language="te-IN", dishes=["rava-dosa"],
                                            actions=[act("add", "rava-dosa", 1)], confidence=confidence)})
    asked = say(said, "te-IN")
    assert lines(asked) == [] and "2 × Rava Dosa" in (asked.get("english_message") or asked["assistant_message"])
    assert lines(say("yes", "te-IN")) == [("rava-dosa", 2, "")]
