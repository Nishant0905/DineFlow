"""Menu management (docs/MENU_MANAGEMENT.md): a dish added on the Manage screen works for voice ordering, questions,
recommendations, preparation options, the cart, the kitchen and the Inspector at once, with no restart; price and
availability changes apply to the next turn; placed orders keep their prices; archiving never deletes history."""
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import authorize

LASSI = {"name": "Mango Lassi", "category": "beverages", "price_paise": 8000,
         "description": "Chilled yogurt drink with ripe mango.", "diet": "veg",
         "names": {"hi-IN": "मैंगो लस्सी", "kn-IN": "ಮಾವಿನ ಲಸ್ಸಿ"},
         "aliases": ["lassi", "mango lassis", "आम लस्सी", "लस्सी", "ಲಸ್ಸಿ"],
         "ingredients": ["mango", "yogurt", "sugar"], "allergens": ["milk"],
         "customizations": ["less_sugar", "no_sugar"], "tags": ["light"]}


def lines(r):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in r["cart"]["items"])


def create(client, dish=LASSI):
    response = client.post("/api/v1/admin/menu", json=dish)
    assert response.status_code == 201, response.text
    return response.json()


def test_only_name_category_and_price_are_required(client):
    item = create(client, {"name": "Curd Rice", "category": "mains", "price_paise": 9000})
    assert item["id"] == "curd-rice" and item["available"] and item["customizations"] == []
    assert item["names"]["ml-IN"] == "Curd Rice"  # Said with the English name where none was given.
    assert client.post("/api/v1/admin/menu", json={"name": "Curd Rice", "category": "mains",
                                                   "price_paise": 9000}).status_code == 409
    assert client.post("/api/v1/admin/menu", json={"name": "X", "category": "nope",
                                                   "price_paise": 9000}).status_code == 422


def test_a_new_dish_works_by_voice_at_once(client, sid, send):
    create(client)
    assert any(i["id"] == "mango-lassi" for i in client.get("/api/v1/restaurants/1/menu").json()["items"])
    assert "₹80" in send("How much is the mango lassi?")["assistant_message"]
    assert "mango" in send("Tell me about the mango lassi")["assistant_message"].lower()
    assert lines(send("One mango lassi with less sugar")) == [("mango-lassi", 1, "less_sugar")]
    assert lines(send("दो आम लस्सी", lang="hi-IN")) == [("mango-lassi", 1, "less_sugar"), ("mango-lassi", 2, "")]
    review = send("Place my order")
    assert "Mango Lassi" in review["assistant_message"] and "less sugar" in review["assistant_message"]
    order = send("Yes, confirm")["order"]
    ticket = next(o for o in client.get("/api/v1/orders").json() if o["id"] == order["id"])
    assert sorted((i["item_id"], i["quantity"], i["instruction"]) for i in ticket["items"]) == [
        ("mango-lassi", 1, "less_sugar"), ("mango-lassi", 2, "")]


def test_a_new_dish_is_recommended_and_described_in_other_languages(client, sid, send):
    create(client)
    assert "Mango Lassi" in send("What drinks do you have?")["assistant_message"]
    for other in ("filter-coffee", "masala-chai", "lime-soda"):  # Recommendations draw on the live menu.
        client.patch(f"/api/v1/admin/menu/{other}", json={"available": False})
    assert "Mango Lassi" in send("Suggest a drink")["assistant_message"]
    assert "ಲಸ್ಸಿ" in send("ಮಾವಿನ ಲಸ್ಸಿ ಎಷ್ಟು?", lang="kn-IN")["assistant_message"]


def test_price_and_availability_changes_apply_to_the_next_turn_and_not_to_placed_orders(client, sid, send):
    create(client)
    send("One mango lassi")
    send("Place my order")
    placed = send("Yes, confirm")["order"]
    assert client.patch("/api/v1/admin/menu/mango-lassi", json={"price_paise": 9500}).status_code == 200
    assert "₹95" in send("How much is the mango lassi?")["assistant_message"]
    assert client.get(f"/api/v1/orders/{placed['id']}").json()["items"][0]["unit_price_paise"] == 8000
    assert client.patch("/api/v1/admin/menu/mango-lassi", json={"available": False}).status_code == 200
    assert lines(send("One mango lassi")) == []


