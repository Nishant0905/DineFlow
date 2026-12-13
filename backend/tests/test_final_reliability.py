"""Final reliability pass (docs/TRANSACTION_RELIABILITY.md): whole-turn "leave it as it is" requests, and replacements
resolved against the cart, the previous turn and placed orders."""
import pytest

from app.transaction_meaning import status_quo


def counts(result):
    out = {}
    for line in result["cart"]["items"]:
        out[line["item_id"]] = out.get(line["item_id"], 0) + line["quantity"]
    return out


def seed(client, sid, **dishes):
    for item, quantity in dishes.items():
        client.post(f"/api/v1/sessions/{sid}/cart/items", json={"item_id": item.replace("_", "-"), "quantity": quantity})


@pytest.mark.parametrize(("said", "lang"), [
    ("Leave it as it is", "en-IN"), ("Never mind, don't change anything", "en-IN"), ("Keep it", "en-IN"),
    ("Actually never mind, leave the coffee as it is", "en-IN"), ("The coffee is fine as it is", "en-IN"),
    ("रहने दो", "hi-IN"), ("कॉफ़ी जैसा है वैसा ही रहने दो", "hi-IN"), ("कुछ मत बदलो", "hi-IN"),
    ("ಹಾಗೇ ಇರಲಿ", "kn-IN"), ("ಏನೂ ಬದಲಾಯಿಸಬೇಡಿ", "kn-IN"), ("ಕಾಫಿ ಹಾಗೇ ಇರಲಿ", "kn-IN"),
])
def test_leave_it_as_it_is_changes_nothing_and_says_so(client, sid, send, said, lang):
    seed(client, sid, filter_coffee=2, idli=1)
    result = send(said, lang)
    assert counts(result) == {"filter-coffee": 2, "idli": 1}
    assert "?" not in result["assistant_message"]  # Never "add or remove?" for a request to keep things.


def test_a_named_dish_is_confirmed_as_kept(client, sid, send):
    seed(client, sid, lime_soda=2)
    result = send("लाइम सोडा रहने दो", "hi-IN")
    assert counts(result) == {"lime-soda": 2} and "नींबू सोडा" in result["assistant_message"]


@pytest.mark.parametrize("said", ["ഇഡ്ഡലി അങ്ങനെ തന്നെ ഇരിക്കട്ടെ", "வடை அப்படியே இருக்கட்டும்", "ఏమీ మార్చకండి",
                                  "పనీర్ టిక్కా అలాగే ఉంచండి", "ಹಾಗೇ ಇರಲಿ", "रहने दो, कुछ मत बदलो"])
def test_status_quo_reads_six_languages(said):
    from app.database import connection, initialize, menu
    import tempfile
    from pathlib import Path
    path = Path(tempfile.mkdtemp()) / "t.db"
    initialize(path)
    with connection(path) as db:
        items = {i["id"]: i for i in menu(db)}
    lines = [{"item_id": k, "quantity": 1} for k in ("idli", "medu-vada", "paneer-tikka", "filter-coffee")]
    assert status_quo(said, items, lines) is not None


@pytest.mark.parametrize("said", ["Leave the coffee", "Keep it spicy", "Keep two coffees", "Keep the coffee, add an idli",
                                  "Leave the onions out", "Just the coffee alone", "అలాగే", "ठीक है"])
def test_anything_else_is_not_a_status_quo_request(said):
    from app.database import connection, initialize, menu
    import tempfile
    from pathlib import Path
    path = Path(tempfile.mkdtemp()) / "t.db"
    initialize(path)
    with connection(path) as db:
        items = {i["id"]: i for i in menu(db)}
    assert status_quo(said, items, [{"item_id": "filter-coffee", "quantity": 1}]) is None


def test_keeping_a_dish_that_is_not_ordered_is_not_answered_as_kept(client, sid, send):
    seed(client, sid, idli=1)
    result = send("Keep the coffee")
    assert counts(result) == {"idli": 1} and "keep Filter Coffee" not in result["assistant_message"]


def test_after_a_change_keep_it_is_left_to_the_correction_logic(client, sid, send):
    seed(client, sid, butter_naan=1, dal_tadka=1)
    send("Remove the butter naan")
    result = send("Wait, keep it")
    # Never "your order stays as it was" right after the naan was removed: restored, or asked.
    assert "stays as it was" not in result["assistant_message"]


def test_leave_it_declines_an_open_offer(client, sid, send):
    seed(client, sid, filter_coffee=1)
    send("No coffee")  # "Shall I take the coffee off?"
    assert counts(send("Leave it as it is")) == {"filter-coffee": 1}
    assert counts(send("Yes")) == {"filter-coffee": 1}  # The dropped offer is not accepted later.


def test_i_said_x_not_y_swaps_what_the_previous_turn_added(send):
    send("Add a rava dosa")
    result = send("I said plain dosa, not rava dosa")
    assert counts(result) == {"plain-dosa": 1}


@pytest.mark.parametrize("said", ["I said plain dosa, not rava dosa", "I asked for plain dosa not rava dosa",
                                  "Plain dosa, not rava dosa"])
def test_x_not_y_about_an_earlier_order_asks_before_swapping(client, sid, send, said):
    seed(client, sid, rava_dosa=2)
    result = send(said)
    assert counts(result) == {"rava-dosa": 2} and "?" in result["assistant_message"]
    assert counts(send("Yes")) == {"plain-dosa": 2}  # The servings of the old dish, not one.


def test_x_not_y_when_y_was_already_placed_never_touches_the_order(client, send):
    send("Add one rava dosa")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    result = send("I said plain dosa, not rava dosa")
    assert counts(result) == {} and "kitchen" in result["assistant_message"]
    kept = client.get(f"/api/v1/orders/{order['id']}").json()
    assert kept["status"] == "NEW" and [(i["item_id"], i["quantity"]) for i in kept["items"]] == [("rava-dosa", 1)]
    assert counts(send("Yes")) == {"plain-dosa": 1}  # Only after the customer agrees, and only to the new cart.


def test_x_not_y_when_x_is_already_there_adds_nothing(client, sid, send):
    seed(client, sid, plain_dosa=1)
    result = send("I said plain dosa, not rava dosa")
    assert counts(result) == {"plain-dosa": 1} and "nothing has changed" in result["assistant_message"]


def test_x_not_y_with_nothing_ordered_orders_x(send):
    assert counts(send("Plain dosa, not rava dosa")) == {"plain-dosa": 1}


def test_i_meant_x_corrects_the_previous_addition(send):
    send("Add a gobi manchurian")
    assert counts(send("I meant chicken tikka")) == {"chicken-tikka": 1}


def test_instead_of_swaps_in_the_cart(client, sid, send):
    seed(client, sid, chicken_biryani=1)
    assert counts(send("Veg biryani instead of the chicken biryani")) == {"veg-biryani": 1}


def test_replace_with_keeps_the_number_of_servings(client, sid, send):
    seed(client, sid, filter_coffee=2, idli=1)
    result = send("Replace the coffees with masala chai")
    assert counts(result) == {"masala-chai": 2, "idli": 1}  # Both coffees become chai, never just one.
