# DineFlow Round 3 release report

Branch `feature/round3-product-upgrade`. Final code commit **`54f8b99`**; this report, the progress log and the rehearsal
guide are in the documentation commits after it (`git log --oneline -4`). Earlier Round 3 commits: `b2b5d99`, `7b095a2`,
`190a7c2`, `92320b2`. Nothing has been pushed or deployed.

**Status: a working, locally tested prototype, not production-ready.** Every speech result below comes from
synthetic voices and artificial mixing. No physical microphone, real restaurant, native Hindi/Kannada reviewer or
hardware device has been involved yet.

## Contextual intelligence update (latest)

Code commits `519ae3b` (semantic understanding, recommendations, Alba) and the following Sarvam/documentation
commit. Nothing pushed or deployed.

- **Understanding:** a local multilingual sentence encoder replaces keyword growth for request types. "What's
  there for food today?" now gives a short overview of what is served now. Held-out understanding is 100/121
  (sparse 35/121). See `SEMANTIC_UNDERSTANDING.md`.
- **Safety of the new layer:** it is read-only and only proposes, and the deterministic backend validates.
  - "My friend said the rava dosa is excellent" → offered, not added.
  - "Don't add any coffee" → nothing changes.
  - 0/21 must-not-act sentences changed a cart.
- **Recommendations:** at 10:00 → "I'd go with the Masala Dosa and Filter Coffee this morning. Would you like
  that?"; at 12:30 → Paneer Tikka for lunch; outside meal periods → no time claim. See `RECOMMENDATIONS.md`.
- **Voice:** Alba is the default English voice, verified in the container.
- **Sarvam:** optional and implemented with mocked tests only; no live results without a key. See `SARVAM.md`.
- **Profiles, resources, privacy and cost:** `DEPLOYMENT_PROFILES.md` (2 GB / 2 CPU, peak ≈1.31 GiB).
- **Human accent protocol:** `HUMAN_EVALUATION.md` (not yet run).
- **Tests:** 510 backend tests passed plus 2 strict xfail, in both modes. Chromium 19/19 against the rebuilt
  container. Compose smoke with restart passed.

## Judge-facing summary

DineFlow is a voice-first ordering assistant for Indian restaurants. It runs entirely on one local server (one
Docker container, no API keys, no paid services, no runtime downloads) in English, Hindi and Kannada.

- **Conversation:** remembers context ("add one of those"), handles several dishes in one sentence,
  self-corrections ("no, make that three"), preparation preferences and grounded recommendations. Every cart
  change is an atomic SQLite transaction, and prices are kept in paise.
- **Speech:** whisper.cpp (English and language detection) and IndicConformer (Hindi and Kannada) run locally.
  Replies use Piper (English) and eSpeak NG (Hindi and Kannada).
- **Safe confirmation:** the assistant reads back the complete order. Placing it then needs a deliberate
  confirmation, either the on-screen "Yes, confirm" or three presses on the table device. The confirmation is
  bound to the exact cart version that was read out, happens exactly once, and is idempotent across retries and
  restarts.
  - A spoken "yes" is verified by a dedicated consent verifier and a one-voice check, and acknowledged.
  - By default it does not place the order by itself: in testing, a second person's "no, wait" could not be ruled
    out reliably enough (details below).
- **Kitchen and staff:** a live kitchen ticket screen. Staff sign in with admin, kitchen or service roles (scrypt
  hashing, first-run setup code, no built-in passwords). Spoken "call the waiter" requests can be marked attended
  and then resolved.
- **Customer safety nets:**
  - "Cancel my order" works in three languages for two minutes, until the kitchen accepts the order.
  - Each customer session sees only its own orders.
  - Customer sessions expire after 12 hours.
- **Screenless device mode:** a one-button table device protocol with an authenticated API (hashed device tokens,
  revocation) and a browser simulator. The hardware is a proposed design only.

| | Status |
| --- | --- |
| Implemented software | Everything above, including the device API and simulator and the `hold` dispatch alternative |
| Tested automatically | 510 backend tests (+2 strict xfail known gaps), 19 Chromium tests, Docker smoke tests, synthetic speech evaluations |
| Proposed, not built | Table-device hardware (`docs/DEVICE_MODE.md`) |
| Pending real-world validation | Human microphone rehearsal (`docs/ROUND3_REHEARSAL.md`), native language review, real noisy rooms, real multi-speaker audio |

## Confirmation safety

