"""Ephemeral proof that the server recognized the exact final voice response."""
import hashlib
import hmac
import json
import time

from .understanding import VOCABULARY, normalize


def proof(secret, session_id, challenge, text, expires):
    payload = json.dumps((session_id, challenge, normalize(text), expires), ensure_ascii=False)
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()


def issue(secret, session_id, challenge, result):
    if (not challenge or not result.get("confirmation_confident") or result.get("needs_review")
            or normalize(result["transcript"]) not in VOCABULARY["confirm"]):
        return None
    expires = int(time.time()) + 90
    return f"{expires}.{proof(secret, session_id, challenge, result['transcript'], expires)}"


def verifies(secret, session_id, challenge, text, token):
    if not token or not challenge:
        return False
    expiry, _, signature = token.partition(".")
    return (expiry.isascii() and expiry.isdecimal() and len(expiry) <= 12 and int(expiry) >= time.time()
            and signature.isascii() and hmac.compare_digest(proof(secret, session_id, challenge, text, int(expiry)), signature))
