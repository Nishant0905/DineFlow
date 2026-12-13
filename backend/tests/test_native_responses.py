"""Native-language responses (final voice round, docs/NATIVE_LANGUAGE_RESPONSES.md): a customer who speaks Malayalam,
Tamil or Telugu is answered in that language for every kind of reply, or -- when a verified translation is
impossible -- in English spoken by the English voice, never English read with a regional language code. Mocked
transport only: no network, no key."""
import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from app.intelligence import localization_problem, same_numbers
from app.language import message
from app.locale import resolve_locale
from app.sarvam import CloudAssistedSpeech
from app.speech import SpeechProblem
from test_intelligence import act, advice, chat, hosted, lines  # noqa: F401  (fixtures)
from test_sarvam import KEY, OK, FakeLocal, Server, settings as sarvam_settings  # noqa: F401

DOSA = "രണ്ട് മസാല ദോശ വേണം"


def order_two_dosas(hosted, chat):
    chat.script[DOSA] = advice("I want two masala dosas", "ADD", language="ml-IN",
                               actions=[act("add", "masala-dosa", 2)], dishes=["masala-dosa"])
    return hosted(DOSA)


# --------------------------------------------------------------------------- the checks themselves

def test_a_number_said_with_a_dravidian_suffix_still_counts():
    english = "Done — added 2 × Masala Dosa. You now have 4 × Masala Dosa. Your total is now ₹530."
    rendered = "മസാല ദോശ രണ്ടെണ്ണം കൂടി ചേർത്തിട്ടുണ്ട്. ഇപ്പോൾ ആകെ 4 മസാല ദോശ. ആകെ തുക ₹530 ആണ്."
    assert same_numbers(english, rendered)  # Rejected before: "രണ്ടെണ്ണം" (two of them) was not read as 2.
    assert not same_numbers(english, rendered.replace("₹530", "₹540"))
    assert not same_numbers(english, rendered.replace("രണ്ടെണ്ണം", "മൂന്നെണ്ണം"))  # 3 is never 2
    assert not same_numbers(english, rendered + " 5")  # Nothing added.


def test_the_back_translation_must_report_exactly_what_happened(hosted):
    items = {}
    offer = "Shall I add 2 × Idli?"
    ml = "2 ഇഡ്ഡലി ചേർക്കട്ടെ?"
    assert localization_problem(offer, ml, items, [], "ml-IN", "Shall I add 2 idlis?") is None
    assert localization_problem(offer, ml, items, [], "ml-IN", "I added 2 idlis.") == "outcome"
    assert localization_problem(offer, "2 ഇഡ്ഡലി ചേർത്തു.", items, [], "ml-IN", "Added 2 idlis.") == "question"
    failure = "Sorry, Chicken Biryani isn't available right now."
    assert localization_problem(failure, "ചിക്കൻ ബിരിയാണി ഇപ്പോൾ ലഭ്യമല്ല.", items, [], "ml-IN",
                                "Chicken biryani is available now.") == "outcome"
    assert localization_problem(offer, ml, items, [], "ml-IN", None) == "no_back_translation"
    added = "I've added 2 × Masala Dosa. Your total is now ₹240."
    assert localization_problem(added, "2 മസാല ദോശ ചേർത്ത് അടുക്കളയിലേക്ക് അയച്ചു. ആകെ ₹240.", items, [], "ml-IN",
                                "I added 2 masala dosas and sent them to the kitchen. Total ₹240.") == "outcome"
    review = "Here's your order: 2 × Masala Dosa. That comes to ₹240. Shall I place it?"
    assert localization_problem(review, "ഓർഡർ: 2 മസാല ദോശ. ആകെ ₹240. ഓർഡർ ചെയ്തു.", items, [], "ml-IN",
                                "Order: 2 masala dosa. Total ₹240. Your order is placed.") == "question"
    assert localization_problem(review, "ഓർഡർ: 2 മസാല ദോശ. ആകെ ₹240. ഓർഡർ ചെയ്യട്ടെ?", items, [], "ml-IN",
                                "Order: 2 masala dosa. Total ₹240. Shall I place the order?") is None
    assert localization_problem(offer, "Shall I add 2 Idli?", items, [], "ml-IN", offer) == "script"


