# Conversational DineFlow

This sprint starts at `0c06073`. The checkout was evaluated on an Apple M3 Pro with 18 GB host RAM. Docker Desktop exposed approximately 7.75 GiB to the Linux VM. AMD64 ran through Docker Desktop emulation. Text results and synthetic speech are reported separately.

## What the previous system did

| Layer | Reproduced at `0c06073` |
| --- | --- |
| Natural phrasing | “What’s good here?” and “What do people usually order?” returned unknown intent. “आपके यहाँ सबसे अच्छा खाना क्या है?” took the menu-browse path because “क्या है” matched a browse rule. A Kannada suggestion request also returned unknown intent. Recommendation selection depended on word and phrase lists and generally favored expensive dishes across categories. |
| Bestseller | “Suggest me your bestseller” worked as correct text because of “suggest.” The synthetic Rishi recording decoded to “suggest me your best seller.” It also reached the recommendation path. The baseline had no bestseller intent or sales evidence. The owner’s original recording was unavailable, so the precise failure on that recording remains undetermined. |
| Speech recognition | The baseline forced the selected locale into Whisper. Hindi yielded a mix of usable transliteration, corrupted transliteration and unrelated scripts. Kannada often yielded unrelated scripts or incoherent phonetics. The review gate correctly held many of those turns before conversation. Clean native-script requests could still fail the independent understanding step. |
| Language persistence | A Hindi or Kannada session could answer the next correct regional transcript in English when `language` was omitted. The request schema defaulted each turn to English and the conversation wrote that locale back into the session. An explicit regional locale reached the conversation engine correctly. |
| Frontend and playback | The frontend displayed backend text verbatim and usually submitted the selected locale. It selected a local voice from the UI locale without checking the actual reply locale. Missing voices blocked speech, and synthesis errors were treated like normal completion. Menu descriptions, ingredients and allergens came from English source text even with a regional locale. |

## Implementation

1. Recognition returns a transcript, locale, provider and review flags. The conversation uses the stored locale or an explicit language change. English dish names in regional speech leave the selected locale intact.
2. The deterministic fast path handles direct requests. A resident, replaceable intent provider ranks unfamiliar utterances against multilingual examples. It embeds word pairs and character sequences into sparse weighted vectors, masks recognizable dish names and numbers for classification, and abstains on weak or competing classifications. Cart-changing fallback labels require stronger similarity.
3. Strict Pydantic proposals carry intent, language, grounded references, bounded quantities, filters and clarification requirements. The provider suggests an intent. Deterministic extraction resolves menu aliases and session references. SQLite operations validate current availability, preparation, quantity and reviewed prices inside transactions.
4. Sessions remember diet, budget, spice preference, recommendations in presentation order, the last mentioned dish, pending clarifications and pending confirmation. An unanswered quantity or dish question can invalidate a prior review. An exact consent phrase and a valid reviewed cart version are still required to place an order.
5. Popularity requires at least five completed tickets at the restaurant and an item on at least three distinct completed tickets. Ranking uses quantities actually sold. When evidence is sparse, the assistant identifies designated specialties or presents filtered recommendations. Dish names, descriptions, prices and allergens come from the menu and localized menu copy.
6. The response uses the session locale from clarification through kitchen status. A separate speech string expands currency into local words. Chromium prefers a matching local browser voice, then the keyless eSpeak NG fallback. The customer sees a localized message if both playback paths fail.

## CPU intent model benchmark

Each model was benchmarked as a standalone nearest-example classifier on the same eligible subset of the held-out requests, with the same example corpus and entity masking. The count excludes intents outside the example classifier’s label set, including exact consent and deterministic budget filters. Loads happened once. MiniLM used a 96-token input limit, mean pooling, two inference threads and the upstream ARM64 INT8 ONNX export. RSS is peak process RSS, including the Python runtime and libraries.

| Candidate | EN | HI | KN | Warm CPU median range | Max call | Load + indexing | Peak RSS | Model files |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse local model | 32/38 | 28/37 | 28/36 | 0.70–0.76 ms | 1.70 ms | 7.8 ms | 41 MiB | 9,834 B of examples |
| Multilingual MiniLM L12 INT8 | 30/38 | 28/37 | 19/36 | 1.71–1.77 ms | 3.18 ms | 1.03 s | 622 MiB | 127.5 MB including tokenizer |

