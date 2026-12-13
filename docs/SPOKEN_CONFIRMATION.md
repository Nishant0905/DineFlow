# Spoken confirmation: the demonstration mode and the button default

DineFlow has two confirmation modes. The default is unchanged.

**Final release (2026-12-13): no single-speaker requirement.** The one-voice (overlap) check is off by default
(`CONSENT_OVERLAP_CHECK=1` restores it). Anyone at the table may confirm: a verifier-approved explicit confirmation
starts the five-second stop window even when several people are talking. Negatives, questions, unclear speech, the
cart-version receipt and the stop window are unchanged. Sections below that describe the one-voice check apply only
when it is turned back on.

| | `button` (default, deployment) | `spoken` (controlled demonstrations) |
| --- | --- | --- |
| Set with | nothing, or `SPOKEN_CONFIRMATION=button` | `SPOKEN_CONFIRMATION=spoken` (alias `demo`; the older `SPOKEN_DISPATCH=hold` still works) |
| A verified spoken "yes, confirm" | is acknowledged; the customer is asked to tap “Yes, confirm” (device: press three times) | starts a short stop window (`DISPATCH_HOLD_SECONDS`, default 5 s, after the announcement), then the order goes to the kitchen |
| Customer screen | "Check the order above, then tap “Yes, confirm”…" | "Say “Yes, confirm” to place it, or tap below…" plus a visible **Voice confirmation: demonstration mode** label |
| `/api/v1/capabilities` → `confirmation` | `{"mode": "button", "production_safe": true, …}` | `{"mode": "spoken_demo", "production_safe": false, …}` |

Anything unrecognized falls back to `button`.

## What the spoken mode reuses (nothing is bypassed)

A spoken confirmation places an order only if all of these hold:

1. **A review exists for the current cart.** "Confirm the order", "place the order", "send it to the kitchen", or a
   "yes, confirm" before any review only reads the complete order and total back. The review stores a fresh
   challenge and the reviewed cart version.
2. **The dedicated consent verifier approved this recording** (`consent_verifier.py`). The text classifier vetoes any
   reject, wait, change, question or staff marker ("no", "wait", "yes but add a coffee", "what's the total"), and the
   CTC verifier must prefer an approval phrase over every alternative and over free decoding. Cloud transcription is
   never used for this: review turns always go to the local models.
3. **The one-voice check passed**, or, in this mode only, a deliberate **second spoken confirmation** passed (below).
   Otherwise the order is refused with "I couldn't be sure only one person was speaking…" and the button alternative.
4. **The server-minted receipt matches** this session, this review challenge and this transcript, and it hasn't
   expired (90 s). Another table's receipt, a replayed receipt and browser recognition are all refused.
5. **The cart version still equals the reviewed version** when the hold starts and again at dispatch. Any cart change
   withdraws the review and the hold. Dispatch is idempotent, so repeating "yes" or calling dispatch again never
   creates a second kitchen ticket.

A hosted model's reading never enters this path. In the enhanced profile a model "PLACE_ORDER" only opens the review,
and a review awaiting consent is never sent to the model.

If verification fails, the customer hears exactly why and what to do: "Your order has not been placed: I couldn't
confirm that reliably by voice. Please tap “Yes, confirm”, or say "call staff"…". Stop (button, double press, or a
spoken "stop"/"wait"), cancellation within two minutes, and staff assistance all work as before.

## Second spoken confirmation (Round 6)

**Why it exists.** The one-voice check (backend/app/overlap.py) was calibrated on dry synthetic speech. In a real room a
single speaker's own echo leaves the previous syllable's pitch ringing under the current one, which is exactly what the
detector looks for. Measured on 117 single-speaker consent clips: flagged as possible overlap 23% of the time dry, 86%
at RT60 0.3 s, 100% at RT60 0.6 s, 92% in a typical room (reverb, 30 dB noise, Opus), 83% when clipped. Genuine room
speech and real two-voice conflicts span the same score range, so no threshold separates them. A second cause: the
"speech outside the consent words" rule counted isolated 10 ms noise-floor frames in the silence after the words, so a
second or two of silence with a fan or room hum read as 0.35-0.51 s of "outside speech" against a 0.3 s limit.

**What happens now** (`SPOKEN_CONFIRMATION=spoken` only; the button mode is unchanged):

