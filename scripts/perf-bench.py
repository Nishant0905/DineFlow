#!/usr/bin/env python3
"""Latency, resource and multi-table throughput benchmark for a disposable DineFlow instance (macOS `say`).

Stages per spoken turn, p50/p95 over --repeat runs per language:
  transcription (server: conversion + recognition/detection), consent verification (server, review pending only),
  conversation turn (client round trip), speech synthesis of the reply (client round trip), end to end.
Resources: `docker stats` sampled every second for --container while the benchmark runs (peak and median memory,
peak CPU). Concurrency: --tables simultaneous customer sessions ordering by text (turns/s, latency, orders created,
duplicates), and the same number of simultaneous audio uploads (accepted vs bounded-busy responses).

Creates demo orders. Never point it at a real restaurant's instance.

usage: perf-bench.py --url http://localhost:3013 --container dineflow-consent-dineflow-1 [--repeat 10] [--tables 8]
"""
import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent))
import staffauth  # noqa: E402

# English consent is the phrase the review prompt asks for ("Yes, confirm..."). Until Round 3's final round this
# was "Yes, place my order.", which this voice's "place" makes "please" and the verifier refuses (see
# docs/CONFIRMATION_RELIABILITY.md); that limitation is reported there, not hidden here.
TURNS = {"en-IN": ("Rishi", "Add two idlis please.", "Yes, confirm my order."),
         "hi-IN": ("Lekha", "दो इडली डाल दो", "हाँ ऑर्डर कन्फर्म करो"),
         "kn-IN": ("Soumya", "ಎರಡು ಇಡ್ಲಿ ಸೇರಿಸಿ", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ")}


def say(text, voice, folder):
    aiff, wav = Path(folder) / f"{uuid.uuid4().hex}.aiff", Path(folder) / f"{uuid.uuid4().hex}.wav"
    subprocess.run(["say", "-v", voice, "-r", "170", "-o", str(aiff), text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)], check=True)
    return wav.read_bytes()


def call(base, path, data=None, *, files=None, headers=None):
    headers = dict(headers or {})
    body = None
    if files is not None:
        boundary = uuid.uuid4().hex
        parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
                 for k, v in (data or {}).items()]
        parts += [f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"t.wav\"\r\n"
                  "Content-Type: audio/wav\r\n\r\n".encode() + files + b"\r\n"]
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    start = time.perf_counter()
    try:
        with urlopen(Request(base + "/api/v1" + path, body, headers), timeout=120) as response:
            raw, status = response.read(), response.status
    except HTTPError as error:
        raw, status = error.read(), error.code
    elapsed = (time.perf_counter() - start) * 1000
    try:
        return status, json.loads(raw), elapsed
    except ValueError:
        return status, raw, elapsed


def wav_ms(data):
    import io
    import wave
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / w.getframerate() * 1000
    except (wave.Error, EOFError, TypeError):
        return 0.0


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, round(q / 100 * (len(values) - 1)))] if values else None


def summary(values):
    return {"n": len(values), "p50": round(pct(values, 50), 1), "p95": round(pct(values, 95), 1)} if values else None


class Sampler(threading.Thread):
    def __init__(self, container):
        super().__init__(daemon=True)
        self.container, self.samples, self.running = container, [], True

    def run(self):
        while self.running and self.container:
            out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}|{{.CPUPerc}}",
                                  self.container], capture_output=True, text=True).stdout.strip()
            if "|" in out:
                memory, cpu = out.split("|")
                amount = memory.split("/")[0].strip()
                scale = {"GiB": 1024, "MiB": 1, "KiB": 1 / 1024}
                unit = next(u for u in scale if amount.endswith(u))
                self.samples.append((float(amount[:-len(unit)]) * scale[unit], float(cpu.rstrip("%"))))
            time.sleep(1)

    def report(self):
        if not self.samples:
            return None
        memory = [m for m, _ in self.samples]
        return {"memory_mib_peak": round(max(memory)), "memory_mib_median": round(statistics.median(memory)),
                "cpu_percent_peak": round(max(c for _, c in self.samples)), "samples": len(self.samples)}


