#!/usr/bin/env python3
"""Run inside a network-isolated DineFlow container with an English WAV fixture."""
import io
import json
import subprocess
import sys
import time
import wave
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4


def call(path, body=None, content_type="application/json"):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    return urlopen(Request("http://127.0.0.1:3000/api/v1" + path, body,
                           {"Content-Type": content_type}), timeout=90).read()


def transcribe(audio, session):
    boundary = uuid4().hex
    data = (f'--{boundary}\r\nContent-Disposition: form-data; name="session_id"\r\n\r\n{session}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="voice"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n').encode() + audio + f"\r\n--{boundary}--\r\n".encode()
    return json.loads(call("/speech/transcribe", data, f"multipart/form-data; boundary={boundary}"))


def main():
    fixture, workdir = Path(sys.argv[1]), Path(sys.argv[1]).parent
    start = time.monotonic()
    while True:
        try:
            if json.loads(call("/health"))["speech"]["available"]:
                break
        except URLError:
            pass
        assert time.monotonic() - start < 30
        time.sleep(.25)
    print("Seconds from first health request to model ready:", round(time.monotonic() - start, 2))
    session = json.loads(call("/sessions", {"table_number": 12}))["session_id"]
    variants = [(fixture.name, fixture.read_bytes())]
    for suffix, encoder in (("m4a", "aac"), ("ogg", "libopus")):
        encoded = workdir / f"test.{suffix}"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", fixture,
                        "-c:a", encoder, encoded], check=True)
        variants.append((suffix, encoded.read_bytes()))
    for name, audio in variants:
        decoded = transcribe(audio, session)
        assert decoded["language"] == "en-IN" and not decoded["needs_review"], decoded
        assert "vegetarian" in decoded["transcript"].casefold(), decoded
        print(name, decoded["transcription_ms"], "ms")
    for locale, text in (("en-IN", "Your order is ready."), ("hi-IN", "आपका ऑर्डर तैयार है।"),
                         ("kn-IN", "ನಿಮ್ಮ ಆರ್ಡರ್ ಸಿದ್ಧವಾಗಿದೆ.")):
        start = time.monotonic()
        data = call("/speech/synthesize", {"language": locale, "text": text})
        with wave.open(io.BytesIO(data)) as audio:
            assert audio.getnframes() > audio.getframerate() / 4 and any(audio.readframes(audio.getnframes()))
        print(locale, "synthesis", round((time.monotonic() - start) * 1000), "ms", len(data), "bytes")
    assert not list(Path("/tmp").glob("dineflow-audio-*"))
    print("Network-isolated speech, synthesis and recording cleanup passed.")


if __name__ == "__main__":
    main()
