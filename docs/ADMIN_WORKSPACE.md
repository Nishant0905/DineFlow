# Unified administrator workspace

Branch `feature/unified-admin` (from `feature/analytics-group-ordering` 7036553, the 3200 release). Frontend plus one
server route; no change to ordering, conversation, dietary or confirmation code.

## What it is

The header's **Manage** button opens `/admin`, one workspace with a section list (sidebar on wide screens, a grid of
links on phones). Sections switch inside the same tab and have their own URL, `/admin/<section>`, so they can be
bookmarked and reloaded. "Back to customer ordering" returns to `/`.

| Section | URL | Reuses | Server permission |
|---|---|---|---|
| Restaurant overview | `/admin/overview` | the former top of `/admin`, `GET /admin/summary` | `summary` (admin) |
| Restaurant analytics | `/admin/analytics` | `AnalyticsSection`, `GET /admin/analytics` (live data; preview is labelled) | `analytics:read` (admin) |
| Menu management | `/admin/menu` | the former menu panel, `/admin/menu*` | `menu:read`; editing `menu:edit` (admin) |
| Intelligence Inspector | `/admin/inspector` | `InspectorBoard` (as on `/inspect`), `/inspector/sessions*` | `inspector:read` (admin) |
| Kitchen and orders | `/admin/kitchen` | `KitchenBoard` (as on `/kitchen`), `/orders*`, allergy checks | `orders:read`; changes `orders:status` |
| Tables and sessions | — | **not available**: no table or session management API exists; listed as "Not in this release" | — |
| Staff assistance | `/admin/requests` | the kitchen board's request list, `/staff-requests*` | `staff_requests` |
| Device management | `/admin/devices` | the existing device API (`/devices*`, docs/DEVICE_MODE.md): register (token shown once), assign table, new party, revoke | `devices:manage` (admin) |
| API usage and budget | `/admin/usage` | the analytics AI-cost data: this month's Sarvam meter by service, allowance, remaining | `analytics:read` (admin) |
| Settings | `/admin/settings` | `LanguageAdmin` (languages and voices) | `menu:read`; changes `menu:edit` |

`/admin` with no section opens the first section the role may use (Overview for administrators, Menu for kitchen).

## Sign-in and roles

- One sign-in: the existing staff session cookie serves every section, and `/kitchen` and `/inspect` too.
- The workspace admits `admin` and `kitchen` (as `/admin` did); `service` sees "Not available for your role", as before.
- Kitchen accounts see only Menu (availability only), Kitchen and orders, Staff assistance and Settings (read-only). A
  kitchen account opening an administrator URL directly gets "Not available for your role", and the server answers 403
  for the data. The workspace adds no permission; every API keeps its own check (`backend/tests/test_admin_workspace.py`).
- Demo accounts and passwords are unchanged (docs/SECURITY.md).

## Compatibility

`/kitchen`, `/inspect`, `/device`, `/about`, `/order/<id>` and `/admin` are unchanged URLs. The server serves the page
for `/admin/<section>` (one new route in `main.py`); unknown sections show "Section not found".

## Verification

- `backend/tests/test_admin_workspace.py`: every page path served, API not shadowed, role matrix for every section's
  API (admin/kitchen/service), anonymous 401, one cookie sign-in reaching every administrator API.
- `frontend/tests/workspace.spec.ts`: one sign-in through all sections from the sidebar, unavailable section reported,
  usage panel, `/kitchen` and `/inspect` without a second sign-in, back to ordering, inspector showing a real customer
  session, kitchen restrictions (UI and 403s), signed-out visitors, phone width without overflow.
- Existing specs now open `/admin/menu` or `/admin/analytics` directly instead of the old single page.

## Limitations

- Table and session management does not exist (no API); not built.
- Staff user management has an API (`/staff/users`) but no screen; not added.
- API usage covers this deployment's own meter only; spending by other deployments or scripts on the same Sarvam
  account is not visible (check the provider dashboard).

## Deployment (2026-12-13, owner-approved consolidation)

- **3050 runs 0e43d8f** (`feature/unified-admin`, local, not pushed; git tags `candidate/unified-0e43d8f`,
  `stable/3050-running-0e43d8f`), image **efdbf2614b43** (`dineflow-enhanced-dineflow:latest` / `:candidate-unified`;
  backend and frontend byte-identical to the commit). Database: the existing 3050 volume (authoritative); the
  additive `analytics_events` table was created on start; orders, menu (18 items), staff accounts and usage kept.
- Configuration unchanged except `SARVAM_MONTHLY_BUDGET_RUPEES` 985 → **965**.
- Pre-deploy backup: `~/dineflow-backups/3050-unified-predeploy-20261213-135724/` (online backup, integrity ok,
  SHA256SUMS, environment before/after with the key redacted).
- 3200 (`dineflow-growth`, 16e0834, e5162e17238d, cap ₹61) untouched and running as the fallback.
- Candidate test stack `-p dineflow-unified` (:3210, keyless, own volume `dineflow-unified_dineflow_data`) stopped.

### Verification results

| Check | Result |
|---|---|
| Backend pytest, release config (MEANING_MODEL_DIR="") | 1474 passed, 50 skipped, 0 failed |
| Backend pytest, production config (/meaning-model) | 1471 passed, 50 skipped, 3 failed: `test_intelligence.py` read-back/hosted-recommendation/model-total tests, failing identically on 7036553 (3200) and 11e0a53 (previous 3050), so pre-existing and not caused by this change |
| Frontend build | passed |
| Playwright on the candidate (button mode) | 51 passed, 3 skipped (spoken-mode consent, voice fixtures) |
| Playwright on the candidate (spoken mode, first run) | consent spec passed; the 3 failures were stale test URLs and a button-mode test, fixed/rerun: passed |
| Compose smoke on the candidate | passed (pricing, customization, idempotency, kitchen updates) |
| Database integrity (candidate after tests; 3050 after deploy; backup) | ok, no foreign-key violations |
| 3050 after deploy | healthy; 15 page routes 200; role matrix admin/kitchen/service/anonymous as expected; 11 languages offered; Bulbul v3 shubh for all; workspace browser spec (read-only parts) 4/4 |

### Rollback

```bash
cd DineFlow   # your clone
docker tag dineflow-enhanced-dineflow:rollback-3050-pre-unified dineflow-enhanced-dineflow:latest   # cec6f27d0a67, 11e0a53
DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=965 \
  docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --no-build --force-recreate dineflow
```

No database step is needed: 11e0a53 ignores the additive `analytics_events` table (verified for the 3200 release).
Restore the backup file only if the database itself is damaged (stop 3050, copy `dineflow.db` into the volume, start).
Immediate fallback without touching 3050: http://127.0.0.1:3200.
