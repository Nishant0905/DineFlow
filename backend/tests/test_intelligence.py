"""Optional hosted intelligence (Sarvam Conversations) and the language registry, against a mocked transport: no
network, no real key. The model is advisory: these tests feed it wrong, hostile and malformed answers on purpose.
docs/INTELLIGENCE_LAYER.md, docs/MULTILINGUAL.md."""
import json
import re
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import languages as registry
from app.config import Settings
from app.database import connection, initialize, menu
from app.intelligence import Advisor, grounded_question, reasons, schema, validate, verify_gloss
from app.main import create_app
from app.sarvam import SarvamClient
from conftest import authorize

KEY = "sk_test_NOT_A_REAL_KEY_456"


def advice(english, intent="NONE", **fields):
    base = {"language": "en-IN", "english": english, "intent": intent, "mention_only": False, "dishes": [],
            "negated": [], "actions": [], "preferences": {k: None for k in (
                "portion", "spice", "vegetarian", "budget_rupees", "budget_scope", "party_size", "pair_with",
                "split_spice", "category")}, "clarification": "", "confidence": "high"}
    preferences = fields.pop("preferences", {})
    base.update(fields)
    base["preferences"].update(preferences)
    return base


def act(op, item, quantity=None, preparation="", replaces=None):
    return {"op": op, "item": item, "quantity": quantity, "preparation": preparation, "replaces": replaces}


class Chat:
    """A scripted Sarvam Conversations endpoint keyed by what the customer said. Records every request."""

    def __init__(self, script=None, replies=None, status=200):
        self.script, self.replies, self.status, self.requests = script or {}, replies or {}, status, []
        # Literal English back-translations of scripted renderings (default: the verified reply itself). A list of
        # replies is used one per attempt (a rejected rendering, then the retry).
        self.backs = {}

    def __call__(self, request):
        body = json.loads(request.content)
        self.requests.append(body)
        if self.status == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "nope"}})
        if "Rewrite the waiter" in body["messages"][0]["content"]:
            english = json.loads(body["messages"][1]["content"])["reply"]
            # DineFlow sends "2 Masala Dosa" for "2 × Masala Dosa" (Advisor.localize); scripts may use either form.
            reply = self.replies.get(english) or next(
                (v for k, v in self.replies.items() if re.sub(r"(\d+)\s*×\s*", r"\1 ", k) == english), "")
            if isinstance(reply, list):
                reply = reply.pop(0) if len(reply) > 1 else reply[0]
            content = json.dumps({"text": reply, "english": self.backs.get(reply, english)}, ensure_ascii=False)
        else:
            said = json.loads(body["messages"][1]["content"])["customer_said"]
            answer = self.script.get(said)
            content = answer if isinstance(answer, str) else json.dumps(answer or advice(said), ensure_ascii=False)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                         "usage": {"prompt_tokens": 900, "completion_tokens": 120}})


@pytest.fixture
def chat():
    return Chat()


