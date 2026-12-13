"""Final human-testing fixes (docs/FINAL_FIXES.md): clearing the cart, acknowledgements grounded in committed results,
the Bulbul v3 regional voice and the audio actually delivered for playback."""
import asyncio
import base64
import json
import sqlite3
from dataclasses import replace

import httpx
import pytest

from app import conversation
from app.config import Settings
from app.intelligence import CLAIMS, grounded_reply, same_outcome
from app.sarvam import TTS_LOCALES, TTS_MILLIPAISE_PER_CHAR, CloudAssistedSynthesis, tts_voice
from app.synthesis import CachedSynthesis
from app.understanding import clear_request, normalize
from test_intelligence import Chat, act, advice, enhanced  # noqa: F401  (fixture)

SUCCESS = "Sure, I've cleared your cart."


@pytest.fixture
def chat():
    return Chat()


def lines(result):
    return sorted((l["item_id"], l["quantity"], l["instruction"]) for l in result["cart"]["items"])


def place(send):
    send("Add one idli")
    send("Confirm my order")
    order = send("Yes, confirm")["order"]
    assert order and order["status"] == "NEW"
    return order


# --------------------------------------------------------------------------- understanding (general, not phrase lists)

@pytest.mark.parametrize("said", [
    "clear my cart", "Can you clear my cart?", "remove everything", "empty my basket", "let's start over",
    "cancel everything in my cart", "could you wipe the whole order", "get rid of everything please", "remove all",
    "kindly empty the tray", "scrap all of it", "start again", "कार्ट खाली करो", "सब हटा दो", "फिर से शुरू करते हैं",
    "ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಿ", "ಎಲ್ಲಾ ತೆಗೆದುಹಾಕಿ", "cart khali karo"])
def test_clear_requests_are_read_compositionally(said):
    assert clear_request(normalize(said)) == "clear"


@pytest.mark.parametrize("said", ["don't clear my cart", "do not remove everything", "no, don't start over",
                                  "सब मत हटाओ", "ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಬೇಡಿ"])
def test_negated_clear_requests_are_never_clears(said):
    assert clear_request(normalize(said)) == "negated"


@pytest.mark.parametrize("said", ["is my cart empty?", "remove everything except the coffee", "cancel my order",
                                  "cancel the whole order", "remove one from my cart", "take it off the cart",
                                  "I don't want anything else", "show my cart", "add everything to my cart",
                                  "कार्ट खाली है क्या"])
def test_near_misses_are_not_clears(said):
    assert clear_request(normalize(said)) is None


# --------------------------------------------------------------------------- clearing the cart (offline profile)

def test_clearing_empties_the_cart_atomically_and_persists(client, sid, send):
    send("two masala dosa and one filter coffee")
    result = send("Could you empty my basket?")
    assert result["intent"] == "CLEAR_CART" and result["assistant_message"] == SUCCESS
    assert result["cart"]["items"] == [] and result["cart"]["total_paise"] == 0
    stored = client.get(f"/api/v1/sessions/{sid}/cart").json()  # What the frontend re-reads.
    assert stored["items"] == [] and stored["total_paise"] == 0 and not stored["requires_confirmation"]
    assert result["conversation_state"] == "BROWSING"
    assert lines(send("one idli")) == [("idli", 1, "")]  # The session continues normally.


def test_clearing_an_empty_cart_claims_nothing(send):
    result = send("clear my cart")
    assert result["assistant_message"] != SUCCESS and "already empty" in result["assistant_message"]


def test_clearing_removes_customized_lines_and_their_preparations(send):
    send("one masala dosa less spicy")
    send("two filter coffee without sugar")
    assert {l[2] for l in lines(send("what's in my cart"))} == {"mild", "no_sugar"}
    result = send("remove everything")
    assert result["cart"]["items"] == [] and result["assistant_message"] == SUCCESS
    assert lines(send("one masala dosa")) == [("masala-dosa", 1, "")]  # No preparation survives the clear.