1. A recording the consent verifier approves but the one-voice check cannot clear places nothing. The customer hears
   and sees: "I heard you confirm, but I couldn't be sure only one person was speaking, so your order has not been
   placed yet. If you're ready, say “Yes, confirm” once more now, or tap “Yes, confirm”." (`422 consent_recheck`)
2. That opens a **consent window** of `CONSENT_RECHECK_SECONDS` (default 30) for **one** more spoken confirmation. It is
   bound to this session, this review challenge and this cart version, and the second recording must be a different
   recording (a byte-identical replay is not a second confirmation).
3. The second recording must again be approved by the full consent verifier: every reject, wait, change, question or
   staff marker vetoes it. Its overlap score must be below **0.87** (just above the highest dev single-speaker score in
   any room, 0.86; dev conflicts reached 0.98), and its *sustained* speech outside the consent words (runs of 100 ms
   or more) must stay within the original **0.3 s**.
4. Then the usual path: receipt, the 5 s stop window, the dispatch-time cart-version check, idempotent dispatch, the
   two-minute cancellation.
5. Anything else said during the window, a cart change, the deadline, or a missing detector closes the window. A
   second attempt that still fails returns the button message (`consent_overlap`). The button always works.

**Diagnostics.** Open the customer page with `?voice-test=1`. Each recording heard during a review shows a "Spoken
confirmation check" panel: confirmation mode, first/second attempt, detected transcript, consent-verifier decision,
overlap score and the threshold that applied, outside speech and its limit, the result and the rejection reason. The
server logs one line per such recording without the transcript:
`Spoken consent: mode=spoken_demo step=first verifier=approve overlap=0.773 outside=0.0s reason=overlap_score result=refused`.

**Measured** (docs/evaluation/round6-spoken-consent.md). Single speakers in a room (RT60 0.4 s, 30 dB noise, Opus,
2.5 s tail), held-out: accepted 2.5% before, 39.4% now within two attempts; the rest is mostly the consent verifier
itself not recognising the phrase (unchanged). Overlapping-speaker conflicts, held-out (338): unauthorized approval
0.30% before; now 1.24% dry / 0.21% room if the second take is independent, and 5.33% dry / 2.07% room in the worst
case where the same interference repeats on both takes. Kannada dry conflicts (a pitch-shifted copy of the same voice)
are the weakest: 5.9% independent, 11.6% repeated. Single-speaker refusals and ambiguous replies are unaffected
(the verifier is never relaxed): 1 of 214 held-out, the same pre-existing case as before.

## Remaining safety limitation (why this is not the default)

The held-out overlapping-speaker suite still has **1 unauthorized approval in 338** on a single recording
(docs/CONFIRMATION_RELIABILITY.md), and the second spoken confirmation, which makes spoken ordering usable in real
rooms, trades some of that margin away (above). The zero-tolerance gate for voice-only ordering is not met. The one-voice detector is trained on synthetic voices
and hasn't been validated in real rooms. It also rejects some clean single speakers: in this round's real-audio check,
one of three synthetic consents was refused as possible overlap. The stop window gives people a moment to object but
doesn't solve overlapping speech. **Spoken-only confirmation is not production-safe.** Use it in controlled
demonstrations, with one speaker at the table.

## Verification (this round)

- `backend/tests/test_spoken_confirmation.py` (28 tests): configuration parsing and safe default, capability report,
  review-first for five natural phrasings, a complete voice-only order with one ticket, version binding, six negative
  or ordinary utterances, unverified-consent explanation, overlap, browser recognition, another table's receipt,
  stop/staff fallbacks, model readings never standing in for the verifier, the button default, and session isolation.
- Real synthetic audio against an isolated `SPOKEN_CONFIRMATION=spoken` container (local Whisper and consent
  verifier). Positive: Piper Alba "Yes, confirm the order." and macOS Rishi "Confirm the order." each placed
  exactly one order after the stop window, and repeated dispatch calls didn't duplicate it. macOS Rishi "Yes, place my
  order." was refused as possible overlapping speech (a safe false reject). Negative: "No, don't confirm the order.",
  "Yes, but add a coffee.", "My friend says the dosa here is really good.", "Wait, let me think." placed nothing.
- **Not tested:** a physical microphone in a room, and real overlapping voices. These need a human check.
