# Intelligence Inspector

An administrator-only page at **`/inspect`** that shows, for every conversation turn, what DineFlow actually
did. It exists to show mentors and judges the engineering between the speech models and the database. It is
separate from the customer screen and changes nothing the customer receives.

## Enabling it

- `DINEFLOW_INSPECTOR=1` turns it on. `docker-compose.demo.yml` sets it; the base compose file leaves it off.
- It is never enabled when `DINEFLOW_ENV=production`.
- Reading requires a staff session with the `inspector:read` permission, which only the **admin** role has
  (`backend/app/auth.py`). Kitchen and service staff get 403; no session gets 401. The server enforces this, not
  the page.
- `GET /api/v1/capabilities` reports `"inspector": true|false`.

## What one turn shows

Every field is copied from the turn's own result and diagnostics, or read back from SQLite after the turn
committed (`backend/app/inspector.py`). A field that was not produced is shown as "—", never filled in.

| Section | Source |
| --- | --- |
| Customer said, verified English rendering | Request text; `understood_as` for cloud-assisted languages |
| Language and routing reason | `main.respond` locale decision (`override`, `native_script`, `acoustic_decode`, `session_context`, …) |
| Interpretation | Intent, deciding stage (`grounded_parser`, `dialogue_planner`, `advice`, `llm_fallback`), meaning layer and confidence |
| Menu items, context references, preferences | Plan references and options; memory focus and mentions; stored preferences |
| Proposed operations | Plan steps with the engine's semantics: ADD/REMOVE **relative**, CHANGE_QUANTITY **absolute**, MODIFY **preparation** |
| Validation | Parser problem, **transaction rejection** (an `OrderProblem` that was rolled back), clarification, read-back instead of commit, model fallback |
| Committed to database | Difference between the cart read before the turn and the cart read **after commit** |
| Cart before / after | Lines, total, cart version, review pending, stop-window seconds |
| Confirmation | How consent arrived (on-screen button, spoken with a server receipt, device gesture), review state, whether an order row was **created this turn** (`last_order_id` changed), stop window |
| Staff request | The table-linked `staff_requests` row: id, table, status, reason |
| Processing path | `local`, `sarvam_assisted` or `local_after_cloud_unavailable`; why Sarvam was asked; Sarvam latency; the client's fallback reason (`timeout`, `rate_limited`, `budget_reached`, …); localization verified or rejected |
| Latency | Measured turn total plus the engine's own interpretation and response timings |
| Reply | Text, the language it is in (an English fallback says so), the configured voice |

Other events in the same timeline:

- **Speech recognition:** provider, language, needs-review flag, cloud fallback or second opinion, consent
  verifier outcome (first or second recording, receipt issued or refused and why), latency. No audio.
- **Reply voice:** the voice that actually produced the audio (provider, model, speaker, cache, fallback reason),
  when the browser sends the session id with `/speech/synthesize`.
- **Turn refused:** a turn the server refused (unverified consent, duplicate request). Nothing was committed.

The **Committed state now** panel reads the session's cart, last order and latest staff request from SQLite on each
refresh. It shows an order that a stop window placed after the turn ended.

## What it never shows

API keys, consent receipts, review challenges, audio, model prompts or hidden reasoning, or other sessions'
data on a session's page. `test_inspector.py` checks the challenge and receipt are absent.

## Safety properties

- **In memory and bounded:** at most 40 sessions × 60 events, gone on restart.
- **Non-blocking:** every recording call is wrapped (`inspection.safely`). If diagnostics, which the inspector
  switches on, ever fail inside a turn, the turn runs again exactly as without the inspector. The failed attempt
  was rolled back by `database.connection`. Covered by `test_inspector.py`.
- **Customer response unchanged:** the `diagnostics` key is removed unless the request asked for it.

## How it was verified

`backend/tests/test_inspector.py` (15 tests): disabled by default, admin only, compound and absolute semantics,
transaction rejection, order commit read from SQLite, staff request status, refusals, session isolation, failure
isolation, no secrets, voice attribution, spoken-receipt labelling. `frontend/tests/inspector.spec.ts` checks the
page. The off-script audit compared every successful turn's recorded diff with the carts it read over the API itself:
0 mismatches across 236 turns in four runs.
