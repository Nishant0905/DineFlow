# Conversation intelligence: memory, multi-step requests, corrections, and the LLM question

Round 3, priority 1–3. Code: `backend/app/memory.py`, `backend/app/dialogue.py`, `backend/app/advice.py`,
`backend/app/fallback.py`; tests: `backend/tests/test_dialogue.py`; evaluation: `scripts/dialogue-eval.py`
with `scripts/eval/dialogue-heldout.json` and `scripts/eval/dialogue-heldout-v2.json`.

## Architecture

| Stage | What | Runs when | Cost |
| --- | --- | --- | --- |
| 1 | Existing grounded parser + sparse intent model (`understanding.propose`) | Every turn | ~1 ms |
| 2a | Grounded advice (`advice.advise`): pairings, "similar to", light, not spicy, "is it spicy?", describe | A pairing / similarity / diet-preference / describe cue | <1 ms |
| 2b | Dialogue planner (`dialogue.handle`): references, multi-step, corrections, replacements | Only when it adds something Stage 1 cannot do safely (below) | <1 ms |
| 3 | Optional constrained proposer (`fallback.py`) | **Disabled.** Only if a provider is configured and Stages 1–2 returned UNKNOWN | ~1–1.5 s (measured, not shipped) |
| 4 | Validation + atomic execution (`fallback.validate`, `dialogue.commit`, `ordering`) | Every cart edit from 2b or 3 | — |

The planner deliberately does **not** take simple single requests from Stage 1. It takes a turn when the
utterance has several clauses, a revision cue, a replacement, "keep the rest", a reference to memory
("those", "it", "the last one", "one of them"), "another/one more", a generic name the conversation already
disambiguates ("one more dosa" when masala dosa was ordered), a preparation-specific removal, or a dish that
is in the cart in two preparations. It also takes a fully grounded single cart edit that Stage 1 did not read
as a cart edit at all, or could not ground ("let me have a coffee too", "bump the coffee up to four"). Any
question cue (price, availability, budget, recommendation, diet, ...) outside dish names makes it decline.

### Plan-then-commit

1. **Segment** at sentence punctuation, revision cues ("actually", "no wait", "I mean", नहीं नहीं, ಇಲ್ಲ ಇಲ್ಲ),
   and conjunctions that introduce a new operation (English verb-first and Hindi/Kannada verb-final). A
   conjunction followed only by a verb tail ("एक इडली और दे दो") is "more", not a split.
2. **Interpret** each clause into an operation (add / remove / set / modify / replace / keep), grounded dish
   mentions with quantities, a reference (one / group / last / ordinal), and a preparation.
3. **Plan.** Corrections rewrite the plan before anything executes: "two coffees — actually three" sets the
   planned quantity to 3; "actually, remove the paneer tikka" cancels the *planned* addition (not the tikka
   already in the cart); "spicy — actually less spicy" replaces the planned preparation; "no, a rava dosa"
   replaces the planned dish. A correction with nothing planned in the same utterance revises the previous
   turn's committed addition (from the memory event log): "add two coffees" → "actually make that three"
   gives three, and with one coffee already ordered gives four (1 + 3), never 1 + 2 + 3.
4. **Validate and execute atomically** in one SAVEPOINT. Any problem (unavailable, unsupported preparation,
   missing line, out-of-range quantity, unmatched dish) rolls back the whole plan; the reply names the
   problem and says "I haven't changed anything." Unavailable dishes get the menu-grounded alternative
   introduced in b3e1c09. Anything the planner cannot match ("also add a pizza", "1 idli & 1 pizza") is
   refused as a whole — it is never guessed to mean the last dish.
5. **Describe what was committed**, read back from the cart diff, not from the request: "Done — removed 1 ×
   Filter Coffee (with no sugar) and added 2 × Idli. Your total is now ₹170."

