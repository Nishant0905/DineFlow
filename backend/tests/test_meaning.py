"""Semantic understanding (Layer 2) and its limited authority. docs/SEMANTIC_UNDERSTANDING.md.

Tests marked ``needs_model`` use the real multilingual encoder in models/meaning (fetched by
scripts/fetch-meaning-model.sh, baked into the Docker image). Without it they are reported as skipped, not passed."""
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.conversation import confident_edit
from app.main import create_app
from app.meaning import ENGINE_INTENT, Meaning, SemanticModel, provider_for
from app.understanding import DEFAULT_PROVIDER
from conftest import authorize

MODEL = Path(__file__).resolve().parents[2] / "models/meaning"
needs_model = pytest.mark.skipif(not (MODEL / "model.onnx").is_file(), reason="semantic model not fetched")
TEN_AM = lambda: datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))  # noqa: E731


@pytest.fixture
def semantic(settings):
    with TestClient(create_app(replace(settings, meaning_model=str(MODEL)), clock=TEN_AM)) as client:
        authorize(client, settings)

        def session():
            sid = client.post("/api/v1/sessions", json={"table_number": 2}).json()["session_id"]

            def say(text, language="en-IN", **extra):
                response = client.post("/api/v1/conversations/message",
                                       json={"session_id": sid, "text": text, "language": language, **extra})
                assert response.status_code == 200, response.text
                return response.json()
            return say
        yield session


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


# The owner's own microphone report: a correct transcript reached the engine and was misunderstood (category C). Fixed in
# Round 4 by meaning.refine (no advice cue -> an overview), not by adding these phrases to the exemplars.
DISCOVERY = ["What's there for food today?", "What food is there?", "What do you have?", "What all you have?",
             "What is there to eat?", "What have you got today?", "Anything to eat here?",
             "What can I eat?", "What food you got?", "What's cooking today?",
             "What is available?", "Tell me what you have.",
             "Show me the food.", "Can you tell me the menu?", "What's available for breakfast?",
             "What can I have now?", "What all food you have?"]


@needs_model
@pytest.mark.parametrize("text", DISCOVERY)
def test_menu_discovery_paraphrases_give_a_short_overview_and_never_touch_the_cart(semantic, text):
    result = semantic()(text, diagnostics=True)
    assert result["intent"] == "SHOW_MENU", (text, result["diagnostics"]["meaning"])
    assert lines(result) == [] and result["diagnostics"]["failure_category"] is None
    assert "idli" in result["assistant_message"].lower() and "Grilled paneer" not in result["assistant_message"]


@needs_model
@pytest.mark.parametrize("text, intent", [
    ("I wanting something light.", "RECOMMEND_FOOD"), ("You have something veg?", "FILTER_VEGETARIAN"),
    ("What there today special?", "RECOMMEND_FOOD"), ("Food under two hundred available?", "FILTER_BUDGET"),
    ("How much all together?", "GET_TOTAL"), ("Food ready or not?", "CHECK_ORDER_STATUS"),
    ("Waiter calling possible?", "CALL_STAFF"), ("I am very hungry, what having?", "RECOMMEND_FOOD"),
])
def test_imperfect_english_read_only_requests(semantic, text, intent):
    result = semantic()(text)
    assert result["intent"] == intent and lines(result) == []


@needs_model
@pytest.mark.parametrize("text, expected", [
    ("Two coffee put.", [("filter-coffee", 2, "")]),
    ("one vada also giving", [("medu-vada", 1, "")]),
    ("Put down two filter coffees for us", [("filter-coffee", 2, "")]),
])
def test_imperfect_english_orders_are_grounded_before_they_run(semantic, text, expected):
    say = semantic()
    result = say(text)
    if result["intent"] in {"ADD_ITEM"} and not result["cart"]["items"]:
        assert result["assistant_message"].startswith("Shall I add")  # Read back as a question first.
        result = say("Yes")
    assert lines(result) == expected


@needs_model
def test_imperfect_english_edits_in_context(semantic):
    say = semantic()
    say("Two filter coffee and one masala dosa")
    result = say("Make coffee three only.")
    if result["assistant_message"].startswith("Shall I"):
        result = say("Yes")
    assert ("filter-coffee", 3, "") in lines(result)
    result = say("That dosa no spicy.")
    if result["assistant_message"].startswith("Shall I"):
        result = say("Yes")
    assert ("masala-dosa", 1, "mild") in lines(result)
    result = say("Coffee not wanted.")
    if result["assistant_message"].startswith("Shall I"):
        result = say("Yes")
    assert lines(result) == [("masala-dosa", 1, "mild")]


@needs_model
@pytest.mark.parametrize("text", [
    "My friend said the rava dosa is excellent.", "Don't add any coffee.", "don't bring any vada",
    "My brother loves masala dosa", "We had paneer tikka at a wedding yesterday", "no need of coffee for me",
    "Maybe I'll get biryani next time", "What's the cricket score?", "Book me a cab to the airport",
    "मुझे कॉफी नहीं चाहिए।", "ಹೌದು, ಆಮೇಲೆ ಹೇಳುತ್ತೇನೆ.", "mere dost ko idli pasand hai",
])
def test_casual_negated_and_unrelated_speech_never_changes_the_cart(semantic, text):
    say = semantic()
    before = say("Add one masala chai")
    result = say(text)
    assert lines(result) == lines(before) == [("masala-chai", 1, "")]
    assert result["order"] is None and not result["requires_confirmation"]


