import asyncio
import contextlib
import io
import logging
import math
import re
import shutil
import unicodedata
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Protocol

import httpx

from .consent_verifier import ConsentModels
from .indic import IndicConformer
from .understanding import VOCABULARY, has, normalize

log = logging.getLogger("uvicorn.error")
LANGUAGES = {"en-IN": "en", "hi-IN": "hi", "kn-IN": "kn", "auto": "auto"}
DECODE_LOCALES = {"english": "en-IN", "hindi": "hi-IN", "kannada": "kn-IN"}
SOUTHERN_LABELS = {"telugu", "tamil", "malayalam"}

# Vocabulary categories used only to decide whether a transcript reached through the uncertain
# "recovery" route below (see transcribe()) is plausible enough to act on -- this is routing
# confidence, never transaction authority. Order confirmation is gated unconditionally elsewhere:
# analyze_indic() never sets confirmation_confident for any indic-conformer result, recovered or
# not, and consent.issue() refuses a receipt without it. Nothing here can grant consent.
RECOVERY_READONLY = ("total", "status", "review", "cart", "price", "availability", "ingredients",
                     "allergy", "recommend", "browse", "help", "hello", "veg", "nonveg", "budget",
                     "breakfast", "starters", "mains", "beverages", "desserts")
# An explicit action verb makes a recovered transcript mutation-shaped no matter what else is in
# it. A bare dish mention with no verb at all is ambiguous -- treated as mutation-shaped too,
# matching how a bare dish name alone really does mean ADD_ITEM once routed (see understanding.py)
# -- but a dish mention alongside an explicit question word ("price of X", "do you have X") is a
# read-only query despite naming a dish, so RECOVERY_READONLY is still checked first for those.
RECOVERY_ACTION_VERBS = ("confirm", "cancel", "clear", "remove", "quantity", "add", "mild",
                         "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney",
                         "negated_add")
RECOVERY_DISH_MENTIONS = ("generic_dosa", "generic_biryani", "generic_paneer", "generic_chicken", "generic_tikka")
RECOVERY_CONSENT_SHAPED = ("confirm", "cancel")
# How decisively Kannada must lead Whisper's own full language distribution -- not just beat
# Hindi/English -- before a cart-changing recovered transcript is trusted without a review flag.
KANNADA_MARGIN_THRESHOLD = 0.4


class SpeechProblem(Exception):
    def __init__(self, status, code, detail, language=None):
        super().__init__(detail)
        # The customer's language when known: the API localizes the detail for cloud-assisted languages.
        self.status, self.code, self.language = status, code, language
        self.extra = None  # Diagnostics the client asked for (e.g. the consent report of a refused recording).
        self.report = None  # The consent report of a recording refused during a review (diagnostics, logs).


class SpeechProvider(Protocol):
    async def start(self): ...
    async def close(self): ...
    def capability(self) -> dict: ...
    async def transcribe(self, audio: bytes, language: str, *, review_pending: bool = False) -> dict: ...


