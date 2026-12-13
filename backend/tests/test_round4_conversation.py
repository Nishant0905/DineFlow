"""Round 4: spoken quantities, dish substitutions, negations and contextual recommendations (docs/ROUND4.md)."""
import pytest

from test_meaning import needs_model, semantic  # noqa: F401  (fixture)
from test_recommendations import at, restaurant  # noqa: F401  (fixture)


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


# --------------------------------------------------------------------------- spoken quantities

def test_quantities_are_spoken_as_words_never_as_times(send):
    added = send("two masala dosa and one filter coffee")
    assert "2 × Masala Dosa" in added["assistant_message"]  # The screen keeps the compact order line.
    assert added["speech_text"].startswith("I've added two Masala Dosas and one Filter Coffee.")
    send("one idli")
    send("make the masala dosa less spicy")
    send("add two coffees without sugar")
    review = send("confirm my order")
    speech = review["speech_text"]
    assert "×" not in speech and "times" not in speech
    assert "one plate of idli" in speech and "two Masala Dosas made less spicy" in speech
    assert "two Filter Coffees with no sugar" in speech and "rupees" in speech


@pytest.mark.parametrize("language, script", [
    ("hi-IN", ["दो मसाला डोसा मसाला डोसा", "दो"]),
    ("kn-IN", ["ಎರಡು ಮಸಾಲೆ ದೋಸೆ", "ಎರಡು"]),
])
def test_regional_quantities_use_number_words(send, language, script):
    request = {"hi-IN": "दो मसाला डोसा जोड़ दो", "kn-IN": "ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಸೇರಿಸಿ"}[language]
    result = send(request, language)
    assert ("masala-dosa", 2, "") in lines(result)
    assert "×" in result["assistant_message"] and "×" not in result["speech_text"]
    assert script[1] in result["speech_text"]


def test_no_reply_path_leaves_a_multiplication_sign_in_speech(send):
    turns = ["add two masala dosas and a coffee", "one more coffee", "make one dosa less spicy", "what's my order",
             "remove one coffee", "change the coffee to three", "add a plain dosa", "I meant rava dosa",
             "what's my total", "confirm my order", "no", "replace the rava dosa with idli"]
    for text in turns:
        result = send(text)
        assert "×" not in result["speech_text"], (text, result["speech_text"])


# --------------------------------------------------------------------------- substitutions

def test_i_meant_plain_dosa_replaces_the_masala_dosa_and_keeps_the_quantity(send):
    send("two masala dosa and one filter coffee")
    result = send("I meant plain dosa")
    assert lines(result) == [("filter-coffee", 1, ""), ("plain-dosa", 2, "")]
    assert result["speech_text"].startswith("Sure, I've changed the Masala Dosa to two Plain Dosas.")


@pytest.mark.parametrize("correction", ["actually, I meant plain dosa, not masala", "not masala, plain dosa",
                                        "make that plain", "No, a plain dosa", "sorry, plain dosa"])
def test_substitution_phrasings_swap_atomically(send, correction):
    send("add a masala dosa")
    assert lines(send(correction)) == [("plain-dosa", 1, "")]


def test_substitution_keeps_a_supported_preparation(send):
    send("one masala dosa less spicy")
    assert lines(send("I meant plain dosa")) == [("plain-dosa", 1, "mild")]  # Plain dosa can be made mild too.


def test_ambiguous_substitution_asks_which_dish_and_changes_nothing(send):
    send("one coffee")
    before = send("one masala dosa and one rava dosa")
    asked = send("I meant plain dosa")
    assert lines(asked) == lines(before) and asked["conversation_state"] == "CLARIFICATION_REQUIRED"
    assert "Masala Dosa or Rava Dosa" in asked["assistant_message"]
    assert lines(send("the masala dosa")) == [("filter-coffee", 1, ""), ("plain-dosa", 1, ""), ("rava-dosa", 1, "")]


def test_the_most_recent_dish_of_that_kind_is_the_one_corrected(send):
    send("one masala dosa")
    send("one coffee")
    send("one rava dosa")
    assert lines(send("I meant plain dosa")) == [("filter-coffee", 1, ""), ("masala-dosa", 1, ""), ("plain-dosa", 1, "")]