def test_clearing_during_a_review_withdraws_the_confirmation(client, send):
    send("one idli")
    review = send("confirm my order")
    assert review["cart"]["requires_confirmation"]
    result = send("let's start over")
    assert result["assistant_message"] == SUCCESS and not result["cart"]["requires_confirmation"]
    assert not send("Yes, confirm").get("order") and client.get("/api/v1/orders").json() == []


def test_clearing_never_touches_a_placed_order(client, send):
    order = place(send)
    send("one plain dosa")
    assert send("cancel everything in my cart")["assistant_message"] == SUCCESS
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"
    again = send("clear everything")  # Empty cart now: says so, and points to the separate cancellation.
    assert "already empty" in again["assistant_message"] and "cancel my order" in again["assistant_message"]
    assert client.get(f"/api/v1/orders/{order['id']}").json()["status"] == "NEW"


def test_clearing_drops_stale_references(send):
    send("one masala dosa")
    send("clear my cart")
    result = send("one more")  # "One more" of a dish that is no longer in the cart must not quietly add it.
    assert result["cart"]["items"] == [] and "which dish" in result["assistant_message"].lower()


def test_clearing_drops_an_open_question(send):
    send("one coffee")
    asked = send("add a dosa")
    assert asked["conversation_state"] == "CLARIFICATION_REQUIRED"
    cleared = send("clear my cart")
    assert cleared["assistant_message"] == SUCCESS and cleared["conversation_state"] == "BROWSING"
    assert lines(send("the first one")) == []  # The dropped "which dosa?" question is not answered later.


@pytest.mark.parametrize("said, lang", [("कार्ट खाली करो", "hi-IN"), ("सब हटा दो", "hi-IN"), ("ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಿ", "kn-IN"),
                                        ("ಎಲ್ಲಾ ತೆಗೆದುಹಾಕಿ", "kn-IN")])
def test_clearing_in_native_languages(send, said, lang):
    send("two masala dosa", "en-IN")
    result = send(said, lang)
    assert result["intent"] == "CLEAR_CART" and result["cart"]["items"] == []


@pytest.mark.parametrize("said", ["don't clear my cart", "do not remove everything"])
def test_negated_clear_keeps_everything(send, said):
    send("two masala dosa")
    result = send(said)
    assert lines(result) == [("masala-dosa", 2, "")] and "won't clear" in result["assistant_message"]


def test_refusing_everything_is_asked_back_then_cleared(send):
    send("two masala dosa and one filter coffee")
    asked = send("I don't want any of these")
    assert len(asked["cart"]["items"]) == 2 and "Shall I clear your whole cart?" in asked["assistant_message"]
    assert send("yes")["assistant_message"] == SUCCESS


def test_a_stale_clear_question_is_never_executed(send):
    send("one masala dosa")
    send("I don't want any of these")
    send("one idli")  # The cart changed after the question.
    result = send("yes")
    assert result["cart"]["items"] and result["assistant_message"] != SUCCESS


def test_clearing_is_isolated_to_the_session(client, send):
    other = client.post("/api/v1/sessions", json={"table_number": 9}).json()["session_id"]
    client.post("/api/v1/conversations/message", json={"session_id": other, "text": "one idli", "language": "en-IN"})
    send("one masala dosa")
    send("clear my cart")
    assert client.get(f"/api/v1/sessions/{other}/cart").json()["items"]


def test_a_failed_clear_never_says_it_succeeded(send, monkeypatch):
    send("two masala dosa")

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(conversation, "invalidate", locked)
    result = send("clear my cart")
    assert result["assistant_message"] != SUCCESS and "couldn't clear" in result["assistant_message"]
    assert lines(result) == [("masala-dosa", 2, "")]  # Rolled back: the real cart is preserved.


# --------------------------------------------------------------------------- enhanced profile: the model cannot fake it

@pytest.mark.parametrize("said", ["clear my cart", "Can you clear my cart?", "empty my basket", "let's start over",
                                  "cancel everything in my cart"])
def test_enhanced_clears_even_when_the_model_only_talks_about_it(enhanced, chat, said):
    enhanced("two masala dosa and one filter coffee")
    chat.script[said] = advice("Clear my cart", "NONE", reply="Sure, I'm clearing your cart now.")
    result = enhanced(said)
    assert result["cart"]["items"] == [] and result["assistant_message"] == SUCCESS


