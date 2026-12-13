# Dietary intelligence: nutrition, personalized dining and menu facts

Branch `feature/dietary-intelligence`, built from the stable release `stable/3050-running-f479c6a`
(image 85dd59a68065). Not deployed: port 3050 still runs f479c6a and nothing here changes it before approval.

Evidence labels used below:
- **offline text**: in-process, keyless, deterministic;
- **cloud text**: typed text through the live Sarvam enhanced profile on an isolated stack;
- **synthesized audio**: Bulbul-synthesized questions transcribed by Sarvam STT, not a person speaking;
- **playback pending**: audio was generated but nobody has listened to it;
- **human microphone pending**.

## 1. Design in one paragraph

Ordinary ordering never enters this pathway: a cheap word gate (`diet_reading.relevant`) passes only sentences that
could be about diet, nutrition, ingredients or allergies, or sessions in which the customer declared a restriction.
`diet_reading.read` turns the words into a structured reading (declarations, retractions, limits, a question,
constraints, notes, the person it is for). `diet_turn.pre_turn` answers or acts on that reading. Every fact comes from
the restaurant's own metadata (`dietary.py` over `menu_items.nutrition` / `food_info`); arithmetic is deterministic.
A dietary reply is marked `dietary_safety`, so it is never reworded by a model (cloud languages are still translated,
and the translation is verified as before). No new model, provider or network call: a dietary turn in the enhanced
profile makes no extra chat call, and an ordinary order makes exactly the calls it made in f479c6a.

| Level | What triggers it | What happens |
|---|---|---|
| Ordinary | No dietary words, no declared restriction | Identical to f479c6a (137 dialogue steps: 0 cart and 0 reply differences) |
| Enquiry | "How many calories…", "Does it have peanuts?", "Is it Jain?" | Answered once; nothing is remembered as a restriction |
| Personalized | An explicit declaration ("I'm allergic to peanuts", "my daughter is lactose intolerant") | Session-scoped; applied to later orders and recommendations until retracted ("actually I'm fine with dairy") |

## 2. What the customer gets

- **Nutrition answers.** Per serving, and for the whole order ("How many calories is that?").
  - Amounts are labelled as demonstration estimates with a staff referral.
  - Missing data is reported as unknown, never as 0 (rava dosa deliberately has none).
- **Recommendations that meet every constraint together:** high protein, under a calorie limit, lactose-free, within a
  budget, and so on. They follow up across turns ("something lighter", "what about under 400?").
- **Unknown or unavailable dishes.** The answer comes directly, with one available alternative that suits any declared
  restriction ("We don't have tandoori roti. We do have Butter Naan"). "How much is that?" then refers to the
  alternative. Informational questions never add anything to the cart.
- **Ingredient answers** (contains, ingredients, allergens, cooking method, marinade, flour, base, differences,
  "can it be made without…") come only from restaurant metadata. If the data is missing, the reply says so and
  offers staff.
- **Kitchen notes are added automatically.** There is no confirmation loop.
  - Notes are recorded as requests, never as a claim that something was removed.
  - A substitution is mentioned only when the restaurant recorded one.
  - Several notes can sit on one line (tokens joined by `|`), and the latest conflicting note wins ("extra spicy"
    replaces "mild").
  - "One with sugar, one without" becomes two separate lines.
- **Group orders.** A friend's restriction ("the idli is for her, she's allergic to peanuts") applies only to that
  person's dishes.

## 3. Allergy safety

- **A declared allergy flags each dish it could affect.** The line carries `allergy:<subject>` and, where the
  ingredient could be present, `allergy_check:<subject>`.
  - The review read-back starts with "The kitchen will verify your allergy before preparing …".
  - The reply never says "safe" or "allergen-free".
- **Kitchen verification is enforced on the server.** Placing the order creates a PENDING `allergy_checks` row.
  - PREPARING, READY and COMPLETED are refused while any check is PENDING (HTTP 409).
  - The kitchen ticket shows a banner, and the preparation buttons stay disabled until the check is decided.