Neither standalone model classified the three tagged mixed-script or romanized examples correctly under its abstention settings. Deterministic grounding plus the intent model completed all three in the integrated API. The sparse model ships as original repository code and examples. It has no extra model or runtime package download and was exercised in both Docker architectures. The benchmarked MiniLM export is Apache-2.0. The upstream project supplies ARM64 and architecture-specific x86 INT8 exports. This sprint measured MiniLM natively on ARM64, with no Docker or AMD64 inference claim for MiniLM. The results favored shipping the sparse hybrid. [MiniLM model card and files](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)

## Text understanding and localization

The held-out file contains 140 isolated text requests, including owner repros, new paraphrases, code-mixed text and negative examples. The scoring file is separate from the intent examples. Both were authored for this sprint. They support repeatable comparison and leave independent speakers and a third-party blind evaluation open. Baseline runs supplied the locale explicitly, matching the baseline frontend. Current runs rely on the stored session locale.

| Session language | Baseline intent | Current intent | Current full text task | Correct response language |
| --- | ---: | ---: | ---: | ---: |
| Indian English | 21/46 (45.7%) | 45/46 (97.8%) | 45/46 | 46/46 |
| Hindi | 28/48 (58.3%) | 47/48 (97.9%) | 47/48 | 48/48 |
| Kannada | 24/46 (52.2%) | 42/46 (91.3%) | 42/46 | 46/46 |

Full tasks check the expected intent, named items in queries when labeled, cart line quantities and preparation for mutations, confirmation state and order creation where applicable. Locale checks verify both the reply locale and script. Follow-up regressions separately check cheaper alternatives, preference persistence, ordered references, quantity and preparation corrections, clarification and session isolation. Concurrent and repeated consent tests cover idempotency. The price and availability tests change the live menu before final consent and verify that the prior review cannot place a stale order. [Text cases](../scripts/eval/semantic-heldout.json) · [Intent examples](../backend/app/intent_examples.json) · [Evaluator](../scripts/semantic-eval.py)

The labeled cart checks passed 14/15 in English, 16/16 in Hindi and 15/16 in Kannada. The one clarification in the isolated text run was a Hindi availability paraphrase. The run produced zero unexpected order creations. Direct menu replies and recommendation prices are rendered from SQLite. Grounding tests and the on-screen flow confirm the same cart and kitchen totals.

Median text HTTP time in the local FastAPI test harness was 2.43–2.52 ms on the baseline and 1.80–2.03 ms on the current run. Current p95 was 2.27–3.26 ms by language. This measures proposal, validation, persistence and formatting. The standalone semantic call remained below 2 ms in this run, within the 200 ms added-processing target.

## Speech recognition

The English development sequence covers a vegetarian budget, a two-dish cart, a preparation change, review and final consent. The held-out set uses 20 synthetic requests per language. Rishi, Lekha and Soumya generated WAV files with macOS speech synthesis. Each held-out run is a continuous session. Early cart errors can affect later turns. Transcripts were also interpreted in isolated sessions with a correct preceding cart to help identify where the turn failed. A task passes when the expected intent and cart or order signature match. Diet and budget checks also validate the actual recommendations. These recordings model repeatable utterances from three synthetic speakers.

| Decoder / architecture / sample | Tasks EN / HI / KN | Median transcription HTTP in EN / HI / KN |
| --- | --- | --- |
| Baseline Whisper ARM64, held out | 8/20 · 0/20 · 0/20 | 1.18 s · 1.18 s · 1.20 s |
| Current Whisper ARM64, held out | 8/20 · 0/20 · 0/20 | 1.16 s · 1.17 s · 1.20 s |
| Current Whisper ARM64, English demo | 5/5 · — · — | 1.17 s · — · — |
| Current Whisper AMD64 emulated, development | 5/5 · 1/5 · 0/5 | 4.24 s · 5.03 s · 5.90 s |
| Baseline optional IndicConformer ARM64, held out | — · 11/20 · 7/20 | — · 120 ms · 131 ms |
| Current optional IndicConformer ARM64, held out | — · 13/20 · 7/20 | — · 101 ms · 97 ms |

