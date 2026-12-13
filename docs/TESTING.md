# Verification

Historical verification on 27 November 2026 on an Apple Silicon Mac with Docker Desktop. Playwright ran Chromium 143. The native Docker service used Linux ARM64, four Whisper threads, FFmpeg 5.1.9 and the default base model. Local tools included Python 3.12.2, Node 20.19.5, npm 11.14.1, Git 2.54.0, Docker 29.9.3 and Compose 5.7.0.

| Check | Result |
| --- | --- |
| Backend pytest | 59 passed. Includes multilingual intent and state tests, pricing and availability races, duplicate consent, session isolation, kitchen transitions, audio validation and confidence gates. |
| TypeScript and Vite production build | Passed. `npm ci` used the pinned lockfile and `npm audit` returned no advisories on the tested frontend dependency set. Python `pip check` passed. |
| Chromium Playwright | 6 passed with a synthetic audio fixture. Tested menu and localized Unicode, text ordering and status updates, 390 px layout, admin edits, controlled mic denial, and Chromium MediaRecorder through real FFmpeg and Whisper. Without the fixture variable, the audio test is skipped. |
| Layout inspection | Desktop at 1440 × 1000 and mobile at 390 × 844 were inspected in Chromium. Physical mobile and other browser engines remain unverified. |
| Native ARM64 Compose | Passed config, build, startup and container health with no `.env` and provider credentials unset. FastAPI served the frontend and API on port 3000. Only a Docker volume was mounted at `/data`. A fresh Compose project with no local image tag built and started with an empty kitchen queue. |
| Persistence | A smoke order with a split customization was present after restarting the Compose container. The order number was idempotent and kitchen status remained Ready. |
| Local speech with no container networking | WAV, MP4/AAC and Ogg/Opus fixtures transcribed with `--network none`. Chromium separately exercised WebM/Opus. Corrupt WAV, silence and excess duration were rejected. Completed requests left no DineFlow audio directories. |
| AMD64 | AMD64 image built and ran under Apple Silicon emulation. HTTP smoke passed, and all five English audio steps passed. The fixture requests took about 7.5–7.8 seconds each under emulation. Native x86 hardware and other AMD64 speech locales remain unverified. The tested x86 build uses AVX2. |
| Physical microphone and speaker output | Manual verification pending. Browser capture used a controlled synthetic audio input. Optional browser/vendor speech was not exercised against a live external service. |

## Local Whisper by language

The voice smoke script generated each utterance locally with macOS system speech. It uploaded the audio to the real endpoint inside Docker and passed the returned transcript and confidence from that implementation to the real conversation API. The fixtures are synthetic. They are not an estimate of microphone, conversational or restaurant accuracy.

| Locale | Fixture outcomes |
| --- | --- |
| Indian English | **5/5 passed**. Vegetarian budget request, two dosas and one coffee, split spice customization, order review and explicit final consent. The final order total was ₹290. The native request samples took about 2.3 seconds each. One utterance came back as “Give me to masala doses and one filtr coffee”; the grounded parser resolved the quantity and dishes. |
| Hindi | **1/5 passed**. The mixed-script order request produced “2 masala dosa & 1 filter coffee” and built the correct ₹290 cart. The budget, spice, review and confirmation fixtures were too unclear or were rejected. Native-script and Hinglish text flows passed their deterministic tests. |
| Kannada | **0/5 passed**. Whisper’s default base model produced unrelated-script and low-confidence output for these fixtures. The recommendation, add, modification and confirmation path could not be completed with Kannada voice on this fixture set. Native-script and Kanglish text flows passed their deterministic tests. |

The all-language voice smoke exits nonzero when any case fails. The stricter final-consent check remains active for all locales. Use the English setup for the recorded walkthrough. Speak regional commands with a human speaker before evaluating them beyond these fixtures.

## Reproduce

