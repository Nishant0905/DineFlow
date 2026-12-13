"""Dedicated consent recognition for the awaiting-confirmation state (docs/CONFIRMATION_RELIABILITY.md).

While an order review is pending, the useful answers are few: approve, reject, wait, change, ask for another
review, ask a price question, call staff, or something unrelated. This module decides between them with two
independent checks, and only ``approve`` from both can let the server mint a consent receipt:

1. **Text consent classification** (``classify``) of every available transcript. Any reject / wait / change /
   question / review / staff marker vetoes approval, however the audio scored. Exact approval phrases are
   ``approve``; consent-like but inexact utterances ("yes please my order", "haan") are ``affirm_uncertain``:
   never approval, but worth an explicit "your order has not been placed" reply.

2. **Acoustic phrase verification** (``AcousticVerifier``) with a CTC model's frame log-probabilities. Every
   phrase in ``CONSENT_HYPOTHESES`` (all classes, not just approvals) is scored with the CTC forward
   algorithm, and so is the model's own unconstrained best path, which acts as a garbage model: an utterance
   containing anything the approval phrase does not ("yes, but change the coffee", "yes I like dosa") is
   explained far better by free decoding than by any phrase. Approval needs the best approval phrase to
   (a) beat every non-approval phrase by ``margin`` nats and (b) be within ``gap`` nats of free decoding.
   There is no approval-only grammar: rejection, waiting, correction, price questions and unrelated speech all
   compete, and silence / noise never reach this stage (the audio gate rejects them first).

Thresholds are calibrated on the development split only (scripts/consent-verifier-eval.py) and frozen
before the held-out split is scored. Zero observed false accepts on a finite test set is not a proof of
safety; the receipt, cart-version binding and server-side finalization checks remain in force regardless.
"""
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .language import CONSENT_HYPOTHESES, CONSENT_MARKERS
from .understanding import has, normalize

CLASSES = ("approve", "reject", "wait", "change", "review", "price", "staff", "ambiguous")
VETO_ORDER = ("reject", "wait", "change", "staff", "review", "price")
# Frozen after development-split calibration (see docs/CONFIRMATION_RELIABILITY.md for the sweep).
DEFAULT_MARGIN = 4.0
DEFAULT_GAP = 6.0


def _markers(kind, language):
    return [m for m in CONSENT_MARKERS[kind].get(language, "").split("|") if m]


def _contains(text, marker, language):
    if language == "kn-IN":
        return marker in text
    return re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", text) is not None


_APPROVE = {lang: {normalize(p) for p in classes["approve"]} for lang, classes in CONSENT_HYPOTHESES.items()}


def classify(text, language=None):
    """Text-level consent class of one transcript. Every language's markers are checked whatever the session
    language (code-mixed speech: an English "no" inside a Hindi sentence still vetoes)."""
    spoken = normalize(text or "")
    if not spoken:
        return "unrelated"
    languages = list(CONSENT_HYPOTHESES)
    if any(spoken in _APPROVE[lang] for lang in languages):
        return "approve"
    if has(spoken, "call_staff"):
        return "staff"
    for kind in VETO_ORDER:
        if kind == "staff":
            continue
        if any(_contains(spoken, marker, lang) for lang in languages for marker in _markers(kind, lang)):
            return kind
    if any(_contains(spoken, marker, lang) for lang in languages for marker in _markers("affirm", lang)):
        return "affirm_uncertain"
    return "unrelated"


def acoustic_form(phrase, language):
    """The phrase as the CTC model spells it. Only punctuation and symbols are removed: Indic vowel signs and
    viramas are combining marks, which a plain \\w regex would strip."""
    text = phrase.lower()
    if language == "en-IN":
        text = re.sub(r"[^a-z' ]+", " ", text)
    else:
        text = "".join(" " if unicodedata.category(ch)[0] in "PSZ" else ch for ch in text)
    return " ".join(text.split())


