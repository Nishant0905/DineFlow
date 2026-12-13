# Restaurant business analytics

Branch `feature/analytics-group-ordering` (from `stable/3050-running-11e0a53` + docs a4a2705). Not deployed.

## What it is

An **Analytics** section on the existing administrator page (`/admin`, `Analytics.tsx`), fed by
`GET /api/v1/admin/analytics?range=today|7d|30d|custom&from=YYYY-MM-DD&to=YYYY-MM-DD[&preview=true]`
(`backend/app/analytics.py`). Every number is computed by SQL and Python from the restaurant's own records; no model
call, no external analytics provider.

| Area | Source | Rules |
|---|---|---|
| Sales | `orders.total_paise`, `order_items.line_total_paise` | Historical order prices, never today's menu; cancelled orders excluded from every value; "confirmed order value" is **not** collected revenue (no payments are recorded); AOV in integer paise, half up |
| Rankings, categories | `order_items` (+ the dish's current category) | Most ordered by servings; highest value by recorded line totals |
| Trends | `orders.created_at` | Restaurant timezone (`restaurant_settings.timezone`) for days and hours; empty days are zeros |
| Operations | `orders`, `order_status_history`, `staff_requests`, `allergy_checks`, carts | Preparation time only from recorded PREPARING→READY timestamps ("Not enough data" otherwise); no invented waiting times |
| Voice and language | `analytics_events` (new) | One counters-only row per turn **from this release on**; earlier periods say "not recorded"; orders by session language uses `customer_sessions.language` (recorded on every session) |
| AI cost | `provider_usage` | DineFlow's meter (units × Sarvam list price), per calendar month (UTC): an estimate, not an invoice; split speech recognition / language model / speech synthesis; allowance and remaining from `SARVAM_MONTHLY_BUDGET_RUPEES`; **no per-session cost** (the meter cannot attribute spend to sessions) |
| Insights | the figures above | Fixed templates with sample sizes; "insufficient data" when there is none; nothing comparative is claimed |

### Telemetry recorded going forward

`analytics_events(restaurant_id, session_id, occurred_at, channel, voice, language, route, intent, clarification,
dietary, nutrition, preparation, grp)`: labels and 0/1 flags only. No transcript, audio, names, allergy subjects or
other customer detail. One short write transaction after each turn (`main.record_event`), failures logged and
swallowed, no extra cloud call.

### Privacy and access

- `analytics:read` permission: administrators only (kitchen/service 403, anonymous 401), enforced on the server.
- Every query is filtered by `restaurant_id`. The AI meter is per deployment (one restaurant per deployment).
- Dietary and allergy figures are counts only.

### Preview mode

"Preview sample" builds a **separate in-memory SQLite database** from the restaurant's current menu with deterministic
synthetic orders, events and usage, runs the same computation and labels everything "PREVIEW — sample data … never
saved". Nothing is written to the restaurant's database (tested). Existing records do not mark demo/test orders, so
the live view counts every recorded order; use preview for demonstrations.

## Verification

`backend/tests/test_analytics.py` (19 tests): historical prices after a menu price change, cancelled exclusion, AOV
rounding, IST day/hour boundaries (23:50 vs 00:10), custom-range validation, empty database, rankings and categories,
preparation durations, language/route aggregation, missing telemetry, AI costs with allowance, restaurant isolation,
role enforcement, no customer detail in the response, events recorded without text, preview never written.
Browser: `frontend/tests/growth.spec.ts` (all ranges, preview banner, phone width without overflow, kitchen refused).
