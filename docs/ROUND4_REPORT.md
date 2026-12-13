# Round 4 report: multilingual intelligence, Sarvam integration and natural-language generalization

Branch `feature/round3-product-upgrade`, local commits only (nothing pushed or deployed). Date 2026-12-10.

## 1. Summary

- **One architecture for every language.** A language registry, and a verified English pivot for cloud-tier
  languages. Six core languages: en, hi and kn offline and in the cloud; ml, ta and te with Sarvam. Gujarati,
  Marathi, Bengali, Punjabi and Odia are prepared and evaluated early.
- **Three explicit profiles: LOCAL, BALANCED and ENHANCED.** The standard Docker startup is keyless and local. A key
  alone activates nothing.
- **Enhanced is model-first.** Sarvam Conversations interprets every ordinary turn using the menu, time, cart,
  history and preferences. Deterministic checks verify the reading against the customer's own words before
  anything changes. The model never places orders.
- **Replies** are verified templates, reworded naturally in the enhanced profile. Every fact is checked, and turns
  that change nothing get short, fitting replies.
- **Speech.** Saaras `codemix` is the speech mode for the cloud profiles. Hybrid now asks for a second opinion when
  local speech is doubtful, and reads disagreements back instead of acting on them.
- **Measured honestly on unseen conversations.** Enhanced scored 28/44 and 9/12 on first runs; local scored 22/44.
  Unintended changes were not zero on unseen data (enhanced: 1 and 2). Each one led to a general guard
  (`NATURAL_LANGUAGE_AUDIT.md`).

## 2. What changed, by requirement

| Requirement | Done | Where |
|---|---|---|
| Configurable Saaras codemix, evaluated | 60-case set and fresh clips; preferred in balanced/enhanced; local default kept | `sarvam.py`, `SARVAM.md` |
| Improved hybrid second opinion | Doubt reasons, reconcile (agreed / negation kept / cloud / uncertain), tentative savepoint plus read-back | `sarvam.py`, `main.py`, `test_hybrid_routing.py` |
| Three profiles, keyless default | `DINEFLOW_PROFILE`; the base compose fixes `local`; `docker-compose.sarvam.yml` requires the profile and key | `config.py`, compose files, `DEPLOYMENT_PROFILES.md` |
| Sarvam Conversations, advisory, validated | Grounded minimal context, JSON output, strict validation, corroboration, read-backs; never orders | `intelligence.py`, `conversation.use_insight` |
| Natural short replies, spoken quantities | Templates from structured data ("two masala dosas"); enhanced rewording with fact checks | `spoken.py`, `intelligence.PHRASE_SYSTEM` |
| Bulbul comparison | 75 regional samples (v4-flash, v3, eSpeak) plus the Round 3 English page; v4-flash in enhanced, v3 configurable, eSpeak fallback kept | `voice-comparison/regional/` (git-ignored), `scripts/regional-voice-comparison.py` |
| "I meant plain dosa", replacements, menu discovery | Substitutions, "instead of" / "की जगह", "make it two of those" is a quantity | `substitution.py` |
| Confirmation unchanged | Button or verified local consent; rendered text and the model cannot confirm | `main.py`, tests |
| Cost, failures | Persistent budget including chat; 429, timeouts, credit, invalid key, malformed output; bounded retries; honest local fallback | `sarvam.py`, `SARVAM.md` |
| Privacy | What leaves per profile, retention, zero-retention advice | `DEPLOYMENT_PROFILES.md` |
| Registry, admin-enabled languages, statuses | 11 languages; `DINEFLOW_LANGUAGES` or the admin API; Validated / Experimental / Unsupported offline | `languages.py`, `MULTILINGUAL.md` |
| Automatic switching, mixed language | Script, acoustic, lexical and model identification; cart and memory kept | `main.py` |
| Translation pivot verified | Quantities, dishes, negations and preparations checked across 11 lexicons | `intelligence.verify_gloss`, `multilingual.py` |
| Natural-language generalization audit | Inventory, decision attribution, leakage check, unseen sets | `NATURAL_LANGUAGE_AUDIT.md`, `scripts/generalization-audit.py` |

## 3. Verification

| Check | Result |
|---|---|
| Backend pytest | **640 passed** |
| Frontend build (`tsc` + Vite) | passed |
| Chromium (Playwright) against the keyless container | **19/19** with the synthetic voice fixture |
| Compose smoke, keyless base (project `dineflow-r4smoke`, port 3050) | passed, including restart and persistence; no key in the container |
| Enhanced launch command (port 3060, placeholder key, no calls) | Sarvam `codemix` speech, Bulbul v4-flash, enhanced intelligence, six languages; key absent from `/capabilities` |
| Memory, local stack | 1.18 GiB |
| Latency | local text turn 5–6 ms; Sarvam Conversations median 401 ms, p90 508 ms |
| Key scan of staged changes before each commit | clean |

## 4. Evaluation

Full tables are in the linked documents, and per-case output is in `docs/evaluation/round4/`.

**Speech** (`SARVAM.md`):