def test_enhanced_model_reading_of_an_unfamiliar_clear_is_asked_back(enhanced, chat):
    enhanced("two masala dosa")
    said = "bin the lot mate, fresh slate"
    chat.script[said] = advice("Clear everything from my order", "CLEAR")
    asked = enhanced(said)
    assert lines(asked) == [("masala-dosa", 2, "")] and "Shall I clear your whole cart?" in asked["assistant_message"]
    chat.script["yeah go on"] = advice("Yes", "NONE")
    assert enhanced("yeah go on")["assistant_message"] == SUCCESS


@pytest.mark.parametrize("fabricated", ["Sure, I'm clearing your cart now.", "Done! I've added a masala dosa for you.",
                                        "I'll remove that for you.", "Your order has been placed.",
                                        "A waiter is on the way.", "Okay, cancelled it."])
def test_enhanced_model_replies_never_claim_an_action(enhanced, chat, fabricated):
    enhanced("two masala dosa")
    said = "hmm ok whatever then"
    chat.script[said] = advice("Okay, whatever", "NONE", reply=fabricated)
    result = enhanced(said)
    assert lines(result) == [("masala-dosa", 2, "")] and not CLAIMS.search(result["assistant_message"])


def test_enhanced_cloud_language_clear(enhanced, chat):
    enhanced("two masala dosa", "en-IN")
    said = "എന്റെ കാർട്ട് ക്ലിയർ ചെയ്യൂ"
    chat.script[said] = advice("Clear my cart", "CLEAR", language="ml-IN")
    result = enhanced(said, "ml-IN")
    assert result["cart"]["items"] == [] and result["intent"] == "CLEAR_CART"


def test_enhanced_negated_clear_keeps_the_cart(enhanced, chat):
    enhanced("two masala dosa")
    said = "no no don't clear my cart"
    chat.script[said] = advice("Don't clear my cart", "NONE", reply="Okay, clearing it.")
    result = enhanced(said)
    assert lines(result) == [("masala-dosa", 2, "")] and "won't clear" in result["assistant_message"]


def test_model_reply_keeps_only_the_sentences_that_claim_nothing():
    insight = type("I", (), {"dishes": [], "negated": []})()
    assert grounded_reply("Sorry to hear that. I've told the kitchen.", insight, {}, "en-IN", set()) == "Sorry to hear that."
    assert grounded_reply("I'm clearing your cart now.", insight, {}, "en-IN", set()) is None


@pytest.mark.parametrize("english, rewrite, ok", [
    ("Your cart is already empty. What would you like to order?", "All cleared! What would you like?", False),
    ("Sorry, I couldn't clear your cart just now, so it is unchanged.", "Done, your cart is clear now.", False),
    ("Sorry, Masala Dosa isn't available right now.", "Masala Dosa is ready for you!", False),
    ("I've added 1 × Idli. Your total is now ₹60.", "Lovely, 1 idli added — that's ₹60 so far.", True),
    ("What would you like to order?", "What can I get you?", True),
])
def test_reworded_replies_keep_what_actually_happened(english, rewrite, ok):
    assert same_outcome(english, rewrite, "en-IN") is ok


# --------------------------------------------------------------------------- regional voice: Bulbul v3

REGIONAL = ("hi-IN", "kn-IN", "ml-IN", "ta-IN", "te-IN", "gu-IN", "mr-IN", "bn-IN", "pa-IN", "od-IN")