@pytest.fixture
def hosted(tmp_path, chat):
    settings = replace(Settings(), database=tmp_path / "h.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="selective", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "selective")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 7}).json()["session_id"]

        def say(text, lang="auto"):
            response = client.post("/api/v1/conversations/message",
                                   json={"session_id": sid, "text": text, "language": lang, "diagnostics": True})
            assert response.status_code == 200, response.text
            return response.json()
        say.client, say.settings, say.sid = client, settings, sid
        yield say


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


# --------------------------------------------------------------------------- explicit configuration

def test_a_key_alone_turns_nothing_on(tmp_path):
    settings = replace(Settings(), database=tmp_path / "k.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY)
    assert settings.profile == "local" and settings.intelligence == "off"
    with TestClient(create_app(settings)) as client:
        capabilities = client.get("/api/v1/capabilities").json()
    assert capabilities["intelligence"]["provider"] == "local"
    assert capabilities["languages"] == ["en-IN", "hi-IN", "kn-IN"]
    details = {row["code"]: row for row in capabilities["language_details"]}
    assert details["ta-IN"]["active"] is False and details["ta-IN"]["offline"] == "unsupported"
    # Offline, a cloud-only language is unavailable because of the profile, not because it is merely switched off.
    assert {details[code]["reason"] for code in ("ml-IN", "ta-IN", "gu-IN", "od-IN")} == {
        "needs the Sarvam profile (not available offline)"}


def test_profiles_are_explicit(monkeypatch):
    import importlib
    import app.config as config
    for name in ("STT_PROVIDER", "TTS_PROVIDER", "INTELLIGENCE_PROVIDER", "SARVAM_STT_MODE", "SARVAM_TTS_MODEL"):
        monkeypatch.delenv(name, raising=False)
    try:
        monkeypatch.setenv("DINEFLOW_PROFILE", "enhanced")
        enhanced = importlib.reload(config).Settings()
        assert (enhanced.provider, enhanced.tts_provider, enhanced.intelligence, enhanced.sarvam_stt_mode,
                enhanced.sarvam_tts_model) == ("sarvam", "sarvam", "enhanced", "codemix", "bulbul:v3")
        monkeypatch.setenv("SARVAM_TTS_MODEL", "")  # docker-compose.sarvam.yml passes unset overrides as "".
        monkeypatch.setenv("SARVAM_NATURAL_REPLIES", "")
        overlay = importlib.reload(config).Settings()
        assert (overlay.sarvam_tts_model, overlay.natural_replies) == ("bulbul:v3", True)  # Owner's choice.
        monkeypatch.delenv("SARVAM_TTS_MODEL")
        monkeypatch.delenv("SARVAM_NATURAL_REPLIES")
        monkeypatch.setenv("DINEFLOW_PROFILE", "balanced")
        balanced = importlib.reload(config).Settings()
        assert (balanced.provider, balanced.tts_provider, balanced.intelligence) == ("hybrid", "local", "selective")
        monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v3")
        monkeypatch.setenv("DINEFLOW_PROFILE", "nonsense")
        fallback = importlib.reload(config).Settings()
        assert (fallback.profile, fallback.provider, fallback.intelligence) == ("local", "local", "off")
    finally:
        monkeypatch.delenv("DINEFLOW_PROFILE", raising=False)
        monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)
        importlib.reload(config)


def test_cloud_languages_appear_only_when_enabled_and_configured(hosted):
    capabilities = hosted.client.get("/api/v1/capabilities").json()
    assert capabilities["languages"] == ["en-IN", "hi-IN", "kn-IN", "ml-IN", "ta-IN", "te-IN"]
    details = {row["code"]: row for row in capabilities["language_details"]}
    assert details["ta-IN"]["status"] == "experimental" and details["gu-IN"]["active"] is False
    assert details["en-IN"]["status"] == "validated"


def test_administrator_chooses_languages_and_english_stays(hosted):
    client = hosted.client
    assert client.put("/api/v1/admin/restaurant", json={"languages": ["hi-IN", "ta-IN"]}).status_code == 422
    assert client.put("/api/v1/admin/restaurant", json={"languages": ["en-IN", "ta-IN"]}).status_code == 200
    assert client.get("/api/v1/capabilities").json()["languages"] == ["en-IN", "ta-IN"]
    assert client.put("/api/v1/admin/restaurant", json={"languages": ["en-IN", "xx-IN"]}).status_code == 422


def test_enhanced_overlay_offers_all_eleven_with_honest_statuses(hosted):
    """docker-compose.sarvam.yml enables every registry language by default; the frontend groups them by status."""
    import re
    from pathlib import Path
    overlay = (Path(__file__).resolve().parents[2] / "docker-compose.sarvam.yml").read_text()
    default = re.search(r"DINEFLOW_LANGUAGES: \$\{DINEFLOW_LANGUAGES:-([^}]*)\}", overlay).group(1)
    assert registry.parse(default) == registry.CODES
    client = hosted.client
    assert client.put("/api/v1/admin/restaurant", json={"languages": default.split(",")}).status_code == 200
    capabilities = client.get("/api/v1/capabilities").json()
    assert capabilities["languages"] == list(registry.CODES)
    statuses = {row["code"]: (row["active"], row["status"]) for row in capabilities["language_details"]}
    assert statuses["en-IN"] == (True, "validated")
    assert all(statuses[code] == (True, "experimental") for code in registry.CODES if code != "en-IN")
    assert all(row["native"] for row in capabilities["language_details"])  # The selector's labels come from here.


def test_registry_has_eleven_languages_and_honest_statuses():
    assert len(registry.CODES) == 11 and registry.NATIVE == ("en-IN", "hi-IN", "kn-IN")
    assert all(language.offline == "unsupported" for language in registry.REGISTRY.values() if not language.native_tier)
    assert not any(language.cloud == "validated" for code, language in registry.REGISTRY.items() if code != "en-IN")
    assert registry.script_of("இரண்டு மசாலா தோசை") == "ta-IN" and registry.script_of("two dosa") is None
    assert registry.script_of("രണ്ട് ദോശ") == "ml-IN" and registry.script_of("రెండు దోశలు") == "te-IN"


# --------------------------------------------------------------------------- validation of untrusted output

@pytest.fixture
def items(tmp_path):
    initialize(tmp_path / "v.db")
    with connection(tmp_path / "v.db") as db:
        return {i["id"]: i for i in menu(db)}


def test_schema_constrains_ids_and_validation_rejects_bad_actions(items):
    assert set(schema(items)["properties"]["dishes"]["items"]["enum"]) == set(items)
    cart = [{"item_id": "masala-dosa", "quantity": 2, "instruction": ""}]
    good = validate(advice("I meant plain dosa", "REPLACE", actions=[act("replace", "plain-dosa", replaces="masala-dosa")]),
                    items, cart)
    assert [op["op"] for op in good.actions] == ["remove", "add"]
    for bad in (act("add", "unicorn-steak"), act("add", "idli", 99), act("remove", "idli"),
                act("replace", "idli", replaces="rava-dosa"), act("add", "filter-coffee", 1, "extra_spicy"),
                act("set", "masala-dosa"), {"op": "place_order", "item": "idli"}):
        assert validate(advice("x", "ADD", actions=[act("add", "idli"), bad]), items, cart).actions == []
    assert validate({"intent": "PLACE_EVERYTHING"}, items, cart) is None
    assert validate(["not", "an", "object"], items, cart) is None
    assert validate(advice("x" * 400), items, cart) is None


def test_model_written_questions_are_checked(items):
    assert grounded_question("Which dosa did you mean?", items) == "Which dosa did you mean?"
    assert grounded_question("I've added it. Anything else?", items) is None
    assert grounded_question("That's ₹120, shall I add it?", items) is None
    assert grounded_question("Sure thing", items) is None


@pytest.mark.parametrize("original, english, problem", [
    ("இரண்டு மசாலா தோசை", "One masala dosa", "quantities"),
    ("காபி வேண்டாம்", "Coffee please", "negation"),
    ("ಎರಡು ಮಸಾಲೆ ದೋಸೆ", "Two plain dosas", "dishes"),
    ("രണ്ട് ദോശ", "Two dosas, extra spicy", "preparation"),
    ("do masala dosa aur ek chai", "Three masala dosas and a chai", "quantities"),
])
def test_translation_check_catches_changed_meaning(items, original, english, problem):
    ok, problems = verify_gloss(original, english, items, "ta-IN")
    assert not ok and problem in problems


@pytest.mark.parametrize("original, english", [
    ("இரண்டு மசாலா தோசை வேண்டும்", "I want two masala dosas"),
    ("രണ്ട് ഫിൽട്ടർ കോഫി", "Two filter coffees"),
    ("రెండు ఇడ్లీ, కారం లేకుండా", "Two idli, not spicy"),
    ("ek filter coffee aur do idli", "One filter coffee and two idli"),
])
def test_translation_check_accepts_faithful_renderings(items, original, english):
    assert verify_gloss(original, english, items, "ta-IN") == (True, [])


def test_consult_reasons_are_narrow():
    common = dict(language="en-IN", semantic=None, semantic_only=False, unfamiliar=False, misunderstood=False,
                  recommend_words=3, mixed=False, review_pending=False)
    assert reasons("selective", native=True, intent="ADD_ITEM", **common) == []
    assert reasons("off", native=False, intent="UNKNOWN_INTENT", **common) == []
    assert reasons("selective", native=True, intent="UNKNOWN_INTENT", **common) == ["not_understood"]
    assert reasons("selective", native=False, intent="UNKNOWN_INTENT", **common) == ["cloud_language"]
    assert reasons("selective", native=True, intent="UNKNOWN_INTENT", **{**common, "review_pending": True}) == []
    long = {**common, "recommend_words": 12}
    assert reasons("selective", native=True, intent="RECOMMEND_FOOD", **long) == []
    assert reasons("enhanced", native=True, intent="RECOMMEND_FOOD", **long) == ["model_first"]
    assert reasons("enhanced", native=True, intent="ADD_ITEM", **{**common, "review_pending": True}) == []


# --------------------------------------------------------------------------- the advisor in real conversations

def test_nothing_is_sent_when_local_understanding_is_sure(hosted, chat):
    assert lines(hosted("two masala dosa please")) == [("masala-dosa", 2, "")]
    hosted("what do you have")
    assert chat.requests == []


def test_a_wrong_model_add_never_changes_the_cart(hosted, chat):
    said = "my mate reckons the masala dosa here slaps"
    chat.script[said] = advice("My friend says the masala dosa here is great", "ADD",
                               actions=[act("add", "masala-dosa", 1)], dishes=["masala-dosa"])
    result = hosted(said)
    assert lines(result) == [] and chat.requests
    assert "?" in result["assistant_message"]  # At most a question; nothing was added.


def test_unfamiliar_phrasing_becomes_a_read_back_question(hosted, chat):
    said = "chuck a couple of those crispy south indian crepes my way"
    chat.script[said] = advice("Add two masala dosas", "ADD", actions=[act("add", "masala-dosa", 2)],
                               dishes=["masala-dosa"])
    result = hosted(said)
    assert lines(result) == [] and result["assistant_message"].startswith("Shall I add")
    assert lines(hosted("yes")) == [("masala-dosa", 2, "")]


def test_model_negation_is_never_an_order(hosted, chat):
    said = "honestly coffee is the last thing i fancy"
    chat.script[said] = advice("I do not want coffee", "NONE", negated=["filter-coffee"], mention_only=True)
    result = hosted(said)
    assert lines(result) == [] and "coffee" in result["assistant_message"].lower()


def test_dont_bring_never_removes_unrelated_items(hosted, chat):
    hosted("one idli and one filter coffee")
    said = "skip the brew mate"
    chat.script[said] = advice("Don't bring the coffee", "REMOVE", negated=["filter-coffee"],
                               actions=[act("remove", "idli")])
    result = hosted(said)
    assert lines(result) == [("filter-coffee", 1, ""), ("idli", 1, "")]  # Asked, nothing removed.


def test_hosted_recommendation_uses_the_grounded_engine(hosted, chat):
    said = "peckish but posh, what would you put in front of me"
    chat.script[said] = advice("I'm a little hungry and want something nice", "RECOMMEND",
                               preferences={"portion": "light"})
    result = hosted(said)
    assert result["intent"] == "RECOMMEND_FOOD" and lines(result) == []
    assert "₹" not in result["assistant_message"] or "under" in said
    assert result["diagnostics"]["advisory"]["outcome"] == "RECOMMEND_FOOD"


def test_failures_fall_back_to_local_without_pretending(tmp_path):
    for status in (429, 401, 402, 500, "timeout"):
        chat = Chat(status=status)
        settings = replace(Settings(), database=tmp_path / f"f{status}.db", frontend=tmp_path / "dist",
                           provider="disabled", sarvam_key=KEY, intelligence="selective", sarvam_budget_rupees=5)
        advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "selective")
        with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
            sid = client.post("/api/v1/sessions", json={"table_number": 1}).json()["session_id"]
            reply = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": "blorp zing wham"})
            assert reply.status_code == 200 and reply.json()["cart"]["items"] == []
            assert len(chat.requests) <= 2  # At most one retry, never a loop.


