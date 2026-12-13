"""Intelligent group ordering (docs/GROUP_ORDERING.md)."""
import pytest

from app import dietary as D
from app import group as G
from app.database import connection, menu


def lines(result):
    return sorted((i["item_id"], i["quantity"], i["instruction"]) for i in result["cart"]["items"])


@pytest.fixture
def items(settings, client):
    with connection(settings.database) as db:
        return {i["id"]: i for i in menu(db)}


def planned(items, text, period="lunch", **extra):
    req = G.merge(G.new_request(), G.read(text, items)["changes"])
    req.update(extra)
    return req, *G.plan(req, items, period)


def total(plan_):
    return sum(l["qty"] * l["price"] for l in plan_["lines"])


def mains(plan_):
    return sum(l["qty"] for l in plan_["lines"] if l["role"] == "main")


# ------------------------------------------------------------------------------------------------- reading
@pytest.mark.parametrize("text,expected", [
    ("We are four people. Suggest a meal under ₹1,000.", {"size": 4, "budget_paise": 100000}),
    ("We are five friends, three vegetarian and two non-vegetarian.", {"size": 5, "veg": 3, "nonveg": 2}),
    ("Suggest lunch for two adults and two children.", {"size": 4, "children": 2}),
    ("We are six people and want to share starters.", {"size": 6, "starters": True}),
    ("Give us a complete vegetarian meal for four.", {"size": 4, "all_veg": True}),
    ("We have ₹1,500 for five people, including drinks.", {"size": 5, "budget_paise": 150000, "drinks": True}),
    ("Plan a meal for 8 people, ₹300 per person", {"size": 8, "budget_paise": 30000, "budget_kind": "per_person"}),
    ("हम चार लोग हैं, दो शाकाहारी और दो मांसाहारी, बजट 1000 रुपये", {"size": 4, "veg": 2, "nonveg": 2,
                                                                  "budget_paise": 100000}),
    ("ನಾವು ನಾಲ್ಕು ಜನ, ಬಜೆಟ್ 1000 ರೂಪಾಯಿ ಒಳಗೆ ಊಟ ಸಲಹೆ ಕೊಡಿ", {"size": 4, "budget_paise": 100000}),
    ("hum chaar log hain, 1000 ke andar khana batao", {"size": 4, "budget_paise": 100000}),
    ("We are four, suggest something under 600 calories each", {"size": 4, "kcal_person": 600}),
])
def test_group_requests_are_structured(items, text, expected):
    r = G.read(text, items)
    assert r["relevant"], text
    for key, value in expected.items():
        assert r["changes"].get(key) == value, (key, r["changes"])


def test_individual_restrictions_are_not_applied_to_everyone(items):
    r = G.read("We are four people. One is allergic to peanuts.", items)
    assert r["changes"]["individual"] == [{"kind": "allergy", "subject": "peanuts", "count": 1}]
    assert "group_wide" not in r["changes"]
    r = G.read("We are four and all of us are allergic to peanuts, suggest a meal", items)
    assert r["changes"]["group_wide"] == [{"kind": "allergy", "subject": "peanuts"}]


@pytest.mark.parametrize("text", ["Give me one masala dosa", "Two idlis please", "What do you recommend?",
                                  "Can we get something for two people under 400?",
                                  "We are four, give us four chicken biryanis", "How many calories in idli?",
                                  "I'm allergic to peanuts", "Is the biryani spicy?", "Make it two"])
def test_ordinary_turns_are_not_group_requests(items, text):
    assert not G.read(text, items)["relevant"]


# ------------------------------------------------------------------------------------------------- planner
@pytest.mark.parametrize("size", [2, 4, 6, 12, 25])
def test_every_diner_gets_a_main_and_lines_are_within_cart_limits(items, size):
    req, plans, diag = planned(items, f"We are {size} people, suggest a meal")
    assert plans, diag
    assert mains(plans[0]) == size
    assert all(1 <= l["qty"] <= G.MAX_LINE for l in plans[0]["lines"])
    assert plans[0]["total"] == total(plans[0])


def test_curries_come_with_bread_as_a_stated_estimate(items):
    req, plans, diag = planned(items, "We are four people, suggest a meal", period=None)
    for p in plans:
        bowls = sum(l["qty"] for l in p["lines"] if l["item"] in ("paneer-butter-masala", "dal-tadka"))
        naan = sum(l["qty"] for l in p["lines"] if l["item"] == "butter-naan")
        assert naan == bowls * G.SIDE_PER_BOWL
    assert any("estimates" in rule for rule in diag["rules"])


def test_vegetarian_groups_get_only_vegetarian_dishes(items):
    req, plans, _ = planned(items, "Give us a complete vegetarian meal for four with starters and drinks")
    assert plans
    for p in plans:
        assert all(items[l["item"]]["vegetarian"] for l in p["lines"])


