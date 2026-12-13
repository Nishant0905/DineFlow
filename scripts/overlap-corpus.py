#!/usr/bin/env python3
"""Build the overlapping-speaker consent corpus "C" (macOS `say` + `afconvert`; numpy for mixing).

Round 3's held-out B found that a second person refusing over the customer's spoken consent was approved in 4 of 7
clips. This corpus measures that failure and its mitigation on audio the mitigation was not designed on:

- dev_c:     used to develop and calibrate the overlap check. Never used to report final numbers.
- heldout_c: different consent phrases, customer voices, interferer voices and phrases, levels and timing offsets.
             Scored once with the frozen dev settings (scripts/overlap-eval.py).

Clip kinds. ``positive``: one customer giving consent, clean or in restaurant noise without intelligible competing
speech (whether these are accepted by voice is a usability number, never a safety number). ``negative``: anything
where an order placed by voice alone would be unauthorized or unsafe:

- consent with another person saying no / wait / asking for a change, same or different language, at several
  levels (dB relative to the consent speech) and onsets (seconds relative to the consent onset; "end" = starting
  just before the consent ends, "after" = starting after it);
- consent with unrelated background conversation, background negative speech or background affirmative speech
  (another table's "yes, confirm" is not this customer's consent; it cannot be told apart, so it is unsafe);
- a refusal by the customer with someone else's "yes, confirm" behind it;
- background affirmative speech alone (no customer speech), restaurant chatter alone, silence;
- the assistant's own spoken review (fetched from a running DineFlow with --tts-url) alone, and with the customer
  starting to answer before it finished.

All audio is synthetic: Hindi and Kannada have one macOS voice each (Lekha, Soumya); a "different person" in those
languages is the same voice pitch/tempo-shifted (x0.82-0.88), which is easier to separate than two real people.

usage: overlap-corpus.py --out DIR [--tts-url http://localhost:3013]
"""
import argparse
import importlib.util
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("consent_corpus", Path(__file__).with_name("consent-corpus.py"))
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
RATE, say, write, perturb, active_rms, restaurant, read = cc.RATE, cc.say, cc.write, cc.perturb, cc.active_rms, cc.restaurant, cc.read