@dataclass
class Verdict:
    language: str
    decision: str  # "approve" or the best competing class, or "unrelated"
    best_approve: str | None = None
    margin: float = float("-inf")
    gap: float = float("inf")
    free_text: str = ""
    scores: dict = field(default_factory=dict)

    def accepted(self):
        return self.decision == "approve"

    def summary(self):
        return {"language": self.language, "decision": self.decision, "phrase": self.best_approve,
                "margin": round(self.margin, 2) if self.margin != float("-inf") else None,
                "gap": round(self.gap, 2) if self.gap != float("inf") else None,
                "free_decode": self.free_text}


class AcousticVerifier:
    """Closed-set consent hypotheses plus a free-decoding garbage path, scored on one CTC model."""

    def __init__(self, model, language, margin=DEFAULT_MARGIN, gap=DEFAULT_GAP):
        self.model, self.language, self.margin, self.gap = model, language, margin, gap
        self.hypotheses = []
        for kind, phrases in CONSENT_HYPOTHESES[language].items():
            for phrase in phrases:
                graph = model.lattice(acoustic_form(phrase, language))
                if graph is not None:
                    self.hypotheses.append((kind, phrase, graph))

    def score(self, lp):
        """(free-decoding score, free text, {class: (best score, phrase)}). Threshold-independent."""
        free_text, free_ids = self.model.greedy(lp)
        graphs = [graph for _, _, graph in self.hypotheses]
        graphs.append(self.model.lattice(free_text) if free_text else None)
        values = self.model.score_lattices(lp, graphs)
        free = max(values[-1], self.model.forced(lp, free_ids))
        best = {}
        for (kind, phrase, _), value in zip(self.hypotheses, values):
            if kind not in best or value > best[kind][0]:
                best[kind] = (value, phrase)
        return max(free, max(v for v, _ in best.values())), free_text, best

    def judge(self, scored, margin=None, gap=None):
        margin = self.margin if margin is None else margin
        gap = self.gap if gap is None else gap
        free, free_text, best = scored
        approve, phrase = best.get("approve", (float("-inf"), None))
        rival_kind, (rival, _) = max(((k, v) for k, v in best.items() if k != "approve"), key=lambda kv: kv[1][0])
        verdict = Verdict(self.language, "unrelated", phrase, approve - rival, free - approve, free_text,
                          {k: round(v, 2) for k, (v, _) in best.items()} | {"free": round(free, 2)})
        if verdict.margin >= margin and verdict.gap <= gap:
            verdict.decision = "approve"
        elif rival >= approve and free - rival <= gap:
            verdict.decision = rival_kind
        return verdict

    def verify(self, lp, margin=None, gap=None):
        return self.judge(self.score(lp), margin, gap)


# Hesitation sounds a verifier's free decoding may contain around an approval without changing its meaning.
# Deliberately not "okay", "please" or "now": anything with meaning must be part of a listed approve phrase.
FILLERS = {"en-IN": {"uh", "um", "umm", "ah", "er", "hmm", "mm"}, "hi-IN": set(), "kn-IN": set()}


# Per-word spelling tolerance (character edits / word length) when comparing a verifier's free decoding with an
# approve phrase. IndicConformer spells the same spoken word several ways (कन्फर्म / कॉनफ्र्म), so a Hindi or
# Kannada word may differ a little; the English model spells consistently. Calibrated on dev only.
SPELLING_TOLERANCE = {"en-IN": 0.0, "hi-IN": 0.5, "kn-IN": 0.5}
# Words a verifier's free decoding in ANOTHER language than the session's may veto with. Garbage decoding of
# speech in a different language is mostly nonsense ("हाँ" decodes in English as "how"), so only unambiguous
# refusals count there, never question words. Hindi and Kannada lists need native review.
LISTENER_VETO = {"en-IN": {"no", "not", "don't", "dont", "wait", "stop", "cancel", "hold"},
                 "hi-IN": {"नहीं", "नही", "मत", "रुको", "रुकिए", "कैंसल"},
                 "kn-IN": {"ಇಲ್ಲ", "ಬೇಡ", "ತಾಳಿ", "ನಿಲ್ಲಿ", "ನಿಲ್ಲಿಸಿ", "ರದ್ದು"}}


