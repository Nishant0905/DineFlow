# Round 3 progress log

Running record of milestones on `feature/round3-product-upgrade`, most recent first. Each entry names the commit it corresponds to once committed. See [`docs/ROUND3_BASELINE_AUDIT.md`](ROUND3_BASELINE_AUDIT.md) for the initial audit and ranked problem list.

## Milestone: contextual intelligence, semantic understanding, Alba default, optional Sarvam — commits `519ae3b` and the next one

- **Microphone failures diagnosed:** correct transcripts were being misunderstood (category C). The owner's
  phrase and 16 paraphrases are now tests.
- **Semantic layer** (`SEMANTIC_UNDERSTANDING.md`): multilingual-e5-small int8 ONNX (local, 3 ms), with a
  read-only family classifier.
  - Held-out: 100/121, against 35/121 for the sparse model.
  - Cart edits that only this layer recognises are read back as "Shall I add …?" unless it is very confident.
    Negated sentences are never additions; a dish mentioned in passing is offered, never added.
- **Recommendations** (`RECOMMENDATIONS.md`): restaurant-local time (Asia/Kolkata by default), configurable meal
  periods, dish meal metadata, hard serving schedules, preference memory, transparent scoring and concise
  replies ending in "Would you like that?".
  - Admin API: `/admin/restaurant`; tags, meal_periods and serving_hours on menu items.
  - Additive migration.
- **Fixed a pre-existing bug:** "no need of coffee for me" replaced a chai with a coffee. It now leaves the cart
  alone.
- **Alba is the default English voice**, with `PIPER_VOICE=alba|jenny|us`, verified in the container.
- **Optional Sarvam** (`SARVAM.md`): hybrid or sarvam STT and Bulbul hi/kn TTS. Server-side key, monthly budget,
  local fallback, consent always local. Mocked tests only; **no key, no live calls**.
- **Docker:** the encoder is baked into the default image (+≈167 MB). In a 2 GB / 2 CPU container the peak was
  ≈1.31 GiB. Smoke with restart passed; Chromium 19/19.
- **Tests:** backend 414 → **510 passed** (+2 strict xfail known gaps) in both semantic and sparse modes, with 0
  skipped.
  - Semantic eval 134/140, unchanged.
  - Dialogue v1 38/52 (was 35), v2 30/34.
  - Must-not-act: 0/21 cart changes.
- **Not done:** local LLM evaluation (no runtime; no headroom at 2 GB), the live Sarvam benchmark (no key), and
  the human accent protocol (`HUMAN_EVALUATION.md`, needs people).

## Milestone: final stabilization: one-voice consent check, button-confirmation default, pre-dispatch hold — commit `54f8b99`

- New overlapping-speaker corpus C (`scripts/overlap-corpus.py`: 172 dev, 359 held-out clips, en/hi/kn, refusals /
  waits / change requests / background yes and no / other languages / assistant playback / chatter / silence,
  several levels and onsets). Held-out scored once.
- One-voice check on approved spoken consent (`backend/app/overlap.py`): a 134 KB numpy overlap detector trained on
  voices absent from every evaluation corpus, plus a speech-outside-the-consent-words rule. Held-out C
  unauthorized approvals **55/338 → 1/338**; correct approvals 10/21 → 3/21. A hand-made multi-pitch test was
  tried first and abandoned on dev.
- The zero-unauthorized gate is not met, so **`SPOKEN_DISPATCH=button` is the default**: speech never places an
  order alone; the review asks for "Yes, confirm" / three presses; a spoken yes is answered with "not placed,
  tap …". The detector also misfires on some clean voices (safe direction), so the message says "couldn't be
  sure only one person was speaking".
- `SPOKEN_DISPATCH=hold` (evaluated alternative): persisted pre-dispatch hold with no kitchen ticket, Stop button /
  double press / spoken stop / any cart change withdraws it, survives restart, server loop dispatches once,
  stop just after dispatch cancels while NEW. The window starts after the announcement (≈12 s English, yes → kitchen).
