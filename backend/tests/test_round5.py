"""Round 5 (hackathon readiness): defects found by driving the enhanced profile live in all eleven languages and
checking the committed cart and order in SQLite after every turn (docs/ROUND5_REPORT.md). Mocked transport only."""
import asyncio
import re
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app import multilingual as lex
from app.config import Settings
from app.sarvam import SarvamClient
from test_intelligence import act, advice, chat, enhanced, hosted, lines  # noqa: F401  (fixtures)
from test_native_responses import order_two_dosas  # noqa: F401
from test_sarvam import KEY

ROOT = Path(__file__).resolve().parents[2]


def place(send, lang="en-IN"):
    send("Add one idli")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    assert order and order["status"] == "NEW"
    return order


# --------------------------------------------------------------------------- Hindi "दो" as a verb, not a number

@pytest.mark.parametrize("said, numbers", [
    ("कॉफ़ी हटा दो और एक मसाला डोसा डाल दो", [1]),  # remove the coffee, add one masala dosa
    ("इडली तीन कर दो", [3]),                          # make the idli three (not two)
    ("दो इडली दे दो", [2]),                           # give two idlis
    ("मुझे दो डोसा दो", [2]),                          # give me two dosas
    ("दो", [2]), ("तीन इडली दो", [3]), ("kar do teen idli", [3]),
])
def test_the_hindi_light_verb_do_is_not_the_number_two(said, numbers):
    assert lex.numbers_in(said, hindi=True, ones=True) == numbers


def test_make_idli_three_in_hindi_sets_three(send):
    send("दो इडली और एक मसाला डोसा", "hi-IN")
    assert lines(send("इडली तीन कर दो", "hi-IN")) == [("idli", 3, ""), ("masala-dosa", 1, "")]


def test_remove_and_add_in_one_hindi_sentence(send):
    send("दो इडली और एक फ़िल्टर कॉफ़ी", "hi-IN")
    result = send("कॉफ़ी हटा दो और एक मसाला डोसा डाल दो", "hi-IN")
    assert lines(result) == [("idli", 2, ""), ("masala-dosa", 1, "")]


# --------------------------------------------------------------------------- cancelling a placed order, any wording

@pytest.mark.parametrize("said, lang", [
    ("oh wait, cancel my order", "en-IN"), ("can you cancel the order please", "en-IN"),
    ("मेरा ऑर्डर कैंसल कर दो", "hi-IN"), ("ऑर्डर रद्द कर दीजिए", "hi-IN"), ("ನನ್ನ ಆರ್ಡರ್ ಕ್ಯಾನ್ಸಲ್ ಮಾಡಿಬಿಡಿ", "kn-IN")])
def test_a_placed_order_is_cancelled_in_natural_wordings(client, send, said, lang):
    order = place(send)
    reply = send(said, lang)
    assert reply["intent"] == "CANCEL_ORDER" and reply["order"]["status"] == "CANCELLED"
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "CANCELLED"


@pytest.mark.parametrize("said", ["don't cancel my order", "ऑर्डर कैंसल मत करो", "cancel the coffee"])
def test_negated_or_dish_cancellations_never_cancel_the_order(client, send, said):
    order = place(send)
    send(said, "auto")
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"


@pytest.mark.parametrize("said", [
    "എന്റെ ഓർഡർ ക്യാൻസൽ ചെയ്യൂ", "என் ஆர்டரை ரத்து செய்யுங்கள்", "నా ఆర్డర్ రద్దు చేయండి", "મારો ઓર્ડર કેન્સલ કરો",
    "माझी ऑर्डर रद्द करा", "আমার অর্ডারটা বাতিল করুন", "ਮੇਰਾ ਆਰਡਰ ਰੱਦ ਕਰ ਦਿਓ", "ମୋ ଅର୍ଡର ବାତିଲ କରନ୍ତୁ"])
def test_every_registry_language_has_a_cancel_wording(said):
    assert lex.cancel_order_words(said)


def test_a_cloud_language_cancel_needs_the_customers_own_words(hosted, chat):
    hosted("Add one idli", "en-IN")
    hosted("Confirm my order", "en-IN")
    order = hosted("Yes, confirm", "en-IN")["order"]
    said = "എന്റെ ഓർഡർ റദ്ദാക്കൂ"
    chat.script[said] = advice("Cancel my order", "CANCEL", language="ml-IN")
    reply = hosted(said)
    assert reply["order"]["status"] == "CANCELLED" and reply["language"] == "ml-IN"
    assert hosted.client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "CANCELLED"


