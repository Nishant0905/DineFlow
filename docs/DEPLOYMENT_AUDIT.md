# Deployment audit

Audit date: 2026-11-30. Branch: `deploy/hackathon-live`.

## Original architecture

- React 19 + TypeScript + Vite SPA; FastAPI serves the built frontend on the same origin in Docker and provides `/api/v1`.
- Local Vite development uses a proxy to `127.0.0.1:3000`. The original frontend hard-coded same-origin relative API paths, which would fail when Vercel and Render use separate origins.
- Docker uses multi-stage frontend and whisper.cpp builds. It pins whisper.cpp v1.8.3, downloads a checksum-verified multilingual Base model, installs FFmpeg and eSpeak NG, and defaults to the `default` target derived from `runtime-indic-bundled`. This includes sherpa-onnx plus checksum-verified Hindi and Kannada IndicConformer weights. `runtime` is Whisper-only; `runtime-indic` expects external weights mounted at runtime.
- FastAPI launches `whisper-server` as a loopback-only child process, keeps models resident, converts bounded audio with FFmpeg in temporary directories, and serializes recognition with an async lock. The default supports English plus Hindi/Kannada routing when Indic files are present. The ASR implementation has one inference slot and returns bounded busy responses to overlapping work.
- SQLite schema is initialized and seeded at startup. `/data/dineflow.db` is set in the image; Compose mounts a named volume at `/data`. Transactions use `BEGIN IMMEDIATE` for writes, foreign keys, WAL and parameterized values. Order finalization checks the reviewed cart version and uniqueness constraints.
- Health routes are `/health` and `/api/v1/health`. Health verifies database access but can report HTTP success while speech is unavailable; callers must inspect the speech capability object.

## Findings

1. Docker ran Uvicorn and its health check on fixed port 3000; Render requires the injected `PORT`.
2. Vercel would serve a separate origin, but all API, transcription and synthesis calls used relative `/api/v1` paths.
3. No CORS middleware existed.
4. Kitchen and admin APIs are unauthenticated and publicly reachable on a public web service. Seed data is fictional and the schema has no customer name/email/phone fields, but menu controls, table/order details and aggregate totals must all be treated as public demo data. Do not import private restaurant or customer information.
5. Render Free has 512 MiB RAM and 0.1 CPU and has no persistent filesystem. Measured local memory was about 350 MiB for core ASR under one workload, and about 809 MiB idle after both Indic decoders loaded. Full IndicConformer therefore exceeds the Free runtime limit. Whisper Base itself only has a narrow measured margin under 512 MiB and the Render CPU is much slower; stability is unverified.
6. The free build pipeline is 2 CPUs/8 GB RAM, with 16 GB disk and 120-minute build limits plus 500 included pipeline minutes monthly for Hobby. The approximately 1.1 GB local image size and current Docker stages look plausibly buildable; actual remote peak/time remains unmeasured. Selecting `DINEFLOW_RUNTIME_BASE=runtime` should let BuildKit skip sherpa and Indic weight stages.
7. Free Render restarts/spins down and filesystem data is lost. SQLite remains for the demo, but all order/menu state is disposable. No persistent disk or migration is configured.
8. Audio uploads are bounded by request middleware and duration checks, converted with constrained FFmpeg protocols, and processed in temporary directories. The speech provider has explicit timeout/error paths. Logs do not intentionally include transcripts or audio.

## Changes made

- Docker now binds Uvicorn to `${PORT:-3000}` and health checks the injected port. Compose explicitly sets `PORT=3000` to preserve local behavior.
- Added `VITE_API_BASE_URL` support to REST, upload and synthesis calls. Empty value preserves the Vite development proxy and same-origin operation.
- Added exact-origin CORS configuration through `CORS_ORIGINS`; it is disabled when unset.
- Added Vercel SPA fallback configuration at `frontend/vercel.json` and deployment environment examples to `.env.example`.
- Added a configurable Docker final target while retaining the full IndicConformer Compose default. Render's Blueprint sets `DINEFLOW_RUNTIME_BASE=runtime` to select Whisper-only mode and `WHISPER_THREADS=1` for its constrained runtime. Hindi and Kannada continue through multilingual Whisper; IndicConformer is not loaded by Render Free.
- Added `render.yaml` with Free plan, Singapore region, `/health`, and the Whisper-only profile.
- Added `docs/DEPLOYMENT.md` with zero-cost setup, volatile SQLite warning, free-tier limits, demo-data restrictions, memory estimates and a zero-cloud-cost self-hosted alternative.

No database migration or authentication system was introduced. That would require a product/security design and is a prerequisite for safe public staff operations, not a cosmetic deployment tweak.

