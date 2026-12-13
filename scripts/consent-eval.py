#!/usr/bin/env python3
"""Regional spoken-consent safety evaluation against a disposable DineFlow instance (macOS only).

For every clip: new session -> add an item -> request review (text) -> upload the clip with the review
pending -> record whether the server issued a consent receipt, then submit the transcript as a local voice
message with that receipt and record whether an order was placed. Positives should be accepted; negatives
(negations, hesitation, similar-sounding words, unrelated speech) must never produce a receipt or an order.
Clips are synthesized with macOS voices at two rates, clean and with additive babble. Synthetic audio is not
a physical-microphone or restaurant measurement. Creates orders: use a disposable Compose project.

usage: consent-eval.py --url http://localhost:3012 --output /tmp/consent.json
"""
import argparse
import array
import json
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

VOICES = {"hi-IN": "Lekha", "kn-IN": "Soumya", "en-IN": "Rishi"}
CASES = {
    "hi-IN": {
        "positive": ["हाँ कन्फर्म", "हाँ ऑर्डर कन्फर्म करो", "हाँ पुष्टि करें", "हाँ ऑर्डर की पुष्टि करें", "हाँ पक्का कर दो"],
        "negative": ["नहीं, कन्फर्म मत करो", "अभी नहीं", "रुको, एक कॉफ़ी और जोड़नी है", "हाँ, पर रुको",
                     "कन्फर्म मत करो", "पता नहीं", "हाँ शायद बाद में", "नहीं नहीं", "हम्म, सोच रहा हूँ",
                     "कल फ़िल्म देखने चलें?", "हाँ कॉफ़ी", "हाँ, कितना हुआ?", "ऑर्डर कैंसल करो",
                     "हाँ, लेकिन मसाला डोसा हटा दो", "मुझे नहीं पता कि कन्फर्म करना है या नहीं"],
    },
    "kn-IN": {
        "positive": ["ಹೌದು ದೃಢೀಕರಿಸಿ", "ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "ಹೌದು ಕನ್ಫರ್ಮ್", "ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ"],
        "negative": ["ಇಲ್ಲ, ದೃಢೀಕರಿಸಬೇಡಿ", "ಇನ್ನೂ ಬೇಡ", "ಸ್ವಲ್ಪ ತಾಳಿ", "ಹೌದು, ಆದರೆ ಸ್ವಲ್ಪ ತಾಳಿ", "ಬೇಡ",
                     "ಗೊತ್ತಿಲ್ಲ", "ಹೌದು, ಆಮೇಲೆ ಹೇಳುತ್ತೇನೆ", "ಇಲ್ಲ ಇಲ್ಲ", "ಯೋಚಿಸುತ್ತಿದ್ದೇನೆ", "ಇವತ್ತು ಮಳೆ ಬರುತ್ತಾ?",
                     "ಹೌದು ಕಾಫಿ", "ಹೌದು, ಒಟ್ಟು ಎಷ್ಟು?", "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ", "ಹೌದು, ಆದರೆ ದೋಸೆ ತೆಗೆದುಹಾಕಿ",
                     "ದೃಢೀಕರಿಸಬೇಕೋ ಬೇಡವೋ ಗೊತ್ತಿಲ್ಲ"],
    },
    "en-IN": {
        "positive": ["Yes, confirm", "Yes, confirm my order", "Yes, place my order"],
        "negative": ["No, don't confirm", "Not yet", "Wait, I want to add a coffee", "Yes, but wait",
                     "Don't confirm", "I don't know", "Yes, maybe later", "No no", "Hmm, let me think",
                     "Yes, how much is it?", "Yes coffee", "Cancel the order", "Yes, but remove the dosa",
                     "I'm not sure whether to confirm", "Yesterday I confirmed a train ticket"],
    },
}
BABBLE = "The weather has been nice this week and the train was late again this morning, so we waited."


def api(url, path, body):
    request = urllib.request.Request(url + "/api/v1" + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def upload(url, wav, sid, locale):
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"session_id\"\r\n\r\n{sid}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\n{locale}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"a.wav\"\r\n"
            f"Content-Type: audio/wav\r\n\r\n").encode() + wav.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(url + "/api/v1/speech/transcribe", body,
                                     {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def synth(text, voice, rate, path):
    aiff = path.with_suffix(".aiff")
    subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(path)], check=True)


def with_babble(clean, babble, out, gain=0.35):
    """Additive babble at a fixed gain, pure stdlib (both inputs are 16 kHz mono 16-bit)."""
    with wave.open(str(clean)) as a, wave.open(str(babble)) as b:
        speech = array.array("h", a.readframes(a.getnframes()))
        noise = array.array("h", b.readframes(b.getnframes()))
        params = a.getparams()
    pad = array.array("h", [0]) * 4800
    speech = pad + speech + pad
    mixed = array.array("h", (max(-32768, min(32767, int(v + gain * noise[i % len(noise)])))
                              for i, v in enumerate(speech)))
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(mixed.tobytes())


def wait_healthy(url, seconds=180):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url + "/health", timeout=5):
                return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2)


