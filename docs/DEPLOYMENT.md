# Zero-cost hackathon deployment

## Summary and hard limits

This configuration uses a Vercel static frontend and a Render Free Docker web service. It spends ₹0 provided Vercel Hobby eligibility applies and Render is left on its Free plan with no paid add-ons. No payment method or paid disk is needed for these settings.

Nothing has been deployed. These changes are uncommitted in the local `deploy/hackathon-live` working tree and are not available from GitHub yet. Deploy only after the branch is published with explicit authorization; select `deploy/hackathon-live` in both dashboards and never select `main`.

The Render Free runtime has **512 MiB RAM and 0.1 CPU**. The full IndicConformer profile measured about **809 MiB idle after both regional decoders loaded** in the existing local evaluation, so it does not fit that runtime. This is a measured incompatibility, not a model-quality decision. Render Free uses the existing `runtime` Docker stage, which excludes sherpa-onnx and the Indic weight files. Whisper.cpp Base is multilingual and continues to recognize English, Hindi and Kannada; Hindi/Kannada will use Whisper instead of IndicConformer and can have different accuracy and latency. Local Docker Compose still builds the full IndicConformer default.

The Whisper-only service used about **350 MiB in one local ARM64 ASR load measurement**. That leaves only about 162 MiB under Render Free's limit; this is a narrow margin and not a hosted measurement. With 0.1 CPU, ASR can be much slower than the local measurements. OOM kills, slow inference, or timeouts remain possible. A free Render service sleeps after 15 minutes idle, wakes in roughly one minute, and loses its writable filesystem on spin-down, restart, or redeploy. SQLite data is disposable and can disappear at any time.

Render's free Hobby build pipeline is documented as 2 CPUs, 8 GB RAM, 16 GB disk limit, 120 minutes per build, and 500 included pipeline minutes per month. The existing image is about 1.1 GB uncompressed in local reports. BuildKit should skip the Indic model download and sherpa stages when `DINEFLOW_RUNTIME_BASE=runtime` selects the Whisper-only target. The remaining frontend build, Whisper compile and Base download appear to fit those build limits, but an actual Render build was not run here. First build duration and peak build memory therefore remain unverified. [Render build limits](https://render.com/docs/build-pipeline) · [Render Docker builds](https://render.com/docs/docker).

### If the free runtime is unstable

Do not remove more languages or silently shrink models. The zero-hosting-cost option that retains the entire current multilingual stack is to run the existing full Docker Compose app on an always-on team-owned computer and publish it temporarily through a Cloudflare Quick Tunnel. This has no cloud compute charge, but depends on that computer, its internet connection, and local power; the URL changes and Quick Tunnels are for testing/development without uptime guarantees. Anyone with the URL can access it unless email restrictions are enabled. Restrict judges by email when appropriate, e.g. `cloudflared tunnel --url http://localhost:3000 --allowed-mail judge@example.org`. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/).

## Demo data and security

Use a fresh Render service and its seeded fictional restaurant/menu only. Do not import or enter real customer information, credentials, actual sales figures, or private restaurant data. The current schema does not collect customer names, email addresses, or phone numbers; order records contain table number, selected food, language, totals, and timestamps. All of those records are publicly readable through demo order/admin APIs, and kitchen/admin endpoints have no authentication. Public users can also change demo menu availability/prices and kitchen statuses. Treat every record as public and disposable. CORS is browser policy, not access control.

