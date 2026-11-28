# Isolated Whisper training experiment

The only trained candidate was a small domain-adaptation pilot. Hugging Face Whisper Base was pinned to `e37978b90ca9030d5170a5c07aadb050351a65bb`. Training used an Apple M3 Pro with 18 GiB unified memory, PyTorch 2.7.1 on MPS, Transformers 4.52.4 and PEFT 0.15.2. Rank 4 LoRA and alpha 8 targeted the query and value projections in decoder cross-attention. Seed 17, AdamW and learning rate 0.0001 were used for one pass over 12 clips. The first launch raced dependency installation and exited on missing PEFT. Retrying after installation completed the run.

- Training covered 34.42 seconds of synthetic restaurant speech across English, Hindi and Kannada. Validation contained 5.55 seconds of separate synthetic English. No human speech data was acquired or used.
- Validation cross-entropy moved from 0.84115 to 0.83926 on two English clips. Training took 12 optimizer updates. The measured process wall time including first model download was 210.82 s. Maximum RSS was 824 MB and peak memory footprint was 2.54 GB in macOS `time -l` output. Adapter weights occupied 199,960 bytes.
- Independent audio contained 20 synthetic prompts per language. Both model states used the same forced-language generation, resampling and scoring. WER can exceed 100% when the decoder inserts tokens.

| Locale | Base WER / CER | LoRA WER / CER | Base / LoRA median decode |
|---|---:|---:|---:|
| English | 19.5% / 10.7% | 19.5% / 10.7% | 156.5 / 154 ms |
| Hindi | 166.0% / 107.5% | 166.0% / 107.5% | 217.5 / 216 ms |
| Kannada | 122.4% / 101.1% | 127.1% / 106.6% | 398.5 / 422.5 ms |

The loss change did not translate into a transcription gain. The candidate remained outside the release. No merged GGML export, quantization, ASR confidence evaluation or true voice-to-kitchen comparison was run with these experimental weights. Extending this pilot on general Indian, balanced domain or code-mixed speech requires a licensed representative subset with speaker-disjoint evaluation. Earlier Vistaar and IndicWhisper research informed candidate selection. No MLX training runtime was used.

[Reproduction commands](../training/README.md) · [dataset card](DATASET_CARD.md) · [Whisper Base model](https://huggingface.co/openai/whisper-base)

Typed transcript replay supplied these additional product-level comparisons on the same fixtures. The replay exercised the live conversation API with a fixed expected locale, without acoustic or voice consent gates.

| Locale | Base / adapter exact entity sets | Base / adapter exact task and cart |
|---|---:|---:|
| English | 6/9 / 6/9 | 6/20 / 6/20 |
| Hindi | 1/9 / 1/9 | 0/20 / 0/20 |
| Kannada | 0/9 / 0/9 | 1/20 / 1/20 |

Reproduce with `python3 training/scripts/score_cart.py /tmp/comparison.json scripts/eval/commands.json --url http://localhost:3012` against a disposable service. This creates test tickets. It measures transcript interpretation only.
