"""Ephemeral proof that the server itself verified spoken consent for this exact transcript and review.

A receipt is minted only when the consent verifier approved the recording (``confirmation_confident``, set
solely by backend/app/consent_verifier.py during a pending review). It binds the session, the review challenge
(a fresh random value per review, discarded when the cart changes), the normalized transcript and a 90-second
expiry with an HMAC key that never leaves the process.
"""
import hashlib
import hmac
import json
import time

from .understanding import normalize


def proof(secret, session_id, challenge, text, expires):
    payload = json.dumps((session_id, challenge, normalize(text), expires), ensure_ascii=False)
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()


def issue(secret, session_id, challenge, result):
    consent = result.get("consent") or {}
    if not challenge or not result.get("confirmation_confident") or consent.get("decision") != "approve":
        return None
    expires = int(time.time()) + 90
    return f"{expires}.{proof(secret, session_id, challenge, result['transcript'], expires)}"


def verifies(secret, session_id, challenge, text, token):
    if not token or not challenge:
        return False
    expiry, _, signature = token.partition(".")
    return (expiry.isascii() and expiry.isdecimal() and len(expiry) <= 12 and int(expiry) >= time.time()
            and signature.isascii() and hmac.compare_digest(proof(secret, session_id, challenge, text, int(expiry)), signature))
