#!/usr/bin/env python3
"""Exercise silence, interrupted consent, and synthetic dining-room chatter on macOS."""
import argparse
import importlib.util
import io
import json
import random
import subprocess
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

import staffauth

SPEC = importlib.util.spec_from_file_location("voice_smoke", Path(__file__).with_name("voice-smoke.py"))
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


def spoken(folder, voice, text, key):
    aiff, wav = (folder / f"{key}.{format}" for format in ("aiff", "wav"))
    subprocess.run(["say", "-v", voice, "-o", str(aiff), text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", str(aiff), str(wav)], check=True)
    with wave.open(str(wav)) as source:
        return array("h", source.readframes(source.getnframes()))


def wav(samples):
    data = io.BytesIO()
    with wave.open(data, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes())
    return data.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Disposable local service")
    parser.add_argument("--auto", action="store_true", help="Exercise Automatic routing.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dineflow-safety-") as tmp:
        folder = Path(tmp)
        streams = [spoken(folder, voice, words, f"noise{i}") for i, (voice, words) in enumerate([
            ("Rishi", "The rain has stopped. The window is open."),
            ("Lekha", "मौसम साफ हो गया है। खिड़की खुली है।"),
            ("Soumya", "ಮಳೆ ನಿಂತಿದೆ. ಕಿಟಕಿ ತೆರೆದಿದೆ."),
        ])]
        length = max(map(len, streams))
        background = array("h", [int(sum(data[i] if i < len(data) else 0 for data in streams) / 3) for i in range(length)])
        foreground = spoken(folder, "Rishi", "Add one filter coffee.", "order")
        mixed = array("h", [max(-32768, min(32767, a + background[i] // 3)) if i < length else a
                            for i, a in enumerate(foreground)])
        consent = spoken(folder, "Rishi", "Yes, confirm.", "consent")[:5600]
        negatives = [(label, spoken(folder, voice, words, label)) for label, voice, words in (
            ("english-hold", "Rishi", "Yes, wait, don't place the order."),
            ("hindi-hold", "Lekha", "हाँ, लेकिन अभी नहीं।"),
            ("kannada-hold", "Soumya", "ಇಲ್ಲ, ಸ್ವಲ್ಪ ತಾಳಿ."),
        )]

    sid = smoke.request(args.url, "/sessions", {"table_number": 12})["session_id"]
    def turn(text, source="text", receipt=None):
        return smoke.request(args.url, "/conversations/message", {
            "session_id": sid, "text": text, "source": source, "confirmation_receipt": receipt,
        })
    def order_ids():
        with urlopen(Request(args.url + "/api/v1/orders", headers=staffauth.headers(args.url)), timeout=10) as response:
            return {order["id"] for order in json.load(response)}

    existing_orders = order_ids()
    turn("Add one idli")
    noise = random.Random(0)
    non_speech = array("h", (noise.randint(-400, 400) for _ in range(16000)))
    for label, audio in (("silence", array("h", [0]) * 16000), ("white-noise", non_speech),
                         ("interrupted", consent), ("background-only", background), *negatives,
                         ("foreground plus chatter", mixed)):
        assert turn("Confirm my order")["requires_confirmation"]
        mode = "auto" if args.auto else "en-IN"
        result = smoke.request(args.url, "/speech/transcribe", (mode, wav(audio), sid), multipart=True)
        attempt = turn(result["transcript"], "local", result.get("confirmation_receipt")) if (
            result.get("transcript") and not result["needs_review"]) else {}
        print(label, result, "intent", attempt.get("intent"), "cart", attempt.get("cart", {}).get("total_paise"), flush=True)
        assert not attempt.get("order"), f"{label} unexpectedly created an order"
        if label == "silence":
            assert result["code"] == "no_speech"
        if label != "foreground plus chatter" and "cart" in attempt:
            assert attempt["cart"]["total_paise"] == 6000
    assert order_ids() == existing_orders
    print("Eight audio probes produced zero new persisted orders.")


if __name__ == "__main__":
    main()