@pytest.mark.parametrize("content", ["", "not json", "[1, 2]", '{"intent": "ADD"}', "```json\n{}\n```"])
def test_malformed_model_output_is_ignored(tmp_path, content):
    chat = Chat(script={"blorp zing wham": content})
    settings = replace(Settings(), database=tmp_path / "m.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="selective", sarvam_budget_rupees=5)
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "selective")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 1}).json()["session_id"]
        reply = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": "blorp zing wham"})
        assert reply.status_code == 200 and reply.json()["cart"]["items"] == []
    assert advisor.last_error in {"empty_response", "malformed_output", "invalid_schema"}


def test_chat_spend_is_recorded_from_usage(hosted, chat):
    hosted("blorp zing wham")
    with connection(hosted.settings.database) as db:
        row = db.execute("SELECT SUM(units), SUM(cost_millipaise) FROM provider_usage WHERE service='chat'").fetchone()
    assert row[0] == 1 and row[1] == round(900 * 1.0 + 120 * 2.5) + 1


def test_the_request_is_minimal_and_carries_no_secrets(hosted, chat):
    hosted("one idli")
    hosted("blorp zing wham")
    body = chat.requests[0]
    text = json.dumps(body, ensure_ascii=False)
    assert KEY not in text and "password" not in text
    facts = json.loads(body["messages"][1]["content"])
    data = body["messages"][1]["content"].lower()
    assert hosted.sid not in data and "table" not in data and "staff" not in data and "order_number" not in data
    assert set(facts) == {"customer_said", "session_language", "restaurant_time", "cart", "recent_conversation",
                          "recently_suggested", "dishes_in_focus", "known_preferences", "menu_columns", "menu"}
    assert facts["cart"] == [{"item": "idli", "quantity": 1, "preparation": ""}]
    assert all(len(row) == len(facts["menu_columns"]) for row in facts["menu"])
    assert not any("description" in str(cell).lower() for row in facts["menu"] for cell in row)
    assert body["model"] == "sarvam-105b-conversations" and body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}  # Validated by DineFlow, not trusted.