| Evaluation (synthetic, scored once on held-out data) | Result |
| --- | --- |
| Held-out B, single-speaker negatives (refusals, holds, questions, decoys, 4 noise conditions) | 0/456 approved, with and without the one-voice check |
| Held-out B, second person refusing | Existing verifier: 4/7 approved. With one-voice check: 0/7 (informative only; B was scored before) |
| **Held-out C** (new overlap suite, 338 negatives) | **Existing verifier: 55/338 approved. With one-voice check: 1/338** |
| Held-out C correct approvals (21 single-speaker consents) | 10/21 → 3/21 (clean speech 3/7 → 3/7; noisy speech 7/14 → 0/14) |

The one remaining held-out C approval is a Kannada consent with a quieter background "Yes, place my order" from
another voice. **The gate for voice-only dispatch (zero unauthorized) is not met, so it is not the default.**

## Overlapping-speaker mitigation

- **How it works:** `backend/app/overlap.py` runs only on recordings the verifier approved. It adds two checks:
  - a small frame-level overlap detector (134 KB numpy MLP, 1.5 ms per recording);
  - a limit on speech before or after the consent words.
- **What it does not do:** it does not identify speakers and stores nothing.
- **Failure behaviour:** it fails closed. It also misfires on some clean single voices, which is the safe
  direction but costs usability.
- **Customer message:** "I couldn't be sure only one person was speaking, so I haven't placed your order. To place
  it, tap “Yes, confirm”."
- **Research details:** `docs/CONFIRMATION_RELIABILITY.md`, "Final Round 3".

## Spoken dispatch, physical confirmation, cancellation

- **`SPOKEN_DISPATCH=button` (default):**
  - The review ends "Tap “Yes, confirm” to send it…" (on the device: "press the button three times quickly…").
  - A spoken "yes" is answered "not placed, tap / press…". There is no second spoken attempt to fail.
- **`SPOKEN_DISPATCH=hold` (evaluated alternative, not default):**
  - A verified one-voice "yes" starts a stoppable hold of announcement + 5 s, roughly 12 s in English. The
    kitchen sees nothing until it passes.
  - The Stop button, a double press, a spoken stop or any cart change withdraws it.
  - It is persisted, survives a restart and is dispatched exactly once.
  - Stop just after dispatch cancels the order if it is still NEW.
  - It never claims that saying "stop" works hands-free: the microphone is push-to-talk.
- **Device gesture:** kept as three quick presses to confirm and two to cancel.
  - Long-press is rejected because it is push-to-talk. A dedicated recessed confirm button is recommended for
    hardware.
  - The server requires a finished review, the reviewed cart's id, the 90 s window, no playback in progress and a
    valid device token.
- **Customer cancellation:**
  - Works in English, Hindi and Kannada for 2 minutes while NEW.
  - After the kitchen accepts, the customer is told staff must help, and nothing claims a cancellation.
  - Cancel versus accept is serialized: one outcome, truthful on both sides (race test).
  - Repeating the cancel is harmless.

## Speech recognition (latest)

60-case synthetic suite, automatic language routing: **25/60** (English 8, Hindi 11, Kannada 6), down from 29/60.

- **Recognition is unchanged:** 59/60 transcripts are identical.
- **Why the score dropped:** the Hindi spoken confirmation no longer places the order under the button default,
  and 3 later cases inherit the unplaced cart.
- **Kannada remains the weakest:** language routing fails and transcripts are poor. Treat Hindi and Kannada voice as
  experimental.

## Automated tests

| Suite | Result |
| --- | --- |
| Backend pytest | 510 passed, 2 strict xfail (known gaps), 0 skipped — with and without the semantic model (was 414) |
| Chromium (Playwright) | 19/19 with `DINEFLOW_TEST_AUDIO` set (2 skip without it; skipped ≠ passed) |
| Docker image | Rebuilt from the tree; healthy |
| HTTP smoke + restart | Pass: idempotency, kitchen updates, persistence |
| Voice safety smoke | 8 probes, 0 orders |
| Language-switch smoke | Pass: the spoken yes placed nothing; the button placed one correct ticket |
| Device client | Pass: one order through the triple-press gesture |
| Text / dialogue / release evaluations | Unchanged: semantic 45/46, 47/48, 42/46; dialogue 35/52 and 30/34; release 17/17 and 26/26 |

## Authentication verification (by automated test)

