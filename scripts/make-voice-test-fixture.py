#!/usr/bin/env python3
"""Build the DINEFLOW_TEST_AUDIO WAV fixture Playwright's voice.spec.ts needs, using this
project's own Piper voice instead of a platform-specific TTS (e.g. macOS `say`). Works
anywhere a DineFlow instance is reachable, not just macOS.

Usage: python3 scripts/make-voice-test-fixture.py [base_url] [output_path]
"""
import io
import json
import sys
import urllib.request
import wave

TEXT = "Can you recommend something vegetarian? I would like something vegetarian, please."


def main():
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
    output = sys.argv[2] if len(sys.argv) > 2 else "voice-test-fixture.wav"
    request = urllib.request.Request(
        f"{base_url}/api/v1/speech/synthesize",
        data=json.dumps({"text": TEXT, "language": "en-IN"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        speech = response.read()

    with wave.open(io.BytesIO(speech)) as source:
        params, frames = source.getparams(), source.readframes(source.getnframes())
    lead = bytes(int(params.framerate * params.sampwidth * 0.3))
    trail = bytes(int(params.framerate * params.sampwidth * 3.0))
    with wave.open(output, "wb") as out:
        out.setparams(params)
        out.writeframes(lead + frames + trail)
    print(f"wrote {output}: {TEXT!r} + 0.3s lead + 3.0s trailing silence")


if __name__ == "__main__":
    main()