def test_instead_and_replace_phrasings(send):
    send("one masala dosa")
    assert lines(send("actually give me idli instead")) == [("idli", 1, "")]
    send("one masala chai")
    assert lines(send("replace the chai with filter coffee")) == [("filter-coffee", 1, ""), ("idli", 1, "")]


def test_the_other_one_after_a_choice(restaurant):
    _, say, _ = restaurant(at("10:00"))
    offered = say("something light please")
    first, second = [i["id"] for i in offered["recommended_items"]]
    assert lines(say("the first one")) == [(first, 1, "")]
    assert lines(say("I meant the other one")) == [(second, 1, "")]


def test_an_additional_dish_is_never_read_as_a_swap(send):
    send("two masala dosa")
    assert lines(send("actually, I'll also have a plain dosa")) == [("masala-dosa", 2, ""), ("plain-dosa", 1, "")]


@pytest.mark.parametrize("text", ["no need of coffee for me", "I don't want coffee", "not coffee",
                                  "no coffee please", "I meant no coffee"])
def test_a_refusal_is_never_a_swap(send, text):
    before = send("one masala chai")
    assert lines(send(text)) == lines(before)


def test_same_thing_but_milder_asks_change_or_add(send):
    send("two masala dosa extra spicy")
    asked = send("Can I have the same thing but without the spicy stuff?")
    assert lines(asked) == [("masala-dosa", 2, "extra_spicy")]
    assert "less spicy" in asked["assistant_message"] and "or add two more" in asked["assistant_message"]
    assert lines(send("just change those")) == [("masala-dosa", 2, "mild")]


def test_same_thing_but_milder_can_add_more(send):
    send("two masala dosa extra spicy")
    send("same thing but not spicy")
    assert lines(send("add two more")) == [("masala-dosa", 2, "extra_spicy"), ("masala-dosa", 2, "mild")]


def test_a_dish_with_a_preparation_on_an_empty_cart_is_an_order(send):
    assert lines(send("one coffee without sugar")) == [("filter-coffee", 1, "no_sugar")]
    assert lines(send("masala dosa, not spicy please")) == [("filter-coffee", 1, "no_sugar"), ("masala-dosa", 1, "mild")]


# --------------------------------------------------------------------------- negations

def test_dont_bring_a_dish_in_the_cart_asks_before_removing(send):
    send("one idli and one coffee")
    asked = send("Don't bring coffee")
    assert lines(asked) == [("filter-coffee", 1, ""), ("idli", 1, "")] and "take it off" in asked["assistant_message"]
    assert lines(send("yes")) == [("idli", 1, "")]


def test_dont_bring_a_dish_never_touches_other_lines(send):
    before = send("one idli and one masala chai")
    assert lines(send("Don't bring coffee")) == lines(before)


# --------------------------------------------------------------------------- understanding what customers mean

@needs_model
@pytest.mark.parametrize("text", ["Anything to eat here?", "What's cooking today?", "What all food you have now?"])
def test_menu_discovery_is_short(semantic, text):  # noqa: F811
    result = semantic()(text)
    assert result["intent"] == "SHOW_MENU" and lines(result) == []
    assert result["assistant_message"].startswith("We've got idli, medu vada, dosa and kesari bath this morning")


def test_not_hungry_or_nothing_heavy_never_suggests_a_filling_dish(restaurant):
    _, say, _ = restaurant(at("10:00"))
    for text in ("I'm not really that hungry, but I want something nice", "Nothing too heavy, please"):
        result = say(text)
        assert result["recommended_items"] and all("filling" not in i["tags"] for i in result["recommended_items"])
        assert lines(result) == []


def test_split_spice_preferences_get_one_dish_each(restaurant):
    _, say, _ = restaurant(at("10:00"))
    result = say("My friend wants something spicy and I don't")
    spicy, mild = result["recommended_items"]
    assert "spicy" in spicy["tags"] and "spicy" not in mild["tags"]
    assert result["assistant_message"].startswith("For your friend") and lines(result) == []
    assert lines(say("yes")) == sorted([(spicy["id"], 1, ""), (mild["id"], 1, "")])


def test_table_budget_is_for_the_whole_party(restaurant):
    _, say, _ = restaurant(at("10:00"))
    result = say("Can we get something for two people under 400?")
    assert lines(result) == []
    total = sum(i["price_paise"] for i in result["recommended_items"]) * 2
    assert total < 40000 and "altogether" in result["assistant_message"]
    accepted = say("yes")
    assert accepted["cart"]["total_paise"] == total and all(q == 2 for _, q, _ in lines(accepted))