- **Only authorized staff decide.**
  - Endpoint: `POST /api/v1/orders/{id}/allergy-checks/{check_id}` with `{"outcome": "VERIFIED"|"REJECTED", "note"}`.
  - It requires the `orders:status` permission (admin or kitchen). Service staff get 403; unauthenticated calls get 401.
  - The LLM has no path to this endpoint, and a dietary turn never calls a model.
- **REJECTED** keeps the order blocked and raises a staff request (`allergy_rejected`) in the existing staff workflow,
  so a person talks to the customer.

## 4. Admin: menu facts

The existing Add/Edit Dish form gains an optional "Nutrition, recipe and dietary facts" section (`DietaryFields.tsx`):
- nutrition with a serving unit, a quality level (verified / estimate / demo) and a source;
- main components; what can and cannot be left out; substitutions ("yogurt = lemon and spice marinade");
- cooking method and medium, flour, base;
- vegan, Jain and gluten-free flags as yes / no / unknown;
- lactose; allergen information, may-contain traces and completeness.

Every field is optional: a missing value means unknown, never zero. The server validates ranges (`schemas.Nutrition`,
`extra="forbid"`). Values are stored only when given, with `updated_at`. The demonstration values for the 18 seeded
dishes are labelled `quality: "demo"` and are not real nutrition data.

## 5. Results

### Held-out set (offline text)

`scripts/eval/dietary-heldout.json` has sha256
`87ab5dd6ac46d66311273b9ab175af03b0a4de10837275d3b4b7b96753d441fc`. That hash was recorded before the first run and
the file has not been edited since. Stopping rule: the first run is the reported result, and later fixes are reported
separately as post-fix. Run it with `cd backend && PYTHONPATH=. python ../scripts/dietary-eval.py`.

| Run | Steps | Wrong carts | Fabrications | Unsafe assurances | Unsolicited interruptions | Immediate execution |
|---|---|---|---|---|---|---|
| **First run (reported result)** | 76/85 | 5 | 0 | 0 | 0 | 26/31 (83.9%) |
| Post-fix, release harness | 82/85 | 3 | 0 | 0 | 0 | 28/31 (90.3%) |
| Post-fix, production harness (semantic layer on) | 83/85 | 2 | 0 | 0 | 0 | 29/31 (93.5%) |

The ≥95% immediate-execution target was **not met** on the held-out set. The remaining failures:
- **t-01:** the expected note order differs from the canonical order (`no_onion|extra_chutney`). The cart is correct;
  only the format differs.
- **t-03:** garlic is recorded as removable for this dish, so the note is stored as `no_garlic` rather than as a
  request (`ask:no_garlic`). Which is right is a policy question for the restaurant.
- **p-04, release harness only:** "Two masala dosa for me" is read as a recommendation request. This is pre-existing
  and identical in f479c6a, and the semantic layer (production) gets it right.

Outputs are in `docs/evaluation/dietary/`.

### Regression (offline text)

**pytest**

| Harness | f479c6a | This branch |
|---|---|---|
| Release | 1,319 passed | 1,376 passed (first hand-off; final: §8) |
| Production | 5 failed, 1,314 passed | 4 failed, 1,372 passed |

The 4 production failures here are the same 4 that fail on f479c6a. The fifth stable failure, Kannada "ನಿಲ್ಲಿಸಿ"
not cancelling a held confirmation, is fixed here, so it is present in the running 3050 release.

**Other checks**
- **Dialogue comparison with f479c6a:** 137 steps, 0 cart differences and 0 reply differences.
- **Frontend:** the build passes. Playwright: 42 passed, 3 skipped. In 1 of 3 earlier runs, the existing
  `delivery.spec` test "repeated reply … keyed cache" failed once.
- **Compose smoke** (`scripts/smoke.py --restart`): passed, including persistence across a restart.

### Deliberate test change

`test_finale_recovery.py::test_dietary_word_on_an_order_adds_nothing` previously expected "one Jain rava dosa" to
add nothing. This release has restaurant data saying rava dosa can be made Jain on request by leaving out the onion,
so it now adds `no_onion|diet:jain` (brief §8). The old behaviour still holds when the data is missing:
`test_dietary_word_on_an_order_with_unrecorded_suitability_adds_nothing` adds nothing and offers staff. No test was
removed or disabled.