def test_mixed_groups_keep_vegetarians_served(items):
    req, plans, _ = planned(items, "We are four people, two vegetarian and two non-vegetarian")
    p = plans[0]
    veg = sum(l["qty"] for l in p["lines"] if l["role"] == "main" and items[l["item"]]["vegetarian"])
    nonveg = sum(l["qty"] for l in p["lines"] if l["role"] == "main" and not items[l["item"]]["vegetarian"])
    assert veg >= 2 and nonveg == 2


def test_hard_budget_is_never_exceeded(items):
    for budget in (500, 700, 900, 1000, 1500):
        req, plans, diag = planned(items, f"Meal for four people, budget ₹{budget}, include drinks")
        for p in plans:
            assert p["total"] <= budget * 100, (budget, p["total"])
        if not plans:
            assert diag["infeasible"] == "over_budget" and diag["cheapest_paise"] > budget * 100


def test_per_person_budget_is_multiplied_by_diners(items):
    req, plans, _ = planned(items, "Suggest a meal for 5 people, ₹200 per person")
    assert G.budget_total(req) == 100000
    assert all(p["total"] <= 100000 for p in plans)


def test_budget_counts_what_is_already_in_the_cart(items):
    req = G.merge(G.new_request(), G.read("Lunch for two people, budget ₹500", items)["changes"])
    plans, diag = G.plan(req, items, "lunch", cart_total=30000)
    assert all(p["total"] <= 20000 for p in plans)


def test_shared_dishes_without_recorded_allergen_facts_make_the_request_infeasible(items):
    # No starter has milk-free information recorded: nothing is offered as suitable, and the reason is stated.
    req, plans, diag = planned(items, "We are four people, one is allergic to milk, share starters and drinks")
    assert plans == [] and "starter" in diag["infeasible"]


@pytest.mark.parametrize("text", ["We are four people, one is allergic to milk, include drinks",
                                  "We are four people, one is allergic to peanuts, share starters and drinks",
                                  "We are six, two are allergic to cashews, suggest a meal with dessert"])
def test_allergy_diner_and_shared_dishes_never_contain_the_allergen(items, text):
    req, plans, diag = planned(items, text)
    subject = req["individual"][0]["subject"]
    assert plans, diag
    for p in plans:
        for l in p["lines"]:
            if l["for"] in ("restricted", "everyone"):
                state, _ = D.contains(items[l["item"]], subject)
                assert state == "no", (l["item"], state)
                assert f"allergy:{subject}" in l["instruction"]


def test_lactose_intolerant_diner_is_not_assumed_vegetarian_or_given_another_slot(items):
    req, plans, diag = planned(items, "We are four people. Two are vegetarian, one is lactose intolerant, budget ₹1,200")
    p = plans[0]
    restricted = [l for l in p["lines"] if l["for"] == "restricted"]
    assert sum(l["qty"] for l in restricted) == 1
    assert sum(l["qty"] for l in p["lines"] if l["role"] == "main") == 4
    veg_mains = sum(l["qty"] for l in p["lines"] if l["role"] == "main" and items[l["item"]]["vegetarian"])
    assert veg_mains >= 2 + 0  # Both vegetarians are served whichever diner is the lactose-intolerant one.
    for l in restricted:
        assert D.assess(items[l["item"]], [D.restriction("intolerance", "lactose")])["status"] in ("ok", "note")


def test_unavailable_dishes_are_excluded_with_a_reason(items):
    items["chicken-biryani"]["available"] = False
    req, plans, diag = planned(items, "We are four people, two non-vegetarian")
    assert all(l["item"] != "chicken-biryani" for p in plans for l in p["lines"])
    assert {"item": "chicken-biryani", "name": "Chicken Biryani", "why": "not available now"} in diag["excluded"]


def test_unknown_nutrition_never_satisfies_a_calorie_limit(items):
    req, plans, diag = planned(items, "We are four, suggest something under 600 calories each")
    for p in plans:
        for l in p["lines"]:
            if l["role"] == "main":
                kcal = items[l["item"]]["nutrition"].get("kcal")
                assert kcal is not None and kcal <= 600
    assert any(e["why"] == "calories not recorded" for e in diag["excluded"])


def test_protein_goal_uses_recorded_protein(items):
    req, plans, _ = planned(items, "We are three. Two people want something high in protein and one is lactose intolerant")
    assert plans
    protein_mains = [l for l in plans[0]["lines"] if l["role"] == "main" and l["for"] != "restricted"]
    assert sum(l["qty"] for l in protein_mains if items[l["item"]]["nutrition"].get("protein_g", 0)
               >= D.HIGH_PROTEIN_MIN) >= 2


