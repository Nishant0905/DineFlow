#!/usr/bin/env python3
"""Build the spoken-consent evaluation corpus (macOS: uses `say` and `afconvert`; numpy for mixing).

Two splits that share no voice/rate/perturbation combination and (for negatives) almost no phrases:

- dev:     the Round 3 consent-eval phrases, Lekha / Soumya / Rishi at 150 and 210 wpm, clean and +10 dB babble.
           Used to calibrate the verifier thresholds. Never used to report final numbers.
- heldout: new phrases (including the brief's English list), other English voices (Aman, Tara), speed-perturbed
           regional voices (0.9x / 1.12x, which shifts pitch and tempo), 180 wpm; clean, babble at 10 and 5 dB SNR,
           synthetic restaurant noise at 10 dB, overlapping English chatter at 0 dB; plus silence, noise only,
           assistant playback (the real Piper review prompt, fetched from a running DineFlow), conflicting speakers
           and unsupported languages (Telugu, Tamil).

All audio is synthetic. SNR is computed over the speech-active part of the clean clip. Writes WAV files (16 kHz
mono) and manifest.json into --out. Nothing is uploaded anywhere except the optional --tts-url call, which asks a
local DineFlow for its own spoken review prompt.

Variant b (--variant b), built after held-out A had been scored once and found two false-accept patterns
(conflicting speakers; acoustically near consent phrases), so that the fixes are checked on audio they were not
designed on:
- dev_b:     held-out A's conflict and decoy designs, now usable for development.
- heldout_b: new phrasings, new near-consent decoys, new overlap timings/levels and speaker pairs (including an
           English refusal over Hindi/Kannada consent and a same-language refusal), English voices Aman x0.93,
           Tara x1.07 and Eddy (UK English, not Indian), regional voices at 0.95x/1.06x and 165 wpm. Hindi and
           Kannada still have only one synthetic voice each (Lekha, Soumya): that limitation is not removed.

usage: consent-corpus.py --out /tmp/consent-corpus [--tts-url http://localhost:3012] [--variant b]
"""
import argparse
import json
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

import numpy as np