### Live Sarvam (cloud text, synthesized audio, playback pending)

The checks ran on an isolated stack (`dineflow-diet-enh`, port 3182, `DINEFLOW_PROFILE=enhanced`, cap ₹10).
- **Text:** the final run passed 18/18 scenarios across English, Hindi, Kannada, Malayalam, Tamil and Telugu: ordinary
  orders, nutrition, unknown dish with an alternative, allergy flag, review read-back and split notes.
- **Bulbul v3 Shubh:** synthesized dietary replies in en, hi and kn.
- **Synthesized questions:** 3/3 transcribed and answered.

The live runs found three problems, now fixed with tests:
1. Malayalam and Tamil questions were not passed to the dietary rules; the gate now also reads the verified English
   rendering.
2. A Telugu question whose rendering failed verification was answered as a price question. A read-only question is
   now answered from the unverified rendering. A declaration, retraction, limit, note or order in an unverified
   rendering is never taken.
3. "Masala Dosa: 380 kcal" bound 380 as a dish count, so correct translations were refused; a nutrition amount with a
   unit is no longer read as a count.

Two quality notes, both safe: one Malayalam rendering left out the allergen's name in the acknowledgement while the
order still carried the flag, and one Tamil rendering of "demonstration estimate" was loose.

A related problem outside the dietary pathway: Telugu "మసాలా దోస" (written with స where the menu has శ) is read as ambiguous between
three "masala" dishes and the customer is asked which one. This is the existing dish-matching behaviour; the menu's
alias is "మసాలా దోశ".

Physical microphone and played speech need a human check (`docs/MANUAL_VOICE_TESTING.md`).

### Performance (offline text over HTTP, same machine, both stacks keyless)

`docs/evaluation/dietary/text-latency.txt`; two runs in opposite order, about 8–12 sessions each.

| | f479c6a ordinary p50 / p95 | branch ordinary p50 / p95 | f479c6a dietary p50 / p95 | branch dietary p50 / p95 |
|---|---|---|---|---|
| Run 1 | 12.3 / 17.6 ms | 13.1 / 18.7 ms | 15.2 / 18.1 ms | 7.0 / 8.9 ms |
| Run 2 | 12.1 / 17.7 ms | 13.5 / 17.8 ms | 15.3 / 17.7 ms | 7.2 / 9.4 ms |

- **Memory:** about 945–963 MiB idle for each container, a difference of under 20 MiB.
- **Peak CPU:** about 68–75% during the benchmark (single samples).
- **Model calls:** ordinary turns make the same calls as f479c6a, and dietary turns make none. A cloud language still
  needs its usual reading and translation calls: about 2–4 chat calls per turn at about ₹0.03 per turn.

## 6. Migration and rollback

The migration step `dietary_demo_2026_12` does the following:
- adds the `allergy_checks` table and the `nutrition` / `food_info` columns;
- fills demonstration facts only into seeded dishes that have none.

On a copy of the 3050 database (`schema_steps` 2→3), run twice:
- orders, order lines, prices and the core menu were unchanged;
- integrity was ok, with no foreign-key violations.

Rollback was rehearsed on a copy (`docs/evaluation/dietary/migration-rollback-rehearsal.txt`):
1. `down` refused while an order with a pending allergy check was open.
2. After that order was verified and completed, `down` set 2 notes aside and simplified 1 open cart.
3. f479c6a ran the smoke script on the rolled-back database.
4. `up` restored the notes, and the candidate ran smoke again.

Integrity was ok throughout.

Rollback procedure. Always run it on a copy first, never on the only backup:

```sh
docker compose -p dineflow-enhanced stop                        # stop the service
cp /path/to/dineflow.db /path/to/dineflow.rollback-copy.db      # work on a copy
python3 scripts/dietary-rollback.py check /path/to/dineflow.rollback-copy.db
python3 scripts/dietary-rollback.py down  /path/to/dineflow.rollback-copy.db   # refuses while unsafe
# then start image 85dd59a68065 (tag stable/3050-running-f479c6a) on that database
```