class LocalWhisper:
    def __init__(self, settings):
        self.settings = settings
        self.indic = IndicConformer(settings.indic_models, settings.threads)
        self.consent = ConsentModels(self.indic, settings.consent_models, settings.threads, settings.consent_scope,
                                      settings.overlap_check)
        self.process = None
        self.worker = asyncio.Lock()
        self.startup = None
        self.monitor = None
        self.client = httpx.AsyncClient(base_url=f"http://127.0.0.1:{settings.port}",
                                        trust_env=False, timeout=settings.timeout)
        self.ready = False
        self.detail = "Local speech is starting."

    def capability(self):
        running = self.process is not None and self.process.returncode is None
        available = self.ready and running
        regional = self.indic.capability() if available else []
        locales = {
            locale: {"provider": "indic-conformer" if locale in regional else "whisper",
                     "experimental": locale != "en-IN",
                     "voice_confirmation": True}
            for locale in LANGUAGES if available and locale != "auto"
        }
        return {"provider": self.settings.provider, "available": available,
                "model": self.settings.model.stem, "automatic_detection": available, "indic_locales": regional, "locales": locales,
                "consent_verifier": self.consent.available() if available else [],
                "message": self.detail if running or not self.ready else "Local speech stopped."}

    async def start(self):
        if self.settings.provider != "local":
            self.detail = ("Local speech is disabled." if self.settings.provider == "disabled"
                           else "Unsupported speech provider. Set STT_PROVIDER=local for offline speech.")
            log.info(self.detail)
            return
        if not shutil.which(self.settings.binary) or not self.settings.model.is_file() or not shutil.which("ffmpeg"):
            self.detail = "Local speech requires whisper-server, the multilingual model and FFmpeg."
            log.warning(self.detail)
            return
        self.startup = asyncio.create_task(self._launch())
        if self.monitor is None:
            self.monitor = asyncio.create_task(self._watchdog())

    async def _watchdog(self):
        # whisper-server can die on its own (OOM, a native crash) between requests, not just
        # mid-request. Only the latter self-heals today (the timeout path in _whisper), so a
        # standalone death otherwise leaves speech permanently unavailable until something
        # restarts the whole process -- previously only a full Docker restart. Poll and relaunch.
        while True:
            await asyncio.sleep(10)
            await self._check_process()

    async def _check_process(self):
        if (self.ready and self.process is not None and self.process.returncode is not None
                and (self.startup is None or self.startup.done())):
            log.warning("Local Whisper exited unexpectedly (code %s). Restarting.", self.process.returncode)
            self.ready = False
            await self.start()
            return True
        return False

    async def _launch(self):
        self.ready = False
        self.detail = "Local speech is starting."
        try:
            self.process = await asyncio.create_subprocess_exec(
                self.settings.binary, "--host", "127.0.0.1", "--port", str(self.settings.port),
                "-m", str(self.settings.model.resolve()), "-t", str(self.settings.threads), "--no-gpu", "--suppress-nst",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            for _ in range(60):
                if self.process.returncode is not None:
                    break
                with contextlib.suppress(httpx.HTTPError):
                    response = await self.client.get("/", timeout=.3)
                    if response.is_success and self.process.returncode is None:
                        self.ready, self.detail = True, "Local multilingual Whisper is ready."
                        log.info(self.detail)
                        return
                await asyncio.sleep(.25)
        except OSError:
            pass
        self.detail = "Local Whisper could not load. Check its executable, model and port."
        log.warning(self.detail)
        await self._stop_process()

    async def _stop_process(self):
        self.ready = False
        if self.process and self.process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()
            await self.process.wait()

    async def close(self):
        if self.monitor:
            self.monitor.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.monitor
        if self.startup:
            self.startup.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.startup
        await self._stop_process()
        await self.client.aclose()

    async def _convert(self, audio, folder):
        source = Path(folder) / "upload"
        normalized = Path(folder) / "audio.wav"
        source.write_bytes(audio)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-protocol_whitelist", "file,pipe",
            "-f", self._format(audio), "-i", str(source), "-map", "0:a:0",
            "-t", str(self.settings.max_seconds + 1), "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(normalized),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            result = await asyncio.wait_for(proc.wait(), 12)
        except (TimeoutError, asyncio.CancelledError) as exc:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SpeechProblem(504, "audio_timeout", "Audio conversion timed out.") from exc
        if result:
            raise SpeechProblem(422, "invalid_audio", "The audio was damaged or contained no audio track.")
        with wave.open(str(normalized)) as wav:
            frames = wav.getnframes()
            if frames > self.settings.max_seconds * 16000:
                raise SpeechProblem(422, "audio_duration", "This recording exceeded the time limit.")
            samples = array("h", wav.readframes(frames))
        rms = math.sqrt(sum(n*n for n in samples) / max(1, frames))
        if frames < 4000 or rms < 45:
            raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")
        return normalized.read_bytes()

    async def _whisper(self, normalized, language, *, detect_only=False, probabilities=False):
        try:
            response = await self.client.post("/inference", files={
                "file": ("audio.wav", normalized, "audio/wav"),
                "language": (None, LANGUAGES[language]),
                "detect_language": (None, str(detect_only).lower()),
                "response_format": (None, "verbose_json"),
                "temperature": (None, "0"),
                "temperature_inc": (None, "0"),
                "suppress_non_speech": (None, "true"),
                "no_language_probabilities": (None, "false" if probabilities or self.settings.language_diagnostics else "true"),
            })
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            await self._stop_process()
            await self.start()
            raise SpeechProblem(504, "speech_timeout", "Transcription timed out. Try a shorter recording.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise SpeechProblem(503, "speech_failed", "Local transcription failed. Please try again.") from exc

    @staticmethod
    def _format(audio):
        if audio.startswith(b"\x1a\x45\xdf\xa3"):
            return "matroska"
        if audio.startswith(b"RIFF") and audio[8:12] == b"WAVE":
            return "wav"
        if audio[4:8] == b"ftyp":
            return "mov"
        if audio.startswith(b"OggS"):
            return "ogg"
        raise SpeechProblem(415, "audio_format", "Use WebM, MP4, Ogg or WAV audio.")

    async def transcribe(self, audio, language, *, review_pending=False, prior_language=None):
        audio_format = self._format(audio)
        if not self.capability()["available"]:
            raise SpeechProblem(503, "speech_unavailable", self.capability()["message"])
        if self.worker.locked():
            raise SpeechProblem(429, "speech_busy", "Local speech is busy. Please try again shortly.")
        start = monotonic()
        async with self.worker:
            with TemporaryDirectory(prefix="dineflow-audio-") as folder:
                normalized = await self._convert(audio, folder)
                converted = monotonic()
                acoustic_label = None
                recovery = False
                route = language
                if language == "auto" and (regional := self.indic.capability()):
                    detection = await self._whisper(normalized, "auto", detect_only=True)
                    acoustic_label = detection.get("language")
                    route = DECODE_LOCALES.get(acoustic_label, "auto")
                    if acoustic_label and route == "auto":
                        if "kn-IN" in regional:
                            if acoustic_label not in SOUTHERN_LABELS and "language_probabilities" not in detection:
                                detection = await self._whisper(normalized, "auto", detect_only=True, probabilities=True)
                            if kannada_candidate(detection):
                                route, recovery = "kn-IN", True
                        if not recovery:
                            raise SpeechProblem(422, "uncertain_language", "I couldn't identify a supported language. Please try a longer request.")
                model = self.indic.model(route)
                if model:
                    try:
                        text, lp = await asyncio.to_thread(self.indic.decode, normalized, route, model)
                    except Exception as exc:
                        self.indic.disabled.add(route)
                        log.warning("Indic decoding unavailable for %s (%s). Using Whisper.", route, type(exc).__name__)
                    else:
                        result = analyze_indic(text, route, start)
                        if recovery:
                            # A different acoustic label can be genuine out-of-scope speech, so a
                            # recovered route never grants transaction authority by itself --
                            # confirmation_confident stays False above regardless of this check.
                            # This only judges whether the transcript is plausible enough to act
                            # on at all, via the same deterministic vocabulary matching the
                            # conversation layer uses, not via Whisper's single-label guess.
                            normalized_text = normalize(text)
                            result["needs_review"] |= not recovery_trusted(normalized_text, detection, prior_language)
                        if review_pending:
                            # Consent is decided by the dedicated verifier alone (never by the transcript or the
                            # language route): see backend/app/consent_verifier.py.
                            await self._verify_consent(normalized, route, result, {route: lp} if lp is not None else None)
                        result["transcription_ms"] = round((monotonic() - start) * 1000)
                        result["diagnostics"] = stage_details(audio_format, normalized, start, converted, route)
                        result["diagnostics"].update({"acoustic_label": acoustic_label, "recovery": recovery})
                        return result
                    if recovery:
                        route = "auto"
                data = await self._whisper(normalized, route)
                if language == "auto":
                    language = DECODE_LOCALES.get(data.get("language"))
                    if language is None:
                        raise SpeechProblem(422, "uncertain_language", "I couldn't identify a supported language. Please try a longer request.")

        result = analyze_transcript(data, language)
        if review_pending:
            await self._verify_consent(normalized, language, result)
        result["transcription_ms"] = round((monotonic() - start) * 1000)
        result["diagnostics"] = stage_details(audio_format, normalized, start, converted, language)
        result["diagnostics"].update({
            "model": self.settings.model.stem,
            "decode_language": data.get("language"),
            "detected_language": data.get("detected_language"),
            "detected_language_probability": data.get("detected_language_probability"),
            "acoustic_label": acoustic_label,
        })
        return result

    async def _verify_consent(self, normalized, locale, result, cached=None):
        """Run the consent verifier on this recording while a review is pending. Only its "approve" makes the
        result confirmation_confident; every other outcome (including no available verifier) fails closed.
        The previous rule -- an exact IndicConformer phrase corroborated by an identical second Whisper decode --
        is retired: see docs/CONFIRMATION_RELIABILITY.md for why it rejected every regional confirmation."""
        try:
            verdict = await asyncio.to_thread(self.consent.check, normalized, locale, result["transcript"], cached)
        except Exception as exc:  # A verifier fault must never become consent.
            log.warning("Consent verification failed (%s); treating as unconfirmed.", type(exc).__name__)
            verdict = {"decision": "unverified", "approved_by": [], "verifiers": [], "error": type(exc).__name__}
        result["consent"] = verdict
        result["confirmation_confident"] = verdict["decision"] == "approve"


def kannada_candidate(detection):
    if detection.get("language") in SOUTHERN_LABELS:
        return True
    scores = detection.get("language_probabilities") or {}
    kannada = scores.get("kn", 0)
    return kannada > max(scores.get("hi", 0), scores.get("en", 0))


def kannada_margin(detection):
    """How far ahead Kannada is of every other language in Whisper's own full distribution,
    independent of whether Whisper's single-label guess happened to say "kannada". Zero
    unless Kannada is the outright top candidate across all languages, not just vs. Hindi and
    English -- a much stricter bar than kannada_candidate()'s bare majority check."""
    scores = detection.get("language_probabilities") or {}
    if not scores:
        return 0.0
    best_label, best_score = max(scores.items(), key=lambda item: item[1])
    if best_label != "kn":
        return 0.0
    runner_up = max((score for label, score in scores.items() if label != "kn"), default=0.0)
    return best_score - runner_up


def recovery_grounding(text):
    """Classify a recovered-route transcript by the kind of action it would trigger, using the
    same deterministic vocabulary the conversation layer matches against -- not a guess from
    script alone. Returns "mutation", "readonly" or None (no recognizable request at all)."""
    if any(has(text, key) for key in RECOVERY_ACTION_VERBS):
        return "mutation"
    if any(has(text, key) for key in RECOVERY_READONLY):
        return "readonly"
    if any(has(text, key) for key in RECOVERY_DISH_MENTIONS):
        return "mutation"
    return None


def recovery_trusted(text, detection, prior_language):
    """Whether a recovered-route transcript should be acted on without a review flag. A
    read-only request (price, status, total, availability, browsing, recommendations) changes
    nothing and is safe to trust once it's grounded in real restaurant vocabulary. A
    cart-changing request needs independent corroboration beyond the grounding itself --
    either a decisive acoustic lead for Kannada, or the session already being in Kannada last
    turn -- and a confirm/cancel-shaped transcript is never trusted here no matter what, since
    it borders consent (which is separately and unconditionally gated regardless of this)."""
    category = recovery_grounding(text)
    if category == "readonly":
        return True
    if category != "mutation" or any(has(text, key) for key in RECOVERY_CONSENT_SHAPED):
        return False
    return kannada_margin(detection) >= KANNADA_MARGIN_THRESHOLD or prior_language == "kn-IN"


def stage_details(audio_format, normalized, start, converted, language):
    with wave.open(io.BytesIO(normalized)) as pcm:
        seconds = pcm.getnframes() / pcm.getframerate()
    return {"format": audio_format, "audio_seconds": round(seconds, 3), "language": language,
            "conversion_ms": round((converted - start) * 1000),
            "recognition_and_detection_ms": round((monotonic() - converted) * 1000)}


SCRIPT_NAMES = {"en-IN": ("LATIN",), "hi-IN": ("LATIN", "DEVANAGARI"), "kn-IN": ("LATIN", "KANNADA"),
                "ml-IN": ("LATIN", "MALAYALAM"), "ta-IN": ("LATIN", "TAMIL"), "te-IN": ("LATIN", "TELUGU"),
                "gu-IN": ("LATIN", "GUJARATI"), "mr-IN": ("LATIN", "DEVANAGARI"), "bn-IN": ("LATIN", "BENGALI"),
                "pa-IN": ("LATIN", "GURMUKHI"), "od-IN": ("LATIN", "ORIYA")}


def expected_script(transcript, language):
    """Latin is always expected too: romanised speech and English words inside a regional sentence (codemix)."""
    scripts = SCRIPT_NAMES.get(language, ("LATIN",))
    letters = [unicodedata.name(char, "") for char in transcript if char.isalpha()]
    return bool(letters and "�" not in transcript and sum(name.startswith(scripts) for name in letters) / len(letters) >= .8)


def analyze_indic(transcript, language, start):
    if not any(char.isalpha() for char in transcript):
        raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")
    if len(transcript) > 500:
        raise SpeechProblem(422, "long_transcript", "Try a shorter request.")
    # Transcription alone never grants consent; only the consent verifier (run while a review is pending) can.
    return {"transcript": transcript, "language": language, "provider": "indic-conformer",
            "needs_review": not expected_script(transcript, language), "confirmation_confident": False,
            "transcription_ms": round((monotonic() - start) * 1000)}


def analyze_transcript(data, language):
    all_segments = data.get("segments", [])
    segments = [s for s in all_segments if s.get("no_speech_prob", 1) < .6]
    transcript = " ".join(s.get("text", "").strip() for s in segments).strip()
    if len(transcript) > 500:
        raise SpeechProblem(422, "long_transcript", "Try a shorter request.")
    if not re.search(r"[^\W\d_]", transcript, re.UNICODE) or re.fullmatch(r"[\[(].*[\])]", transcript):
        raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")

    probabilities = [w["probability"] for s in segments for w in s.get("words", [])
                     if w.get("word", "").strip() and isinstance(w.get("probability"), (int, float))]
    mean = sum(probabilities) / len(probabilities) if probabilities else 0
    # Review unexpected script or uncertain decoding. Final consent requires a higher threshold.
    confident = bool(expected_script(transcript, language) and mean >= .58 and min(probabilities) >= .08)
    # Whisper's word probabilities only decide whether the transcript is shown for review. They are not a
    # consent signal: short confirmations score low even when correct (docs/CONFIRMATION_RELIABILITY.md).
    return {"transcript": transcript, "language": language, "provider": "local",
            "needs_review": not confident, "confirmation_confident": False,
            "word_probability": {"mean": round(mean, 3), "min": round(min(probabilities), 3) if probabilities else 0}}