def test_a_model_reading_alone_never_cancels(hosted, chat):
    hosted("Add one idli", "en-IN")
    hosted("Confirm my order", "en-IN")
    order = hosted("Yes, confirm", "en-IN")["order"]
    said = "അത് വേണ്ടെന്ന് തോന്നുന്നു"  # "I don't think I want that": no cancel word, no order word.
    chat.script[said] = advice("Cancel my order", "CANCEL", language="ml-IN")
    hosted(said)
    assert hosted.client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"


# --------------------------------------------------------------------------- localized review buttons

def test_frontend_button_labels_match_the_backend_table():
    """The customer page sends the button label as the turn text; both sides must spell it identically."""
    source = (ROOT / "frontend/src/i18n.ts").read_text()
    keys = {"Yes, confirm": "confirm", "Confirm my order": "reviewCommand", "Cancel confirmation": "cancelCommand"}
    for command in lex.BUTTON_COMMANDS:
        for language, label in lex.SCREEN_LABELS[command].items():
            block = source.split(f"'{language}': {{", 1)[1].split("\n  },", 1)[0]
            assert re.search(rf"\b{keys[command]}: '{re.escape(label)}'", block), (language, command)


@pytest.mark.parametrize("language", ["ml-IN", "ta-IN", "te-IN"])
def test_localized_buttons_review_and_place_an_order(hosted, chat, language):
    said = {"ml-IN": "രണ്ട് മസാല ദോശ വേണം", "ta-IN": "இரண்டு மசாலா தோசை வேண்டும்",
            "te-IN": "రెండు మసాలా దోశలు కావాలి"}[language]
    chat.script[said] = advice("I want two masala dosas", "ADD", language=language,
                               actions=[act("add", "masala-dosa", 2)], dishes=["masala-dosa"])
    assert lines(hosted(said)) == [("masala-dosa", 2, "")]
    review = hosted(lex.screen_label("Confirm my order", language))
    assert review["intent"] == "REQUEST_CONFIRMATION" and review["language"] == language
    placed = hosted(lex.screen_label("Yes, confirm", language))
    assert placed["intent"] == "CONFIRM_ORDER" and placed["order"]["number"] and placed["language"] == language


def test_a_localized_cancel_button_withdraws_the_review(hosted, chat):
    said = "രണ്ട് മസാല ദോശ വേണം"
    chat.script[said] = advice("I want two masala dosas", "ADD", language="ml-IN",
                               actions=[act("add", "masala-dosa", 2)], dishes=["masala-dosa"])
    hosted(said)
    hosted(lex.screen_label("Confirm my order", "ml-IN"))
    withdrawn = hosted(lex.screen_label("Cancel confirmation", "ml-IN"))
    assert withdrawn["cart"]["requires_confirmation"] is False and lines(withdrawn) == [("masala-dosa", 2, "")]


def test_a_quoted_english_button_in_a_translation_becomes_the_screen_label():
    text = 'ഓർഡർ അയയ്ക്കാൻ “Yes, confirm” അമർത്തുക. തെറ്റാണെങ്കിൽ "cancel my order" എന്ന് പറയൂ.'
    assert lex.quoted_commands(text, "ml-IN") == ('ഓർഡർ അയയ്ക്കാൻ “അതെ, സ്ഥിരീകരിക്കുക” അമർത്തുക. തെറ്റാണെങ്കിൽ '
                                                 '"എന്റെ ഓർഡർ റദ്ദാക്കൂ" എന്ന് പറയൂ.')
    assert lex.quoted_commands(text, "hi-IN") == text  # Hindi has its own hand-written replies.


# --------------------------------------------------------------------------- status question before ordering

def test_whats_in_my_order_before_placing_shows_the_cart(send):
    send("two idli and one filter coffee")
    reply = send("is my order ready?")
    assert "Idli" in reply["assistant_message"] and "no order" not in reply["assistant_message"].lower()


def test_a_quantity_change_says_quantity_so_it_cannot_be_read_as_a_price(send):
    send("two idli")
    reply = send("make it three idlis")
    assert "quantity" in reply["assistant_message"].lower() and lines(reply) == [("idli", 3, "")]


