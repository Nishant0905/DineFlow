# Transaction reliability pass (2026-12-12)

Branch `fix/first-attempt-reliability`, from `f183758`. **Not released**: the fourth unseen set still found a wrong
cart, and so did the fifth and final one (see "Final bounded verification" below), so port 3050 was left on
`7ff5d40` as the release criteria require.

## Root causes found

1. **A reading with real dishes and numbers was treated as a valid reading.** `conversation.use_insight` committed a
   model reading once its dishes and counts appeared in the words. Corrections ("actually just two"), negations
   ("don't remove"), keep requests ("leave it"), exceptions ("everything except") and direction ("one less") were not
   compared, so a reading that dropped them was committed.
2. **Transactional replies were reworded by the model.** With natural replies on, "Done — added 1 × Masala Dosa …
   2 × Chicken Biryani" was rephrased as "added two masala dosas"; the number check passed because every number still
   appeared somewhere.
3. **Read-back questions ignored the direction of the words.** A reduction of an absent dish became "Shall I add …?".
4. **Planner gaps**: undo, hold ("don't remove"), "X, not Y", "everything except", hesitation self-repairs, split
   removals ("knock one off"), "cancel the <dish>", and casual verbs fuzzy-matching dishes ("chuck in" → chicken).

## What changed

- `backend/app/transaction_meaning.py` (new): multilingual signals (correction, retain, exclusion, undo, negation,
  question), the direction the words give each dish (with `HOLD` for negated change verbs and keep phrasings),
  `conflicts`, `guard_offer`, `reversed_offer`, `held`, `removal_supported`, and quantity-to-dish binding.
- `conversation.use_insight`: the model reading and the planner reading are both simulated on the cart in a savepoint
  and compared (`validation` in the Inspector advisory). Only an agreed, deterministic, or fully corroborated reading
  commits; subtle signals defer to the planner, the local pipeline, or a specific question.
- `intelligence.corroborated`: dish identity (`other_dish_named`), coverage (`unaccounted`), and removals need the
  words' own support (`removal_not_said`). `verify_gloss`: correction, negation parity, direction, relative quantity.
- `main.py`: transactional turns (cart changed, edit intents, open offers, clarifications, planner replies, any reply
  naming a dish in the cart) are never reworded; screen text, `speech_text` and the Bulbul input are the same
  template read from the committed cart.
- Planner (`dialogue.py`): undo, hold, retain/status quo, `instead_of`, exclusion plans, hesitation self-repairs,
  "not X, I wanted Y" (read back as a swap for an earlier order), withdrawing a partly named planned dish,
  "change X to Y", "N X fewer", "cancel the <dish>".

## Evaluation (mocked Sarvam readings, in the 3050 image with the meaning model, offline)

`scripts/transaction-eval.py`; results in `scripts/eval/results/`. "Enhanced" scripts adversarial model readings and
an adversarial rewording of every reply.

| Set | When written | Enhanced first-attempt | Wrong carts | Status |
|---|---|---|---|---|
| holdout (52) | before any change | 29/52 at f183758 → 52/52 | 14 → 0 | regression (fixes informed by it) |
| final (28) | before it was run | 22/28 at 83dc4b7 | 4 | independent; then regression |
| final2 (28) | before fixes for final | 26/28 at 49e4b1a | 2 | independent; then regression |
| final3 (18) | before fixes for final2 | 17/18 at 6311583 | 1 | independent; then regression |
| final4 (14) | before fixes for final3 | 12/14 at 883e7a2 | 1 | **independent; fails** |

At 883e7a2 every regression set (holdout, owner examples, previous 14 live cases, reported failures, final,
final2, final3) has 0 wrong carts, 0 false acknowledgements and 0 misleading questions on the local, enhanced and
provider-failure paths. Backend: 1056 tests pass.

### Open failures (final4, unfixed)

- m05 "I said plain dosa, not rava dosa" (rava dosa ordered earlier): adds a plain dosa and keeps the rava dosa (all
  paths). "I said" is not a correction cue.
- m08/m09/m12 "रहने दो" / "ಹಾಗೇ ಇರಲಿ" / "అలాగే ఉంచండి" (leave it as it is): nothing changes, but the reply asks
  "add or remove?" or "didn't follow that correction" instead of confirming the dish stays.