| Requirement | Test(s) |
| --- | --- |
| Administrator setup works once with the logged code | `test_first_run_setup_needs_the_logged_code_and_works_once` |
| Kitchen and service roles enforced | `test_role_matrix_is_enforced_on_the_server` |
| Unauthorized menu or kitchen changes | `test_every_staff_endpoint_rejects_anonymous_requests`, `test_stolen_or_invalid_tokens_are_rejected` |
| Device registration, token never listed or logged | `test_token_is_shown_once_and_only_its_hash_is_stored`, `test_device_tokens_are_never_listed_or_logged` |
| Device token revocation | `test_unknown_missing_or_revoked_token_is_refused`, `test_revoked_and_reassigned_devices_lose_access_to_previous_orders` |
| Customer session authorization and cross-table isolation | `test_customers_see_only_their_own_orders`, `test_two_devices_are_isolated`, `test_dispatch_endpoints_respect_session_isolation` |
| Expired sessions | `test_expired_customer_sessions_reveal_nothing`, `test_staff_sessions_expire_and_deactivation_revokes_them` |
| Demo accounts rejected in production | `test_demo_accounts_exist_only_in_explicit_demo_mode` |
| Secure cookies in production | `test_production_defaults_to_secure_staff_cookies` |

Keyless startup is preserved. The demo accounts exist only with `docker-compose.demo.yml` and are disabled again
when the stack starts without it.

## Resources and latency (rebuilt image, Apple M3 Pro, Docker Desktop ARM64)

| Measure | English | Hindi | Kannada |
| --- | --- | --- | --- |
| Time to first audible response (p50) | 1.34 s | 0.16 s | 0.20 s |
| Complete spoken response (p50) | 6.6 s | 4.3 s | 3.6 s |
| Same, first audio, 2 GB / 2 CPU | 2.63 s | 0.23 s | 0.25 s |
| Consent check (all verifiers + one-voice check) | — | 0.19 s | 0.19 s |

- **Memory:** peak about 1.1 GB with all models loaded (an earlier run reached 1.35 GB). Plan for 2 GB; it runs
  at 2 GB / 2 CPU.
- **Image size:** 2.4 GB.
- **Concurrency:** 8 tables in parallel gave each table exactly its own order, with no duplicates.
- **Speech processing:** one recording at a time. Simultaneous uploads get an immediate "busy, try again"; there
  is no parallel speech processing and no queue.
- **Deliberate delay:** none by default. `hold` adds about 10–12 s between "yes" and the kitchen.

## Known limitations

- Spoken-only ordering is not safe enough to enable by default: 1/338 held-out overlap approvals. The one-voice
  check is trained and tested on synthetic voices only and misfires on some clean voices.
- Most spoken consent in noise is refused, so the button is the normal path.
- English "Yes, place my order" is often heard as "please" and refused. "Yes, confirm" is the instructed
  phrase.
- Hindi and Kannada each have one synthetic voice. Their wording needs native review, and Kannada recognition
  is weak.
- Hindi and Kannada neural TTS remain unresolved (eSpeak NG voices).
- No hardware, no real echo testing, no HTTPS, rate limiting or audit log, and no external security review.

## Manual testing required

Follow `docs/ROUND3_REHEARSAL.md`: 20 scenarios with expected outcomes and a results table. None has been
performed yet.

## Launch, URLs, voice comparison

```bash
cd ~/WisprXscalar && git switch feature/round3-product-upgrade
DINEFLOW_PORT=3020 docker compose -p dineflow-rehearsal -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait
```

| What | URL |
| --- | --- |
| Customer (table 4) | http://localhost:3020/?table=4 |
| Kitchen dashboard | http://localhost:3020/kitchen |
| Admin dashboard | http://localhost:3020/admin |
| Device simulator | http://localhost:3020/device |

- **Demo staff accounts:** `demo-admin` / `demo-admin-pass`, `demo-kitchen` / `demo-kitchen-pass`,
  `demo-service` / `demo-service-pass` (local only).
- **Existing deployment:** your stack on port 3100 is separate and was not touched.
- **English voice comparison page:** eSpeak, American before and after the fix, and British Alba, Cori and
  Jenny, 30 sentences each, with a blind mode.
  - Open it with `open ~/WisprXscalar/voice-comparison/index.html`. It is a local, git-ignored copy.
  - Regenerate the samples against a running instance with
    `python3 scripts/tts-sample.py http://localhost:3020 <output_dir>`.
  - Choosing the accent is your listening decision; the default is still the corrected American voice.
