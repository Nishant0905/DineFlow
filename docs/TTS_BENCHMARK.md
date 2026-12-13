# Natural voice benchmark

The Round 2 voice used eSpeak NG, a formant (rule-based) synthesizer, for every locale. It is intelligible but mechanical, and was the top-ranked Round 3 problem. This sprint researched and benchmarked keyless, CPU-only neural alternatives and shipped the one with clean licensing and real latency headroom. [Voice engine](VOICE_ENGINE.md)

## Candidates researched

| Candidate | Languages | Licensing finding | Verdict |
|---|---|---|---|
| Piper voices via sherpa-onnx, LJSpeech (en_US) | English | Dataset is public domain; engine is sherpa-onnx (Apache-2.0, already pinned in this repo) plus `piper_phonemize` (MIT). No gating, no non-commercial clause. | **Adopted** for en-IN. |
| Piper voices via sherpa-onnx, hi_IN (pratham, priyamvada, rohan) | Hindi | pratham and priyamvada ship under CC BY-NC-SA 4.0. rohan is fine-tuned from the Lessac voice (non-commercial recordings) over IIT Madras IndicTTS data under its own restrictive license. All three are non-commercial. [VOICES.md](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md) · [rohan model card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/rohan/medium/MODEL_CARD) | Rejected: unsuitable for a commercial restaurant product. |
| sherpa-onnx / Piper Kannada voice | Kannada | None exists. The sherpa-onnx TTS catalog's full language list has no Kannada entry at all. | Rejected: not available. |
| Meta MMS-TTS (`facebook/mms-tts-kan`) | Kannada | CC-BY-NC-4.0, explicitly non-commercial. | Rejected: unsuitable for a commercial restaurant product. |
| AI4Bharat Indic Parler-TTS | English + 20 Indic languages incl. Hindi, Kannada | Apache-2.0, but the Hugging Face repository is gated (click-through + token), which would force a credential into the default build. ~937M parameters (~3.8 GB fp16), transformer decoding — too heavy for a CPU-only low-latency default path; not independently benchmarked here for that reason. | Deferred: candidate for an explicit, documented, non-default high-quality profile. Not shipped. |

No Kannada and no commercially-clean Hindi neural voice currently exists in the keyless local ecosystem this project can draw on. eSpeak NG remains the default for `hi-IN` and `kn-IN`, and is the universal fallback if the neural voice is unavailable or fails. This is a known limitation, not an oversight: see [the Round 3 baseline audit](ROUND3_BASELINE_AUDIT.md).

## Why sherpa-onnx, not Piper's own engine

