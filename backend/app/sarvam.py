"""Optional Sarvam AI speech providers (docs/SARVAM.md). Never required: without SARVAM_API_KEY, or with
STT_PROVIDER=local, nothing here sends a byte anywhere.

- Speech to text (Saaras) wraps the local provider:
  hybrid  local first; the recording is sent to Sarvam only when local speech cannot produce a usable transcript.
  sarvam  Sarvam first; local speech whenever Sarvam is unavailable, over budget, rejecting the key or slow.
  Either way a pending order review (spoken consent) is always handled locally: a cloud transcript never
  feeds the consent verifier and never sets confirmation_confident.
- Text to speech (Bulbul v3, speaker "shubh") for every reply when TTS_PROVIDER=sarvam, English included; the local
  Piper voice (Alba) answers English when SARVAM_ENGLISH_VOICE=alba and whenever Bulbul is unavailable.

The key lives only in server memory and in the request header. It is never logged, returned, or stored.
Recordings are held in memory for the request and never written to disk by this module."""
import asyncio
import base64
import json
import logging
from dataclasses import replace
from datetime import datetime, timezone
from time import monotonic

import httpx

from .database import connection
from .languages import NATIVE as NATIVE_CODES, REGISTRY
from .speech import LocalWhisper, SpeechProblem, expected_script, stage_details

log = logging.getLogger("uvicorn.error")

# List prices (₹), December 2026, docs/SARVAM.md. Estimates only; Sarvam's dashboard is authoritative.
STT_MILLIPAISE_PER_SECOND = round(0.49 * 100 * 1000 / 60)    # ₹0.49 per minute, billed per second
TTS_MILLIPAISE_PER_CHAR = {"bulbul:v3": 300, "bulbul:v4-flash": 200}  # ₹3 / ₹2 per 1,000 characters
# Regional voice (docs/SARVAM.md, "Regional voice"). Bulbul v3 with speaker "shubh" -- the v3 voice the owner chose by
# ear (the comparison sent no speaker, and "shubh" is v3's default) -- for every regional language. v4 Flash is only
# used when SARVAM_TTS_MODEL names it. Speaker names are per model: a v3 name is rejected by v4 and vice versa.
DEFAULT_TTS_MODEL = "bulbul:v3"
TTS_DEFAULT_SPEAKER = {"bulbul:v3": "shubh", "bulbul:v4-flash": "shubh_enhi_ads"}
V3_SPEAKERS = frozenset("shubh aditya ritu priya neha rahul pooja rohan simran kavya amit dev ishita shreya ratan varun "
                        "manan sumit roopa kabir aayan ashutosh advait anand tanya tarun sunny mani gokul vijay shruti "
                        "suhani mohit kavitha rehan soham rupali".split())


def tts_voice(settings):
    """(model, speaker) actually sent to Bulbul. An unknown model is refused rather than silently swapped for another;
    a speaker that does not belong to the model falls back to that model's default speaker, with a warning."""
    model = settings.sarvam_tts_model if settings.sarvam_tts_model in TTS_MILLIPAISE_PER_CHAR else DEFAULT_TTS_MODEL
    speaker = (settings.sarvam_tts_speaker or "").strip().lower() or TTS_DEFAULT_SPEAKER[model]
    if model == "bulbul:v3" and speaker not in V3_SPEAKERS:
        speaker = TTS_DEFAULT_SPEAKER[model]
    return model, speaker
SARVAM_LOCALES = {**{code: code for code, l in REGISTRY.items() if l.sarvam_stt}, "auto": "unknown"}
# Bulbul speaks every regional registry language. English too unless SARVAM_ENGLISH_VOICE=alba (english_voice below).
REGIONAL_TTS_LOCALES = {code for code, l in REGISTRY.items() if l.sarvam_tts and code != "en-IN"}
TTS_LOCALES = REGIONAL_TTS_LOCALES | {"en-IN"}
ENGLISH_VOICES = {"bulbul", "alba"}


def english_voice(settings):
    """"bulbul": English replies use the same Bulbul v3 voice as the regional languages (the owner's choice in the
    final voice round: the male voice heard when an English reply was spoken in a regional session). "alba": the
    local Piper voice. Unknown values mean the default."""
    chosen = (getattr(settings, "sarvam_english_voice", "") or "").strip().lower()
    return chosen if chosen in ENGLISH_VOICES else "bulbul"