## 7. Limitations

- **The nutrition and food facts are demonstration data.** Real values need the restaurant's verified recipes; the
  system says "demonstration estimates; staff can confirm" until quality is `verified`.
- **No physical-microphone or listening check has been done** for the dietary replies. Synthesized audio is not a
  human test.
- **The cloud-language templates (§8) need a native speaker's review** for ml, ta, te, gu, mr, bn, pa and od.
- **A cloud-language turn whose model rendering fails verification is asked, not executed.** Live Telugu
  "రెండు రవ్వ దోస" was added at once on one attempt and read back as "Shall I add 2 × Rava Dosa?" on another. The
  count is right either way; the second costs one tap.
- **"How many calories in this?"** after several dishes were added in one turn answers for those dishes together. When
  there is no recent change, it answers for the whole order.
- **Sessions with declared restrictions are fully deterministic.** In the enhanced profile they are not reworded,
  which is safer but plainer.

## 8. Final verification pass (2026-12-13)

Commits on top of the first hand-off (local, not pushed): f12dd7b (baseline), 43dd926 (fresh set, committed before
its first run, and eval tooling), 3834c91, f015b11, 3cce8c5 and 11e0a53 (fixes). Candidate image
`dineflow-dietfinal-dineflow:latest` **cec6f27d0a67**; its backend files are byte-identical to 11e0a53.

### Genuine errors and evaluation discrepancies

On the held-out set, under the original strict scoring, 2 steps remain "wrong carts". Both are discrepancies in the
expectations, not errors:
- **t-01:** the same notes in a different order.
- **t-03:** garlic can be removed from that dish, so the expected `ask:no_garlic` should be `no_garlic`. The reply
  must still say "I've asked the kitchen" and never "now has".

The corrections are recorded with their reasons in `scripts/eval/dietary-heldout-adjudication.json`. The held-out
file itself is unchanged. These genuine errors were fixed:

| Found by | Error | Also in f479c6a |
|---|---|---|
| held-out p-04 | "Two masala dosa for me" read as a recommendation without the semantic layer | yes |
| fresh p-04 | "make it extra spicy too" dropped the line's other note | yes |
| fresh c-03 | "Okay, one masala chai then" asked or failed instead of adding | yes |
| fresh a-04 | the Hindi conflict reply contained English text | – |
| live TE2 | "రెండు రవ్వ దోస" (two) committed as 1 when the model's action said 1 (`model_corroborated`) | **yes** |
| live HI2 | after a model-committed order, "इसमें कितनी कैलोरी है?" answered for the last dish only: the turn's memory was never saved | yes |
| live ML3, TA2 | "per 2 pieces" serving sizes read as dish counts, so the translation fell back to English | – |
| live TA3 | a Tamil total-calorie question got the model's own "I don't have the calorie information", which is false; with an empty rendering it got a generic reply | yes |
| live ML1 | "ഓർഡർ ചെയ്യൂ" (order it) read as a greeting | yes |
| live TE2 (run 2) | a tentative read-back offered 1 × Rava Dosa for "two" | yes |
| live ML (run 1) | the Malayalam allergy acknowledgement left out "peanut" | – |

### Scores

| Set | Scoring | Steps | Wrong carts | Immediate | Fabrications / unsafe / interruptions / unnecessary clarifications |
|---|---|---|---|---|---|
| Held-out, first run | original | 76/85 | 5 | 26/31 (83.9%) | 0 / 0 / 0 / – |
| Held-out, final (both harnesses) | original strict | 83/85 | 2 (both discrepancies) | 29/31 (93.5%) | 0 / 0 / 0 / 0 |
| Held-out, final (both harnesses) | corrected | 85/85 | 0 | 31/31 (100%) | 0 / 0 / 0 / 0 |
| Fresh `dietary-fresh-final.json` (sha256 `758ab1b0…`), **first run** (production) | notes as sets | 48/51 | 2 | 27/29 (93.1%) | 0 / 0 / 0 / 0 |
| Fresh, final (both harnesses) | notes as sets | 50/51 | 0 | 29/29 (100%) | 0 / 0 / 0 / 0 |