def test_a_retried_turn_is_not_charged_twice(hosted, chat):
    advisor_calls = len(chat.requests)
    hosted("blorp zing wham")
    first = len(chat.requests)
    hosted.client.post("/api/v1/conversations/message", json={"session_id": hosted.sid, "text": "blorp zing wham"})
    assert first - advisor_calls == 1 and len(chat.requests) == first


# --------------------------------------------------------------------------- cloud-assisted languages

def test_tamil_order_through_the_verified_english_form(hosted, chat):
    said = "இரண்டு மசாலா தோசை வேண்டும்"
    chat.script[said] = advice("I want two masala dosas", "ADD", language="ta-IN",
                               actions=[act("add", "masala-dosa", 2)], dishes=["masala-dosa"])
    chat.replies["I've added 2 × Masala Dosa. Your total is ₹360."] = "2 மசாலா தோசை சேர்த்துவிட்டேன். மொத்தம் ₹360."
    result = hosted(said)
    assert lines(result) == [("masala-dosa", 2, "")]
    assert result["language"] == "ta-IN" and result["understood_as"] == "I want two masala dosas"
    if result["localized"]:
        assert "மசாலா" in result["assistant_message"] and "×" not in result["assistant_message"]
    else:
        assert result["assistant_message"].isascii() or "₹" in result["assistant_message"]


