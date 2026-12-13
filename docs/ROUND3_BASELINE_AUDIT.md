# Round 3 baseline audit

This audit was performed before any Round 3 code changes, on a checkout whose Round 2 release evidence is at [`docs/RELEASE_REPORT.md`](RELEASE_REPORT.md). It records what the repository actually contains, where it differs from how Round 3 instructions described it, and what Phase 1 (natural voice) changed. Later phases should extend this document rather than replace it.

## Git state at the start of Round 3

The local tag preserving the Round 2 release is `dineflow-round2-baseline` at commit `adaf29638bb5d174523ffc3efd48f3c01383bcff` — not `v1.0.0-round2`/`a870d168...` as described in the assignment brief. The measured numbers in `RELEASE_REPORT.md` at that commit match the historical baseline figures the brief cites (112 backend tests, 14 Chromium tests, 43/43 multilingual checks, the 8/20·11/20·1/20 synthetic audio results), so this is very likely the same release under a different local tag name, not a different release. No git remote was configured in this checkout, so the stated public GitHub repository could not be cross-checked directly.

`main` was already four commits ahead of that tag before this sprint started (`f1c3049` "Integrate local regional speech into the Automatic ordering flow", `a88331e` "Refine pronunciation recovery and verify regional browser playback", `3421d5f` "Recover spoken dish choices within pending menu options", `ad2a268` "Record Round 2 release measurements and rehearsal evidence"). That work is treated as legitimate prior progress. `feature/round3-product-upgrade` branches from `ad2a268`, the tip of `main` at audit time; the baseline tag itself was not touched.

## Architecture as it actually exists

React/TypeScript/Vite builds a static SPA served same-origin by FastAPI on port 3000; SQLite (WAL, `BEGIN IMMEDIATE` writes) owns cart, menu and order state. Speech recognition is whisper.cpp 1.8.3 (resident, loopback-only subprocess) for English and automatic routing, with an optional AI4Bharat IndicConformer CTC path (sherpa-onnx 2.0.3) for Hindi/Kannada baked into the default Docker image. A deterministic parser plus a small resident sparse-similarity model handle intent; all cart mutations and order confirmation are deterministic, transactional, and validated against current SQLite state, never decided by a model. Kitchen and admin are unauthenticated polling dashboards intended for a single local demo deployment. Full detail: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/VOICE_ENGINE.md`](VOICE_ENGINE.md), [`docs/CONVERSATION_ENGINE.md`](CONVERSATION_ENGINE.md).

## Dependency map (keyless, CPU-only, pinned by checksum)

| Layer | Dependency | License | Pinned |
|---|---|---|---|
| ASR | whisper.cpp 1.8.3 + ggml-base.bin | MIT | sha256, build-time |
| ASR (optional, baked into default image) | sherpa-onnx 2.0.3 + AI4Bharat IndicConformer ONNX | Apache-2.0 | sha256, build-time |
| TTS (new, this sprint) | sherpa-onnx 2.0.3 (already pinned above) + `piper_phonemize` 1.5.9 + `en_US-ljspeech-medium` voice | Apache-2.0 / MIT / public-domain dataset | sha256, build-time |
| TTS (fallback) | eSpeak NG (Debian package) | GPL-2.0 (engine only; no model weights to license) | apt, build-time |
| Audio | FFmpeg (Debian package) | LGPL/GPL mix, used as an external process, not linked | apt, build-time |
| Web | FastAPI, Starlette, Uvicorn, Pydantic | MIT/BSD | `requirements.txt` |
| Frontend | React, Vite, TypeScript | MIT | `package-lock.json` |

No component requires a network call, an account, or a credential at runtime. See [`docs/TTS_BENCHMARK.md`](TTS_BENCHMARK.md) for the licensing research behind the new TTS row, including why Hindi and Kannada neural voices were investigated and rejected.

## Runtime resource requirements (previously measured, Round 2)

ARM64 resident memory with both IndicConformer recognizers loaded was about 0.9–1.0 GiB; Docker images were roughly 1.93 GB (ARM64) / 1.97 GB (AMD64). This sprint adds one more resident model (the Piper voice, 63.5 MB on disk, standard VITS memory footprint, not independently re-measured for total RSS yet).

## Safety boundaries (unchanged by this sprint)

Order confirmation is a session-bound challenge with a server-issued receipt; cart edits invalidate any outstanding review; finalization re-validates availability, price and cart version inside one transaction; repeating a satisfied confirmation returns the existing order instead of creating a duplicate. Regional (IndicConformer) transcripts carry no consent authority by themselves — an affirmative in Hindi/Kannada must be corroborated by Whisper before it can confirm an order. None of this was modified in Phase 1; the new Piper voice is speech *output*, with no path back into order logic.

## Known problems, ranked, with current status

1. **Robotic voice (P0).** eSpeak NG only, for every locale. **Addressed for English** this sprint — see [`docs/TTS_BENCHMARK.md`](TTS_BENCHMARK.md). Hindi and Kannada remain on eSpeak NG: no commercially-licensed small local neural voice exists for either language today (researched, not assumed — see the same document). This is now the top open item for P1.
2. **Hindi/Kannada ASR reliability (P0/P1).** Historical synthetic task success was 11/20 (Hindi) and 1/20 (Kannada) against 8/20 (English), with median latencies of 1.32 s / 1.45 s / 2.43 s. Not re-benchmarked in this sprint; carried forward as the next priority after the voice work landed.
3. **Automatic language routing (P0).** Whisper language ID plus acoustic/lexical/script evidence, with session hysteresis. Not touched this sprint; no regression expected since synthesis is a separate code path from recognition.
4. **Confirmation reliability after extended runtime (P0).** The brief describes a historical case where "Yes, confirm" stopped placing orders after extended runtime, resolved by a Compose restart, root cause not identified. Not reproduced or investigated in this sprint. Needs structured logging and a soak test before it can be ruled in or out; treat the restart as a workaround, not a fix, until then.
5. **Code-mixed and corrected speech, menu-aware correction (P1).** Not touched this sprint.
6. **Screenless device mode (P1/P2).** No reference device client or hardware exists yet. Not started.
7. **Staff/device authentication (P1).** Kitchen and admin remain unauthenticated local-demo routes, as documented in `ARCHITECTURE.md`. Not touched this sprint.
8. **Noisy-restaurant validation (P1).** Not attempted; requires licensed or consented background-noise fixtures that do not yet exist in this repository.

## What this sprint actually shipped

Phase 1 only: a natural neural English voice (`PiperVoice` in `backend/app/piper.py`, wired into `backend/app/synthesis.py`'s existing fallback chain), its Docker build stage, a host-side fetch script, 8 new backend tests (120 passing total, up from 112), a Chromium regression run (12 passed, 2 pre-existing fixture-gated skips, no regression), a verified `docker compose build`/`up`/`restart` cycle on native ARM64, and real before/after audio samples generated through the production code path. A **human** naturalness rating is still outstanding — everything above is a machine/functional verification, not a listening test by a person, and should not be reported as one.

## Proposed sequence from here

P0 remainder: reproduce or rule out the confirmation-reliability incident (item 4) before touching anything else safety-adjacent; re-benchmark Hindi/Kannada ASR on the current checkout so P1 prioritization is evidence-based rather than historical. P1: the Hindi/Kannada voice gap (item 1), noise resilience, staff auth. P2+: device mode, multi-table, analytics, deployment — unchanged from the brief's own ordering, which this audit found no reason to contradict.