def test_bulbul_v3_with_the_approved_speaker_is_the_default():
    base = replace(Settings(), sarvam_tts_model="bulbul:v3", sarvam_tts_speaker="")
    assert tts_voice(base) == ("bulbul:v3", "shubh")
    assert tts_voice(replace(base, sarvam_tts_model="")) == ("bulbul:v3", "shubh")
    assert tts_voice(replace(base, sarvam_tts_model="bulbul:v9")) == ("bulbul:v3", "shubh")  # Never v4 by accident.
    assert tts_voice(replace(base, sarvam_tts_speaker="shubh_enhi_ads")) == ("bulbul:v3", "shubh")  # v4 name on v3.
    assert tts_voice(replace(base, sarvam_tts_speaker="Kavya")) == ("bulbul:v3", "kavya")
    assert tts_voice(replace(base, sarvam_tts_model="bulbul:v4-flash")) == ("bulbul:v4-flash", "shubh_enhi_ads")
    assert TTS_MILLIPAISE_PER_CHAR["bulbul:v3"] == 300  # ₹3 per 1,000 characters (₹30 per 10K), Dec 2026 list price.


def test_profiles_default_to_bulbul_v3(monkeypatch):
    import importlib
    import app.config as config
    monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)
    try:
        for profile in ("local", "balanced", "enhanced"):
            monkeypatch.setenv("DINEFLOW_PROFILE", profile)
            assert importlib.reload(config).Settings().sarvam_tts_model == "bulbul:v3"
    finally:
        monkeypatch.delenv("DINEFLOW_PROFILE")
        importlib.reload(config)


class Local:
    def __init__(self):
        self.calls = []

    def capability(self):
        return {"provider": "piper", "locales": ["en-IN"]}

    def identity(self, language):
        return {"provider": "piper", "model": "en_GB-alba-medium", "voice": "alba"} if language == "en-IN" else \
            {"provider": "espeak-ng", "model": f"espeak-ng:{language}", "voice": language}

    async def speak(self, text, language, fallback_reason=None):
        self.calls.append(language)
        return b"RIFF-local", {**self.identity(language), "language": language, "fallback_reason": fallback_reason}

    async def render(self, text, language):
        return (await self.speak(text, language))[0]


@pytest.mark.parametrize("english_voice", ["", "alba"])
def test_every_language_uses_bulbul_v3_shubh_and_alba_is_the_english_option(tmp_path, english_voice):
    """Final voice round: English defaults to the same Bulbul v3 "shubh" voice (sent as en-IN); SARVAM_ENGLISH_VOICE=alba
    keeps English on the local Piper Alba voice. Regional languages are Bulbul v3 "shubh" either way."""
    from app.database import initialize
    from app.sarvam import tts_locales
    settings = replace(Settings(), database=tmp_path / "v.db", sarvam_key="sk_test_NOT_REAL", sarvam_budget_rupees=5,
                       sarvam_tts_model="bulbul:v3", sarvam_tts_speaker="", sarvam_english_voice=english_voice)
    initialize(settings.database)
    sent = []

    def server(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"audios": [base64.b64encode(b"RIFF" + b"\0" * 40).decode()]})
    local = Local()
    voice = CloudAssistedSynthesis(local, settings, transport=httpx.MockTransport(server))
    assert set(REGIONAL) <= tts_locales(settings) and ("en-IN" in tts_locales(settings)) == (english_voice != "alba")
    for code in REGIONAL:
        audio, info = asyncio.run(voice.speak("नमस्ते", code))
        assert info["provider"] == "sarvam" and (info["model"], info["voice"]) == ("bulbul:v3", "shubh")
    assert [(b["model"], b["speaker"], b["language_code"]) for b in sent] == [("bulbul:v3", "shubh", c) for c in REGIONAL]
    _, english = asyncio.run(voice.speak("Hello", "en-IN"))
    if english_voice == "alba":
        assert (english["provider"], english["model"], english["voice"]) == ("piper", "en_GB-alba-medium", "alba")
        assert len(sent) == len(REGIONAL)  # English never goes to Sarvam.
    else:
        assert (english["provider"], english["model"], english["voice"]) == ("sarvam", "bulbul:v3", "shubh")
        assert sent[-1] == {"text": "Hello", "language_code": "en-IN", "model": "bulbul:v3", "speaker": "shubh"}


