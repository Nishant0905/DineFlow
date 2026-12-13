#!/usr/bin/env python3
"""Regional voice comparison (Round 4): Bulbul v4-flash vs Bulbul v3 vs the local eSpeak fallback, for Hindi,
Kannada, Malayalam, Tamil and Telugu, on the same waiter phrases (scripts/eval/regional-voice-phrases.json).

Writes WAVs and a listening page to voice-comparison/regional/ (git-ignored; never committed). Spends Sarvam
credit: run against a budget-capped endpoint. No key is written anywhere; the page has no credentials.

    python scripts/regional-voice-comparison.py --sarvam-url http://127.0.0.1:8787 --sarvam-key <key or proxy dummy>
        [--espeak-container dineflow-r4-dineflow-1]
"""
import argparse
import asyncio
import html
import json
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.languages import REGISTRY  # noqa: E402
from app.sarvam import CloudUnavailable, SarvamClient  # noqa: E402

OUT = ROOT / "voice-comparison" / "regional"


async def bulbul(phrases, url, key, model, only=None):
    folder = Path(tempfile.mkdtemp())
    settings = replace(Settings(), database=folder / "v.db", sarvam_key=key, sarvam_base_url=url,
                       sarvam_tts_model=model, sarvam_budget_rupees=100)
    from app.database import initialize
    initialize(settings.database)
    client = SarvamClient(settings)
    made = {}
    try:
        for language, lines in phrases.items():
            for index, text in enumerate(lines):
                if only is not None and index not in only:
                    continue
                name = f"{language}-{index}-{model.replace(':', '-')}.wav"
                if not (OUT / name).exists():
                    try:
                        (OUT / name).write_bytes(await client.synthesize(text, language))
                    except CloudUnavailable as exc:
                        print("skipped", name, exc.reason)
                        continue
                made[(language, index, model)] = name
    finally:
        await client.close()
    return made


def espeak(phrases, container):
    made = {}
    for language, lines in phrases.items():
        voice = REGISTRY[language].espeak
        for index, text in enumerate(lines):
            name = f"{language}-{index}-espeak.wav"
            if not (OUT / name).exists():
                result = subprocess.run(["docker", "exec", "-i", container, "espeak-ng", "-v", voice, "--stdout"],
                                        input=text.encode(), capture_output=True, timeout=30)
                if result.returncode or not result.stdout.startswith(b"RIFF"):
                    print("espeak failed", name)
                    continue
                audio = bytearray(result.stdout)  # eSpeak streams a placeholder length: write the real sizes.
                data = audio.find(b"data")
                audio[4:8] = (len(audio) - 8).to_bytes(4, "little")
                audio[data + 4:data + 8] = (len(audio) - data - 8).to_bytes(4, "little")
                (OUT / name).write_bytes(bytes(audio))
            made[(language, index, "espeak")] = name
    return made


def page(phrases, categories, files):
    columns = [("bulbul:v4-flash", "Bulbul v4-flash (enhanced default)"), ("bulbul:v3", "Bulbul v3"),
               ("espeak", "Local eSpeak fallback")]
    rows = []
    for language, lines in phrases.items():
        rows.append(f'<h2 id="{language}">{html.escape(REGISTRY[language].name)} <small>{language}</small></h2>')
        rows.append("<table><thead><tr><th>Situation</th><th>Text</th>" +
                    "".join(f"<th>{html.escape(label)}</th>" for _, label in columns) + "</tr></thead><tbody>")
        for index, text in enumerate(lines):
            cells = []
            for key, label in columns:
                name = files.get((language, index, key))
                cells.append(f'<td><audio controls preload="none" src="{name}" aria-label="{html.escape(label)}">'
                             f'</audio></td>' if name else "<td class=na>not generated</td>")
            rows.append(f"<tr><td>{html.escape(categories[index])}</td><td lang='{language[:2]}'>"
                        f"{html.escape(text)}</td>{''.join(cells)}</tr>")
        rows.append("</tbody></table>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DineFlow regional voice comparison</title>
<style>
 body{{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:1200px;padding:0 1rem;color:#1d1d1f}}
 table{{border-collapse:collapse;width:100%;margin-bottom:2rem}} th,td{{border-bottom:1px solid #ddd;padding:.5rem;
 text-align:left;vertical-align:middle}} th{{background:#f5f5f7}} audio{{width:210px}} .na{{color:#888}}
 nav a{{margin-right:1rem}} small{{color:#666;font-weight:normal}}
</style></head><body>
<h1>Regional voice comparison</h1>
<p>Same waiter lines in each language, three voices. Listen for naturalness, pronunciation of Indian dish names,
numbers and prices (₹), and clarity on a noisy floor. Bulbul v4-flash is the enhanced profile's default; v3 stays
configurable (<code>SARVAM_TTS_MODEL=bulbul:v3</code>); eSpeak is the local fallback when the cloud is unavailable.
English keeps the local Alba voice (<a href="../index.html">English comparison</a>). Texts are developer-written and
not native-reviewed. v3 was rendered for three lines per language to stay within the evaluation budget.</p>
<nav>{''.join(f'<a href="#{code}">{html.escape(REGISTRY[code].name)}</a>' for code in phrases)}</nav>
{''.join(rows)}
</body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sarvam-url", required=True)
    parser.add_argument("--sarvam-key", required=True)
    parser.add_argument("--espeak-container", default="")
    opts = parser.parse_args()
    data = json.loads((ROOT / "scripts/eval/regional-voice-phrases.json").read_text(encoding="utf-8"))
    phrases = {k: v for k, v in data.items() if k.endswith("-IN")}
    OUT.mkdir(parents=True, exist_ok=True)
    files = {}
    files.update(asyncio.run(bulbul(phrases, opts.sarvam_url, opts.sarvam_key, "bulbul:v4-flash")))
    files.update(asyncio.run(bulbul(phrases, opts.sarvam_url, opts.sarvam_key, "bulbul:v3", set(data["v3"]))))
    if opts.espeak_container:
        files.update(espeak(phrases, opts.espeak_container))
    (OUT / "index.html").write_text(page(phrases, data["categories"], files), encoding="utf-8")
    print(f"{len(files)} samples; open {OUT / 'index.html'}")


if __name__ == "__main__":
    main()
