#!/usr/bin/env python3
"""Prepare a bounded acoustic manifest without making network requests."""
import argparse
import hashlib
import json
import subprocess
import tempfile
import unicodedata
import wave
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--local-manifest", type=Path, help="Import a licensed or consented local JSON manifest instead of generating fixtures.")
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    found_audio, found_text, splits = set(), set(), {}
    rows = []
    if args.local_manifest:
        rows_to_prepare = json.loads(args.local_manifest.read_text())
    else:
        rows_to_prepare = [
            {"split": split, "language": language, "speaker": voice, "raw_text": raw,
             "provenance": "macOS synthetic fixture", "license": "Local experiment only"}
            for split, language, voice, raw in config["examples"]
        ]
    for index, row in enumerate(rows_to_prepare):
        split, language, speaker, raw = (row[key] for key in ("split", "language", "speaker", "raw_text"))
        provenance, license_name = row["provenance"], row["license"]
        normalized = " ".join(unicodedata.normalize("NFKC", raw).split())
        if split not in {"train", "validation", "test"} or language not in {"en", "hi", "kn"}:
            raise ValueError("Unsupported split or language.")
        if not all((speaker, normalized, provenance, license_name)):
            raise ValueError("Speaker, transcript, provenance and terms are required.")
        if row.get("benchmark_only") and split != "test":
            raise ValueError("Benchmark audio must stay in the evaluation partition.")
        if splits.setdefault((provenance, speaker), split) != split or normalized.casefold() in found_text:
            raise ValueError("Fixture voice or transcript crosses partitions.")
        with tempfile.TemporaryDirectory() as directory:
            target = args.output / f"{index:04d}.wav"
            if args.local_manifest:
                source = args.local_manifest.parent / row["audio"]
            else:
                source = Path(directory) / "source.aiff"
                subprocess.run(["say", "-v", speaker, "-o", source, raw], check=True)
            if source.resolve() == target.resolve():
                raise ValueError("Prepare into a different audio directory.")
            subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", source, target], check=True)
        with wave.open(str(target)) as recording:
            if (recording.getnchannels(), recording.getsampwidth(), recording.getframerate()) != (1, 2, 16000):
                raise ValueError(f"Unexpected audio format for {target}")
            frames = recording.readframes(recording.getnframes())
        digest = hashlib.sha256(frames).hexdigest()
        seconds = len(frames) / 32000
        if digest in found_audio or not 0.25 <= seconds <= 30:
            raise ValueError(f"Duplicate or invalid clip {target}")
        found_text.add(normalized.casefold())
        found_audio.add(digest)
        rows.append({"audio": target.name, "split": split, "language": language, "speaker": speaker,
                     "raw_text": raw, "text": normalized, "seconds": seconds, "pcm_sha256": digest,
                     "provenance": provenance, "license": license_name, "benchmark_only": bool(row.get("benchmark_only"))})
    (args.output / "manifest.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    for split in sorted(set(splits.values())):
        items = [row for row in rows if row["split"] == split]
        print(split, len(items), round(sum(row["seconds"] for row in items), 2), "seconds")


if __name__ == "__main__":
    main()