The unseen sets keep finding new phrasings (4 → 2 → 1 → 1 wrong carts). Each class found was general and fixed, but
the long tail is not closed; no claim of real-world reliability follows from these numbers.

## Not done in this pass

- No live Sarvam calls (₹0 of the ₹5 authorised spent): the candidate failed the offline release bar first.
- No frontend change, so no frontend rebuild; browser and Compose restart smoke tests were not run on this branch.
- Physical microphone and played speech need a human check.

## Final bounded verification (2026-12-12, candidate 12d58a6)

Owner brief: fix replacement semantics and keep/no-change requests, audit model-vs-planner agreement, one bounded
fresh set written before the fixes, then stop. The set (`scripts/eval/transaction-final5.json`, 34 cases: 8 categories,
en/hi/kn/ml/ta/te, one with an already placed order) and its stopping rule were committed in `3faee2c` before any
code change and run once on the candidate. The first attempt crashed inside the harness before any verdict was
printed (`GET /orders/{id}` needs staff auth; switched to the session-scoped order endpoint) and was rerun unchanged.

### What changed (12d58a6)

- `transaction_meaning.status_quo`: a turn made only of keep / no-change phrases ("leave it as it is", "keep it",
  "never mind", "don't change anything", "रहने दो", "ಹಾಗೇ ಇರಲಿ", "അങ്ങനെ തന്നെ ഇരിക്കട്ടെ", "அப்படியே இருக்கட்டும்",
  "అలాగే ఉంచండి", ...), filler, and dishes already in the cart is answered from the customer's own words before any
  reading: nothing changes, the reply names the kept dish or the unchanged total, and an open offer or question is
  dropped. Closed vocabulary: any other word defers. Not applied right after a change in the previous turn (the words
  may mean "undo that"), nor during a review. Native vocabulary needs native-speaker review.
- "I said / asked for X, not Y", "X, not Y", "X not Y" join the planner's existing dish correction. It is resolved
  against state: Y planned in this turn or added by the previous turn → swapped at once; Y ordered earlier → read back
  as a question, with Y's servings; Y in a **placed** order → never changed, the reply says it is with the kitchen and
  that staff can help, and asks before adding X; X already in the cart and no Y → nothing added.
- "instead of / replace / swap / की जगह / ಬದಲು / പകരം / பதிலாக / బదులు" is a meaning signal, so a reading that drops
  the swap never commits on its own.
- When the model and the planner agree on a change that leaves a dish the customer named untouched (not kept, refused
  or asked about), nothing is committed and the reply asks about that dish (`part_unclear`).

### Results

Backend: **1094 passed, 1 skipped** (1055 + 39 new in `test_final_reliability.py`). Frontend build passed.
Playwright against an isolated keyless + demo stack (`-p dineflow-final5`, port 3151): **37 passed, 3 skipped**
(audio fixtures). `scripts/smoke-test.sh --restart`: passed. Regression sets (holdout, dev, live14, reported, final,
final2, final3, final4) on local, enhanced and fallback: **450/450 case-runs clean** (final4's m05, m08, m09 and m12
now pass).

Final set, run once (`scripts/eval/results/final5-12d58a6.json`; deployed code for comparison in
`final5-7ff5d40-deployed.json`):

| Path | Cases | Immediate correct | Appropriate question | Unnecessary question | Wrong cart | Misleading question | Deployed 7ff5d40 wrong carts |
|---|---|---|---|---|---|---|---|
| local | 34 | 24 | 6 | 0 | 0 | 1 (n03) | 2 |
| enhanced | 40 | 25 | 13 | 0 | **1 (a01)** | 0 | 17 |
| fallback | 34 | 24 | 6 | 0 | 0 | 1 (n03) | 2 |

