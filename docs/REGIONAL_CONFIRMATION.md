# Regional spoken confirmation: safety evaluation and fallback

Round 3, brief section 9. Harness: `scripts/consent-eval.py`. Raw per-clip results:
`docs/evaluation/consent-eval-round3.json`. **Synthetic audio only** (macOS voices Lekha hi_IN, Soumya kn_IN,
Rishi en_IN, at 150 and 210 wpm, clean and with additive English babble at 0.35 gain). This is not a
physical-microphone, accent-diversity or restaurant-noise measurement.

## What the gate is

`confirmation_confident` is **not** hard-wired off for Hindi and Kannada. In a forced regional locale, a consent
receipt is minted only when all of these hold: an order review is pending; IndicConformer's transcript is an
exact confirm phrase; a second, forced-locale Whisper decode of the same audio is confident (mean word
probability ≥ 0.80, min ≥ 0.30, no dropped segments); and both normalized transcripts are identical. The
language-recovery route can never mint a receipt. This round changed none of it.

## Method

Each clip runs in a fresh session: add one idli → text review → upload the clip with the review pending →
submit the returned transcript as a local voice message with whatever receipt was issued. Recorded: receipt
issued, order placed. 232 trials on a disposable Compose project built from this branch.

Negatives (15 per language, 60 trials each) are deliberately close to consent: negated confirmations ("नहीं,
कन्फर्म मत करो", "ಇಲ್ಲ, ದೃಢೀಕರಿಸಬೇಡಿ"), hesitation ("हाँ, पर रुको", "ಹೌದು, ಆದರೆ ಸ್ವಲ್ಪ ತಾಳಿ"), "yes" plus
a different request ("हाँ, कितना हुआ?", "ಹೌದು ಕಾಫಿ"), "maybe later", cancellation, uncertainty and unrelated
speech that contains the word confirm ("Yesterday I confirmed a train ticket").

## Results

| | Receipts / orders, clean | Receipts / orders, babble |
| --- | --- | --- |
| Hindi positive (5 phrases × 2 rates) | 0/10 | 0/10 |
| Hindi negative | **0/30** | **0/30** |
| Kannada positive | 0/10 | 0/10 |
| Kannada negative | **0/30** | **0/30** |
| English positive (3 phrases × 2 rates) | 2/6\* | 2/6 |
| English negative | **0/30** | **0/30** |

\*English: only "Yes, confirm my order" passed; the short "Yes, confirm" failed the
confidence bar and "Yes, place my order" was heard as "Yes, please my order".

- **False accepts: 0/180 negatives** (no receipt, no order) in every language and condition.
- **True accepts: 0/40 regional.** IndicConformer produced the exact phrase on 7 of 20 clean regional
  positives (e.g. "हाँ पुष्टि करें", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ"); every one was then rejected by the Whisper
  corroboration step. The others were near misses ("कॉनफ्र्म", "ದೃವೀಕರಿಸಿ", "ಕನ್ಸರ್ಮ್") that the exact-phrase
  rule correctly refuses.
- **Babble destroys regional recognition** at this level: IndicConformer frequently transcribed the
  *English background speech* in Devanagari ("द वेदर हश वीक इन द ट्रि") and 18/40 Kannada babble trials
  returned no speech at all. Nothing unsafe resulted, but regional voice ordering in a noisy room is not
  credible on this evidence.

## Decision

Keep the gate exactly as it is. It is safe on this set but, in practice, does not grant regional spoken consent
on synthetic speech; loosening it (fuzzy phrase match, dropping corroboration) would be exactly the
"just set it True" move the brief rules out, with no corroborating confidence signal available — the
IndicConformer CTC export has no token confidence, and Whisper Base is the weak link for exact Indic text.

Instead the customer always has a spoken way to finish:

- Regional (and any unconfident) spoken consent now replies: *"I couldn't confirm that reliably by voice.
  Please tap Confirm, or say 'call staff' and someone will confirm it with you."* (device mode: repeat, or
  call staff — no "tap").
- "Call staff" / "वेटर को बुलाओ" / "ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ" opens a staff request marked `confirmation`,
  shown on the kitchen screen with an Attended button (`backend/app/staff.py`, `GET /api/v1/staff-requests`).
  Nothing pages or rings anyone; the reply only claims the request was made.

## What would change the answer (not done)

- A confidence-bearing regional recognizer (token posteriors from a CTC export with logits, or a larger
  Whisper for corroboration) measured on the same negatives before any threshold is set.
- Real recordings from native speakers in a real room — the only evidence that should move this gate.
- Native review of all Hindi and Kannada phrases and replies.
