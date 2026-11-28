# Multilingual voice evaluation

This sprint continued from cb8e460. The runs used Apple Silicon with Docker Desktop, four recognition threads and locally generated macOS speech. Rishi supplied English, Lekha supplied Hindi and Soumya supplied Kannada. All reported speech results are **synthetic**. The system voices offer repeatable stimuli and do not establish performance for human speakers, live microphones or restaurant acoustics.

## What failed

- **Audio conversion.** The source fixtures were mono 16-bit PCM at 22,050 Hz. FFmpeg delivered 16 kHz mono PCM. Most failing clips reached the decoder with an audible-level signal. Changing models on the same clips produced very different regional transcripts. For one short Kannada phrase, 300 ms of tail silence recovered the final word. The same padding damaged two other Kannada transcripts, so the default conversion stayed unchanged.
- **Language detection and decoding.** The selected locale correctly forced Hindi and Kannada decoding. An independent Whisper probe detected Hindi at 0.88–0.97 on three clips while still producing misspellings or non-Hindi output. On three Kannada clips, the independent detector predicted Spanish, Telugu and Hindi. Forced Kannada still emitted unrelated scripts.
- **Confidence and interpretation.** The previous pipeline held unrelated-script, low-confidence and no-speech transcripts. Regional failures in the original commands were primarily upstream of interpretation. Some plausible transcripts also failed to map to a regional verb or menu alias. The revised parser handles native digits, Devanagari spelling variants, common Kannada forms and multilingual conjunctions. Unrelated or negated mentions and ambiguous dishes receive guarded responses.
- **Contextual prompting.** A/B probes supplied four actual menu nouns without orders or consent phrases. The prompt distorted an otherwise correct Hindi two-dish transcript and produced repeated characters in Kannada. Production keeps menu prompting disabled. Final consent uses its own exact phrase and confidence gate.

### Original regional failures reproduced

The cart column summarizes quantities and preparation instructions. A dash indicates that the turn did not reach the live conversation endpoint. The [baseline development evidence](evaluation/baseline-development.jsonl) contains the exact raw transcripts, independent interpretation, cart signatures and latencies.

| Locale | Expected transcript | Actual transcript | Expected → actual intent | Expected cart → actual cart | Cause |
| --- | --- | --- | --- | --- | --- |
| hi-IN | दो सौ रुपये से कम शाकाहारी व्यंजन बताओ। | 200 Rupesi Kamsha Kahaari Vyonjan Bha Tao | FILTER_BUDGET → — | Empty → Empty | Corrupt romanization and low-confidence review |
| hi-IN | दो मसाला डोसा और एक फ़िल्टर कॉफ़ी चाहिए। | 2 masala dosa & 1 filter coffee | ADD_ITEM → ADD_ITEM | 1 coffee, 2 dosa → 1 coffee, 2 dosa | Intents and menu lines matched |
| hi-IN | एक डोसा कम तीखा। | — | MODIFY_ITEM → — | 1 coffee, 1 dosa, 1 dosa mild → 1 coffee, 2 dosa | No usable segment after speech checks |
| hi-IN | ऑर्डर कन्फर्म करो। | Order confirm Karu. | REQUEST_CONFIRMATION → — | 1 coffee, 1 dosa, 1 dosa mild · review pending → 1 coffee, 2 dosa | Plausible transliteration held for confidence |
| hi-IN | हाँ, कन्फर्म। | hap kanpen | CONFIRM_ORDER → — | 1 coffee, 1 dosa, 1 dosa mild · order created → 1 coffee, 2 dosa | Unrecognizable affirmative phrase |
| kn-IN | ಇನ್ನೂರು ರೂಪಾಯಿ ಒಳಗೆ ಸಸ್ಯಾಹಾರಿ ತೋರಿಸಿ. | کیνு رுப்பாய்வள் அگுசா ச் சாரி தோரிசி | FILTER_BUDGET → — | Empty → Empty | Unrelated scripts |
| kn-IN | ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಮತ್ತು ಒಂದು ಫಿಲ್ಟರ್ ಕಾಫಿ ಕೊಡಿ. | گیرے رو مسالے 12 مطوگن دو فیلٹر کف ی کوری | ADD_ITEM → — | 1 coffee, 2 dosa → Empty | Unrelated scripts and quantity corruption |
| kn-IN | ಒಂದು ದೋಸೆ ಕಡಿಮೆ ಖಾರ. | کندو دو سے کڑی میں کھرا | MODIFY_ITEM → — | 1 coffee, 1 dosa, 1 dosa mild → Empty | Unrelated scripts |
| kn-IN | ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ. | آردرگی کریسی | REQUEST_CONFIRMATION → — | 1 coffee, 1 dosa, 1 dosa mild · review pending → Empty | Unrelated script |
| kn-IN | ಹೌದು, ದೃಢೀಕರಿಸಿ. | ڈڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑ� �ڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑ� �ڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑڑ… | CONFIRM_ORDER → — | 1 coffee, 1 dosa, 1 dosa mild · order created → Empty | Repetition and replacement characters |

## Model comparison

Cold readiness measures container launch through the first model-ready health response. Warm latency measures six sequential local HTTP uploads after warm-up, two per locale, including conversion. RSS is the Whisper process after the samples. An earlier wrong cart in the development sequence can cause several downstream turns to fail.