@needs_model
def test_a_mentioned_dish_is_offered_never_added(semantic):
    say = semantic()
    result = say("My friend said the rava dosa is excellent.")
    assert lines(result) == [] and "Would you like one?" in result["assistant_message"]
    assert lines(say("Yes")) == [("rava-dosa", 1, "")]


@needs_model
def test_kannada_hindi_and_code_mixed_discovery(semantic):
    for text, language, allowed in (("ನಿಮ್ಮಲ್ಲಿ ಏನೇನು ಸಿಗುತ್ತೆ?", "kn-IN", {"SHOW_MENU", "RECOMMEND_FOOD"}),
                                    ("आपके पास खाने में क्या है?", "hi-IN", {"SHOW_MENU"}),
                                    ("menu mein kya hai", "hi-IN", {"SHOW_MENU"})):
        result = semantic()(text, language)
        assert result["intent"] in allowed, text
        assert result["language"] == language and lines(result) == []


@needs_model
def test_owner_acceptance_dialogue_at_ten(semantic):
    say = semantic()
    assert say("What's there for food today?")["intent"] == "SHOW_MENU"
    assert say("What do you recommend?")["assistant_message"].startswith("I'd go with the Masala Dosa")
    light = say("Something light.")
    assert [i["id"] for i in light["recommended_items"]] == ["idli", "plain-dosa"]
    assert say("Two of that.")["assistant_message"] == "Which would you like, Idli or Plain Dosa?"
    assert lines(say("Plain dosa.")) == [("plain-dosa", 2, "")]
    assert ("filter-coffee", 2, "") in lines(say("One coffee also. Actually, two coffee."))
    assert say("How much all together?")["assistant_message"] == "That comes to ₹280."
    assert lines(say("Make one dosa less spicy.")) == [("filter-coffee", 2, ""), ("plain-dosa", 1, ""),
                                                      ("plain-dosa", 1, "mild")]
    review = say("Place my order.")
    assert review["requires_confirmation"] and review["order"] is None
    assert "Yes, confirm" in review["assistant_message"]


@needs_model
def test_diagnostics_separate_understanding_failures_from_transcription(semantic):
    say = semantic()
    understood = say("What's there for food today?", diagnostics=True)["diagnostics"]
    assert understood["meaning"]["family"] == "MENU" and understood["meaning"]["layer"] == "semantic"
    assert understood["failure_category"] is None
    lost = say("Book me a cab to the airport.", diagnostics=True)["diagnostics"]
    assert lost["failure_category"] == "G_unsupported_or_no_request"


@needs_model
def test_repeated_failures_offer_help_instead_of_asking_again(semantic):
    say = semantic()
    say("Book me a cab to the airport.")
    assert "call a waiter" in say("Play some music.")["assistant_message"]


# --- Authority limits, with a controllable semantic provider (no model needed) -----------------------------

class Scripted:
    """A stand-in semantic provider: always predicts one family with the given probabilities."""
    semantic = True

    def __init__(self, family, scores):
        self.family, self.scores, self.last = family, scores, None

    def predict(self, utterance):
        self.last = Meaning(self.family, self.scores[self.family], 0.5, dict(self.scores), "scripted")
        return ENGINE_INTENT[self.family]


@pytest.fixture
def scripted(settings):
    def build(provider):
        client = TestClient(create_app(settings, intent_provider=provider, clock=TEN_AM))
        client.__enter__()
        sid = client.post("/api/v1/sessions", json={"table_number": 2}).json()["session_id"]
        return lambda text: client.post("/api/v1/conversations/message",
                                        json={"session_id": sid, "text": text, "language": "en-IN"}).json()
    return build


def test_an_unsure_semantic_edit_is_read_back_as_a_question(scripted):
    say = scripted(Scripted("ADD", {"ADD": 0.7, "NONE": 0.2}))
    asked = say("idli zoop")
    assert asked["cart"]["items"] == [] and asked["assistant_message"] == "Shall I add 1 × Idli?"
    assert lines(say("yes")) == [("idli", 1, "")]
    say = scripted(Scripted("ADD", {"ADD": 0.7, "NONE": 0.2}))
    say("idli zoop")
    assert lines(say("no")) == []


def test_a_negated_sentence_is_never_an_addition_whatever_the_model_says(scripted):
    say = scripted(Scripted("ADD", {"ADD": 0.99, "NONE": 0.0}))
    result = say("no idli zoop")
    assert result["cart"]["items"] == [] and result["assistant_message"] == "Okay, no Idli."


def test_the_semantic_layer_cannot_confirm_place_or_cancel(scripted):
    for family in ("PLACE_ORDER", "STAFF"):
        say = scripted(Scripted(family, {family: 0.99, "NONE": 0.0}))
        say("one idli please")
        result = say("glorp")
        assert result["order"] is None and not result["cart"].get("dispatch_in")


def test_confident_edit_thresholds():
    class P:
        last = Meaning("ADD", .95, .9, {"ADD": .95, "NONE": .01})
    assert confident_edit(P(), "ADD_ITEM")
    P.last = Meaning("ADD", .95, .9, {"ADD": .95, "NONE": .06})
    assert not confident_edit(P(), "ADD_ITEM")
    P.last = Meaning("ADD", .8, .7, {"ADD": .8, "NONE": .0})
    assert not confident_edit(P(), "ADD_ITEM")


def test_missing_model_falls_back_to_the_sparse_model(tmp_path):
    provider = provider_for(str(tmp_path), DEFAULT_PROVIDER)
    assert provider.model.available is False
    assert provider.predict("how much is dish") == DEFAULT_PROVIDER.predict("how much is dish")
    broken = SemanticModel(str(tmp_path))
    assert broken.understand("anything").family is None
