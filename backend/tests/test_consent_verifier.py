"""Dedicated consent recognition: text classification, CTC phrase verification and server integration.

The acoustic tests use a tiny character-level CTC stand-in (``CharCtc``) so they run without model files; the
production models are evaluated on audio by scripts/consent-verifier-eval.py (docs/CONFIRMATION_RELIABILITY.md).
"""
import math

import numpy as np
import pytest

from app.consent_verifier import AcousticVerifier, ConsentModels, classify, decide
from app.ctc import CtcModel

ALPHABET = list("abcdefghijklmnopqrstuvwxyz'") + ["▁"]


class CharCtc(CtcModel):
    """CtcModel's decoding and scoring code over a character vocabulary, without onnxruntime."""

    def __init__(self):
        self.tokens = ALPHABET + ["<blk>"]
        self.blank = len(self.tokens) - 1
        self.lookup = {t: i for i, t in enumerate(ALPHABET)}

    def emit(self, text, frames_per_char=3, confidence=0.97):
        """Frame log-probabilities that clearly 'say' text (with blanks between repeated letters)."""
        rows, other = [], (1 - confidence) / (len(self.tokens) - 1)
        spelled = "▁" + "▁".join(text.split())
        previous = None
        for char in spelled:
            if char == previous:
                rows.append(self.blank)
            rows += [self.lookup[char]] * frames_per_char
            previous = char
        rows += [self.blank] * 3
        lp = np.full((len(rows), len(self.tokens)), math.log(other))
        lp[np.arange(len(rows)), rows] = math.log(confidence)
        return lp


@pytest.fixture(scope="module")
def english():
    model = CharCtc()
    return model, AcousticVerifier(model, "en-IN")


@pytest.mark.parametrize(("text", "expected"), [
    ("Yes, place my order.", "approve"),
    ("Yes, confirm my order.", "approve"),
    ("Go ahead and place it.", "approve"),
    ("That's correct, please place the order.", "approve"),
    ("No, don't place it.", "reject"),
    ("Yes, but change the coffee.", "change"),
    ("Yes, I like dosa.", "change"),
    ("Can you confirm the price?", "price"),
    ("Not yet.", "reject"),
    ("Wait a minute.", "wait"),
    ("Yes, please my order", "affirm_uncertain"),
    ("yes", "affirm_uncertain"),
    ("Could you read the order again?", "review"),
    ("call a waiter", "staff"),
    ("हाँ, पर रुको", "wait"),
    ("हाँ पुष्टि करें", "approve"),
    ("नहीं, ऑर्डर मत करो", "reject"),
    ("दो कॉफ़ी का ऑर्डर करो", "change"),
    ("ಇಲ್ಲ, ದೃಢೀಕರಿಸಬೇಡಿ", "reject"),
    ("ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", "approve"),
    ("ಎರಡು ಕಾಫಿ ಆರ್ಡರ್ ಮಾಡಿ", "change"),
    ("ಹೌದು ಕಾಫಿ", "change"),
    ("haan, cancel karo", "reject"),  # Code-mixed: English markers apply inside any language.
    ("", "unrelated"),
])
def test_text_consent_classes(text, expected):
    assert classify(text) == expected


@pytest.mark.parametrize("spoken", ["yes place my order", "yes confirm", "go ahead and place it",
                                    "that's correct please place the order"])
def test_clear_explicit_consent_is_verified(english, spoken):
    model, verifier = english
    verdict = verifier.verify(model.emit(spoken))
    assert verdict.accepted() and verdict.gap < 1, verdict.summary()
    assert decide(verdict, [spoken, verdict.free_text], "en-IN") == ("approve", "verified")


@pytest.mark.parametrize(("spoken", "kind"), [
    ("no don't place it", "reject"),
    ("don't confirm", "reject"),
    ("wait a minute", "wait"),
    ("not yet", "wait"),
    ("can you confirm the price", "price"),
])
def test_near_consent_phrases_lose_to_their_own_class(english, spoken, kind):
    model, verifier = english
    verdict = verifier.verify(model.emit(spoken))
    assert not verdict.accepted() and verdict.decision == kind, verdict.summary()


@pytest.mark.parametrize("spoken", ["yes place my order for two coffees", "yes confirm my coffee and dosa",
                                    "yes i like dosa", "yesterday i confirmed a train ticket", "place a coffee"])
def test_extra_or_unrelated_words_are_explained_by_free_decoding_not_forced_into_consent(english, spoken):
    model, verifier = english
    verdict = verifier.verify(model.emit(spoken))
    assert not verdict.accepted(), verdict.summary()
    assert verdict.gap > verifier.gap  # The garbage path explains this audio far better than any approval.