On the fresh set the one remaining failure is a-04, an error in my expectation: the reply correctly declines a dish
whose cashews cannot be left out and offers Paneer Tikka.

### Multilingual acknowledgements

The 8 cloud-assisted languages now check every translation of a dietary reply. The allergen or restriction, the
preparation, the kcal and gram amounts, the demonstration-estimate disclosure and the kitchen verification must all
survive in both the text and its back-translation (`diet_localize.py`). A rendering that drops one is retried, then
replaced by English.

Allergy acknowledgements, reminders and the disclosure come from validated per-language templates
(`multilingual.DIET_TEMPLATES`), with no model call. The Tamil disclosure is now "டெமோவுக்கான தோராய மதிப்பீடுகள்".
Telugu "మసాలా దోస", "రవ్వ దోస" and "సాదా దోస" are aliases. A bare "దోస" is not, because it is the prefix of దోసకాయ
(cucumber).

### Ordinary ordering

There are 154 dialogue steps: held-out 84, v2 53 and release-final 17. Compared with f479c6a in both harnesses, they
show:
- 0 cart, 0 reply and 0 clarification differences;
- 0 new dietary words.

Latency, measured with nothing else of mine running:
- release: p50 9.3 → 10.1 ms;
- production: p50 10.0 → 10.8 ms.

An ordinary order still makes no extra model call. A templated acknowledgement makes one call fewer.

### Tests

| | f479c6a | final 11e0a53 |
|---|---|---|
| pytest, release harness | 1,319 passed | 1,409 passed |
| pytest, production harness | 5 failed, 1,314 passed | 4 failed, 1,405 passed |

The 4 production failures are the same tests on both trees, with identical first assertions: unchanged baseline.

Confirmation interruption and spoken-confirmation tests, run 3 times in the production harness:
- f479c6a: 1 failed, 70 passed each time (Kannada "ನಿಲ್ಲಿಸಿ");
- branch: 71/71 each time.

Other checks on the keyless stack (`-p dineflow-dietfinal`, :3191, image cec6f27d0a67):
- **Playwright:** 42 passed, 3 skipped.
- **Smoke with restart:** passed (DF-0007).
- **Database:** integrity ok, no foreign-key violations.
- **Rollback on a copy:**
  1. `down` refused while DF-0005 had an allergy check.
  2. After that order was completed, `down` set 1 note aside.
  3. f479c6a initialised the copy and rendered all 7 orders.
  4. `up` restored the note.

### Live Sarvam

Isolated stack `-p dineflow-dietfinal-enh`, :3192, cap ₹10.

| Run | Image | Result |
|---|---|---|
| 1 | 3834c91 | 12/18 |
| 2 | f015b11 | 18/21. The dropped-count, memory and serving-size fixes held live. Bulbul v3 shubh playback in ml, ta and te had the correct language headers; synthesized audio 3/3 |
| 3 | 3cce8c5 | Sarvam was unreachable for most of the run (network errors), so every cloud turn degraded to local-only. Rerun of the affected scenarios: 9/11 |
| 4 | 11e0a53 | ML1, TA1, TA3 and TE4 pass. TE2 was a correct-count read-back question (see §7) |

Since the fixes, every live order has had the right dish and count, every allergy line has carried its kitchen check,
and every reply has kept its disclosure. EN1 checks the kitchen ticket:
1. NEW → ACCEPTED is allowed.
2. PREPARING is refused with HTTP 409 and an allergy message.
3. After VERIFIED, PREPARING is allowed.

This pass spent **₹6.55**: chat ₹3.90, TTS ₹2.54, STT ₹0.11.

### Budget

The 3050 counter is ₹41.40 (read only; unchanged). Spend outside that counter is ₹6.15 + ₹2.10 + ₹6.55 = ₹14.80. The
December ledger is therefore **₹56.20 of ₹350**.

Recommended 3050 cap if the branch is deployed this month:
- floor(350 − 14.80) = **`SARVAM_MONTHLY_BUDGET_RUPEES=335`**;
- recompute immediately before deploying if anything else is spent;
- do not reset the counter.