def test_search_is_bounded(items):
    req, plans, diag = planned(items, "We are 30 people, three vegetarian, two non-vegetarian, one allergic to "
                                      "peanuts, starters, drinks and dessert")
    assert diag["evaluated"] <= G.SEARCH_LIMIT


def test_nutrition_totals_report_missing_data(items):
    plan_ = {"lines": [{"item": "rava-dosa", "qty": 1}, {"item": "idli", "qty": 2}]}
    n = G.nutrition(plan_, items)
    assert n["missing"] == ["rava-dosa"] and n["kcal"] == 280 and n["demo"]


# ------------------------------------------------------------------------------------------------- conversation
def test_recommendation_never_changes_the_cart_and_acceptance_adds_it_atomically(send, client, sid):
    first = send("We are four people, two vegetarian and two non-vegetarian. Our budget is ₹1,000.")
    assert first["group_plan"] == "proposal" and first["cart"]["items"] == []
    assert "₹1,000 budget" in first["assistant_message"] and "Shall I add" in first["assistant_message"]
    second = send("Add that")
    assert second["group_plan"] == "executed"
    assert second["cart"]["total_paise"] <= 100000
    assert sum(l["quantity"] for l in second["cart"]["items"] if l["item_id"] != "butter-naan") == 4
    again = send("add that")  # Duplicate acceptance is answered, never added twice.
    assert again["group_plan"] == "already_added" and lines(again) == lines(second)
    assert second["cart"]["requires_confirmation"] is False  # Normal review and confirmation are still required.


def test_ordinary_ordering_is_unchanged(send):
    result = send("Give me one masala dosa")
    assert result["assistant_message"] == "I've added 1 × Masala Dosa. Your total is now ₹120."
    assert "group_plan" not in result


def test_group_recommendation_is_not_carried_into_an_ordinary_order(send):
    send("We are four people, suggest a meal under ₹1,000")
    ordinary = send("Give me one masala dosa")
    assert "group_plan" not in ordinary and lines(ordinary) == [("masala-dosa", 1, "")]
    later = send("yes")
    assert later.get("group_plan") is None
    assert all(l[0] != "veg-biryani" for l in lines(later))


def test_follow_ups_keep_budget_and_restrictions(send):
    send("We are four people. One is allergic to milk. Budget ₹1,200, include drinks")
    cheaper = send("make it cheaper")
    assert cheaper["group_plan"] in ("proposal", "cheapest")
    five = send("Make it enough for five instead")
    assert five["group_plan"] in ("proposal", "over_budget", "infeasible")
    assert "₹1,200" in five["assistant_message"]
    if five["group_plan"] == "proposal":
        assert "allergy" in five["assistant_message"]


def test_budget_conflict_is_explained_and_earlier_suggestion_kept(send):
    first = send("Suggest a meal for four people, budget ₹700")
    assert first["group_plan"] == "proposal"
    conflict = send("Make it four drinks and dessert")
    assert conflict["group_plan"] == "over_budget"
    assert "over your ₹700 budget" in conflict["assistant_message"]
    assert "earlier suggestion" in conflict["assistant_message"]
    added = send("Okay, add the original combination")
    assert added["group_plan"] == "executed" and added["cart"]["total_paise"] <= 70000


def test_raising_the_budget_and_vegetarian_switch_recalculate(send):
    send("We are five friends, suggest a meal, budget 1000")
    higher = send("We can increase our budget to ₹1,200")
    assert "₹1,200" in higher["assistant_message"]
    veg = send("Actually, make the entire meal vegetarian")
    assert veg["group_plan"] == "proposal"
    assert "Chicken" not in veg["assistant_message"]


def test_replace_a_dish(send):
    first = send("We are four people, two non-vegetarian, suggest a meal")
    assert "Chicken Biryani" in first["assistant_message"]
    replaced = send("Replace the chicken biryani with something else")
    assert "Chicken Biryani" not in replaced["assistant_message"]


def test_decline_keeps_the_conversation_open(send):
    send("We are four people, suggest a meal")
    assert send("no")["group_plan"] == "declined"
    assert send("add the first option")["group_plan"] == "executed"


def test_menu_change_before_acceptance_is_revalidated(send, client):
    first = send("We are four people, two non-vegetarian, suggest a meal")
    assert "Chicken Biryani" in first["assistant_message"]
    assert client.patch("/api/v1/admin/menu/chicken-biryani", json={"available": False}).status_code == 200
    result = send("We'll take it")
    assert result["cart"]["items"] == []
    assert "no longer available" in result["assistant_message"] and result["group_plan"] == "replanned"
    assert "Chicken Biryani" not in result["assistant_message"].split("Instead:")[1]


