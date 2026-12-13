# Technical contributions: what is ours and what is third-party

A handoff for explaining DineFlow to mentors. In one sentence: **models turn sound into text, text into a
suggested reading, and text into sound. DineFlow decides what that means for a cart, checks it against the
restaurant's data, and commits it atomically, or asks.** Paths are relative to `backend/app/` unless noted.

## Third-party capabilities we use

| Component | Used for | Required? |
| --- | --- | --- |
| whisper.cpp (`ggml-base`) | English speech recognition, language identification | Local, bundled |
| AI4Bharat IndicConformer (ONNX) | Hindi and Kannada recognition, consent decoding | Local, bundled |
| Multilingual sentence encoder (ONNX) | Embeddings for our intent classifier (`meaning.py`) | Local, bundled |
| Piper (Alba), eSpeak NG | Local voice | Local, bundled |
| Sarvam Saarika | Optional cloud recognition / second opinion | Enhanced only |
| Sarvam Conversations (`sarvam-105b-conversations`) | Advisory reading of cloud-assisted languages; verified reply translation | Enhanced only |
| Sarvam Bulbul v3 `shubh` | Voice in every language (enhanced) | Enhanced only |

None of these can change a cart or place an order. Every one of them is optional at runtime except local
recognition, and the keyless build makes no external calls.

## Our implementation