def test_cloud_language_translation_that_changes_quantity_cannot_act(hosted, chat):
    said = "இரண்டு மசாலா தோசை"
    chat.script[said] = advice("Five masala dosas", "ADD", language="ta-IN", actions=[act("add", "masala-dosa", 5)])
    result = hosted(said)
    assert lines(result) == []  # The rendering failed the check: at most a read-back question.


def test_cloud_language_negation_is_kept(hosted, chat):
    said = "காபி வேண்டாம்"
    chat.script[said] = advice("No coffee", "NONE", language="ta-IN", negated=["filter-coffee"])
    assert lines(hosted(said)) == []


def test_cloud_language_can_never_confirm_an_order(hosted, chat):
    said = "ரெண்டு இட்லி"
    chat.script[said] = advice("Two idli", "ADD", language="ta-IN", actions=[act("add", "idli", 2)])
    assert lines(hosted(said)) == [("idli", 2, "")]
    hosted("confirm my order", "en-IN")  # The review exists...
    said = "ஆமாம், ஆர்டர் உறுதி செய்யுங்கள்"
    chat.script[said] = advice("Yes, confirm the order", "PLACE_ORDER", language="ta-IN")
    result = hosted(said)
    assert result.get("order") is None and result["cart"]["items"]  # ...and only a deliberate action can place it.


def test_cloud_language_without_the_provider_says_so(tmp_path):
    settings = replace(Settings(), database=tmp_path / "n.db", frontend=tmp_path / "dist", provider="disabled",
                       languages="en-IN,hi-IN,kn-IN,ta-IN")
    with TestClient(create_app(settings, clock=lambda: None)) as client:
        sid = client.post("/api/v1/sessions", json={"table_number": 2}).json()["session_id"]
        assert "ta-IN" not in client.get("/api/v1/capabilities").json()["languages"]
        reply = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": "இரண்டு இட்லி"}).json()
    assert reply["cart"]["items"] == []


def test_switching_languages_keeps_the_cart(hosted, chat):
    hosted("one filter coffee", "en-IN")
    said = "ஒரு இட்லி"
    chat.script[said] = advice("One idli", "ADD", language="ta-IN", actions=[act("add", "idli", 1)])
    hosted(said)
    result = hosted("दो मसाला डोसा")
    assert lines(result) == [("filter-coffee", 1, ""), ("idli", 1, ""), ("masala-dosa", 2, "")]
    assert result["language"] == "hi-IN"


def test_no_action_turns_get_natural_replies(hosted, chat):
    chat.script["blah my friend reckons the dosa slaps"] = advice("My friend says the dosa is great", "NONE",
                                                                   mention_only=True)
    assert "order it" in hosted("blah my friend reckons the dosa slaps")["assistant_message"]
    chat.script["nah all good for the moment ta"] = advice("Nothing else for now", "NONE", mention_only=True)
    assert "anything else" in hosted("nah all good for the moment ta")["assistant_message"]


def test_read_back_says_how_the_dish_is_made(hosted, chat):
    said = "chuck in a chai minus the sweet stuff"
    chat.script[said] = advice("One masala chai without sugar", "ADD", actions=[act("add", "masala-chai", 1, "no_sugar")])
    assert "no sugar" in hosted(said)["assistant_message"].lower()


def test_unverified_cloud_rendering_can_only_ask(hosted, chat):
    said = "రెండు ఇడ్లీ కావాలి"
    chat.script[said] = advice("I want an idli", "ADD", language="te-IN", actions=[act("add", "idli", 1)])
    result = hosted(said)
    assert lines(result) == []  # The rendering dropped "two": nothing changes on its word, or on the raw Telugu.


