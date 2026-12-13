# Final human-testing fixes (2026-12-10)

Three issues found with a real microphone on the enhanced build, plus the audit they prompted. The conversational
intelligence was not redesigned: Sarvam 105B interpretation, Saaras codemix, local semantic understanding, memory,
time-aware suggestions, language switching, authentication, session isolation, deliberate confirmation,
idempotency and keyless startup are unchanged.

## 1. Clearing the cart

**Root cause.** Two separate defects, both before the database:

1. *Enhanced profile (what the owner hit).* The model's intent list had no "clear" intent, so "clear my cart" came
   back as `NONE` with the model's own reply ("Sure, I'm clearing your cart now"). That reply passed the claim filter,
   which knew "added/removed/placed…" but not "clear/clearing/emptied", and was spoken. Nothing was deleted. When the
   model wrote no reply, the fallback "Sure. Just let me know if you'd like anything else." also sounded like a yes.
2. *Offline profile.* Clearing was an exact-sentence list. "Can you clear my cart?" became VIEW_CART; "clear everything"
   and "cancel everything in my cart" became an order review; "empty my basket", "let's start over" were not understood.

The SQLite deletion, the API response and the frontend cart sync were correct whenever the intent was reached.

**Fix.**
- `understanding.clear_request` reads clearing compositionally from centralized vocabulary (`language.py`): a
  clearing verb with a whole-cart object, a fresh start, or a refusal of everything. Negations ("don't clear my
  cart", "सब मत हटाओ", "ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಬೇಡಿ"), questions ("is my cart empty?"), exceptions ("everything except the
  coffee"), named dishes and counts are never clears. It runs before any model, in both profiles.
- "I don't want any of these" (a refusal, not an instruction) and a model-only reading (`CLEAR`) are asked back:
  "Shall I clear your whole cart? That would remove …". A "yes" clears only the cart version that was described.
- `conversation.clear_cart` deletes every line in one savepoint, withdraws any review or held dispatch, reads the
  cart back (no lines, ₹0, nothing pending) and only then returns "Sure, I've cleared your cart." On any failure it
  rolls back and says "Sorry, I couldn't clear your cart just now, so it is unchanged." Open questions, offers, the
  dish in focus and review challenges are dropped, so "one more" cannot bring a cleared dish back.
- Placed orders are out of scope by construction. "Cancel my order" remains the separate, staff-bounded flow; with an
  empty cart, a clear request says so and explains how to cancel a placed order. The model gained a `CANCEL` intent
  that defers to that flow.
- The frontend re-reads the server cart after a failed turn, so a stale cart is never left on screen.

## 2. False success acknowledgements (audit)

| Operation | Acknowledgement grounded in | Change |
|---|---|---|
| Add / remove / quantity / replace / preparation | cart read back after commit (existing) | none needed |
| Clear cart | read-back of an empty cart | new (above) |
| Cancel order | `customer_cancel` status result (existing) | model `CANCEL` defers to it |
| Staff assistance | `staff_requests` row created or reused (existing) | none needed |
| Model-written replies (no-action turns) | — | claim filter covers past, progressive and promised actions ("I'm clearing", "I'll add", "I've told the kitchen", "a waiter is on the way"); only the claiming sentence is dropped |
| Reworded replies (natural phrasing) | verified English reply | rejected if the rewrite adds a claim or turns a failure/refusal into a success (English); clear-cart replies are never reworded |

One existing expectation changed: a complaint used to be answered "Sorry to hear that. I'll pass it on to the
kitchen." DineFlow tells the kitchen nothing, so the reply is now "Sorry to hear that."

## 3. Regional voice: Bulbul v3

Bulbul v3 with speaker `shubh` (the voice in the approved samples, which sent no speaker) is the default in every
profile for hi, kn, ml, ta, te, gu, mr, bn, pa and od. Support for all ten (Odia is `od-IN`) is from Sarvam's
documentation; Hindi and Odia were confirmed live. v4 Flash is only used when `SARVAM_TTS_MODEL=bulbul:v4-flash`; an
unknown model falls back to v3, never to v4 Flash. eSpeak NG remains the local fallback, with the reason reported.
Details: docs/SARVAM.md, "Regional voice".

Cost accounting: the TTS budget counter recorded Bulbul at 1/1000 of its price (a second division by 1,000). Fixed;
v3 is now counted at ₹3 per 1,000 characters.

| Per 1,000 enhanced voice turns | Estimate |
|---|---|
| Saaras STT (≈4 s) | ≈ ₹33 |
| Sarvam Conversations (1–2 calls) | ≈ ₹15–27 |
| Bulbul v3 (≈60 characters, regional replies only) | ≈ ₹180 if every reply is regional; English is local and free |
| Total | ≈ ₹230–240 all-regional; ≈ ₹50–60 all-English |

The default ₹25 monthly cap is reached after roughly 100–400 turns depending on the language mix.

## 4–5. Alba in the browser

**Root cause.** The server was serving Alba correctly; the browser never asked for it. `useVoice.speak()` tried the
browser's built-in `speechSynthesis` first whenever the operating system had a local voice for the reply language,
and preferred "Tara" or "Veena" for en-IN. The owner's Mac has Tara (en-IN), so every English reply was spoken by
macOS Tara, and Alba only played if Tara failed. Evidence: the owner's running enhanced container reported
`last_synthesis.provider = null` (no server synthesis at all) while configured for `en_GB-alba-medium`. Docker
environment, Compose precedence, the installed model, `voice.json`, the phonemizer locale (`en-gb-x-rp`) and Sarvam
routing (English is never sent to Sarvam) were all correct. There is no service worker and no persisted voice
preference. The same ordering meant regional replies on a Mac used Lekha/Soumya instead of Bulbul, and ml/ta/te
replies were never requested from the server at all. Headless Chromium has no system voices, which is why the browser
tests always reached the server and missed this.

**Fix.**
- The browser always plays the server's recording first for every language the server can speak
  (`synthesis.server_locales`: Alba for English, Bulbul v3 for regional, eSpeak fallback). Browser speech is used
  only when the server cannot speak the language or the request fails, and the reason is recorded.
- Every WAV carries `X-DineFlow-TTS-Provider/-Model/-Voice/-Language/-Cache/-Fallback`. `GET /api/v1/speech/voices`
  lists the configured voice per language and the last synthesis actually used.
- Voice diagnostics (`/?voice-test=1`, "Voice playback"): configured voice, playback source, actual provider, actual
  model, language, cache status and fallback reason.
- Synthesized replies are cached in memory, keyed by provider + model + speaker + accent + language + text: a voice
  change can never serve old audio, and fallback audio is never cached. The local synthesizer now waits briefly
  instead of refusing a second request, so a busy moment does not push playback to another voice.
- The device simulator already used server audio (same cached pipeline).

**Audio verification** (`voice-comparison/final-check/index.html`, git-ignored): the same sentence through
A, the Round 3 Alba comparison pipeline; B, the live `/speech/synthesize` endpoint; and C, the exact bytes Chromium
played in the live app with a system en-IN voice present. B and C are byte-identical (sha256 `afd5a4ac…`).
A is the same model and accent (median F0 204 vs 201 Hz, spectral centroid 2,569 vs 2,619 Hz) but was rendered by
older code (0.36 s longer). "Before" is the same sentence spoken by macOS Tara (`say -v Tara`), the voice the old client
played. Ten "after" samples cover welcome, recommendation, cart acknowledgement, clear cart, clarification, review,
confirmation instruction, status, staff assistance and error recovery, plus Bulbul v3 Hindi and Odia.

## Results

| Check | Result |
|---|---|
| Backend pytest | **717 passed** (640 existing, 2 expectations updated for the v3 default and 1 for the kitchen-promise change; 77 new in `test_truthful_actions.py`) |
| Frontend build (tsc + vite) | passed |
| Chromium, local profile | **23 passed** (19 existing, with the synthetic voice fixture; 4 new in `delivery.spec.ts`) |
| Chromium `delivery.spec.ts`, enhanced profile | 4 passed |
| Old client vs new Alba browser test | old client fails (never requests `/speech/synthesize`); new passes |
| Compose smoke with restart | passed (DF-0005), isolated project `dineflow-final` |
| Live Sarvam use | 17 chat calls, 2 Bulbul v3 calls (Hindi, Odia); ≈ ₹0.4 |

Architecture: arm64 (Apple silicon Docker) only; amd64 was not rebuilt. Languages exercised end to end: English,
Hindi and Kannada (local), Malayalam (enhanced, mocked model), Hindi and Odia voices (live). Microphone capture and
what a person hears from the speakers still need a human check: open `voice-comparison/final-check/index.html` and the
app with `?voice-test=1`.
