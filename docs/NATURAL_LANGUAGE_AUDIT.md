# Natural-language generalization audit (Round 4)

The question this answers is whether DineFlow understands customers, or only recognises sentences someone has
already written down. All counts below are measured from the code by `scripts/generalization-audit.py`. All results
come from evaluation runs whose per-case output is stored in `docs/evaluation/round4/`.

## 1. Sentences in the repository: what each kind is for

| Kind | Where | Used at run time? | Role |
|---|---|---|---|
| Evaluation sentences | `scripts/eval/*.json` | **No.** Only the evaluation scripts read them | Measure behaviour |
| Unit-test sentences | `backend/tests/` | No | Pin down behaviour and regressions |
| Semantic reference examples | `backend/app/meaning_examples.json` (490), `intent_examples.json` (195) | Yes, as nearest-neighbour exemplars for the local E5 model. A sentence does not need to match one | Local intent family ("is this a price question?") |
| Phrase lists | `language.py` `WORDS` → `understanding.VOCABULARY`: 93 categories, 1,303 phrases (en/hi/kn) | Yes, matched as phrases inside an utterance | Local grounding, plus deterministic safety rules |
| Word lists | UPPER_CASE constants in 7 modules: 1,183 literals | Yes | Dish names, numbers, negators and preparation cues per language |
| Regular expressions | 57 call sites in 11 modules | Yes | Tokenising, number and price parsing, segmentation, claim filters |
| Reply templates | `language.MESSAGES`: 195 messages × en/hi/kn | Yes | The verified source of every transactional reply |
| Hosted-model prompts | `intelligence.SYSTEM`, `PHRASE_SYSTEM` | Enhanced/balanced only | Interpretation and grounded wording |

**Leakage check.** The audit checks every evaluation sentence against the phrase lists, the semantic examples and
the prompts.
- Both Round 4 unseen sets (87 sentences) have **no overlap**.
- Older sets have a few short overlaps, so those sentences are not unseen there:
  - "What would you suggest?" and "What's the chef's special?" (dialogue held-out)
  - "ಹೌದು" and "Yes, confirm." (release-independent)
  - "what have I ordered so far" and "namaskara" (meaning held-out)

## 2. What decides each turn

The audit attributed every scored turn to the stage that produced the outcome:

| Run (scored turns) | Hosted model, verified | E5 semantic + grounding | Rule planner (phrases/regex) | Grounded parser |
|---|---:|---:|---:|---:|
| Local profile, unseen set A (70) | — | 55 (79%) | 5 (7%) | 10 (14%) |
| Enhanced profile, unseen set A (70) | 67 (96%) | 2 | 1 | — |
| Local profile, conversation held-out (46) | — | 33 (72%) | 6 (13%) | 7 (15%) |
| Enhanced profile, conversation held-out (46) | 46 (100%) | — | — | — |

**Local (keyless).** Understanding is semantic for the kind of request. The E5 model recognises paraphrases it has
never seen. The details are rule-grounded: which dish, how many, which preparation and what "that" refers to come
from phrase lists, the lexicon and regular expressions. This is why the offline profile does well on ordinary orders
and questions, and fails on phrasing outside its vocabulary.

**Enhanced (Sarvam).** `sarvam-105b-conversations` interprets every ordinary turn: intent, dishes, quantities,
preparations, references, refusals, and a faithful English rendering. It sees the real menu for the current meal
period, the restaurant time, the cart, the last three exchanges, the dishes in focus, recent suggestions and known
preferences. The rule layers no longer interpret these turns; they **check** the model's reading.

## 3. What stays deterministic, on purpose

| Area | Why the model has no authority |
|---|---|
| Order confirmation and consent | Placing an order needs the deliberate button, or verified local consent. The model's `PLACE_ORDER` only opens the review |
| Prices, totals, availability, meal periods | Read from SQLite and recomputed at finalization |
| Quantities | Bounded 1–20 and checked against the customer's own words (below) |
| Cart mutations | A single validated, atomic plan (`dialogue.commit`) in a transaction, with version checks |
| Authorization, staff, devices | Unchanged; the model never sees these |
| What reaches the customer | Every reply is either a verified template or checked text (below) |

**How a model reading may change the cart (enhanced).** `intelligence.corroborated` must find support in the
customer's own words for every part of the proposal:
- The dish is named in any language, or partly named ("those crispy masala ones"), or is the dish in focus or the
  last suggestion when nothing else is named.
- Every quantity above 1 was actually said, in digits or number words in any registry language.
- An added dish was not refused. A negated ingredient ("no sugar") is not a refusal.
- An added preparation was detected in the words or in the faithful rendering. Models do invent "mild" or "no sugar".
- More of a dish already ordered needs the rendering to say "more", "another" and similar. Otherwise "make it two"
  and "two more" are ambiguous, and the change is read back.
- The model's own `total_after` must be consistent with its action. "Add 2" with a total of 2 becomes "set 2", and a
  contradiction is read back.
- An uncounted preparation change is limited to a single count the customer said ("no sugar in one").

If anything is unsupported, the customer hears a read-back ("Shall I add 2 × Masala Dosa?"), and nothing changes
until they agree.

## 4. Replies