sherpa-onnx (`sherpa-onnx`/`sherpa-onnx-core` 2.0.3, Apache-2.0) is already a pinned dependency of the default Docker image for IndicConformer ASR. Running Piper-format VITS voices through it, instead of adding Piper's own engine, avoids a new runtime dependency and avoids Piper's current engine license (`OHF-Voice/piper1-gpl` is GPL-3.0-or-later; the archived MIT `rhasspy/piper-phonemize` phonemizer it still depends on for espeak-based voices is what we vendor instead, pinned via `pip install piper_phonemize==1.5.9 -f https://k2-fsa.github.io/icefall/piper_phonemize.html`). The voice weights (`model.onnx`, `tokens.txt`) are fetched and pinned by sha256 the same way the whisper.cpp and IndicConformer assets already are. [sherpa-onnx TTS models](https://k2-fsa.github.io/sherpa/onnx/tts/pretrained_models/vits.html) · [piper-phonemize](https://github.com/rhasspy/piper-phonemize)

sherpa-onnx 2.0.3 deprecated its built-in `--vits-data-dir` espeak frontend; the supported path is phonemizing text externally with `piper_phonemize.phonemize_espeak` and passing `phoneme_codepoints` through `GenerationConfig`. This was discovered by reproducing the upstream example, not assumed from documentation; the deprecated path fails silently (`no frontend available`) only after a `config.validate()` warning names the replacement.

## Measured performance (native ARM64, M3 Pro, 2 threads, model resident)

Eight representative DineFlow phrases (greeting, cart confirmation, clarification, price, order-ready, menu substitution) synthesized with `en_US-ljspeech-medium` (22,050 Hz, single female speaker, 63.5 MB):

| Stage | Result |
|---|---|
| Cold model load | 0.49–0.62 s |
| Per-phrase synthesis | 0.054–0.217 s |
| Generated audio duration | 1.27–4.64 s |
| Real-time factor (synthesis time ÷ audio duration) | 0.040–0.050 (≈20–25× faster than real time) |
| Aggregate (8 phrases) | 0.879 s synthesis for 20.28 s of audio, avg RTF 0.043 |

Verified end-to-end through the real FastAPI `/api/v1/speech/synthesize` route (not a standalone script): a two-sentence cart-confirmation reply returned a 258,314-byte `audio/wav` response with HTTP 200. The model loads once per worker and stays resident, matching the existing Whisper/IndicConformer pattern; only the first request after startup pays the load cost.

These are native macOS timings for an apples-to-apples engine comparison, not the Docker container. A human naturalness rating is still pending and is tracked in [the Round 3 baseline audit](ROUND3_BASELINE_AUDIT.md). Docker CPU timings under emulated AMD64 were not separately measured this sprint and are expected to be markedly slower, consistent with the existing ASR findings.

## Docker verification (native ARM64)

`docker compose build` then `docker compose up` succeeded with the new `model-piper` stage. `GET /api/v1/capabilities` reported `"synthesis": {"provider": "piper+espeak-ng", "locales": ["en-IN", "hi-IN", "kn-IN"]}` both on first boot and after `docker compose restart` (`scripts/smoke.py --restart`), which also re-confirmed order idempotency, pricing, customization and kitchen updates against the persisted named volume (order `DF-0010`). The image grew from the previously measured ~1.93 GB (ARM64) to 2.08 GB — about +150 MB, consistent with the 63.5 MB voice weights plus the `piper_phonemize` wheel (~14 MB) and sherpa-onnx's own footprint being counted once already for IndicConformer. The full backend suite (120 tests, up from 112) and the frontend Chromium suite (12 passed, 2 skipped — both gated on an optional `DINEFLOW_TEST_AUDIO` fixture unrelated to this change, not a regression) passed against this image. AMD64 emulation was not re-verified this sprint.

Real before/after samples — eSpeak NG's exact subprocess invocation for the "before" English clips, and the live container's `/api/v1/speech/synthesize` for the Piper "after" English clips and the unchanged Hindi/Kannada eSpeak clips — are reproducible with `scripts/tts-sample.py <base_url> <output_dir>` against any running instance. They are not committed (this repository's `.gitignore` deliberately excludes `*.wav`, matching its no-retained-recordings policy); a comparison page listing them was generated for this review and is this sprint's human-listening deliverable.

## Licensing and provenance actually pinned

- Voice archive `vits-piper-en_US-ljspeech-medium.tar.bz2`: sha256 `3dfb4b759d8be032a4903a9538d128b0fda2a06ab1de6cbc2d93a97e2dd83dba`, fetched from the sherpa-onnx `tts-models` GitHub release. Dataset license: public domain ([LJSpeech](https://keithito.com/LJ-Speech-Dataset/)).
- `piper_phonemize==1.5.9`, MIT, installed from the k2-fsa-hosted wheel index (manylinux wheels exist for both `aarch64` and `x86_64`, matching this project's existing ARM64/AMD64 support).
- `sherpa-onnx`/`sherpa-onnx-core` 2.0.3: already pinned and vetted in this repository for ASR; unchanged.

## Accent research (British Piper candidates, Kokoro, Indian English) — human listening pending

The project owner's overall approval of the Piper voice and the "total"/"order" fix stands, but flagged a deeper issue: the current `en_US-ljspeech-medium` voice's American accent hurts intelligibility for Indian customers, and asked for Indian English or neutral British English to be investigated before adding more word-by-word overrides. This section records that investigation. **Nothing here has been listened to or approved — it is research, not a recommendation to switch the default.**

### Piper British (en_GB) voices — same engine, no new dependency

All three candidates the project owner named are available as sherpa-onnx-converted tarballs (`vits-piper-en_GB-<name>.tar.bz2` on the sherpa-onnx `tts-models` GitHub release) and drop into the existing `PiperVoice` class exactly like the US voice — only the model/tokens files and the phonemizer locale (`en-gb-x-rp`) change.

| Voice | License | Dataset |
|---|---|---|
| en_GB-cori-medium | CC BY 4.0 | Hi-Fi TTS reader 92 (Cori Samuel), public-domain LibriVox source audio |
| en_GB-alba-medium | CC BY 4.0 | Same Hi-Fi TTS corpus, different reader |
| en_GB-jenny_dioco-medium | Commercial use explicitly permitted; must call the voice "Jenny" (ideally "Jenny (Dioco)") in attribution if adopted, no other restriction | Jenny TTS dataset (dioco-group) |

All three use espeak's `en-gb-x-rp` phonemizer voice — **Received Pronunciation**, the most standard/formal British accent, not a regional one. This matches the project owner's "not excessively posh" caution as a real consideration to listen for.

**Phoneme-level findings, not guesses:** inspecting `en-gb-x-rp`'s actual phonemes (same method used for "total"/"order") found two further defects, now fixed in `backend/app/piper.py`'s per-locale override table (see the pronunciation-fixes section above) for whichever candidate is adopted:
- RP's intrusive-linking-/r/ rule is *broader* than American's and fires on plain word-final schwa, not just rhotic vowels — "masala dosa is"/"dosa and" otherwise gets an inserted /ɹ/ that American output for the same words does not have ("dosa" → sounds like "dosar"). Same rule affects "order" here too, by a different route than the American fix.
- RP is non-rhotic and drops the written "r" entirely in "paneer" and "sambar". Indian English, like the languages these dishes are named in, is rhotic — the override restores the /r/ for just these two words rather than undoing the accent everywhere.
- By contrast, RP's "total"/"quantity"/"item" come out with a full /t/ in the first place (`tˈəʊtəl`, `kwˈɒntɪtɪ`, `ˈaɪtəm`) — RP does not flap intervocalic /t/ the way this American voice does, so those three overrides are specific to the American voice and not needed if a British voice is adopted.
- A real, unresolved tension found by this comparison: the American voice's rhoticity keeps the /r/ Indian English speakers expect in "paneer"/"sambar" without an override, while RP drops it and needs one. Neither accent is a clean win on this dimension alone.

The American voice's "dosa"-sounds-like-"dosar" complaint (reported in the previous round of feedback) was checked the same way and found **not** to be a phonemizer defect in American English — `phonemize_espeak("dosa and", "en-us")` produces clean phonemes with no inserted /r/ in any tested sentence shape. That specific complaint is most likely the acoustic model's rendering of an unfamiliar loanword, not a rule-based bug a phoneme override can target — itself a data point in favor of evaluating a different acoustic model rather than patching further, which is what this section does.

### Kokoro-82M — investigated, not adopted

Kokoro-82M (Apache-2.0, StyleTTS2/ISTFTNet, 82M parameters) runs through the *same* sherpa-onnx dependency already used for Piper and IndicConformer (`OfflineTtsKokoroModelConfig`) — no new runtime stack required, and it does ship the exact British voices requested (`bf_emma`, `bf_isabella`, `bf_alice`, `bf_lily`, ids 20–23 in `kokoro-multi-lang-v1_0`). It was downloaded and test-rendered. Findings:
- **No Indian-English voice exists.** The `i`-prefixed voices (`if_sara`, `im_nicola`) are Italian, not Indian — confirmed directly from the official voice list, not assumed.
- **Model size is 5–6× larger**: `model.onnx` is ~330 MB plus a 26 MB `voices.bin`, versus ~60 MB for a Piper medium voice.
- **Out-of-vocabulary words are silently dropped from the audio, not mispronounced.** With both the US and GB lexicons loaded, rendering real product sentences dropped "DineFlow", "dosas" and "rupees" entirely — the plural/inflected forms and the loanwords are not in Kokoro's ~178k-entry lexicon, and sherpa-onnx's Kokoro frontend does not fall back to a rule-based phonemizer the way Piper's espeak-based one does for unknown words. For a restaurant assistant whose job is dish names and rupee amounts, silently missing words is a worse failure mode than a mispronunciation.
- Fixing that would mean hand-maintaining lexicon entries for every menu item and its inflected forms (or wiring a separate phonemizer), a materially larger maintenance burden than Piper's rule-based phonemizer plus a short, curated override table.
- Latency was comparable to Piper (~1.1s/sentence on this machine) — size and the OOV problem are the real blockers, not speed.

**Conclusion: Kokoro is not recommended at this time.** It is not ruled out forever — if its lexicon gap gets fixed upstream or someone is willing to maintain a menu-specific lexicon, it remains an option — but right now it offers no demonstrated improvement over Piper to justify 5–6× the model size and a new failure mode.

### Indian English neural TTS — re-investigated, conclusion unchanged from Phase 1

AI4Bharat's Indic Parler-TTS is Apache-2.0 on its official Hugging Face card (one third-party mirror claims gating; not confirmed against the primary source). That resolves the licensing question the project owner asked to re-examine — but it doesn't change the practical blocker: it is a Parler-TTS (prompt-conditioned, DistilBERT+GPT2-family) architecture at roughly 937M parameters, requiring `transformers`/PyTorch, not ONNX — a fundamentally different and much heavier runtime stack than sherpa-onnx, which every other local model in this project (Whisper, IndicConformer, Piper, Kokoro) shares. No ONNX export was found. Every other Indian-English-accented TTS candidate surveyed (Roxi-TTS, XTTS v2 Indian English fine-tunes, Dhee-Indic-F5, svara-TTS) is either non-commercially licensed, has an unresolved/non-commercial training-data provenance, or has no ONNX build. **No practical Indian-English voice was found that fits this project's architecture and licensing constraints.** The practical recommendation, pending the project owner's own listening, is between the current American voice (with its proven override pattern) and a British RP voice (with the new dosa/order/paneer/sambar overrides) — neither is a perfect substitute for genuine Indian-accented English, which does not exist as a viable local, commercially-licensed option today.

### What's next for this decision

A 3-way-plus comparison page covers the American voice (before any fix, and current/corrected) against all three British candidates, using the required sentence set plus five full order reviews: see the comparison page location in the handoff. No default has changed — `PIPER_MODEL_DIR`/`PIPER_PHONEMIZE_LOCALE` (new, see `docs/VOICE_ENGINE.md`) still default to the American voice. Switching the shipped default requires the project owner's listening and sign-off first.

## Human evaluation

Overall English voice quality approved by the project owner. Pronunciation improvements requested for the words "total" and "order," with additional restaurant vocabulary testing. This is a single-reviewer sign-off on the samples described in this document, not a formal multi-speaker naturalness evaluation.

**Second round:** the project owner listened to the "total"/"order" correction and confirmed it's an improvement, but reported the voice's American accent itself still hurts intelligibility, plus further specific words ("quantity", "item", "added") and dish names ("masala dosa" sounding like "masala dosar"). This is **separate and later** than the approval above — it is not retroactive approval of anything in the accent-research section, including the British Piper candidates, which the project owner has not yet heard.

## Pronunciation fixes: "total" and "order"

The project owner listened to the Phase 1 samples and approved the overall voice, flagging "total" and "order" as sounding unnatural. Reproduced by inspecting the actual phonemes `piper_phonemize.phonemize_espeak` produces (not guessed):

- **"total" → `tˈoʊɾəl`.** The medial consonant is a flapped `ɾ` (the American "butter"-style tap). This is phonetically standard American English, but this acoustic model renders it indistinctly — a model-quality limitation, not a phonemizer bug. Fix: override to the fuller, still-correct `tˈoʊtəl` (unflapped `t`).
- **"order" → `ˈɔːɹdɚ`, correct in isolation, but followed by a vowel-initial word (e.g. "is") it becomes `ˈɔːɹdɚɹ ɪz`.** espeak-ng inserts an intrusive linking `ɹ` between a word-final rhotic vowel and a following vowel — confirmed systematic by testing "order came" (no insertion, next word starts with a consonant) against "order is"/"order up"/"order arrived" (insertion every time), and the same pattern on unrelated r-final words ("water is", "sugar is", "dinner is", "actor is", "mirror is", "error is"). This is real espeak-ng behavior, not unique to "order," but "Your order is ready" and "Your order is confirmed" are two of DineFlow's most common replies, so the fix is scoped to "order" specifically rather than disabling the rule for every r-final word project-wide without evidence that the broader change is also wanted. Fix: collapse `ɔːɹdɚɹ` back to `ɔːɹdɚ`.

Both are implemented as exact IPA substring replacements on espeak's own phoneme output, in `PRONUNCIATION_OVERRIDES` in `backend/app/piper.py`, applied before the phonemes are handed to sherpa-onnx — never on the displayed transcript, matching the existing separation between `speech_text()` (number/currency normalization for speech) and the customer-visible reply. Verified: `tˈoʊɾəl`→`tˈoʊtəl` also correctly fixes "totals" (`tˈoʊɾəlz`, matched as a prefix); `ɔːɹdɚɹ`→`ɔːɹdɚ` leaves "orders" (`ˈɔːɹdɚz`, no linking-r in the first place), "water is," "sugar is," and every other unrelated r-final word untouched, and leaves "order" with no following vowel word (most of DineFlow's actual replies) untouched since that case never had the extra `ɹ`.

Five new parametrized unit tests in `backend/tests/test_synthesis.py` pin this behavior independent of whether the real model is installed. A 32-phrase regenerated sample set — the original 8 plus the 10 requested total/order phrasings plus 14 restaurant-vocabulary carrier sentences (restaurant, quantity, confirm, recommendation, vegetarian, available, masala dosa, paneer tikka, filter coffee, idli, sambar, chutney, biryani, rupees) — was generated three ways through the real pipeline (eSpeak NG, Piper before this fix, Piper after this fix) by rebuilding the Docker image with and without the fix via `git stash`, for an honest before/after. **Human listening and approval of the specific pronunciation correction is still outstanding** (the overall-voice approval above predates this fix) — these are machine-generated, machine-reproducible samples, not a confirmed fix.

A side effect of having a working Piper voice: two Chromium tests that were previously skipped for lack of a `DINEFLOW_TEST_AUDIO` fixture (`voice.spec.ts`, requiring a spoken "vegetarian" WAV and a WAV with a quiet tail) now have one — synthesized through our own Piper endpoint via `scripts/make-voice-test-fixture.py`, cross-platform (the prior macOS-only recipe used the `say` command). Chromium is now genuinely **14/14**, not 12/14 with 2 skipped. See [`docs/TESTING.md`](TESTING.md).

## What changed in code

`backend/app/piper.py` adds `PiperVoice`, following the same optional-dependency shape as `backend/app/indic.py` (`find_spec`-gated, lazy resident load, disables itself on failure rather than retrying every request). `backend/app/synthesis.py`'s `LocalSynthesis` tries Piper first for locales it covers, and falls back to eSpeak NG — for other locales, when Piper is absent, or if it raises. The single-slot, no-queue concurrency behavior ("busy" returns `None` rather than blocking) is unchanged. `docker-compose.yml`'s default build target already bakes the model in via a new `model-piper` stage, pinned the same way as `model-indic`; `PIPER_MODEL_DIR=/piper-model` ships in the default image. `scripts/fetch-piper-model.sh` gives host/dev parity with the Docker fetch.

Eight new backend tests in `backend/tests/test_synthesis.py` cover: capability reporting with zero/one/two engines available, Piper-preferred routing, fallback-on-exception (and that it disables Piper rather than retrying), fallback for locales Piper doesn't cover, and busy-returns-`None`. A ninth test exercises real audio generation through the actual downloaded model and is skipped automatically when `sherpa_onnx`/`piper_phonemize` or the model files are not present (they are not committed; they are fetched, like every other model in this project).

## Round 3 contextual update: Alba is the default English voice

Following the owner's listening decision, the default image now bakes **Piper `en_GB-alba-medium`**. The build
argument is `PIPER_VOICE` (default `alba`), and the voices are pinned by sha256 in `scripts/fetch-piper-model.sh`:

| `PIPER_VOICE` | Model | Phonemizer accent |
|---|---|---|
| `alba` (default) | en_GB-alba-medium | en-gb-x-rp |
| `jenny` | en_GB-jenny_dioco-medium | en-gb-x-rp |
| `us` (fallback) | en_US-ljspeech-medium | en-us |

One voice is loaded per deployment, with no sentence-by-sentence switching. The pronunciation dictionary is
unchanged. The fetch script writes `voice.json`, so the accent always matches the voice.

Verified in a rebuilt container: `/api/v1/capabilities` reports `"voice": "alba"` and `"accent": "en-gb-x-rp"`.
A 16-word reply synthesised in 1.3 s (first call), and the 19/19 Chromium suite, including real WAV playback,
passed. No further English voice benchmarking was done, as requested.

Hindi and Kannada stay on eSpeak NG locally. Sarvam Bulbul is available as an option for them
(`TTS_PROVIDER=sarvam`, [`SARVAM.md`](SARVAM.md)) but has **not been listened to or measured**: there is no key.