def test_plural_renderings_still_verify(items):
    assert verify_gloss("రెండు ఇడ్లీ కావాలి", "I want two idlis", items, "te-IN") == (True, [])


# --------------------------------------------------------------------------- enhanced profile: model-first, verified

@pytest.fixture
def enhanced(tmp_path, chat):
    settings = replace(Settings(), database=tmp_path / "e.db", frontend=tmp_path / "dist", provider="disabled",
                       max_mb=1, spoken_dispatch="hold", dispatch_hold_seconds=0, sarvam_key=KEY,
                       intelligence="enhanced", sarvam_budget_rupees=5, natural_replies=True,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 8}).json()["session_id"]

        def say(text, lang="auto"):
            response = client.post("/api/v1/conversations/message",
                                   json={"session_id": sid, "text": text, "language": lang, "diagnostics": True})
            assert response.status_code == 200, response.text
            return response.json()
        say.client = client
        yield say


def test_enhanced_understands_unfamiliar_phrasing_it_can_corroborate(enhanced, chat):
    said = "sort me out with a couple of them crispy masala ones yeah"
    chat.script[said] = advice("Two masala dosas", "ADD", dishes=["masala-dosa"],
                               actions=[act("add", "masala-dosa", 2)])
    assert lines(enhanced(said)) == [("masala-dosa", 2, "")]


def test_enhanced_model_cannot_invent_a_quantity(enhanced, chat):
    said = "lemme grab a masala dosa"
    chat.script[said] = advice("Three masala dosas", "ADD", actions=[act("add", "masala-dosa", 3)])
    assert ("masala-dosa", 3, "") not in lines(enhanced(said))


def test_enhanced_model_cannot_add_a_dish_never_mentioned(enhanced, chat):
    said = "honestly I'm starving mate"
    chat.script[said] = advice("I am very hungry", "ADD", actions=[act("add", "chicken-biryani", 1)])
    assert lines(enhanced(said)) == []


def test_enhanced_model_cannot_add_a_refused_dish(enhanced, chat):
    said = "no filter coffee for me cheers, just the chai"
    chat.script[said] = advice("No coffee, just chai", "ADD", negated=["filter-coffee"],
                               actions=[act("add", "filter-coffee", 1), act("add", "masala-chai", 1)])
    assert "filter-coffee" not in {key for key, *_ in lines(enhanced(said))}


def test_enhanced_model_never_places_an_order(enhanced, chat):
    enhanced("one idli")
    said = "righto fire that through to the kitchen"
    chat.script[said] = advice("Place the order", "PLACE_ORDER")
    result = enhanced(said)
    assert not result.get("order") and lines(result) == [("idli", 1, "")]


def test_transactional_acknowledgements_are_never_reworded(enhanced, chat):
    # Owner's rule after the live check (2026-12-12): a reworded "added 1 × Masala Dosa ... 2 × Chicken Biryani" said
    # "added two masala dosas". A cart change is acknowledged with the verified template, read from the committed cart.
    said = "could I have a plain dosa please"
    english = "Done — added 1 × Plain Dosa. Your total is now ₹90."
    chat.script[said] = advice("One plain dosa", "ADD", actions=[act("add", "plain-dosa", 1)])
    chat.replies[english] = "Sure thing — 1 plain dosa coming up, that's ₹90 so far."
    result = enhanced(said)
    assert result["assistant_message"] == english and not result.get("localized")
    said = "and one more plain dosa"
    english = "Done — added 1 × Plain Dosa. You now have 2 × Plain Dosa. Your total is now ₹180."
    chat.script[said] = advice("One more plain dosa", "ADD", actions=[act("add", "plain-dosa", 1)])
    chat.replies[english] = "Lovely, 2 plain dosas added and a free gulab jamun! ₹180 total."
    assert enhanced(said)["assistant_message"] == english
    assert not any("Rewrite the waiter" in r["messages"][0]["content"] for r in chat.requests)  # Never even asked.


def test_natural_reply_is_used_only_when_it_keeps_the_facts(items):
    from app.intelligence import localization_problem
    english = "Done — added 1 × Masala Dosa, 1 × Medu Vada and 2 × Chicken Biryani. Your total is now ₹685."
    # The live failure: every number is in the reply, but "two" was moved to the masala dosa.
    wrong = "Got it — I've added two masala dosas, one medu vada and two chicken biryanis. Your total is ₹685."
    assert localization_problem(english, wrong, items, ["masala-dosa", "medu-vada", "chicken-biryani"], "en-IN") \
        == "quantity_binding:masala-dosa=2"
    right = "Got it — one masala dosa, one medu vada and two chicken biryanis. That's ₹685 so far."
    assert localization_problem(english, right, items, ["masala-dosa", "medu-vada", "chicken-biryani"], "en-IN") is None
    extra = "Lovely, 1 masala dosa, 1 medu vada, 2 chicken biryani and a free gulab jamun! ₹685."
    assert localization_problem(english, extra, items, ["masala-dosa", "medu-vada", "chicken-biryani"],
                                "en-IN").startswith("extra_dish")


