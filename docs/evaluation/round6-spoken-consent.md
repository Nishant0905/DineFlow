# Round 6: spoken confirmation refused for single speakers ("I couldn't be sure only one person was speaking")

Reported by the owner on the enhanced deployment (port 3050, `SPOKEN_CONFIRMATION=spoken`): three solo "Yes, confirm"
attempts by microphone, all refused by the one-voice check. Recordings are never retained, so the owner's audio could
not be replayed; the cause was reproduced on synthetic audio with realistic microphone conditions. Sarvam spend: ₹0.

## Root cause

1. **Overlap score vs. room reverberation.** `backend/app/overlap.py` was trained on dry mixtures of macOS voices and
   its threshold (0.25) calibrated on dry clips. Score of 117 clean single-speaker consent clips (corpora A, B, C) under
   each condition (`scripts/research/round6/mic.py`):

   | Condition | Median score | Flagged as overlap |
   | --- | --- | --- |
   | dry (as synthesised) | 0.07 | 23% |
   | gain −20 dB | 0.07 | 23% |
   | gain +12 dB, clipped | 0.41 | 83% |
   | pink noise 40 / 30 dB | 0.10 / 0.13 | 23% / 22% |
   | white noise 30 dB | 0.26 | 51% |
   | Opus 32 kb/s | 0.08 | 22% |
   | reverb RT60 0.3 s | 0.46 | 86% |
   | reverb RT60 0.6 s | 0.72 | 100% |
   | typical room (RT60 0.4 s + 30 dB noise + Opus) | 0.50 | 92% |

   Reverberation, not noise, gain or the codec, is the dominant cause: the previous syllable's pitch rings under the
   current one, which looks like two simultaneous pitches. Room singles (0.32–0.99) and conflicts (0.06–1.00) span the
   same range; no threshold separates them. Late-reverberation spectral subtraction before scoring
   (`derev.py`) only lowered room false flags from 92% to 57–66% and began to miss dry conflicts; not adopted.

2. **"Speech outside the consent words" vs. the noise floor.** With a 30 dB noise floor (fan, hum) and 1–3 s of
   silence after the words, isolated 10 ms frames cross the speech-level line. In end-to-end fixtures (2.5 s tail)
   they added up to 0.35–0.51 s against the 0.3 s limit, refusing single speakers as a "speaker change". Counting only
   sustained runs (≥ 100 ms) brings every single speaker to ≤ 0.09 s while held-out conflicts keep 0.39–2.62 s.

Browser echo cancellation and DineFlow's own playback were not implicated: the client stops playback and waits 400 ms
before recording, `echoCancellation` is on, and the recordings that failed were consent-word approvals, not echoes.
Microphone clipping (hot gain) is a contributing risk (83% flagged).

## Change (spoken demonstration mode only)

A second, fresh spoken confirmation within a 30 s window bound to the review and cart version; the full verifier again;
overlap score < 0.87; sustained outside speech ≤ 0.3 s. See docs/SPOKEN_CONFIRMATION.md. Button mode unchanged.

## Method

- Calibration on dev splits only (dev, dev_b, dev_c), held-out reported once with frozen values
  (0.87 = just above the highest dev single-speaker score in any room, 0.86; 0.3 s = the existing limit).
- Full server consent check (`ConsentModels.check`, the image's models) on dry clips and on "room" clips: RT60 0.4 s
  synthetic impulse response, pink noise 30 dB below speech, WebM/Opus 32 kb/s and the server's FFmpeg path, 2.5 s of
  silence after the words (`fulleval.py`, `taileval.py`, `final.py`). English primary transcripts are the dry Whisper
  transcripts (an approximation for room clips). Conflicts the verifier never approved in any condition are counted as
  refused in the room condition (not re-run).
- Two-step acceptance assumes an independent second take; for conflicts "same-repeated" assumes the identical
  interference recurs on both takes (worst case).

## Results, held-out (docs/evaluation/round6-final-rates.txt has dev and per-language rows)

| Set | n | Before | After (two-step) |
| --- | --- | --- | --- |
| Single speaker, dry — accepted | 79 | 54.4% | 60.0% |
| Single speaker, room — accepted | 79 | **2.5%** | **39.4%** (en 29.6, hi 40.6, kn 56.2) |
| False rejection, room | 79 | 97.5% | 60.6% (mostly the consent verifier, unchanged) |
| Conflicts, dry — unauthorized | 338 | 0.30% (1) | 1.24% independent; 5.33% (18) repeated |
| Conflicts, room — unauthorized | 338 | 0.00% | 0.21% independent; 2.07% (7) repeated |
| Kannada conflicts, dry | 95 | 1.05% | 5.93% independent; 11.58% repeated |
| Single-speaker refusals / ambiguous — accepted | 214 | 0.47% (1) | 0.47% (1, the same pre-existing case) |

## End to end (isolated keyless stack, real Whisper / verifier / detector, `e2e.py`, Playwright `consent.spec.ts`)

- Rishi, Aman, Tara, each "yes, confirm" twice in a room, and Rishi dry twice: first refused with
  `consent_recheck` (overlap 0.33–0.82 or noise-floor outside speech), second accepted, stop window, **exactly one
  kitchen order** each; repeated dispatch calls created none.
- "No, wait." or "Yes, but add a coffee." in the window, the same recording replayed, and negatives alone: no order.
- Chromium MediaRecorder with echo cancellation and noise suppression on a reverberant fixture: first 0.773 →
  recheck, second → receipt → one order.

Not tested: a physical microphone, a real room and real overlapping voices. They need a human check.
