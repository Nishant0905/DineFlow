#!/usr/bin/env python3
"""Generate before/after speech synthesis samples from a running DineFlow instance.

Usage: python3 scripts/tts-sample.py [base_url] [output_dir]
Requires a running instance, e.g. `docker compose up` or the dev server, reachable at base_url
(default http://localhost:3000). Writes one WAV per phrase per language it can reach.
"""
import json
import sys
import urllib.request
from pathlib import Path

PHRASES = {
    "en-IN": [
        "Welcome! What would you like to order?",
        "Sure, I've added two masala dosas.",
        "Would you like anything to drink?",
        "Your total is three hundred and ninety rupees.",
        "Would you like me to place the order?",
        "Your order is ready.",
        "Sorry, did you want two dosas or three?",
        "We don't have paneer butter masala today, but paneer tikka is available.",
        # Pronunciation regression set: "total" and "order" repeated across real reply shapes.
        "Your total is 390 rupees.",
        "That brings your total to 390 rupees.",
        "Would you like to place your order?",
        "Your order has been confirmed.",
        "Your order is being prepared.",
        "Your order is ready.",
        "Let me review your order.",
        "Here is your order summary.",
        "Would you like to change your order?",
        "The total comes to 250 rupees.",
        # Common restaurant vocabulary, each in a short carrier sentence for natural prosody.
        "Welcome to our restaurant.",
        "What quantity would you like?",
        "Please confirm your order.",
        "Here's a recommendation for you.",
        "This dish is vegetarian.",
        "That item is available today.",
        "We've added one masala dosa.",
        "Would you like a paneer tikka?",
        "One filter coffee, coming up.",
        "Would you like an idli with that?",
        "The sambar is on the side.",
        "Would you like extra chutney?",
        "The biryani is a house specialty.",
        "That will be seventy five rupees.",
    ],
    "hi-IN": [
        "Namaste! Aap kya order karna chahenge?",
        "Theek hai, maine do masala dosa add kar diye.",
        "Aapka total teen sau nabbe rupaye hai.",
        "Kya main order place kar doon?",
        "Aapka order taiyaar hai.",
    ],
    "kn-IN": [
        "Namaskara! Nimage enu beku?",
        "Sari, eradu masala dose add madidenu.",
        "Nimma ottu moolya munnuru tombattu rupayi.",
        "Nimma order sidhavagide.",
    ],
}


def synthesize(base_url, language, text):
    request = urllib.request.Request(
        f"{base_url}/api/v1/speech/synthesize",
        data=json.dumps({"text": text, "language": language}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read()


def main():
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
    output_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "tts-samples")
    output_dir.mkdir(parents=True, exist_ok=True)
    for language, phrases in PHRASES.items():
        for index, text in enumerate(phrases):
            try:
                audio = synthesize(base_url, language, text)
            except Exception as exc:
                print(f"skip {language} [{index}]: {exc}")
                continue
            path = output_dir / f"{language}_{index}.wav"
            path.write_bytes(audio)
            print(f"wrote {path} ({len(audio)} bytes): {text!r}")


if __name__ == "__main__":
    main()
