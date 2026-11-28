# DineFlow release report

## 1. Executive summary

Automatic mode removes language selection from the start of a customer session. The same cart survives localized replies, code-mixed orders and language changes. The original English and Hindi transcript failures now pass regression tests. Narrow multi-action plans execute atomically and exact final voice consent requires fresh review evidence.

The default model completed the English synthetic demo with real audio, a ₹290 order and kitchen integration on ARM64 and emulated AMD64. Broader synthetic recognition remains unreliable, especially in Hindi and Kannada. The English demonstration is conditional on physical rehearsal. The full multilingual voice-first objective remains below release acceptance.

## 2. Repository status

Started on clean `main` at `f5d05398370206a7c80e9b2cb140e4eb5a70e17d`. The first local checkpoint is `a2e3b29` and the verified application source checkpoint is `edba2d4`. This report accompanies the final local commit on `main`. The parent of each commit and the exact final ID can be inspected with `git log -3 --oneline`. No source, model, recording or video was published. The existing service on port 3000 and its database were left available. Release validation used disposable instances on alternate loopback ports.

Primary changes include `backend/app/locale.py`, `consent.py`, `speech.py`, `understanding.py`, `conversation.py`, the customer and microphone UI, release test fixtures, evaluation tools and the isolated `training/` pipeline.

## 3. Architecture

The browser uses MediaRecorder and real level feedback, stops capture before playback and uploads bounded audio. FFmpeg normalizes to 16 kHz mono PCM. Automatic Whisper chooses an acoustic language. The optional local regional profile selectively routes to IndicConformer. The reply locale uses script, lexical cues, the decode result and session context. Chrome browser recognition remains opt-in. The transcript and normalized representation are distinct.

The existing sparse intent model and fast path feed a menu-grounded planner. It supports ordered, typed cart actions, staged clarification, same-turn quantity replacement and multilingual readback. SQLite validates prices, cart version, availability and IDs. A separate customer affirmation after review is required. The voice path validates a short-lived server receipt bound to the review. Locale-matched browser voices or local eSpeak read the response. The kitchen and customer poll actual persisted orders and statuses. [Architecture](ARCHITECTURE.md) · [Language](LANGUAGE_DETECTION.md) · [Conversation](CONVERSATION_ENGINE.md) · [Security](SECURITY.md)

## 4. Model evaluation

Base was retained after the forced and automatic runtime data, a weaker Small q5_1 English demo and an inconclusive-to-negative LoRA training comparison. Forced IndicConformer improved Hindi and Kannada on fixtures. Automatic routing struggled in Kannada, where acoustic misidentification commonly prevented the regional decoder from being reached. The unscored CTC output still requires explicit screen or typed final consent. A separate SpeechBrain acoustic language identifier was also benchmarked. It classified 1/20 English, 17/20 Hindi and 8/20 Kannada fixtures correctly and was rejected for general routing. Qwen was screened from its published artifact and resource footprint. No local LLM inference benchmark or integration was completed. [Model decisions](MODEL_BENCHMARKS.md) · [ASR benchmark](ASR_BENCHMARK.md) · [Model registry](MODEL_CARD.md)

## 5. Language performance

| Layer | English | Hindi | Kannada |
|---|---:|---:|---:|
| Reproduced baseline text intent/task | 45/46 | 47/48 | 42/46 |
| Updated existing text intent/task | 45/46 | 47/48 | 42/46 |
| Updated reply language on explicitly localized existing cases | 46/46 | 48/48 | 46/46 |
| Final automatic audio tasks | 8/20 | 0/20 | 0/20 |
| Optional forced regional audio at baseline | — | 13/20 | 7/20 |
| Optional automatic regional audio | — | 11/20 | 1/20 |

The new 26-turn automatic text set initially passed 19/26 and passed 26/26 after root-cause fixes. A separate frozen 17-turn set initially passed 13/17 and passed 17/17 after fixing plural dish names and English cues. These match exact cart, reply locale, clarification and negative order expectations. They are small text samples and the retest results are regression evidence. The existing held-out intent labels do not measure an exhaustive exact action plan. New coverage includes Hinglish, romanized Kannada, short ambiguous turns and multiple language changes. A 90% independent exact-plan target remains unverified. A separate five-clip public human Hinglish probe produced 98.9% WER in Automatic mode. It measured general speech recognition, without restaurant action scoring.