# --------------------------------------------------------------------------- Sarvam rate limits and budget

def test_a_rate_limit_blocks_cloud_calls_for_seconds_not_half_a_minute(tmp_path):
    calls = []

    def limited(request):
        calls.append(request)
        return httpx.Response(429, headers={"retry-after": "0.2"}, json={"error": {"message": "slow down"}})
    settings = replace(Settings(), database=tmp_path / "r.db", sarvam_key=KEY)
    from app.database import initialize
    initialize(settings.database)
    client = SarvamClient(settings, transport=httpx.MockTransport(limited))
    from app.sarvam import CloudUnavailable
    from time import monotonic
    with pytest.raises(CloudUnavailable):
        asyncio.run(client.chat([{"role": "user", "content": "hi"}], {}))
    assert len(calls) == 2 and client.blocked_reason == "rate_limited"
    assert 0 < client.blocked_until - monotonic() <= 10


def test_the_default_monthly_budget_is_two_hundred_rupees(monkeypatch):
    monkeypatch.delenv("SARVAM_MONTHLY_BUDGET_RUPEES", raising=False)
    import importlib
    from app import config
    assert importlib.reload(config).Settings().sarvam_budget_rupees == 200


@pytest.mark.parametrize("said", ["how much is that", "how much will that be"])
def test_how_much_is_that_after_ordering_is_the_total(send, said):
    send("two idli and one filter coffee")
    reply = send(said)
    assert "₹170" in reply["assistant_message"]


def test_how_much_is_a_named_dish_is_still_its_price(send):
    send("two idli and one filter coffee")
    reply = send("how much is the filter coffee")
    assert "₹50" in reply["assistant_message"] and "₹170" not in reply["assistant_message"]


# --------------------------------------------------------------------------- compound edits with a refused dish

def test_no_coffee_but_add_a_dosa_changes_both(enhanced, chat):
    hosted = enhanced
    hosted("two idli and one filter coffee", "en-IN")
    said = "കോഫി വേണ്ട, ഒരു മസാല ദോശ ചേർക്കൂ"
    chat.script[said] = advice("No coffee, add one masala dosa", "ADD", language="ml-IN", negated=["filter-coffee"],
                               actions=[act("add", "masala-dosa", 1)], dishes=["masala-dosa"])
    result = hosted(said)
    after = lines(result)
    if result["intent"] == "UNKNOWN_INTENT":  # Read back first: a "yes" then does both.
        chat.script["അതെ"] = advice("Yes", "NONE", language="ml-IN")
        after = lines(hosted("അതെ"))
    assert after == [("idli", 2, ""), ("masala-dosa", 1, "")]


def test_instead_of_one_dish_another_is_a_replacement_not_a_removal_question(enhanced, chat):
    hosted = enhanced
    hosted("three idli and one masala dosa", "en-IN")
    said = "மசாலா தோசைக்கு பதிலாக சாதா தோசை கொடுங்கள்"
    chat.script[said] = advice("Instead of masala dosa, give plain dosa", "REPLACE", language="ta-IN",
                               negated=["masala-dosa"], dishes=["plain-dosa"],
                               actions=[act("remove", "masala-dosa", None), act("add", "plain-dosa", 1,
                                                                                 replaces="masala-dosa")])
    result = hosted(said)
    assert "take it off" not in (result.get("english_message") or result["assistant_message"]).lower()


def test_a_refusal_alone_still_only_asks():
    """Without any other change, "no coffee" never removes silently (negated_reply) -- unchanged behaviour."""
    from app import conversation
    import inspect
    assert "if insight.negated:\n        return Outcome" in inspect.getsource(conversation.use_insight)


# --------------------------------------------------------------------------- "make it N" in every language

@pytest.mark.parametrize("said", ["ಇಡ್ಲಿ ಮೂರು ಮಾಡಿ", "ইডলি তিনটে করে দিন", "ઇડલી ત્રણ કરી દો", "इडली तीन करा",
                                  "ਇਡਲੀ ਤਿੰਨ ਕਰ ਦਿਓ", "ଇଡଲି ତିନିଟି କରିଦିଅନ୍ତୁ", "ഇഡ്ഡലി മൂന്നാക്കൂ",
                                  "இட்லியை மூன்றாக்குங்கள்", "ఇడ్లీ మూడు చేయండి", "Make three idlis", "Make idli three"])
