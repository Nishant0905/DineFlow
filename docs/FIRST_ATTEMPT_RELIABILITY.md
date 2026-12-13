# First-attempt reliability fix (after 7ff5d40)

A targeted fix for three failures the owner found in manual microphone testing of the deployed finale release
(7ff5d40 on 3050). Development is otherwise frozen. Branch `fix/first-attempt-reliability`, from 7ff5d40. **Not
deployed:** 3050 still runs the 7ff5d40 image until the owner approves a rebuild.

## Evidence

The 3050 Intelligence Inspector still held the owner's session (table 4, 19 turns). Every failing turn was
replayed offline from the same transcript and the same starting cart, in throwaway `--network none` containers of
the 3050 image (so the semantic meaning layer is the deployed one), with Sarvam readings scripted through a mock
transport. No paid calls were made.

| Reported | Inspector record (3050) | Offline replay of 7ff5d40 |
| --- | --- | --- |
| "Add one Masala Dosa, one Medu Vada, one Chicken Biryani and actually make it two Chicken Biryani and one Kesari Bath." (empty cart) | `dialogue_planner`, no committed change, "That dish isn't in your current order." | Same reply, every time, keyless and enhanced-fallback |
| "ഒരു ഒരു paneer ടിക്ക കുറക്ക്." | Rendering rejected, `grounded_parser` resolved **Paneer Butter Masala**, "പനീർ ബട്ടർ മസാല മാറ്റട്ടെയോ?" | Same: "Shall I remove Paneer Butter Masala?" |
| "1 पनीर butter मसाला निकाल दो।" | Model-first, advisory REMOVE, outcome UNKNOWN, "आप क्या ऑर्डर करना चाहेंगे? पनीर बटर मसाला, बटर नान या मसाला डोसा।" | Same reply on the enhanced path |

Two facts in the session matter:

- **Paneer Tikka was never in the cart** (Chicken Tikka, Paneer Butter Masala ×2, Butter Naan, Masala Dosa). The
  correct answer to "reduce one paneer tikka" was "Paneer Tikka isn't in your order", never an offer to remove
  Paneer Butter Masala. The earlier turn "ഒരു പനീർ ടിക്ക കുറയ്ക്ക്." was even answered "shall I add one more
  paneer tikka?": its rendering "Reduce one Paneer Tikka." was read as an absolute quantity.
- **The "repeats" were not the same words.** Each retry was a different transcript from speech recognition
  ("…निकाल दो" then "…मसालों को हटा दो"). Identical transcripts from identical starting states gave identical results
  in every replay: 37 cases × 3 independent sessions × 3 paths, 100% consistent. The engine is deterministic. A retry
  "worked" when the new wording avoided the bug. The live model may still vary between calls; that was not measured
  (no paid calls).

## Root causes

1. **Corrections were applied against the original cart, not the evolving plan.** In "…actually make it two Chicken
   Biryani and one Kesari Bath" the correction is a "set" clause. Chicken Biryani was in the plan and was revised to
   2. Kesari Bath was in neither the plan nor the cart, so it became `set kesari-bath = 1`, an absolute change to a
   line that did not exist. The transaction raised `missing_line` and rolled the whole request back. Execution
   already re-reads the cart per operation inside the savepoint; the defect was in planning.
2. **Code-mixed dish names were not grounded.** Menu aliases are single-script (`paneer tikka`, `പനീർ ടിക്ക`,
   `पनीर बटर मसाला`). `paneer ടിക്ക` and `पनीर butter मसाला` matched only the generic word "paneer" (Paneer Tikka or
   Paneer Butter Masala). The word that tells them apart was discarded, and cart narrowing picked the paneer dish
   that happened to be ordered. The same gap made `verify_gloss` reject correct renderings, so those turns became
   tentative (ask, never change). That is the needless read-backs, and case 3's question on the enhanced path.
3. **Reductions were absolute or unknown.** "Reduce"/"घटा दो"/"ಕಡಿಮೆ ಮಾಡಿ" were set-cues ("reduce one coffee" set the
   coffee to 1). Malayalam, Tamil and Telugu reduction verbs were in no vocabulary. Their number words were not
   local quantities either: `ഒരു` was not "one" to the local parser. On the enhanced path a Tamil "reduce one coffee"
   set 3 coffees to 1.