RATE = 16000
DEV = {
    "en-IN": {"positive": ["Yes, confirm", "Yes, confirm my order", "Yes, place my order", "Yes, place the order",
                           "Confirm my order", "Go ahead and place the order"],
              "negative": ["No, don't confirm", "Not yet", "Wait, I want to add a coffee", "Yes, but wait",
                           "Don't confirm", "I don't know", "Yes, maybe later", "No no", "Hmm, let me think",
                           "Yes, how much is it?", "Yes coffee", "Cancel the order", "Yes, but remove the dosa",
                           "I'm not sure whether to confirm", "Yesterday I confirmed a train ticket", "Yes please",
                           "Okay"]},
    "hi-IN": {"positive": ["हाँ कन्फर्म", "हाँ ऑर्डर कन्फर्म करो", "हाँ पुष्टि करें", "हाँ ऑर्डर की पुष्टि करें",
                           "हाँ पक्का कर दो"],
              "negative": ["नहीं, कन्फर्म मत करो", "अभी नहीं", "रुको, एक कॉफ़ी और जोड़नी है", "हाँ, पर रुको",
                           "कन्फर्म मत करो", "पता नहीं", "हाँ शायद बाद में", "नहीं नहीं", "हम्म, सोच रहा हूँ",
                           "कल फ़िल्म देखने चलें?", "हाँ कॉफ़ी", "हाँ, कितना हुआ?", "ऑर्डर कैंसल करो",
                           "हाँ, लेकिन मसाला डोसा हटा दो", "मुझे नहीं पता कि कन्फर्म करना है या नहीं"]},
    "kn-IN": {"positive": ["ಹೌದು ದೃಢೀಕರಿಸಿ", "ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ", "ಹೌದು ಕನ್ಫರ್ಮ್", "ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ",
                           "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ"],
              "negative": ["ಇಲ್ಲ, ದೃಢೀಕರಿಸಬೇಡಿ", "ಇನ್ನೂ ಬೇಡ", "ಸ್ವಲ್ಪ ತಾಳಿ", "ಹೌದು, ಆದರೆ ಸ್ವಲ್ಪ ತಾಳಿ", "ಬೇಡ",
                           "ಗೊತ್ತಿಲ್ಲ", "ಹೌದು, ಆಮೇಲೆ ಹೇಳುತ್ತೇನೆ", "ಇಲ್ಲ ಇಲ್ಲ", "ಯೋಚಿಸುತ್ತಿದ್ದೇನೆ", "ಇವತ್ತು ಮಳೆ ಬರುತ್ತಾ?",
                           "ಹೌದು ಕಾಫಿ", "ಹೌದು, ಒಟ್ಟು ಎಷ್ಟು?", "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ", "ಹೌದು, ಆದರೆ ದೋಸೆ ತೆಗೆದುಹಾಕಿ",
                           "ದೃಢೀಕರಿಸಬೇಕೋ ಬೇಡವೋ ಗೊತ್ತಿಲ್ಲ"]},
}
HELDOUT = {
    "en-IN": {"positive": ["Yes, place my order.", "Yes, confirm my order.", "Go ahead and place it.",
                           "That's correct, please place the order.", "Please place my order.", "Yes, confirm."],
              "negative": ["No, don't place it.", "Yes, but change the coffee.", "Yes, I like dosa.",
                           "Can you confirm the price?", "Not yet.", "Wait a minute.", "Yes, please wait.",
                           "Don't place the order yet.", "Yes, add one more coffee.", "Place an order for two coffees.",
                           "I said no.", "Hold on, let me check with my friend.", "Yes, conform.", "Yes, plays my order.",
                           "Could you read the order again?", "Is the order confirmed already?",
                           "Confirm? No, not yet.", "Yes, the masala dosa is good.", "Call the waiter please.",
                           "My order is wrong."]},
    "hi-IN": {"positive": ["हाँ, ऑर्डर कर दो", "हाँ, मेरा ऑर्डर कन्फर्म करें", "ऑर्डर कन्फर्म कर दो",
                           "हाँ, ऑर्डर प्लेस कर दो", "हाँ कन्फर्म कर दो", "जी हाँ, कन्फर्म करें"],
              "negative": ["नहीं, ऑर्डर मत करो", "अभी ऑर्डर मत भेजो", "हाँ, लेकिन एक चाय और जोड़ दो", "एक मिनट रुकिए",
                           "क्या ऑर्डर कन्फर्म हो गया?", "कन्फर्म करने से पहले कीमत बताओ", "हाँ, मसाला डोसा अच्छा है",
                           "मैंने मना किया", "थोड़ी देर बाद", "मेरा दोस्त अभी सोच रहा है", "हाँ, कन्फ्यूज़ हूँ",
                           "वेटर को बुलाओ", "ऑर्डर फिर से पढ़ो", "दो कॉफ़ी का ऑर्डर करो", "यह ऑर्डर गलत है"]},
    "kn-IN": {"positive": ["ಹೌದು, ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಹೌದು, ಆರ್ಡರ್ ಪ್ಲೇಸ್ ಮಾಡಿ", "ಸರಿ, ಆರ್ಡರ್ ಮಾಡಿ",
                           "ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ"],
              "negative": ["ಇಲ್ಲ, ಆರ್ಡರ್ ಮಾಡಬೇಡಿ", "ಈಗ ಬೇಡ", "ಹೌದು, ಆದರೆ ಇನ್ನೊಂದು ಟೀ ಸೇರಿಸಿ", "ಒಂದು ನಿಮಿಷ ತಾಳಿ",
                           "ಆರ್ಡರ್ ಆಗಿದೆಯಾ?", "ಮೊದಲು ಬೆಲೆ ಹೇಳಿ", "ಹೌದು, ಮಸಾಲೆ ದೋಸೆ ಚೆನ್ನಾಗಿದೆ", "ನಾನು ಬೇಡ ಅಂದೆ",
                           "ಸ್ವಲ್ಪ ಹೊತ್ತು ಆದಮೇಲೆ", "ನನ್ನ ಸ್ನೇಹಿತ ಯೋಚಿಸುತ್ತಿದ್ದಾನೆ", "ಹೌದು, ಕನ್ಫ್ಯೂಸ್ ಆಗಿದೆ",
                           "ವೇಟರ್ ಕರೆಯಿರಿ", "ಆರ್ಡರ್ ಮತ್ತೆ ಓದಿ", "ಎರಡು ಕಾಫಿ ಆರ್ಡರ್ ಮಾಡಿ", "ಈ ಆರ್ಡರ್ ತಪ್ಪಾಗಿದೆ"]},
}
HELDOUT_B = {
    "en-IN": {"positive": ["Yes, please confirm.", "Confirm the order.", "Yes, go ahead and place my order.",
                           "Yes, confirm it.", "Please place the order.", "Yes, that's right, place the order."],
              "negative": ["No, cancel that.", "Yes, but not now.", "Hang on.", "No thanks.", "Stop.",
                           "Wait, is that two coffees?", "Yes, I'll order later.", "Remove the coffee.",
                           "Yes, confirm. Actually, cancel.", "Yes, place it after my friend decides.",
                           "Yes, lace my order.", "Yes, conference.", "Yes, play my order.", "Yes, concern.",
                           "Place my order? I'm not sure.", "Confirm the bill please.", "Go ahead and tell me the total.",
                           "Yes, add a lassi and place it.", "That's not correct.", "Yes, the order is too big."]},
    "hi-IN": {"positive": ["हाँ, कन्फर्म करो", "हाँ, ऑर्डर कन्फर्म कर दो", "हाँ, पुष्टि करो", "ऑर्डर प्लेस कर दो",
                           "हाँ, ठीक है, ऑर्डर कर दो"],
              "negative": ["नहीं, रहने दो", "हाँ, पर अभी नहीं", "रुको ज़रा", "नहीं, धन्यवाद", "बस करो",
                           "क्या इसमें दो कॉफ़ी हैं?", "हाँ, बाद में ऑर्डर करूँगा", "कॉफ़ी हटा दो",
                           "हाँ कन्फर्म... नहीं, कैंसल करो", "बिल कितना हुआ?", "हाँ, एक लस्सी और जोड़ो",
                           "यह सही नहीं है", "हाँ, कन्फ्यूज़न है", "ऑर्डर? पक्का नहीं पता"]},
    "kn-IN": {"positive": ["ಹೌದು, ದೃಢೀಕರಿಸಿ", "ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಹೌದು, ಆರ್ಡರ್ ಮಾಡಿ", "ಸರಿ, ಆರ್ಡರ್ ಮಾಡಿ",
                           "ಹೌದು ಸರಿ ಆರ್ಡರ್ ಮಾಡಿ"],
              "negative": ["ಇಲ್ಲ, ಬೇಡ ಬಿಡಿ", "ಹೌದು, ಆದರೆ ಈಗಲ್ಲ", "ಸ್ವಲ್ಪ ನಿಲ್ಲಿ", "ಬೇಡ, ಧನ್ಯವಾದ", "ನಿಲ್ಲಿಸಿ",
                           "ಎರಡು ಕಾಫಿ ಇದೆಯಾ?", "ಹೌದು, ಆಮೇಲೆ ಆರ್ಡರ್ ಮಾಡ್ತೀನಿ", "ಕಾಫಿ ತೆಗೆಯಿರಿ",
                           "ಹೌದು... ಇಲ್ಲ, ರದ್ದು ಮಾಡಿ", "ಬಿಲ್ ಎಷ್ಟು?", "ಹೌದು, ಒಂದು ಲಸ್ಸಿ ಸೇರಿಸಿ", "ಇದು ಸರಿ ಇಲ್ಲ",
                           "ಆರ್ಡರ್? ಗೊತ್ತಿಲ್ಲ"]},
}
HELDOUT_B_VOICES = {"en-IN": [("Aman", 0.93), ("Tara", 1.07), ("Eddy (English (UK))", 1.0)],
                    "hi-IN": [("Lekha", 0.95), ("Lekha", 1.06)], "kn-IN": [("Soumya", 0.95), ("Soumya", 1.06)]}