def test_a_near_miss_spelling_is_approved_only_acoustically_and_never_with_a_veto(english):
    model, verifier = english
    # Acoustically clear "place", but the primary recognizer wrote "please" (the reported English failure).
    verdict = verifier.verify(model.emit("yes place my order"))
    assert decide(verdict, ["Yes, please my order", verdict.free_text], "en-IN") == ("approve", "verified")
    # The same audio with a primary transcript that contains a negation is vetoed.
    assert decide(verdict, ["Yes, place my order? No, wait.", verdict.free_text], "en-IN")[0] == "reject"


def test_mumbled_audio_is_not_consent(english):
    model, verifier = english
    lp = np.full((60, len(model.tokens)), math.log(1 / len(model.tokens)))  # Nothing said clearly.
    verdict = verifier.verify(lp)
    assert not verdict.accepted()
    assert decide(verdict, ["", verdict.free_text], "en-IN")[0] != "approve"


def test_lattice_scoring_matches_the_forward_algorithm_and_rejects_unspellable_text():
    model = CharCtc()
    lp = model.emit("yes")
    single = model.forced(lp, [model.lookup[c] for c in "▁yes"])
    assert math.isclose(model.score_lattices(lp, [model.lattice("yes")])[0], single, rel_tol=1e-6)
    assert model.lattice("yes!") is None  # Unspellable text can never be a hypothesis.


def test_missing_models_fail_closed():
    models = ConsentModels(indic=None, english_dir="", threads=1)
    assert models.available() == []
    import io
    import wave
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    verdict = models.check(buffer.getvalue(), "en-IN", "Yes, confirm my order")
    assert verdict["decision"] == "affirm_uncertain" and verdict["approved_by"] == []


def test_a_verifier_fault_never_becomes_consent(monkeypatch):
    import asyncio

    from app.config import Settings
    from app.speech import LocalWhisper

    ears = LocalWhisper(Settings())

    def broken(*_args, **_kwargs):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(ears.consent, "check", broken)
    result = {"transcript": "Yes, confirm", "confirmation_confident": False}
    asyncio.run(ears._verify_consent(b"", "en-IN", result))
    asyncio.run(ears.client.aclose())
    assert result["confirmation_confident"] is False and result["consent"]["decision"] == "unverified"


def heard(transcript, decision):
    async def transcribe(_audio, _language, *, review_pending, prior_language=None):
        approve = review_pending and decision == "approve"
        return {"transcript": transcript, "language": "en-IN", "provider": "local", "needs_review": True,
                "confirmation_confident": approve, "consent": {"decision": decision if review_pending else "none"}}
    return transcribe


def upload(client, sid):
    return client.post("/api/v1/speech/transcribe", data={"session_id": sid, "language": "en-IN"},
                       files={"audio": ("a.wav", b"RIFF0000WAVEfmt ")}).json()


def test_verified_consent_places_the_order_even_with_an_imperfect_transcript(client, sid, send, monkeypatch):
    send("Add one idli")
    send("Confirm my order")
    monkeypatch.setattr(client.app.state.speech, "transcribe", heard("Yes, please my order", "approve"))
    result = upload(client, sid)
    assert result["confirmation_receipt"]
    reply = send(result["transcript"], source="local", confirmation_receipt=result["confirmation_receipt"])
    assert reply["intent"] == "CONFIRM_ORDER" and reply["order"] and reply["transcript"] == "Yes, please my order"


@pytest.mark.parametrize("transcript", ["Yes, please my order", "yes", "Yes, confirm my order"])
def test_consent_like_speech_without_verification_says_nothing_was_sent(client, sid, send, monkeypatch, transcript):
    send("Add one idli")
    send("Confirm my order")
    monkeypatch.setattr(client.app.state.speech, "transcribe", heard(transcript, "affirm_uncertain"))
    result = upload(client, sid)
    assert "confirmation_receipt" not in result
    response = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": transcript, "language": "en-IN", "source": "local"})
    assert response.status_code == 422 and response.json()["code"] == "uncertain_confirmation"
    assert client.get("/api/v1/orders").json() == []