- Concurrent customer cancel vs kitchen accept: one defined winner, truthful message (new race test).
- Backend 385 → **414 passed**; Chromium 17 → **19/19** (with the audio fixture). Smokes, voice safety (0 orders),
  language switch (button after refused spoken yes), device client all pass on the rebuilt image. Text,
  dialogue and release evaluations unchanged. 60-case ASR 25/60 (transcripts 59/60 identical; the drop is the
  button default not placing by voice).
- Performance: first audible response p50 1.3 s English, 0.16 s Hindi, 0.20 s Kannada; peak ≈1.1 GB; 2 GB / 2 CPU
  works; one speech inference at a time (no queue). See `PERFORMANCE.md`.
- Rehearsal guide with launch commands on port 3020 and a 20-scenario checklist: `ROUND3_REHEARSAL.md`.
  Release summary: `ROUND3_RELEASE_REPORT.md`.

## Milestone: dedicated consent verifier, staff authentication, device confirmation gesture

- **Consent recognition** ([`CONFIRMATION_RELIABILITY.md`](CONFIRMATION_RELIABILITY.md)): a CTC phrase verifier with
  negative classes (reject, wait, change, review, price, staff, ambiguous), a free-decoding garbage path, decoder
  agreement and cross-language refusal vetoes replaces the exact-phrase + second-Whisper gate. Hindi/Kannada use
  IndicConformer's own weights (onnxruntime); English a 46 MB NeMo Conformer-CTC (CC-BY-4.0, sha256-pinned).
  The second Whisper pass was analysed and retired: Whisper Base never produced Kannada script and is most
  confident when hallucinating loops.
