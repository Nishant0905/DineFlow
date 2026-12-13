# Runtime ASR comparison

The same 60 macOS-synthesized held-out recordings were passed through FFmpeg and real ASR. Each locale forms a sequence so a bad early turn can affect downstream cart correctness. Task success requires the expected intent and exact cart/order signature. Speech language correctness and reply language correctness are measured separately. Forced routes have no automatic language-identification score. One speaker per locale makes this a regression tool. Physical microphone capture and human accents require separate evidence.

| Configuration | English tasks | Hindi tasks | Kannada tasks | Median transcribe by locale |
|---|---:|---:|---:|---|
| Starting Base, forced | 8/20 | 0/20 | 0/20 | 1,183 / 1,190 / 1,211 ms |
| Updated Base, automatic initial run | 10/20 | 0/20 | 0/20 | 2,243 / 2,276 / 2,356 ms |
| Final Base, automatic | 8/20 | 0/20 | 0/20 | 2,300 / 2,271 / 2,284 ms |
| Starting IndicConformer, forced | — | 13/20 | 7/20 | Hindi 92 ms / Kannada 100 ms |
| Updated optional IndicConformer, automatic | — | 11/20 | 1/20 | Hindi 1,201 ms / Kannada 3,400 ms |

In the initial Base automatic run, usable decoder outputs had the expected acoustic locale on 20/20 English, 17/20 Hindi and 3/20 Kannada clips. The API returned the expected reply locale in 19/20, 1/20 and 0/20 clips, counting rejected or held turns as misses. Missing Kannada audio labels and unrelated-script output were common. The optional profile improves Hindi when the Whisper acoustic router reaches CTC. It fails many Kannada clips before CTC because the detector selects another language. Forced regional performance is an upper comparison for this router, with screen or text consent still required.

English demonstration with Base completed 5/5 using Automatic on ARM64 and on emulated AMD64. The final kitchen ticket totaled ₹290 and included the split spice instruction. Small q5_1 completed 1/5 and took about 8.5 seconds per request in the sampled ARM64 run. Its recognized order included “filled Trakoffi,” and its exact final affirmative lacked sufficient acoustic confidence. Larger weights were rejected for the default. The original near-1.2-second Base benchmark used a fixed decode locale. Automatic inference incurs a real extra acoustic cost.

The runtime candidates all keep public weights on disk after setup. The default build licenses and pins the known CPU path. The optional regional route requires the approximately 198 MB weight for each chosen locale. The experimental Torch/MPS adapter was compared separately because it uses a different inference stack. See the [training report](TRAINING_REPORT.md) and [model registry](MODEL_CARD.md).

## Final held-out run and public audio probe