| Set | Local | Transcribe | Codemix | Improved hybrid |
|---|---:|---:|---:|---:|
| 60-case set (development) | 25/60 | 44/60 | 43/60 | 36/60 |
| 14 fresh clips, first run (held-out) | 2/14 | 6/14 | 6/14 | — |
| Same clips after the fixes (development) | 4/14 | 9/14 | 11/14 | 7/14 |

All modes had 0 unintended changes after the fixes.

**Intelligence, complete conversations:**

| Set | Local | Selective | Enhanced |
|---|---:|---:|---:|
| Conversation held-out set (36 tasks; development since the Round 4 fixes) | 32/36 | 32/36 | 34/36 |

All three had 0 unintended changes and kept every must-not-act case (16/16).

**Unseen, never tuned against before the run** (`NATURAL_LANGUAGE_AUDIT.md`):

| Set | Configuration | Tasks | Unintended | Must-not-act |
|---|---|---:|---:|---:|
| Set A, 44 tasks, 6 languages, first run | Local | 22/44 | 3 | 13/14 |
| | Enhanced | 28/44 | 1 | 14/14 |
| Set A after class-level fixes (development) | Enhanced | 38/44 | 0 | 14/14 |
| Set B, 12 tasks, single run of the final system | Enhanced | 9/12 | 2 | — |

The guards for the set B errors were added afterwards and are unmeasured on unseen input.

**Model alone vs the product.** The unvalidated model reading would have changed the cart wrongly in 4 of 60, 3 of
60 and 2 of 13 scored readings. The verification layer is what holds the product's unintended changes below that.

**Languages** (`MULTILINGUAL.md`):
- ml/ta/te development conversations: 3/4 passed, 0 unintended.
- Prepared languages: 4/5 conversations passed, 0 unintended. Marathi is identified by the model and then kept
  across short turns; its order review still falls back to English.
- 14% of non-English replies fell back to English because localization did not pass the fidelity check.

**No tuning on reported held-out data.**
- Both unseen sets were committed before their runs: set A at `b3b78f3`, set B at `5dd2316`.
- Set A was later used to fix failure classes. Its post-fix numbers are labelled as development, and the prompt now
  holds generic descriptions of those classes.
- No failed sentence was added to the vocabulary, the examples or the prompt.

## 5. Live spend

These are list-price estimates from the capped localhost proxy; **the Sarvam dashboard is authoritative**.

| | Estimate |
|---|---:|
| Saaras STT (141 requests, 381 s) | ₹3.11 |
| Sarvam Conversations (464 calls) | ₹6.27 |
| Bulbul TTS (45 samples, 2,165 characters) | ₹5.09 |
| **Total for Round 4** | **₹14.47** |

- Authorized: ₹5, then a further ₹10, so ₹15 in total. The proxy's hard stop was ₹14.90.
- No credits were purchased.
- One 60-case transcribe pass (≈ ₹1.07) was spent unintentionally instead of reusing Round 3 numbers.
- Cached repeats were not billed, so dashboard usage may be lower than these estimates.

## 6. Launch instructions

```bash
# Standard, keyless, local (unchanged):
docker compose up -d --build

# Enhanced. Put SARVAM_API_KEY=... in the shell or the git-ignored .env first:
DINEFLOW_PROFILE=enhanced docker compose -f docker-compose.yml -f docker-compose.sarvam.yml up -d --build
# Optional: SARVAM_MONTHLY_BUDGET_RUPEES=200  DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN
#           SARVAM_TTS_MODEL=bulbul:v3  SARVAM_NATURAL_REPLIES=0
# Beside an existing deployment: add -p <another-project> and DINEFLOW_PORT=<another-port>.
```

Before serving customers in the enhanced profile:
- Set Sarvam's data retention to zero.
- Size the monthly budget. The default ₹25 lasts roughly 150–600 enhanced voice turns.
- Update the customer notice.

## 7. Constraints kept

- The deployment on port 3100 and the rehearsal stack on 3020 were not touched.
- My evaluation stacks (3040, 3050, 3060) and the proxy are stopped.
- Nothing was pushed or deployed. No services or credits were purchased.
- The key was never printed, committed or written into compose, logs or results. `.env` was not edited.
- External processing needs an explicit profile. The standard startup is keyless.
- Alba remains the default English voice. The local fallbacks and all transaction safeguards are unchanged.

## 8. Known limitations and human checks

- **Offline**, unfamiliar phrasing is often answered with a clarification. A complaint ("the vada last time was way
  too oily") added a vada on unseen set A. This is not patched with phrases; the enhanced profile handles it.
- **Enhanced** still made unintended changes on unseen input (set A: 1, set B: 2). The guards added afterwards are
  unmeasured on unseen data, and the sets are small.
- **The model can drop a preparation it was told** ("go easy on the chilli"). The reply states what was added, so the
  customer hears it.
- **14% of non-English replies fall back to English.** Order reviews in Tamil and Telugu are the most affected.
- **Needs native-speaker review:** all non-English sentences, the lexicon (11 languages) and the replies.
- **Needs a human listening check:** Bulbul v4-flash vs v3 vs eSpeak, on `voice-comparison/regional/index.html`.
- **Needs physical microphone and played speech,** especially ml/ta/te speech through the app with those languages
  enabled. This was not measured: the product-path speech runs had en/hi/kn active.