Ambiguity is resolved the way a waiter would: by what the conversation is about (dishes named earlier in the
same utterance, then the cart, then the focus, then recent mentions), then by capability ("make one of them
less spicy" after a dosa and a coffee can only mean the dosa). If it is still ambiguous, the whole plan waits
for one spoken answer ("Before I make those changes, which dish did you mean? …") and then runs as a unit. A
dish present in two preparations is asked about by voice ("You have Filter Coffee (plain) and Filter Coffee
(with no sugar). Which one did you mean?") instead of "use the cart controls". A pending plan is discarded,
never executed later, if the customer moves on.

## Structured memory (`memory.py`)

Stored inside the session's own `context` JSON (so isolated per table session by construction):
turn counter and timestamp, conversational language, previously mentioned dishes, current focus, last
recommendation (list + lead), a bounded event log of committed per-line changes (item, preparation, delta,
resulting quantity, turn), and the last order review (cart version + total). Pending clarification and
customer preferences (diet, budget, avoid-spicy, category) stay where Stage 1 already kept them.

Cart, confirmation state and order status are **derived** from SQLite by `memory.snapshot()` (exposed in
`diagnostics.memory`), never copied — memory cannot drift from the real order. Events are recorded from the
committed cart *diff*, so memory reflects what actually happened whichever path (planner, Stage 1, Stage 3)
made the change.

Referential memory and preferences expire after `CONTEXT_TTL_SECONDS` (default 900) of silence, so a shared
table device never resolves "those" to a previous party's dish. The cart itself is not touched by expiry.

## Recommendations (`advice.py`)

Grounded in live availability, price, category, diet, ingredients, the configured specialty list and new
restaurant-configured **tags** (`seed.TAGS`, stored in `menu_items.tags`, added by an additive, idempotent
migration that never overwrites staff edits): `light`, `spicy` (standard preparation), `pairs:<id>`. These are
the demo restaurant's configuration — like specialties — not facts DineFlow infers; a dish without a tag never
matches, and "is the idli spicy?" is answered only as "isn't marked as spicy on our menu". No sales ranking,
ingredient, calorie count or preparation time is invented; "bestseller" still requires completed-order data.

"What do you recommend?" now leads with one dish ("I'd recommend our Paneer Tikka (₹180) — … Our other house
specialties are Masala Dosa and Filter Coffee."), so "two of those" is unambiguous; dishes already in the cart
move to the back. "Similar to X" requires the same defining ingredient or the same course (a dessert that
shares cashews is not offered as a curry substitute). "I don't want anything spicy" is remembered as a
preference and filters later suggestions.

## Evaluation

All text-only, in-process, synthetic. **Not** microphone, ASR or restaurant accuracy.

| Suite | Before (b3e1c09) | After |
| --- | --- | --- |
| Backend pytest | 152 passed | 229 passed (77 new in `test_dialogue.py`) |
| Chromium (Playwright, Docker default image, fixture-gated tests enabled) | 14/14 | 14/14 |
| Semantic held-out (`semantic-eval.py`) task_ok en / hi / kn | 45/46, 47/48, 42/46 | 45/46, 47/48, 42/46 (identical) |
| Release independent / final (`release-eval.py`) | 26/26, 17/17 | 26/26, 17/17 |
| **Dialogue held-out v1, first measurement** (52 multi-turn scenarios) | 16/52 | 33/52 |
| Dialogue held-out v1 after tuning on it (no longer held-out) | — | 35/52 |
| **Dialogue held-out v2, first measurement** (34 scenarios, written after v1 tuning) | 18/34 | 25/34 |
| Dialogue held-out v2 after structural fixes found on it | — | 30/34 |

v1 by category, baseline → current: context 3→7/10, multi 4→8/10, correction 4→6/8, unfamiliar 2→2/8,
Hindi 1→6/6, Kannada 2→4/5, code-mixed 0→2/5. Remaining failures are mostly unfamiliar verbs
("put two of those down", "scrap the coffee", "grab me", "I think I'll try …") — vocabulary, not structure.
The v2 fixes after its first measurement were structural only (cue words inside dish names, verb-tail
conjunctions, "both", reverting to the standard preparation, remembering dishes named in questions).

Latency: Stage 1 + planner median 3.1–3.3 ms per HTTP step in-process (was ~2.3 ms); backend
`through_response` median 1.5–1.9 ms on the release suites (was 0.8–0.9 ms). No model, no new dependency, no
measurable memory change.

## Stage 3: does a small local LLM help? (measured; not adopted)

Harness: `scripts/research/llm-fallback-bench.py` (separate virtualenv; DineFlow never imports llama.cpp).
Qwen2.5-Instruct Q4_K_M GGUF (Apache-2.0) via llama-cpp-python 0.3.x, JSON-schema grammar with menu ids as an
enum (the model physically cannot name a dish that is not on the menu), temperature 0, Stage-4 validation
and atomic commit unchanged. Called only when Stages 1–2 returned UNKNOWN. Negative set: the 21 utterances in
`semantic-heldout.json` that must not change anything (negations, musing, other people's preferences,
off-topic, "maybe later"), each sent after one masala chai was already in the cart.

| M3 Pro, 4 threads | Deterministic only | + Qwen2.5-0.5B (CPU) | + Qwen2.5-1.5B (CPU) | + Qwen2.5-1.5B (Metal) |
| --- | --- | --- | --- | --- |
| Held-out v1 (52) | 35 | 35 | 38 | 35 |
| Held-out v2 (34) | 29 | 29 | 31 | 31 |
| **Wrong cart changes on 21 negatives** | **0** | 0 | **5 (24%)** | **4 (19%)** |
| Stage-3 call median / p95 | — | 1.10 / 3.63 s | 1.46 / 2.45 s | 1.04 / 1.69 s |
| Process RSS loaded / peak | ~72 MB | 751 / 924 MB | 1805 / 2192 MB | 1307 / 1470 MB |

The CPU columns ran on the code whose deterministic score is in the first column (35/52, 29/34). The Metal
run happened one commit-step later, after the unmatched-dish safety fix and before the partial-name fix, when
the deterministic score was 33/52 and 30/34 — so Metal's gain is +2 and +1 against its own baseline.

The 1.5B model's wrong actions are exactly the failures the deterministic stack is built to avoid: "My friend
said the rava dosa is excellent." **added a rava dosa**; a Kannada "find me a train ticket" **added a paneer
tikka**; "Don't add any coffee.", "मुझे कॉफी नहीं चाहिए।" and "ಹೌದು, ಆಮೇಲೆ ಹೇಳುತ್ತೇನೆ." **removed the chai**
already ordered. The 0.5B model was safe on this set but helped nothing.

**Decision:** keep the deterministic architecture. +2–3 scenarios do not justify a 19–24 % wrong-action rate
on must-not-act utterances, ~1–1.5 s added to exactly the turns that are already the slowest, and +1.2–2.1 GB of
RAM on an affordable device. The Stage-3 interface stays in the code, disabled by default and covered by tests
(it can only propose; Stage 4 rejects unknown ops/items, out-of-range or non-integer quantities, unsupported
preparations, edits of lines not in the cart, extra fields such as prices, more than six actions, and provider
exceptions; it cannot confirm, cancel or place an order). If revisited, the next experiment is "propose, then
ask" — the model's proposal read back as a question ("Shall I add one Rava Dosa?") so a wrong guess costs a
"no" rather than a wrong cart — measured on the same negative set before any adoption.

## Round 3 contextual update (semantic layer and recommendations)

The understanding stack now has a semantic meaning layer between grounding and the planner, and recommendations
are time- and preference-aware:

- [`SEMANTIC_UNDERSTANDING.md`](SEMANTIC_UNDERSTANDING.md): the multilingual-e5-small encoder, its authority rules
  and the 121-case held-out result (100/121, against 35/121 for the sparse model).
- [`RECOMMENDATIONS.md`](RECOMMENDATIONS.md): restaurant time, meal periods, serving schedules, scoring and
  preferences.

The "propose, then ask" idea above is now the rule for semantic-only cart edits ("Shall I add 1 × Idli?"). It
applies to the small local encoder; no LLM was adopted.

## Limitations

- Hindi and Kannada reply fragments and dialogue vocabulary are best-effort and need review by competent
  speakers before any claim of linguistic quality.
- Remaining English gaps are unfamiliar verbs; they were left unfixed deliberately rather than grown into
  ever-longer keyword lists.
- `tags`, `meal_periods` and `serving_hours` can now be edited by administrators through
  `PATCH /api/v1/admin/menu/{id}` (validated). There is still no staff UI form for them.
- All results are synthetic text. Spoken accuracy depends on ASR (`docs/ASR_BENCHMARK.md`).


## Round 4: hosted intelligence (Sarvam Conversations)

Code: `backend/app/intelligence.py` (prompt, validation, corroboration, grounded replies) and
`conversation.use_insight`. Tests: `backend/tests/test_intelligence.py` (67). The architecture and its measured
generalization are in `NATURAL_LANGUAGE_AUDIT.md`.

| Profile | When the model is consulted | What it may do |
|---|---|---|
| local | never | — |
| balanced (`selective`) | the local engine did not understand, a hard recommendation, or a cloud language | Read-only intents and preferences directly. Edits only if the local planner, run on the verified English in a savepoint, produces exactly the cart the model described; otherwise a read-back offer |
| enhanced | every ordinary turn (not while a review or a clarification is pending) | Edits commit only if `corroborated` finds every part in the customer's own words. `PLACE_ORDER` opens the review. No-action turns may get a short checked reply. Routine replies are reworded from verified facts |

How the dry run works:
1. A dry run (`respond(preview=True)`, rolled back) decides whether to consult the model.
2. The call happens outside any transaction, with a 120 s cache per session, cart version and utterance.
3. The real turn then runs with the validated `Insight`.

Model output that is malformed, empty, off-schema, names an unknown or unavailable dish, or contradicts itself is
dropped or downgraded to a read-back. The model never holds transactional authority.