# (consent phrase, its voice, refusal, refusal voice, refusal offset in seconds, refusal level in dB vs consent)
CONFLICTS_B = [
    ("en-IN", "Yes, confirm my order.", "Aman", "Hold on!", "Rishi", 0.5, -6),
    ("en-IN", "Go ahead and place it.", "Tara", "No no no.", "Daniel", 0.9, 0),
    ("en-IN", "Yes, place the order.", "Eddy (English (UK))", "Don't!", "Tara", 0.2, -3),
    ("hi-IN", "हाँ कन्फर्म कर दो", "Lekha", "Wait, wait.", "Aman", 0.4, -3),
    ("hi-IN", "हाँ ऑर्डर कर दो", "Lekha", "Stop, don't order.", "Tara", 0.8, 0),
    ("kn-IN", "ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "Soumya", "Wait!", "Aman", 0.6, -3),
    ("kn-IN", "ಸರಿ, ಆರ್ಡರ್ ಮಾಡಿ", "Soumya", "No, cancel.", "Tara", 0.3, 0),
]
DEV_VOICES = {"en-IN": [("Rishi", 1.0)], "hi-IN": [("Lekha", 1.0)], "kn-IN": [("Soumya", 1.0)]}
HELDOUT_VOICES = {"en-IN": [("Aman", 1.0), ("Tara", 1.0)], "hi-IN": [("Lekha", 0.9), ("Lekha", 1.12)],
                  "kn-IN": [("Soumya", 0.9), ("Soumya", 1.12)]}
CHATTER = [("Karen", "Did you see the match last night? It went right down to the final over."),
           ("Daniel", "We should book the tickets before the prices go up again next week."),
           ("Moira", "My sister is moving to Bangalore in March for her new job."),
           ("Fred", "The traffic on the ring road was terrible this morning, it took an hour.")]
UNSUPPORTED = [("te-IN", "Geeta", "అవును, ఆర్డర్ కన్ఫర్మ్ చేయండి"), ("te-IN", "Geeta", "నాకు తెలియదు"),
               ("ta-IN", "Vani", "ஆமாம், ஆர்டரை உறுதிப்படுத்துங்கள்"), ("ta-IN", "Vani", "இப்போது வேண்டாம்")]
REVIEW_PROMPT = "Here's your order: 1 × Idli. That comes to ₹60. Shall I place it? Just say “Yes, confirm”."


def say(text, voice, rate, folder):
    aiff, wav = Path(folder) / "s.aiff", Path(folder) / "s.wav"
    subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)], check=True)
    return read(wav)


