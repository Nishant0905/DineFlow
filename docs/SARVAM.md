# Optional Sarvam AI providers

**Status.** Implemented and tested against a mocked HTTP server.
- Round 3 (2026-12-10): evaluated live, about ₹4.08, at commit `9db9eb2`.
- Round 4: evaluated again, about ₹14.47 estimated, listed under [Round 4](#round-4-2026-12-10).
- Final voice round: about ₹29 estimated, mostly Bulbul in end-to-end speech runs (docs/NATIVE_LANGUAGE_RESPONSES.md).

Profiles, launch and privacy are in `DEPLOYMENT_PROFILES.md`. Hosted intelligence is in `NATURAL_LANGUAGE_AUDIT.md`
and `INTELLIGENCE_LAYER.md`. Languages are in `MULTILINGUAL.md`.

DineFlow stays fully keyless by default. Sarvam is never required: without `SARVAM_API_KEY`, or with
`STT_PROVIDER=local`, nothing is sent anywhere. Code: `backend/app/sarvam.py`. Tests: `backend/tests/test_sarvam.py`
(16 tests).

## Modes

| `STT_PROVIDER` | Behaviour |
|---|---|
| `local` (default) | Whisper + IndicConformer on the server. No network. |
| `hybrid` | Local first. The recording goes to Sarvam **only** when local speech failed, or when it is doubtful (wrong script, language inconsistent with the session, or not understood by the conversation layer). Disagreement is read back, never acted on (Round 4). Silence and invalid audio are never uploaded. |
| `sarvam` | Sarvam first, local whenever Sarvam is unavailable, over budget, rejecting the key, rate-limited or slow. |

`TTS_PROVIDER=sarvam` uses Bulbul v3, speaker `shubh`, for **every reply**: English (sent as `en-IN`), hi, kn, ml, ta,
te and the prepared five. `SARVAM_ENGLISH_VOICE=alba` keeps English on the local Piper Alba voice. Any failure falls
back to the local voice (Alba for English, eSpeak NG otherwise). See [English voice](#english-voice-final-voice-round).

Choosing `hybrid` or `sarvam` is the restaurant's authorisation to send recordings to Sarvam, so state it in the
restaurant's customer notice.

## Safety rules (enforced in code and tests)

- **Consent stays local.** While an order review is pending, every recording is handled by local speech and the
  local consent verifier, even in `sarvam` mode. A cloud transcript always has `confirmation_confident: false`,
  and placing an order still needs the button.
- **The key is server-side only.** It is read from the environment and sent only in the `api-subscription-key`
  header. It is marked `repr=False`, and it never appears in logs, diagnostics, `/health`, `/capabilities` or the
  frontend. A test asserts it is absent from all of them.
- **No retention by DineFlow.** Audio is converted and validated in a temporary directory, which is deleted with
  the request. Only counters are stored (`provider_usage`): month, service, requests, seconds or characters,
  estimated cost and failures.
- **Budget:** `SARVAM_MONTHLY_BUDGET_RUPEES` (default ₹200 since Round 5, sized for the hackathon demonstration; it was ₹25). The ceiling is
  estimated from list prices and persisted in SQLite, so a restart does not reset it. When it is reached, local
  providers are used and nothing more is sent.
- **Errors:**

  | Response | Handling |
  |---|---|
  | 403 / 401 invalid key | Sarvam disabled for 1 h, local used |
  | 402 out of credit | Disabled for 1 h |
  | 429 | One retry, then a 30 s pause |
  | 500 / 502 / 503 | One retry, then local |
  | Timeout (`SARVAM_TIMEOUT`, 8 s) or network error | Local |

- **Menu-aware recognition:** current available dish names in all three languages (up to 50) are sent as
  `keyterms`, as one JSON-array form field, `saaras:v4` only. If the request shape is rejected (400/422), DineFlow
  retries once without keyterms and stops sending them.

## Setup (local, never committed)

```bash
# .env (git-ignored). Never put the key in docker-compose.yml, the frontend, or a commit.
SARVAM_API_KEY=your-key-here
```

```bash
DINEFLOW_PROFILE=enhanced docker compose -f docker-compose.yml -f docker-compose.sarvam.yml up -d --build
```

The profile, not the key, turns things on (`DEPLOYMENT_PROFILES.md`). The base `docker-compose.yml` never passes
the key.

Usage is shown under `cloud.budget` in `/api/v1/health` (counters only). Before production use, the workspace owner should set Sarvam's **data retention to zero** in the
dashboard, because retention is indefinite by default.

## API facts used (Sarvam documentation, read December 2026)

**Speech to text.** `POST /speech-to-text`, multipart.
- Fields: `file`, `model` (`saaras:v4` default; v3 legacy), `mode=transcribe`, `language_code` (`unknown` to
  auto-detect) and `keyterms` (a JSON array, up to 50 terms, v4 only).
- Limit: 30 s per REST call. DineFlow already caps recordings at `MAX_AUDIO_SECONDS=30`.
- Response: `transcript`, `language_code`, `language_probability`.

**Text to speech.** `POST /text-to-speech`, JSON.
- Fields: `text` (≤ 2,500 characters), `language_code`, `model` and `speaker`. DineFlow always sends
  `model=bulbul:v3` and `speaker=shubh` (see "Regional voice"). `bulbul:v4-flash` is used only when
  `SARVAM_TTS_MODEL` names it. Speaker names are per model: a v3 name sent to v4 (or the reverse) is a 400, so a
  mismatched `SARVAM_TTS_SPEAKER` falls back to the model's default speaker, with a warning in the log.
- Response: `audios[]` holding base64 WAV.

**LLM.** `sarvam-105b-conversations` at `/v1/chat/completions`, at temperature 0 with
`response_format: {"type": "json_object"}`. Strict `json_schema` decoding ran away into whitespace until it hit
`max_tokens` in live testing. Since Round 4 it is used by the balanced and enhanced profiles as an advisory
interpreter and to word replies. Every output is validated (`backend/app/intelligence.py`).

## Cost

Pay-as-you-go list prices; Sarvam's dashboard is authoritative.

| Service | Price | Per 1,000 customer turns (≈4 s audio, ≈60-character reply) |
|---|---|---|
| Saaras STT | ₹0.49 / minute, billed per second | `sarvam`: ≈ ₹33. `hybrid`: only local failures are sent, so typically a small fraction of that. |
| Bulbul v3 TTS (default) | ₹3 / 1,000 characters (₹30 / 10K) | ≈ ₹180 for 60-character replies; see the measured lengths below |
| Bulbul v4-flash (optional) | ₹2 / 1,000 characters (₹20 / 10K) | ≈ ₹120 |

**Measured in the final voice round** (enhanced profile, natural replies, 30 live replies, 2026-12-10): replies are
longer than 60 characters, and English now uses Bulbul too.

| Reply language | Median characters | Bulbul v3 per reply | Per 1,000 replies |
|---|---|---|---|
| English (new: was ₹0 on Alba) | 120 | ≈ ₹0.34 | ≈ ₹340 |
| Hindi / Kannada | 110–115 | ≈ ₹0.33 | ≈ ₹330 |
| Malayalam / Tamil | 150–156 | ≈ ₹0.40–0.45 | ≈ ₹400–450 |
| Telugu | 84 | ≈ ₹0.24 | ≈ ₹240 |

A typical six-turn voice order therefore costs about ₹2–3 in Bulbul, ≈ ₹0.20 in Saaras and a few paise of Sarvam
Conversations (interpretation plus localization, ≈ 1–2 calls a turn). **The default ₹200 monthly cap covers roughly
70–100 voice-ordered tables**; after that every voice falls back to the local ones (Alba for English, eSpeak
NG for regional languages) until the next month. Raise `SARVAM_MONTHLY_BUDGET_RUPEES` for real service, or set
`SARVAM_ENGLISH_VOICE=alba` to keep English free. Repeated replies come from the audio cache and verified
translations from the localization cache, at no cost.

Until the final fixes, the TTS budget counter divided the per-character price by 1,000 a second time, so Bulbul
spend was recorded at a thousandth of its price and the monthly cap effectively ignored voices. It now records
characters × ₹0.003 for v3. Repeated replies ("Sure, I've cleared your cart.") are served from the in-memory,
voice-keyed audio cache and cost nothing the second time.

Verified accounts get ₹100 of free credit. The default budget uses at most a quarter of it per month. No credits
were purchased and no plan was subscribed to.

## Live evaluation (2026-12-10)

Run against commit `9db9eb2` on Docker ARM64, using the official `sarvamai` 0.1.50 SDK and the app's own client. All
audio came from macOS voices (Rishi, Aman, Tara, Lekha, Soumya), so this is a regression comparison, not human
accent evidence. Costs are list-price estimates, about ₹4.08 in total; Sarvam's dashboard is authoritative. Per-case
data: [evaluation/sarvam-live-2026-12-10.json](evaluation/sarvam-live-2026-12-10.json). No key, audio or transcript
of a real customer was stored.

**Speech to text: 60-case held-out set, `voice-eval.py --auto`, three disposable containers**

| Mode | English | Hindi | Kannada | Total | WER en / hi / kn | Median transcribe | Est. cost |
|---|---:|---:|---:|---:|---|---:|---:|
| `local` | 8/20 | 11/20 | 6/20 | 25/60 | 19.5% / 32.0% / 62.4% | 2,567 ms | ₹0 |
| `hybrid` | 8/20 | 13/20 | 10/20 | 31/60 | 19.5% / 24.7% / 42.4% | 2,628 ms | ₹0.10 (7 requests) |
| `sarvam` | 15/20 | 14/20 | 14/20 | 43/60 | 4.9% / 23.7% / 27.1% | 574 ms | ₹0.87 (51 requests) |

`local` exactly reproduces the documented baseline. In `sarvam` mode, the remaining failures are mostly outside
Saaras:
- Confirmation turns stay local by design. When one fails, the review stays pending, so the next turns are also local.
- Five transcripts were correct or near-correct but still failed in the conversation layer. For example, "I meant
  plain dosa" became REMOVE_ITEM. Saaras also writes digits ("1 डोसा"), which affects the ambiguous-quantity cases.

Saaras's own errors were:
- a two-word Hindi clip auto-detected as Kannada
- one Hindi clip returning an unsupported language
- "ಕಾರ್ಟ್" heard as "ಕಾರ್"

`hybrid` escalates only when local speech errors. Confidently wrong local output, such as Devanagari text for Kannada
audio, is never sent to Sarvam.

**Speech to text: Indian-English voices and code-mixed speech (12 new clips, language `unknown`)**

| | Local | Saaras `transcribe` | Saaras `codemix` |
|---|---:|---:|---:|
| Task correct (same intent and cart as the reference text) | 2/12 | 4/12 | 9/12 |

`codemix` keeps English words in Latin script ("1 filter coffee remove कर दो"), and DineFlow's vocabulary already
matches that. `transcribe` writes them in Devanagari or Kannada script ("रिमूव", "ವೆಜಿಟೇರಿಯನ್"), which the
vocabulary does not match. The app currently sends `mode=transcribe`.

**Text to speech: a real reply in each language. Round-trip WER is from Saaras with the language set.**

| Locale | Local (Alba / regional) | Bulbul v3 | Bulbul v4-flash |
|---|---|---|---|
| en-IN | 13%, 1.5 s | 20%, 1.7 s | 20%, 1.1 s |
| hi-IN | 58% | 25%, 2.8 s | 33%, 0.7 s |
| kn-IN | 90% | 20%, 1.5 s | 20%, 1.8 s |

That is one sample per cell, so latency is indicative only. Every engine, including Alba, reads the "×" in
`speech_text` ("2 × Masala Dosa") aloud as "times". Naturalness still needs a human listening check.

**Chat: `scripts/eval/meaning-heldout.json` (121 sentences), intent family only, temperature 0**

| | Overall | Code-mixed | Must-not-act read as a cart edit | Median latency |
|---|---:|---:|---:|---:|
| Local meaning model | 100/121 | 9/20 | 1/12 | 3 ms |
| `sarvam-105b-conversations` | 112/121 | 20/20 | 2/12 | 184 ms |
| Local, with the LLM only when local abstains | 112/121 | 18/20 | 1/12 | — |

- `sarvam-105b` with `reasoning_effort=low` used its whole 400-token output limit on reasoning in 26 of 56 calls
  and returned no answer.
- The API rejects `reasoning_effort=none`, although the SDK lists it.
- `-conversations` answers in 7–9 tokens, about ₹0.003 per call.
- Sustained calls at about 4 per second returned 429. The app would need to fall back to local.
- The LLM's two unsafe readings were negations ("don't bring any vada", "no need of coffee") classified as REMOVE.
  The authority rules must stay in front of any LLM output.

To reproduce, keep the default budget and follow the setup above. The harness is `scripts/voice-eval.py --auto`
against containers started with `STT_PROVIDER=local|sarvam|hybrid`.


## Round 4 (2026-12-10)

**Spend.** The estimates come from a localhost proxy that held the key, cached identical requests and stopped at a
hard cap.

| Service | Requests | Units | Estimate |
|---|---:|---:|---:|
| Saaras STT | 141 | 381 s | ₹3.11 |
| Sarvam Conversations | 464 | 567k tokens | ₹6.27 |
| Bulbul TTS | 45 | 2,165 characters | ₹5.09 |
| **Total** | | | **₹14.47** |

- The authorization was ₹5 plus a further ₹10. No credits were purchased.
- Cached repeats were not billed. The dashboard figure is authoritative and may differ.
- One 60-case pass (≈ ₹1.07) was not planned. I had meant to reuse the Round 3 transcribe numbers.

**Saaras `codemix` vs `transcribe`.**

| Suite | Local | `transcribe` | `codemix` | Improved `hybrid` |
|---|---:|---:|---:|---:|
| 60-case set (development since Round 3) | 25/60 | 44/60 | 43/60 | 36/60 (Round 3: 31) |
| Fresh 14 en/hi/kn clips, first run (held-out) | 2/14 (2 unintended changes) | 6/14 | 6/14 | — |
| Same clips after the conversation fixes (development) | 4/14 | 9/14 | 11/14 | 7/14 |

All modes had 0 unintended changes after the fixes. Codemix's only regression on the 60 cases was Kannada "Car ಖಾಲಿ
ಮಾಡಿ" (cart heard as "car"), and it failed safely. **Codemix is the speech mode in the balanced and enhanced
profiles.** Local stays the default.

**Improved hybrid.** Local speech goes to Saaras for a second opinion only when:
- the local transcript is under review or in the wrong script
- its language contradicts the session
- or the conversation layer reports it doubtful (`doubtful_request`, not understood, low semantic confidence)

`reconcile` keeps the local reading when both recognisers agree. If either one hears a negation, that negation is
kept. A disagreement makes the turn **tentative**: it runs inside a savepoint, rolls back, and is read back
("Shall I add 2 × Masala Dosa?"). Uncertain recognition can never change the cart. A detected language outside the
restaurant's active languages is ignored.

**Conversations.** The conversation held-out set has 36 tasks; it was held-out before Round 4 fixes and is a
development set now.

| | Tasks | Unintended | Must-not-act |
|---|---:|---:|---:|
| Local | 32/36 | 0 | 16/16 |
| Selective (balanced) | 32/36 | 0 | 16/16 |
| Enhanced | 34/36 | 0 | 16/16 |
| Hosted model alone, unvalidated | 35/36 correct | 1 would change wrongly | — |

Results on unseen sets are in `NATURAL_LANGUAGE_AUDIT.md`.

**Failure handling, all covered by tests.**
- 429, timeouts, 5xx, invalid key, no credit, malformed or empty JSON: one bounded retry where that applies, then
  local.
- A cloud-language turn without a model reading says so in English ("Sorry, I can't understand Tamil right now…").
  It never claims the cloud worked.
- An over-budget request is not sent.

**Bulbul.** `voice-comparison/regional/index.html` (git-ignored) holds 75 samples: hi/kn/ml/ta/te × six lines with
v4-flash, three lines with v3, and the eSpeak fallback.

## Regional voice (decided)

The owner listened to the comparison and chose **Bulbul v3**; v4 Flash sounded too intimate for a restaurant
assistant. The comparison sent no `speaker`, so the approved samples used v3's default speaker, `shubh`; DineFlow now
sends `bulbul:v3` + `shubh` explicitly so a change of Sarvam's default can never change the voice silently.

| Language | Code | bulbul:v3 + shubh |
|---|---|---|
| Hindi, Kannada, Malayalam, Tamil, Telugu | hi-IN, kn-IN, ml-IN, ta-IN, te-IN | supported (Sarvam docs) |
| Gujarati, Marathi, Bengali, Punjabi, Odia | gu-IN, mr-IN, bn-IN, pa-IN, **od-IN** | supported (Sarvam docs) |

Live check on 2026-12-10: Hindi and Odia each synthesized with `bulbul:v3`/`shubh` (2 calls, 63 characters).

## English voice (final voice round)

The owner preferred the male English voice heard after speaking Malayalam or Gujarati over Alba. Tracing the pipeline
showed exactly what that voice was: **Bulbul `bulbul:v3`, speaker `shubh`**, reading an *English* reply with the
customer's regional `language_code` (`ml-IN`, `gu-IN`). The reply was English because its translation had been
refused or never attempted (docs/NATIVE_LANGUAGE_RESPONSES.md); the browser asked `/speech/synthesize` for the
session language, and `ml-IN` routes to Bulbul. The owner's running stack confirmed it: its `last_playback` for
`ml-IN` and `gu-IN` was `sarvam / bulbul:v3 / shubh`, cache `miss`, no fallback.

That voice is now the enhanced profile's English voice: the same model and speaker, sent with `language_code=en-IN`
(the code that matches English text; the regional code made Bulbul read English with regional number handling).

| Setting | English voice |
|---|---|
| enhanced, `SARVAM_ENGLISH_VOICE` empty (default) | Bulbul `bulbul:v3` / `shubh`, `en-IN` |
| enhanced, `SARVAM_ENGLISH_VOICE=alba` | Piper `en_GB-alba-medium` (local, no cloud call for English) |
| any profile when Bulbul fails (no key, budget reached, error, timeout) | Piper Alba, reported as a fallback and never cached |
| local (keyless) and balanced | Piper Alba (`PIPER_VOICE=jenny` or `us` at build time) |

Changing the voice cannot replay old audio: the audio cache is keyed by provider, model, speaker, language and text,
and `/speech/synthesize` answers `Cache-Control: no-store`. Tested in `test_changing_the_english_voice_never_serves_audio_cached_for_the_old_one`.

- `SARVAM_TTS_MODEL` empty or `bulbul:v3` → v3. `bulbul:v4-flash` → v4 Flash with its own default speaker
  (`shubh_enhi_ads`). Anything else → v3 (never v4 Flash by accident).
- If Sarvam fails (no key, budget reached, 4xx/5xx, timeout), the same reply is spoken by the local eSpeak NG
  voice, and the reason (`sarvam_<reason>`) is reported with the audio and in the voice diagnostics.