def test_make_it_three_states_the_total(said):
    from app.intelligence import quantity_cue
    from app.database import initialize, connection, menu
    import tempfile
    path = Path(tempfile.mkdtemp()) / "m.db"
    initialize(path)
    with connection(path) as db:
        items = {i["id"]: i for i in menu(db)}
    assert quantity_cue(said, "idli", items, True) == ("total", 3)


@pytest.mark.parametrize("said", ["एक इडली और", "ഒരു ഇഡ്ഡലി കൂടി", "ఇంకో ఇడ్లీ", "இன்னொரு இட்லி", "আরও একটা ইডলি",
                                  "2 idli add karo"])
def test_one_more_stays_an_addition(said):
    from app.intelligence import quantity_cue
    from app.database import initialize, connection, menu
    import tempfile
    path = Path(tempfile.mkdtemp()) / "m.db"
    initialize(path)
    with connection(path) as db:
        items = {i["id"]: i for i in menu(db)}
    assert quantity_cue(said, "idli", items, True)[0] == "more"


def test_model_add_three_with_make_three_words_sets_three(enhanced, chat):
    enhanced("two idli and one masala dosa", "en-IN")
    said = "ఇడ్లీ మూడు చేయండి"
    chat.script[said] = advice("Idli three do", "ADD", language="te-IN", actions=[act("add", "idli", 3)],
                               dishes=["idli"])
    result = enhanced(said)
    assert lines(result) == [("idli", 3, ""), ("masala-dosa", 1, "")]  # Set to three, never 2 + 3.


# --------------------------------------------------------------------------- translation checks

def test_take_it_off_is_a_removal_in_both_directions():
    from app.intelligence import claim_kinds
    assert claim_kinds("Filter Coffee is in your order. Shall I take it off?") == {"remove"}
    assert claim_kinds("Do you want me to remove it?") == {"remove"}


def test_the_translator_never_sees_the_multiplication_sign(hosted, chat):
    order_text = []
    original = chat.__call__

    hosted("Add one idli and one masala dosa", "en-IN")
    hosted("Confirm my order", "en-IN")
    said = "എന്റെ ഓർഡറിൽ എന്തൊക്കെയുണ്ട്?"
    chat.script[said] = advice("What is in my order?", "REVIEW", language="ml-IN")
    hosted(said)
    sent = [r for r in chat.requests if "Rewrite the waiter" in r["messages"][0]["content"]]
    assert sent and all("×" not in r["messages"][1]["content"] for r in sent)


# --------------------------------------------------------------------------- eleven languages, enhanced profile