# --------------------------------------------------------------------------- conversation turns

def test_malayalam_order_is_answered_and_spoken_in_malayalam(hosted, chat):
    reply = "I've added 2 × Masala Dosa. Your total is now ₹240."
    chat.replies[reply] = "മസാല ദോശ രണ്ടെണ്ണം ചേർത്തു. ആകെ ₹240."
    result = order_two_dosas(hosted, chat)
    assert lines(result) == [("masala-dosa", 2, "")]
    assert result["localized"] is True and result["language"] == result["speech_language"] == "ml-IN"
    assert result["assistant_message"] == "മസാല ദോശ രണ്ടെണ്ണം ചേർത്തു. ആകെ ₹240."
    assert "240 രൂപ" in result["speech_text"] and result["english_message"] == reply


def test_a_rendering_that_invents_success_is_retried_with_the_reason(hosted, chat):
    reply = "I've added 2 × Masala Dosa. Your total is now ₹240."
    wrong, right = "2 മസാല ദോശ ചേർത്ത് അടുക്കളയിലേക്ക് അയച്ചു. ആകെ ₹240.", "2 മസാല ദോശ ചേർത്തു. ആകെ ₹240."
    chat.replies[reply] = [wrong, right]
    chat.backs[wrong] = "I added 2 masala dosas and sent them to the kitchen. Total ₹240."
    result = order_two_dosas(hosted, chat)
    assert result["assistant_message"] == right and result["localized"] is True
    retry = json.loads(chat.requests[-1]["messages"][1]["content"])
    assert retry["rejected_attempt"] == wrong and "changed what happened" in retry["why_rejected"]
    assert lines(result) == [("masala-dosa", 2, "")]  # The committed cart is never touched by translation.


def test_an_unverifiable_translation_stays_english_and_is_spoken_by_the_english_voice(hosted, chat):
    reply = "I've added 2 × Masala Dosa. Your total is now ₹240."
    chat.replies[reply] = "3 മസാല ദോശ ചേർത്തു. ആകെ ₹360."  # Wrong numbers, both attempts.
    result = order_two_dosas(hosted, chat)
    assert result["localized"] is False and result["assistant_message"] == reply
    assert result["language"] == "ml-IN" and result["speech_language"] == "en-IN"  # Not Bulbul reading English as ml.
    assert "240 rupees" in result["speech_text"] and "×" not in result["speech_text"]
    assert result["diagnostics"]["localization"]["rejected"] == ["numbers", "numbers"]


def test_a_repeated_reply_reuses_its_verified_translation(hosted, chat):
    reply = "I've added 2 × Masala Dosa. Your total is now ₹240."
    chat.replies[reply] = "2 മസാല ദോശ ചേർത്തു. ആകെ ₹240."
    order_two_dosas(hosted, chat)
    hosted.client.delete(f"/api/v1/sessions/{hosted.sid}/cart/items/"
                         f"{hosted.client.get(f'/api/v1/sessions/{hosted.sid}/cart').json()['items'][0]['id']}")
    before = len(chat.requests)
    result = hosted(DOSA)
    assert result["localized"] is True and result["diagnostics"]["localization"]["cache"] == "hit"
    assert len(chat.requests) == before + 1  # Only the interpretation; the translation came from the cache.


def test_screen_buttons_review_and_place_an_order_in_a_cloud_language(hosted, chat):
    order_two_dosas(hosted, chat)
    review = hosted("Confirm my order")
    assert review["intent"] == "REQUEST_CONFIRMATION" and review["language"] == "ml-IN"
    assert review["cart"]["requires_confirmation"] is True
    placed = hosted("Yes, confirm")
    assert placed["intent"] == "CONFIRM_ORDER" and placed["order"]["number"] and placed["language"] == "ml-IN"
    # Spoken (glossed) consent can still never place an order in a cloud-assisted language.
    order_two_dosas(hosted, chat)
    hosted("Confirm my order")
    chat.script["ശരി, ഓർഡർ ചെയ്യൂ"] = advice("Yes, place the order", "CONFIRM", language="ml-IN")
    spoken = hosted("ശരി, ഓർഡർ ചെയ്യൂ")
    assert spoken.get("order") is None and spoken["cart"]["requires_confirmation"] is True