def stages(base, clips, repeat):
    results = {}
    for locale, (order_wav, consent_wav) in clips.items():
        rows = {k: [] for k in ("conversion", "recognition", "transcription", "consent_verification",
                                "conversation", "synthesis", "end_to_end", "reply_audio", "complete_response",
                                "consent_end_to_end", "dispatch_delay")}
        accepted = 0
        for _ in range(repeat):
            _, session, _ = call(base, "/sessions", {"table_number": 12, "language": locale})
            sid = session["session_id"]
            start = time.perf_counter()
            _, heard, _ = call(base, "/speech/transcribe", {"session_id": sid, "language": locale,
                                                             "diagnostics": "true"}, files=order_wav)
            diagnostics = heard.get("diagnostics", {})
            rows["conversion"].append(diagnostics.get("conversion_ms", 0))
            rows["recognition"].append(diagnostics.get("recognition_and_detection_ms", 0))
            rows["transcription"].append(heard.get("transcription_ms", 0))
            _, reply, ms = call(base, "/conversations/message", {"session_id": sid, "text": heard.get("transcript") or
                                                                 "Add two idlis", "language": locale, "source": "local"})
            rows["conversation"].append(ms)
            _, wav, ms = call(base, "/speech/synthesize", {"text": reply.get("assistant_message", "OK"), "language": locale})
            rows["synthesis"].append(ms)
            first_audio = (time.perf_counter() - start) * 1000  # The reply can start playing now.
            rows["end_to_end"].append(first_audio)
            spoken = wav_ms(wav)
            rows["reply_audio"].append(spoken)
            rows["complete_response"].append(first_audio + spoken)
            call(base, "/conversations/message", {"session_id": sid, "text": "Confirm my order", "language": locale})
            start = time.perf_counter()
            _, heard, _ = call(base, "/speech/transcribe", {"session_id": sid, "language": locale}, files=consent_wav)
            if heard.get("consent", {}).get("latency_ms") is not None:
                rows["consent_verification"].append(heard["consent"]["latency_ms"])
            status, reply, _ = call(base, "/conversations/message", {
                "session_id": sid, "text": heard.get("transcript") or "", "language": locale, "source": "local",
                "confirmation_receipt": heard.get("confirmation_receipt")})
            rows["consent_end_to_end"].append((time.perf_counter() - start) * 1000)
            ok = status == 200 and (reply.get("order") or reply.get("conversation_state") == "DISPATCH_PENDING")
            accepted += bool(ok)
            if ok and reply.get("dispatch"):
                # Deliberate pre-dispatch hold: announcement + stop window. Not processing latency.
                rows["dispatch_delay"].append(reply["dispatch"]["seconds"] * 1000)
                call(base, f"/sessions/{sid}/dispatch/stop", {})  # Benchmark orders never reach the kitchen.
        results[locale] = {k: summary(v) for k, v in rows.items()} | {"consent_accepted": f"{accepted}/{repeat}"}
        print(locale, json.dumps(results[locale]), flush=True)
    return results


def tables(base, count):
    def customer(index):
        times = []
        _, session, ms = call(base, "/sessions", {"table_number": 1 + index % 12})
        times.append(ms)
        sid = session["session_id"]
        for text in ("Add one masala dosa and one filter coffee", "What's my total?", "Confirm my order",
                     "Yes, confirm", "Yes, confirm"):
            status, reply, ms = call(base, "/conversations/message", {"session_id": sid, "text": text})
            times.append(ms)
        return sid, reply.get("order", {}).get("id"), times

    before = {o["id"] for o in call(base, "/orders", headers=staffauth.headers(base))[1]}
    start = time.perf_counter()
    with ThreadPoolExecutor(count) as pool:
        done = list(pool.map(customer, range(count)))
    wall = time.perf_counter() - start
    after = [o for o in call(base, "/orders", headers=staffauth.headers(base))[1] if o["id"] not in before]
    turns = [t for _, _, ts in done for t in ts]
    ids = [order_id for _, order_id, _ in done]
    return {"tables": count, "turns": len(turns), "wall_s": round(wall, 2), "turns_per_s": round(len(turns) / wall, 1),
            "turn_latency_ms": summary(turns), "orders_created": len(after), "orders_expected": count,
            "duplicates": len(after) - len(set(o["id"] for o in after)) + (len(ids) - len(set(ids))),
            "every_table_got_its_own_order": sorted(o["table_number"] for o in after) == sorted(1 + i % 12 for i in range(count))}


def uploads(base, clip, count):
    def one(_):
        _, session, _ = call(base, "/sessions", {"table_number": 11})
        status, body, ms = call(base, "/speech/transcribe", {"session_id": session["session_id"], "language": "en-IN"},
                                files=clip)
        return status, (body.get("code") if isinstance(body, dict) else None), ms

    with ThreadPoolExecutor(count) as pool:
        done = list(pool.map(one, range(count)))
    ok = [ms for status, _, ms in done if status == 200]
    busy = [ms for status, _, ms in done if status != 200]
    return {"simultaneous": count, "accepted": len(ok), "busy_or_refused": len(busy),
            "codes": sorted({code for status, code, _ in done if status != 200 and code}),
            "accepted_ms": summary(ok), "busy_ms": summary(busy)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--container")
    parser.add_argument("--repeat", type=int, default=10)
    parser.add_argument("--tables", type=int, default=8)
    parser.add_argument("--profile", default="unbounded", help="label for the report, e.g. 2GB-2CPU")
    parser.add_argument("--json", type=Path)
    options = parser.parse_args()
    base = options.url.rstrip("/")
    with tempfile.TemporaryDirectory() as tmp:
        clips = {locale: (say(order, voice, tmp), say(consent, voice, tmp)) for locale, (voice, order, consent) in TURNS.items()}
    sampler = Sampler(options.container)
    sampler.start()
    idle = None
    time.sleep(2)
    if sampler.samples:
        idle = round(sampler.samples[-1][0])
    report = {"profile": options.profile, "idle_memory_mib": idle, "stages": stages(base, clips, options.repeat)}
    report["tables"] = tables(base, options.tables)
    print("tables", json.dumps(report["tables"]), flush=True)
    report["uploads"] = uploads(base, clips["en-IN"][0], min(4, options.tables))
    print("uploads", json.dumps(report["uploads"]), flush=True)
    sampler.running = False
    sampler.join(timeout=5)
    report["resources"] = sampler.report()
    print("resources", json.dumps(report["resources"]))
    if options.json:
        options.json.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
