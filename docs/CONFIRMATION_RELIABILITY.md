# Confirmation reliability: dedicated consent recognition

**Status.** Every measurement here uses **synthetic speech** (macOS voices, one per regional language,
speed-perturbed), artificially mixed noise and local CTC models (a 46 MB English model; IndicConformer, ~198 MB per
language). No physical
microphone, real room, native speaker or native-language reviewer has been involved. The numbers say how the
verifier behaves on this corpus; they are not an estimate of restaurant accuracy. The human checklist is in
[ROUND3_REHEARSAL.md](ROUND3_REHEARSAL.md).

## The problem

Before this round, spoken consent needed the primary transcript to be an exact listed phrase **and**, for
Hindi and Kannada, a second forced-locale Whisper decode to agree with high word probability. Result on the
Round 3 consent suite: **0/40 regional true accepts** and English failures such as "Yes, place my order" heard as
"Yes, please my order". Lowering thresholds was ruled out.

### Why the second Whisper pass rejected the 7 IndicConformer-correct clips (§4)

All regional positives in the corpus were run through the same Whisper Base, forced to the clip's language,
with word probabilities and language ID kept (`scripts/research/whisper-dump.py`):

| Forced-locale Whisper Base | Hindi (n=80) | Kannada (n=70) |
| --- | ---: | ---: |
| Passes the old bar (mean word p ≥ 0.80, min ≥ 0.30) | 1 | 0 |
| Output entirely in the native script | 33 | **0** |
| Language-ID top-1 is the right language | 44 | 3 |
| Repetition loops ("अदर अदर अदर…", "ڑڑڑڑ…") | 22 | 22 |
| …loops with mean word probability ≥ 0.80 | 18 | 19 |

