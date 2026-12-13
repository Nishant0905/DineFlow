# Screenless device mode

**Status: software interface, browser simulator, reference client and tests. No device hardware has been
built, bought or tested.** A "device" is any client holding a device token. Physical microphones, speakers,
buttons and room acoustics still need a human check ([MANUAL_VOICE_TESTING.md](MANUAL_VOICE_TESTING.md)).

## What a device does

A table device is a speaker, a microphone and one button. It never shows anything, so every state is audible:

| Cue (`cue` in every response) | Meaning | Reference tone |
| --- | --- | --- |
| `listening` | Recording now (client-side) | rising 660→880 Hz |
| `thinking` | Turn sent, waiting (client-side) | 523 Hz |
| `done` | Request handled, cart may have changed | 784→1047 Hz |
| `question` | DineFlow needs an answer (which dish, which line, quantity) | 659→784 Hz |
| `confirm` | Order is under review and waiting for explicit consent | 523→659 Hz |
| `ordered` | An order reached the kitchen | 784→1319 Hz |
| `staff` | A staff request was opened | 440→554 Hz |
| `error` | Nothing changed; the reply says what to do | falling 330→247 Hz |

The spoken reply follows the cue. With `speak=true` the server returns it as WAV (`audio_wav_base64`) from the
same local Piper / eSpeak NG voices as the web app.

### One button

| Gesture | Meaning |
| --- | --- |
| Hold | Push to talk (records while held) |
| Three quick presses | Confirm the order under review (the physical confirmation fallback) |
| Two quick presses | Cancel the review; the cart is kept |
| One press | Repeat the last reply |

An ordinary push-to-talk hold can never be read as a confirmation: only three separate presses within
450 ms of each other are, and the server applies the rules below regardless of what the client claims.

During a **pre-dispatch hold** (after a verified spoken "yes", when `SPOKEN_DISPATCH=hold`) two quick presses
stop the order before the kitchen sees it ("Stopped. Your order has not been sent."). Two quick presses in the
first moments after dispatch cancel the just-placed order if the kitchen has not accepted it (the two-minute
customer-cancellation rule). The device then calls `POST /device/dispatch` to hear "Order DF-… was sent"; the
server places due orders by itself even if the device has gone away.

#### Gesture review (final Round 3)

Kept as is: three quick presses to confirm, two to cancel. Alternatives considered:

| Option | Assessment |
| --- | --- |
| Long press to confirm | Rejected: a hold is push-to-talk. Overloading it would make an ordinary "hold and say yes" indistinguishable from a deliberate confirmation, the exact thing the gesture must never be |
| Dedicated second "confirm" button | Clearer, and recommended for hardware (below), but needs a second physical control; the software gesture API already accepts any deliberate action reported by an authenticated device |
| Triple press (current) | Three separate presses within 450 ms of each other: hard to do by accident while holding to talk, easy to say ("press the button three times quickly") in all three languages; the server still requires a finished review, the reviewed cart's id, the 90 s window, no playback in progress and a valid device token |

