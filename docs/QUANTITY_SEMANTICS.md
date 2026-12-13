# Quantity semantics, compound edits and needless clarification

## What a customer reported

Cart: two masala dosas and two filter coffees. "Remove one coffee and add one masala dosa." The enhanced build asked
"Shall I make that 1 × Filter Coffee and 1 × Masala Dosa?". That proposal would have *reduced* the dosas to one.

## Root causes

1. **The backend rewrote the model's op from the model's arithmetic** (`intelligence.validate`). If the model returned
   `add masala-dosa 1` with `total_after: 1` (it ignored the two dosas already in the cart), the old code turned
   the add into `set 1` ("its own total says set"). The model's wrong total overrode the customer's "add".
2. **The prompt asked the model to express relative reductions as absolute sets** ("reduce by one from 2 -> 1" was
   op `set`). That forced the model to do cart arithmetic, which is where it fails.
3. **The model-first path never asked the deterministic planner.** When a model reading wasn't corroborated, the
   enhanced profile read the model's ops back as a question, even when the local planner could execute the
   customer's own words exactly.
4. **Read-backs described mixed changes with the first op's verb only.** For mixed ops, `offer_text` used `ops[0]`'s
   kind ("Shall I make that …"). It also stated requested quantities, never the resulting cart.
5. **Unnecessary questions:** "add" wasn't counted as a relative word, so "add one masala dosa" with a dosa already in
   the cart was read back as "more or total?". "Take out", "reduce … by N" and "set the X to N" weren't understood
   locally.
6. **Guesses executed:** for "remove one item" or "remove one dosa" (masala and plain both ordered) the model picked a
   dish and the corroboration check accepted it, because the dish was in the cart.

The model did receive the current cart (`build_messages` sends every line with its quantity). The failure was in
how its answer was interpreted and checked, not in the context it got.

## Semantics now

| Operation | Meaning | Example, starting from 2 masala dosas |
| --- | --- | --- |
| ADD | existing + N | "add one dosa", "one more dosa", "another dosa", "increase the dosas by one" → 3 |
| REMOVE | existing − N (no N: all of that dish) | "remove one dosa", "take out one dosa", "reduce the dosas by one" → 1 |
| SET | the stated total | "make it one dosa" → 1, "make that three dosas" → 3, "set the dosa to four" → 4 |
| REPLACE | swap, keeping the quantity and supported preparation | "I meant plain dosa" → 2 plain dosas |
| CLEAR | everything not yet placed | "clear my cart" |

The rule throughout: **the customer's words decide relative or absolute, and DineFlow does the arithmetic on the
live cart.** The model's op type and `total_after` are a reading, compared but never applied as-is:

- `intelligence.settle_quantities` finds the clause that names each dish (in the original words and in the verified
  English rendering) and reads its cue: `qty_more`, `qty_fewer`, `qty_total` (in `language.py`, per language),
  "… by N" (relative), and "… to N" (absolute). The cue sets the op and the number said sets the amount. If the
  original and the rendering disagree, or there is no cue and the model contradicts itself, the change is read back.
- `corroborated` still requires every dish and every number to come from the customer's words. A medium-confidence
  reading is accepted only when every quantity change has an explicit cue.
- If the model's reading isn't corroborated, the **local planner reads the same words** (in a savepoint). Its plan
  runs only if it changes exactly the dishes the model identified. If it asks a "which one?" question, that question
  is used. Otherwise the change is read back.
- A model reading computed against an older cart version is never applied. A read-back answered after the cart
  changed is dropped.
- An edit that names no dish ("remove one item") or a generic word that fits two ordered dishes ("remove one dosa")
  asks which one. The rest of the plan waits for the answer and then runs as one unit. With a single dish in the cart,
  "remove one item" needs no question.

Every plan still runs through `dialogue.commit`: validated whole, executed in one savepoint, rolled back entirely on
any problem ("That dish isn't in your current order. I haven't changed anything."). Replies are composed from the cart
read **after** the commit. When a dish already in the cart changes relatively, or several dishes change, the reply
states the result: "Done — removed 1 × Filter Coffee and added 1 × Masala Dosa. You now have 1 × Filter Coffee and
3 × Masala Dosa. Your total is now ₹410." Read-backs state the resulting cart too ("…? You'd then have 4 × Masala
Dosa.").

## Before and after

| Situation | Before (a603224) | After |
| --- | --- | --- |
| 2 dosas, 2 coffees: "Remove one coffee and add one masala dosa." (enhanced, live Sarvam) | "Shall I make that 1 × Filter Coffee and 1 × Masala Dosa?" (reported) | 3 dosas, 1 coffee. "I removed one Filter Coffee and added one Masala Dosa. You now have one Filter Coffee and three Masala Dosas. Your total comes to ₹410." |
| 3 idlis: "add one idli please" (model total 1) | **idli set to 1** | 4 idlis, "You now have 4 × Idli" |
| 3 coffees: "remove one filter coffee" (model `set 1`) | **coffee set to 1** | 2 coffees |
| 5 idlis: "reduce the idlis by three" | **idli set to 3** | 2 idlis |
| 2 idlis, 1 coffee: "remove one item" | "That dish isn't in your current order." (local) / **idli removed** (enhanced) | "Which dish did you mean? Idli (2 pieces) or Filter Coffee." |
| 2 masala, 2 plain dosas: "remove one dosa" | read back as the model's guess | "…Masala Dosa or the Plain Dosa?" |
| 2 dosas, 1 coffee: "एक कॉफ़ी और जोड़ दो और एक डोसा हटा दो" (live) | n/a | 1 dosa, 2 coffees, Hindi reply stating the result |

## Measurement

`scripts/quantity-eval.py` runs 25 requests that aren't in the tests, each from its own starting cart seeded through
the REST cart API, and checks the committed cart. Enhanced readings are scripted to reproduce the observed failure
modes, with no network. Run with `--backend <checkout>/backend` against any commit.

| Path | Correct (23 definite) | Right "which?" (2) | Unnecessary questions | Wrong cart changes |
| --- | --- | --- | --- | --- |
| Local, before | 19 | 1 | 0 | 1 |
| Local, after | 23 | 2 | 0 | 0 |
| Enhanced (scripted model), before | 10 | 1 | 3 | 8 |
| Enhanced (scripted model), after | 23 | 2 | 0 | 0 |

The set was written before the fixes, but two of its cases ("set the plain dosa to three" and "remove one dosa" with
two dosas ordered) found the last two defects, so the "after" row isn't strictly held-out. Live Sarvam 105B on the
isolated enhanced container, first run: 8 unseen requests (English, Hindi, Kannada, compound, absolute, unnamed). 7
produced the correct committed cart. The 8th, "remove one item", executed the model's guess, which led to the
ambiguity fix. After the fix, "remove one item" and "remove one dosa" were rechecked live and both asked which dish.
The whole round, including the enhanced browser tests, used 28 chat requests (≈ ₹0.40 estimated).

Hindi and Kannada cue words (`qty_more`, `qty_fewer`, `qty_total`) need native review.