def test_pairing_question_is_short_and_unpriced(restaurant):
    _, say, _ = restaurant(at("10:00"))
    reply = say("What's something good to have with coffee?")["assistant_message"]
    assert "₹" not in reply and reply.count(",") == 0 and reply.endswith("filter coffee.")


def test_a_casual_mention_never_orders(semantic):  # noqa: F811
    say = semantic()
    result = say("My friend said the dosa is excellent")
    assert lines(result) == [] and not result["requires_confirmation"]


# --------------------------------------------------------------------------- fresh held-out findings (Round 4)

@pytest.mark.parametrize("text, language, expected", [
    ("No coffee for me, just one masala chai.", "en-IN", [("masala-chai", 1, "")]),
    ("मसाला चाय नहीं चाहिए, एक lime soda दे दो।", "hi-IN", [("lime-soda", 1, "")]),
    ("ಕಾಫಿ ಬೇಡ, 1 Masala Chai ಕೊಡಿ.", "kn-IN", [("masala-chai", 1, "")]),
])
def test_a_refusal_next_to_a_request_does_only_the_request(send, text, language, expected):
    assert lines(send(text, language)) == expected


def test_refusing_and_asking_for_the_same_dish_changes_nothing(send):
    assert lines(send("no coffee, actually yes one coffee")) == []


@pytest.mark.parametrize("text, expected", [
    ("Two plate veg biryani, one lime soda also.", [("lime-soda", 1, ""), ("veg-biryani", 2, "")]),
    ("two plates of idli", [("idli", 2, "")]),
    ("one cup of filter coffee and two glasses of lime soda", [("filter-coffee", 1, ""), ("lime-soda", 2, "")]),
])
def test_count_words_between_number_and_dish(send, text, expected):
    assert lines(send(text)) == expected


def test_dish_classifier_alone_is_kept():
    from app.understanding import normalize
    assert normalize("two plates") == "two plates" and normalize("दो प्लेट इडली") == "दो इडली"


def test_misheard_preparation_never_adds_a_second_dish(send):
    send("one paneer tikka")
    asked = send("पनीर टिक्का कम स्पेसी बना देना।", "hi-IN")
    assert lines(asked) == [("paneer-tikka", 1, "")] and "?" in asked["assistant_message"]
    assert lines(send("पनीर टिक्का कम तीखा बना देना", "hi-IN")) == [("paneer-tikka", 1, "mild")]
    assert lines(send("one more paneer tikka")) == [("paneer-tikka", 2, "mild")]  # "One more" copies how it is made.


def test_kannada_without_sugar_with_english_word(send):
    send("two filter coffee")
    assert lines(send("2 coffee sugar ಇಲ್ಲದೆ ಮಾಡಿ.", "kn-IN")) == [("filter-coffee", 2, "no_sugar")]


def test_garbled_swap_never_changes_the_cart(send):
    send("one masala dosa")
    result = send("मसाला दो स की जगह दो से कर दो", "hi-IN")
    assert lines(result) == [("masala-dosa", 1, "")] and "?" in result["assistant_message"]


def test_spoken_request_that_looks_misheard_is_read_back(send):
    asked = send("to plate veg biryani one lime soda also.", source="local")
    assert lines(asked) == [] and asked["assistant_message"].startswith("Shall I add")
    assert "1 × Veg Biryani" in asked["assistant_message"]  # The customer hears the quantity and can say no.
    assert lines(send("yes")) == [("lime-soda", 1, ""), ("veg-biryani", 1, "")]


@pytest.mark.parametrize("text, language", [("Instead of idli, give plain dosa", "en-IN"),
                                            ("idli की जगह plain dosa कर दो", "hi-IN"),
                                            ("rather than idli, a plain dosa", "en-IN")])
def test_the_dish_after_instead_of_is_the_one_replaced(send, text, language):
    send("two idli")
    assert lines(send(text, language)) == [("plain-dosa", 2, "")]


def test_make_it_a_number_is_a_quantity_not_a_swap(send):
    send("one chicken tikka")
    assert ("chicken-tikka", 1, "") in lines(send("make it two of those and a naan to go with"))
    assert ("butter-naan", 0, "") not in lines(send("what's my total"))
