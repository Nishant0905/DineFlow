# Model decisions

The [runtime ASR comparison](ASR_BENCHMARK.md) uses unchanged synthetic fixtures across Whisper Base, Small q5_1 and the optional IndicConformer profile. The [training report](TRAINING_REPORT.md) compares the original Transformers Whisper checkpoint against a trained decoder LoRA on the same independent audio. The model registry identifies which weights ship. [Model registry](MODEL_CARD.md)

The existing sparse classifier uses about 9.8 kB of examples and remains resident. Its isolated benchmark medians were 0.643 ms English, 0.632 ms Hindi and 0.643 ms Kannada. It intentionally abstains and covers a subset of labels. The full stack also uses menu evidence, deterministic proposals and session context. Results for those two paths have different denominators.

A local LLM was considered for unsupported compound grammar. The public Apache-2.0 Qwen2.5-1.5B-Instruct GGUF publishes a 1.12 GB Q4_K_M artifact. Kannada and structured order accuracy were unverified for this application. It was screened on footprint and product risk. Inference, structured JSON validity and latency were unmeasured. The release uses a bounded parser and deterministic SQLite validation with zero LLM calls. [Qwen artifact registry](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/main)

IndicWhisper and the official multilingual IndicConformer checkpoint were researched. This sprint evaluated the installed regional ONNX export. Public catalog support does not establish safe menu transcription, code switching or consent. Browser recognition remains a user-opted, external alternative with no evaluated vendor accuracy. [AI4Bharat Vistaar](https://github.com/AI4Bharat/vistaar) · [AI4Bharat IndicConformer](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual)

## Dedicated acoustic language identification

SpeechBrain VoxLingua107 ECAPA-TDNN was benchmarked separately on the same 60 synthetic inputs with the pinned public revision `0253049ae131d6a4be1c4f0d8b0ff483a0f8c8e9`. The Apache-2.0 model bundle is about 86 MB. Its checkpoint bytes matched the published hashes. On host ARM64 CPU with three threads, English identification was 1/20, Hindi 17/20 and Kannada 8/20. Median inference was 22.89, 20.39 and 23.18 ms respectively. On clips under two seconds it was 0/7, 12/15 and 2/7. Local model initialization took 0.135 s after Python imports, and process peak RSS was about 583 MB. The test excludes downloads and is a single synthetic speaker per locale.

The candidate improved Kannada acoustic labels and regressed English sharply versus Whisper. It was rejected as a general router. The model scores were recorded as model outputs, without confidence calibration or production thresholds. [Upstream model card and weights](https://huggingface.co/speechbrain/lang-id-voxlingua107-ecapa)