The free service has no persistent disk. Keep the DB path at its default `/data/dineflow.db` (inside the service's ephemeral filesystem) and don't add a real database file to the image. Seed data recreates on a fresh service start. A restart can erase orders and menu changes; deploys/spin-downs can erase them too. Do not promise order history or backups.

## Vercel frontend

Vercel Hobby costs $0 but is restricted to personal, non-commercial use. Confirm your account/team and hackathon demo use meet Vercel's current terms; if not, don't use Hobby. [Vercel Hobby terms and limits](https://vercel.com/docs/plans/hobby) · [Vercel terms](https://vercel.com/legal/terms).

After the deployment branch is available to the connected Git account:

1. Import `Reese-Pallath/DineFlow` into Vercel; select branch `deploy/hackathon-live`.
2. Set **Root Directory** to `frontend`.
3. Build command: `npm run build`; output directory: `dist`. `frontend/vercel.json` provides fallback for `/kitchen`, `/admin`, `/about`, and `/order/:id` SPA paths.
4. Set `VITE_API_BASE_URL` to the Render service origin, e.g. `https://dineflow-demo-api.onrender.com`, with no trailing slash. This value is public and is embedded at build time.
5. Redeploy after changing that value. Confirm HTTPS microphone access and browser permission.

The Vercel frontend is statically built and the API remains on Render. No Vercel function or paid feature is needed. Hobby eligibility and the free plan's current usage caps must be checked in the account before deployment.

## Render Free backend

The repository now includes [`render.yaml`](../render.yaml) configured for the free plan, Singapore region, Dockerfile root context, `/health`, and the Whisper-only runtime profile.

After the branch is available in GitHub:

1. In Render, create a Blueprint from this repository and select `deploy/hackathon-live`.
2. Review the Blueprint and confirm the service plan is **Free**. Do not select an upgrade, add a disk, or add a database.
3. Supply `CORS_ORIGINS` when prompted, with the exact Vercel production origin (e.g. `https://dineflow-demo.vercel.app`), no trailing slash. Add a custom origin only if needed.
4. Before confirming, verify the service environment contains `DINEFLOW_RUNTIME_BASE=runtime`, `STT_PROVIDER=local`, `WHISPER_THREADS=1`, and `STT_TIMEOUT=180`. Render passes service environment variables as Docker build arguments as well as runtime variables.
5. After deploy, inspect build logs for the selected target and runtime logs/capabilities for speech readiness. Confirm `speech.available: true`. For this free profile `speech.indic_locales` is expected to be empty; that means the Whisper fallback is active, not that Hindi/Kannada support was removed.
6. If the service runs out of memory or ASR requests time out, stop using Render Free for this profile and use the team-owned host + tunnel option above. Do not switch to a paid plan under the ₹0 constraint.

The Compose default continues to choose `runtime-indic-bundled`, so local Compose retains both IndicConformer models. The optional `docker-compose.indic.yml` still selects `runtime-indic` for developer-supplied weights.

## Environment variables

| Variable | Set by | Value / purpose |
|---|---|---|
| `PORT` | Render | Injected automatically; Docker listens on it. |
| `DINEFLOW_RUNTIME_BASE` | `render.yaml` | `runtime` selects Whisper-only free runtime. Keep `runtime-indic-bundled` for full local Compose. |
| `CORS_ORIGINS` | Render Blueprint prompt | Exact Vercel origin(s), comma-separated. |
| `VITE_API_BASE_URL` | Vercel project | Render HTTPS origin, public build-time setting. |
| `STT_PROVIDER` | `render.yaml` | `local`; keeps local Whisper.cpp recognition enabled. |
| `WHISPER_THREADS` | `render.yaml` | `1`, to reduce runtime resource pressure. |
| `DATABASE_PATH` | Docker default | `/data/dineflow.db`; ephemeral under Render Free. |
| `MAX_AUDIO_SECONDS` | Docker default | 30 seconds. |
| `MAX_AUDIO_MB` | Docker default | 10 MiB. |
| `STT_TIMEOUT` | Render Blueprint: 180; Docker default: 60 | Higher cap allows for Render Free's constrained CPU; actual completion time is unverified. |

No external AI credentials are required. Never put a secret in `VITE_*` variables.

## Health, API and CORS

The image listens on Render's injected port and Docker health checks `/health` on that same port. The endpoint checks database availability but can return healthy while speech is still starting or unavailable; check `speech.available` and locale capabilities as well. CORS is restricted to `CORS_ORIGINS`. The frontend sends API, audio upload, and synthesis requests directly to the Render origin.

## Free-tier limitations

- Render Free: 512 MiB RAM, 0.1 CPU; no persistent disk; one instance; may restart; spins down after 15 minutes idle and takes about one minute to wake; 750 instance hours per workspace per month; 500 free Starter pipeline minutes per month. If the included pipeline minutes run out and there is no payment method, new builds stop for that month. [Render Free details](https://render.com/docs/free).
- Render ephemeral filesystem means SQLite data can disappear on restart, deploy, or spin-down.
- The free Render service cannot scale horizontally and no private service, background worker or persistent disk is used.
- Hindi and Kannada continue through multilingual Whisper Base; IndicConformer is excluded from the free runtime due to measured memory use.
- The full local image includes more than the runtime tier can safely load. The free build pipeline is larger than the 16 GB build disk cap on paper (8 GB RAM vs local `cmake --parallel 4`), but exact remote build peak, duration, and caching are not verified.
- Vercel Hobby is $0 only when use qualifies as personal/non-commercial and remains within its included limits. Eligibility is account/terms dependent.
- Neither platform provides a production uptime commitment for this setup.

## Troubleshooting and validation

- Render says healthy but voice controls are unavailable: inspect `/api/v1/capabilities`; wait for Whisper startup, then reload.
- Memory restart/OOM: the 512 MiB limit is tight even for Whisper-only. Use the full multilingual app on team hardware through a temporary tunnel if available.
- Slow ASR: Render Free has 0.1 CPU and cold-start delay. Test short speech clips; do not assume local timings apply.
- CORS error: set the precise Vercel **production** origin in `CORS_ORIGINS`, redeploy Render, and rebuild Vercel with the correct `VITE_API_BASE_URL`.
- Missing orders/menu edits: this is expected after free service restart, spin-down, or redeploy. The database is ephemeral.

Local checks:

```sh
docker compose config
docker compose up --build -d --wait
curl --fail http://localhost:3000/health
./scripts/smoke-test.sh --url http://localhost:3000
```

To check the free-runtime target locally (requires Docker):

```sh
docker build --build-arg DINEFLOW_RUNTIME_BASE=runtime -t dineflow-render-free .
docker run --rm -e PORT=10000 -e STT_PROVIDER=local -e WHISPER_THREADS=1 \
  -e DATABASE_PATH=/tmp/dineflow.db -p 10000:10000 dineflow-render-free
curl --fail http://localhost:10000/health
```

This local target test does not reproduce Render's CPU/memory limits. Validate `speech.available`, English transcription, Hindi transcription, Kannada transcription, order creation, kitchen workflow, and Vercel-to-Render CORS after manual deployment. Expect SQLite state loss. Physical microphone and audible playback need human testing.