def test_price_change_before_acceptance_adds_nothing(send, client):
    first = send("We are two people, suggest a meal")
    dish = next(i for i in ("veg-biryani", "chicken-biryani", "paneer-butter-masala") if i.replace("-", " ").title()
                in first["assistant_message"])
    assert client.patch(f"/api/v1/admin/menu/{dish}", json={"price_paise": 99900}).status_code == 200
    result = send("Add that")
    assert result["cart"]["items"] == [] and "price" in result["assistant_message"]


def test_allergy_lines_carry_the_kitchen_flag(send):
    send("We are three people, one is allergic to milk, suggest a meal")
    added = send("yes")
    flagged = [l for l in lines(added) if "allergy:milk" in l[2]]
    assert flagged
    assert "safe" not in added["assistant_message"].lower()


def test_session_restrictions_are_kept_in_the_group_plan(send, items):
    send("I'm allergic to milk")
    proposal = send("We are three people, suggest a meal")
    assert proposal["group_plan"] in ("proposal", "infeasible")
    if proposal["group_plan"] == "proposal":
        assert "milk allergy" in proposal["assistant_message"]


def test_nutrition_only_when_asked(send):
    first = send("We are four people, suggest a meal")
    assert "kcal" not in first["assistant_message"]
    n = send("how many calories is that?")
    assert n["group_plan"] == "nutrition" and "kcal" in n["assistant_message"] and "demonstration" in n["assistant_message"]


def test_hindi_and_kannada_group_conversations(client):
    for lang, request, yes in (("hi-IN", "हम चार लोग हैं, दो शाकाहारी और दो मांसाहारी, बजट 1000 रुपये", "हाँ"),
                               ("kn-IN", "ನಾವು ನಾಲ್ಕು ಜನ, ಬಜೆಟ್ 1000 ರೂಪಾಯಿ ಒಳಗೆ ಊಟ ಸಲಹೆ ಕೊಡಿ", "ಹೌದು")):
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        msg = lambda t: client.post("/api/v1/conversations/message",
                                    json={"session_id": sid, "text": t, "language": lang}).json()
        first = msg(request)
        assert first["group_plan"] == "proposal" and first["language"] == lang and first["cart"]["items"] == []
        added = msg(yes)
        assert added["group_plan"] == "executed" and 0 < added["cart"]["total_paise"] <= 100000


def test_code_mixed_hinglish(send):
    first = send("hum chaar log hain, 1000 ke andar khana batao")
    assert first["group_plan"] == "proposal" and "₹1,000" in first["assistant_message"]


def test_duplicate_request_id_is_refused(client, sid):
    send = lambda t, rid=None: client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": t, "language": "en-IN", **({"request_id": rid} if rid else {})})
    send("We are two people, suggest a meal")
    rid = "5b0f8a5e-6a39-4a5c-9e0c-2f6d8d6c3d11"
    assert send("add that", rid).status_code == 200
    assert send("add that", rid).status_code == 409


def test_inspector_diagnostics_show_structured_decisions(client, sid):
    r = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "We are four people, one is allergic to milk, budget ₹1,200", "language": "en-IN",
        "diagnostics": True}).json()
    g = r["diagnostics"]["group"]
    assert g["activated"] and g["kind"] == "proposal"
    assert g["request"]["size"] == 4 and g["budget_paise"] == 120000
    assert g["evidence"]["excluded"] and g["evidence"]["candidates"] and g["plans"][0]["total_paise"] <= 120000
    assert any("allergy:milk" in c for line in g["plans"][0]["lines"] for c in line["checks"])


@pytest.mark.parametrize("text", ["haan add kar do", "add kar do", "theek hai, jod do", "chalega"])
def test_hinglish_acceptance(items, text):
    assert G.read(text, items, active=True)["accept"]


def test_suggest_food_is_a_meal_request(items):
    assert G.read("We are five people, budget is 1200 rupees, suggest food", items)["relevant"]


@pytest.mark.parametrize("text,ok", [("ശരി, ചേർക്കൂ", True), ("சரி, சேர்த்துவிடுங்கள்", True), ("అది జోడించండి", True),
                                     ("हो, जोडा", True), ("വേണ്ട", False), ("ഒരു മസാല ദോശ കൂടി ചേർക്കൂ ഇപ്പോൾ തന്നെ", False)])
def test_cloud_language_acceptance_words(text, ok):
    assert G.native_accept(text) is ok


@pytest.mark.parametrize("text", ["ఇంకా చౌకగా చేయండి", "இன்னும் மலிவாக", "സ്വല്പം കുറഞ്ഞ വിലയിൽ"])
def test_cloud_language_cheaper_words(text):
    assert G.native_cheaper(text)