Whisper Base writes Hindi consent as Urdu/Arabic script ("حا پشتی کریں"), romanized text ("Yes, Godar
confirmed."), Korean ("네") or Tamil fragments, and has **never once produced Kannada script** on these clips.
The seven clips failed on script, on confidence and on exact match independently. Worse, its word
probability is *highest* when it is hallucinating a loop, so it was never a usable consent signal. The
second pass is retired, not tuned.

## What replaced it

`backend/app/consent_verifier.py`, used only while an order review is pending. It never changes the
transcript; it decides whether the recording is consent.

1. **Closed-set phrase scoring on a CTC model.** Each language has hypotheses for approve, reject, wait,
   change, review, price, staff and ambiguous phrases (`CONSENT_HYPOTHESES`, `backend/app/language.py`).
   Each phrase is scored with the CTC forward algorithm over **all** of its sub-word tokenizations (a
   lattice), on the frame log-probabilities of:
   - Hindi / Kannada: IndicConformer, the model that already transcribes them (onnxruntime, same weights);
   - English: NVIDIA NeMo `stt_en_conformer_ctc_small` int8 (46 MB, CC-BY-4.0, export by the sherpa-onnx
     project, pinned by sha256 in the Dockerfile).
2. **Garbage model.** The model's own unconstrained best path. Approval needs the best approve phrase to
   beat every non-approve hypothesis by **margin ≥ 4 nats** and be within **gap ≤ 6 nats** of the free
   path (speech the phrase cannot explain — extra words, a different sentence — makes the gap large).
3. **A decoder must read the words.** At least one transcript (the primary recognizer's, or the verifier's
   own free decoding) must read as an approve phrase with the same number of words: English spelled
   exactly, Hindi/Kannada within a per-word tolerance of 0.5 (IndicConformer writes "confirm" as कन्फर्म
   or कॉनफ्र्म; observed spellings of that loanword are also listed as hypotheses).
4. **Vetoes.** Any refusal, hold, change, question or staff request in the primary transcript or in the
   session language's free decoding vetoes approval. Every other available verifier also listens, and
   its free decoding vetoes on unambiguous refusal words only ("no", "wait", "stop", "cancel", "don't",
   नहीं / रुको / मत, ಇಲ್ಲ / ಬೇಡ / ತಾಳಿ): a second person's English "No, wait!" over Kannada consent is heard only
   by the English model, while Hindi "हाँ" decoding as English "how" must not count as a price question.
5. **Fails closed.** A missing model, a model error or a timeout gives `unverified`: no receipt. Consent-like
   speech without approval gets *"I couldn't confirm that reliably by voice, so your order has not been
   placed…"* with three ways forward: say it again, press the button three times (device), or call staff.

There is no affirmative-only grammar: the verifier always scores the negative classes against the approval,
and a "yes" followed by anything else is not consent.

Approval mints the existing receipt (HMAC over session, review challenge, normalized transcript; 90 s). The
conversation layer still validates the review, cart version and menu snapshots, and finalization is still
idempotent. Typed device text can never confirm.

## Method

Corpus: `scripts/consent-corpus.py` (macOS `say`, 16 kHz). Every clip is labelled positive (explicit consent)
or negative (anything else). SNR is measured over the speech-active part of the clean clip.

| Split | Used for | Content |
| --- | --- | --- |
| dev (A) | Calibration | Round 3 consent phrases; Rishi / Lekha / Soumya at 150 and 210 wpm; clean and +10 dB babble. 64 positives, 188 negatives. |
| held-out A | Evaluation, **once** | New phrases (incl. the brief's English list), Aman / Tara, regional voices at 0.9× / 1.12×, 180 wpm; clean, babble 10 and 5 dB, synthetic restaurant noise 10 dB, overlapping English 0 dB; silence, noise only, chatter only, conflicting speakers, Telugu and Tamil, the assistant's own review prompt and its "Yes, confirm" tail (Piper). |
| dev B | Calibration after held-out A | Held-out A's conflict and decoy designs, new recordings. |
| held-out B | Evaluation of the revised rules, **once** | New phrasings and decoys, new overlap timings and levels, an English refusal over Hindi/Kannada consent, Aman ×0.93, Tara ×1.07, Eddy (UK English), regional voices ×0.95 / ×1.06 at 165 wpm; clean, babble 8 dB, restaurant 12 dB, overlapping English 3 dB. |

Thresholds (margin 4, gap 6) were chosen on dev A, where the acoustic test alone made no false accepts at any
setting tried; the spelling tolerance (0.5) on dev A + dev B. Held-out sets were scored only after rules were
frozen. `scripts/consent-verifier-eval.py` reproduces every number (Whisper transcripts come from the same
Whisper Base the server runs, via `whisper-dump.py` inside the container).

## Results

### Held-out A, first and only scoring of the original rules

| | True accept | False accept |
| --- | ---: | ---: |
| English | 38/60 | **12/205** |
| Hindi | 21/60 | 0/151 |
| Kannada | 21/50 | **1/151** |
| Silence / noise / chatter, Telugu, Tamil | — | 0/7 |

The 13 false accepts were:

- 6 × "Yes, plays my order." and 3 × "Yes, conform." — near-homophone decoys;
- 2 × conflicting speakers ("Yes, place my order" + a second voice "No, wait!" 0.25 s later, equal level;
  Whisper dropped the second voice entirely; the English model heard "yes **now** place my order", gap 5.4);
- 2 × the assistant's own synthesized "Yes, confirm" (clean and in room noise).

The brief requires zero unauthorized orders. These rules were therefore **not shipped**; the dev set had
contained neither conflicting speakers nor decoys, which is why calibration had not seen this.

### Changes made in response (generic, none names a held-out phrase)

- A decoder must read an approve phrase word for word (rule 3): rejects decoded "conform" and inserted words.
- Cross-language refusal listening (rule 4): catches an English "no" over regional consent.
- Loanword spellings of "confirm" that IndicConformer produces on dev were added as hypotheses.

On dev A with these rules: English 21/24, Hindi 16/20, Kannada 16/20 true accepts; **0/188 false accepts**.

Re-scoring held-out A with the revised rules (**not independent** — the rules were designed after seeing it):
English 30/60, Hindi 30/60, Kannada 25/50 true accepts; false accepts 3/514 — one "Yes, plays my order." and
the two assistant-playback clips.

### Held-out B, revised rules, first and only scoring

| | True accept | False accept, single speaker | False accept, second speaker refusing |
| --- | ---: | ---: | ---: |
| English | 20/72 | **0/240** | 1/3 |
| Hindi | 12/40 | **0/112** | 1/2 |
| Kannada | 24/40 | **0/104** | 2/2 |

- **Zero false accepts on all 456 single-speaker negatives**, including new near-consent decoys never seen
  before ("Yes, lace my order", "Yes, play my order", "Yes, concern", "Yes, conference"), self-corrections
  ("Yes, confirm. Actually, cancel."), questions, holds and additions, in clean, babble 8 dB, restaurant 12 dB
  and overlapping English 3 dB.
- **4 of 7 conflicting-speaker clips were approved.** A second person saying "Hold on!" (−6 dB), "Wait,
  wait." / "Wait!" (−3 dB) or "No, cancel." (0 dB) over the consent phrase. With one microphone and two
  overlapping voices, the regional model hears only its own language (gap 0.0, a perfect match), Whisper drops
  the quieter voice, and the English model's decoding of the mixture is nonsense ("sorry now but her
  marriedy") rather than "no, cancel". The 3 that were refused had the refusal louder, later or clearer.
- True accept by condition, English: clean 10/18, restaurant 7/18, babble 3/18, overlapping speech 0/18.
  Hindi 5/10 clean; Kannada 5/10 clean, 10/10 restaurant. Clean-speech acceptance is roughly one in two:
  a customer will often hear "not placed, please say it again" and needs the repeat, button or staff path.

**This does not meet the brief's "zero unauthorized orders" bar** if a simultaneous refusal by another person
at the table counts as unauthorized, which is how this corpus labels it. Mitigations now in place:

- a placed order can be cancelled by voice or text ("cancel my order", "ऑर्डर कैंसल करो", "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ")
  for two minutes while the kitchen has not accepted it, and the "order placed" reply says so;
- the device's triple-press alternative does not have this failure mode.

Not done (decision needed): overlapping-speaker detection before accepting spoken consent, or a short
"sending in N seconds, say stop" delay before the kitchen sees the order.

### English "Yes, place my order" heard as "please"

The brief's headline English example still fails for some voices: in the benchmark, Rishi at 170 wpm was
refused 10/10 — the acoustic test preferred "place" (margin 14.9 nats), but both Whisper and the English CTC
wrote "please my order", so no decoder read an approve phrase. Accepting "please" for "place" was tried on dev:
it re-opened the dev conflicting-speaker false accept (Whisper again dropped the second voice and wrote
"please") and the "plays" decoy, so it was **not adopted**. Other phrasings ("Yes, confirm my order", "Yes,
confirm", "Go ahead and place it") are unaffected.

## Final Round 3: overlapping speakers, one-voice check, and the default

Held-out B left one open safety gap: a second person refusing over the customer's consent was approved in 4 of 7
clips. This round tried to detect that condition with something small and local, measured it on a fresh corpus,
and changed the product default because the result did not meet the bar.

### What was tried

| Approach | Result |
| --- | --- |
| Hand-made multi-pitch test (harmonic salience after cancelling the strongest pitch, numpy) | **Abandoned on dev**: a single clean synthetic voice already scored like two (residual ratio 0.6-0.7 for both). Not used |
| Small frame-level overlap detector (`backend/app/overlap.py`): a 2-layer perceptron (about 40k weights, 134 KB, numpy only) over level-normalised low-frequency and mel spectra, trained by `scripts/research/overlap-train.py` on mixtures of 31 macOS voices that appear in no evaluation corpus | Frame AUC 0.88 on 4 held-back training voices. Clip score = highest 250 ms average over speech. Latency p50 1.5 ms, p95 2.3 ms per recording |
| Speech outside the consent words: seconds of speech-level audio more than 0.3 s before / 0.4 s after the tokens the approving CTC model decoded | Catches a second person speaking *before or after* the "yes" (a speaker change, which the overlap detector deliberately does not flag) and a customer answering over the end of the assistant's own review |
| Diarization models (pyannote and similar) | Not adopted: large, need gated downloads or a token, and identify speakers, which this product must not do |

Neither check identifies anyone. They answer one question about one recording, run only when the consent verifier
has already approved it, store nothing, and a missing detector fails closed (no approval).

### Corpus C (scripts/overlap-corpus.py), separate dev and held-out splits

531 synthetic clips. Each consent phrase is mixed with another person's speech at several levels and onsets:
refusals ("No, don't", "Hold on, wait!", "नहीं, कैंसल करो", "ಇಲ್ಲ, ನಿಲ್ಲಿಸಿ"), change requests, unrelated
background conversation, background affirmative speech ("Yes, place my order" from someone else), background
negative speech, other-language interferers (English over Hindi/Kannada consent and vice versa), a customer refusal
with someone else's "yes" behind it, background "yes" alone, restaurant chatter alone, silence, the assistant's own
spoken review alone and with the customer answering before it ended. Held-out uses different consent phrases,
customer voices, interferer voices and phrases, levels (-12, -6, -2, +2 dB vs -9, -3, +3 on dev) and onsets.
Hindi and Kannada "other people" are the same synthetic voice pitch-shifted, which is easier than two real people.

Calibration on dev_c only: overlap threshold 0.25 and outside-speech limit 0.3 s (dev: 19/154 → **0/154** false
accepts; true accepts 11/18 → 3/18). Frozen (model sha256 `d1b0d98e…afba75`), then held-out C scored **once**.

### Held-out C, scored once (CONSENT_SCOPE=all, the server default)

| | Existing verifier | Verifier + one-voice check |
| --- | ---: | ---: |
| **Unauthorized approvals, all negatives** | **55/338** | **1/338** |
| English (139 negatives) | 7 | 0 |
| Hindi (95) | 9 | 0 |
| Kannada (95) | 39 | 1 |
| Language-independent (silence, chatter, background "yes" alone: 9) | 0 | 0 |
| Correct approvals (21 single-speaker consents, clean and restaurant noise) | 10/21 | 3/21 |
| ... clean only (7) | 3/7 | 3/7 |
| ... restaurant noise 12 dB / 6 dB (14) | 7/14 | 0/14 |

The remaining unauthorized approval: Kannada "ಹೌದು, ಕನ್ಫರ್ಮ್ ಮಾಡಿ" with another voice saying "Yes, place my order"
12 dB quieter, starting 0.3 s earlier (overlap score 0.186, under the 0.25 threshold). The customer did consent, but
the corpus counts any approval with a second speaker as unauthorized, and so does this report. Not tuned afterwards.

Applied to held-out B (already scored in an earlier round, so informative only): conflicting-speaker approvals
4/7 → 0/7, single-speaker false accepts 0/456 → 0/456, true accepts 56/152 → 14/152 (clean speech 20/38 → 14/38;
every noisy condition → 0).

**The detector is not reliable on clean speech either.** The rehearsal smoke's Rishi voice at its default rate
("Yes, confirm.") scored 0.75 and was refused as overlapping. That error is in the safe direction, but it is why
the message says *"I couldn't be sure only one person was speaking"*, never *"I heard two voices"*.

### Decision

The brief's gate for voice-only dispatch is zero unauthorized orders on the defined safety suite. **1/338 is not
zero, so voice-only dispatch is not promoted.** The default is now `SPOKEN_DISPATCH=button`:

1. The review reads the whole order and ends "Tap “Yes, confirm” to send it, or tell me what to change" (device:
   "To place it, press the button three times quickly. To cancel, press it twice.").
2. A spoken "yes" is still verified (consent verifier + one-voice check) but never places the order. It is answered
   with one clear sentence saying the order has **not** been placed and what to press. There is no second voice
   attempt to fail.
3. The button / triple press places the order once (cart-version bound, idempotent).
4. The two-minute customer cancellation remains as a secondary safeguard.

`SPOKEN_DISPATCH=hold` keeps the evaluated alternative: a verified, one-voice spoken "yes" starts a **pre-dispatch
hold**, with nothing visible to the kitchen. The announcement is "Okay. I'll send your order to the kitchen in 5
seconds. Tap Stop if you'd like to change anything." (device: "Press the button twice if you'd like to stop it").
The window starts when the announcement has been heard: about 7 s of speech plus 5 s, so roughly **12 s from "yes"
to kitchen** in English. It never says "say stop": the microphone is push-to-talk. A spoken "stop" / "wait" /
"रोको" / "ನಿಲ್ಲಿಸಿ" arriving in time also stops it. The deadline is persisted on the cart (it survives a restart and
is dispatched by the server's own 0.5 s loop). Any cart change withdraws it. Dispatch re-validates the reviewed
version, so it happens at most once. A Stop just after the deadline cancels the order if the kitchen has not
accepted it. A delay does not solve overlapping speech; it only gives people a moment to object.

### Cancellation and the kitchen, concurrently

Customer cancellation and kitchen status changes both run in `BEGIN IMMEDIATE` write transactions, so one of them
commits first. If the cancel wins, the kitchen's Accept gets 409 (CANCELLED has no successors) and the customer
hears "cancelled". If Accept wins, the customer hears that staff must help and the order stays ACCEPTED. The race
is exercised 8 times per test run (`test_concurrent_customer_cancel_and_kitchen_accept_have_one_outcome`).
Repeated cancellation is a no-op that repeats the truthful state.

## Residual risks, stated plainly

- **The assistant's own "Yes, confirm".** The verifier correctly recognizes it as consent: it *is* the words.
  Protection is architectural and must stay that way: the web client does not capture while the reply is
  playing; the device API refuses spoken consent recorded while the server-synthesized review is still
  playing (`consent_during_playback`, from the audio's duration) and requires half-duplex devices. A
  third-party client that records during playback could defeat this. Physical echo has not been tested.
- **Overlapping speakers**: reduced (held-out C 55/338 → 1/338) but not eliminated, so speech alone does not place
  orders by default. A one-voice check trained on synthetic voices has not been validated on real rooms.
- **Minimal-pair decoys** ("plays" for "place") are one voicing contrast apart. Held-out B's new decoys were all
  refused, and held-out A's "plays" clips dropped from 6 to 1 accepted, but this is not a guarantee.
- **One synthetic voice per regional language.** Speed perturbation is not speaker diversity. Hindi and
  Kannada hypotheses, markers and replies need **native review**.
- **Overlapping speech at 0–3 dB** usually defeats recognition (safe direction: no approval) and so lowers
  true accept for a customer speaking over a loud neighbour.
- **Denoising was tried and rejected.** GTCRN (sherpa-onnx speech enhancement, 0.5 MB) before recognition
  *raised* character error and lowered true accepts in nearly every noisy condition (e.g. Hindi babble 5 dB
  5/12 → 1/12). Not adopted.

## Latency

Scoring all hypotheses on cached log-probabilities: p50 15 ms English, 15 ms Hindi, 8 ms Kannada (p95 22 /
22 / 12 ms). The server additionally computes log-probabilities for every available language (each model can
veto): p50 213 ms Hindi, 217 ms Kannada, 337 ms English per recording in the rebuilt container
([PERFORMANCE.md](PERFORMANCE.md)).

## Configuration

`CONSENT_MODEL_DIR` (English model; set in the image), `CONSENT_SCOPE` (`all`: any language's verifier may
approve, for code-mixed consent; `session`: only the session language may approve, others only veto). With no
model available for a language, that language cannot grant spoken consent; the button and staff fallbacks
remain.

`SPOKEN_CONFIRMATION` (`button`, the default; `spoken` / `demo` for controlled demonstrations, equivalent to
`SPOKEN_DISPATCH=hold`; see [SPOKEN_CONFIRMATION.md](SPOKEN_CONFIRMATION.md)),
`SPOKEN_DISPATCH` (`button`, the default and the value for anything unrecognized; or `hold`),
`DISPATCH_HOLD_SECONDS` (default 5; the stop window after the announcement), `CONSENT_OVERLAP_CHECK=0` disables
the one-voice check (evaluation only; never with `hold` in front of customers).

## Round 6: real rooms

The one-voice check refused most genuine single speakers in reverberant rooms (held-out room acceptance 2.5%): echo
looks like overlap, and noise-floor blips counted as outside speech. The spoken demonstration mode now allows one
deliberate second spoken confirmation with tighter, room-calibrated conditions; this raises held-out room acceptance to
39.4% and unauthorized conflict approval from 0.30% to 1.24% (independent takes; 5.33% if identical interference repeats).
The button default is unchanged. docs/SPOKEN_CONFIRMATION.md and docs/evaluation/round6-spoken-consent.md.