def test_english_speech_after_malayalam_switches_back_and_keeps_the_cart(hosted, chat):
    order_two_dosas(hosted, chat)
    response = hosted.client.post("/api/v1/conversations/message", json={
        "session_id": hosted.sid, "text": "one filter coffee please", "language": "auto", "spoken_language": "en-IN",
        "source": "browser"})
    result = response.json()
    assert result["language"] == "en-IN"
    assert lines(result) == [("filter-coffee", 1, ""), ("masala-dosa", 2, "")]


def test_locale_switch_needs_english_speech_and_an_english_word():
    assert resolve_locale("one filter coffee please", "ml-IN", "en-IN")[0] == "en-IN"
    assert resolve_locale("one filter coffee please", "ml-IN", None)[0] == "ml-IN"  # Typed: one cue is not enough.
    assert resolve_locale("two masala dosa", "ml-IN", "en-IN")[0] == "ml-IN"  # Neutral: dish and number only.
    assert resolve_locale("ek coffee please", "hi-IN", "en-IN")[0] == "hi-IN"  # Romanised Hindi stays Hindi.


# --------------------------------------------------------------------------- outside conversation turns

def test_dispatch_messages_are_localized(hosted, chat):
    order_two_dosas(hosted, chat)
    english = message("en-IN", "gesture_no_review")
    chat.replies[english] = "ഇപ്പോൾ സ്ഥിരീകരിക്കാൻ ഓർഡറൊന്നുമില്ല."
    stopped = hosted.client.post(f"/api/v1/sessions/{hosted.sid}/dispatch/stop").json()
    assert stopped["language"] == stopped["speech_language"] == "ml-IN"
    assert stopped["assistant_message"] == "ഇപ്പോൾ സ്ഥിരീകരിക്കാൻ ഓർഡറൊന്നുമില്ല."


def test_dispatch_message_that_cannot_be_verified_is_spoken_as_english(hosted, chat):
    order_two_dosas(hosted, chat)
    stopped = hosted.client.post(f"/api/v1/sessions/{hosted.sid}/dispatch/stop").json()
    assert stopped["assistant_message"] == message("en-IN", "gesture_no_review")
    assert stopped["speech_language"] == "en-IN"


def test_speech_errors_are_localized(hosted, chat):
    order_two_dosas(hosted, chat)
    chat.replies[message("en-IN", "no_speech")] = "വ്യക്തമായി കേട്ടില്ല. ദയവായി വീണ്ടും പറയൂ."
    response = hosted.client.post("/api/v1/speech/transcribe", data={"session_id": hosted.sid},
                                  files={"audio": ("a.webm", b"", "audio/webm")})
    assert response.status_code == 422 and response.json()["code"] == "no_speech"
    assert response.json()["detail"] == "വ്യക്തമായി കേട്ടില്ല. ദയവായി വീണ്ടും പറയൂ."


def test_native_languages_keep_their_hand_written_errors(hosted, chat):
    assert hosted("मुझे दो मसाला डोसा चाहिए")["language"] == "hi-IN"
    before = len(chat.requests)
    response = hosted.client.post("/api/v1/speech/transcribe", data={"session_id": hosted.sid},
                                  files={"audio": ("a.webm", b"", "audio/webm")})
    assert response.json()["detail"] == message("hi-IN", "no_speech") and len(chat.requests) == before


# --------------------------------------------------------------------------- speech during a review

def review_speech(settings, server, local):
    speech = CloudAssistedSpeech(replace(settings, provider="sarvam"), local_factory=lambda s: local,
                                 transport=httpx.MockTransport(server))
    speech.languages = lambda: ("en-IN", "hi-IN", "kn-IN", "ml-IN")
    return speech


ML = (200, {"transcript": "ഒരു കാപ്പി കൂടി", "language_code": "ml-IN", "language_probability": 0.95})


