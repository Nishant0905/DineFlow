#!/usr/bin/env python3
"""Exercise the deployed app. Creates a test order on table 12."""
import argparse
import json
import subprocess
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:3000")
    parser.add_argument("--restart", action="store_true", help="restart the Compose service to verify persistence")
    parser.add_argument("--project", help="Compose project name for --restart")
    parser.add_argument("--allow-disabled-speech", action="store_true")
    args = parser.parse_args()

    def call(path, data=None, *, method=None, parse=True):
        headers = {"Content-Type": "application/json"} if data is not None else {}
        request = Request(args.url + path, None if data is None else json.dumps(data).encode(), headers, method=method)
        with urlopen(request, timeout=8) as response:
            return json.load(response) if parse else response.read()

    def ready():
        for _ in range(45):
            try:
                health = call("/health")
                if health["status"] == "ok" and (health["speech"]["available"] or args.allow_disabled_speech):
                    return health
            except (URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(1)
        raise RuntimeError("DineFlow did not become ready.")

    print(ready())
    for route in ("/", "/kitchen", "/admin", "/about"):
        assert b"DineFlow" in call(route, parse=False), route
    assert call("/api/v1/health")["status"] == "ok"
    assert len(call("/api/v1/restaurants/1/menu")["items"]) == 18
    sid = call("/api/v1/sessions", {"table_number": 12})["session_id"]

    def send(text):
        return call("/api/v1/conversations/message", {"session_id": sid, "text": text})

    options = send("Vegetarian under 200 rupees")["recommended_items"]
    assert options and all(i["vegetarian"] and i["price_paise"] < 20000 for i in options)
    assert send("Give me two masala dosas and one filter coffee")["cart"]["total_paise"] == 29000
    assert any(i["instruction"] == "mild" for i in send("Make one dosa less spicy")["cart"]["items"])
    assert send("Confirm my order")["requires_confirmation"]
    order = send("Yes, confirm")["order"]
    oid = order["id"]
    assert send("Yes, confirm")["order"]["id"] == oid
    path = "/api/v1/orders/" + oid
    assert sum(i["id"] == oid for i in call("/api/v1/orders")) == 1
    for state in ("ACCEPTED", "PREPARING", "READY"):
        assert call(path + "/status", {"status": state}, method="PATCH")["status"] == state
    if args.restart:
        compose = ["docker", "compose"]
        if args.project:
            compose += ["-p", args.project]
        subprocess.run([*compose, "restart", "dineflow"], check=True)
        ready()
    assert call(path)["status"] == "READY"
    assert send("Is my order ready?")["order"]["status"] == "READY"
    assert b"DineFlow" in call("/order/" + oid, parse=False)
    call(path + "/status", {"status": "COMPLETED"}, method="PATCH")
    print(f"HTTP smoke passed for {order['number']}, including pricing, customization, idempotency and kitchen updates.")


if __name__ == "__main__":
    main()