def _edits(a, b):
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def spells_consent(free_text, language, tolerance=None):
    """Whether the verifier model's own unconstrained decoding reads as an approve phrase: the same number of
    words (fillers aside), each spelled within the language's tolerance. The forced scores alone cannot notice
    a word inserted by a second speaker ("yes now place my order") or tell "confirm" from a decoded "conform";
    the model's best guess at the words can."""
    tolerance = SPELLING_TOLERANCE.get(language, 0.0) if tolerance is None else tolerance
    words = [w for w in acoustic_form(free_text or "", language).split() if w not in FILLERS.get(language, ())]
    if not words:
        return False
    for phrase in CONSENT_HYPOTHESES[language]["approve"]:
        target = acoustic_form(phrase, language).split()
        if len(target) == len(words) and all(_edits(w, t) <= tolerance * len(t) for w, t in zip(words, target)):
            return True
    return False


def listener_veto(free_text, language):
    words = set(acoustic_form(free_text or "", language).split())
    return "reject" if words & LISTENER_VETO.get(language, set()) else None


def decide(verdict, transcripts, language):
    """Final consent decision for one verifier. Approval needs the acoustic verifier's approval, one of the
    transcripts to read as an approve phrase, and no text veto from any transcript. Returns (class, reason)."""
    classes = [classify(t, language) for t in transcripts if t]
    vetoes = [c for c in classes if c in VETO_ORDER]
    if vetoes:
        return vetoes[0], "text_veto"
    # The acoustic test plus at least one decoder (the primary recognizer, or the verifier's own free decoding)
    # reading an approve phrase with no extra words.
    if verdict is not None and verdict.accepted() and any(spells_consent(t, language) for t in transcripts if t):
        return "approve", "verified"
    if any(c in {"approve", "affirm_uncertain"} for c in classes) or (verdict and verdict.decision == "ambiguous"):
        return "affirm_uncertain", "unverified"
    return (verdict.decision if verdict and verdict.decision != "approve" else "unrelated"), "no_consent"