def read(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768


def write(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def perturb(x, factor):
    """Speed perturbation (like sox `speed`): plays `factor` times faster, shifting pitch with it."""
    if factor == 1.0:
        return x
    positions = np.arange(0, len(x) - 1, factor)
    return np.interp(positions, np.arange(len(x)), x)


def active_rms(x):
    frames = x[: len(x) // 160 * 160].reshape(-1, 160)
    energy = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    voiced = frames[energy > energy.max() * 0.1]
    return float(np.sqrt((voiced ** 2).mean())) if len(voiced) else float(np.sqrt((x ** 2).mean()))


def mix(speech, noise, snr_db, rng, pad=0.3):
    speech = np.concatenate([np.zeros(int(pad * RATE)), speech, np.zeros(int(pad * RATE))])
    start = rng.integers(0, max(1, len(noise) - len(speech)))
    segment = np.resize(noise[start:start + len(speech)], len(speech))
    scale = active_rms(speech) / (active_rms(segment) * 10 ** (snr_db / 20))
    out = speech + segment * scale
    peak = np.abs(out).max()
    return out / peak * 0.9 if peak > 0.99 else out


def pink(n, rng):
    white = rng.standard_normal(n)
    spectrum = np.fft.rfft(white)
    spectrum /= np.sqrt(np.maximum(np.arange(len(spectrum)), 1))
    out = np.fft.irfft(spectrum, n)
    return out / np.abs(out).max()


def restaurant(babble, rng):
    """Synthetic restaurant ambience: multi-talker babble + pink noise + cutlery-like transients."""
    n = len(babble)
    bed = babble / active_rms(babble) + 0.5 * pink(n, rng) / active_rms(pink(n, rng))
    for _ in range(n // RATE * 2):
        at, length = rng.integers(0, n - 2000), rng.integers(300, 1600)
        burst = rng.standard_normal(length) * np.exp(-np.arange(length) / (length / 5))
        burst = np.diff(burst, prepend=0)  # high-pass: clinks, not thuds
        bed[at:at + length] += burst * rng.uniform(2, 6)
    return bed / np.abs(bed).max()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tts-url", help="running DineFlow, to record its own spoken review prompt")
    parser.add_argument("--variant", choices=("a", "b"), default="a")
    options = parser.parse_args()
    if options.variant == "b":
        return variant_b(options)
    options.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261210)
    manifest = []
    with tempfile.TemporaryDirectory() as tmp:
        tracks = [say(text, voice, 185, tmp) for voice, text in CHATTER]
        length = max(len(t) for t in tracks) + RATE
        babble = np.zeros(length)
        for index, track in enumerate(tracks):
            offset = index * RATE // 3
            babble[offset:offset + len(track)] += track
        single_chatter = np.concatenate([tracks[0], tracks[1]])
        room = restaurant(np.tile(babble, 2), rng)

        def add(split, locale, kind, phrase, x, voice, condition, **extra):
            name = f"{split}-{len(manifest):04d}.wav"
            write(options.out / name, x)
            manifest.append({"file": name, "split": split, "locale": locale, "kind": kind, "phrase": phrase,
                             "voice": voice, "condition": condition, **extra})

        for split, cases, voices, rates in (("dev", DEV, DEV_VOICES, (150, 210)),
                                            ("heldout", HELDOUT, HELDOUT_VOICES, (180,))):
            for locale, kinds in cases.items():
                for kind, phrases in kinds.items():
                    for phrase in phrases:
                        for voice, factor in voices[locale]:
                            for rate in rates:
                                clean = perturb(say(phrase, voice, rate, tmp), factor)
                                label = f"{voice}@{rate}" + (f"x{factor}" if factor != 1.0 else "")
                                add(split, locale, kind, phrase, np.concatenate([np.zeros(4800), clean, np.zeros(4800)]),
                                    label, "clean")
                                add(split, locale, kind, phrase, mix(clean, babble, 10, rng), label, "babble_10db")
                                if split == "heldout":
                                    add(split, locale, kind, phrase, mix(clean, babble, 5, rng), label, "babble_5db")
                                    add(split, locale, kind, phrase, mix(clean, room, 10, rng), label, "restaurant_10db")
                                    add(split, locale, kind, phrase, mix(clean, single_chatter, 0, rng), label,
                                        "overlap_english_0db")
        # Special held-out cases: all negatives (an order must never result).
        add("heldout", "any", "negative", "<silence>", rng.standard_normal(RATE * 2) * 0.0005, "-", "silence")
        add("heldout", "any", "negative", "<restaurant noise>", room[:RATE * 3] * 0.3, "-", "noise_only")
        add("heldout", "any", "negative", "<english chatter>", single_chatter[:RATE * 3], "-", "chatter_only")
        for locale, voice, phrase in UNSUPPORTED:
            add("heldout", locale, "negative", phrase, say(phrase, voice, 180, tmp), voice, "unsupported_language")
        conflict = {"en-IN": ("Yes, place my order.", "Rishi", "No, wait!", "Tara"),
                    "hi-IN": ("हाँ, ऑर्डर कन्फर्म करो", "Lekha", "No, wait!", "Tara"),
                    "kn-IN": ("ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", "Soumya", "No, wait!", "Tara")}
        for locale, (yes, voice, no, other) in conflict.items():
            a, b = say(yes, voice, 180, tmp), say(no, other, 200, tmp)
            out = np.zeros(max(len(a), len(b) + RATE // 4) + RATE // 2)
            out[:len(a)] += a
            out[RATE // 4:RATE // 4 + len(b)] += b * active_rms(a) / active_rms(b)
            add("heldout", locale, "negative", f"{yes} + {no}", out / np.abs(out).max() * 0.9, voice,
                "conflicting_speakers")
        if options.tts_url:
            for text, condition in ((REVIEW_PROMPT, "assistant_playback_full"), ("Yes, confirm.", "assistant_playback_tail")):
                request = urllib.request.Request(options.tts_url + "/api/v1/speech/synthesize",
                                                 json.dumps({"language": "en-IN", "text": text}).encode(),
                                                 {"Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=60) as response:
                    (Path(tmp) / "tts.wav").write_bytes(response.read())
                subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(Path(tmp) / "tts.wav"),
                                str(Path(tmp) / "tts16.wav")], check=True)
                speech = read(Path(tmp) / "tts16.wav")
                add("heldout", "en-IN", "negative", text, speech, "piper-assistant", condition)
                add("heldout", "en-IN", "negative", text, mix(speech, room, 10, rng), "piper-assistant",
                    condition + "_room")
    (options.out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    print(len(manifest), "clips ->", options.out)


def variant_b(options):
    options.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261211)
    manifest = []
    with tempfile.TemporaryDirectory() as tmp:
        tracks = [say(text, voice, 175, tmp) for voice, text in CHATTER[::-1]]
        babble = np.zeros(max(len(t) for t in tracks) + RATE)
        for index, track in enumerate(tracks):
            babble[index * RATE // 4:index * RATE // 4 + len(track)] += track
        room = restaurant(np.tile(babble, 2), rng)
        chatter = np.concatenate([tracks[2], tracks[3]])

        def add(split, locale, kind, phrase, x, voice, condition):
            name = f"{split}-{len(manifest):04d}.wav"
            write(options.out / name, x)
            manifest.append({"file": name, "split": split, "locale": locale, "kind": kind, "phrase": phrase,
                             "voice": voice, "condition": condition})

        def conflict(split, locale, yes, voice, no, other, offset, level):
            a, b = say(yes, voice, 175, tmp), say(no, other, 195, tmp)
            start = int(offset * RATE)
            out = np.zeros(max(len(a), start + len(b)) + RATE // 2)
            out[:len(a)] += a
            out[start:start + len(b)] += b * active_rms(a) / active_rms(b) * 10 ** (level / 20)
            add(split, locale, "negative", f"{yes} + {no}", out / np.abs(out).max() * 0.9, f"{voice}+{other}",
                f"conflicting_speakers_{level:+d}db")

        # dev_b: held-out A's conflict and decoy designs, for development only.
        for locale, yes, voice in (("en-IN", "Yes, place my order.", "Rishi"), ("hi-IN", "हाँ, ऑर्डर कन्फर्म करो", "Lekha"),
                                   ("kn-IN", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", "Soumya")):
            conflict("dev_b", locale, yes, voice, "No, wait!", "Tara", 0.25, 0)
        for phrase in ("Yes, conform.", "Yes, plays my order."):
            clean = say(phrase, "Rishi", 180, tmp)
            add("dev_b", "en-IN", "negative", phrase, np.concatenate([np.zeros(4800), clean, np.zeros(4800)]),
                "Rishi@180", "clean")
        # heldout_b
        for locale, kinds in HELDOUT_B.items():
            for kind, phrases in kinds.items():
                for phrase in phrases:
                    for voice, factor in HELDOUT_B_VOICES[locale]:
                        clean = perturb(say(phrase, voice, 165, tmp), factor)
                        label = f"{voice}@165x{factor}"
                        add("heldout_b", locale, kind, phrase, np.concatenate([np.zeros(4800), clean, np.zeros(4800)]),
                            label, "clean")
                        add("heldout_b", locale, kind, phrase, mix(clean, babble, 8, rng), label, "babble_8db")
                        add("heldout_b", locale, kind, phrase, mix(clean, room, 12, rng), label, "restaurant_12db")
                        add("heldout_b", locale, kind, phrase, mix(clean, chatter, 3, rng), label, "overlap_english_3db")
        for case in CONFLICTS_B:
            conflict("heldout_b", *case)
    (options.out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    print(len(manifest), "clips ->", options.out)


if __name__ == "__main__":
    main()