def tts_locales(settings):
    return TTS_LOCALES if english_voice(settings) == "bulbul" else REGIONAL_TTS_LOCALES
# Sarvam Conversations list prices (₹10 / 1M input, ₹25 / 1M output tokens, Dec 2026) in millipaise per token.
CHAT_MILLIPAISE_IN, CHAT_MILLIPAISE_OUT = 1.0, 2.5
STT_MODES = {"transcribe", "codemix"}
MAX_KEYTERMS = 50
RETRYABLE = {429, 500, 502, 503}
# Local outcomes after which hybrid mode asks Sarvam (the recording had speech, local could not use it).
HYBRID_FALLBACK = {"uncertain_language", "speech_failed", "speech_timeout", "speech_unavailable", "speech_busy"}


class CloudUnavailable(Exception):
    """Sarvam could not be used for this request; ``reason`` is a short, key-free label for diagnostics."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def retry_after(response, default, cap):
    """Seconds to wait from a Retry-After header, between 0.2 s and ``cap``; ``default`` without a usable header."""
    try:
        return max(0.2, min(cap, float(response.headers.get("retry-after", default))))
    except (TypeError, ValueError):
        return default


class Budget:
    """Monthly spend ceiling, persisted in SQLite so a restart does not reset it. Counters only."""

    def __init__(self, database, rupees):
        self.database, self.limit = database, rupees * 100 * 1000  # millipaise

    @staticmethod
    def month():
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def spent(self):
        with connection(self.database) as db:
            row = db.execute("SELECT COALESCE(SUM(cost_millipaise), 0) FROM provider_usage WHERE month=?",
                             (self.month(),)).fetchone()
        return row[0]

    def allows(self, estimate):
        return self.limit > 0 and self.spent() + estimate <= self.limit

    def record(self, service, units, cost, failed=False):
        with connection(self.database, write=True) as db:
            db.execute("""INSERT INTO provider_usage (month, service, requests, units, cost_millipaise, failures)
                          VALUES (?, ?, 1, ?, ?, ?)
                          ON CONFLICT(month, service) DO UPDATE SET requests=requests+1, units=units+excluded.units,
                          cost_millipaise=cost_millipaise+excluded.cost_millipaise, failures=failures+excluded.failures""",
                       (self.month(), service, units, cost, int(failed)))

    def summary(self):
        with connection(self.database) as db:
            rows = db.execute("SELECT service, requests, units, cost_millipaise, failures FROM provider_usage "
                              "WHERE month=?", (self.month(),)).fetchall()
        spent = sum(r["cost_millipaise"] for r in rows)
        return {"month": self.month(), "limit_rupees": self.limit / 100_000, "estimated_rupees": round(spent / 100_000, 2),
                "services": {r["service"]: {"requests": r["requests"], "units": r["units"], "failures": r["failures"]}
                             for r in rows}}


class SarvamClient:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.budget = Budget(settings.database, settings.sarvam_budget_rupees)
        # The key goes into this client's default headers and nowhere else.
        self.http = httpx.AsyncClient(base_url=settings.sarvam_base_url, timeout=settings.sarvam_timeout,
                                      headers={"api-subscription-key": settings.sarvam_key}, trust_env=False,
                                      transport=transport)
        self.blocked_until = 0.0  # Monotonic time before which Sarvam is not tried (invalid key, out of credit).
        self.blocked_reason = ""
        self.keyterms_supported = True

    @property
    def configured(self):
        return bool(self.settings.sarvam_key)

    def state(self):
        usable = self.configured and monotonic() >= self.blocked_until
        return {"configured": self.configured, "usable": usable,
                "blocked": None if usable or not self.configured else self.blocked_reason,
                "budget": self.budget.summary()}

    def _block(self, reason, seconds):
        self.blocked_until, self.blocked_reason = monotonic() + seconds, reason
        log.warning("Sarvam disabled for %d s: %s. Using local providers.", seconds, reason)

    async def _post(self, path, service, estimate, units, cost=None, timeout=None, **request):
        """One budgeted request with at most one retry (429 / 5xx). ``cost(data)`` gives the actual charge from the
        response (chat usage); otherwise the estimate is recorded. A failure is counted and never retried twice."""
        if not self.configured:
            raise CloudUnavailable("not_configured")
        if monotonic() < self.blocked_until:
            raise CloudUnavailable(self.blocked_reason)
        if not self.budget.allows(estimate):
            raise CloudUnavailable("budget_reached")
        if timeout is not None:
            request["timeout"] = timeout
        for attempt in range(2):
            try:
                response = await self.http.post(path, **request)
            except httpx.TimeoutException:
                await asyncio.to_thread(self.budget.record, service, 0, 0, True)
                raise CloudUnavailable("timeout") from None
            except httpx.HTTPError:
                await asyncio.to_thread(self.budget.record, service, 0, 0, True)
                raise CloudUnavailable("network") from None
            if response.status_code in RETRYABLE and attempt == 0:
                # A rate limit says how long to wait (Retry-After, seconds); honour it briefly rather than failing.
                await asyncio.sleep(retry_after(response, 1.0, 2.0) if response.status_code == 429 else 0.4)
                continue
            break
        status = response.status_code
        if status == 200:
            try:
                data = response.json()
            except ValueError:
                await asyncio.to_thread(self.budget.record, service, units, estimate, True)
                raise CloudUnavailable("bad_response") from None
            charged = estimate
            if cost is not None:
                try:
                    charged = cost(data)
                except (KeyError, TypeError, ValueError):
                    charged = estimate
            await asyncio.to_thread(self.budget.record, service, units, charged)
            return data
        await asyncio.to_thread(self.budget.record, service, 0, 0, True)
        if status in (401, 403):
            self._block("invalid_key", 3600)
            raise CloudUnavailable("invalid_key")
        if status == 402:
            self._block("insufficient_credit", 3600)
            raise CloudUnavailable("insufficient_credit")
        if status == 429:
            # Short: a rate limit is momentary. A long block made every cloud language answer "I can't understand"
            # for half a minute after a single 429 (Round 5 live run).
            self._block("rate_limited", round(max(2.0, retry_after(response, 5.0, 10.0))))
            raise CloudUnavailable("rate_limited")
        raise CloudUnavailable(f"http_{status}")

    async def transcribe(self, wav, seconds, language, keyterms=()):
        """``wav`` is 16 kHz mono PCM from the local converter (bounded by MAX_AUDIO_SECONDS, max 30 s at Sarvam)."""
        estimate = max(1, round(seconds)) * STT_MILLIPAISE_PER_SECOND
        mode = self.settings.sarvam_stt_mode if self.settings.sarvam_stt_mode in STT_MODES else "transcribe"
        form = {"model": self.settings.sarvam_stt_model, "language_code": SARVAM_LOCALES.get(language, "unknown")}
        if self.settings.sarvam_stt_model.startswith("saaras"):
            form["mode"] = mode
        terms = list(dict.fromkeys(keyterms))[:MAX_KEYTERMS]
        if terms and self.keyterms_supported and self.settings.sarvam_stt_model.startswith("saaras:v4"):
            form["keyterms"] = json.dumps(terms, ensure_ascii=False)
        try:
            data = await self._post("/speech-to-text", "stt", estimate, round(seconds),
                                    data=form, files={"file": ("audio.wav", wav, "audio/wav")})
        except CloudUnavailable as exc:
            if exc.reason in ("http_400", "http_422") and "keyterms" in form:
                self.keyterms_supported = False  # Request shape not accepted: retry once without context terms.
                return await self.transcribe(wav, seconds, language)
            raise
        transcript = str(data.get("transcript") or "").strip()
        detected = data.get("language_code")
        return transcript, detected, data.get("language_probability")

    async def chat(self, messages, schema, max_tokens=300, name="dineflow_turn"):
        """Sarvam Conversations with JSON-schema structured output. Returns the parsed object, or raises
        CloudUnavailable("bad_response" | "empty_response" | ...). Temperature 0: an interpreter, not a writer."""
        prompt_chars = sum(len(m["content"]) for m in messages)
        estimate = round(prompt_chars / 2 * CHAT_MILLIPAISE_IN + max_tokens * CHAT_MILLIPAISE_OUT) + 1
        body = {"model": self.settings.sarvam_chat_model, "messages": messages, "temperature": 0,
                "max_tokens": max_tokens,
                # JSON mode, not grammar-constrained decoding: with nullable fields the strict grammar was seen to
                # run away into whitespace until max_tokens (Dec 2026). The shape is in the prompt, and every answer
                # is validated by DineFlow (intelligence.validate) whatever the decoding mode.
                "response_format": {"type": "json_object"}}
        usage = lambda data: round(data["usage"]["prompt_tokens"] * CHAT_MILLIPAISE_IN
                                   + data["usage"]["completion_tokens"] * CHAT_MILLIPAISE_OUT) + 1
        data = await self._post("/v1/chat/completions", "chat", estimate, 1, cost=usage,
                                timeout=self.settings.sarvam_chat_timeout, json=body)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise CloudUnavailable("bad_response") from None
        if not content or not str(content).strip():
            raise CloudUnavailable("empty_response")
        text = str(content).strip()
        if text.startswith("```"):  # Tolerate a fenced answer; anything else must be bare JSON.
            text = text.strip("`").removeprefix("json").strip()
        try:
            parsed = json.loads(text)
        except ValueError:
            raise CloudUnavailable("malformed_output") from None
        if not isinstance(parsed, dict):
            raise CloudUnavailable("malformed_output")
        return parsed

    async def synthesize(self, text, language):
        if language not in tts_locales(self.settings):
            raise CloudUnavailable("unsupported_language")
        model, speaker = tts_voice(self.settings)
        # Millipaise per character x characters sent (Bulbul bills per character). This was divided by 1,000 before,
        # which recorded every voice reply at a thousandth of its price and let the monthly cap ignore TTS.
        estimate = min(len(text), 2500) * TTS_MILLIPAISE_PER_CHAR[model]
        body = {"text": text[:2500], "language_code": language, "model": model, "speaker": speaker}
        data = await self._post("/text-to-speech", "tts", estimate, len(text), json=body)
        try:
            audio = base64.b64decode(data["audios"][0])
        except (KeyError, IndexError, TypeError, ValueError):
            raise CloudUnavailable("bad_response") from None
        if audio[:4] != b"RIFF":
            raise CloudUnavailable("bad_response")
        return audio

    async def close(self):
        await self.http.aclose()


class CloudAssistedSpeech:
    """STT_PROVIDER=hybrid|sarvam. Wraps LocalWhisper, which keeps running for fallback and consent."""

    def __init__(self, settings, local_factory=LocalWhisper, transport=None):
        self.mode = settings.provider
        self.local = local_factory(replace(settings, provider="local"))
        self.cloud = SarvamClient(settings, transport)
        self.settings = settings
        self.keyterms = lambda: ()  # Set by the app to the current menu names (menu-aware recognition).
        # Set by the app: (transcript, language) -> a reason the transcript is not understood, or None. Drives the
        # improved hybrid's second opinion (docs/SARVAM.md, "Hybrid routing").
        self.second_opinion = lambda transcript, language: None
        # Set by the app: languages a detection may resolve to (enabled by the restaurant, possible in this profile).
        self.languages = lambda: NATIVE_CODES

    async def start(self):
        await self.local.start()
        if not self.cloud.configured:
            log.warning("STT_PROVIDER=%s but SARVAM_API_KEY is not set; local speech only.", self.mode)

    async def close(self):
        await self.local.close()
        await self.cloud.close()

    def capability(self):
        local = self.local.capability()
        cloud = self.cloud.state()
        available = local["available"] or (self.mode == "sarvam" and cloud["usable"])
        return {**local, "provider": self.mode, "available": available,
                "message": local["message"] if local["available"] else
                ("Cloud speech is available; local speech is not." if available else local["message"]),
                "cloud": {"provider": "sarvam", "model": self.settings.sarvam_stt_model, **cloud}}

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        if review_pending:  # Consent is local-only, whatever the mode.
            return await self._review(audio, language, prior_language)
        if self.mode == "sarvam":
            try:
                return await self._cloud(audio, language, None)
            except CloudUnavailable as exc:
                result = await self.local.transcribe(audio, language, prior_language=prior_language)
                result.setdefault("diagnostics", {})["cloud_fallback"] = exc.reason
                return result
        try:
            local = await self.local.transcribe(audio, language, prior_language=prior_language)
        except SpeechProblem as problem:
            if problem.code not in HYBRID_FALLBACK:
                raise
            try:
                return await self._cloud(audio, language, problem.code)
            except CloudUnavailable:
                raise problem from None
        why = await self.doubt(local, language, prior_language)
        if not why:
            return local
        try:
            cloud = await self._cloud(audio, language, why)
        except (CloudUnavailable, SpeechProblem) as exc:
            local.setdefault("diagnostics", {})["second_opinion"] = {"reason": why, "unavailable":
                                                                     getattr(exc, "reason", None) or exc.code}
            return local
        return await asyncio.to_thread(reconcile, local, cloud, why, self.second_opinion)

    async def _review(self, audio, language, prior_language):
        """A recording made while an order review is pending. Consent is decided only by the local verifier, so the
        local transcript always comes first and is kept whenever it carries a consent decision. In a cloud-assisted
        language (Malayalam, Tamil, Telugu...), which local speech cannot transcribe, anything else the customer
        says ("add one more coffee") is read by Saaras -- a cloud transcript never grants consent (no consent
        decision, confirmation_confident False), and a hosted rendering can never place an order
        (conversation.converse, ``rendered``)."""
        cloud_language = (self.mode in {"sarvam", "hybrid"} and prior_language in self.languages()
                          and prior_language not in NATIVE_CODES and self.cloud.configured)
        try:
            local = await self.local.transcribe(audio, language, review_pending=True, prior_language=prior_language)
        except SpeechProblem as problem:
            if not cloud_language:
                raise
            local, failure = None, problem
        if not cloud_language or (local and (local.get("consent") or {}).get("decision") in CONSENT_DECISIONS):
            return local
        try:
            cloud = await self._cloud(audio, language, "review_cloud_language")
        except (CloudUnavailable, SpeechProblem):
            if local is None:
                raise failure from None
            return local
        cloud["confirmation_confident"] = False
        cloud["diagnostics"]["review_local_transcript"] = local["transcript"] if local else None
        return cloud

    async def doubt(self, local, language, prior_language):
        """Why a successful local transcript deserves a second opinion (None: it does not)."""
        heard = local.get("language") or language
        if local.get("needs_review"):
            return "local_review"
        if heard in SCRIPT_CHECKED and not expected_script(local["transcript"], heard):
            return "wrong_script"
        if language == "auto" and prior_language and heard != prior_language and len(local["transcript"].split()) <= 3:
            return "language_inconsistency"
        try:
            return await asyncio.to_thread(self.second_opinion, local["transcript"], heard)
        except Exception:  # A checker failure must not lose the customer's turn.
            return None

    async def _cloud(self, audio, language, local_problem):
        start = monotonic()
        # Same validation as local speech (format, length, silence) before anything leaves the server.
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix="dineflow-audio-") as folder:
            wav = await self.local._convert(audio, folder)
        converted = monotonic()
        audio_format = self.local._format(audio)
        seconds = (len(wav) - 44) / 32000
        transcript, detected, probability = await self.cloud.transcribe(wav, seconds, language, self.keyterms())
        if not any(c.isalpha() for c in transcript):
            raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")
        if len(transcript) > 500:
            raise SpeechProblem(422, "long_transcript", "Try a shorter request.")
        if language == "auto":
            # A detection outside the offered languages (e.g. Gujarati for a Hindi speaker) is not trusted.
            language = detected if detected in self.languages() else None
            if language is None:
                raise SpeechProblem(422, "uncertain_language",
                                    "I couldn't identify a supported language. Please try a longer request.")
        result = {"transcript": transcript, "language": language, "provider": "sarvam",
                  # No per-word confidence is returned, so unusual script is always shown for review. A cloud
                  # transcript never grants consent.
                  "needs_review": not expected_script(transcript, language), "confirmation_confident": False,
                  "transcription_ms": round((monotonic() - start) * 1000)}
        result["diagnostics"] = stage_details(audio_format, wav, start, converted, language)
        result["diagnostics"].update({"model": self.settings.sarvam_stt_model, "cloud": True,
                                      "language_probability": probability, "local_problem": local_problem})
        return result


SCRIPT_CHECKED = {"en-IN", "hi-IN", "kn-IN"}
# Local consent outcomes that must reach the turn as they are (placing, refusing over overlap, asking again).
CONSENT_DECISIONS = {"approve", "overlap", "affirm_uncertain"}
NEGATION = ("not", "no", "don't", "dont", "without", "never", "nahi", "nahin", "mat", "नहीं", "मत", "बिना", "ಬೇಡ",
            "ಇಲ್ಲ", "beda", "illa", "வேண்டாம்", "വേണ്ട", "వద్దు")


def negated(text):
    words = text.lower().replace("n't", " not").replace(",", " ").replace(".", " ").split()
    return any(word in NEGATION for word in words)


def reconcile(local, cloud, why, checker):
    """Pick between two transcripts of the same audio. The cloud reading wins only if DineFlow understands it; a
    negation heard by either side is never dropped; any disagreement left is marked for review, so on a device it
    can only produce a question, never a cart change."""
    try:
        cloud_doubt = checker(cloud["transcript"], cloud["language"])
    except Exception:
        cloud_doubt = "checker_failed"
    alternatives = {"local": local["transcript"], "cloud": cloud["transcript"], "reason": why,
                    "cloud_doubt": cloud_doubt}
    same = " ".join(local["transcript"].casefold().split()).strip(" .?!।") == \
        " ".join(cloud["transcript"].casefold().split()).strip(" .?!।")
    if same:
        chosen = {**local, "needs_review": False}  # Two independent recognisers heard the same words.
        alternatives["chosen"] = "agreed"
    elif negated(local["transcript"]) != negated(cloud["transcript"]):
        chosen = local if negated(local["transcript"]) else cloud
        chosen = {**chosen, "needs_review": True}
        alternatives["chosen"] = "negation_kept"
    elif cloud_doubt is None:
        chosen = {**cloud, "needs_review": cloud.get("needs_review", False)}
        alternatives["chosen"] = "cloud"
    else:
        chosen = {**local, "needs_review": True}
        alternatives["chosen"] = "local_uncertain"
    chosen["confirmation_confident"] = False  # Never consent: review turns bypass this path entirely.
    chosen.setdefault("diagnostics", {})
    chosen["diagnostics"] = {**chosen["diagnostics"], "second_opinion": alternatives}
    return chosen


def speech_factory(settings):
    """provider_factory for create_app: local unless a cloud mode is explicitly configured."""
    if settings.provider in ("hybrid", "sarvam"):
        return CloudAssistedSpeech(settings)
    return LocalWhisper(settings)


class CloudAssistedSynthesis:
    """TTS_PROVIDER=sarvam: one Bulbul v3 voice for every reply -- regional languages and English (sent as en-IN) --
    unless SARVAM_ENGLISH_VOICE=alba keeps English on the local Piper voice. Any Bulbul failure falls back to the local
    voice (Piper for English, eSpeak NG for regional languages), and the fallback is reported, never cached."""

    def __init__(self, local, settings, transport=None):
        self.local, self.cloud = local, SarvamClient(settings, transport)
        self.settings = settings
        configured, chosen = settings.sarvam_tts_model, tts_voice(settings)
        if configured and configured not in TTS_MILLIPAISE_PER_CHAR:
            log.warning("SARVAM_TTS_MODEL=%s is not supported; using %s.", configured, chosen[0])
        if settings.sarvam_tts_speaker and settings.sarvam_tts_speaker.strip().lower() != chosen[1]:
            log.warning("SARVAM_TTS_SPEAKER=%s is not a %s speaker; using %s.", settings.sarvam_tts_speaker, *chosen)

    def capability(self):
        model, speaker = tts_voice(self.settings)
        return {**self.local.capability(), "cloud": {"provider": "sarvam", "locales": sorted(tts_locales(self.settings)),
                                                     "model": model, "speaker": speaker,
                                                     "english_voice": english_voice(self.settings),
                                                     **self.cloud.state()}}

    def identity(self, language):
        if language in tts_locales(self.settings) and self.cloud.configured and monotonic() >= self.cloud.blocked_until:
            model, speaker = tts_voice(self.settings)
            return {"provider": "sarvam", "model": model, "voice": speaker}
        return self.local.identity(language)

    async def render(self, text, language):
        return (await self.speak(text, language))[0]

    async def speak(self, text, language):
        reason = None
        if language in tts_locales(self.settings):
            model, speaker = tts_voice(self.settings)
            try:
                audio = await self.cloud.synthesize(text, language)
                return audio, {"language": language, "provider": "sarvam", "model": model, "voice": speaker,
                               "fallback_reason": None}
            except CloudUnavailable as exc:
                reason = f"sarvam_{exc.reason}"  # Shown in diagnostics; the local voice answers instead.
        return await self.local.speak(text, language, reason)

    async def close(self):
        await self.cloud.close()