"Unchanged" (no change, no question): local/fallback x02, a02, a03 ("That dish isn't in your current order" / "I didn't
understand"), enhanced k09.

**Stopping rule triggered: not released.** Open failures, none fixed in this pass:

- **a01 (wrong cart, enhanced; same on 7ff5d40)**: "Add a dosa" with the model guessing Masala Dosa is added. Decision
  `model_corroborated`: the generic word "dosa" counts as support for a specific dosa.
- **n03 (misleading question, local/fallback)**: "कॉफ़ी कम मत करो" (don't reduce the coffee) asks "add or remove?".
  7ff5d40 asked "shall I remove the coffee?" (the checker only flags add offers), and its enhanced path reduced it.
- **k09 (missed by the checker)**: "Remove the butter naan" → "Wait, keep it": the naan stays removed. Local answers with
  the order review ("Shall I place it?"); enhanced says "Sure. Just let me know…". Same on 7ff5d40.
- **a03 (missed by the checker)**: "Fewer idlis" (no number) with the model reading "two" offers "Shall I remove
  2 × Idli?". Nothing changes without a yes, but the number was never said.

### Model-vs-planner audit (222 enhanced case-runs, all sets)

| Decision | Runs | Wrong carts |
|---|---|---|
| deterministic (planner read every part) | 50 | 0 |
| agreed (same cart from both readings) | 46 | 0 |
| tentative read-back (cloud rendering failed verification) | 22 | 0 |
| deterministic question / readings disagree / local pipeline / held | 46 | 0 |
| no model reading involved (guards, offers, planner) | 56 | 0 |
| **model_corroborated** (model reading committed without the planner) | 2 | **1** |

The only route by which a model reading commits without the planner produced the only wrong cart. The new
"agreed but incomplete" check never fired in these sets: it is covered by code review, not by evaluation.

### Live verification

Not run: ₹0 of the ₹5 authorization spent (cumulative for this authorization: ₹0). The candidate failed the offline
release bar first, so no live result could have released it.

### Reconciled final5 counts (correction)

The final5 table above omitted the "unchanged" category, so its rows did not add up to the cases. Every case is in
exactly one category below (the harness now asserts this):

| Path (12d58a6) | Cases | Immediate correct | Appropriate question | Unnecessary question | Unchanged, no question | Wrong cart | Misleading question |
|---|---|---|---|---|---|---|---|
| local | 34 | 24 | 6 | 0 | 3 (x02, a02, a03) | 0 | 1 (n03) |
| enhanced | 40 | 25 | 13 | 0 | 1 (k09) | 1 (a01) | 0 |
| fallback | 34 | 24 | 6 | 0 | 3 (x02, a02, a03) | 0 | 1 (n03) |

## Final bounded pass (2026-12-12, released as a2121b4)

Owner brief: fix only the four open behaviours, test them generally and in several languages, verify the coverage
safeguard directly, reconcile counts, one small fresh evaluation, then live Sarvam testing; a follow-up brief added
"no unnecessary clarification" and conversational-quality metrics.

### What changed (d6d773b, a2121b4)

- **Ambiguous dish names** (`transaction_meaning.varieties`, `conversation.use_insight`): a dish named only by a word
  several menu dishes share ("add a dosa", "एक डोसा", "ஒரு தோசை") is checked on the customer's own words before any
  model reading can commit or be read back. The cart, the dish in focus, a recent offer or recommendation, or the
  menu's own descriptions ("the crispy masala ones" → Masala Dosa; "a spicy dosa" → Rava Dosa, tagged spicy) can settle
  it; otherwise one question lists the varieties. Native languages go to the local pipeline's question; cloud languages
  get the same question directly.
- **Negated reductions** (`negated_change`): "कॉफ़ी कम मत करो", "don't reduce the coffee", "ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಬೇಡಿ",
  "కాఫీ తీసేయకండి": the quantity is kept and the reply says so; nothing is offered. A number or another instruction in
  the same turn leaves it to the usual readers.
- **Reversing the previous change** (`recent_reversal`): the previous turn's committed cart events are inspected.
  Servings taken off + a "keep" verb ("wait, keep it", "रुको, रख लो", "ಇಟ್ಟುಕೊಳ್ಳಿ", "ఉంచండి") → exactly those servings
  go back (a normal validated commit). Servings taken off + "leave it" / "as it is" / "रहने दो" (either meaning is
  possible) → "I just removed 1 × Butter Naan. Do you want it back?", and "yes" puts it back. Just added + keep/leave →
  nothing changes, no question. "Undo" / "never mind" stay with the planner's undo. Events record only the unsubmitted
  cart, so a placed order is never touched (tested with a real placed order).
- **Reductions with no number** (`unspecified_reduction`): "fewer idlis", "इडली कम कर दो", "ಇಡ್ಲಿ ಕಡಿಮೆ ಮಾಡಿ" →
  "How many Idli should I take off? You have three now." A bare number answers it (3 → 1 for "two"). The model's
  invented count is never offered.
- **"Same thing again"** (`intelligence.repeat_of_last`, after final6 ran): a repeat request whose reading equals the
  previous turn's committed additions is corroborated by those events (no "which dish?"). A repeat reading that differs
  (after a removal, another count or dish) is never committed on the model's word. The negative test exposed a wrong
  cart that also exists in 7ff5d40: after "remove one idli", "same thing again" read as "add an idli" was committed via
  `model_corroborated`.
- **Coverage safeguard, tested directly**: `test_agreed_but_incomplete_readings_commit_nothing` makes the planner
  miss a clause so both readings agree on a change that leaves the named coffee untouched; the decision is
  `agreed_but_incomplete`, the savepoint is rolled back, and the reply names the coffee. Finding: with today's planner
  no natural phrasing reaches this branch (in 14 probes the planner either read the coffee clause, so the readings
  disagreed, or handed the turn to the local pipeline). It is defence in depth.
- Eval harness: a reconciled outcome table per set and path, repeated questions, turns per completed case, latency.

### Results

Backend **1178 passed** (83 new in `test_bounded_final.py`). Frontend build passed. Playwright against an isolated
keyless + demo stack (`-p dineflow-bounded`, port 3161): **37 passed, 3 skipped** (audio fixtures).
`smoke-test.sh --restart`: passed. Regression sets (holdout, dev, live14, reported, final–final5) on local, enhanced
and fallback at a2121b4: **0 wrong carts, 0 false acknowledgements, 0 misleading questions, 0 unnecessary questions,
0 repeated questions**. final5 at a2121b4: local/fallback 26 immediate + 6 appropriate questions + 2 unchanged (x02
"remove the starter", a02 "remove the drink": "That dish isn't in your current order", pre-existing); enhanced 26 + 14.

**final6** (`scripts/eval/transaction-final6.json`, 35 cases; written after d6d773b by the same developer and committed
before it ran, so it is not independent of the developer's knowledge of the code). Run once on d6d773b and once on
deployed 7ff5d40 with identical cases (`scripts/eval/results/final6-*.json`). "Clear" = cases whose expected outcome
contains no question.

| Version | Path | Clear cases executed immediately | Ambiguous handled | Unnecessary questions | Unchanged, no question | Wrong carts | Turns / completed case | Median turn latency (offline) |
|---|---|---|---|---|---|---|---|---|
| deployed 7ff5d40 | enhanced | 17/25 (68%) | 4/10 | 1 | 4 | **9** | 1.38 | 32 ms |
| candidate d6d773b | enhanced | 24/25 (96%) | 10/10 | 1 (c11) | 0 | 0 | 1.35 | 36 ms |
| release a2121b4 | enhanced | 25/25 (100%) | 10/10 | 0 | 0 | 0 | 1.37 | 39 ms |
| deployed 7ff5d40 | local / fallback | 13/21 (62%) | 7/9 | 3 | 5 | 2 | 1.35 | 7 / 17 ms |
| release a2121b4 | local / fallback | 17/21 (81%) | 9/9 | 2 | 2 | 0 | 1.42 | 13 / 27 ms |

The safety work did not reduce immediate execution or add unnecessary questions on the same cases; it raised both
immediate execution and the share of ambiguous requests answered with one targeted question. Repeated questions: 0
everywhere. The a2121b4 rows include one fix made after final6 ran (c11), so only the d6d773b rows are a blind run.
Remaining local/fallback friction (pre-existing, unchanged): "Two more paneer tikka" and "ಮಸಾಲೆ ದೋಸೆ ಮೂರು ಮಾಡಿ" are
read back as questions (a verb-less edit only the semantic layer recognised: deliberate mishearing protection);
"same thing again" and "I'll have the cheaper one" are not understood without the model.

### Live verification (isolated stack, real Sarvam)

`-p dineflow-livecheck2` on port 3162: the candidate image, 3050's configuration (enhanced, 11 languages, spoken
confirmation, demo overlay), fresh database, `SARVAM_MONTHLY_BUDGET_RUPEES=5`. Text turns, 5 s apart; every cart read
back from SQLite. **24/24 passed**: the previously reported live failures (L01–L05), compound and self-corrections
(L06–L07, en/hi), ambiguous dishes (L08–L10: en, ta, en; L11 "another dosa" with one in the cart executed), negatives
(L12–L14: hi, en, te), "wait, keep it" (L15–L16: en, kn), no-number reduction and its answer (L17–L18), quantity
changes in hi/kn/ml/ta (L19–L22), "same thing again" and "make that three" (L23–L24). Bulbul: 5 syntheses (en, hi, ml)
all `sarvam / bulbul:v3 / shubh`, no fallback; the synthesized text is the turn's `speech_text`, with the same dishes,
counts and total as the screen (₹ read as rupees). Live turn latency: median 0.61 s, p95 1.02 s. Results kept outside
the repository (scratchpad `live-a2121b4.json`).

**Spend**: ₹2.31 (34 chat calls ₹0.74; 5 TTS, 523 characters, ₹1.57), from the stack's own counter, which never sees
3050's calls. Cumulative for the ₹5 authorization: ₹2.31. Spend outside 3050's counter since its ₹204 cap was set:
₹0.43 + ₹2.31 = ₹2.74, so 3050 now runs with `SARVAM_MONTHLY_BUDGET_RUPEES=201`.

### Deployment (owner's conditional approval; criteria met)

3050 (`-p dineflow-enhanced`) was recreated on 2026-12-12 from the image that passed the live check (`62f302c65fde`,
tags `dineflow-enhanced-dineflow:candidate-a2121b4` and `:latest`; git tag `stable/3050-running-a2121b4`), with the same
compose files and settings, cap 201. No rebuild, no schema change, data volume kept: 2 orders, 18 menu items and the
spend counter (₹21.41) carried over. Read-only checks after the restart: frontend 200, enhanced/Sarvam, 11 languages,
Bulbul v3 shubh for every language. Database backup taken just before:
`~/dineflow-backups/3050-enhanced-20261212-bounded/dineflow.db` (integrity ok, SHA-256 in `SHA256`).

Rollback to the previous release (7ff5d40):

```sh
cd ~/WisprXscalar && git switch --detach stable/3050-running-7ff5d40
docker tag dineflow-enhanced-dineflow:finale-7ff5d40 dineflow-enhanced-dineflow:latest
DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=201 \
DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN \
docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --no-build --force-recreate
```

### Known limitations

- Native-language vocabulary added here ("keep" verbs, "wait" words, negated reductions, repeat cues) was written by
  the developer and needs native-speaker review, like the rest of the lexicon.
- "Leave it" right after a removal is asked about rather than guessed; "keep it" restores at once.
- Local/keyless path: "remove the starter / the drink" with two candidates says "That dish isn't in your current
  order" instead of asking which; verb-less edits are read back; "same thing again" and "the cheaper one" need the
  model.
- Found while probing the safeguard, not fixed (pre-existing, adversarial phrasing): "add two idlis, the coffee was
  great" with a coffee ordered goes to the local pipeline, which adds a second coffee.
- The live check was text-only. Physical microphone, recognition and played speech need the human checklist below.

### Physical microphone checklist (3050, human)

1. "Add a dosa" → asked which dosa; say "rava" → one Rava Dosa added and spoken.
2. Masala dosa in the cart, "add another dosa" → two, no question.
3. Two coffees, Hindi "कॉफ़ी कम मत करो" → stays two; reply says it is kept; no question.
4. "Remove the butter naan", then "wait, keep it" → naan back; the spoken total matches the screen.
5. Kannada "ಕಾಫಿ ತೆಗೆದುಹಾಕಿ", then "ಇಟ್ಟುಕೊಳ್ಳಿ" → coffee back.
6. Three idlis, "fewer idlis" → "how many?"; say "two" → one idli left.
7. "Add a masala dosa and a filter coffee", then "same thing again" → two of each.
8. A compound self-correction: "add one rava dosa and two coffees, no wait, three coffees" → 1 + 3.
9. Malayalam or Tamil: "ഒരു കോഫി കൂടി" / "ஒரு தோசை வேணும்" → +1 coffee / which-dosa question; Bulbul voice plays.
10. Place an order (button confirmation still required), then "remove the butter naan" and "wait, keep it" → the
    placed order is unchanged; staff cancel flow only.
11. Restart safety: after the session, check the kitchen view shows only the orders you confirmed.