@pytest.fixture
def everyone(tmp_path, chat):
    from fastapi.testclient import TestClient
    from app.intelligence import Advisor
    from app.main import create_app
    from conftest import authorize
    settings = replace(Settings(), database=tmp_path / "all.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="enhanced", sarvam_budget_rupees=5, natural_replies=True,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 12}).json()["session_id"]

        def say(text, lang="auto", **extra):
            response = client.post("/api/v1/conversations/message", json={
                "session_id": sid, "text": text, "language": lang, "diagnostics": True, **extra})
            assert response.status_code == 200, response.text
            return response.json()
        say.client, say.sid = client, sid
        yield say


# A removal said in the customer's own words is never turned into an addition.

@pytest.mark.parametrize("said, lang", [
    ("କଫି ବାଦ ଦିଅନ୍ତୁ ଆଉ ଗୋଟିଏ ମସଲା ଦୋସା ଯୋଗ କରନ୍ତୁ", "od-IN"),
    ("কফিটা বাদ দিন আর একটা মসালা ধোসা যোগ করুন", "bn-IN"),
    ("कॉफ़ी हटा दो और एक मसाला डोसा जोड़ दो", "hi-IN"),
])
def test_a_model_that_adds_a_dish_the_customer_removed_is_refused(everyone, chat, said, lang):
    everyone("two idli and one filter coffee", "en-IN")
    chat.script[said] = advice("Add coffee and a masala dosa", "ADD", language=lang,
                               actions=[act("add", "filter-coffee", 1), act("add", "masala-dosa", 1)],
                               dishes=["filter-coffee", "masala-dosa"])
    result = everyone(said, lang)
    assert ("filter-coffee", 2, "") not in lines(result)  # Never a second coffee.


def test_removal_words_read_the_clause_that_names_the_dish():
    from app.database import initialize, connection, menu
    from app.intelligence import removal_said
    import tempfile
    path = Path(tempfile.mkdtemp()) / "r.db"
    initialize(path)
    with connection(path) as db:
        items = {i["id"]: i for i in menu(db)}
    said = "କଫି ବାଦ ଦିଅନ୍ତୁ ଆଉ ଗୋଟିଏ ମସଲା ଦୋସା ଯୋଗ କରନ୍ତୁ"
    assert removal_said(said, "filter-coffee", items) and not removal_said(said, "masala-dosa", items)
    assert not removal_said("a masala dosa without onion", "masala-dosa", items)
    assert not lex.removal_words("ஒரு காபி எடுத்துட்டு வாங்க")  # "bring a coffee"


# Marathi shares Devanagari with Hindi.

@pytest.mark.parametrize("said, expected", [
    ("2 इडली आणि 1 filter coffee हवी आहे", "mr-IN"), ("माझ्या order-मध्ये काय काय आहे?", "mr-IN"),
    ("coffee काढून टाका आणि 1 मसाला डोसा घाला", "mr-IN"), ("मुझे दो इडली और एक कॉफ़ी चाहिए", "hi-IN"),
    ("कॉफ़ी हटा दो", "hi-IN"), ("हो", None),
])
def test_devanagari_words_tell_marathi_from_hindi(said, expected):
    assert lex.devanagari_language(said) == expected


def test_typed_marathi_is_answered_in_marathi(everyone, chat):
    said = "2 इडली आणि 1 filter coffee हवी आहे"
    chat.script[said] = advice("2 idli and 1 filter coffee are needed", "ADD", language="hi-IN",
                               actions=[act("add", "idli", 2), act("add", "filter-coffee", 1)],
                               dishes=["idli", "filter-coffee"])
    assert everyone(said)["language"] == "mr-IN"


def test_speech_identified_marathi_is_answered_in_marathi(everyone, chat):
    said = "इडली दोन द्या"  # Few marker words: the speech provider's language decides.
    chat.script[said] = advice("Give two idli", "ADD", language="hi-IN", actions=[act("add", "idli", 2)],
                               dishes=["idli"])
    assert everyone(said, spoken_language="mr-IN")["language"] == "mr-IN"


def test_hindi_stays_hindi(everyone, chat):
    assert everyone("मुझे दो इडली चाहिए")["language"] == "hi-IN"


# A localized button carries its language, and a cancel survives an imperfect rendering.

def test_a_localized_button_answers_in_its_own_language(everyone, chat):
    everyone("Add one idli", "en-IN")
    review = everyone(lex.screen_label("Confirm my order", "te-IN"))
    assert review["intent"] == "REQUEST_CONFIRMATION" and review["language"] == "te-IN"
    placed = everyone(lex.screen_label("Yes, confirm", "te-IN"))
    assert placed["intent"] == "CONFIRM_ORDER" and placed["order"]["status"] == "NEW"


def test_a_spoken_cancel_in_telugu_cancels_even_when_the_rendering_is_imperfect(everyone, chat):
    everyone("Add one idli", "en-IN")
    everyone("Confirm my order", "en-IN")
    order = everyone("Yes, confirm", "en-IN")["order"]
    said = "నా ఆర్డర్ రద్దు చేయండి"
    chat.script[said] = advice("Please do the order thing", "CANCEL", language="te-IN")  # A poor rendering.
    everyone(said, "te-IN")
    assert everyone.client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "CANCELLED"


def test_a_negated_telugu_cancel_does_not_cancel(everyone, chat):
    everyone("Add one idli", "en-IN")
    everyone("Confirm my order", "en-IN")
    order = everyone("Yes, confirm", "en-IN")["order"]
    said = "ఆర్డర్ రద్దు చేయవద్దు"
    chat.script[said] = advice("Cancel the order", "CANCEL", language="te-IN")
    everyone(said, "te-IN")
    assert everyone.client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"


# Translation input.

def test_a_review_sends_no_serving_note_to_the_translator(everyone, chat):
    everyone("Add one idli and one masala dosa", "en-IN")
    everyone(lex.screen_label("Confirm my order", "ta-IN"))
    import json
    sent = [json.loads(r["messages"][-1]["content"]) for r in chat.requests
            if "glossary" in r["messages"][-1]["content"] and "Tamil" in r["messages"][0]["content"]]
    assert sent and all("(2 pieces)" not in request["reply"] for request in sent)


# Words that only look like numbers or dishes.

@pytest.mark.parametrize("said, numbers", [
    ("2-টো ইডলি আর 1-টা filter coffee চাই", [2]),      # চাই (want) is not চার (four)
    ("2 ਇਡਲੀ ਤੇ 1 filter coffee ਚਾਹੀਦੀ ਹੈ", [2]),       # ਚਾਹੀਦੀ (needed) is not ਚਾਰ (four)
    ("2ଟି ଇଡ୍ଲି ଆଉ 1ଟି filter coffee ଦରକାର", [2]),       # a digit with a counting suffix
    ("চারটে ইডলি", [4]), ("ਚਾਰ ਇਡਲੀ", [4]), ("நான்கு இட்லி", [4]), ("ഇഡ്ഡലി രണ്ടെണ്ണം", [2]),
])
def test_numbers_are_read_from_whole_number_words(said, numbers):
    assert lex.numbers_in(said, inflected=True) == numbers


def _menu():
    from app.database import initialize, connection, menu
    import tempfile
    path = Path(tempfile.mkdtemp()) / "n.db"
    initialize(path)
    with connection(path) as db:
        return {i["id"]: i for i in menu(db)}


@pytest.mark.parametrize("said, dishes", [
    ("2 ਇਡਲੀ ਤੇ 1 filter coffee ਚਾਹੀਦੀ ਹੈ", {"idli", "filter-coffee"}),  # no tea in "ਚਾਹੀਦੀ"
    ("ਇੱਕ ਚਾਹ ਦਿਓ", {"masala-chai"}), ("এক কাপ চা দিন", {"masala-chai"}),
    ("2ଟି ଇଡ୍ଲି ଦରକାର", {"idli"}),                                           # virama spelling variant
])
def test_dish_names_match_whole_words_and_spelling_variants(said, dishes):
    assert lex.dishes_in(said, _menu()) == dishes


def test_a_plain_order_in_bengali_punjabi_and_odia_passes_the_rendering_check():
    from app.intelligence import verify_gloss
    items = _menu()
    for said, english, language in [("2-টো ইডলি আর 1-টা filter coffee চাই", "2 idlis and 1 filter coffee", "bn-IN"),
                                     ("2 ਇਡਲੀ ਤੇ 1 filter coffee ਚਾਹੀਦੀ ਹੈ", "2 idli and 1 filter coffee", "pa-IN")]:
        assert verify_gloss(said, english, items, language) == (True, [])


# The local reading may only stand in for the model's plan when every dish moves the same way.

def test_same_direction_requires_every_dish_to_move_the_planned_way():
    from app.conversation import same_direction
    before = {("idli", ""): 2, ("filter-coffee", ""): 1}
    plan = [{"op": "remove", "item": "filter-coffee", "qty": None}, {"op": "add", "item": "masala-dosa", "qty": 1}]
    agree = {("idli", ""): 2, ("masala-dosa", ""): 1}
    added_coffee = {("idli", ""): 2, ("filter-coffee", ""): 2, ("masala-dosa", ""): 1}
    dropped_removal = {("idli", ""): 2, ("filter-coffee", ""): 1, ("masala-dosa", ""): 1}
    assert same_direction(before, agree, plan)
    assert not same_direction(before, added_coffee, plan)
    assert not same_direction(before, dropped_removal, plan)


def test_remove_coffee_and_add_dosa_in_kannada_never_adds_coffee(everyone, chat):
    everyone("two idli and one filter coffee", "en-IN")
    said = "ಕಾಫಿ ತೆಗೆದು ಒಂದು ಮಸಾಲೆ ದೋಸೆ ಹಾಕಿ"
    chat.script[said] = advice("Remove coffee and add one masala dosa", "REMOVE", language="kn-IN",
                               actions=[act("remove", "filter-coffee", None), act("add", "masala-dosa", 1)],
                               dishes=["filter-coffee", "masala-dosa"])
    result = everyone(said, "kn-IN")
    assert ("filter-coffee", 2, "") not in lines(result)
    assert lines(result) in ([("idli", 2, ""), ("masala-dosa", 1, "")],                       # done
                             [("filter-coffee", 1, ""), ("idli", 2, "")])                     # or read back first


def test_a_translation_that_drops_the_removal_from_a_compound_question_is_refused():
    from app.intelligence import localization_problem
    items = _menu()
    english = "Shall I add 1 Masala Dosa and remove Filter Coffee? You'd then have 1 Masala Dosa."
    text = "மசாலா தோசையை ஒன்றும், ஃபில்டர் காபியை ஒன்றும் சேர்க்கலாமா? அப்படிச் செய்தால் உங்களிடம் 1 மசாலா தோசை இருக்கும்."
    back = "Shall I add one masala dosa and one filter coffee? Then you will have 1 masala dosa."
    assert localization_problem(english, text, items, ["masala-dosa", "filter-coffee"], "ta-IN", back) == "outcome"
    good = "Shall I add one masala dosa and remove the filter coffee? Then you will have 1 masala dosa."
    assert localization_problem(english, text, items, ["masala-dosa", "filter-coffee"], "ta-IN", good) is None


def test_a_repeated_yes_after_placing_reports_the_same_order_in_enhanced(enhanced, chat):
    enhanced("Add one idli", "en-IN")
    enhanced("Confirm my order", "en-IN")
    chat.script["Yes, confirm"] = advice("Yes, confirm", "REVIEW")  # How the live model reads it.
    first = enhanced("Yes, confirm", "en-IN")["order"]
    again = enhanced("Yes, confirm", "en-IN")
    assert again["order"] and again["order"]["id"] == first["id"] and "empty" not in again["assistant_message"]


@pytest.mark.parametrize("said, language", [("हो", "mr-IN"), ("ହଁ", "od-IN"), ("അതെ", "ml-IN"), ("হ্যাঁ", "bn-IN")])
def test_a_bare_yes_answers_the_clear_cart_question_whatever_the_rendering(everyone, chat, said, language):
    everyone("two idli and one filter coffee", "en-IN")
    clear = {"mr-IN": "सगळं काढून टाका", "od-IN": "ସବୁ ବାହାର କରିଦିଅନ୍ତୁ", "ml-IN": "എല്ലാം ഒഴിവാക്കൂ",
             "bn-IN": "সব বাদ দিন"}[language]
    chat.script[clear] = advice(clear, "CLEAR", language=language)  # Untranslated, as seen live: DineFlow asks.
    asked = everyone(clear, language)
    chat.script[said] = advice(said, "NONE", language=language)  # Returned untranslated, as seen live.
    after = everyone(said, language)
    assert asked["cart"]["items"], "DineFlow asks before clearing a cart"
    assert after["cart"]["items"] == []


def test_bare_answers_are_whole_utterances_only():
    assert lex.bare_answer("हो", "mr-IN") == "yes" and lex.bare_answer("नको", "mr-IN") == "no"
    assert lex.bare_answer("हो, पण कॉफी नको", "mr-IN") is None and lex.bare_answer("हो", "hi-IN") is None


def test_a_rendering_glossed_in_the_customers_script_is_not_read_twice():
    from app.intelligence import english_only, verify_gloss
    items = _menu()
    glossed = "Remove the coffee and add one Masala Dosa / মসালা ধোসা"
    assert english_only(glossed) == "Remove the coffee and add one Masala Dosa"
    assert "mixed_rendering" in verify_gloss("কফিটা বাদ দিন আর একটা মসালা ধোসা যোগ করুন", glossed, items, "bn-IN")[1]


def test_a_misheard_dish_never_removes_the_dish_in_focus(everyone, chat):
    everyone("two idli and one filter coffee", "en-IN")
    said = "Copy ବାଦ ଦିଅନ୍ତୁ ଆଉ 1ଟି ମସଲା ଦୋସା ଯୋଗ କରନ୍ତୁ"  # "coffee" misheard under background chatter
    chat.script[said] = advice("Remove copy and add 1 masala dosa", "REMOVE", language="od-IN",
                               actions=[act("remove", "idli", None), act("add", "masala-dosa", 1)],
                               dishes=["masala-dosa"])
    result = everyone(said, "od-IN")
    assert ("idli", 2, "") in lines(result)


def test_an_untranslated_rendering_is_read_like_the_customers_words():
    from app.intelligence import verify_gloss
    said = "2 இட்லி, 1 filter coffee வேண்டும்."
    assert verify_gloss(said, said, _menu(), "ta-IN") == (True, [])