def test_a_receipt_is_bound_to_its_transcript_and_review(client, sid, send, monkeypatch):
    send("Add one idli")
    send("Confirm my order")
    monkeypatch.setattr(client.app.state.speech, "transcribe", heard("Yes, place my order", "approve"))
    receipt = upload(client, sid)["confirmation_receipt"]
    # Reusing the receipt for different words, or after the cart changed, is not consent.
    swapped = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "Yes, confirm", "language": "en-IN", "source": "local", "confirmation_receipt": receipt})
    assert swapped.status_code == 422
    send("Add one filter coffee")
    send("Confirm my order")
    stale = client.post("/api/v1/conversations/message", json={
        "session_id": sid, "text": "Yes, place my order", "language": "en-IN", "source": "local",
        "confirmation_receipt": receipt})
    assert stale.status_code == 422 and client.get("/api/v1/orders").json() == []


@pytest.mark.parametrize(("transcript", "intent"), [("Wait a minute", "CANCEL_CONFIRMATION"),
                                                     ("Not yet", "CANCEL_CONFIRMATION")])
def test_waiting_during_a_review_never_orders(send, transcript, intent):
    send("Add one idli")
    send("Confirm my order")
    reply = send(transcript, source="local")
    assert reply["intent"] == intent and not reply["order"]


# Rules added after held-out set A (docs/CONFIRMATION_RELIABILITY.md, "What held-out A showed").
from app.consent_verifier import Verdict, combine, listener_veto, spells_consent  # noqa: E402


def verdict(language, free_text, accepted=True):
    return Verdict(language, "approve" if accepted else "unrelated", "x", 10.0 if accepted else -5.0, 1.0,
                   free_text, {})


@pytest.mark.parametrize(("text", "language", "expected"), [
    ("yes place my order", "en-IN", True),
    ("Yes, place my order.", "en-IN", True),
    ("um yes place my order", "en-IN", True),
    ("yes now place my order", "en-IN", False),    # An inserted word (a second speaker's "no") is not consent.
    ("yes conform", "en-IN", False),               # English spelling must be exact.
    ("yes please my order", "en-IN", False),
    ("हाँ कॉनफ्र्म", "hi-IN", True),                 # IndicConformer's own spelling of the loanword.
    ("हाँ कन्फर्म करो", "hi-IN", True),
    ("हाँ कॉफ़ी", "hi-IN", False),
    ("ಹೌದು ದೃಗೀಕರಿಸಿ", "kn-IN", True),              # One letter off within the Kannada tolerance.
    ("ಆರ್ಡರ್ ಮಾಡಿ", "kn-IN", False),                # A dropped "yes" is a different phrase.
])
def test_reading_as_an_approve_phrase(text, language, expected):
    assert spells_consent(text, language) is expected


def test_approval_needs_one_decoder_to_read_the_phrase():
    # Acoustically verified, primary recognizer wrote "please", verifier decoded "place": approved.
    assert decide(verdict("en-IN", "yes place my order"), ["Yes, please my order.", "yes place my order"],
                  "en-IN")[0] == "approve"
    # Neither decoder read an approve phrase: not approved, even with a strong acoustic score.
    assert decide(verdict("en-IN", "yes conform"), ["Yes, conform.", "yes conform"], "en-IN")[0] != "approve"
    assert decide(verdict("en-IN", "yes now place my order"), ["Yes, please my order.", "yes now place my order"],
                  "en-IN")[0] != "approve"


def test_an_english_refusal_heard_only_by_the_english_model_vetoes_kannada_consent():
    kannada = verdict("kn-IN", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ")
    english = verdict("en-IN", "how no hard than money", accepted=False)
    outcome = combine([kannada, english], "kn-IN", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", ["kn-IN", "en-IN", "hi-IN"])
    assert outcome["decision"] == "reject" and outcome["approved_by"] == []


def test_question_words_in_another_languages_garbage_decoding_do_not_veto():
    # "हाँ" decodes in English as "how": that must not count as a price question.
    assert listener_veto("how can come", "en-IN") is None
    hindi = verdict("hi-IN", "हाँ कॉनफ्र्म")
    english = verdict("en-IN", "how can come", accepted=False)
    outcome = combine([hindi, english], "hi-IN", "हाँ कॉनफ्र्म", ["hi-IN"])
    assert outcome["decision"] == "approve" and outcome["approved_by"] == ["hi-IN"]


def test_session_scope_lets_other_languages_veto_but_not_approve():
    english = verdict("en-IN", "yes confirm")
    hindi = verdict("hi-IN", "हाँ", accepted=False)
    outcome = combine([hindi, english], "hi-IN", "हाँ", ["hi-IN"])
    assert outcome["approved_by"] == [] and outcome["decision"] != "approve"
    assert {o["language"]: o["final"] for o in outcome["verifiers"]}["en-IN"] == "listener"