ARM64 audio-upload-to-reply time in the English demo was 1.18 s median and 1.23 s maximum. On the 19 English held-out turns that reached conversation, the median was 1.17 s and the maximum 1.21 s. Most default regional turns stopped at transcript review or speech rejection. There was one accepted Hindi turn at 1.23 s and no accepted Kannada turns. For regional CTC, audio-to-reply was 106 ms median in Hindi and 102 ms in Kannada, including initial loads in the distributions. This measures the server response after capture, including HTTP and conversation. It excludes the time spent speaking and listening to the answer. Emulated AMD64 missed the 2 s standard voice target and some regional transcriptions exceeded 5 s. The 5 s goal has only been demonstrated on the tested ARM64 workloads. [Detailed timing and task counts](evaluation/conversational-sprint.json)

The Hindi synthetic coffee request built the ₹50 cart, reached the kitchen after typed consent, and returned the Ready status in Hindi. The Kannada recording turned “filter coffee” into “ಕಿಲ್ಟರ್ ಕೊಫಿ” and safely left the cart empty. Correcting the transcript produced the ₹50 cart, a single ticket after explicit consent and the localized Ready status. The default English audio demo completed all five steps, including spoken confirmation.

The Whisper base model remains the default. The earlier small-model experiment reduced the English demonstration from 5/5 to 1/5 and raised the median warm request from 1.24 s to 5.19 s. This sprint kept the same default decoder and measured the semantic improvement independently. Whisper still makes regional substitutions, emits unrelated scripts and can mishear dish names or quantities. IndicConformer CTC outputs regional scripts more reliably, including correct text for many regional menu turns. Code-mixed name errors and ambiguity persist. Its export has no token confidence, so explicit typed or on-screen consent is required. Both regional recognition options are marked experimental. [Baseline voice evaluation and base/small benchmark](MULTILINGUAL_EVALUATION.md) · [AI4Bharat IndicConformer](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) · [Sherpa-compatible exports](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx)

### Preprocessing and noise

The existing FFmpeg path converts to 16 kHz mono PCM. The capture meter and silence guard remain in place. An extra high-pass at 75 Hz with FFmpeg spectral denoising (`afftdn=nf=-28`) changed the Indic held-out result from 13 to 11 of 20 in Hindi and from 7 to 11 of 20 in Kannada. It helped the Kannada cart sequence while losing previously correct item questions. Leading-silence trim dropped Hindi to 7/20 and kept Kannada at 7/20. The extra preprocessing was evaluated offline and the packaged default retains the unfiltered conversion. The synthetic chatter, silence and interrupted-consent probe created zero orders. It also held a plausible coffee transcript when confidence was low. No human background-noise or microphone recordings were available for this run. [Voice evaluator](../scripts/voice-eval.py) · [Noise and consent probe](../scripts/voice-safety-smoke.py)

## Actual synthesis observations

Chromium enumerated **Rishi (en-IN), Lekha (hi-IN) and Soumya (kn-IN)** as installed local voices. Each was selected for an actual assistant reply in the matching locale. The native API emitted both start and end in all three trials. Chromium also decoded and started playing the actual eSpeak WAV in Hindi and Kannada when the browser voice inventory was restricted to English. A separate failure test verified the localized fallback surface when synthesis was unavailable.

Eight short readbacks per locale on each Docker architecture returned non-silent 22.05 kHz PCM with matching language routing. Median HTTP render times in English, Hindi and Kannada were 18, 18 and 21 ms on ARM64 and 101, 86 and 79 ms under AMD64 emulation. This measures synthesis through downloading the WAV. Native-browser events and WAV samples verify the software playback path. Pronunciation, naturalness and intelligibility at the speakers still need a human check.

