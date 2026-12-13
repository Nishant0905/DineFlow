# Hackathon evaluation: criteria, evidence and weaknesses

Finale preparation, 12 December 2026, branch `feature/finale-optimization` (from stable `30598c7`). Each criterion
is mapped to the code that implements it, the automated tests that check it, a workflow you can demonstrate, and the
weaknesses that remain. Nothing here is a projection. Every number comes from a run listed in
[Evidence](#evidence).

Related: [TECHNICAL_CONTRIBUTIONS.md](TECHNICAL_CONTRIBUTIONS.md) (engineering handoff),
[INTELLIGENCE_INSPECTOR.md](INTELLIGENCE_INSPECTOR.md), [FINALE_DEMO.md](FINALE_DEMO.md) (demo, launch, rollback).

## Round 1

### Build depth beyond APIs (50%)

Sarvam supplies optional speech recognition (Saarika), the Bulbul v3 voice and an advisory reading of
cloud-assisted languages. Everything that decides what happens to a cart or an order is DineFlow code. The model
is never asked to.

| Capability | Where | Tests |
| --- | --- | --- |
| Grounded parser (dish matching, quantities, preparations, negation) | `backend/app/understanding.py` | `test_conversation.py`, `test_dialogue.py` |
| Multi-clause dialogue planner with atomic compound commits (SAVEPOINT) | `backend/app/dialogue.py`, `conversation.py` | `test_dialogue.py`, `test_quantity_semantics.py` |
| Relative vs absolute quantity semantics on the live cart | `dialogue.py`, `intelligence.settle_quantities` | `test_quantity_semantics.py` (26) |
| Session memory and contextual references ("another one of those"), 15-minute TTL | `backend/app/memory.py` | `test_dialogue.py`, `test_round4_conversation.py` |
| Local semantic intent layer (ONNX multilingual encoder) | `backend/app/meaning.py` | `test_meaning.py` |
| Recommendation engine: budget, diet, meal period, party, history | `recommend.py`, `advice.py`, `clock.py` | `test_recommendations.py` (25) |
| Validation of every model reading before use (schema, menu, quantity, gloss check) | `intelligence.validate`, `verify_gloss`, `localized_faithfully` | `test_intelligence.py` (54) |
| Finalization: reviewed cart version, menu re-check, `UNIQUE(session_id, cart_version)` | `ordering.finalize`, `review_cart` | `test_api.py`, `test_truthful_actions.py` |
| Spoken-consent verifier (CTC), one-voice check, HMAC receipts | `consent_verifier.py`, `overlap.py`, `consent.py` | `test_consent_verifier.py`, `test_overlap.py`, `test_spoken_confirmation.py` |
| Language routing across 11 languages with native and cloud tiers | `languages.py`, `locale.py`, `main.respond` | `test_native_responses.py`, `test_round5.py` |
| Budgeted Sarvam client with fallbacks | `sarvam.py` (`Budget`, `CloudUnavailable`) | `test_sarvam.py`, `test_finale_fallbacks.py` |
| **New:** Intelligence Inspector (per-turn execution record) | `inspector.py`, `frontend/src/Inspector.tsx` | `test_inspector.py` (15), `inspector.spec.ts` |

**Demonstrate:** open `/inspect` next to the customer screen and say "remove one coffee and add one plain dosa".
The inspector shows the plan (REMOVE relative −1, ADD relative +1), "No problem raised", the committed diff read
back from SQLite, and a local route that took 6–11 ms.

**Weaknesses:** the parser and planner are rule- and vocabulary-heavy (see `scripts/generalization-audit.py`).
Phrasings outside the vocabulary fall back to a question, or to the model in the enhanced profile. The semantic
layer is small and English-centred.

### Live reliability during off-script testing (20%)

| Capability | Where | Tests |
| --- | --- | --- |
| Truthful acknowledgements (a reply says "added" only after the commit) | `conversation.py`, `language.py` | `test_truthful_actions.py` (30) |
| Read-back instead of guessing (misheard audio, uncorroborated model edits) | `understanding.doubtful_request`, `main.respond` (tentative SAVEPOINT) | `test_hybrid_routing.py`, `test_intelligence.py` |
| Sarvam timeout, 429, 5xx, rejected key or exhausted budget → truthful local fallback | `sarvam.py`, `main.advised_turn` | `test_sarvam.py`, **`test_finale_fallbacks.py`** |
| Idempotent requests (`request_id`) and orders | `main.respond`, `ordering.finalize` | `test_finale_fallbacks.py`, `test_conversation.py` |
| Restart keeps carts, holds and orders | SQLite with WAL | `test_dispatch_hold.py`, `test_finale_fallbacks.py`, Compose smoke |

**Off-script audit (new, this round):** see [Off-script generalization audit](#off-script-generalization-audit).

**Weaknesses:** at a scripted pace Sarvam returns HTTP 429, and cloud-assisted languages are unusable for a few
seconds at a time (measured below). The product says so truthfully, but mentors firing many Tamil, Telugu or
Malayalam turns in quick succession will see "I can't understand Tamil right now".

### Voice-first flow (15%)

The full journey works by voice: discover, recommend, add, remove, change quantity, customize, review, authorize,
call staff, ask order status. Touch controls remain as a fallback: the cart stepper and the review buttons.

- Speech: local Whisper (English), IndicConformer (Hindi, Kannada), optional Saarika. `speech.py`, `indic.py`, `sarvam.py`.
- Voice replies: Bulbul v3 `shubh` for every language in the enhanced profile; Piper Alba locally. `synthesis.py`, `sarvam.py`.
- Authorization by voice: available **only** with `SPOKEN_CONFIRMATION=spoken`. `/api/v1/capabilities` reports it
  as `production_safe: false` (docs/SPOKEN_CONFIRMATION.md). The default is the deliberate "Yes, confirm" tap.
- Tests: `voice.spec.ts` (MediaRecorder → real Whisper, run with the existing synthetic fixture),
  `consent.spec.ts` (spoken mode only), `test_spoken_confirmation.py`, `test_dispatch_hold.py`.

**Weaknesses:** physical microphones, room acoustics and played speech still need a human check. The automated
audio tests use synthetic fixtures.

### User fit for voice (15%)

- Hands busy, menu unfamiliar, mixed language: a table speaks Kannada, Hindi or code-mixed English and gets
  replies in the same language.
- Group orders and budgets ("there are four of us…", "under 100 rupees") and staff calls that are linked to the
  table.
- Dietary questions get only recorded ingredients and allergens plus a staff referral. **New this round:** Jain,
  vegan, nut and calorie questions were previously sometimes answered with an offer.

**Weaknesses:** no noise suppression (out of scope). Complaints are not routed to staff automatically ("the coffee
was cold" gets "I didn't understand"; the customer must say "call staff").

## Round 2 (top 15)

| Criterion | What we can show | Honest limits |
| --- | --- | --- |
| Problem and market | Ordering by voice in the customer's own language at the table: no app install, no waiting for a server, staff freed for service | No paid pilot. The market sizing is not ours to claim. |
| Competitive edge and adoption | Works keyless and offline (en/hi/kn); Sarvam is optional and budget-capped; drops into a restaurant's existing menu data; kitchen, admin and device modes exist | A single-restaurant prototype. No POS integrations. |
| Technical depth | Deterministic transaction engine, consent verification, 979 backend tests, inspector evidence per turn | The rules need vocabulary upkeep. Regional entries need native-speaker review. |
| Risks and challenges | Spoken-only confirmation is not production-safe (1 of 338 overlapping-speaker clips was authorized in the held-out gate); cloud-language dependence on Sarvam (429s); acoustic variance | Each risk has a mitigation: button default, truthful fallback, read-backs |

## Off-script generalization audit

**Set:** `scripts/eval/offscript-finale.json`, 55 cases and 107 turns across English, Hindi, Kannada, Malayalam,
Tamil and Telugu. It covers imperfect grammar, code-mixing, indirect requests, compound add/remove, relative and
absolute quantities, contextual references, budgets and budget changes, group orders, dietary questions, an
unavailable dish, supported and unsupported preparations, negation, a complaint, clearing, review, confirmation,
cancellation, staff calls, order status and language switching. It was written after the code freeze. Its sentences
are not in production vocabulary, examples or prompts: the runner checks this and lists overlaps. The overlaps are
setup commands such as "confirm my order" plus two scored turns, `en-review-1` and `kn-review-1`, whose wording
exists in the vocabulary. Those two are not "unseen".

**Scoring:** persisted state read back over HTTP after every turn (cart lines, review flag, order rows, table-linked
staff requests), not reply wording. The exception is `reply_any` on the two dietary cases. With the inspector
enabled, every successful turn was also checked against the inspector's recorded diff: **0 mismatches in 236
turns**.

**Runner:** `python3 scripts/offscript-audit.py --url <disposable instance> [--skip-cloud | --cloud-only --pace 5]`.

| Run | Profile | Result | Notes |
| --- | --- | --- | --- |
| 1 | keyless (en/hi/kn) | **27/39** | Before fixes. One HTTP 500 (below). |
| 2 | keyless (en/hi/kn) | **35/39** | After the fixes in this round. Cases fixed after being seen are no longer "unseen". |
| 3 | enhanced, unpaced | 39/55 | All 16 cloud-language cases failed with Sarvam `rate_limited` (HTTP 429); the reply was truthful and nothing was committed |
| 4 | enhanced, cloud-only, 5 s pace | **13/16** | Tamil 6/6, Malayalam 4/5, Telugu 3/5 |

Native-language cases in run 3 (enhanced): English 25/26, Hindi 7/7, Kannada 5/6. Combining runs 3 and 4 for the
enhanced profile gives **50/55**.

Measured latency (HTTP round trip, client side): keyless median 11 ms, p90 22 ms. Enhanced median 596 ms
(p90 979 ms). Paced cloud languages median 939 ms (p90 1,191 ms).

**Failures that remain (none commits a wrong change):**

| Case | Behaviour | Classification |
| --- | --- | --- |
| `en-grammar-1` "me want two idly and one vada pls" | Keyless: "say the full dish name". Enhanced: reads back "Shall I add two Idli and one Medu Vada?" | "idly" spelling not in vocabulary; safe |
| `en-indirect-1` "we are quite hungry, could you get us a veg biryani and two butter naans" | Keyless: offers a suggestion, adds nothing. Enhanced: passes. | The preference engine pre-empts named dishes |
| `kn-absolute-1` "ಕಾಫಿ ಎರಡು ಸಾಕು" | Keyless: reads back "add 2?" Enhanced: passes. | "ಸಾಕು" (enough) is not an absolute cue |
| `kn-remove-1` "ಗೋಬಿ ಬೇಡ", `ml-remove-1` "ലൈം സോഡ വേണ്ട" | Asks "it's in your order, remove it?" | By design: "X not wanted" is ambiguous between declining and removing |
| `te-relative-1` "ఇంకో మసాలా దోశ" | Reads back "add one more? you'd have 2" | Needless question on the cloud path |
| `te-cancel-1` "వద్దు, రద్దు చేయండి" during review | Re-presents the review instead of cancelling it; nothing is sent | **Weakness:** use the on-screen Cancel button |

Also observed (scored as pass, weak reply): the complaint "the coffee you brought earlier was cold" gets "I didn't
understand". The unavailable gulab jamun is offered masala chai as the alternative.

**Fixed in this round, found by the audit:**

1. **HTTP 500 whenever diagnostics were on and a requested dish was unavailable.** `converse` read
   `.diagnostics` from a plain menu-item dict. This was latent in the voice-test view and in the enhanced dry run,
   where it was swallowed silently; the inspector made it customer-visible. Fixed, and the inspector now retries a
   turn without diagnostics if they ever fail (`test_inspector.py`).
2. **Dietary suitability guessed.** "Is the dal tadka jain friendly" answered "a good choice, would you like one?".
   Allergy, Jain, vegan, gluten, nut, halal and calorie questions now get only the restaurant's recorded
   ingredients and allergens plus a staff referral (en/hi/kn), never an offer or a cart change, and are never
   reworded by the model (`test_finale_recovery.py`).
3. "Hmm, make that under 80" after a budget suggestion was read as a quantity of 80. Bare Hindi "सौ" was not read
   as a budget, so dishes over ₹100 were suggested.
4. A party-size clause ("there are four of us, …") made the planner discard the dishes named after it.
5. "Could someone come over…" and Hindi "लाइम सोडा" were not recognised.

## Conversational recovery audit (section 5)

| Situation | Behaviour (verified) |
| --- | --- |
| Customer changes their mind | "actually no, give me veg biryani instead" replaces the line (`en-mind-1`) |
| Incomplete or misheard transcript | Two recognisers disagree or the request looks doubtful → the change is read back, not committed (`doubtful_request`, tentative SAVEPOINT) |
| Earlier dish | "add another one of those" → +1 to the focused dish (`en-context-1`) |
| Several dishes match | "two dosa" → "Which dish did you mean? Masala, Plain, Rava" with no change (`en-ambiguous-1`) |
| Unavailable dish | Refused, rolled back, a restaurant alternative offered (`en-unavailable-1`) |
| Unsupported preparation | "That change isn't supported for this dish", nothing added (`en-custom-bad`). It does not yet list the supported options. |
| Budget changes | Fixed this round (item 3 above) |
| Imperfect English | Mixed: see `en-grammar-1` |
| Language switch | Kannada and Tamil mid-session keep the cart (`en-switch-kn`, `ta-switch-1`) |

Unambiguous reversible edits are committed without a confirmation question. Ambiguous ones ask one specific
question. Transactional steps (placing, cancelling an order) are never guessed.

## Customization and availability audit (section 6)

- Supported preparations come from each dish's `customizations` (for example `mild|extra_spicy|no_onion` on
  masala dosa). `ordering.add` refuses anything else (`unsupported_instruction`), and the refusal is rolled back
  and reported.
- Availability is checked on every add and again at review and dispatch (`ordering.review_cart` inside
  `finalize` and `hold`).
- Dietary information: only the seed or admin data (`ingredients`, `allergens`). No nutrition, calorie, Jain or
  allergen-safety claims are generated. Uncertain cases are referred to staff (fixed this round).
- Gap: the unsupported-preparation reply does not suggest the supported alternatives ("mild is available").

## Fallback audit (section 8)

| Scenario | Evidence | Customer sees |
| --- | --- | --- |
| Sarvam unavailable or timing out | `test_finale_fallbacks.py` (timeout, 503), `test_sarvam.py` | Cloud languages: "Sorry, I can't understand Tamil right now…", nothing committed. en/hi/kn continue locally. |
| Rate limit | `test_finale_fallbacks.py` (429); live run 3 above | Same, for 2–10 s (`sarvam.py` short block) |
| Budget exhausted | `test_finale_fallbacks.py` (`budget_reached`), `test_sarvam.py` | Local providers only; nothing more is sent |
| Network disconnect (browser) | `useVoice.ts` timeouts and `request_id` retries; a duplicate is refused with 409 | "already applied, refresh your cart" |
| Speech synthesis fails | `test_sarvam.py`, `test_truthful_actions.py`, `languages.spec.ts` | Piper/eSpeak fallback, then the browser voice; text is always shown |
| Dispatch retried | `test_finale_fallbacks.py`, `test_dispatch_hold.py` | Exactly one order |
| Restart | `test_finale_fallbacks.py`, `test_dispatch_hold.py`, Compose smoke | Cart, hold and orders persist |

No order is announced before `finalize` (or `dispatch_due` for the spoken hold) has committed it.

## Evidence

| Check | Result |
| --- | --- |
| Backend pytest, baseline `30598c7` | 942 passed |
| Backend pytest, this branch | **979 passed** (+15 inspector, +15 recovery, +7 fallback) |
| Frontend build (`tsc --noEmit && vite build`) | passed |
| Playwright, keyless + demo overlay, `DINEFLOW_TEST_AUDIO` set | **39 passed, 1 skipped** (`consent.spec.ts` needs spoken mode); `languages.spec.ts` updated for `session_id` in the synthesis body |
| Off-script audit | `docs/evaluation/finale-offscript/*.json` (four runs above) |
| Sarvam spend in this round | ₹2.43 on the isolated enhanced stack (`-p dineflow-finale-enh`, capped at ₹10); none on 3050 |
| Architecture | Linux ARM64 containers on Apple Silicon. AMD64 was not rebuilt in this round. |
| Compose smoke (`smoke-test.sh --restart --project dineflow-finale`) | **passed** (DF-0007; pricing, customization, idempotency, kitchen updates, persistence after restart) |
| Spoken mode (`SPOKEN_CONFIRMATION=spoken`), `consent.spec.ts` with the round-6 reverberant recording | **passed**: first "Yes, confirm" refused (`overlap_score`), second approved, one order (DF-0009); the inspector recorded each step |
| Not verified | physical microphone and played speech (human check); AMD64; a cloud-language voice journey (text only this round) |