def test_a_price_change_before_confirmation_is_read_back(client, sid, send):
    create(client)
    send("One mango lassi")
    client.patch("/api/v1/admin/menu/mango-lassi", json={"price_paise": 9000})
    assert "prices changed" in send("Place my order")["assistant_message"].lower()
    assert "₹90" in send("Place my order")["assistant_message"]
    assert send("Yes, confirm")["order"]["total_paise"] == 9000


def test_edit_category_diet_options_and_aliases(client, send):
    create(client)
    changed = client.patch("/api/v1/admin/menu/mango-lassi", json={
        "category": "desserts", "diet": "veg", "customizations": ["less_sugar"], "aliases": ["aamras lassi"]})
    assert changed.status_code == 200, changed.text
    assert changed.json()["category"] == "desserts" and changed.json()["customizations"] == ["less_sugar"]
    assert lines(send("One aamras lassi")) == [("mango-lassi", 1, "")]
    assert client.patch("/api/v1/admin/menu/mango-lassi", json={"category": "nope"}).status_code == 422


def test_archive_hides_without_deleting_history(client, sid, send):
    create(client)
    send("One mango lassi")
    send("Place my order")
    order = send("Yes, confirm")["order"]
    assert client.delete("/api/v1/admin/menu/mango-lassi").status_code == 409
    archived = client.post("/api/v1/admin/menu/mango-lassi/archive").json()
    assert archived["archived"] and not archived["available"]
    assert all(i["id"] != "mango-lassi" for i in client.get("/api/v1/restaurants/1/menu").json()["items"])
    assert any(i["id"] == "mango-lassi" for i in client.get("/api/v1/admin/menu").json()["items"])
    assert client.patch("/api/v1/admin/menu/mango-lassi", json={"available": True}).status_code == 409
    assert lines(send("One mango lassi")) == []
    assert client.get(f"/api/v1/orders/{order['id']}").json()["items"][0]["names"]["en-IN"] == "Mango Lassi"
    restored = client.post("/api/v1/admin/menu/mango-lassi/restore").json()
    assert restored["available"] and not restored["archived"]
    assert lines(send("One mango lassi")) == [("mango-lassi", 1, "")]


def test_an_archived_dish_in_a_cart_is_never_sent(client, sid, send):
    create(client)
    send("One mango lassi")
    client.post("/api/v1/admin/menu/mango-lassi/archive")
    assert lines(send("What's in my order?")) == [("mango-lassi", 1, "")]
    assert not send("Place my order").get("order") and not send("Yes, confirm").get("order")


def test_a_dish_never_ordered_can_be_deleted(client, send):
    create(client)
    assert client.delete("/api/v1/admin/menu/mango-lassi").status_code == 204
    assert all(i["id"] != "mango-lassi" for i in client.get("/api/v1/admin/menu").json()["items"])
    assert lines(send("One mango lassi")) == []


def test_only_administrators_change_the_menu(settings):
    with TestClient(create_app(settings)) as kitchen, TestClient(create_app(settings)) as anonymous, \
            TestClient(create_app(settings)) as admin:
        authorize(kitchen, settings, "kitchen")
        authorize(admin, settings, "admin")
        for client, code in ((kitchen, 403), (anonymous, 401)):
            assert client.post("/api/v1/admin/menu", json=LASSI).status_code == code
            assert client.post("/api/v1/admin/menu/idli/archive").status_code == code
            assert client.post("/api/v1/admin/menu/idli/restore").status_code == code
            assert client.delete("/api/v1/admin/menu/idli").status_code == code
            assert client.patch("/api/v1/admin/menu/idli", json={"category": "mains"}).status_code == code
        assert kitchen.patch("/api/v1/admin/menu/idli", json={"available": False}).status_code == 200
        assert admin.post("/api/v1/admin/menu", json=LASSI).status_code == 201


def test_the_migration_keeps_existing_rows(settings, tmp_path):
    with TestClient(create_app(settings)):
        pass
    with TestClient(create_app(settings)) as again:  # Idempotent: a second start changes nothing.
        items = again.get("/api/v1/restaurants/1/menu").json()["items"]
    assert len(items) == 18 and {i["diet"] for i in items} == {"veg", "non_veg"}
    assert "salted" in next(i for i in items if i["id"] == "lime-soda")["customizations"]