eSpeak NG is a separate GPL-3.0 command-line synthesizer with a formant voice. Debian’s package set used a 4.8 MB download and about 14 MB of installed space, with no separate voice model or network requirement. The upstream Indic Parler-TTS checkpoint offers a neural alternative and lists English, Hindi and Kannada. Its Apache-2.0 weights require a Hugging Face access agreement and are 3.75 GB before runtime dependencies. It was reviewed from the model card and file listing. CPU timing and software playback measurements apply to the shipped fallback. [eSpeak NG](https://github.com/espeak-ng/espeak-ng) · [Indic Parler-TTS model card](https://huggingface.co/ai4bharat/indic-parler-tts) · [Checkpoint file sizes](https://huggingface.co/ai4bharat/indic-parler-tts/tree/main)

## Docker and regression checks

- **Default ARM64** · Keyless Compose build and startup, HTTP ordering, repeated consent, kitchen status and SQLite persistence across restart. Image size about 1.10 GB. Cold readiness median 0.91 s across three launches of the built image. Around 228 MiB at idle in this Docker VM.
- **Default AMD64** · Keyless Linux image build and HTTP smoke under Docker Desktop emulation. Image size about 1.15 GB. Cold readiness median 1.43 s across three launches of the built image. Around 248 MiB at idle. Native x86 hardware remains unverified.
- **Regional ARM64** · Keyless Compose override built and passed HTTP smoke. Image size about 1.17 GB before the external model mount. Each regional recognizer adds approximately 198 MB of weights and stays resident after its first request. The container used approximately 761 MiB after using both recognizers. The regional AMD64 profile remains unverified.
- **Base speech weights** · 147,951,465 B downloaded at image build. The default container requires no `.env`, API key, startup model download or additional public port. Docker with around four CPU cores and 4 GB allocated is a practical starting point. The measurements above came from the M3 Pro, so judge hardware may differ.
- **Regression suites** · 87 backend tests and 11 Chromium tests passed, including real local speech transcription through MediaRecorder and regional WAV playback. The TypeScript and production Vite build passed. The English development audio sequence placed one order through the built app and the HTTP smoke moved its own test order through the kitchen. Concurrency, stale carts, duplicate sends and uncertain consent are covered by tests. [Core smoke command](../scripts/smoke-test.sh)

## Manual microphone and speaker check

1. Run `docker compose up --build` and open [table 12 diagnostics](http://localhost:3000/?table=12&voice-test=1) in a browser with microphone permission. Use a separate table for judging if table 12 already has a test cart.
2. In English, ask “What do people usually order?” or “What’s good here?” Say “I’ll have the first one” followed by an appropriate quantity or preparation correction. Compare the selected dish with the placement of the suggestion on screen.
3. Select Hindi. Ask “आपके यहाँ सबसे अच्छा खाना क्या है?” and then “दो सौ रुपये के अंदर क्या मिलेगा?” Order using a code-mixed sentence such as “Mujhe two masala dosa chahiye.” Check the displayed transcript, Hindi response and regional playback. Repeat in Kannada with “ನಿಮ್ಮಲ್ಲಿ ತಿನ್ನಲು ಯಾವುದು ಚೆನ್ನಾಗಿದೆ?” and “ನನಗೆ ಎರಡು masala dosa ಬೇಕು.” Try a second turn with an English menu name and confirm the response stays in Kannada.
4. Check the cart and total. Try an ambiguous quantity or dish, then correct it. Review the cart and give explicit final consent. Verify exactly one ticket in the kitchen. Move it through Accepted, Preparing and Ready. Ask the assistant about its status in the same locale.
5. If regional recognition is weak, use an editable transcript and run the regional profile below. In that profile use the on-screen or typed final consent in Hindi and Kannada. Try playback once with a browser-installed regional voice and once on a device without a matching voice. Check the spoken dish names, quantities, currency and status words. Export only a transcript log you intend to share.

```sh
./scripts/fetch-indic-models.sh
docker compose -f docker-compose.yml -f docker-compose.indic.yml up --build
```

Open orders, quantities and status remain SQLite-backed across restart. The conversation is menu-scoped. Unfamiliar multi-clause requests and previously unseen transliteration can still require rephrasing. Regional audio experiments and the held-out text suite provide development evidence. Independent human speakers, native pronunciation review, restaurant acoustics and native AMD64 latency remain open.