The spoken instruction is repeated with every review ("You can also press the button three times quickly to
place it, or twice to cancel"), with every failed spoken confirmation, and with "I couldn't be sure only one person was speaking". With the
default `SPOKEN_DISPATCH=button` the review itself ends "To place it, press the button three times quickly. To
cancel, press it twice." and a spoken "yes" is answered with the same instruction.
Accidental activation remains possible in principle (a fidgeting customer pressing three times); it can only
confirm the order that was just read aloud, and the order can still be stopped or cancelled.

## API

Staff (`devices:manage` = admin; `devices:reset` = admin or service; see [SECURITY.md](SECURITY.md)):

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/devices` `{name, table_number?, language?}` | Register. Returns the device token **once**; only its SHA-256 is stored. |
| `GET /api/v1/devices` | List (never includes tokens). |
| `PATCH /api/v1/devices/{id}` `{table_number?, language?}` | Assign to a table. Moving tables always starts a fresh session. |
| `POST /api/v1/devices/{id}/revoke` | Revoke immediately; the token stops working. |
| `POST /api/v1/devices/{id}/new-party` | Staff reset: the table's next turn starts a new session. |

Device (`Authorization: Bearer <device token>`):

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/device/turn` (multipart: `request_id`, `audio` **or** `text`, `speak`) | One turn: ASR → consent verification (during a review) → conversation → reply (+ WAV). |
| `POST /api/v1/device/gesture` `{request_id, gesture, review_id, speak}` | `confirm_triple_press` / `confirm_button` / `cancel_double_press` for the pending review. |
| `POST /api/v1/device/dispatch?speak=true` | After a pre-dispatch hold (`SPOKEN_DISPATCH=hold` only): places the held order if due and returns what to say; `state` is `pending`, `placed`, or `none`. Safe to repeat. |
| `GET /api/v1/device/state` | Recovery: authoritative cart, pending review (`confirmation`: review id, seconds left) and latest order. |
| `POST /api/v1/device/new-party` | Next turn starts a new session at the same table. |

## Safety properties (covered by `backend/tests/test_device.py`)

- **Consent stays server-side.** `/device/turn` transcribes, verifies consent and converses in one request,
  so the consent receipt is minted and checked inside the server and never passes through the device. Spoken
  consent must pass the dedicated consent verifier ([CONFIRMATION_RELIABILITY.md](CONFIRMATION_RELIABILITY.md)).
- **Typed text from a device can never confirm**, even the exact phrase. It can build a cart only.
- **Physical confirmation fallback (simulated).** A confirm gesture is accepted only if all hold, otherwise it
  is refused with 409, a spoken reason and `cue: error`, and nothing is sent:
  - a review is pending for **this device's** session at **its** table (`no_review`);
  - `review_id` matches the pending review: any cart change or new review issues a new id, so a gesture
    for an older cart cannot confirm a changed one (`stale_review`);
  - it arrives within `CONFIRM_GESTURE_SECONDS` (default 90 s) of the review (`expired`);
  - the review is no longer being played aloud (`during_playback`, from the synthesized audio's duration,
    with 2 s clock tolerance) — a press cannot race the reading of the order;
  - its `request_id` is new; a repeated id replays the stored response (`replayed: true`).
  Confirmation then goes through the same finalization as every other path: cart version and menu snapshots
  validated, idempotent, one kitchen ticket.
- **Own-voice protection.** While the server-synthesized review is still playing, recorded speech is not
  trusted as consent (`consent_during_playback`): the reply asks the customer to answer after the review.
  A real device must still be half-duplex (no capture during playback).
- **Unverified spoken consent** returns `cue: error`: *"I couldn't confirm that reliably by voice, so your
  order has not been placed. Please say 'yes, place my order' again, press the button three times quickly,
  or say 'call staff'."*
- **Retries are replays**; **no stale results after recovery** (`/device/state` is read from SQLite); speech
  errors are not cached.
- **Isolation.** A device reaches only its own session at its assigned table; reassignment and new party never
  carry a cart across; unassigned and revoked devices are refused (401), including mid-session.
- **Concurrency.** Four devices at four tables confirming simultaneously produce exactly four orders, each on
  its own table (test) — see [PERFORMANCE.md](PERFORMANCE.md) for the throughput measurement.

## Simulator and reference client

- **`/device`** (browser): pair with a device token; one large button with the gestures above; a status ring
  showing Ready, Listening, Processing, Speaking, Awaiting confirmation, Order placed, Staff assistance
  requested, Disconnected and Reconnecting; cue tones and spoken replies. A separate **diagnostic view** (not
  something a customer would see) shows the device, table, cart, pending review, latest order, last
  transcript and an event log, plus typed and file input for testing. Retries reuse the request id; a reload
  recovers state from the server; a revoked token returns the page to pairing. Covered by a Chromium test.
- **`scripts/device-client.py`** (standard library only): `register` (administrator), then `--wav`, `--text`
  and `--gesture confirm|cancel` steps in command-line order, cue tones and replies through
  `afplay`/`aplay`/`paplay`, and `--record "<capture command with {path}>"` for a real microphone. Recordings
  are deleted after each turn.

## Hardware reference architecture (not built)

A suggested design for whoever builds the first unit; none of it has been prototyped.

| Part | Suggestion | Why |
| --- | --- | --- |
| Compute | Raspberry Pi Zero 2 W or ESP32-S3 (thin client) | All recognition runs on the restaurant server; the device only records, uploads and plays |
| Microphone | One MEMS mic (e.g. INMP441, I²S) or a 2-mic array with on-board AEC | Close-talk at a table; AEC matters only if full-duplex is ever attempted |
| Speaker | 2–3 W speaker, I²S class-D amplifier (MAX98357A) | Intelligible at a noisy table |
| Button | One large momentary button with a tactile click, plus an LED ring | Hold to talk, triple-press to confirm; the ring mirrors the cue for staff, not as the customer's only signal |
| Confirm button (recommended) | A second, smaller recessed button with a raised check mark, active only while a review is pending | One deliberate press confirms; removes the triple-press timing for customers with limited dexterity |
| Network | Wi-Fi to the restaurant LAN only; TLS to the DineFlow server | No cloud dependency; the token is the only secret on the device |
| Power | USB-C, table power or battery with low-battery cue | Battery handling is not designed |

Firmware loop: idle → (hold) record while held, upload once released → play cue + reply → idle. Never record
while playing (half-duplex). Store the token in protected storage; on 401, stop and show a staff-visible
fault (LED pattern). Retry uploads with the same request id; on boot call `/device/state`.

## Not done / limitations

- No hardware, firmware, wake word, button driver, echo cancellation or battery handling; the gestures are
  simulated in software. Assistant playback suppression on a real speaker and microphone is untested.
- Device tokens do not expire; rotation is revoke + re-register.
- One active session per device. Several devices on one table each get their own session and cart.
