#!/usr/bin/env python3
"""Measure repeatable, sequential cold readiness and warm API latency on Docker."""
import argparse
import importlib.util
import json
import statistics
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

SPEC = importlib.util.spec_from_file_location("voice_eval", Path(__file__).with_name("voice-eval.py"))
evaluate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluate)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def sample(image, variant, model, files, diagnostics):
    start = time.monotonic()
    mounts = (["--mount", f"type=bind,source={model.absolute()},target=/tmp/model.bin,readonly",
               "-e", "WHISPER_MODEL_PATH=/tmp/model.bin"] if model else [])
    cid = docker("run", "--rm", "-d", "-p", "127.0.0.1::3000",
                 "-e", f"WHISPER_LANGUAGE_DIAGNOSTICS={int(diagnostics)}", *mounts, image)
    try:
        url = "http://" + docker("port", cid, "3000/tcp")
        for _ in range(180):
            try:
                with urlopen(url + "/health", timeout=1) as result:
                    if json.load(result)["speech"]["available"]:
                        break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError("Whisper did not become ready.")
        cold_ms = round((time.monotonic() - start) * 1000)
        model_bytes = model.stat().st_size if model else int(docker("exec", cid, "stat", "-c", "%s", "/models/ggml-base.bin"))
        evaluate.smoke.request(url, "/speech/transcribe", ("en-IN", files[0][2]), multipart=True)
        observations = []
        for locale, reference, pcm in files:
            started = time.monotonic()
            result = evaluate.smoke.request(url, "/speech/transcribe", (locale, pcm), multipart=True)
            observations.append({"locale": locale, "expected": reference, "latency_ms": round((time.monotonic() - started) * 1000), **result})
        memory = docker("exec", cid, "python", "-c", """
from pathlib import Path
for proc in Path('/proc').iterdir():
    if proc.name.isdecimal():
        try:
            if (proc / 'comm').read_text().strip() == 'whisper-server':
                print({k: int(v.split()[0]) for line in (proc/'status').read_text().splitlines()
                       for k, _, v in [line.partition(':')] if k in ('VmRSS','VmHWM')})
        except FileNotFoundError:
            pass
""")
        return {"model": variant, "model_bytes": model_bytes, "cold_ready_ms": cold_ms,
                "whisper_memory_kib": memory, "warm_median_ms": statistics.median(r["latency_ms"] for r in observations),
                "samples": observations}
    finally:
        docker("stop", cid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--small", required=True, type=Path)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    files = []
    args.fixtures.mkdir(parents=True, exist_ok=True)
    for locale, (voice, utterances) in evaluate.smoke.UTTERANCES.items():
        for index, (prompt, _) in enumerate(utterances[:2]):
            path = args.fixtures / f"development-{locale}-{index}.wav"
            evaluate.fixture(path, voice, prompt)
            files.append((locale, prompt, path.read_bytes()))
    output = []
    for variant, model in (("base", None), ("small-q5_1", args.small)):
        output.append(sample(args.image, variant, model, files, args.diagnostics))
        args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
        print(variant, output[-1]["cold_ready_ms"], output[-1]["warm_median_ms"], flush=True)


if __name__ == "__main__":
    main()
