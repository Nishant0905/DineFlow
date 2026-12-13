#!/usr/bin/env python3
"""Reference client and simulator for a screenless DineFlow table device. Standard library only.

There is no DineFlow hardware. This script plays the role of one: it sends each turn to /api/v1/device/turn,
plays a short cue tone for the state (listening, thinking, done, question, confirm, ordered, error, staff) and
then the spoken reply, the way a speaker-and-button device would. Audio comes from WAV files (simulation);
plug in a real capture command with --record to try a microphone, e.g. on macOS with sox installed:
  --record "rec -q -c 1 -r 16000 {path} trim 0 6"

Retries reuse the same request id, so a turn interrupted by a dropped connection is replayed by the server,
never applied twice. On start-up the client asks the server for the authoritative state (recovery).

  # an administrator registers the device once (its token is shown once); uses STAFF_TOKEN or
  # DINEFLOW_STAFF_USER / DINEFLOW_STAFF_PASSWORD (default: the local demo administrator):
  python3 scripts/device-client.py --url http://localhost:3000 register --name "table 3 speaker" --table 3
  python3 scripts/device-client.py --url http://localhost:3000 --token TOKEN --wav add.wav --wav confirm.wav
  python3 scripts/device-client.py --url http://localhost:3000 --token TOKEN --text "Add one idli" \\
       --text "Confirm my order" --gesture confirm

The physical confirmation fallback (--gesture confirm) stands in for three quick presses of the device button:
it is accepted only while an order review is pending, for that exact review, within its time window and not
while the review is still being spoken. --gesture cancel stands in for a double press.
"""
import argparse
import base64
import json
import math
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

# Distinct, short, two-note cues: a screenless customer learns them quickly.
CUES = {"listening": (660, 880), "thinking": (523, 523), "done": (784, 1047), "question": (659, 784),
        "confirm": (523, 659), "ordered": (784, 1319), "error": (330, 247), "staff": (440, 554)}


class Device:
    def __init__(self, url, token, play, out):
        self.url, self.token, self.play, self.out = url.rstrip("/") + "/api/v1", token, play, out

    def call(self, path, data=None, files=None, method="GET", json_body=None):
        headers = {"Authorization": f"Bearer {self.token}"}
        body = None
        if json_body is not None:
            body, method = json.dumps(json_body).encode(), "POST"
            headers["Content-Type"] = "application/json"
        elif data is not None:
            boundary = uuid.uuid4().hex
            parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
                     for k, v in data.items()]
            for name, (filename, content) in (files or {}).items():
                parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
                             f"filename=\"{filename}\"\r\nContent-Type: audio/wav\r\n\r\n".encode() + content + b"\r\n")
            body = b"".join(parts) + f"--{boundary}--\r\n".encode()
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            method = "POST"
        request = urllib.request.Request(self.url + path, body, headers, method=method)
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)

    def cue(self, name):
        if not self.play:
            return
        low, high = CUES[name]
        path = self.out / f"cue-{name}.wav"
        if not path.exists():
            frames = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * f * i / 16000) * min(1, (1200 - i % 1200) / 300)))
                              for f in (low, high) for i in range(1200))
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(frames)
        self.play_wav(path)

    def play_wav(self, path):
        player = shutil.which("afplay") or shutil.which("aplay") or shutil.which("paplay")
        if self.play and player:
            subprocess.run([player, str(path)], check=False)

    def recover(self):
        state = self.call("/device/state")
        lines = ", ".join(f"{i['quantity']} x {i['item_id']}" + (f" ({i['instruction']})" if i["instruction"] else "")
                         for i in state["cart"]["items"]) or "empty cart"
        order = state["order"]
        print(f"[recovered] table {state['device']['table_number']}: {lines}"
              + (f"; order {order['number']} is {order['status']}" if order else ""))
        return state

    def turn(self, *, audio=None, text=None, attempts=3):
        request_id = str(uuid.uuid4())  # the same id for every retry of this turn
        data = {"request_id": request_id, "speak": "true" if self.play else "false"}
        files = None
        if audio is not None:
            files = {"audio": ("turn.wav", audio)}
        else:
            data["text"] = text
        self.cue("thinking")
        for attempt in range(1, attempts + 1):
            try:
                result = self.call("/device/turn", data, files)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code < 500:
                    raise
                print(f"[retry {attempt}] {exc}; resending the same turn", file=sys.stderr)
                time.sleep(min(4, attempt))
        else:
            self.cue("error")
            raise SystemExit("The server could not be reached. Nothing was applied twice.")
        heard = result.get("transcript")
        print(f"[{result['cue']}{' replayed' if result.get('replayed') else ''}] heard: {heard!r}")
        print(f"  says: {result['assistant_message']}")
        self.cue(result["cue"])
        if result.get("audio_wav_base64"):
            reply = self.out / "reply.wav"
            reply.write_bytes(base64.b64decode(result["audio_wav_base64"]))
            self.play_wav(reply)
        return result

    def gesture(self, kind):
        """Simulated button gesture for the review the server currently has pending."""
        state = self.call("/device/state")
        review = state.get("confirmation") or {}
        body = {"request_id": str(uuid.uuid4()), "gesture": "confirm_triple_press" if kind == "confirm" else
                "cancel_double_press", "review_id": review.get("review_id"), "speak": self.play}
        try:
            result = self.call("/device/gesture", json_body=body)
        except urllib.error.HTTPError as error:
            result = json.load(error)
            if error.code != 409:
                raise SystemExit(f"Gesture refused: {result}")
        print(f"[{result.get('cue', 'error')}] gesture {kind}: {result.get('assistant_message') or result.get('detail')}")
        self.cue(result.get("cue", "error"))
        if result.get("audio_wav_base64"):
            reply = self.out / "reply.wav"
            reply.write_bytes(base64.b64decode(result["audio_wav_base64"]))
            self.play_wav(reply)
        return result


