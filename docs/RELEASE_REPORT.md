# Round 2 release verification

**Limited demo ready.** A synthetic English-only ordering workflow and an Automatic session switching English → Hindi → English → Hindi → Kannada reached the kitchen with English voice confirmation. Both microphone fixture integration and order persistence were exercised in Chromium. Broader audio performance remains below the requested thresholds. Hindi and Kannada final spoken consent remain experimental. A physical microphone and human listening rehearsal are required before recording.

The release uses one customer page, microphone control, table, cart and session on port 3000. Automatic is the default. The kitchen and management views use the same service and database. No language-specific server, profile, port or manual language selection is required.

## What changed

- Compose acquires checksum-verified Hindi and Kannada ONNX models during the build. Whisper Base stays resident and supplies language routing and English ASR. The regional recognizers initialize lazily. A Kannada recovery path uses actual acoustic alternatives and requires transcript review for mutations.
- Regional voice confirmation requires an active review plus the same exact affirmative from IndicConformer and confidence-bearing Whisper. Recovery paths cannot issue consent. SQLite still validates menu snapshots, price, availability, reviewed cart version and idempotency.
- Menu matching recovers more pronunciation variants and repeated names in corrections. A short homophone can resolve a unique pending menu choice. The original transcript stays visible. An ambiguous extra dosa stages the other items for readback.
- Conversation history shows earlier languages in the active customer view. Diagnostics can start a fresh Automatic session without deleting orders. Browser recognition is available only in diagnostics with opt-in. Installed local voices are preferred by locale, with eSpeak NG WAV fallback. Cart controls use larger touch targets.

## Audio results

The same 20 frozen macOS synthetic fixtures per language were used for the baseline and current run. Each language is one continuous scenario, so a missed early action can affect later exact-cart results. The baseline was reproduced at the verified starting commit. Forced routes are diagnostic and do not represent customer Automatic accuracy.

| Locale | Baseline exact tasks | Final Automatic exact tasks | Final route locale | Final reply locale | Final exact cart | Final intent | Forced regional exact tasks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| English | 8/20 | 8/20 | 20/20 | 18/20 | 9/20 | 17/20 | — |
| Hindi | 0/20 | 11/20 | 18/20 | 18/20 | 13/20 | 15/20 | 13/20 |
| Kannada | 0/20 | 1/20 | 9/20 | 3/20 | 11/20 | 3/20 | 13/20 |

The route column counts returned locales, including reviewed Kannada recovery. The top Whisper acoustic label is a separate signal. Exact cart compares items, quantities, preparation and total. Exact task additionally checks intent and review, clarification and order state. One, zero and seven Automatic responses were held for transcript review in English, Hindi and Kannada respectively. A correct cart inherited from an earlier turn can coexist with failure of the current task.

| Locale | Baseline WER / CER | Final WER / CER | Baseline → final Automatic median transcription |
| --- | ---: | ---: | ---: |
| English | 16.3% / 9.3% | 16.3% / 9.3% | 2.266 → 2.432 s |
| Hindi | 116.5% / 111.5% | 33.0% / 23.3% | 2.262 → 1.323 s |
| Kannada | 115.3% / 100.9% | 64.7% / 51.5% | 2.868 → 1.452 s |

These are script-sensitive error rates. Rejections are scored as empty transcriptions. [Per-turn outcomes and first observed failures](evaluation/round2-automatic-audio.jsonl) · [Machine-readable aggregates](evaluation/round2-audio-summary.json)

### What failed