Network-isolated synthesis returned nonempty WAV audio for all three locales. Controlled Chromium regional playback tests verified locale-specific pathways and fallback. Human listening and pronunciation quality remain open.

## 6. Reported failures

| Case | Root cause and observed new result |
|---|---|
| “Add 1 dosa, 1 masandosa, 1 panitika and 2 filter coffee. So, actually make it 3 filter coffee.” | Confirmed prior empty cart and generic failure. The old intent treated the correction as a single quantity update and exact coffee suppressed fuzzy lookup elsewhere. The new text regression stages one Masala Dosa, one Paneer Tikka and three Filter Coffees, asks which additional dosa to use and commits once after the choice. A Plain Dosa answer produces ₹540. |
| “एक मसाल दोसा ऐड करो” | Confirmed prior unknown intent. Added native/script normalization and a code-mixed operation cue. The text and Chromium regression add one Masala Dosa and reply in Hindi with ₹120. |
| “Suggest me your bestseller” | Already recognized at starting HEAD. Current behavior distinguishes the sales history from restaurant recommendations. A held-out backend case checks the response before and after actual completed test orders. |

The two reported utterances were reproduced as transcript inputs. No physical microphone recording of those utterances was used.

## 7. Performance

Semantic processing stayed in the low-millisecond range. The final Automatic run took 2.28 s median transcription versus 1.19 s in the new fixed-locale baseline. Peak stages and timings are separated from audible latency. Concurrent ASR is bounded at one active job. Short and long recordings share a configured upload and inference bound. [Performance and limits](PERFORMANCE.md)

## 8. Verification

The executed release checks covered Python tests, TypeScript/Vite, Chromium, persistent orders and kitchen status, automatic language evaluation, network-isolated audio and synthesis, negative audio consent, independent text/cart scenarios, and pretrained and trained model comparisons. The core commands were:

```sh
PYTHONPATH=backend .venv/bin/pytest backend/tests -q
./scripts/verify-submission.sh
npm --prefix frontend run build
DINEFLOW_BASE_URL=http://127.0.0.1:3392 DINEFLOW_TEST_AUDIO=/tmp/dineflow-sprint/browser-quiet.wav npm --prefix frontend test
DINEFLOW_PORT=3392 docker compose -p dineflow-auto-arm config
DINEFLOW_PORT=3392 docker compose -p dineflow-auto-arm build
DINEFLOW_PORT=3392 docker compose -p dineflow-auto-arm up -d --no-build
./scripts/smoke-test.sh --url http://127.0.0.1:3392 --project dineflow-auto-arm --restart
DOCKER_DEFAULT_PLATFORM=linux/amd64 DINEFLOW_PORT=3394 docker compose -p dineflow-auto-amd build
DOCKER_DEFAULT_PLATFORM=linux/amd64 DINEFLOW_PORT=3394 docker compose -p dineflow-auto-amd up -d --no-build
./scripts/smoke-test.sh --url http://127.0.0.1:3394 --project dineflow-auto-amd --restart
python3 scripts/voice-smoke.py --auto --language en-IN --url http://127.0.0.1:3392
python3 scripts/voice-smoke.py --auto --language en-IN --url http://127.0.0.1:3394
python3 scripts/voice-safety-smoke.py --url http://127.0.0.1:3392
python3 scripts/voice-eval.py --url http://127.0.0.1:3392 --auto --split heldout \
  --fixtures /tmp/dineflow-sprint/audio --output /tmp/dineflow-sprint/release-audio.json
SSL_CERT_FILE="$(.venv/bin/python -m certifi)" .venv/bin/python scripts/public-speech-eval.py \
  --url http://127.0.0.1:3397 --output /tmp/dineflow-sprint/coshe-results.json
```