class ConsentModels:
    """The verifiers the server can run, built lazily. Hindi and Kannada reuse IndicConformer's own ONNX
    sessions; English uses a small dedicated NeMo CTC model (CONSENT_MODEL_DIR). A language whose model is
    missing simply cannot grant spoken consent: it fails closed."""

    def __init__(self, indic, english_dir, threads, scope="all", overlap=True):
        self.indic, self.english_dir, self.threads, self.scope = indic, english_dir, threads, scope
        self.overlap = overlap
        self.verifiers = {}
        self.missing = set()

    def verifier(self, language):
        if language in self.verifiers or language in self.missing:
            return self.verifiers.get(language)
        model = None
        if language == "en-IN":
            from .indic import scoring_available
            folder = Path(self.english_dir) if self.english_dir else None
            if folder and scoring_available() and (folder / "model.int8.onnx").is_file() and (folder / "tokens.txt").is_file():
                from .ctc import CtcModel
                model = CtcModel(folder / "model.int8.onnx", folder / "tokens.txt", self.threads)
        elif self.indic is not None:
            model = self.indic.scorer(language)
        if model is None:
            self.missing.add(language)
            return None
        self.verifiers[language] = AcousticVerifier(model, language)
        return self.verifiers[language]

    def installed(self, language):
        """Whether a verifier could be built, without loading any model (capability checks run often)."""
        from .indic import scoring_available
        if language in self.missing or not scoring_available():
            return False
        if language == "en-IN":
            folder = Path(self.english_dir) if self.english_dir else None
            return bool(folder and (folder / "model.int8.onnx").is_file() and (folder / "tokens.txt").is_file())
        return self.indic is not None and self.indic.model(language) is not None

    def available(self):
        return [lang for lang in CONSENT_HYPOTHESES if self.installed(lang)]

    def languages(self, primary):
        """Every available verifier runs (each can veto); ``scope`` only limits which may approve."""
        return [lang for lang in [primary] + [l for l in CONSENT_HYPOTHESES if l != primary] if self.verifier(lang)]

    def approvers(self, primary):
        return [primary] if self.scope == "session" else list(CONSENT_HYPOTHESES)

    def check(self, normalized_wav, primary_language, primary_transcript, cached=None):
        """Consent decision for one recording during a pending review. ``cached`` maps language -> frame
        log-probabilities already computed for transcription. Returns a JSON-safe summary; ``decision`` is
        "approve" only when some language's verifier approves and no transcript vetoes."""
        started = time.perf_counter()
        samples = None
        cached = dict(cached or {})
        outcomes, frames = [], {}
        languages = self.languages(primary_language)
        for language in languages:
            verifier = self.verifier(language)
            lp = cached.get(language)
            if lp is None:
                if samples is None:
                    from .ctc import pcm_samples
                    samples = pcm_samples(normalized_wav)
                lp = verifier.model.logprobs(samples)
            frames[language] = lp
            outcomes.append(verifier.verify(lp))
        result = combine(outcomes, primary_language, primary_transcript, self.approvers(primary_language))
        if result["decision"] == "approve" and self.overlap:
            # One voice only (backend/app/overlap.py). A missing detector fails closed like a missing verifier.
            from .overlap import detector
            if samples is None:
                from .ctc import pcm_samples
                samples = pcm_samples(normalized_wav)
            approver = frames.get(result["approved_by"][0])
            check = detector().check(samples, approver) if detector() else {"overlap_score": None, "overlap": True,
                                                                                   "overlap_reason": "detector_missing"}
            result.update(check)
            if check["overlap"]:
                result.update(decision="overlap", approved_by=[], phrase=None)
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return result


def combine(verdicts, primary_language, primary_transcript, approvers):
    """One decision from every verifier that heard the recording. A refusal, wait, change, question or staff
    request in the primary transcript or in the session language's free decoding vetoes approval for all of
    them; another language's free decoding vetoes on unambiguous refusal words only (LISTENER_VETO): a second
    person's English "no, wait" over Kannada consent is heard only by the English model. Only verifiers in
    ``approvers`` may approve."""
    own = [(primary_transcript, primary_language)] + [(v.free_text, v.language) for v in verdicts
                                                       if v.language == primary_language]
    vetoes = [c for c in (classify(t, lang) for t, lang in own if t) if c in VETO_ORDER]
    vetoes += [c for c in (listener_veto(v.free_text, v.language) for v in verdicts
                           if v.language != primary_language) if c]
    outcomes = []
    for verdict in verdicts:
        if vetoes:
            decision, reason = vetoes[0], "text_veto"
        elif verdict.language not in approvers:
            decision, reason = "listener", "veto_only"
        else:
            decision, reason = decide(verdict, [primary_transcript, verdict.free_text], verdict.language)
        outcomes.append({**verdict.summary(), "final": decision, "reason": reason})
    approved = [o for o in outcomes if o["final"] == "approve"]
    primary = next((o for o in outcomes if o["language"] == primary_language), None)
    if approved:
        decision = "approve"
    elif vetoes:
        decision = vetoes[0]
    elif primary:
        decision = primary["final"]
    else:
        decision = classify(primary_transcript)
        decision = "affirm_uncertain" if decision == "approve" else decision
    return {"decision": decision, "approved_by": [o["language"] for o in approved],
            "phrase": approved[0]["phrase"] if approved else None, "verifiers": outcomes}
