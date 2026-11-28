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