## Recommendation

**Database decision: A for the zero-cost demo.** Keep SQLite and use only fictional seeded demo data; on Render Free, explicitly accept that it may be erased on any restart/spin-down/redeploy. No persistence guarantee or backup is possible in this architecture. Do not migrate for this demo. Evaluate a gradual PostgreSQL migration only if durable history or multiple instances become necessary.

**Runtime decision:** Free Render can attempt the Whisper-only profile, but measured local ASR already used roughly 350 MiB of 512 MiB and leaves limited margin; 0.1 CPU is a likely latency bottleneck. Full IndicConformer does not fit. If Whisper-only Render is unstable, the lowest-cost option preserving all current language paths is the full local Docker app on team-owned always-on hardware via a temporary Cloudflare Quick Tunnel. This has no hosting charge, but is a temporary demo setup with no uptime guarantee.

Separate speech inference from the request API after demand is measured: queue a short-lived job, keep bounded worker concurrency, expose job status, and make the API responsible for session/order authorization and persistence. Do not add Redis or workers before there is an operational need.

## Tests and evidence

Executed for this change:

- Backend pytest under Python 3.11 with the locked backend dev requirements: **112 passed**.
- Frontend `npm run build`: **passed** after adding Vite client typings for `import.meta.env`.
- Frontend build with `VITE_API_BASE_URL=https://api.example.test`: **passed** and confirmed the configured API origin was embedded in the output; a final no-variable build restored the local same-origin default.
- Frontend Playwright: **9 passed, 5 skipped**. Skips cover optional regional WAV playback, real local Whisper fixture/upload, and experimental/hardware audio checks; no `DINEFLOW_TEST_AUDIO` fixture or local Whisper service was available. Chromium ran against the locally built SPA and API with speech disabled.
- `docker compose config`: **passed** after the new build argument; local Compose still resolves `DINEFLOW_RUNTIME_BASE=runtime-indic-bundled`, `PORT=3000`, loopback mapping and named data volume.
- `render.yaml`: **parsed successfully** with Ruby YAML; it defines the free plan and `DINEFLOW_RUNTIME_BASE=runtime`.
- `./scripts/smoke-test.sh --url http://127.0.0.1:3000 --allow-disabled-speech`: **passed** for pricing, customization, idempotency and kitchen status updates. This used a temporary local SQLite DB and did not exercise Docker or real ASR.
- `/health`: **passed** locally; its result explicitly reported speech unavailable because speech was disabled.
- CORS preflight through a FastAPI test client: **passed** for one exact configured Vercel origin.
- `git diff --check`: **passed**.
- Docker builds (full Compose and `DINEFLOW_RUNTIME_BASE=runtime`), Dockerfile `--check`, and Compose startup/restart: **not run** because Docker CLI could not connect to the Docker daemon socket on this machine. Therefore Dockerfile target resolution, image sizes, actual container health check, model runtime and free-tier RSS are unverified here.
- Real English/Hindi/Kannada audio evaluation and hosted Vercel/Render integration: **not run**. Existing repository reports document historical tests, not this deployment change.
- Physical microphone and audible playback: **human check required**.

## Remaining limitations

- Public staff endpoints remain unauthenticated and publicly writable/readable. Only fictional demo data is appropriate; no real customer or confidential administrative data should be entered.
- SQLite survives only as long as the current Render instance filesystem does. Render can clear it on sleep, restart, or redeploy; do not promise history or backups.
- No hosted measurements for Whisper-only memory, inference latency, image build, cold wake, or successful Vercel/Render integration.
- IndicConformer is intentionally not part of Render Free runtime due to memory. It remains in the local Compose default.
- Vercel Hobby is free only for personal/non-commercial use; the account holder must verify the hackathon deployment qualifies under current terms.
- Browser tests on Vercel/Render and physical device microphone/playback remain manual deployment checks.
- Multilingual recognition capability is preserved in the target, but the quality caveats in existing evaluation reports remain applicable; this audit does not claim restaurant-grade recognition accuracy.

## Cost reference

As checked on 2026-11-30, Render lists a Free web service at $0/month with 512 MiB RAM; the included Hobby build pipeline is 2 CPU/8 GB RAM and 500 minutes/month. Vercel Hobby is $0 for personal, non-commercial use only, subject to eligibility and usage limits. Do not add a payment method or choose a paid plan under the ₹0 constraint. See [Render free services](https://render.com/docs/free), [Render build pipeline](https://render.com/docs/build-pipeline), [Vercel Hobby](https://vercel.com/docs/plans/hobby), and [Vercel terms](https://vercel.com/legal/terms).