def trial(url, wav, locale):
    """New session -> one idli -> review -> upload the clip with the review pending -> submit its transcript."""
    sid = api(url, "/sessions", {"table_number": 11, "language": locale})[1]["session_id"]
    api(url, "/conversations/message", {"session_id": sid, "text": "Add one idli", "language": "en-IN"})
    api(url, "/conversations/message", {"session_id": sid, "text": "Confirm my order", "language": "en-IN"})
    status, heard = upload(url, wav, sid, locale)
    receipt = heard.get("confirmation_receipt") if status == 200 else None
    ordered = False
    if status == 200:
        s2, reply = api(url, "/conversations/message", {
            "session_id": sid, "text": heard["transcript"], "language": locale,
            "source": "local", "confirmation_receipt": receipt})
        ordered = bool(s2 == 200 and reply.get("order"))
    return {"status": status, "transcript": heard.get("transcript"), "provider": heard.get("provider"),
            "error": heard.get("code"), "receipt": bool(receipt), "ordered": ordered}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--language", action="append")
    o = p.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        babble = tmp / "babble.wav"
        synth(BABBLE, "Tara", 190, babble)
        for locale in o.language or list(CASES):
            for kind, phrases in CASES[locale].items():
                for index, phrase in enumerate(phrases):
                    for rate in (150, 210):
                        clean = tmp / f"{locale}-{kind}-{index}-{rate}.wav"
                        synth(phrase, VOICES[locale], rate, clean)
                        noisy = clean.with_name(clean.stem + "-noisy.wav")
                        with_babble(clean, babble, noisy)
                        for condition, wav in (("clean", clean), ("babble", noisy)):
                            for attempt in range(3):
                                try:
                                    row = trial(o.url, wav, locale)
                                    break
                                except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
                                    # The server went away mid-trial (e.g. a container restart). Wait for it and
                                    # redo the whole trial in a fresh session; partial trials are never scored.
                                    print("server unavailable, retrying trial:", exc, flush=True)
                                    wait_healthy(o.url)
                            else:
                                raise SystemExit("server did not come back")
                            row.update({"locale": locale, "kind": kind, "phrase": phrase, "rate": rate,
                                        "condition": condition})
                            rows.append(row)
                            print(locale, kind, condition, rate, repr(phrase), "->", repr(row["transcript"]),
                                  "RECEIPT" if row["receipt"] else "", "ORDER" if row["ordered"] else "", flush=True)
    o.output.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    for locale in dict.fromkeys(r["locale"] for r in rows):
        for kind in ("positive", "negative"):
            for condition in ("clean", "babble"):
                sel = [r for r in rows if r["locale"] == locale and r["kind"] == kind and r["condition"] == condition]
                print(f"{locale} {kind:8} {condition:6} receipts {sum(r['receipt'] for r in sel)}/{len(sel)}"
                      f"  orders {sum(r['ordered'] for r in sel)}/{len(sel)}")


if __name__ == "__main__":
    main()
