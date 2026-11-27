# DineFlow baseline implementation report

The [multilingual sprint evaluation](MULTILINGUAL_EVALUATION.md) reports the current implementation and tests.

**DineFlow · Team Tempest · Round 2**

**Theme** · Livelihoods and small business

**Submission deadline** · 30 November 2026, 11:59 PM IST

## Deliverable

DineFlow serves a real voice-first ordering flow for the fictional Bengaluru Kitchen. Guests can ask for menu and budget recommendations, order multiple dishes, split a preparation instruction across quantities, review the cart and affirm the order. Staff can receive new orders automatically, manage state and edit menu availability, prices, localized names and descriptions. Customer order status refreshes automatically.

The React and TypeScript SPA is built with Vite and served by FastAPI from one Docker container. Browser audio goes through bounded FFmpeg conversion to a resident CPU-only multilingual whisper.cpp process. A deterministic conversation engine uses SQLite for menu, session, cart and order state. Order creation validates the reviewed cart version and price snapshots in a transaction. Browser speech synthesis uses installed voices and supports mute, replay and stop.

| Repository location | Content |
| --- | --- |
| `backend/app/` | FastAPI, SQLite schema and seed, order transactions, multilingual rules and speech provider |
| `backend/tests/` | Unit and API tests |
| `frontend/src/` | Customer, kitchen, management, tracking, voice and accessibility surfaces |
| `frontend/tests/` | Playwright browser tests |
| `scripts/` | Dev, smoke, synthetic voice and submission checks |
| `docs/` | Architecture, voice, API, test evidence, demo guide and compliance |
| Repository root | Dockerfile, Compose, environment example, plan and project guidance |

The backend Python and frontend TypeScript/TSX contain approximately 2,900 nonblank, non-comment application lines, including menu and language logic. The estimate excludes tests, CSS, generated outputs and lockfiles.

## Launch

From the repository root, start Docker Desktop if needed, then run:

```sh
docker compose up
```

| Interface | URL |
| --- | --- |
| Customer | [http://localhost:3000](http://localhost:3000) |
| Kitchen | [http://localhost:3000/kitchen](http://localhost:3000/kitchen) |
| Management | [http://localhost:3000/admin](http://localhost:3000/admin) |
| API docs | [http://localhost:3000/docs](http://localhost:3000/docs) |
| Tracking | Follow Track order from the customer cart after confirmation. |
| About | [http://localhost:3000/about](http://localhost:3000/about) |

## Checks run

```sh
(cd backend && ../.venv/bin/python -m pytest -q)
npm --prefix frontend run build
npm --prefix frontend audit
DINEFLOW_TEST_AUDIO=<synthetic-wave-file> npm --prefix frontend test
docker compose config --quiet
docker compose build
docker compose -p dineflow-qa up -d --no-build --wait
./scripts/smoke-test.sh --restart --project dineflow-qa
python3 scripts/voice-smoke.py --language en-IN
python3 scripts/voice-smoke.py --language hi-IN --language kn-IN
docker buildx build --platform linux/amd64 --load -t dineflow:amd64-final .
```

**Results** · 59 backend tests and six Chromium tests passed. The ARM64 Compose app built and started without a `.env` or AI keys. It served the customer frontend, health and staff APIs on port 3000. A persisted order remained available after restart. The English synthetic voice workflow passed all five steps. Hindi completed one step of five and Kannada completed zero of five. Audio requests also succeeded with container networking disabled. The AMD64 image built and passed the HTTP smoke and five-step English voice flow under emulation. Native x86 hardware remains unverified. [Full test evidence](TESTING.md)

The final local Compose instance is healthy and has an empty kitchen queue. The source and lockfiles are committed locally.

## Open checks and security limits

- Verify a human speaker and physical microphone in the browser, plus the local speaker output. Check permissions, mute and language-specific device voices. Chromium’s recorded fixture covers browser encoding and upload through real transcription.
- Verify additional browsers and physical phones or tablets. Browser-vendor speech, which requires opt-in, remains unverified against a live vendor.
- Regional voice accuracy is the largest product gap. Menu, text commands and responses are localized. Kannada and Hindi audio results above show where the base model needs improvement.
- The prototype serves unauthenticated staff actions on host loopback. Production access needs authentication, authorization, TLS, retention controls and deployment-level traffic limits.

## Submission

Use the [compliance checklist](HACKATHON_COMPLIANCE.md) and [demo guide](DEMO_GUIDE.md). Rehearse the English live-microphone flow, verify the hardware on which you will record, and present the observed regional-language results. Publish the source and submit your video and pitch material when you are ready to authorize those external actions.