Backend pytest finished with 97 passed, 0 failed and 0 skipped. Chromium finished with 12 passed, 0 failed and 0 skipped using the virtual WAV input. The frontend build and dependency verifier passed, with zero frontend audit advisories reported at execution. A clean Git archive built and passed smoke with no worktree models or environment file. The Compose builds and restart smokes passed on both architectures, with no `.env` and no provider credentials. AMD64 ran in emulation. English synthetic voice completion was 5/5 on each. Four actual synthetic audio safety probes resulted in zero unauthorized orders. SQLite confirmation tests include stale reviews, duplicate confirmation, concurrent delivery and forged or cross-session evidence. Requested settings, availability and price snapshot tests assert persisted effects. Browser permission testing and playback interlocks use controlled simulations. The virtual microphone test encodes browser MediaRecorder audio and sends it to the actual backend. A network-isolated ARM64 container decoded WAV, AAC and Ogg files, returned all three synthesis WAVs, and left no per-upload temporary audio directories.

## 9. User experience

Chromium visual inspection covered customer widths 320, 390, 768, 1024 and 1440 px, Hindi/Kannada rendering, kitchen and admin. Separate captures verified clarification, order review and order placed states. The screenshot harness asserted zero horizontal overflow. The UI preserves the foreground microphone, localized text, visible cart, replay, mute and fallback. The included synthetic WAV tested MediaRecorder and controlled playback. Actual physical audio playback is a separate check.

## 10. Hackathon compliance

| Requirement | Status and evidence |
|---|---|
| Root Compose, single public local port | Configured and validated. Port default is 3000. Disposable verification used alternate loopback ports. |
| No credentials or environment file | Verified builds, startup and smoke without them. Optional browser service remains customer opt-in. |
| Actual voice with local model | English synthetic voice-to-kitchen and Chromium capture verified. Regional recognition remains experimental. |
| Offline runtime | ARM64 verified local transcription for three inputs and eSpeak synthesis in three locales with container networking disabled. First build still downloads packages and weights. |
| Source, dependencies and licensing | Repository contains source and metadata. Public trained artifacts, private audio and generated databases stay outside Git. |
| ARM64 and AMD64 | Native ARM64 and emulated AMD64 verified. Native x86 and AMD64 regional speech unverified. |
| Public release | Source remains local. Staff prototype routes are restricted to localhost by the default binding and lack production authentication. |

[Compliance checklist](HACKATHON_COMPLIANCE.md) · [Dependencies](DEPENDENCIES_AND_RISKS.md)

## 11. Physical microphone and listening gates

Run the exact [physical rehearsal sequence](MANUAL_VOICE_TESTING.md) with English, Hindi, Kannada, code-mixed speech and an automatic language switch. It lists localhost URLs, expected quantities, amounts, explicit consent and corresponding kitchen status. Use optional diagnostic export to record text and outcomes.

## 12. Remaining limitations

Default Hindi and Kannada acoustic task completion remains below acceptance. Systematic human accent coverage, physical capture, native listening, restaurant noise and end-of-speech-to-audible latency remain open. A five-clip public Hinglish ASR probe supplies limited human audio evidence. Audio augmentation evidence is limited to a synthetic chatter probe. Short unknown language inputs can require a retry. Mixed orders with unrestricted grammar, multiple simultaneous clarifications, arbitrary customizations and language combinations remain limited. The optional experimental hands-free path lacks verified barge-in. Staff access and session lifecycle are appropriate for a local prototype only. The corpus was smaller than the requested large multilingual coverage goals.

An actual 12-update synthetic LoRA experiment completed. It showed no meaningful task benefit. General Indian speech, larger adaptation, balanced speech and code-mixed training were deferred because usable representative training splits were unavailable without access or further adjudication. The public human Hinglish data was licensed and used for evaluation only. Export and quantization were skipped after the candidate failed the accuracy gate. [Training report](TRAINING_REPORT.md) · [Dataset card](DATASET_CARD.md)

## 13. Launch

```sh
docker compose up --build
```

Open [customer](http://localhost:3000/), [kitchen](http://localhost:3000/kitchen), [management](http://localhost:3000/admin) or [diagnostics](http://localhost:3000/?table=12&voice-test=1). Keep Automatic selected. Initial build requires internet. The [demo guide](DEMO_GUIDE.md) uses a fresh browser session and leaves existing history intact.

## 14. Release assessment

**CONDITIONAL for an English hackathon demonstration.** The English synthetic audio-to-kitchen path, order safety, browser capture and restart behavior passed. Rehearse the physical microphone and audible response on the device used for the demonstration.

**NOT READY for the full multilingual voice release.** Broad automatic Hindi and Kannada task completion and reliable voice consent remain open. Text and screen recovery are available while those acoustic gaps remain.