The final release Base run returned the expected acoustic locale on 20/20 English, 17/20 Hindi and 3/20 Kannada clips. Expected reply locale was returned in 18/20, 0/20 and 0/20, counting held or rejected turns as misses. The final exact-task result matched the baseline total at 8/60. English included a mistranscribed multi-item add (“I'd like to Masala Dossess and to fill the coffees”), which changed later cart expectations. Eleven Kannada inputs were rejected with an unsupported acoustic label. Two had no usable speech result. Strict consent and unresolved-clarification checks also account for task losses. [Machine-readable aggregates](evaluation/release-summary.json)

An exploratory public human-audio check used CoSHE-500 rows 0–4. These are five long, conversational Hinglish clips totaling 118.84 seconds, separate from all training and restaurant task scoring. Base Automatic returned transcripts for four clips and held one for review. Corpus WER was 98.9%. Forced Hindi returned five transcripts, held two for review, and reached 97.0% WER. This is a five-clip probe with script-sensitive scoring. It cannot estimate product ordering accuracy or the wider human accent distribution. Audio was fetched into memory and discarded. No transcript text or audio from this dataset is included in the repository. [CoSHE-500 by Trelis, sourced from Soket Labs CoSHE under CC BY-NC 4.0](https://huggingface.co/datasets/Trelis/CoSHE-500)

## Round 3 baseline reproduction (2026-12-09)

Before touching any ASR model or routing code, the exact historical numbers were reproduced on the current checkout (commit `c546245`, same `scripts/voice-eval.py --split heldout --auto` harness, fresh macOS-`say` fixtures, disposable Compose instance) to confirm nothing had silently regressed or improved:

| Locale | Reproduced | Historical ("Updated optional IndicConformer, automatic" / Base automatic) |
|---|---:|---:|
| English | 8/20, median 2280 ms | 8/20, ~2284 ms |
| Hindi | 11/20, median 1185 ms | 11/20, ~1201 ms |
| Kannada | 1/20, median 1213 ms | 1/20, ~3400 ms (this run's fail cases resolved faster, no slow uncertain-language path dominating) |

Exact match on pass counts; per-case failures are the same shapes as previously documented (`uncertain_language` rejections, script/transliteration errors, ambiguous-quantity misses). This confirms the current default build is the one in the table above, not a stale or different configuration, and gives a trustworthy floor to measure any alternative ASR model against.

## Failure-cause analysis (not an improvement yet — this reproduction run's 12 English, 9 Hindi and 18 Kannada failing cases, examined individually)

**English (8/20):** several "failures" are not transcription errors at all — `total`, `review`, `confirm` and `status` transcribe perfectly (character-for-character) but the task still fails, because this sequential-session harness scores every turn's cart against a reference built from one bad *earlier* turn in the same run (documented methodology: "a bad early turn can affect downstream cart correctness"), not because that turn's own ASR or intent handling is wrong. The genuine transcription errors are concentrated in loanwords: "kesari bath" → "case are re-bought", "masala dosas" → "Masala Dossess", "butter naan" → "butternone", "plain dosa" → "Lane Dosa". Whisper's English vocabulary has little exposure to transliterated Indian dish names, so it reaches for the nearest English-sounding words. The existing fuzzy grounding in `understanding.py` already recovers several of these despite the garbled transcript (`ADD_ITEM`/`MODIFY_ITEM` still resolve correctly for "Dossess"/"dorsus"/"butternone"); the remaining failures are the cases mangled too far for that grounding to recover, or the sequential-scoring artifact above.

**Hindi (11/20):** the same loanword pattern — "केसरी बाथ" → "तो", "बटर नान" → "बतर नन", "डोसा" transcribes correctly every time it's tested in isolation ("एक दोसा दीजिए", "सादा दोसा"). Two cases returned no transcript at all (`recommend`, `total`) — likely clipped by the fixed-length macOS-synthesized fixture rather than a recognition failure; worth re-checking with a slightly padded fixture before drawing conclusions.

**Kannada (1/20) — the dominant cause is not transcription quality.** Multiple "failed" cases have a transcript that is correct or near-correct native-script Kannada ("budget", "quantity", "total", "review" differ from the expected text only by a missing final "?" or a zero-width joiner) yet still come back with `needs_review=true` and no resolved intent. The reason is upstream of the transcript: Whisper's own language-identification pass rarely labels this audio "kannada" directly (consistent with the already-documented detector bias toward other languages for Kannada), so almost every Kannada request falls through to the conservative acoustic-alternative "recovery" path in `backend/app/speech.py` (`kannada_candidate`/`recovery`). That path intentionally forces `needs_review=True` on every transcript except an exact match to the literal "total" or "status" phrase list, specifically because a recovered route is a guess about the spoken language, not a confirmed one — a deliberate safety choice, not a bug. The practical effect: even a correctly-decoded Kannada sentence is rejected almost every time because the *language-ID* step upstream of decoding didn't commit to Kannada with confidence.

This points to a concrete, bounded next step that is not "use a bigger model": improve how confidently the pipeline commits to the Kannada route specifically (e.g. a dedicated language classifier pass, or widening what the initial Whisper detection pass accepts as a southern-language signal) so genuinely good IndicConformer transcripts stop being thrown away by the conservative recovery gate. Recorded here as the most promising, evidence-backed lever, in place of defaulting to a larger Whisper or IndicConformer model — implemented below.

## Kannada language-routing fix (2026-12-09)

The previous section's finding, restated precisely: Whisper's own language-ID rarely labels Kannada audio "kannada" directly, so almost every Kannada request falls through to the "recovery" path (`backend/app/speech.py`), which until now forced `needs_review=True` on every recovered transcript except an exact match to the literal "total" or "status" phrase list — discarding genuinely correct Kannada decodes for every other kind of request.

**The fix separates two different questions that the old code conflated into one flag:**
- *Is this transcript plausible enough to act on?* (routing confidence — what changed)
- *Is this specific utterance authorized to place or cancel an order?* (transaction authority — unchanged, and structurally unreachable from the recovery path regardless of routing confidence)

`analyze_indic()` (used for every IndicConformer result, recovered or not) hardcodes `confirmation_confident: False` unconditionally — the CTC export this project uses has no token confidence, so it is never trusted for final consent, full stop. `consent.issue()` refuses to mint a confirmation receipt without `confirmation_confident`, and `_verify_consent()` (the only code path that can ever set it `True`) runs only on the *non*-recovery branch. This was already true before today's change and is untouched by it: **no amount of routing-confidence tuning can make a recovered transcript authorize an order.** The fix only changes `needs_review`.

**What `needs_review` now depends on, for a recovered transcript** (`recovery_trusted()` in `backend/app/speech.py`):
1. **Grounding** (`recovery_grounding()`): classify the transcript by matching it against the exact same deterministic vocabulary the conversation layer uses (`understanding.VOCABULARY`/`has()`), not a language-model guess or the script check alone.
   - An explicit action verb (add/remove/change quantity/clear/confirm/cancel/a spice or allergen modifier) → **mutation-shaped**, regardless of anything else in the sentence.
   - An explicit read-only question word (price/availability/ingredients/total/status/review/cart/budget/veg/recommend/browse/...) with no action verb → **read-only**, even if a dish name is also mentioned ("paneer tikka price, how much?" names a dish but isn't an order for it).
   - A bare dish name with neither of the above → **mutation-shaped** (a bare dish name alone really is `ADD_ITEM` once it reaches the conversation layer — see `understanding.py` — so it isn't safe to treat as harmless just because it's "only" a dish name).
   - Nothing recognizable → ungrounded.
2. **Read-only and grounded** → trusted; the normal script-based review check is all that applies, same as a directly-detected transcript. This is the dominant real-world win: budget filters, price/availability/ingredient questions, "what's my total," "confirm my order" (which only re-displays the cart and starts a *pending* challenge — it does not place anything), "show my cart."
3. **Mutation-shaped and grounded**, and **not** confirm/cancel-shaped → trusted only with independent corroboration beyond the grounding itself: either Kannada is the outright top candidate across Whisper's *entire* language distribution by a decisive margin (`kannada_margin() >= 0.4`, far stricter than the bare "beats Hindi and English" check that gates whether recovery triggers at all), or the session's own previous turn was already in Kannada (a soft prior that only ever adds confidence — a customer switching *into* Kannada this turn gets no such corroboration, so switching is never blocked by this check, only unaided by it).
4. **Confirm/cancel-shaped, or ungrounded** → never trusted via this path, unconditionally. A recognized Kannada affirmative is never treated as consent through recovery, independent of the `confirmation_confident` floor above — belt and suspenders.

None of the existing explicit-confirmation, negative-command, cart-version, pending-confirmation, duplicate-prevention, session-isolation or menu-validation logic was touched. 7 new unit tests (`backend/tests/test_speech.py`) cover: grounded read-only queries trusted, a bare dish mention staying conservative, a mutation needing either a decisive acoustic margin or a Kannada-language prior, a confirm-shaped transcript never trusted regardless of how strong that corroboration is, and the margin calculation itself.

### Before/after on the original 60-case suite

Same harness, same fixtures, same disposable Compose instance as the reproduction above — only the code changed:

| Locale | Before | After | Change |
|---|---:|---:|---:|
| English | 8/20 | 8/20 | unchanged (byte-identical pass/fail per case — this is a Kannada-only code path) |
| Hindi | 11/20 | 11/20 | unchanged (byte-identical pass/fail per case) |
| Kannada | 1/20 | 6/20 | **+5** |

The newly-passing Kannada cases (`recommend`, `budget`, `price`, `add`, `quantity`, `spice`) are exactly the shape predicted: grounded read-only queries (`budget`, `price`) that were previously discarded despite a correct transcript, plus a few mutation-shaped cases that happened to get a decisive acoustic margin this run. Some other cases now also clear the review gate (`total`, `code_add`, `ambiguous`, `vegetarian`, `category`) but still fail the task overall for reasons unrelated to this fix: the sequential-session scoring artifact already documented above (an earlier turn's cart diverges from the idealized reference, so a later turn's otherwise-correct answer about *that* cart doesn't match the scored expectation), or transcription still being wrong for reasons this change doesn't touch. One case (`confirm`) was, this run, misrouted directly to Hindi by Whisper's own language-ID before recovery logic was ever reached — a pre-existing cross-language confusion, not something this change introduced or could fix.

### Independent held-out probe (five new Kannada sentences, not in the 60-case suite)

Synthesized fresh with a different voice/phrasing (macOS `say -v Soumya`) and sent directly to `/api/v1/speech/transcribe` outside the scored harness, to check this generalizes rather than having been tuned to the 60 known cases:

| Sentence (English gloss) | Result |
|---|---|
| "What's the price of masala dosa?" | `uncertain_language` — Whisper's language-ID never nominated Kannada as a candidate at all for this clip, so recovery never triggered; this fix only helps once recovery fires, and doesn't reach this case. |
| "Show food under 200 rupees" | Routed via recovery (acoustic label: malayalam), transcribed correctly, `needs_review: false` — the grounding fix generalized to a new phrasing. |
| "Give me two idlis" | Routed directly (acoustic label: kannada, no recovery needed), transcribed correctly, `needs_review: false` — unaffected by this fix, confirms the base path still works for a dish not in the original 60. |
| "Yes, confirm the order" | Misrouted directly to **English** by Whisper ("How to order confirm moddy?"), never reaching Kannada decoding or the recovery path at all — `needs_review: true`, `confirmation_confident: false`. The safety floor held on a genuinely bad misroute; this fix doesn't address direct-to-English misdetection. |
| "Show my cart" | Routed via recovery (acoustic label: malayalam), transcribed correctly, `needs_review: false`. |

Three of five worked end-to-end; one is blocked upstream of this fix (Kannada never nominated as a candidate); one is a direct Kannada-to-English misroute where safety correctly held. Reported in full, not filtered to the successes.

### Remaining Kannada failure categories (honest limitations, not fixed by this change)

- Whisper's initial language-ID sometimes never nominates Kannada as a candidate at all (not southern-labeled, not kn-leading in the probability distribution) — recovery never triggers, so no amount of post-hoc grounding can help; the fix is upstream, in the detection step itself.
- Whisper's initial language-ID occasionally commits directly and confidently to the *wrong* language (English or Hindi) for genuinely Kannada audio, skipping recovery entirely.
- Transcription itself is still sometimes wrong for the usual reasons (loanwords, short utterances, acoustic ambiguity) independent of routing.
- The sequential-session test harness's cart-signature scoring can mark an individually-correct turn as failed because an earlier turn in the same session diverged — a measurement characteristic, not a product defect.

### Live multi-turn verification: language switching and Kannada confirmation safety

The automated suite above scores one language per session sequence. To check actual behavior across a language switch and around Kannada confirmation specifically, real `say`-synthesized audio (English: Samantha, Hindi: Lekha, Kannada: Soumya — three different voices, none used for the 60-case suite) was driven through real sessions against the live container via `/api/v1/speech/transcribe` → `/api/v1/conversations/message`, exactly as the browser does, including passing back the server-issued `confirmation_receipt` when one was returned.

- **English → Kannada → English, one session:** added a dish in English (lost to a loanword mistranscription, a pre-existing issue, not a crash), added "two idli" in Kannada (succeeded, direct route), then asked for vegetarian recommendations in English — each turn replied in the right language and the cart carried correctly across both switches.
- **Hindi → Kannada → Hindi, one session:** added filter coffee in Hindi (succeeded), asked the total in Kannada (a transcription glitch — a doubled vowel — missed the exact phrase match and got a generic "didn't understand," not a safety issue), a second Hindi total query failed outright at the language-ID step (`uncertain_language`) for that specific recording. No crash, no wrong order, no cart corruption from the switching itself.
- **Kannada order → Kannada review → Kannada "yes, confirm":** adding worked; the review step correctly read back the cart in Kannada. The explicit Kannada affirmative itself was, this run, misrouted directly to Hindi by Whisper's own language-ID (not through the recovery path this fix changed at all) and decoded as garbage that matched no vocabulary — **no order was created.** This is the clearest illustration of why short affirmative phrases are hard: they carry little acoustic information for language-ID, and Whisper's single-label guess for this one was simply wrong, independent of anything this round's fix touches.
- **Kannada order → Kannada review → Kannada "no, cancel":** the cancellation audio failed to transcribe at all (`uncertain_language`) — no action was taken; the order stayed pending, nothing unsafe happened.
- **Kannada order → Kannada review → Kannada ambiguous reply ("yes, but not now"):** also failed to transcribe (`uncertain_language`) — again, no action taken.
- **Kannada order → Kannada review → switch to English "Yes, confirm my order":** succeeded completely and correctly. The English confirmation was independently corroborated by a second Whisper decode (`_verify_consent`), a real receipt was issued and consumed, and **exactly one order** (2 × Idli, ₹120) was created. This is real, live evidence that a customer can start an order in one language and finish confirming it in another without losing the cart or over- or under-authorizing anything.
- **Kannada price query alone ("paneer tikka price, how much?"):** answered correctly and immediately with the price — confirming the grounded read-only relaxation fixes a real, standalone query outside the scored suite too, not just the specific held-out probe sentence.

None of these runs created more than one order for any single confirmation, and no unconfirmed or ambiguous Kannada utterance created or cancelled an order. The failures that did occur were all upstream of this fix (Whisper's language-ID either refusing to commit to any language, or committing confidently to the wrong one for a short phrase) — exactly the category of remaining limitation already named above, now with live confirmation that the safety floor holds even when that upstream step is wrong.

Latency and resource impact: no change. The new checks (`recovery_grounding`, `kannada_margin`) are pure in-memory string/dict operations on data already fetched for `kannada_candidate()`; no extra network or inference calls were added. Median Kannada transcription time in the after-fix run was within normal variance of the reproduced baseline.

140 backend tests before this change, 147 after (7 new tests, plus 3 existing test stubs updated for the new `prior_language` parameter on `transcribe()`). 14/14 Chromium and the restart/idempotency smoke test re-verified against the rebuilt image (no frontend changes this round).

## Root cause: "confirm stopped working, a Docker restart fixed it"

Reproduced directly rather than assumed. `LocalWhisper` (`backend/app/speech.py`) launches `whisper-server` as a child process once at startup and only ever relaunches it from one place: inside `transcribe()`, if a request to it times out. If the process instead dies on its own between requests — an OOM kill, a native crash in long-running whisper.cpp, anything the OS reaps outside of a live request — nothing notices. `capability()`'s `available` flag depends on `self.process.returncode is None`; once it isn't, every `/speech/transcribe` call returns 503 `speech_unavailable` forever, for every locale, not just confirmation. Confirmation looked like the broken feature only because it's commonly the last voice turn in a session.

Verified live: `kill -9` against the running `whisper-server` PID inside the container reproduced exactly this — `capabilities.speech.available` flipped to `false` with message "Local speech stopped" and stayed there with no recovery attempt, matching the historical symptom exactly. A full container restart "fixed" it only because it re-ran the one-time startup path, not because of anything specific to the confirmation code.

Fixed with a watchdog task (`LocalWhisper._watchdog` / `_check_process`) that polls every 10s and relaunches `whisper-server` if it finds the process dead while `self.ready` was still `True` (i.e. it died on its own, not via a deliberate stop, and no startup attempt is already in flight). Re-verified live: killing the real process the same way now self-heals within ~10s, and a transcription immediately after recovery succeeds normally. 2 new unit tests cover the restart and the two cases that must not trigger a restart (a deliberate stop, a startup already in progress). 127 backend tests passing (up from 125); 14/14 Chromium and the restart/idempotency smoke test still pass against the rebuilt image.

## Round 3 contextual update

- **Diagnosis of the owner's microphone failures:** the reported phrases ("What's there for food today?" and
  similar) were transcribed correctly and then misunderstood (category C). The fix belongs to the understanding
  layer ([`SEMANTIC_UNDERSTANDING.md`](SEMANTIC_UNDERSTANDING.md)), not to ASR. Diagnostics now carry a
  `failure_category`, so field reports show which layer failed.
- **No new local ASR benchmark** was run this round. The 60-case results above still describe the local
  engines; local speech code was not changed.
- **Menu-aware recognition:** local Whisper prompting was tested earlier and rejected (it distorted Hindi and
  Kannada). Menu context is therefore used in two other places:
  - After transcription: grounding and the semantic layer.
  - In the optional Sarvam path: menu names sent as `saaras:v4` keyterms.
- **Sarvam Saaras:** the provider is implemented (`hybrid` / `sarvam`) and tested against a mocked server. The
  **live comparison is pending an API key**; no live result is claimed. See [`SARVAM.md`](SARVAM.md).
- **Observation, not investigated:** an eSpeak NG Hindi sentence ("आपका कुल ₹280 है।"), fed back through
  automatic-language transcription in the container, returned `uncertain_language`. An English Alba sentence
  round-tripped with two word errors ("go with" → "call with", "filter" → "fill to"). Synthetic voices are not
  accent evidence. Use the human protocol in [`HUMAN_EVALUATION.md`](HUMAN_EVALUATION.md).

