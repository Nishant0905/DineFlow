#!/usr/bin/env python3
"""Score synthetic voice separately from interpretation against disposable DineFlow instances."""
import argparse
import importlib.util
import json
import math
import re
import statistics
import subprocess
import time
import unicodedata
import wave
from pathlib import Path

ROOT = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location("voice_smoke", ROOT / "voice-smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


def tokens(text):
    value = unicodedata.normalize("NFKC", text).casefold()
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                   if unicodedata.category(c)[0] in "LMN" else " " for c in value).split()


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for index, word in enumerate(reference, 1):
        current = [index]
        for j, found in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (word != found)))
        previous = current
    return previous[-1]


def signature(data):
    if "cart" not in data:
        return None
    def lines(values):
        return sorted((i["item_id"], i["quantity"], i["instruction"]) for i in values)
    return {"cart": lines(data["cart"]["items"]), "total": data["cart"]["total_paise"],
            "review": data["cart"]["requires_confirmation"], "clarification": data["requires_clarification"],
            "order": lines(data["order"]["items"]) if data.get("order") else None}


def requests(url, locale):
    def session(mode=locale):
        return smoke.request(url, "/sessions", {"table_number": 12, "language": mode})["session_id"]

    def message(sid, text, *, source="text", confident=False, receipt=None, spoken=None, automatic=False):
        return smoke.request(url, "/conversations/message", {
            "session_id": sid, "text": text, "language": "auto" if automatic else locale,
            "spoken_language": spoken, "confirmation_receipt": receipt,
            "source": source, "confirmation_confident": confident,
        })

    return session, message


def fixture(path, voice, prompt):
    if not path.exists():
        aiff = path.with_suffix(".aiff")
        try:
            subprocess.run(["say", "-v", voice, "-o", str(aiff), prompt], check=True)
            subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16", str(aiff), str(path)], check=True)
        finally:
            aiff.unlink(missing_ok=True)
    with wave.open(str(path)) as audio:
        data = audio.readframes(audio.getnframes())
        samples = memoryview(data).cast("h")
        rms = math.sqrt(sum(v*v for v in samples) / max(1, len(samples)))
        return {"hz": audio.getframerate(), "seconds": round(audio.getnframes() / audio.getframerate(), 3),
                "rms": round(rms), "peak": max(map(abs, samples), default=0)}


def cases(split, locale):
    if split == "heldout":
        column = list(smoke.UTTERANCES).index(locale)
        return [(key, expected, canonical, prompts[column])
                for key, expected, canonical, *prompts in json.loads((ROOT / "eval/commands.json").read_text())]
    english = smoke.UTTERANCES["en-IN"][1]
    return [(str(i), expected, english[i][0], prompt)
            for i, (prompt, expected) in enumerate(smoke.UTTERANCES[locale][1])]


def evaluate(url, locale, split, folder, automatic=False):
    session, message = requests(url, locale)
    reference, candidate = session(), session("auto" if automatic else locale)
    rows = []
    before = None
    for key, target, canonical, prompt in cases(split, locale):
        path = folder / f"{split}-{locale}-{key}.wav"
        audio = fixture(path, smoke.UTTERANCES[locale][0], prompt)
        start = time.monotonic()
        stt = smoke.request(url, "/speech/transcribe", ("auto" if automatic else locale, path.read_bytes(), candidate), multipart=True)
        transcribed = time.monotonic()
        ms = round((transcribed - start) * 1000)
        transcript = stt.get("transcript")
        result = message(candidate, transcript, source="local",
                         confident=stt.get("confirmation_confident", False), receipt=stt.get("confirmation_receipt"),
                         spoken=stt.get("language") if automatic else None, automatic=automatic) if transcript and not stt["needs_review"] else {}
        responded = time.monotonic()
        expected = message(reference, canonical)
        if transcript:
            # Replay the intended prefix in an isolated session to measure interpretation
            # independently of mistakes earlier in the continuous candidate flow.
            probe = session()
            for row in rows:
                message(probe, row["canonical"])
            parsed = message(probe, transcript)
        else:
            parsed = {}
        want = signature(expected)
        got = signature(result) if "cart" in result else before
        before = got
        passed = result.get("intent") == target and got == want
        if key in {"vegetarian", "budget", "0"}:
            items = result.get("recommended_items", [])
            ceiling = 15000 if key == "budget" else 20000 if key == "0" else None
            passed &= bool(items) and all(i["vegetarian"] and (ceiling is None or i["price_paise"] < ceiling) for i in items)
        if key == "nonveg":
            items = result.get("recommended_items", [])
            passed &= bool(items) and all(not i["vegetarian"] for i in items)
        row = {"locale": locale, "case": key, "canonical": canonical, "expected_transcript": prompt,
               "actual_transcript": transcript, "expected_intent": target, "interpreted_intent": parsed.get("intent"),
               "actual_intent": result.get("intent"), "reply_language": result.get("language"),
               "expected_language_mode": "auto" if automatic else locale, "expected_cart": want, "cart_if_transcript_accepted": signature(parsed),
               "actual_cart": got, "audio": audio, "latency_ms": ms, "passed": bool(passed),
               "reply_ms": round((responded - transcribed) * 1000, 2) if result else None,
               "voice_response_ms": round((responded - start) * 1000, 2) if result else None,
               "speech": {k: v for k, v in stt.items() if k not in {"transcript", "confirmation_receipt"}},
               "reference_words": len(tokens(prompt)), "word_edits": edit_distance(tokens(prompt), tokens(transcript or ""))}
        if not passed:
            if not transcript:
                row["first_observed_failure"] = stt.get("code", "no_transcript")
            elif stt["needs_review"]:
                row["first_observed_failure"] = "asr_review"
            elif result.get("code") == "uncertain_confirmation":
                row["first_observed_failure"] = "consent_evidence"
            elif parsed.get("intent") != target or signature(parsed) != want:
                row["first_observed_failure"] = "transcript_interpretation"
            else:
                row["first_observed_failure"] = "session_flow"
        if expected.get("intent") != target:
            raise ValueError(f"Invalid oracle for {key}: {expected.get('intent')}, expected {target}")
        rows.append(row)
        print(f"{locale} {key:13s} {ms:5d}ms {'PASS' if passed else 'FAIL'} {transcript or stt.get('code')}", flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Disposable local app. This script creates demo orders.")
    parser.add_argument("--split", choices=("development", "heldout"), required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--language", choices=smoke.UTTERANCES, action="append")
    parser.add_argument("--auto", action="store_true", help="Exercise actual automatic speech and reply routing")
    opts = parser.parse_args()
    opts.fixtures.mkdir(parents=True, exist_ok=True)
    rows = []
    for locale in opts.language or smoke.UTTERANCES:
        rows.extend(evaluate(opts.url, locale, opts.split, opts.fixtures, opts.auto))
        opts.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    print(f"{sum(r['passed'] for r in rows)}/{len(rows)} tasks, median {statistics.median(r['latency_ms'] for r in rows):.0f} ms")


if __name__ == "__main__":
    main()
