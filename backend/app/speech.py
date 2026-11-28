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

from .indic import IndicConformer
from .understanding import VOCABULARY, normalize

log = logging.getLogger("uvicorn.error")
LANGUAGES = {"en-IN": "en", "hi-IN": "hi", "kn-IN": "kn", "auto": "auto"}
DECODE_LOCALES = {"english": "en-IN", "hindi": "hi-IN", "kannada": "kn-IN"}
SOUTHERN_LABELS = {"telugu", "tamil", "malayalam"}


class SpeechProblem(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status, self.code = status, code


class SpeechProvider(Protocol):
    async def start(self): ...
    async def close(self): ...
    def capability(self) -> dict: ...
    async def transcribe(self, audio: bytes, language: str, *, review_pending: bool = False) -> dict: ...


class LocalWhisper:
    def __init__(self, settings):
        self.settings = settings
        self.indic = IndicConformer(settings.indic_models, settings.threads)
        self.process = None
        self.worker = asyncio.Lock()
        self.startup = None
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

    async def transcribe(self, audio, language, *, review_pending=False):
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
                        text = await asyncio.to_thread(self.indic.recognize, normalized, route, model)
                    except Exception as exc:
                        self.indic.disabled.add(route)
                        log.warning("Indic decoding unavailable for %s (%s). Using Whisper.", route, type(exc).__name__)
                    else:
                        result = analyze_indic(text, route, start)
                        if recovery:
                            # A different acoustic label can be genuine out-of-scope speech.
                            # Only explicit, non-mutating queries can bypass transcript review.
                            normalized_text = normalize(text)
                            result["needs_review"] |= (
                                normalized_text not in VOCABULARY["total"]
                                and normalized_text not in VOCABULARY["status"]
                            )
                        elif review_pending and normalize(text) in VOCABULARY["confirm"]:
                            await self._verify_consent(normalized, route, result)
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

    async def _verify_consent(self, normalized, locale, result):
        try:
            corroboration = analyze_transcript(await self._whisper(normalized, locale), locale)
        except SpeechProblem:
            return
        result["confirmation_confident"] = matching_consent(result, corroboration)


def kannada_candidate(detection):
    if detection.get("language") in SOUTHERN_LABELS:
        return True
    scores = detection.get("language_probabilities") or {}
    kannada = scores.get("kn", 0)
    return kannada > max(scores.get("hi", 0), scores.get("en", 0))


def matching_consent(result, corroboration):
    return (
        corroboration["confirmation_confident"]
        and normalize(corroboration["transcript"]) == normalize(result["transcript"])
    )


def stage_details(audio_format, normalized, start, converted, language):
    with wave.open(io.BytesIO(normalized)) as pcm:
        seconds = pcm.getnframes() / pcm.getframerate()
    return {"format": audio_format, "audio_seconds": round(seconds, 3), "language": language,
            "conversion_ms": round((converted - start) * 1000),
            "recognition_and_detection_ms": round((monotonic() - converted) * 1000)}


def expected_script(transcript, language):
    scripts = {"en-IN": ("LATIN",), "hi-IN": ("LATIN", "DEVANAGARI"), "kn-IN": ("LATIN", "KANNADA")}[language]
    letters = [unicodedata.name(char, "") for char in transcript if char.isalpha()]
    return bool(letters and "�" not in transcript and sum(name.startswith(scripts) for name in letters) / len(letters) >= .8)


def analyze_indic(transcript, language, start):
    if not any(char.isalpha() for char in transcript):
        raise SpeechProblem(422, "no_speech", "No clear speech was detected. Please try again.")
    if len(transcript) > 500:
        raise SpeechProblem(422, "long_transcript", "Try a shorter request.")
    # This CTC export has no token confidence. It can suggest cart changes but
    # never satisfies the server's confidence requirement for voice consent.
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
    safe_confirmation = confident and len(segments) == len(all_segments) and mean >= .80 and min(probabilities) >= .30
    return {"transcript": transcript, "language": language, "provider": "local",
            "needs_review": not confident, "confirmation_confident": safe_confirmation}
