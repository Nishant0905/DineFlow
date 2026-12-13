# Intelligent group ordering

Branch `feature/analytics-group-ordering`. Not deployed.

## Design

- `group.read` (pure): words → structured changes. It reads diners (people, friends, adults and children), the total
  or per-person budget, the veg/non-veg split, "the whole meal vegetarian", individual restrictions with counts
  ("one is allergic to peanuts", "one is lactose intolerant", "one of us doesn't eat dairy"), group-wide restrictions,
  drinks/starters/dessert (including counts), protein goals, and per-person or total calorie limits. It also reads
  follow-ups: cheaper, replace a dish, size or budget change, remove drinks, accept (including "the original" or
  "the first option"), decline, and nutrition or price questions. It covers English, Hindi and Kannada natively,
  Hinglish, and short acceptances and "cheaper" in each cloud language's own words. Other cloud-language text is read
  through the verified English rendering, as before.
- **Gate.** A group turn needs diners **plus** meal-planning words (meal, lunch, combo, feed, share, suggest food,
  ಊಟ, खाना…) or a structured group constraint. "Give me one masala dosa", "We are four, give us four chicken
  biryanis" and "Something for two people under ₹400" stay on their existing paths.
- `group.plan` (pure, deterministic): a bounded search over the restaurant's available dishes, in integer paise.
  - **Rules (stated as estimates):** one main per diner; a curry bowl comes with two of its paired bread; starters
    are one plate per three diners, shared; drinks and desserts one per diner unless a count is given.
  - **Diner slots:** restricted, vegetarian, non-vegetarian, any.
  - **Restricted diners** get dishes that meet every individual restriction, checked by `dietary.assess`. When it is
    unknown whether they are among the vegetarians, their dish is vegetarian, so it suits either. They take a
    non-vegetarian or unstated place, so no vegetarian is left without a vegetarian dish. Being lactose intolerant is
    never treated as being vegetarian.
  - **Shared dishes** must have recorded absence of every individual allergen. Unknown never counts as safe.
  - **Hard limits:** budget (total, or per person × diners, minus what is already in the cart), the 20-per-line cart
    limit, and calorie limits (unknown kcal never qualifies).
  - **Search size:** at most 40,000 combinations, typically 10–400.
  - **Ranking:** a full meal for the meal period, preference met, variety; ties go to the lower total. At most three
    plans; **one** is presented.
- `group_turn.pre_turn` (hooked before the dietary pre-turn in `conversation._converse`; skipped while a review is
  pending):
  - It keeps `context["group"]` (the request, current plans, the original plan) and drops it on any unrelated turn.
    A cloud-language turn with no usable rendering does not drop it.
  - **A recommendation never changes the cart.**
  - On acceptance it revalidates availability, quoted prices, the budget against the cart *now*, and every restriction
    with current dish facts, then commits all lines atomically (`dialogue.commit`, one savepoint).
  - Any problem → nothing added, the reason given, and a re-planned replacement offered.
  - A repeated "add that" → "already in your order".
  - The normal review and confirmation are still required before the kitchen sees anything.
- **Allergy:** lines for the allergic diner, and shared lines, carry `allergy:<subject>` for the kitchen. The existing
  kitchen verification workflow is unchanged. The reply never says "safe".
- **Replies** use exact templates (`language.py`, `g_*`). They are never reworded by the model (`group_plan` in
  `main.phrasable`). Cloud languages are still translated and verified. Nutrition appears only when asked: totals
  only, never divided per person, with missing data named and the demonstration-estimate disclosure.
- **Inspector:** a "Group request" block shows:
  - diners, budget, diet split, individual and everyone-restrictions, components;
  - diner slots and the rules applied;
  - candidates and excluded dishes with deterministic reasons;
  - combinations evaluated;
  - the proposed lines with unit price, line total, notes and checks;
  - revalidation, and the committed atomic operations with allergy flags.

## Example (actual output, demo menu)

```
C: We are four people, two vegetarian and two non-vegetarian. Our budget is ₹1,000. Include drinks.
W: For 4, I'd suggest 2 × Chicken Biryani, 2 × Veg Biryani, 4 × Masala Chai. That comes to ₹920, within your ₹1,000
   budget. Quantities are estimates: one main per person. Shall I add it to your order?        (cart unchanged)
C: Make it four drinks and dessert
W: For 4, I'd suggest 1 × Masala Dosa, 3 × Veg Biryani, 4 × Masala Chai, 4 × Kesari Bath. That comes to ₹990, …
C: Okay, add the original combination
W: Done — added 2 × Chicken Biryani, 2 × Veg Biryani and 4 × Masala Chai. … Your total is now ₹920.
```

A change that cannot fit the budget is explained: "That would come to at least ₹X, over your ₹Y budget. I can keep
the earlier suggestion for ₹Z, or you could raise the budget."

## Known limitations

- **No restaurant "serves N" data.** Portions follow the fixed rules above and are always called estimates. Children
  are counted as full portions, and the reply says so.
- **Membership is not recorded.** Which diner has which restriction is never stored. When several individual
  restrictions are given, each restricted diner's dish meets all of them (safe, possibly stricter than needed).
- **Strict shared-dish rule.** Shared starters with an individual allergy need *recorded* allergen absence. On the
  demo menu, "allergic to milk + share starters" is therefore infeasible, and the reply says so.
- **Marathi typed in Devanagari** can be routed as Hindi by the existing language resolver. The group reply is then in
  Hindi. This is pre-existing: 11e0a53 behaves the same.
- **Phrasings outside the vocabulary.** Unusual follow-ups fall back to ordinary handling, which drops the plan,
  except for unreadable cloud turns.