- **Held-out A exposed 13 false accepts** (decoys, conflicting speakers, the assistant's own voice) under the first
  rules; they were not shipped. Revised rules were calibrated on dev only and scored once on a new held-out B.
  Held-out B: **0/456 false accepts on single-speaker negatives** (en/hi/kn, four noise conditions, new
  decoys); true accept en 20/72, hi 12/40, kn 24/40. **4/7 conflicting-speaker clips (a second person
  refusing over the consent) were still approved** — an open gap, mitigated by a new two-minute customer
  "cancel my order" while the kitchen has not accepted. Denoising (GTCRN) was tried and made things worse.
- **Staff authentication** ([`SECURITY.md`](SECURITY.md)): admin / kitchen / service roles enforced on every staff
  endpoint, scrypt, hashed expiring sessions, CSRF header, sign-in throttle, one-time setup code in the server log,
  demo accounts only via `docker-compose.demo.yml` (deactivated otherwise and in production). Customers read only
  their own session's orders; sessions expire.
- **Device**: triple-press confirmation bound to review id, table, device, 90 s window and playback end; cancel
  gesture; spoken consent ignored during review playback; staff new-party reset; browser simulator at `/device`
  with a diagnostic view; hardware reference architecture (not built).
- **Staff assistance**: attended ("On my way", who) and resolved states, request words and age.
- **Results:** backend 257 → 385 passed; Chromium 17/17 with the audio fixture; HTTP smoke with restart and
  idempotency passed; voice safety smoke 0 orders from 8 probes; voice switch smoke passed; 60-case ASR suite
  29/60 (baseline 20/60). Performance ([`PERFORMANCE.md`](PERFORMANCE.md)): spoken
  turn p50 1.8 s English, 0.16 s Hindi, 0.19 s Kannada (forced locale); consent verification 0.2–0.35 s; peak
  1.35 GB with all models, runs in 2 GB / 2 CPU at about twice the English latency; 8 tables in parallel at
  ~170–280 text turns/s with exactly one order each; one speech inference slot (extra uploads get `speech_busy`).

## Milestone: regional confirmation evaluation, spoken staff assistance, screenless device mode

- **Regional consent safety** ([`REGIONAL_CONFIRMATION.md`](REGIONAL_CONFIRMATION.md)): 232 synthetic trials (hi/kn/en, two speaking rates, clean and with babble). **0/180 false accepts** on near-consent negatives. Regional true accepts **0/40**: IndicConformer got the exact phrase on 7/20 clean clips, and Whisper corroboration rejected all 7. English 4/12. The gate is unchanged, deliberately.
- **Spoken staff assistance** (`backend/app/staff.py`): "call a waiter" in en/hi/kn opens one request per session, shown on the kitchen screen with an Attended button. It never changes the cart or places an order, and during a review it is marked `confirmation`. The unconfident-consent reply now offers it.
- **Screenless device mode** ([`DEVICE_MODE.md`](DEVICE_MODE.md)): device registration with hashed bearer tokens, table assignment, optional `STAFF_TOKEN` for device management, and one-round-trip `/device/turn` with audible cues and optional WAV reply. Retries replay instead of re-applying (a retried confirmation gives exactly one ticket), `/device/state` recovers from SQLite, and new party or reassignment never carries a cart. Typed device text can never confirm. A stdlib reference client and simulator is in `scripts/device-client.py`. **No hardware exists or was tested.**
- **Results:** backend 229 → 257 passed; Chromium 15/15 (new kitchen staff-panel test) against a fresh default image; Compose restart and idempotency smoke passed (DF-0005, `dineflow-consent` project); reference client verified end to end on that image.

## Milestone: contextual memory, multi-step requests, self-corrections, grounded recommendations

Full detail, architecture and numbers: [`docs/INTELLIGENCE_LAYER.md`](INTELLIGENCE_LAYER.md).

- **Structured per-session memory** (`backend/app/memory.py`): mentioned dishes, focus, last recommendation, committed-change event log, last review, language; cart / confirmation / order status derived from SQLite, never copied. Expires after `CONTEXT_TTL_SECONDS` (900 s) of silence. Session isolation tested.
- **Plan-then-commit dialogue planner** (`backend/app/dialogue.py`): references ("two of those", "one of them", "remove the last one"), several instructions per utterance, same-turn and previous-turn self-corrections where only the final intent executes, replacements, "keep everything else the same", spoken line choice for dishes in two preparations. Whole plans commit atomically or not at all, with a reply that says so. Never confirms, cancels or places orders.
- **Grounded recommendations** (`backend/app/advice.py`): one lead specialty, light / not-spicy / pairing / similar-dish answers from live menu data plus restaurant-configured `tags` (additive migration, staff edits preserved). No invented rankings or ingredients.
- Fixed pre-existing bugs found on the way: "remove the coffee without sugar" removed *both* coffee lines; the Kannada "no sugar" phrase contained a Devanagari letter and could never match; "Keep everything else the same" triggered an order review; "Add three coffees, but make one without sugar" made all three sugar-free.
- **Results:** backend 152 → 229 passed; Chromium 14/14 against the rebuilt default Docker image; semantic held-out and both release suites identical to baseline (no regressions); new dialogue held-out v1 first measurement 16/52 → 33/52 (35/52 after tuning on it), fresh v2 first measurement 18/34 → 25/34 (30/34 after structural fixes). Docker restart/idempotency smoke passed (DF-0009 on a pre-existing QA volume, exercising the migration).
- **Stage-3 LLM evaluated and not adopted:** Qwen2.5-1.5B (grammar-constrained, menu-id enum) added +2–3 scenarios but made wrong cart changes on 4–5 of 21 must-not-act utterances (19–24 %), cost ~1–1.5 s per call and +1.2–2.1 GB RAM; 0.5B was safe but helped nothing. The disabled, validated Stage-3 interface is kept for future experiments.

## Milestone: natural conversation intelligence — "I would like", menu-aware alternatives

- Found and fixed a genuine English-vocabulary gap while investigating loanword mistranscription: "I would like a masala dosa." — perfectly clean English, no ASR noise at all — was completely unrecognized (`UNKNOWN_INTENT`), because only the contracted forms ("I'll have", "I'd like") were in `WORDS["add"]`, not "I would like". Added it. A small, surgical vocabulary fix, not an ASR or routing change.
- Wired the menu-aware alternative recommendation discussed in the previous handoff: when a customer tries to add an item that's out of stock, `alternative()` (`backend/app/conversation.py`) now offers a genuinely available substitute computed from live menu data — never hardcoded. It prefers a dish sharing the requested item's first-listed ("defining") ingredient (Paneer Tikka for Paneer Butter Masala, both "paneer" first), then any shared ingredient, then the same category and diet, breaking ties by price. Falls back to the plain "we don't have that" reply only when truly nothing fits.
- 3 new tests. 152 backend tests passing (up from 149), 14/14 Chromium, restart/idempotency smoke all re-verified against the rebuilt image.

## Milestone: Kannada language-routing fix (implemented, tested, committed)

Full detail and before/after numbers: [`docs/ASR_BENCHMARK.md`](ASR_BENCHMARK.md)'s "Kannada language-routing fix" section.

- Root cause (already identified in the previous milestone): Whisper's language-ID rarely labels Kannada audio "kannada" directly, so almost every Kannada request fell through to a conservative "recovery" path that forced `needs_review=True` on every transcript except an exact "total"/"status" match — discarding good IndicConformer transcripts regardless of quality.
- Fix deliberately separates *routing confidence* (is this transcript plausible enough to act on) from *transaction authority* (can it place or cancel an order) — the latter was already, and remains, structurally gated by `confirmation_confident`, which `analyze_indic()` hardcodes `False` for every indic-conformer result and which the recovery path never sets regardless of anything in this change.
- `backend/app/speech.py`: `recovery_grounding()` classifies a recovered transcript (mutation-shaped / read-only / ungrounded) using the same deterministic vocabulary the conversation layer matches against. Grounded read-only requests (price, availability, total, budget, review, status, cart, recommendations, ...) are now trusted on the same terms as a directly-detected transcript. Grounded mutation-shaped requests (add/remove/change-quantity/clear/spice modifiers, or a bare dish name) still require independent corroboration — a decisive Kannada lead across Whisper's full language distribution, or the session's own previous turn already being Kannada (never used to block switching into Kannada, only to add confidence). Confirm/cancel-shaped transcripts are never trusted via this path, unconditionally, regardless of corroboration — belt and suspenders on top of the structural `confirmation_confident` floor.
- **Measured result on the original 60-case suite**: Kannada 1/20 → 6/20 (+5). English 8/20 and Hindi 11/20 are byte-identical pass/fail per case — confirmed zero regression, as expected from a Kannada-only code path.
- **Independent held-out probe** (5 new Kannada sentences, different phrasing, not in the 60-case suite, synthesized with a different voice): 3/5 now work end-to-end; one is blocked upstream of this fix (Whisper never nominates Kannada as a candidate for that clip at all); one is a direct Kannada-to-English misroute where the safety floor correctly held. Reported in full, including the two that didn't improve.
- Remaining, explicitly-not-fixed Kannada failure modes: Whisper sometimes never nominates Kannada as a language-ID candidate (upstream of recovery entirely); Whisper sometimes commits directly and wrongly to English or Hindi for real Kannada audio; ordinary transcription errors independent of routing; a test-harness scoring artifact where an early turn's cart divergence fails a later, individually-correct turn.
- 7 new unit tests in `backend/tests/test_speech.py`. 147 backend tests passing (up from 140), 14/14 Chromium, and the restart/idempotency smoke test all re-verified against the rebuilt image. No latency or memory impact — the new checks are in-memory string/dict operations on data already fetched for the existing `kannada_candidate()` check.
- Commit: see `git log` on `feature/round3-product-upgrade` for the hash (not pushed).

## Milestone: accent research, dish-name pronunciation, natural reply phrasing, ASR failure analysis

- Second round of human listening feedback: "total"/"order" fix approved as an improvement, but the voice's American accent itself, plus "quantity"/"item"/"added" and Indian dish names ("masala dosa" sounding like "masala dosar"), still need work. This is recorded as separate from, not retroactive to, the earlier approval — see `docs/TTS_BENCHMARK.md`'s "Human evaluation" section.
- Researched and bench-tested British Piper voices (cori, alba, jenny_dioco — all commercially usable, see licenses in `docs/TTS_BENCHMARK.md`) through the existing sherpa-onnx engine, no new dependency. Found and fixed, with evidence (actual espeak phonemes, not guesses): RP's broader intrusive-r rule affecting "dosa"/"order", and RP's non-rhoticity dropping the "r" in "paneer"/"sambar". Also found RP doesn't flap "total"/"quantity"/"item" the way the American voice does, so those three overrides are American-specific.
- The American voice's own "dosa" complaint was checked and is **not** a phonemizer bug (clean phonemes in every tested context) — likely an acoustic-model loanword-rendering limitation, which is itself evidence for trying a different voice rather than more overrides.
- Investigated Kokoro-82M (Apache-2.0, runs via the same sherpa-onnx dependency, has the exact British voices requested) and found it silently drops out-of-vocabulary words — including "rupees" and "dosas" — from the generated audio entirely, has no Indian-English voice, and is 5–6× the model size. Not adopted; documented, not ruled out forever.
- Re-investigated Indian-English neural TTS with the gated-download-vs-paid-API distinction the project owner asked for: AI4Bharat Indic Parler-TTS is Apache-2.0, but it's a ~937M-parameter transformers/PyTorch model with no ONNX export — a fundamentally heavier stack than every other model this project uses, not a licensing problem. No practical candidate found; conclusion unchanged from Phase 1.
- Built `backend/app/piper.py`'s pronunciation-override table into a per-locale dictionary (`en-us`, `en-gb-x-rp`) instead of one flat list, and made the Piper voice's phonemizer locale configurable (`PIPER_PHONEMIZE_LOCALE`, paired with `PIPER_MODEL_DIR`) rather than hardcoded — so a British candidate can be benchmarked without code changes, while the shipped default stays the American voice pending the project owner's listening. `capabilities.synthesis` now reports the active accent, voice model path, and latency/provider of the last synthesis.
- Built a new 6-column comparison page (eSpeak / Piper US before-fix / Piper US corrected / Piper GB Cori / Piper GB Alba / Piper GB Jenny) covering the full required sentence set plus 5 complete order reviews, with a blind-listening mode (hidden, randomized-per-row labels) — location in the handoff. Not listened to yet.
- Rewrote the stiffest reply templates (`backend/app/language.py`, `backend/app/conversation.py`) to read back the actual committed result in natural phrasing ("Sure, I've changed Filter Coffee to 3. Your total is now ₹390." instead of a generic "Order updated.") instead of a generic one-size-fits-all line, reading the new state from the committed cart rather than trusting the request. The confirmation prompt keeps its required exact-phrase cue ("Shall I place it? Just say 'Yes, confirm'.") so the explicit-consent safeguard isn't weakened by sounding friendlier. English-only; Hindi/Kannada phrasing was deliberately left unchanged this round to avoid unverifiable translation risk.
- Root-caused the English/Hindi/Kannada ASR failures from the reproduced baseline instead of guessing: most are loanword/rare-word mistranscription (dish names), several "failures" are a sequential-session test-scoring artifact rather than real per-turn errors, and — the most actionable finding — most Kannada failures are not bad transcription at all: IndicConformer often produces a correct or near-correct transcript, but Whisper's upstream language-ID rarely commits to "Kannada" directly, so the conservative recovery-path safety gate (which deliberately suppresses consent authority on anything but an exact "total"/"status" match) discards it anyway. Documented as the most promising next lever (fix the Kannada language-ID confidence, not a bigger model) rather than implemented in this pass, since it touches the same path the confirmation safeguard depends on.
- Full detail: [`docs/TTS_BENCHMARK.md`](TTS_BENCHMARK.md), [`docs/ASR_BENCHMARK.md`](ASR_BENCHMARK.md), [`docs/VOICE_ENGINE.md`](VOICE_ENGINE.md).

## Milestone: ASR baseline reproduction + root-caused the confirmation-reliability incident

- Reproduced the historical ASR baseline exactly on the current checkout before changing anything: English 8/20, Hindi 11/20, Kannada 1/20 (`scripts/voice-eval.py --split heldout --auto`). Not yet attempting any model swap — this is the floor to measure alternatives against, and "do not blindly upsize models" is the standing instruction.
- Root-caused the historical "yes, confirm stopped working after extended runtime; a Docker restart fixed it" incident instead of assuming the restart was itself a fix. `LocalWhisper` only ever relaunches its `whisper-server` child on a request *timeout*; if the process dies on its own between requests (OOM, native crash), nothing notices and every `/speech/transcribe` call returns 503 forever — confirmation looked uniquely broken only because it's usually the last voice turn. Reproduced live with `kill -9` against the real subprocess inside a running container; the symptom matched exactly.
- Fixed with a 10s-polling watchdog that relaunches the process on an unexpected death (not a deliberate stop, not during an in-flight startup). Re-verified live: the same `kill -9` now self-heals in ~10s and transcription works immediately after. 127 backend tests (up from 125), 14/14 Chromium, restart/idempotency smoke all still pass.
- Full detail: [`docs/ASR_BENCHMARK.md`](ASR_BENCHMARK.md).

## Milestone: English pronunciation fixes ("total", "order") + 14/14 Chromium

- Project owner listened to the Phase 1 samples: overall English voice approved; "total" and "order" flagged as unnatural.
- Root-caused by inspecting actual phonemes, not guessing: "total" uses a standard American flap `ɾ` this acoustic model renders indistinctly (model limitation); "order" gets espeak-ng's intrusive linking `ɹ` before a following vowel-initial word (confirmed systematic across other r-final words, scoped the fix to "order" specifically since that's what was reported and it's DineFlow's most common affected phrase).
- Fixed via phoneme-level overrides in `backend/app/piper.py` (`PRONUNCIATION_OVERRIDES`), never touching displayed text. 5 new unit tests; 125 backend tests passing total.
- Regenerated a 32-phrase sample set three ways (eSpeak NG / Piper before fix / Piper after fix) through the real pipeline for an honest before-after-corrected comparison. Human approval of this specific fix is still outstanding.
- Investigated and resolved the 2 previously-skipped Chromium tests (`DINEFLOW_TEST_AUDIO` fixture gate) using our own Piper voice as a cross-platform fixture generator (`scripts/make-voice-test-fixture.py`). Chromium is genuinely 14/14 now, documented in `docs/TESTING.md`.
- Full detail: [`docs/TTS_BENCHMARK.md`](TTS_BENCHMARK.md).