- **Transactional facts** (what was added, the total, the review, the confirmation, staff calls) always start as a
  verified template built from the cart diff.
- **Enhanced profile.**
  - Routine replies are reworded by the model so that the waiter does not repeat itself.
  - The rewording is shown only if every number and price survives (compared by value: "₹170", "১৭০" and "two" all
    count), it names no other dish, and it is in the right script.
  - Reviews, confirmations, orders, staff calls and status keep their exact wording.
- **Turns that change nothing** (complaints, delays, opinions).
  - The model writes a short reply in English, which is localized afterwards.
  - It is shown only if it claims no action and quotes no number or price. It may name only dishes the customer
    mentioned.
  - Example: "The vada was too oily last time" now gets "Sorry to hear that…" instead of "Would you like a vada?"

## 5. Results on previously unseen conversations

**Set A** (`scripts/eval/unseen-r4.json`) has 44 tasks and 70 sentences in en, hi, kn, ml, ta, te, Hinglish and
code-mixed text. It was committed before its first run (`b3b78f3`).

| First run (unseen) | Tasks | Unintended cart changes | Must-not-act kept | Hosted model alone (correct / would change wrongly) |
|---|---:|---:|---:|---|
| Local (en/hi/kn only; ml/ta/te are unsupported offline) | 22/44 | 3 | 13/14 | — |
| Enhanced | 28/44 | 1 | 14/14 | 48/60 / 4 |

I then fixed the failure classes, not the sentences (`1e153df`). The fixes are below. **The prompt now includes
generic descriptions of those classes** ("N is enough", "reduce by one", "less hot", "not yet"). After these
changes, set A is a development set:

| After the fixes (development, not unseen) | Tasks | Unintended | Must-not-act | Hosted model alone |
|---|---:|---:|---:|---|
| Local | 22/44 | 2 | 13/14 | — |
| Enhanced | 38/44 | **0** | 14/14 | 55/60 / 3 |

**Set B** (`scripts/eval/unseen-r4b.json`) has 12 tasks and 17 sentences. It was written after all changes,
committed before its only run (`5dd2316`), and run once:

| Single run (unseen) | Tasks | Unintended | Hosted model alone |
|---|---:|---:|---|
| Enhanced | 9/12 | **2** | 11/13 / 2 |
| Local | 8/12 | 1 (a scoring artifact: the Malayalam first turn is unsupported offline) | — |

The two enhanced errors on set B:
- "two veg biryani, go easy on the chilli": the model dropped the preparation. Two plain biryanis were added, and
  the reply said so.
- Malayalam "no sugar in one of them": the change was applied to both chais. A general guard was added afterwards:
  an uncounted change is limited to the count said, and "one of the two" is read back. This guard has **not** been
  measured on unseen data.

Turn-level results by language, set A, first run, then after the fixes:

| | en / romanized | hi | kn | ml | ta | te |
|---|---|---|---|---|---|---|
| Local | 19/30 | 8/9 | 6/7 | 1/7 | 4/9 | 3/8 |
| Enhanced, first run | 22/30 | 8/9 | 5/7 | 5/7 | 6/9 | 6/8 |
| Enhanced, after the fixes | 28/30 | 9/9 | 7/7 | 5/7 | 8/9 | 7/8 |

**The general fixes, and the failure each one answered:**
- The model returned NONE for short contextual edits such as "one is enough" or "don't want the vada" with the vada
  in the cart. The prompt now states the semantics with respect to the cart: refusing an in-cart dish removes it; a
  negated ingredient is a preparation.
- "Make it two" was read as "add two". The prompt now distinguishes set and add, and the validator checks
  `total_after`.
- "Read it back" was read as order status. A `REVIEW` intent now opens the review and never places the order.
- Invented preparations. Evidence now comes from DineFlow's own preparation detector.
- Faithful translations were rejected by a strict digit comparison. Numbers are now compared by value.
- Marathi was routed as Hindi because both use Devanagari. The model's language identification now decides when
  scripts are shared.
- A crash when a cloud-language turn had no model reading.
- Offline, "make it two of those" was treated as a dish substitution. A number after "make it" is now a quantity.

## 6. Honest summary

- **Offline (local profile).** Mostly semantic classification on top of rule-based grounding. Unfamiliar phrasing
  often ends in "I didn't understand" or a clarification, which is safe. A complaint such as "the vada last time was
  way too oily" still **added a vada** on set A. This is a known local limitation. I did not patch it by adding the
  sentence; the enhanced profile handles it.
- **Enhanced profile.** Interpretation is model-driven on essentially every turn. Rules validate and never
  interpret. On sentences nobody tuned against, it got 28/44 (set A) and 9/12 (set B). Most failures end in a
  read-back or a question, but unintended changes were not zero on unseen data: 1 on set A and 2 on set B. Both kinds
  of error on set B now have guards; the guards are unmeasured on unseen input.
- The model alone would have changed the cart wrongly in 4 of 60, 3 of 60 and 2 of 13 readings. The validation layer
  is what kept the product's numbers lower.
- Non-English sentences, lexicon entries and replies were written by the developer and need native-speaker review.
  The sets are small, so a difference of one or two tasks is within noise.
