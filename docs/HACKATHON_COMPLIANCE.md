# Round 2 compliance checklist

Status labels describe work in this repository. See [test results](TESTING.md) for the observed environment, language results and remaining manual checks. Ratings do not imply a production security or accessibility assessment.

| # | Round 2 requirement | Implementation | Verification method and status | Remaining limitation |
| --- | --- | --- | --- | --- |
| 1 | Public GitHub-capable source | Ignore files, keyless inputs, architecture and setup docs | Implemented. Review Git file list and run `verify-submission.sh`. | Publication requires explicit approval. |
| 2 | Root Compose file | `docker-compose.yml` | Tested and passed with `docker compose config`. | — |
| 3 | Clone and start with Compose | Dockerfile, Compose, README | Tested and passed with an absent local image tag and fresh Compose project. | The first build needs network and sufficient host resources. |
| 4 | Serve on localhost:3000 | Compose port publication, Uvicorn | Tested and passed by HTTP smoke and Playwright. | Local loopback binding by default. |
| 5 | Show actual DineFlow | Same-origin Vite build served by FastAPI | Tested and passed in Chromium at desktop and mobile viewport sizes. | Physical mobile devices unverified. |
| 6 | No API keys or manually created environment file | Docker defaults and configuration contract | Tested and passed with missing `.env` and AI keys unset. | — |
| 7 | Complete environment example | `.env.example`, `config.py` | Implemented. Compare supported host and Compose settings. | — |
| 8 | Working defaults | `config.py`, Compose and Dockerfile | Tested and passed from default config, startup and health checks. | — |
| 9 | Primary voice without paid AI | FFmpeg, whisper.cpp and public multilingual GGML weights | Tested and passed for English with container networking disabled. | Hosting and local hardware have operating costs. |
| 10 | Optional integrations do not prevent startup | `speech.py` capability states | Tested and passed with disabled and missing provider binaries. | Browser speech is optional and browser-dependent. |
| 11 | Clear missing credentials behavior | Keyless local provider and capability messages | Tested and passed for missing local speech dependencies. No API key is read. | There is no external key-based integration in this prototype. |
| 12 | Substantial original logic | Backend and frontend sources | Source line estimate in the [implementation report](IMPLEMENTATION_REPORT.md). | — |
| 13 | No padding | Implemented modules, tests and docs | Source estimate excludes lockfiles, images, generated outputs and CSS. | — |
| 14 | Linux AMD64 and ARM64 | Multi-stage, native-platform Dockerfile | Tested and passed on ARM64 and emulated AMD64. | Emulated AMD64 timing cannot predict native performance. |
| 15 | Tests, setup and troubleshooting | README, tests, smoke and verifier | See [TESTING.md](TESTING.md). | Physical microphone and local playback require a manual check. |
| 16 | Actual spoken audio | `useVoice.ts`, `speech.py` | Tested and passed for English with a synthetic spoken fixture through Chromium and real Whisper. | Human microphone verification remains pending. Regional results are in the test report. |
| 17 | Secondary text input | Customer voice stage and Type instead | Tested and passed in Chromium. | — |
| 18 | Exclude private and large generated files | Root ignore and Docker ignore patterns | Review source allowlist and Git status. | Model ships in the built image only. |
| 19 | Accurate reports | [TESTING.md](TESTING.md) and [implementation report](IMPLEMENTATION_REPORT.md) | Actual observations and failed or untested cases are recorded. | No benchmark-level accuracy data. |
| 20 | External actions only with approval | Local Git, Docker and test runs | Pending external action. Publication, deployment and video submission require the user. | Deadline 30 November 2026 at 11:59 PM IST. |

## Critical acceptance checks

| Acceptance | Evidence and status |
| --- | --- |
| AC1–AC3 | Compose, HTTP and keyless startup verification in [TESTING.md](TESTING.md). |
| AC4 | Implemented browser permission and capture. See fixture and manual microphone status in the test report. |
| AC5–AC9 | Local Whisper, recommendations, budget, order changes and preparation tests. See the per-language audio results and text command suite. |
| AC10–AC11 | Separate readback and exact affirmative consent. See the audio workflow and transactional order results. |
| AC12–AC13 | Browser polling tests passed for kitchen appearance and customer Ready status. |
| AC14 | Pytest and HTTP smoke cover retries and one-order idempotency. |
| AC15 | Unit/API tests cover disabled and missing speech components with application health intact. |
| AC16 | English, Hindi and Kannada UI and text commands tested. Audio results and limits are separate in [TESTING.md](TESTING.md). |
| AC17 | Desktop Chromium and 390px viewport tested. Physical-device compatibility unverified. |
| AC18 | Validation, provider failures and permission error paths tested. |
| AC19 | See the original source estimate in the implementation report. |
| AC20–AC21 | README reviewed against the package scripts and observed tests. |
| AC22 | Real local STT code, real database-backed analytics and a separate synthetic verification harness. |

## Multilingual sprint evidence

- The standard Compose project remains keyless and packages one Whisper model. The optional regional profile is local, disabled by default and requires explicitly fetched weights.
- Default English passed the full five-step synthetic voice flow and kitchen persistence checks. This verifies the English voice pipeline for fixtures. Physical audio capture, playback and restaurant conditions require a human rehearsal.
- Hindi and Kannada voice results are tracked separately from text. The optional IndicConformer profile improved both on synthetic tasks. It requires an explicit text or on-screen final confirmation because its output does not provide the required token confidence. Kannada remains experimental.
- Browser capture, hidden diagnostics, pause-based experimental capture, playback interlock and cancellation are covered in the Chromium suite. The stage is role-labelled and reports actual recording and processing state.

[Multilingual evaluation](MULTILINGUAL_EVALUATION.md) · [Verification details](TESTING.md)

## Current release checkpoint

See the [release report](RELEASE_REPORT.md) for the rerun against this sprint. Keyless startup, ARM64 and emulated AMD64 Compose, virtual microphone integration, the English synthetic order and SQLite persistence were verified. The three-language human voice acceptance remains open.
