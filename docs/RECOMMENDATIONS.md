# Context-aware recommendations

Code: `backend/app/recommend.py` (ranking), `backend/app/clock.py` (restaurant time), the `contextual()` path in
`backend/app/conversation.py`. Tests: `backend/tests/test_recommendations.py`.

## Restaurant time

- The restaurant's own timezone is used, never the container's UTC. It is stored in `restaurant_settings` and
  defaults to `RESTAURANT_TIMEZONE` or `Asia/Kolkata`.
- Meal periods are restaurant-local, start inclusive and end exclusive, and editable by administrators:

  | Period | Default |
  |---|---|
  | breakfast | 06:00–11:00 |
  | lunch | 11:00–15:00 |
  | snacks | 15:00–18:00 |
  | dinner | 18:00–23:00 |

- Outside every period (for example 23:30), or when the time is unknown, DineFlow makes **no time claim**: no
  "this morning", no period boost.
- `create_app(clock=…)` injects the clock, and every test pins one. `DINEFLOW_CLOCK_OVERRIDE=10:00` gives a
  rehearsal clock; it is ignored when `DINEFLOW_ENV=production`.

```
GET  /api/v1/admin/restaurant      (menu:read)  -> {"timezone", "meal_periods", "now": {local_time, meal_period}}
PUT  /api/v1/admin/restaurant      (menu:edit, administrators)  {"timezone": "Asia/Kolkata", "meal_periods": [...]}
PATCH /api/v1/admin/menu/{id}      also accepts "tags", "meal_periods", "serving_hours"
```

## Dish metadata

| Field | Kind | Example |
|---|---|---|
| `meal_periods` | ranking preference | `breakfast|snacks` (empty = neutral, never a restriction) |
| `serving_hours` | **hard constraint** | `18:00-23:00` (empty = whenever available). Enforced for voice and for the cart button endpoint. |
| `tags` | ranking / filters | `light`, `filling`, `spicy`, `pairs:filter-coffee` |
| `available`, `vegetarian`, price | hard constraints | |

The migration is additive and never deletes records. It adds the columns and fills `meal_periods` only when the
column is new. A one-time step appends `filling` to five dishes without disturbing staff-edited tags. The
`test_migration_adds_metadata_without_touching_staff_edits` test covers this.

## Ranking

1. **Hard filters:** availability (including the serving schedule now), vegetarian or non-vegetarian, budget
   ceiling, "nothing spicy", exclusions ("no paneer"), and course.
2. **Score:** each term has a fixed weight in `WEIGHTS`:
   - Positive: meal-period match, light or filling preference, a house speciality, pairing with the cart.
   - Negative: already in the cart, recently recommended, a period mismatch, a drink or dessert as the lead.
3. **Reply:** one dish, or a dish with its natural companion, or two options for a light or vegetarian request,
   followed by "Would you like that?". No description is read out unless the customer asks for one.

`diagnostics.recommendation.ranking` lists each candidate with its score and reasons ("meal_period_match",
"speciality", "pairs_with_cart"…). Scores never appear in the spoken reply.

"One of our specialities" comes from the configured `special` tag. "Most popular" is said only from real completed
orders; with no order history DineFlow says so and names a speciality instead.

## Preferences (session memory)

Light or filling, vegetarian, budget, exclusions, "nothing spicy" and party size are extracted from each turn and
merged, so "something light" followed by "under 150" narrows the same list. They live in the session context and
expire with it (memory TTL 15 min). They are never shared across tables, as the `test_offers_and_preferences_never_cross_sessions` test verifies.

## Verified replies (backend test harness, pinned clock, semantic mode)

| Restaurant time | "What do you recommend?" |
|---|---|
| 08:00 | I'd go with the Masala Dosa and Filter Coffee this morning. Would you like that? |
| 10:00 | I'd go with the Masala Dosa and Filter Coffee this morning. Would you like that? |
| 12:30 | I'd recommend the Paneer Tikka for lunch. Would you like that? |
| 16:00 | I'd go with the Masala Dosa and Filter Coffee this afternoon. Would you like that? |
| 20:00 | I'd recommend the Masala Dosa this evening. Would you like that? |
| 23:00 (outside periods) | I'd go with the Masala Dosa and Filter Coffee. Would you like that? |

"Show me the menu" at 10:00: *"Here's what we have this morning: Idli, Medu Vada, Masala Dosa, Plain Dosa, Rava
Dosa and Kesari Bath, with Filter Coffee and Masala Chai to drink. We also have starters and main course. What
would you like?"*

At 12:06 IST the real container (with no clock override) answered with the lunch overview and recommended Paneer
Tikka for lunch.

Time of day never refuses an explicit order: "One paneer tikka" at 10:00 is added. Only a configured
`serving_hours` window refuses one: "The Paneer Tikka isn't being served right now."