## Milestone: Natural English voice (Piper via sherpa-onnx) — commit `b419f6a`

- Researched TTS licensing for en/hi/kn. English: adopted Piper `en_US-ljspeech-medium` (public-domain dataset) via sherpa-onnx (already pinned for ASR) + `piper_phonemize` (MIT). Hindi/Kannada: every small local neural voice found is non-commercially licensed or doesn't exist (Kannada); stayed on eSpeak NG, documented as an open gap rather than worked around.
- `backend/app/piper.py` (`PiperVoice`) wired into `backend/app/synthesis.py`'s existing fallback chain (Piper first, eSpeak NG fallback).
- Verified: 120 backend tests (112 prior + 8 new), Chromium 12/14 (2 fixture-gated skips at the time), real `docker compose build`/`up`/`restart` cycle on native ARM64, capability reports `piper+espeak-ng`, order idempotency intact across restart.
- Full detail: [`docs/TTS_BENCHMARK.md`](TTS_BENCHMARK.md), [`docs/ROUND3_BASELINE_AUDIT.md`](ROUND3_BASELINE_AUDIT.md).

## Next up (resumable state)

1. The human rehearsal in [`ROUND3_REHEARSAL.md`](ROUND3_REHEARSAL.md) (physical microphone, two speakers, noise,
   device simulator, staff screens) and native review of Hindi/Kannada consent phrases, markers and replies.
2. Real multi-speaker recordings to validate (or retrain) the one-voice check; only then reconsider
   `SPOKEN_DISPATCH=hold` against a fresh held-out safety suite with zero unauthorized approvals.
3. Speaker diversity for regional consent; minimal-pair decoys; English "place"/"please".
4. A bounded retry for `speech_busy` if several tables will speak at once.
5. Production hardening not in scope: HTTPS, rate limiting, audit log, external security review.
