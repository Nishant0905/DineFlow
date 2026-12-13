#!/usr/bin/env python3
"""Exercise an Automatic multilingual session on a disposable app with macOS synthetic speech."""
import argparse
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

import staffauth

spec = importlib.util.spec_from_file_location("voice_eval", Path(__file__).with_name("voice-eval.py"))
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)

EN, HI, KN = "en-IN", "hi-IN", "kn-IN"
items_290 = [("filter-coffee", 1, ""), ("masala-dosa", 2, "")]
items_390 = [("filter-coffee", 3, ""), ("masala-dosa", 2, "")]
customized = [("filter-coffee", 3, ""), ("masala-dosa", 1, ""), ("masala-dosa", 1, "mild")]
turns = (
    (EN, "What do you recommend?", "RECOMMEND_FOOD", [], 0),
    (HI, "दो मसाला डोसा और एक फिल्टर कॉफी देना।", "ADD_ITEM", items_290, 29000),
    (EN, "Actually, make that three coffees.", "CHANGE_QUANTITY", items_390, 39000),
    (HI, "एक डोसा कम तीखा बनाना।", "MODIFY_ITEM", customized, 39000),
    (KN, "ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?", "GET_TOTAL", customized, 39000),
    (EN, "Please review my order.", "REQUEST_CONFIRMATION", customized, 39000),
    (EN, "Yes, confirm.", "CONFIRM_ORDER", [], 0),
    (EN, "Is my order ready?", "CHECK_ORDER_STATUS", [], 0),
)


def staff_request(base, path, status=None):
    data = json.dumps({"status": status}).encode() if status else None
    request = Request(base + "/api/v1/orders" + path, data,
                      {"Content-Type": "application/json", **staffauth.headers(base)},
                      method="PATCH" if status else "GET")
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def run(base, folder):
    post = evaluation.smoke.request
    original_orders = {row["id"] for row in staff_request(base, "")}
    sid = post(base, "/sessions", {"table_number": 12})["session_id"]
    order_id = None
    for index, (locale, prompt, intent, expected_cart, total) in enumerate(turns, 1):
        path = folder / f"switch-{index}.wav"
        evaluation.fixture(path, evaluation.smoke.UTTERANCES[locale][0], prompt)
        speech = post(base, "/speech/transcribe", ("auto", path.read_bytes(), sid), multipart=True)
        report = {key: value for key, value in speech.items() if key != "confirmation_receipt"}
        print(json.dumps({"turn": index, "request": prompt, "speech": report}, ensure_ascii=False), flush=True)
        if intent == "CONFIRM_ORDER":
            # Default SPOKEN_DISPATCH=button: a spoken "yes" never places the order by itself (it is refused with
            # an explanation, before or after the consent check). The customer then taps "Yes, confirm".
            heard_ok = "transcript" in speech and not speech.get("code")
            if heard_ok:
                said = post(base, "/conversations/message", {
                    "session_id": sid, "text": speech["transcript"], "source": "local",
                    "spoken_language": speech["language"], "confirmation_receipt": speech.get("confirmation_receipt")})
                assert said.get("code") in {"consent_needs_button", "uncertain_confirmation"} and not said.get("order"), said
            else:
                assert speech.get("code") == "consent_overlap", speech
            assert {row["id"] for row in staff_request(base, "")} == original_orders  # Nothing placed by voice.
            print(json.dumps({"turn": index, "spoken_consent": speech.get("code") or said.get("code"),
                              "then": "button"}), flush=True)
            speech = {"transcript": "Yes, confirm", "language": locale, "button": True}
        else:
            assert not speech.get("needs_review") and speech.get("language") == locale, report
        reply = post(base, "/conversations/message", {
            "session_id": sid, "text": speech["transcript"], "source": "text" if speech.get("button") else "local",
            "spoken_language": speech["language"], "confirmation_receipt": speech.get("confirmation_receipt"),
        })
        assert reply.get("intent") == intent and reply.get("language") == locale, reply
        cart = evaluation.signature(reply)
        assert cart["cart"] == expected_cart and cart["total"] == total, cart
        assert not cart["clarification"] and cart["review"] == (intent == "REQUEST_CONFIRMATION"), cart
        if intent == "REQUEST_CONFIRMATION":
            assert {row["id"] for row in staff_request(base, "")} == original_orders
        if intent == "CONFIRM_ORDER":
            assert cart["order"] == customized, cart
            order_id = reply["order"]["id"]
            assert {row["id"] for row in staff_request(base, "")} - original_orders == {order_id}
            ticket = staff_request(base, f"/{order_id}")
            assert ticket["table_number"] == 12 and ticket["total_paise"] == 39000 and ticket["status"] == "NEW", ticket
            for status in ("ACCEPTED", "PREPARING", "READY"):
                assert staff_request(base, f"/{order_id}/status", status)["status"] == status
        if intent == "CHECK_ORDER_STATUS":
            assert reply["order"]["id"] == order_id and reply["order"]["status"] == "READY", reply
    print("PASS: one automatic session, exact kitchen ticket and actual Ready status.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Disposable app. The script places one order.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dineflow-voice-switch-") as directory:
        run(args.url, Path(directory))