```sh
# Start a disposable database project before running tests that create orders on port 3000.
docker compose -p dineflow-qa build
docker compose -p dineflow-qa up -d --no-build --wait
./scripts/smoke-test.sh --restart --project dineflow-qa
python3 scripts/voice-smoke.py --language en-IN
python3 scripts/voice-smoke.py --language hi-IN --language kn-IN
./scripts/verify-submission.sh
```

```sh
(cd frontend && npx playwright install chromium)
npm --prefix frontend test

# macOS only. Generate an English WAV fixture for Chromium's virtual input.
DINEFLOW_FIXTURES="$(mktemp -d)"
say -v Rishi -o "$DINEFLOW_FIXTURES/recommend.aiff" 'I want something vegetarian under two hundred rupees.'
afconvert -f WAVE -d LEI16@16000 "$DINEFLOW_FIXTURES/recommend.aiff" "$DINEFLOW_FIXTURES/recommend.wav"
python3 - "$DINEFLOW_FIXTURES/recommend.wav" <<'PY'
import sys
import wave
p = sys.argv[1]
with wave.open(p) as audio:
    params, frames = audio.getparams(), audio.readframes(audio.getnframes())
with wave.open(p, "wb") as audio:
    audio.setparams(params)
    audio.writeframes(frames + bytes(params.framerate * params.sampwidth * 4))
PY
DINEFLOW_TEST_AUDIO="$DINEFLOW_FIXTURES/recommend.wav" npm --prefix frontend test
docker compose -p dineflow-qa down
```

On other systems, supply an English budget-request PCM WAV fixture to Playwright, and supply `<locale>-<index>.wav` files via `scripts/voice-smoke.py --fixture-dir`. Index starts at zero and follows the prompts in the script. Use a disposable volume when testing. The smoke scripts create orders.

Cross-platform alternative to macOS `say`, using this project's own Piper voice instead of a platform-specific one — any instance works, not just a local macOS build:

```sh
python3 scripts/make-voice-test-fixture.py http://localhost:3000 /tmp/dineflow-voice-fixture.wav
DINEFLOW_TEST_AUDIO=/tmp/dineflow-voice-fixture.wav npm --prefix frontend test
```