def test_a_cloud_language_review_turn_is_read_by_saaras_but_never_grants_consent(sarvam_settings):
    server = Server(ML)
    speech = review_speech(sarvam_settings, server, FakeLocal(sarvam_settings, "uncertain_language"))
    result = asyncio.run(speech.transcribe(b"audio", "auto", review_pending=True, prior_language="ml-IN"))
    assert result["provider"] == "sarvam" and result["transcript"] == "ഒരു കാപ്പി കൂടി"
    assert result["confirmation_confident"] is False and "consent" not in result


def test_local_consent_during_a_cloud_language_review_is_kept(sarvam_settings):
    class Consenting(FakeLocal):
        async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
            result = await super().transcribe(audio, language, review_pending=review_pending)
            return {**result, "transcript": "yes confirm", "consent": {"decision": "approve"}}
    server = Server(ML)
    result = asyncio.run(review_speech(sarvam_settings, server, Consenting(sarvam_settings)).transcribe(
        b"audio", "auto", review_pending=True, prior_language="ml-IN"))
    assert result["provider"] == "local" and result["consent"]["decision"] == "approve" and server.requests == []


@pytest.mark.parametrize("prior", ["en-IN", "hi-IN", "kn-IN", None])
def test_native_language_reviews_stay_local_only(sarvam_settings, prior):
    server = Server(ML)
    result = asyncio.run(review_speech(sarvam_settings, server, FakeLocal(sarvam_settings)).transcribe(
        b"audio", "auto", review_pending=True, prior_language=prior))
    assert result["provider"] == "local" and server.requests == []


def test_a_serving_note_need_not_survive_translation_but_the_quantity_must():
    items = {"idli": {"id": "idli", "names": {"en-IN": "Idli (2 pieces)", "ml-IN": "ഇഡ്ഡലി"},
                      "aliases": ["idli", "ഇഡ്ഡലി"]}}
    review = "Here's your order: 3 × Idli (2 pieces). That comes to ₹180. Shall I place it?"
    back = "Your order: 3 idli. Total ₹180. Shall I place it?"
    assert localization_problem(review, "ഓർഡർ: 3 ഇഡ്ഡലി. ആകെ ₹180. ഓർഡർ ചെയ്യട്ടെ?", items, ["idli"], "ml-IN", back) is None
    assert localization_problem(review, "ഓർഡർ: 2 ഇഡ്ഡലി. ആകെ ₹180. ഓർഡർ ചെയ്യട്ടെ?", items, ["idli"], "ml-IN",
                                back) == "numbers"


def test_a_multiplication_sign_left_in_a_translation_is_tidied_not_refused(hosted, chat):
    reply = "I've added 2 × Masala Dosa. Your total is now ₹240."
    chat.replies[reply] = "2 × മസാല ദോശ ചേർത്തു. ആകെ ₹240."
    result = order_two_dosas(hosted, chat)
    assert result["localized"] is True and result["assistant_message"] == "2 മസാല ദോശ ചേർത്തു. ആകെ ₹240."


def test_a_quantity_change_may_be_translated_as_changed_but_not_as_sent():
    english = "Done — Idli is now 3 and added 1 × Medu Vada. Your total is now ₹275."
    tamil = "இட்லி 3 ஆக மாத்தியாச்சு, 1 மெது வடை சேர்த்திருக்கேன். மொத்தம் ₹275."
    assert localization_problem(english, tamil, {}, [], "ta-IN",
                                "Idli changed to 3 and added 1 medu vada. Total ₹275.") is None
    assert localization_problem(english, tamil, {}, [], "ta-IN",
                                "Idli changed to 3, 1 medu vada added and sent to the kitchen. Total ₹275.") == "outcome"
    assert localization_problem("Your total is now ₹275.", "மொத்தம் ₹275.", {}, [], "ta-IN",
                                "I changed your order. Total ₹275.") == "outcome"


def test_a_read_back_request_the_model_calls_none_still_reads_the_order(hosted, chat):
    order_two_dosas(hosted, chat)
    chat.script["నా order చెప్పండి"] = advice("Tell me my order", "NONE", language="te-IN")
    result = hosted("నా order చెప్పండి")
    assert result["intent"] == "REQUEST_CONFIRMATION" and result["cart"]["requires_confirmation"] is True
