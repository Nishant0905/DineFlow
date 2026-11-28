# Performance

Apple M3 Pro with 18 GiB unified memory. Docker Desktop reported 12 VM CPUs and 7.748 GiB available memory. Whisper used four CPU threads. Emulated AMD64 results do not predict native x86 performance.

| Measurement | Observed |
|---|---|
| Existing text evaluation, median full turn | 1.56 ms English, 1.46 ms Hindi, 1.42 ms Kannada |
| Updated text regression, median full turn | 1.56 ms English, 1.60 ms Hindi, 1.56 ms Kannada |
| Resident sparse model inference | 0.643 / 0.632 / 0.643 ms median by locale |
| Updated 17-case text workflow retest | 0.75 ms median backend time from menu read through response |
| Original Base held-out transcription | 1.19 s median across 60 synthetic clips |
| Final Base Automatic held-out transcription | 2.28 s median across 60. English p90/p95 2.46/2.48 s, Hindi 2.32/2.33 s, Kannada 2.32/2.33 s. |
| Base five-turn Automatic English demo | Final rerun ARM64 2.25–2.30 s, emulated AMD64 7.35–7.58 s |
| Container memory | 350.4 MiB ARM64 during the held-out load and 375% CPU at the sample. Optional regional service 809.3 MiB idle after loading both decoders. AMD64 246.7 MiB idle. These are snapshots. |
| Image sizes | About 1.097 GB ARM64 and 1.154 GB AMD64, uncompressed image metadata |
| Container restart to speech ready | 1.16 s measured from the restart command, including health polling |
| Four simultaneous ASR uploads | 1 accepted in 3.126 s, 3 bounded busy responses in 6–8 ms on isolated ARM64 |
| eSpeak WAV synthesis, isolated runtime | English 29 ms, Hindi 17 ms, Kannada 8 ms, one timed request each |
| General-purpose LLM fallback | 0%. No general-purpose fallback model in the execution path. |

The English automatic latency exceeds the two-second engineering target and the previous fixed-locale benchmark. The expensive component is the acoustic path. Diagnostics report FFmpeg conversion and combined recognition and language detection. The default avoids the additional pass that exposes Whisper language probability distributions. Playback onset, human listening and speech-to-audible latency remain unmeasured. The single inference slot rejects overlap with a localized retry response. See [runtime speech results](ASR_BENCHMARK.md).
