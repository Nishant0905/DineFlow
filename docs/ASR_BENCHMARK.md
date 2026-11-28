# Runtime ASR comparison

The same 60 macOS-synthesized held-out recordings were passed through FFmpeg and real ASR. Each locale forms a sequence so a bad early turn can affect downstream cart correctness. Task success requires the expected intent and exact cart/order signature. Speech language correctness and reply language correctness are measured separately. Forced routes have no automatic language-identification score. One speaker per locale makes this a regression tool. Physical microphone capture and human accents require separate evidence.

| Configuration | English tasks | Hindi tasks | Kannada tasks | Median transcribe by locale |
|---|---:|---:|---:|---|
| Starting Base, forced | 8/20 | 0/20 | 0/20 | 1,183 / 1,190 / 1,211 ms |
| Updated Base, automatic initial run | 10/20 | 0/20 | 0/20 | 2,243 / 2,276 / 2,356 ms |
| Final Base, automatic | 8/20 | 0/20 | 0/20 | 2,300 / 2,271 / 2,284 ms |
| Starting IndicConformer, forced | — | 13/20 | 7/20 | Hindi 92 ms / Kannada 100 ms |
| Updated optional IndicConformer, automatic | — | 11/20 | 1/20 | Hindi 1,201 ms / Kannada 3,400 ms |

In the initial Base automatic run, usable decoder outputs had the expected acoustic locale on 20/20 English, 17/20 Hindi and 3/20 Kannada clips. The API returned the expected reply locale in 19/20, 1/20 and 0/20 clips, counting rejected or held turns as misses. Missing Kannada audio labels and unrelated-script output were common. The optional profile improves Hindi when the Whisper acoustic router reaches CTC. It fails many Kannada clips before CTC because the detector selects another language. Forced regional performance is an upper comparison for this router, with screen or text consent still required.

English demonstration with Base completed 5/5 using Automatic on ARM64 and on emulated AMD64. The final kitchen ticket totaled ₹290 and included the split spice instruction. Small q5_1 completed 1/5 and took about 8.5 seconds per request in the sampled ARM64 run. Its recognized order included “filled Trakoffi,” and its exact final affirmative lacked sufficient acoustic confidence. Larger weights were rejected for the default. The original near-1.2-second Base benchmark used a fixed decode locale. Automatic inference incurs a real extra acoustic cost.

The runtime candidates all keep public weights on disk after setup. The default build licenses and pins the known CPU path. The optional regional route requires the approximately 198 MB weight for each chosen locale. The experimental Torch/MPS adapter was compared separately because it uses a different inference stack. See the [training report](TRAINING_REPORT.md) and [model registry](MODEL_CARD.md).

## Final held-out run and public audio probe

The final release Base run returned the expected acoustic locale on 20/20 English, 17/20 Hindi and 3/20 Kannada clips. Expected reply locale was returned in 18/20, 0/20 and 0/20, counting held or rejected turns as misses. The final exact-task result matched the baseline total at 8/60. English included a mistranscribed multi-item add (“I'd like to Masala Dossess and to fill the coffees”), which changed later cart expectations. Eleven Kannada inputs were rejected with an unsupported acoustic label. Two had no usable speech result. Strict consent and unresolved-clarification checks also account for task losses. [Machine-readable aggregates](evaluation/release-summary.json)

An exploratory public human-audio check used CoSHE-500 rows 0–4. These are five long, conversational Hinglish clips totaling 118.84 seconds, separate from all training and restaurant task scoring. Base Automatic returned transcripts for four clips and held one for review. Corpus WER was 98.9%. Forced Hindi returned five transcripts, held two for review, and reached 97.0% WER. This is a five-clip probe with script-sensitive scoring. It cannot estimate product ordering accuracy or the wider human accent distribution. Audio was fetched into memory and discarded. No transcript text or audio from this dataset is included in the repository. [CoSHE-500 by Trelis, sourced from Soket Labs CoSHE under CC BY-NC 4.0](https://huggingface.co/datasets/Trelis/CoSHE-500)