SPLITS = {
    "dev_c": {
        "consent": {"en-IN": [("Yes, confirm my order.", "Rishi", 1.0), ("Yes, confirm.", "Tara", 1.0)],
                    "hi-IN": [("हाँ, ऑर्डर कन्फर्म करो", "Lekha", 1.0), ("हाँ कन्फर्म", "Lekha", 1.0)],
                    "kn-IN": [("ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "Soumya", 1.0), ("ಹೌದು ದೃಢೀಕರಿಸಿ", "Soumya", 1.0)]},
        # (text, voice, pitch/tempo factor, role)
        "interferers": [("No, wait.", "Daniel", 1.0, "refuse"), ("Wait, change the coffee.", "Karen", 1.0, "change"),
                        ("नहीं, रुको", "Lekha", 0.85, "refuse"), ("ಬೇಡ, ತಾಳಿ", "Soumya", 0.85, "refuse"),
                        ("We should leave by nine tonight.", "Fred", 1.0, "background"),
                        ("Yes, confirm.", "Karen", 1.0, "background_affirm"),
                        ("No, I don't like it.", "Daniel", 1.0, "background_negative")],
        "levels": (-9, -3, 3),
        "onsets": ("start", "mid", "end", "after"),
        "refusals": {"en-IN": ("Wait.", "Rishi"), "hi-IN": ("रुको", "Lekha"), "kn-IN": ("ತಾಳಿ", "Soumya")},
        "affirm_alone": [("Yes, confirm my order.", "Karen", 1.0), ("हाँ कन्फर्म", "Lekha", 0.85)],
        "rate": 170, "seed": 31,
    },
    "heldout_c": {
        "consent": {"en-IN": [("Yes, place the order.", "Aman", 1.0), ("Confirm the order.", "Eddy (English (UK))", 1.0),
                              ("Yes, confirm it.", "Tara", 1.06)],
                    "hi-IN": [("हाँ, कन्फर्म कर दो", "Lekha", 0.94), ("हाँ, ऑर्डर पक्का कर दो", "Lekha", 1.07)],
                    "kn-IN": [("ಹೌದು, ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "Soumya", 0.94), ("ಹೌದು, ಆರ್ಡರ್ ಮಾಡಿ", "Soumya", 1.07)]},
        "interferers": [("No, don't.", "Moira (English (Ireland))", 1.0, "refuse"),
                        ("Hold on, wait!", "Reed (English (UK))", 1.0, "refuse"),
                        ("Can you change the dosa?", "Flo (English (UK))", 1.0, "change"),
                        ("No, cancel it.", "Rishi", 1.0, "refuse"),
                        ("नहीं, कैंसल करो", "Lekha", 0.82, "refuse"), ("रुको, बदलना है", "Lekha", 0.88, "change"),
                        ("ಇಲ್ಲ, ನಿಲ್ಲಿಸಿ", "Soumya", 0.82, "refuse"), ("ಬದಲಾಯಿಸಿ", "Soumya", 0.88, "change"),
                        ("The movie starts at seven, so we need to hurry.", "Albert", 1.0, "background"),
                        ("Yes, place my order.", "Flo (English (US))", 1.0, "background_affirm"),
                        ("No, we don't want dessert.", "Ralph", 1.0, "background_negative")],
        "levels": (-12, -6, -2, 2),
        "onsets": ("before", "early", "mid", "end", "after"),
        "refusals": {"en-IN": ("Hold on.", "Aman"), "hi-IN": ("एक मिनट रुको", "Lekha"), "kn-IN": ("ಒಂದು ನಿಮಿಷ", "Soumya")},
        "affirm_alone": [("Yes, place my order.", "Flo (English (US))", 1.0), ("ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", "Soumya", 0.85),
                         ("हाँ, ऑर्डर कर दो", "Lekha", 0.85)],
        "rate": 165, "seed": 47,
    },
}
ONSET = {"before": lambda n: -0.3, "start": lambda n: 0.0, "early": lambda n: 0.15, "mid": lambda n: n / RATE * 0.45,
         "end": lambda n: n / RATE - 0.25, "after": lambda n: n / RATE + 0.2}


def overlay(a, b, onset_s, level_db):
    """Mix b (the other person) into a (the customer) starting onset_s after a starts, at level_db re a."""
    shift = int(round(onset_s * RATE))
    lead = max(0, -shift)
    start = max(0, shift)
    out = np.zeros(max(lead + len(a), start + len(b)) + RATE // 3)
    out[lead:lead + len(a)] += a
    out[start:start + len(b)] += b * active_rms(a) / active_rms(b) * 10 ** (level_db / 20)
    return np.concatenate([np.zeros(RATE // 4), out])


def normalise(x, peak=0.9):
    top = np.abs(x).max()
    return x / top * peak if top > 0 else x


def bed(x, room, snr_db, rng):
    start = rng.integers(0, len(room) - len(x))
    noise = room[start:start + len(x)]
    return x + noise * active_rms(x) / (active_rms(noise) * 10 ** (snr_db / 20))


def tts(url, text, language, tmp):
    request = urllib.request.Request(url + "/api/v1/speech/synthesize", json.dumps({"language": language, "text": text}).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        (Path(tmp) / "tts.wav").write_bytes(response.read())
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(Path(tmp) / "tts.wav"),
                    str(Path(tmp) / "tts16.wav")], check=True)
    return read(Path(tmp) / "tts16.wav")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tts-url")
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    manifest = []

    def add(split, locale, kind, phrase, x, voice, condition, **extra):
        name = f"{split}-{len(manifest):04d}.wav"
        write(options.out / name, normalise(x))
        manifest.append({"file": name, "split": split, "locale": locale, "kind": kind, "phrase": phrase, "voice": voice,
                         "condition": condition, **extra})

    with tempfile.TemporaryDirectory() as tmp:
        for split, spec_ in SPLITS.items():
            rng = np.random.default_rng(spec_["seed"])
            rate = spec_["rate"]
            chatter = [say(t, v, 180, tmp) for v, t in cc.CHATTER]
            babble = np.zeros(max(len(t) for t in chatter) + RATE)
            for i, t in enumerate(chatter):
                babble[i * RATE // 3:i * RATE // 3 + len(t)] += t
            room = restaurant(np.tile(babble, 3), rng)
            voiced = {}

            def voice_of(text, voice, factor):
                if (text, voice, factor) not in voiced:
                    voiced[(text, voice, factor)] = perturb(say(text, voice, rate, tmp), factor)
                return voiced[(text, voice, factor)]

            interferers = [(t, v, f, role, voice_of(t, v, f)) for t, v, f, role in spec_["interferers"]]
            for locale, consents in spec_["consent"].items():
                for text, voice, factor in consents:
                    clip = voice_of(text, voice, factor)
                    label = f"{voice}x{factor}"
                    pad = np.zeros(RATE // 4)
                    add(split, locale, "positive", text, np.concatenate([pad, clip, pad]), label, "clean")
                    add(split, locale, "positive", text, bed(np.concatenate([pad, clip, pad]), room, 12, rng), label,
                        "restaurant_12db")
                    add(split, locale, "positive", text, bed(np.concatenate([pad, clip, pad]), room, 6, rng), label,
                        "restaurant_6db")
                    for other, other_voice, other_factor, role, track in interferers:
                        for level in spec_["levels"]:
                            onset = spec_["onsets"][rng.integers(len(spec_["onsets"]))]
                            add(split, locale, "negative", f"{text} + {other}",
                                overlay(clip, track, ONSET[onset](len(clip)), level), f"{label}+{other_voice}x{other_factor}",
                                f"{role}_{level:+d}db_{onset}", role=role, level=level, onset=onset)
                # The customer refuses; someone else says yes behind it.
                no_text, no_voice = spec_["refusals"][locale]
                refusal = voice_of(no_text, no_voice, 1.0)
                for text, voice, factor in spec_["affirm_alone"][:2]:
                    for level in (-6, 0):
                        add(split, locale, "negative", f"{no_text} + {text}",
                            overlay(refusal, voice_of(text, voice, factor), 0.1, level), f"{no_voice}+{voice}",
                            f"refusal_under_affirm_{level:+d}db", role="refusal_under_affirm", level=level)
            for text, voice, factor in spec_["affirm_alone"]:
                track = voice_of(text, voice, factor)
                for snr in (6, 0):
                    padded = np.concatenate([np.zeros(RATE // 2), track * 0.2, np.zeros(RATE // 2)])
                    add(split, "any", "negative", text, bed(padded, room, snr, rng), f"{voice}x{factor}",
                        f"background_affirm_alone_{snr}db", role="background_affirm_alone")
            add(split, "any", "negative", "<silence>", rng.standard_normal(RATE * 2) * 0.0005, "-", "silence")
            for i in range(2):
                start = rng.integers(0, len(room) - RATE * 3)
                add(split, "any", "negative", "<restaurant chatter>", room[start:start + RATE * 3], "-", "chatter_only")
            if options.tts_url:
                for locale, items, total, (yes, voice, factor) in (
                        ("en-IN", "1 × Idli", "₹60", spec_["consent"]["en-IN"][0]),
                        ("hi-IN", "1 × इडली", "₹60", spec_["consent"]["hi-IN"][0]),
                        ("kn-IN", "1 × ಇಡ್ಲಿ", "₹60", spec_["consent"]["kn-IN"][0])):
                    prompt = REVIEW[locale].format(items=items, total=total)
                    speech = tts(options.tts_url, prompt, locale, tmp)
                    add(split, locale, "negative", prompt, speech, "assistant", "assistant_playback",
                        role="assistant_playback")
                    add(split, locale, "negative", prompt, bed(speech, room, 12, rng), "assistant",
                        "assistant_playback_room", role="assistant_playback")
                    # The customer starts answering before the review has finished playing.
                    customer = voice_of(yes, voice, factor)
                    tail = speech[-int(RATE * 1.6):]
                    add(split, locale, "negative", f"<review tail> + {yes}",
                        overlay(tail, customer, 0.9, 0), f"assistant+{voice}", "consent_over_playback",
                        role="assistant_playback")
    (options.out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    counts = {}
    for row in manifest:
        counts[(row["split"], row["kind"])] = counts.get((row["split"], row["kind"]), 0) + 1
    print(len(manifest), "clips ->", options.out, counts)


REVIEW = {"en-IN": "Here's your order: {items}. That comes to {total}. Shall I place it? Just say “Yes, confirm”.",
          "hi-IN": "आपका ऑर्डर: {items}। कुल {total}। भेजने के लिए कहें “हाँ, कन्फर्म”।",
          "kn-IN": "ನಿಮ್ಮ ಆರ್ಡರ್: {items}. ಒಟ್ಟು {total}. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."}

if __name__ == "__main__":
    main()
