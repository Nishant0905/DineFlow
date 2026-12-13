"""Keyless speech synthesis: a natural local Piper voice where available, with an
eSpeak NG fallback for locales or hosts the neural voice does not cover."""
import asyncio
import logging
import shutil
import struct
from time import monotonic

from .language import speech_text
from .languages import NATIVE, REGISTRY
from .piper import PiperVoice

log = logging.getLogger("uvicorn.error")
# eSpeak NG voices for every registry language (languages.py): the always-available fallback, robotic but honest.
VOICES = {code: language.espeak for code, language in REGISTRY.items() if language.espeak}


class LocalSynthesis:
    def __init__(self, piper_model: str = "", threads: int = 2, piper_locale: str = ""):
        self.binary = shutil.which("espeak-ng")
        self.worker = asyncio.Lock()
        self.piper = PiperVoice(piper_model, threads, piper_locale)
        self.last_provider = None
        self.last_latency_ms = None

    def capability(self):
        neural = self.piper.capability()
        locales = [code for code in VOICES if code in NATIVE] if self.binary else list(neural)
        providers = [name for name, active in (("piper", neural), ("espeak-ng", self.binary)) if active]
        return {"provider": "+".join(providers) or None, "locales": locales,
                # Regional fallback voices for cloud-assisted languages (used only when Bulbul is unavailable).
                "fallback_locales": [code for code in VOICES if code not in NATIVE] if self.binary else [],
                "accent": self.piper.speech_locale if neural else None,
                "voice": self.piper.voice if neural else None,
                "voice_model": str(self.piper.folder) if neural and self.piper.folder else None,
                "last_synthesis": {"provider": self.last_provider, "latency_ms": self.last_latency_ms}}

    def identity(self, language):
        """What this provider intends to speak ``language`` with: the audio cache key and the diagnostics label."""
        if self.piper.model(language):
            return {"provider": "piper", "model": self.piper.model_name, "voice": self.piper.voice,
                    "accent": self.piper.speech_locale}
        if self.binary and language in VOICES:
            return {"provider": "espeak-ng", "model": f"espeak-ng:{VOICES[language]}", "voice": VOICES[language]}
        return None

    async def render(self, text, language):
        return (await self.speak(text, language))[0]

    async def speak(self, text, language, fallback_reason=None):
        """(audio or None, info). ``info`` names the provider, model and voice that actually produced the audio."""
        intended = self.identity(language)
        info = {"language": language, "fallback_reason": fallback_reason, **(intended or {})}
        try:
            # One synthesis at a time; a reply waits briefly rather than failing over to another voice.
            await asyncio.wait_for(self.worker.acquire(), 6)
        except TimeoutError:
            return None, {**info, "provider": None, "fallback_reason": "local_voice_busy"}
        try:
            start = monotonic()
            model = self.piper.model(language)
            if model:
                audio = await self._piper(text, language, model)
                if audio:
                    self.last_provider, self.last_latency_ms = "piper", round((monotonic() - start) * 1000)
                    return audio, info
                info["fallback_reason"] = "piper_failed"
            audio = await self._espeak(text, language)
            if audio:
                self.last_provider, self.last_latency_ms = "espeak-ng", round((monotonic() - start) * 1000)
                return audio, {**info, "provider": "espeak-ng", "model": f"espeak-ng:{VOICES[language]}",
                               "voice": VOICES[language], "accent": None}
            return None, {**info, "provider": None}
        finally:
            self.worker.release()

    async def _piper(self, text, language, model):
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self.piper.render, speech_text(text, language), language, model), 5)
        except (TimeoutError, asyncio.CancelledError) as exc:
            if isinstance(exc, asyncio.CancelledError):
                raise
            return None
        except Exception:
            self.piper.disabled = True
            log.warning("Piper synthesis failed; falling back to eSpeak NG.", exc_info=True)
            return None

    async def _espeak(self, text, language):
        if not self.binary:
            return None
        try:
            process = await asyncio.create_subprocess_exec(
                self.binary, "-v", f"{VOICES[language]}+f3", "--stdin", "--stdout",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            return None
        try:
            audio, _ = await asyncio.wait_for(process.communicate(speech_text(text, language).encode("utf-8")), 3)
        except (TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.wait()
            if isinstance(exc, asyncio.CancelledError):
                raise
            return None
        if process.returncode or len(audio) <= 44 or audio[:4] != b"RIFF" or audio[36:40] != b"data":
            return None
        # --stdout uses placeholder sizes because stdout is non-seekable.
        return (audio[:4] + struct.pack("<I", len(audio) - 8) + audio[8:40]
                + struct.pack("<I", len(audio) - 44) + audio[44:])


class CachedSynthesis:
    """A small in-memory cache of synthesized replies (never customer recordings), keyed by the exact voice identity
    -- provider, model, speaker, accent -- plus language and text. Changing the voice changes the key, so audio from
    a previous voice can never be served; audio produced by a fallback voice is never cached."""

    def __init__(self, inner, size=96):
        self.inner, self.size, self.entries = inner, size, {}
        self.hits = self.misses = 0
        self.last = {}

    def capability(self):
        inner = self.inner.capability()
        speakable = set(inner.get("locales") or []) | set(inner.get("fallback_locales") or []) | set(
            (inner.get("cloud") or {}).get("locales") or [] if (inner.get("cloud") or {}).get("configured") else [])
        # Every language the server can speak (its own voices first, Bulbul for regional ones): the browser plays the
        # server's recording for these and uses its built-in speech only if that fails.
        return {**inner, "server_locales": sorted(speakable), "cache": {"entries": len(self.entries), "hits": self.hits,
                                                     "misses": self.misses}, "last_playback": self.last}

    def identity(self, language):
        return self.inner.identity(language)

    async def render(self, text, language):
        return (await self.speak(text, language))[0]

    async def speak(self, text, language):
        intended = self.identity(language)
        key = (tuple(sorted((intended or {}).items())), language, speech_text(text, language))
        if intended and key in self.entries:
            self.hits += 1
            audio, info = self.entries.pop(key)
            self.entries[key] = (audio, info)  # Most recently used last.
            info = {**info, "cache": "hit"}
        else:
            self.misses += 1
            audio, info = await self.inner.speak(text, language)
            same_voice = intended and info.get("provider") == intended.get("provider") and \
                info.get("model") == intended.get("model") and info.get("voice") == intended.get("voice")
            info = {**info, "cache": "miss" if same_voice else "bypass"}
            if audio and same_voice:
                self.entries[key] = (audio, info)
                while len(self.entries) > self.size:
                    self.entries.pop(next(iter(self.entries)))
        self.last[language] = {k: info.get(k) for k in ("provider", "model", "voice", "cache", "fallback_reason")}
        return audio, info

    async def close(self):
        if hasattr(self.inner, "close"):
            await self.inner.close()