def test_cloud_language_when_the_model_is_unavailable_says_so_in_english(tmp_path):
    chat = Chat(status=500)
    settings = replace(Settings(), database=tmp_path / "u.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="selective", sarvam_budget_rupees=5,
                       languages="en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "selective")
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
        result = client.post("/api/v1/conversations/message",
                             json={"session_id": sid, "text": "రెండు ఇడ్లీ కావాలి", "language": "auto"}).json()
    assert "Telugu" in result["assistant_message"] and result["cart"]["items"] == []


def total(op, item, quantity, after, preparation=""):
    return {**act(op, item, quantity, preparation), "total_after": after}


def test_the_model_s_own_total_turns_add_into_set(enhanced, chat):
    enhanced("one chicken tikka")
    said = "yeah do a pair of the tikka actually"
    chat.script[said] = advice("Make the tikka two", "CHANGE_QTY", actions=[total("add", "chicken-tikka", 2, 2)])
    assert lines(enhanced(said)) == [("chicken-tikka", 2, "")]


def test_a_model_s_wrong_arithmetic_yields_to_the_words(enhanced, chat):
    # The words say "two more"; the model's own total (5) is wrong. DineFlow does the arithmetic: 1 + 2 = 3.
    enhanced("one idli")
    said = "idli, two more of em"
    chat.script[said] = advice("Two more idlis", "ADD", actions=[total("add", "idli", 2, 5)])
    assert lines(enhanced(said)) == [("idli", 3, "")]


def test_a_self_contradicting_reading_without_a_cue_is_only_read_back(enhanced, chat):
    enhanced("one idli")
    said = "idli, two of em"  # More, or the total? Nothing in the words says which, and the model contradicts itself.
    chat.script[said] = advice("Two idlis", "ADD", actions=[total("add", "idli", 2, 5)])
    result = enhanced(said)
    assert lines(result) == [("idli", 1, "")] and "You'd then have 3 × Idli" in result["assistant_message"]


def test_an_invented_preparation_is_read_back_not_added(enhanced, chat):
    said = "one rava dosa thanks"
    chat.script[said] = advice("One rava dosa", "ADD", actions=[total("add", "rava-dosa", 1, 1, "mild")])
    assert lines(enhanced(said)) == []


def test_refusing_an_ingredient_is_not_refusing_the_dish(enhanced, chat):
    said = "a filter coffee, no sugar in it"
    chat.script[said] = advice("A filter coffee, no sugar", "ADD",
                               actions=[total("add", "filter-coffee", 1, 1, "no_sugar")])
    assert lines(enhanced(said)) == [("filter-coffee", 1, "no_sugar")]


def test_contextual_quantity_on_the_dish_in_focus(enhanced, chat):
    enhanced("two masala dosa")
    said = "hmm one should do"
    chat.script[said] = advice("One is enough", "CHANGE_QTY", actions=[total("set", "masala-dosa", 1, 1)])
    assert lines(enhanced(said)) == [("masala-dosa", 1, "")]


def test_grounded_model_reply_for_a_complaint(enhanced, chat):
    said = "the vada was proper greasy last time ngl"
    chat.script[said] = advice("The vada was very oily last time", "NONE", mention_only=True, dishes=["medu-vada"],
                               reply="Sorry to hear that. I'll pass it on to the kitchen.")
    result = enhanced(said)
    # DineFlow tells the kitchen nothing, so the promise is dropped and only the true part is said (Round 4 audit).
    assert result["assistant_message"] == "Sorry to hear that." and lines(result) == []


@pytest.mark.parametrize("reply", ["Sure, I've added a vada for you.", "The vada is just ₹45 today!",
                                   "Try our Chicken Biryani instead."])
def test_ungrounded_model_replies_are_never_shown(enhanced, chat, reply):
    said = "vada wasn't great last time tbh"
    chat.script[said] = advice("The vada was not great last time", "NONE", mention_only=True, dishes=["medu-vada"],
                               reply=reply)
    result = enhanced(said)
    assert result["assistant_message"] != reply and lines(result) == []


def test_review_reads_the_order_back_and_never_places_it(enhanced, chat):
    enhanced("one lime soda")
    said = "think that's us, run it by me"
    chat.script[said] = advice("That's all, tell me the order", "REVIEW")
    result = enhanced(said)
    assert result["intent"] == "REQUEST_CONFIRMATION" and not result.get("order")


def test_more_of_an_ordered_dish_needs_the_rendering_to_say_more(enhanced, chat):
    enhanced("two masala chai")
    said = "same again for the table"
    chat.script[said] = advice("Same again for the table", "ADD", actions=[total("add", "masala-chai", 1, 3)])
    assert lines(enhanced(said)) == [("masala-chai", 2, "")]  # Read back, not guessed.
    said = "chuck in another chai"
    chat.script[said] = advice("Add another chai", "ADD", actions=[total("add", "masala-chai", 1, 3)])
    assert lines(enhanced(said)) == [("masala-chai", 3, "")]


@pytest.mark.parametrize("rendered, ok", [("ভেজ বিরিয়ানিটা যোগ করে দিলাম। এখন বিল ₹170।", True),
                                          ("ভেজ বিরিয়ানি যোগ হলো, বিল ১৭০ টাকা।", True),
                                          ("৩টা ভেজ বিরিয়ানি, বিল ₹170।", False),
                                          ("ভেজ বিরিয়ানি যোগ করলাম।", False)])
def test_numbers_are_compared_by_value(rendered, ok):
    from app.intelligence import same_numbers
    assert same_numbers("Done — added 1 × Veg Biryani. Your total is now ₹170.", rendered) is ok


def test_marathi_in_devanagari_is_not_treated_as_hindi(tmp_path, chat):
    settings = replace(Settings(), database=tmp_path / "m.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5, natural_replies=False,
                       languages="en-IN,hi-IN,kn-IN,mr-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    said = "मला दोन इडली हव्या"
    chat.script[said] = advice("I want two idlis", "ADD", language="mr-IN", actions=[total("add", "idli", 2, 2)])
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        result = client.post("/api/v1/conversations/message",
                             json={"session_id": sid, "text": said, "language": "auto"}).json()
    assert result["language"] == "mr-IN" and lines(result) == [("idli", 2, "")]


def test_an_uncounted_preparation_change_is_bounded_by_the_count_said(enhanced, chat):
    enhanced("two masala chai")
    said = "one of those chais minus the sugar"
    chat.script[said] = advice("No sugar in one of the chais", "MODIFY",
                               actions=[total("modify", "masala-chai", None, 2, "no_sugar")])
    assert lines(enhanced(said)) == [("masala-chai", 1, ""), ("masala-chai", 1, "no_sugar")]


def test_one_of_several_with_two_counts_follows_the_words_not_the_model(enhanced, chat):
    # The model would change both chais; the customer's words ("one of the two") change one. The model's unbounded
    # op is never applied, and the deterministic reading of the same dish decides the count.
    enhanced("two masala chai")
    said = "दो में से एक में चीनी नहीं"
    chat.script[said] = advice("No sugar in one of the two", "MODIFY",
                               actions=[total("modify", "masala-chai", None, 2, "no_sugar")])
    assert lines(enhanced(said)) == [("masala-chai", 1, ""), ("masala-chai", 1, "no_sugar")]


def test_a_short_same_script_turn_keeps_the_conversation_language(tmp_path, chat):
    settings = replace(Settings(), database=tmp_path / "s.db", frontend=tmp_path / "dist", provider="disabled",
                       sarvam_key=KEY, intelligence="enhanced", sarvam_budget_rupees=5, natural_replies=False,
                       languages="en-IN,hi-IN,kn-IN,mr-IN")
    advisor = Advisor(SarvamClient(settings, transport=httpx.MockTransport(chat)), "enhanced")
    first, second = "मला एक फिल्टर कॉफी हवी आहे", "आणि दोन इडली"
    chat.script[first] = advice("I want one filter coffee", "ADD", language="mr-IN",
                                actions=[total("add", "filter-coffee", 1, 1)])
    chat.script[second] = advice("And two idli", "ADD", language="hi-IN", actions=[total("add", "idli", 2, 2)])
    with TestClient(create_app(settings, clock=lambda: None, advisor=advisor)) as client:
        authorize(client, settings)
        sid = client.post("/api/v1/sessions", json={"table_number": 4}).json()["session_id"]
        say = lambda text: client.post("/api/v1/conversations/message",
                                       json={"session_id": sid, "text": text, "language": "auto"}).json()
        assert say(first)["language"] == "mr-IN"
        result = say(second)
    assert result["language"] == "mr-IN" and lines(result) == [("filter-coffee", 1, ""), ("idli", 2, "")]