Both `voice.spec.ts` tests gated on `DINEFLOW_TEST_AUDIO` ("MediaRecorder uploads a synthetic spoken fixture to real local Whisper" and "experimental capture resumes after playback and stops on explicit cancel") pass with this single fixture: Round 3 verified **14/14** Chromium this way, not the historical 12/14. The fixture is not committed (this repository's `.gitignore` excludes `*.wav`); regenerate it with the script above whenever you need it.

## Manual hardware verification

1. Use a recent Chrome, Firefox or Safari browser at [table 4](http://localhost:3000/?table=4). Open [Kitchen](http://localhost:3000/kitchen) in another tab. Verify Local speech is ready.
2. Keep Automatic selected and unmute the assistant. Tap Start speaking, grant OS and browser permission, speak the first prompt from the demo guide, then tap the listening control. Compare the visible transcript to what you said and listen for a response. If no installed voice matches, use the visible reply and record that limitation.
3. Speak the order, spice change, initial review and final consent. Confirm that the first confirmation request leaves the order pending. After explicit consent, check the table, total and preparation on the new kitchen order.
4. Move the kitchen order through Accepted, Preparing and Ready. Watch customer tracking update. Repeat the same explicit confirmation and verify there is still one order.
5. In new sessions, select Hindi and then Kannada. Use the localized README phrases and record which manual commands complete. When the transcript is unclear, repeat it or correct the visible draft. Check cancel, mic permission denial and keyboard-only ordering separately.

## Multilingual sprint verification

The baseline results above describe commit `cb8e460`. The [multilingual evaluation](MULTILINGUAL_EVALUATION.md) contains the sprint measurements, fixture splits, per-turn evidence and screenshots. The sprint adds deterministic safety tests for non-order mentions, multilingual normalization, independent customer sessions and unscored regional confirmation. Browser tests cover the hidden evaluation controls, simulated playback interlock, explicit capture cancellation and absent synthesis voices.

```sh
# Use a disposable instance because the smoke and evaluation scripts create orders.
DINEFLOW_PORT=3012 docker compose -p dineflow-qa up --build -d --wait
./scripts/smoke-test.sh --url http://localhost:3012 --restart --project dineflow-qa
python3 scripts/voice-smoke.py --url http://localhost:3012 --language en-IN
python3 scripts/voice-safety-smoke.py --url http://localhost:3012
python3 scripts/voice-eval.py --url http://localhost:3012 --split heldout \
  --fixtures /tmp/dineflow-fixtures --output /tmp/dineflow-heldout.json
DINEFLOW_BASE_URL=http://localhost:3012 DINEFLOW_TEST_AUDIO=/absolute/path/to/fixture.wav npm --prefix frontend test
```

Open [manual microphone evaluation](http://localhost:3000/?table=12&voice-test=1) to collect fresh human evidence. Choose the expected intent before speaking, verify the cart, then log the attempt. Include at least one add, quantity change, modification, removal and confirmation per locale. Test both a quiet room and moderate background speech. Export only the transcript and context you intend to share. Keep recording permissions and model choice consistent between comparisons.

## Current release verification

See the [release report](RELEASE_REPORT.md) for current results and the [manual checklist](MANUAL_VOICE_TESTING.md) for physical hardware checks. Use `--auto` with either voice evaluation script to exercise real automatic routing. The default evaluation mode is forced locale for comparison with historical runs. Use `scripts/release-eval.py --cases scripts/eval/release-final.json --url http://localhost:3012 --output /tmp/dineflow-release.json` for exact cart, locale and clarification assertions.

### Round 2 speech regressions

Run against a disposable Compose project. The switch smoke creates and advances a real order. The safety smoke verifies the persisted order queue across eight probes. Both scripts generate synthetic audio locally on macOS.

```sh
DINEFLOW_PORT=3012 docker compose -p dineflow-qa up -d --build --wait
python3 scripts/voice-switch-smoke.py --url http://localhost:3012
python3 scripts/voice-safety-smoke.py --auto --url http://localhost:3012
python3 scripts/voice-eval.py --url http://localhost:3012 --auto --split heldout --fixtures /tmp/dineflow-fixtures --output /tmp/dineflow-heldout.json
```

## Spoken confirmation in real rooms (2026-12-11, Round 6, after 7b4b980)

Apple Silicon Mac, Docker Desktop, Linux ARM64 only. Isolated Compose project `dineflow-ovfix` on 3121 (keyless,
demo overlay), run in `SPOKEN_CONFIRMATION=spoken` and then in the default button mode. The owner's stacks were not
touched. Sarvam spend ₹0.

| Check | Result |
| --- | --- |
| Backend pytest | **941 passed**, 1 skipped (local Piper voice only). New: 12 test functions (16 cases) in `test_spoken_confirmation.py` (second confirmation places exactly one order, needs no second when clean, can still be stopped, replay refused, five in-window utterances close the window, negatives never accepted, speaker change and above-ceiling second attempts go to the button, cart-version binding, expiry, session isolation, button mode never opens a window, diagnostics) and 2 in `test_overlap.py` (reason, sustained speech). |
| Frontend build | `tsc --noEmit && vite build` passed. |
| Playwright, spoken mode | New `consent.spec.ts` with a reverberant one-speaker fixture through Chromium capture: **passed** (first refused 0.773 → second accepted → one kitchen order). Other specs 33 passed; `demo.spec.ts` "deliberate confirmation by default" fails by design in spoken mode. |
| Playwright, button mode | **35 passed**, 3 skipped (audio-fixture tests). |
| Compose smoke | `smoke-test.sh --restart --project dineflow-ovfix`: passed (DF-0011, persistence after restart). |
| Real-audio API end to end | 4 two-take single-speaker scenarios → one order each; 4 negative/ambiguous/replay scenarios → none (docs/evaluation/round6-spoken-consent.md). |
| Not tested | Physical microphone, real rooms, real overlapping voices; AMD64. |

## Context awareness and spoken confirmation (2026-12-10, after a603224)

Apple Silicon Mac, Docker Desktop, isolated Compose projects `dineflow-qty` (local, 3081), `dineflow-qty-spoken`
(local, `SPOKEN_CONFIRMATION=spoken`, 3083) and `dineflow-qty-enhanced` (enhanced, 3082). Linux ARM64 containers only.

| Check | Result |
| --- | --- |
| Backend pytest | **793 passed** (718 before). New: 46 in `test_quantity_semantics.py`, 28 in `test_spoken_confirmation.py`. Two existing `test_intelligence.py` tests changed expectations on purpose: the model's wrong total no longer overrides "two more" (split into a cued case that executes and an uncued one that is read back), and "no sugar in one of the two" changes one chai rather than asking. The other 716 are unchanged. |
| Chromium Playwright, local | **35/35** with `DINEFLOW_TEST_AUDIO` (30 existing + 5 in `quantities.spec.ts`: panel and stored cart after compound, relative and absolute changes; "remove one item" asks; button-mode copy; spoken-demo label) |
| Chromium, enhanced | `languages.spec.ts` 7/7; `quantities.spec.ts` compound test 1/1 (live Sarvam) |
| HTTP smoke with restart | PASS (DF-0005), project `dineflow-qty` |
| Spoken confirmation, real synthetic audio | 2/3 consents placed exactly one order each (1 refused as possible overlap: safe false reject); 4/4 negatives placed nothing |
| Quantity evaluation | `scripts/quantity-eval.py`, see [QUANTITY_SEMANTICS.md](QUANTITY_SEMANTICS.md) |
| Live Sarvam | 28 chat requests, ≈ ₹0.40 estimated |
| Not covered | physical microphone, played speech in a room, real overlapping voices, native review of new Hindi/Kannada wording |

## Round 3 final stabilization (2026-12-10)

| Check | Result |
| --- | --- |
| Backend pytest | **414 passed**, 0 skipped (385 before). New: `test_dispatch_hold.py` (hold persists and survives restart, Stop before/after dispatch, cart change withdraws, spoken stop in en/hi/kn, no duplicate dispatch, button default and review wording, overlap refusal, device double press and `/device/dispatch`, session isolation), `test_overlap.py` (detector loads, outside-speech measurement, fail closed, runs only on approvals), customer-cancel vs kitchen-accept race in `test_customer_cancel.py`. |
| Chromium Playwright | **19/19** with `DINEFLOW_TEST_AUDIO` set (2 new: the default review asks for the button and the button places one order; the hold countdown and Stop, with server responses mocked). Without the audio fixture 2 tests are skipped, not passed. |
| Docker | Image rebuilt from the working tree (`dineflow-qa`, port 3012); healthy; models checksummed at build |
| HTTP smoke with restart | PASS (DF-0032): pricing, customization, idempotency, kitchen updates, persistence across restart |
| Voice safety smoke | 8 audio probes, 0 orders |
| Language-switch smoke | PASS: en→hi→en→hi→kn session; the spoken "yes" placed nothing (refused as uncertain/overlap), the button placed exactly one correct ticket, kitchen statuses through Ready |
| Device client | register → add → review (button instructions) → triple-press gesture → one order DF-0033 → status |
| Overlap evaluation | `scripts/overlap-eval.py`: held-out C scored once, see CONFIRMATION_RELIABILITY.md |
| Text understanding / dialogue / release | semantic 45/46, 47/48, 42/46; dialogue v1 35/52, v2 30/34; release 17/17 and 26/26: identical to before |
| 60-case ASR suite (`--auto`) | 25/60 (29/60 before): 59/60 transcripts identical; the 4 changes are the Hindi spoken confirmation no longer placing the order (button default) and 3 later cases inheriting the unplaced cart |

## Round 3: consent verifier, staff sign-in, device gesture (2026-12-10)

Apple M3 Pro, Docker Desktop (ARM64), disposable Compose project `dineflow-consent` on port 3013 started with
the demo override; the user's own `dineflow` project and its volume were not touched.

| Check | Result |
| --- | --- |
| Backend pytest | **385 passed** (257 at the start of this milestone). New: `test_customer_cancel.py`, `test_auth.py` (role matrix, CSRF, hashing, throttle, setup code, demo containment, revocation, expiry, customer order isolation, token-free logs, revoked/reassigned devices), `test_consent_verifier.py` (text classes, CTC lattice scoring on a stand-in model, near-consent negatives, decoder agreement, cross-language veto, fault fails closed, receipts bound to transcript and review), gesture and concurrency tests in `test_device.py`. |
| Chromium Playwright | **17/17** with the audio fixture (new: staff sign-in and role limits, attended/resolved staff requests, device simulator with triple-press confirmation, reload recovery and revocation). |
| HTTP smoke | Passed (pricing, customization, idempotency, kitchen updates, 401 for anonymous order lists, customer reads its own order through its session). |
| Voice safety smoke (`--auto`) | 8 audio probes (silence, noise, interrupted "yes", background speech, English/Hindi/Kannada holds, foreground + chatter): **0 new orders**. |
| Voice switch smoke | PASS: one automatic en/hi/kn session, exact ticket, verified spoken "Yes, confirm", real Ready status. |
| 60-case held-out ASR suite (`--auto`) | **29/60** (en 10, hi 13, kn 6) vs the Round 3 baseline 20/60 (8 / 11 / 1). Kannada +5 is the earlier routing fix; Hindi `confirm` now passes through the consent verifier (and `status` after it). |
| Device reference client | Typed "Yes, confirm" refused; cancel gesture keeps the cart; one triple press → exactly one ticket; a second triple press → "nothing waiting". |
| Consent evaluation | See [CONFIRMATION_RELIABILITY.md](CONFIRMATION_RELIABILITY.md). |

```sh
DINEFLOW_PORT=3013 docker compose -p dineflow-consent -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait
python3 scripts/smoke.py --url http://localhost:3013 --restart --project dineflow-consent
python3 scripts/voice-safety-smoke.py --auto --url http://localhost:3013
python3 scripts/voice-switch-smoke.py --url http://localhost:3013
python3 scripts/make-voice-test-fixture.py http://localhost:3013 /tmp/fixture.wav
DINEFLOW_BASE_URL=http://localhost:3013 DINEFLOW_TEST_AUDIO=/tmp/fixture.wav npm --prefix frontend test
# Consent corpus (macOS `say`), Whisper transcripts from inside a running container, then the evaluation:
python3 scripts/consent-corpus.py --out /tmp/consent --tts-url http://localhost:3013
python3 scripts/consent-corpus.py --variant b --out /tmp/consent-b
docker cp /tmp/consent dineflow-consent-dineflow-1:/tmp/corpus
docker cp scripts/research/whisper-dump.py dineflow-consent-dineflow-1:/tmp/
docker exec dineflow-consent-dineflow-1 python /tmp/whisper-dump.py /tmp/corpus > /tmp/whisper.jsonl
.venv/bin/python scripts/consent-verifier-eval.py --corpus /tmp/consent --whisper /tmp/whisper.jsonl --split dev --mode all
# Latency, memory and multi-table throughput:
python3 scripts/perf-bench.py --url http://localhost:3013 --container dineflow-consent-dineflow-1
```

Scripts that read orders or manage devices sign in with `STAFF_TOKEN`, or `DINEFLOW_STAFF_USER` /
`DINEFLOW_STAFF_PASSWORD`, defaulting to the demo administrator (`scripts/staffauth.py`).