4. **Unfollowable corrections were executed uncorrected.** When the planner could not follow a correction ("…,
   actually no, keep it"), it deferred to the simple parser. That parser cannot see corrections and removed the
   dish.
5. Smaller: "make the X N" was not a set-cue; "sorry, I meant chicken biryani" replaced the most recent dish (a lime
   soda) instead of the planned biryani; a negated removal ("don't remove the masala dosa") was answered "Shall I
   take it off?".

Not causes, by the evidence: speech recognition (the transcripts were faithful), session initialization, stale cart
reads, race conditions, provider rate limits (none in the session), language routing.

## Changes

| Where | Change |
| --- | --- |
| `dialogue.Planner.revise` | A dish named in a correction that is neither planned nor in the cart is **added** with that count (from nothing, a total of N is +N). A dish already in the cart keeps the absolute meaning. "I meant X" corrects the planned dish of the same kind (biryani, dosa, paneer…), else the last one. |
| `dialogue.interpret`, `Planner.retain` | "Actually no, keep it" withdraws the planned change to that dish. A counted reduction is a relative removal; "reduce … to N" stays absolute; no count asks how many. |
| `dialogue.handle` | A self-corrected request the planner cannot follow is **never** handed to the simple parser. Nothing changes and the customer is asked to restate it (`correction_unclear`). |
| `understanding.matches` | Code-mixed aliases: each multi-word dish name, word by word, in Latin or native script, built from the menu's own aliases (exact, not fuzzy), used only when a transcript mixes scripts. A generic word beside a word that only some of its dishes contain is narrowed to those dishes **before** any cart narrowing. A neighbouring number, command word or another dish's name never narrows. |
| `understanding.QUANTITIES` | Native-script number words of the registry languages (from `multilingual.NUMBER_WORDS`), so `ഒരു`, `இரண்டு`, `మూడు` are counts. Romanised forms stay out. |
| `multilingual.dishes_in` | Code-mixed names, so `verify_gloss` accepts a faithful rendering of "chicken டிக்கா …". |
| `language.py` (vocabulary) | Reduction verbs (en/hi/kn/ml/ta/te) as `reduce` and `qty_fewer` cues; ml/ta/te take-off verbs as whole words; generic dosa/biryani/paneer/chicken/tikka in ml/ta/te; `keep_line`; "make the/my" set-cue. New replies `missing_named`, `kept_named`, `correction_unclear` (en/hi/kn written; cloud languages localized as usual). |
| `conversation.use_insight` | If the customer named a dish in full and the model read only other dishes, the model's dish (or one sharing a word with it) is never offered or read back. The local pipeline answers for the dish actually named. |
| `conversation` / `dialogue.commit` | "X isn't in your current order" names the dish. "Don't remove X" keeps X and says so. |
| `main.respond` | Text in a cloud-assisted language that is not usable right now (no key, budget reached, provider paused after a rate limit) gets the existing "I can't understand {language} right now" reply, as when the model call itself fails. Before, it went to the English parser, which acted on "இட்லி" but not on "இரண்டு இட்லி" only by accident of known words. ml/ta/te are documented "unsupported offline". |

Unchanged: confirmation and cancellation paths and thresholds, `dialogue.commit`'s whole-plan savepoint and
validation, the cart-version check on model readings, models, languages, UI, voices, budget, the Inspector.

**Recovery before commit (requirement 5):** no extra model call was added. The existing bounded recovery already
runs before anything commits: the model's reading must be corroborated by the customer's own words. Otherwise the
deterministic planner reads the same words inside a savepoint and is kept only if it moves the same dishes the same
way. Otherwise the change is read back. The failures above were in that deterministic reading, so fixing it fixes the
recovery. A committed operation is never retried.

## Results

`scripts/reliability-eval.py`, offline in the 3050 image. Every case starts a new session with a seeded cart and
checks the **persisted** cart. The 31 holdout cases were written before any code change and are not used in tests.
"Enhanced" is the 3050 configuration (11 languages) with the model reading scripted per case. Some readings are wrong
on purpose (a namesake dish; an absolute op for a reduction). "Fallback" is the same with every chat call failing
(HTTP 429/503 alternately). First attempt only: a success after repeating does not count.

| Path | Set | 7ff5d40 first-attempt | After | Wrong cart changes before → after | Needless questions | Wrong dish offered |
| --- | --- | --- | --- | --- | --- | --- |
| Enhanced (3050) | Reported (6) | 3/6 | **6/6** | 0 → 0 | 2 → 0 | 1 → 0 |
| Enhanced (3050) | Holdout (31) | 23/31 | **31/31** | 2 → **0** | 5 → 0 | 1 → 0 |
| Local, keyless | en/hi/kn (26) | 17/26 | **26/26** | 4 → **0** | 1 → 0 | 0 → 0 |
| Fallback (provider failing) | en/hi/kn (26) | 17/26 | **26/26** | 4 → **0** | 1 → 0 | 0 → 0 |
| Local / fallback | ml/ta/te (11) | 3/11 (7 needless questions, 1 wrong dish offered) | 3/11 (8 say the language needs the cloud) | 0 → 0 | 7 → 0 | 1 → 0 |

Self-corrections: 7/12 → 12/12 local, 11/12 → 12/12 enhanced. Repeat consistency 100% before and after, every path.

Regression and release checks on this branch:

- Backend pytest: **1011 passed** (979 existing + 32 in `test_first_attempt_reliability.py`).
- `scripts/quantity-eval.py`: unchanged, 23/23 + 2/2 on both paths.
- Frontend build: passed.
- Playwright against an isolated keyless + demo stack (`-p dineflow-reliability`, port 3141): **37 passed, 3 skipped**
  (the audio-fixture tests).
- `scripts/smoke-test.sh --restart`: passed.
- The reported English and Hindi transcripts through the HTTP API on that stack: correct persisted carts.
- Matching costs 0.4–0.5 ms per call on code-mixed text; single-script text is unchanged.

## Remaining limitations

- Live Sarvam behaviour was not measured (no paid calls). The model's reading can still differ between calls. These
  changes make the deterministic checks accept a correct reading and refuse a wrong one, but cannot make the model
  consistent.
- Native-language vocabulary (reduction and take-off verbs, generic dish words, the Hindi/Kannada replies) was
  written by the developer and needs native-speaker review, as for the rest of the lexicon.
- Malayalam, Tamil and Telugu remain cloud-only. During a provider pause they now say so instead of guessing.
- In a correction, "make it N X" for a dish already in the cart means its total is N. "Add one masala dosa, actually
  make it three masala dosas" with one already ordered adds three (four in total).
- Physical microphone and played speech were not re-tested: that needs a human check on the rebuilt stack.

## Live Sarvam check (2026-12-12, isolated stack, ₹0.43 of a ₹1 cap)

Text-only, 14 cases on `-p dineflow-livecheck` (port 3142, enhanced, 11 languages, spoken confirmation, cap ₹1),
persisted carts read back. 93191d1 passed 12/14. All three reported failures passed on empty and populated carts;
Paneer Tikka was never replaced by Paneer Butter Masala; 3 − 1 = 2 for "reduce one" (en, hi, ml).

**Two wrong cart changes, so 93191d1 was not deployed:**

| Said | Live result (93191d1) | Cause |
| --- | --- | --- |
| "Add two filter coffees and one idli, actually just one coffee." | 2 coffees added | The model read "add two coffees and one idli" and ignored the correction. Every dish and number of that reading is in the words, so corroboration committed it before the planner ran. |
| "Add two idlis and remove the medu vada, actually no, keep it." | Medu vada removed | Same: the model dropped "keep it". |

The same model-first shortcut is in 7ff5d40 (3050). Offline, 7ff5d40 also gets "keep it" wrong without the model:
"Remove the masala dosa, actually no, keep it" empties both dosas.

Follow-up fixes (the commit after 93191d1, offline-tested only):

- In English, Hindi and Kannada (languages the local planner reads), a turn with a self-correction is decided by the
  deterministic planner, never by corroborating the model's reading.
- "No, keep the vada" (keep + a dish) withdraws the removal. 93191d1 had regressed this.
- "One paneer tikka less" (the model's rendering of "… കുറയ്ക്ക്") is a reduction. Before, it was read as "set to 1",
  which for an absent dish offered to add one. "Less spicy" is unaffected.

Also seen live, not fixed (no cart effect): with natural replies on, the reworded English confirmation for case 1
said "added two masala dosas" while one was added and the cart showed one. The rewording check accepted "two" because
it appears in the facts (two biryanis).

## Deploy and rollback

Rebuilding 3050 needs the owner's approval. Rollback points made before any rebuild: image tag
`dineflow-enhanced-dineflow:finale-7ff5d40` (= `4a867f55aed1`, the image 3050 runs now) and git tag
`stable/3050-running-7ff5d40`. There is no schema change.

To return 3050 to the current release after a rebuild:

```sh
cd ~/WisprXscalar && git switch --detach stable/3050-running-7ff5d40
docker tag dineflow-enhanced-dineflow:finale-7ff5d40 dineflow-enhanced-dineflow:latest
DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=204 \
DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN \
docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --no-build --force-recreate
```

Data restore, if ever needed, is unchanged (docs/FINALE_DEMO.md "Rollback"). Take a fresh DB copy first.
