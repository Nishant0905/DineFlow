"""Run inside a DineFlow container: decode every corpus clip with the container's whisper-server.

For each clip: a forced decode in the clip's own language (what the old consent corroboration used) and an
automatic language-ID pass with the full probability distribution. Writes JSON lines to stdout.
usage (in container): python whisper-dump.py /tmp/corpus
"""
import json
import sys
from pathlib import Path

import httpx

CODES = {"en-IN": "en", "hi-IN": "hi", "kn-IN": "kn"}
client = httpx.Client(base_url="http://127.0.0.1:8178", timeout=120)


def infer(audio, language, detect=False):
    response = client.post("/inference", files={
        "file": ("a.wav", audio, "audio/wav"), "language": (None, language),
        "detect_language": (None, str(detect).lower()), "response_format": (None, "verbose_json"),
        "temperature": (None, "0"), "temperature_inc": (None, "0"), "suppress_non_speech": (None, "true"),
        "no_language_probabilities": (None, "false")})
    response.raise_for_status()
    return response.json()


folder = Path(sys.argv[1])
for row in json.loads((folder / "manifest.json").read_text()):
    audio = (folder / row["file"]).read_bytes()
    out = {"file": row["file"]}
    detect = infer(audio, "auto", detect=True)
    probs = detect.get("language_probabilities") or {}
    out["lid"] = {"label": detect.get("language"), "top": sorted(probs.items(), key=lambda kv: -kv[1])[:4],
                  "en": probs.get("en"), "hi": probs.get("hi"), "kn": probs.get("kn")}
    for locale in ([row["locale"]] if row["locale"] in CODES else ["en-IN"]):
        data = infer(audio, CODES[locale])
        segments = data.get("segments", [])
        out[locale] = {"segments": [{"text": s.get("text"), "no_speech_prob": s.get("no_speech_prob"),
                                     "avg_logprob": s.get("avg_logprob"),
                                     "words": [(w.get("word"), w.get("probability")) for w in s.get("words", [])]}
                                    for s in segments]}
    print(json.dumps(out, ensure_ascii=False), flush=True)