| Whisper configuration | Model on disk | Cold ready | Warm median | Process RSS | Development tasks EN / HI / KN |
| --- | ---: | ---: | ---: | ---: | --- |
| Base multilingual, default | 147,951,465 B | 1.00 s | 1.24 s | 245,708 KiB | 5/5 · 1/5 · 0/5 |
| Small multilingual Q5_1 | 190,085,487 B | 1.20 s | 5.19 s | 355,188 KiB | 1/5 · 0/5 · 0/5 |

The original base service took around 2.24–2.26 s on the five English clips. The revised service skipped the extra language-diagnostics encoder pass and completed the same turns in 1.16–1.21 s in the ARM64 smoke. The default remains **multilingual base**. Small Q5_1 was slower and regressed the demonstration cart even though some individual regional words or scripts improved.

The optional IndicConformer exports use about 198 MB per locale. Initial native Kannada recognizer creation took 0.29 s. The ARM64 Docker session with both optional recognizers loaded used approximately 805 MiB. Median request times on the held-out set were 120 ms in Hindi and 131 ms in Kannada. The CTC export lacks token confidence, so explicit screen or typed confirmation is required. The optional stage and regional weights stay out of the default image.

## Before and after

The original five prompts are the development split. The [second prompt set](../scripts/eval/commands.json) has 20 new prompts per locale covering recommendations, diet and budget, categories, pricing, ingredients, availability, cart changes, confirmation, status and code mixing. It uses the same synthetic speakers. This is a held-out utterance set relative to the original five, with shared authorship and no independent speakers.

| Configuration | English development / held out | Hindi development / held out | Kannada development / held out |
| --- | --- | --- | --- |
| Baseline commit cb8e460 | 5/5 · 8/20 | 1/5 · 1/20 | 0/5 · 0/20 |
| Sprint default Base | 5/5 · 8/20 | 1/5 · 0/20 | 0/5 · 0/20 |
| Sprint optional regional CTC | English uses Base | 2/5 · 11/20 | 2/5 · 7/20 |

A task passes when the intent and current cart or order signature are correct in the continuous voice run. Diet and budget cases also check the requested constraints on actual recommendations. The trace separately records intent and cart when the recognized transcript is interpreted from a correct prior state. Regional CTC independently matched 15/20 target intents in **each** locale. Several cart or status tasks failed because an earlier cart differed or remained unconfirmed. Token-aligned edits fell from 115 to 26 for Hindi and 111 to 23 for Kannada with the optional profile. That measure penalizes script and numeric-spelling changes and is secondary to cart behavior.

The default lost one formerly accepted Hindi held-out turn. Whisper produced an English-like cart command with unresolved additional speech. The stricter bare-order grammar declined to apply it. Broader English voice and code-mixed commands still need evaluation, including on microphones.

## Verification and screenshots

- **69 backend tests and 9 Chromium tests passed** with a synthetic microphone fixture. TypeScript and the production build passed. Covered scenarios include independent and repeated consent, invalid quantities and transitions, price and stock changes, missing synthesis voices, permission denial, and experimental capture with controlled playback.
- Linux ARM64 passed keyless Compose startup, the English speech sequence, kitchen status and persistence across restart. The AMD64 image passed HTTP smoke and English audio under Apple Silicon emulation. Native x86, other browsers, physical devices and microphone/playback remain unverified.
- In the synthetic noise check, silence returned no_speech. Interrupted “Yes” and background-only chatter left the pending cart intact. “Add one filter coffee” over synthetic chatter produced an editable draft. No attempt created an order.
- Captures show actual app state. Order screenshots used a disposable database. [Desktop](screenshots/customer-desktop.jpg) · [Tablet](screenshots/customer-tablet.jpg) · [Mobile](screenshots/customer-mobile.jpg) · [Kitchen](screenshots/kitchen.jpg) · [Tracking](screenshots/order-status.jpg)

### Evidence and rehearsal

[Baseline held-out turns](evaluation/baseline-heldout.jsonl) · [Default held-out turns](evaluation/default-heldout.jsonl) · [Regional held-out turns](evaluation/indic-heldout.jsonl) · [Sequential model benchmark](evaluation/whisper-models.json) · [Menu prompt probe](evaluation/menu-prompts.json)

Open [manual evaluation](http://localhost:3000/?table=12&voice-test=1), select a language and expected action, then speak via the microphone. Compare transcript, intent, latency and cart. Mark whether the outcome was correct and whether clarification was necessary. Export only the transcript-level log you intend to share. Return to the normal customer URL for the demo. [Testing commands](TESTING.md) · [Demo guide](DEMO_GUIDE.md)

**Submission assessment.** The English workflow is ready for a controlled human rehearsal. Present the optional regional profile as experimental cart assistance and show the confirmation limitation. Keep the app and staff routes on localhost.

## Automatic-language release sprint

The entries above are historical. The current comparison reruns the existing 140 text cases and 60 held-out audio prompts. Automatic mode, code-mixed text and cross-language cart state have separate exact-cart checks. See [runtime automatic ASR results](ASR_BENCHMARK.md) and the [release report](RELEASE_REPORT.md).
