"""Keyless fallback when the browser has no usable voice in the selected language."""
import asyncio
import shutil
import struct

from .language import speech_text

VOICES = {"en-IN": "en", "hi-IN": "hi", "kn-IN": "kn"}


class LocalSynthesis:
    def __init__(self):
        self.binary = shutil.which("espeak-ng")
        self.worker = asyncio.Lock()

    def capability(self):
        return {"provider": "espeak-ng" if self.binary else None,
                "locales": list(VOICES) if self.binary else []}

    async def render(self, text, language):
        if not self.binary or self.worker.locked():
            return None
        async with self.worker:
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