def register(url, name, table, language):
    sys.path.insert(0, str(Path(__file__).parent))
    import staffauth
    body = json.dumps({"name": name, "table_number": table, "language": language}).encode()
    request = urllib.request.Request(url.rstrip("/") + "/api/v1/devices", body,
                                     {"Content-Type": "application/json", **staffauth.headers(url)})
    with urllib.request.urlopen(request, timeout=10) as response:
        device = json.load(response)
    print(f"Registered {device['name']} for table {device['table_number']}. Token (shown once, keep it secret):")
    print(device["token"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:3000")
    p.add_argument("--token", required=True)
    class Step(argparse.Action):  # --wav / --text / --gesture run in command-line order
        def __call__(self, parser, namespace, value, option=None):
            namespace.steps = [*getattr(namespace, "steps", []), (self.dest, value)]

    p.add_argument("--wav", action=Step, type=Path, help="a recorded turn; repeatable")
    p.add_argument("--text", action=Step, help="a typed turn (cannot confirm orders)")
    p.add_argument("--record", help="capture command with {path}, run once per turn until Ctrl-C")
    p.add_argument("--silent", action="store_true", help="print only; play no cues or replies")
    p.add_argument("--gesture", action=Step, choices=("confirm", "cancel"),
                   help="simulated button gesture after the other turns: confirm (triple press) or cancel")
    if len(sys.argv) > 1 and "register" in sys.argv[1:]:
        r = argparse.ArgumentParser(description="register a device (administrator)")
        r.add_argument("--url", default="http://localhost:3000")
        r.add_argument("register")
        r.add_argument("--name", required=True)
        r.add_argument("--table", type=int, required=True)
        r.add_argument("--language", default="en-IN")
        o = r.parse_args()
        return register(o.url, o.name, o.table, o.language)
    o = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="dineflow-device-") as tmp:
        device = Device(o.url, o.token, not o.silent, Path(tmp))
        device.recover()
        for kind, value in getattr(o, "steps", []):
            if kind == "wav":
                device.cue("listening")
                device.turn(audio=value.read_bytes())
            elif kind == "text":
                device.turn(text=value)
            else:
                device.gesture(value)
        if o.record:
            try:
                while True:
                    input("Press Enter to speak (Ctrl-C to stop) ")
                    path = Path(tmp) / "turn.wav"
                    device.cue("listening")
                    subprocess.run(shlex.split(o.record.format(path=path)), check=True)
                    device.turn(audio=path.read_bytes())
                    path.unlink(missing_ok=True)  # recordings are never kept
            except KeyboardInterrupt:
                print()


if __name__ == "__main__":
    main()