| Contribution | What it does | Where | Example to explain |
| --- | --- | --- | --- |
| **Session memory** | Focus, mentioned dishes, recent recommendation, preferences, last review; expires after 15 min so the next party never inherits it | `memory.py`, `conversation.remember` | "one rava dosa" → "add another one of those" → 2 rava dosas |
| **Menu grounding** | Every dish, price, preparation and allergen comes from SQLite; aliases per language; serving schedule applied per turn | `database.menu`, `seed.py`, `multilingual.py`, `clock.py` | "Which mains are under ₹200?" uses only menu prices |
| **Semantic interpretation** | Lexical rules + our softmax classifier over sentence embeddings (chosen by cross-validation on our exemplars) + the optional model reading, in that order | `understanding.py`, `meaning.py`, `intelligence.py` | The inspector shows which layer decided each turn |
| **Contextual references** | "that", "the first one", "those", corrections ("I meant plain dosa") resolved against memory and the live cart | `dialogue.py`, `substitution.py` | "actually no, give me veg biryani instead" replaces the line |
| **Relative vs absolute quantities** | The customer's words decide; DineFlow does the arithmetic on the live cart; the model's `total_after` is compared, never applied | `dialogue.py`, `intelligence.settle_quantities`, docs/QUANTITY_SEMANTICS.md | 2 dosas: "one more" → 3, "make it one" → 1 |
| **Atomic compound transactions** | All operations in one turn commit together inside a SAVEPOINT, or none do | `conversation.converse` (`compound_mutation`), `dialogue.commit` | "remove one coffee and add one plain dosa" with the dosa unavailable → neither change |
| **Deterministic validation** | Quantity range 1–20, supported preparations, availability, single-line ambiguity, a gloss check of model renderings, faithful localization | `ordering.add`, `understanding.py`, `intelligence.validate`, `verify_gloss`, `localized_faithfully` | "plain dosa without onion" → "That change isn't supported", nothing added |
| **Availability checks** | At add time, at review and again at finalization or dispatch | `ordering.add`, `review_cart`, `finalize`, `hold` | Kitchen marks a dish unavailable after review → no order, the customer is told |
| **Truthful acknowledgements** | Replies are composed from the committed cart; "added", "sent" or "placed" only after the transaction; English fallback is labelled | `conversation.py`, `language.py`, `main.localize` | Sarvam down → "I can't understand Tamil right now", never a fake "added" |
| **Idempotency** | `request_id` receipts per session; `UNIQUE(session_id, cart_version)` on orders; finalization checks the reviewed version | `main.respond`, `ordering.finalize`, `database.py` | A retried "Yes, confirm" returns 409; still one order |
| **Staff and device auth** | scrypt passwords, hashed bearer tokens, role permissions enforced server-side, CSRF header for cookie writes, device tokens | `auth.py`, `device.py`, `main.require` | Kitchen role gets 403 on `/inspector` and admin edits |
| **Table-session isolation** | Each visit is its own session row and cart; a session reads only its own orders; memory is per session | `main.open_session`, `require_session` | `test_inspector.py::test_sessions_are_isolated`, `test_api.py` |
| **Consent verification** | Spoken "yes" is accepted only if our CTC verifier approves, a one-voice check passes and an HMAC receipt binds the review challenge, session and transcript (90 s) | `consent_verifier.py`, `overlap.py`, `consent.py`, `main.consent_check` | Inspector: first "Yes, confirm" refused (`overlap_score`), second approved |
| **Cancellation safeguards** | Stop window before dispatch, customer cancel within 120 s while NEW, a cart change withdraws a hold | `ordering.stop_hold`, `dispatch_due`, `customer_cancel` | "cancel my order" after the kitchen accepted → told staff must help |
| **Language routing** | 11-language registry with native (en/hi/kn) and cloud tiers; script, acoustic decode, explicit request and session context decide; the cart survives switches | `languages.py`, `locale.py`, `main.respond` | "two idli" then "ಒಂದು ಮಸಾಲೆ ದೋಸೆ ಸೇರಿಸಿ" → Kannada reply, both dishes |
| **Offline fallbacks** | Local recognition, understanding and voice; cloud failures → local path with a truthful message | `speech.py`, `indic.py`, `piper.py`, `synthesis.py`, `sarvam.py` | Disconnect Wi-Fi: en/hi/kn ordering continues |
| **Budget management** | Monthly rupee ceiling per deployment, recorded per call; budget reached → local only; short block on 429 | `sarvam.Budget`, `SarvamClient._block` | `/api/v1/capabilities` shows spend versus the cap |
| **Dietary safety** | Only recorded ingredients and allergens plus a staff referral; never suitability claims, never reworded by the model | `conversation.converse` (`dietary_safety`), `language.py` | "is the dal tadka jain friendly" → ingredients + "please check with the staff" |
| **Intelligence Inspector** | Per-turn execution record from real data, admin only | `inspector.py`, `frontend/src/Inspector.tsx` | docs/INTELLIGENCE_INSPECTOR.md |
| **Automated testing** | 979 backend tests, 40 Playwright tests (incl. real Whisper capture), off-script audit, consent and overlap corpora | `backend/tests/`, `frontend/tests/`, `scripts/` | docs/HACKATHON_EVALUATION.md |

## Where the model's reading enters, and how it is contained

1. Local understanding runs first, as a dry run that is rolled back (`main.advised_turn`).
2. Sarvam is consulted only for a reason that is recorded: a cloud language, low confidence, an unfamiliar request
   (`intelligence.reasons`).
3. Its answer must validate against a schema and the menu (`intelligence.validate`). An English rendering must
   keep every dish, number and negation of the original (`verify_gloss`). Quantities are settled from the
   customer's words (`settle_quantities`).
4. Anything uncorroborated is read back as a question. The model can never confirm or place an order
   (`test_intelligence.py::test_cloud_language_can_never_confirm_an_order`).
5. Replies translated by the model are back-checked for dishes and numbers (`localized_faithfully`). On failure
   the customer gets the verified English text, labelled as English.

## Honest limits

- Understanding is vocabulary-heavy. Unseen phrasings fall back to questions (see the off-script audit). The
  regional vocabulary needs native-speaker review.
- Spoken-only confirmation is a demonstration mode, not production-safe (docs/SPOKEN_CONFIRMATION.md).
- Cloud-assisted languages depend on Sarvam availability and its rate limit.
- A single-restaurant prototype: no POS or payment integration.