- **English** kept the baseline ASR error rate. Quantity and item errors poisoned later cart checks. One clip was held for review. The longer exact affirmative could not finalize after the earlier failed review, despite a confident transcript. The short reviewed “Yes, confirm” did finalize in the release workflow.
- **Hindi** had two unsupported acoustic labels, four transcript/interpretation failures and three downstream session failures among unsuccessful held-out turns. The standalone affirmative “हाँ, कन्फर्म” was misrouted. A longer held-out affirmative was transcribed “हाँ ऑर्दर की पुष्टि करें” and issued no receipt. Hindi order review and rejection of “हाँ, लेकिन अभी नहीं” worked in the targeted probes.
- **Kannada** had seven review holds, five unsupported acoustic labels, one no-speech rejection, five transcript/interpretation failures and one downstream failure. Forced recognition improved the transcript and cart outcome sharply. Short regional consent remains unresolved.
- **Code mixing and noise.** The short synthetic Hinglish and Kannada-English order probes failed at transcription/routing. Their original typed text produced the intended carts. On five public human CoSHE-500 Hinglish clips, Automatic produced 56.9% WER and decoded 4/5. Forced Hindi produced 48.6% WER and decoded 5/5. The historical Base Automatic result was 98.9% WER. This is limited human ASR evidence on conversational audio and provides no restaurant task score. Synthetic chatter, silence, clipped speech and white noise produced zero unauthorized orders in the safety probes. The foreground speech plus chatter was held for review. [Human audio source](https://huggingface.co/datasets/Trelis/CoSHE-500)

## Same-session audio regression

The macOS synthetic WAV harness exercised the sequence through actual FFmpeg and ASR. Chromium also recorded synthetic audio through MediaRecorder and submitted the browser's encoded data. The same tab went to Kitchen and back to the customer's session. The browser lost the first word of the Kannada utterance and still recognized the shorter total question. Both recordings used one continuous Automatic session. A second Automatic sequence returned the correct Hindi ₹120 add and finalized it after English review and explicit voice consent. It missed the requested coffee after Whisper returned “full truck coffee” for review, and it missed the Hindi total after a truncated transcript. The persisted ticket matched the spoken review.

| Turn | Outcome |
| --- | --- |
| English recommendation | Actual house specialties, empty cart |
| Hindi multi-item order | Two Masala Dosas, one Filter Coffee, ₹290, Hindi readback |
| English correction | Three Filter Coffees, ₹390, English readback |
| Hindi preparation | One regular and one less-spicy Masala Dosa, ₹390, Hindi readback |
| Kannada total | Kannada ₹390 reply, same cart |
| English review | Accurate split and total, no new ticket |
| English affirmative | One new persisted ₹390 ticket |
| Kitchen and customer status | Exact quantities and one less-spicy instruction. Accepted → Preparing → Ready. Customer voice status returned that ticket as Ready. |

## Reported regressions

| Request | Observed result |
| --- | --- |
| Complex dosa, “masandosa,” “panitika,” coffee revision | Typed, direct WAV and browser audio all staged one Masala Dosa, one Paneer Tikka and three Filter Coffees and asked which additional dosa. The shorter synthetic “Plain dosa” decoded “Lane Dosa” and was held for review. A longer spoken clarification resolved the unique Plain Dosa choice in both direct WAV and Chromium and produced ₹540. Neither clarification placed an order. |
| “एक मसाल दोसा ऐड करो” | Typed, direct WAV and browser MediaRecorder all added one Masala Dosa and returned Hindi with ₹120. |
| “Suggest me your bestseller” | Typed, direct WAV and browser audio identified the request. With insufficient order history it said so and recommended actual menu specialties. It added nothing. |

## Provider and resource decisions

| Candidate | Decision |
| --- | --- |
| Whisper Base CPU | Retained for English, acoustic language routing and consent checks. Preserved the English 5/5 targeted audio demo and 8/20 broad score. |
| IndicConformer CTC via pinned sherpa-onnx | Included for Hindi and Kannada. Forced controls and same-session results support the choice. Each quantized export is about 188 MiB and has no token confidence. |
| Whisper Small q5_1 and VoxLingua107 | Rejected based on historical local measurements. Small took about 8.5 s per request and completed 1/5 English demo turns. VoxLingua107 improved Kannada labels at the expense of English. |
| IndicWhisper and AI4Bharat official 600M | Reviewed public upstream documentation. IndicWhisper uses separately tuned Whisper-medium weights. The official multilingual IndicConformer requires a language hint and its hosted checkpoint is gated. The smaller pinned public exports already fit CPU-only Docker and were measured directly. |
| Sherpa-ONNX Omnilingual CTC 300M int8 | Rejected after an offline ARM64 probe on six fixed clips per language. WER was 75.0% English, 94.3% Hindi and 56.2% Kannada on that subset, versus 22.9%, 25.7% and 12.5% for the current Automatic route on the same clips. Mixed or unexpected script was frequent. The recognizer returned no locale tags in this probe. Median model decode was 258/256/387 ms and model initialization took 2.94 s. The ONNX file was about 348 MiB. |
| Chrome Web Speech | Chrome 158 exposed the API. Four headless synthetic probes using explicit English, Hindi and Kannada locale hints ended without a transcript. External recognition remains opt-in in diagnostics, may require an internet connection, and cannot authorize consent. |
| LoRA pilot | No additional training. The earlier synthetic pilot had no meaningful English/Hindi gain and regressed Kannada. |

Pinned public models, CPU runtimes and Debian audio packages require no paid API, accounts, tokens or runtime downloads. There is an installation download and a local hardware/electricity cost. [AI4Bharat IndicConformer](https://github.com/AI4Bharat/IndicConformerASR) · [AI4Bharat Vistaar](https://github.com/AI4Bharat/vistaar) · [Pinned ONNX export](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/tree/9721eb71eea141fae0982cfcdb9dd2e3d4953c4a) · [Sherpa-ONNX Omnilingual model](https://k2-fsa.github.io/sherpa/onnx/omnilingual-asr/index.html) · [Meta model license](https://github.com/facebookresearch/omnilingual-asr/blob/main/LICENSE) · [Web Speech language hint](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/lang)

## Performance

Overall frozen benchmark median was 2.062 s Automatic versus 2.282 s at baseline. Forced regional medians were 95 ms Hindi and 126 ms Kannada. The ordinary Automatic-vs-forced differences in these separate runs were about 1.23 s and 1.33 s, including more than just detector time. English went from 2.266 s to 2.432 s median. The English targeted demo measured roughly 2.30–2.65 s per ASR request in the quieter ARM64 run, and the complex direct audio order measured 2.39 s in development. Concurrent validation and Kannada alternative routing occasionally exceeded those times. Independent text processing medians were 0.84 ms and 0.91 ms. The earlier Whisper Automatic path performs language identification plus decoding. The current router avoids that second Whisper pass for ordinary regional speech and requests another probability computation only for a possible Kannada recovery. Five sampled conversions took 53–59 ms. Recognition and routing for those inputs took 1.13–3.45 s, including a Kannada total whose top acoustic label was Bengali. Browser finalization and upload were exercised end to end. Standalone browser upload-to-audible timing remains unmeasured.

Network-isolated readiness took 0.83 s from the first health attempt in the sampled harness. The regional recognizers load on first use and that latency is included in the first regional turn. Arm64 memory was about 0.9–1.0 GiB with both regional recognizers resident. Docker reported roughly 1.93 GB ARM64 and 1.97 GB AMD64 image sizes. Playback start/end events were observed in Chromium. Human end-of-speech-to-audible latency, language pronunciation and naturalness were not measured. AMD64 emulation was markedly slower.

## Regression, safety and delivery

- Backend pytest **112 passed, 0 failed, 0 skipped**. Chromium **14 passed, 0 failed, 0 skipped**. The browser suite includes simulated permission denial and playback interlocks alongside actual synthetic recording, server ASR and real WAV playback.
- Frozen independent text scenarios **26/26**, plus final multilingual text scenarios **17/17**. The five-turn English synthetic ordering demo passed on ARM64 and emulated AMD64. The eight speech turns plus kitchen handoff passed on both architectures via direct audio. Chromium also completed the same-tab synthetic sequence on ARM64.
- Eight executed negative or noisy audio probes produced **zero unauthorized persisted orders**. SQLite and Compose smoke tests observed **zero duplicate orders** in executed idempotency cases. Stale review, exact consent, price/availability changes, session ownership and restart persistence were exercised.
- Network-isolated ARM64 transcribed English WAV/AAC/Ogg plus Hindi and Kannada WAV, generated English/Hindi/Kannada WAVs, and observed no leftover per-upload audio folders. Chromium also observed actual WAV start/end events in English, Hindi, English, Kannada and Hindi. Intelligibility ratings remain pending.
- A clean Git archive without local models or .env built and started with an empty kitchen. Compose config, build, startup and restart smoke passed on native-architecture ARM64 and emulated AMD64 without a .env file or private credentials. Native x86 was not tested. Published port 3000 uses the default localhost binding. The existing canonical named volume retained both pre-existing orders. TypeScript/Vite production build passed. npm audit reported zero advisories at execution.
- Browser screenshots covered 320, 390, 768 and 1440 px widths, listening, multilingual replies, clarification, order review, placed order and kitchen. No horizontal overflow was measured at those widths. Cart controls and localized layout were inspected. [Desktop](screenshots/round2/customer-desktop.jpg) · [Mobile](screenshots/round2/customer-mobile.jpg) · [Hindi cart](screenshots/round2/hindi-cart.jpg) · [Kannada total](screenshots/round2/kannada-total.jpg) · [Clarified cart](screenshots/round2/clarified-cart.jpg) · [Kitchen](screenshots/round2/kitchen.jpg)
- Baseline commit `adaf29638bb5d174523ffc3efd48f3c01383bcff` is retained as `dineflow-round2-baseline`. No publication or deployment was performed.

## Launch and rehearse

```sh
docker compose up
```

Open [customer](http://localhost:3000/), [Kitchen](http://localhost:3000/kitchen), [Admin](http://localhost:3000/admin) or [diagnostics](http://localhost:3000/?voice-test=1). The local service was left running on port 3000. Select **Start a fresh demo session** in diagnostics to begin the rehearsal. Use the [physical rehearsal](MANUAL_VOICE_TESTING.md) to verify the actual microphone, transitions, audible locale and kitchen ticket. Use the [three-minute guide](DEMO_GUIDE.md) and the [pitch evidence](PITCH_EVIDENCE.md) after that rehearsal.

## Handoff checklist

- [x] Inspected the repository, model reports and prior evaluation data. Preserved the starting Git revision and existing database.
- [x] Verified one keyless Automatic customer interface and the canonical port. Tested English and Hindi ordering, a Kannada total, code-mixed probes, language switches, quantity correction and clarification.
- [x] Verified English voice review and consent, kitchen delivery and status, SQLite persistence, stale review rejection and idempotency.
- [x] Ran backend and Chromium regression, frozen audio and text evaluations, voice safety, playback and offline Compose checks. Inspected responsive layouts.
- [x] Updated setup, demo, rehearsal, pitch and release evidence. Committed locally. The service remains running on localhost.
- [ ] Verify the physical microphone and audible English, Hindi and Kannada on the recording device. Human pronunciation, native-listener ratings and realistic restaurant noise remain open.
- [ ] Reach broad multilingual task-completion targets and repeatable Hindi and Kannada spoken final consent.
- [ ] Verify native x86 and physical mobile/browser combinations.