def test_regional_fallback_is_local_and_says_why(tmp_path):
    from app.database import initialize
    settings = replace(Settings(), database=tmp_path / "v.db", sarvam_key="sk_test_NOT_REAL", sarvam_budget_rupees=5)
    initialize(settings.database)
    voice = CloudAssistedSynthesis(Local(), settings,
                                   transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    audio, info = asyncio.run(voice.speak("नमस्ते", "hi-IN"))
    assert audio == b"RIFF-local" and info["provider"] == "espeak-ng" and info["fallback_reason"].startswith("sarvam_")
    assert info["model"] != "bulbul:v4-flash"


# --------------------------------------------------------------------------- audio cache: keyed by the voice

class Switchable(Local):
    def __init__(self):
        super().__init__()
        self.voice, self.fail = "alba", False

    def identity(self, language):
        return {"provider": "piper", "model": f"en_GB-{self.voice}-medium", "voice": self.voice}

    async def speak(self, text, language, fallback_reason=None):
        self.calls.append(language)
        if self.fail:
            return b"RIFF-espeak", {"provider": "espeak-ng", "model": "espeak-ng:en", "voice": "en",
                                    "language": language, "fallback_reason": "piper_failed"}
        return f"RIFF-{self.voice}".encode(), {**self.identity(language), "language": language, "fallback_reason": None}


def test_cache_is_keyed_by_voice_and_never_keeps_fallback_audio():
    inner = Switchable()
    cache = CachedSynthesis(inner)
    first, info = asyncio.run(cache.speak("Sure, I've cleared your cart.", "en-IN"))
    again, info2 = asyncio.run(cache.speak("Sure, I've cleared your cart.", "en-IN"))
    assert (first, info["cache"], info2["cache"]) == (b"RIFF-alba", "miss", "hit") and len(inner.calls) == 1
    inner.voice = "jenny"  # A voice change: the Alba recording must not be served.
    changed, info3 = asyncio.run(cache.speak("Sure, I've cleared your cart.", "en-IN"))
    assert changed == b"RIFF-jenny" and info3["cache"] == "miss"
    inner.voice, inner.fail = "us", True
    _, fallback = asyncio.run(cache.speak("Hello", "en-IN"))
    inner.fail = False
    fresh, after = asyncio.run(cache.speak("Hello", "en-IN"))
    assert fallback["cache"] == "bypass" and fresh == b"RIFF-us" and after["cache"] == "miss"


def test_synthesis_endpoint_reports_what_produced_the_audio(client):
    client.app.state.synthesis = CachedSynthesis(Switchable())
    response = client.post("/api/v1/speech/synthesize", json={"text": "Welcome to DineFlow.", "language": "en-IN"})
    assert response.status_code == 200 and response.content == b"RIFF-alba"
    headers = {k.lower(): v for k, v in response.headers.items()}
    assert headers["x-dineflow-tts-provider"] == "piper" and headers["x-dineflow-tts-model"] == "en_GB-alba-medium"
    assert headers["x-dineflow-tts-voice"] == "alba" and headers["x-dineflow-tts-language"] == "en-IN"
    assert headers["x-dineflow-tts-cache"] == "miss" and headers["cache-control"] == "no-store"
    voices = client.get("/api/v1/speech/voices").json()
    assert voices["languages"]["en-IN"]["configured"]["voice"] == "alba"
    assert voices["last_playback"]["en-IN"]["model"] == "en_GB-alba-medium"


def test_bulbul_spend_is_recorded_at_its_list_price(tmp_path):
    from app.database import initialize
    settings = replace(Settings(), database=tmp_path / "c.db", sarvam_key="sk_test_NOT_REAL", sarvam_budget_rupees=5,
                       sarvam_tts_model="bulbul:v3", sarvam_tts_speaker="")
    initialize(settings.database)
    ok = lambda r: httpx.Response(200, json={"audios": [base64.b64encode(b"RIFF" + b"\0" * 40).decode()]})
    voice = CloudAssistedSynthesis(Local(), settings, transport=httpx.MockTransport(ok))
    asyncio.run(voice.speak("x" * 1000, "hi-IN"))  # 1,000 characters on bulbul:v3: Rs 3.00.
    assert voice.cloud.budget.summary()["estimated_rupees"] == 3.0
