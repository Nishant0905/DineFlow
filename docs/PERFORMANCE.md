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

## Round 3 benchmark (2026-12-10)

`scripts/perf-bench.py` against the rebuilt default image (`dineflow-consent` project, demo override), Apple M3 Pro,
Docker Desktop ARM64 with 12 VM CPUs and 7.75 GiB. Synthetic macOS-voice turns ("Add two idlis" and a consent
phrase per language). Profiles were applied with `docker update --memory/--cpus` on the running container. All
milliseconds; p50 / p95. Unbounded n=10 per stage, constrained n=5 (small samples).

| Stage | Profile | English | Hindi | Kannada |
| --- | --- | --- | --- | --- |
| Audio conversion (FFmpeg) | unbounded | 72 / 91 | 71 / 72 | 71 / 73 |
| Recognition (+ language detection) | unbounded | 1502 / 1553 | 54 / 67 | 102 / 120 |
| Consent verification (review pending; all 3 models) | unbounded | 337 / 1864\* | 213 / 265 | 217 / 246 |
| Conversation turn | unbounded | 7 / 9 | 9 / 12 | 7 / 7 |
| Reply synthesis | unbounded | 214 / 243 (Piper) | 15 / 22 (eSpeak) | 10 / 10 (eSpeak) |
| Spoken order turn, end to end | unbounded | **1804 / 1906** | **156 / 165** | **194 / 209** |
| Spoken order turn, end to end | 4 GB, 4 CPU | 1834 / 1898 | 186 / 187 | 204 / 270 |
| Spoken order turn, end to end | 2 GB, 2 CPU | 3516 / 3582 | 274 / 276 | 288 / 292 |
| Consent turn (upload → order), end to end | unbounded | 1918 / 3458\* | 411 / 471 | 403 / 427 |
| Consent turn, end to end | 2 GB, 2 CPU | 3699 | 620 | 762 |

\* first request loads the English consent model (lazy); steady state is the p50.

Hindi and Kannada here are forced-locale turns (IndicConformer, no Whisper); automatic language routing adds a
Whisper pass (see the 60-case suite, median 3.2 s on a busy machine).

| Resources | Unbounded | 4 GB / 4 CPU | 2 GB / 2 CPU |
| --- | --- | --- | --- |
| Container memory, peak during load (all models resident) | 1299 MiB | 1328 MiB | 1350 MiB |
| CPU peak | 782 % | 413 % | 206 % |
| OOM kills / restarts | 0 | 0 | 0 |

Idle after start (models load lazily): 245 MiB. Image: 2.41 GB uncompressed (ARM64, includes Whisper Base,
IndicConformer hi/kn, the 46 MB English consent model and Piper). **4 GB is comfortable; 2 GB works with all
models loaded but roughly doubles English latency.** Not measured: native x86, a Raspberry-class host, power.

### Multi-table concurrency

| | Unbounded | 4 GB / 4 CPU | 2 GB / 2 CPU |
| --- | --- | --- | --- |
| 8 tables in parallel, 6 text turns each (add, total, review, confirm, repeated confirm) | 282 turns/s | 174 turns/s | 272 turns/s |
| Turn latency p50 / p95 | 7.5 / 85 ms | 6.0 / 111 ms | 6.3 / 86 ms |
| Orders created / expected / duplicates | 8 / 8 / 0 | 8 / 8 / 0 | 8 / 8 / 0 |
| 4 simultaneous speech uploads | 1 accepted (1.6 s), 3 `speech_busy` in 2–3 ms | same | 1 accepted (3.1 s), 3 busy |

Text turns scale across tables (SQLite WAL, `BEGIN IMMEDIATE`); each table got exactly its own order and the
repeated confirmation created nothing. **Speech is one inference slot**: simultaneous uploads get an immediate,
localized "busy, try again" rather than queueing. A restaurant with several tables speaking at once needs automatic
client retry on `speech_busy` or more inference workers; neither was added or measured in this round.

## Final Round 3 benchmark (after the one-voice check and button default)

Same machine and script (`scripts/perf-bench.py`, now also reporting reply audio length and complete response),
rebuilt image on `dineflow-qa`. English consent phrase is now "Yes, confirm my order." (what the review asks
for). p50 / p95 ms; unbounded n=6, 2 GB / 2 CPU n=5.

| Measure | Profile | English | Hindi | Kannada |
| --- | --- | --- | --- | --- |
| Recognition (+ language detection) | unbounded | 1090 / 1094 | 49 / 68 | 100 / 108 |
| Consent verification (3 models + one-voice check) | unbounded | n/a\* | 189 / 228 | 187 / 200 |
| Reply synthesis | unbounded | 154 / 799 (Piper) | 19 / 42 | 9 / 10 |
| **Time to first audible response** (upload → reply audio ready) | unbounded | **1336 / 1983** | **163 / 185** | **198 / 208** |
| Spoken reply length | — | 5201 | 4119 | 3435 |
| **Complete response** (first audio + reply played) | unbounded | 6575 / 6976 | 4281 / 4304 | 3633 / 3643 |
| Time to first audible response | 2 GB / 2 CPU | 2634 / 2641 | 233 / 313 | 245 / 334 |
| Consent turn end to end (upload → answer) | unbounded | 1443 / 1515 | 354 / 402 | 352 / 358 |

\* English consent was refused with `consent_overlap` before the verifier's latency is reported (the one-voice
check's false alarm on this voice, see CONFIRMATION_RELIABILITY.md), so only the end-to-end time is measured.

The one-voice check itself: p50 1.5 ms, p95 2.3 ms per recording; its weights are 134 KB. **Deliberate
delays are separate from processing latency:** with the default `button` mode there is none. With
`SPOKEN_DISPATCH=hold`, the order reaches the kitchen about announcement (≈7 s English, ≈5.6 s Hindi, ≈7.1 s
Kannada, estimated at 14 characters a second) + 5 s after the answer: about 10-12 s.

| Resources | Unbounded | 2 GB / 2 CPU |
| --- | --- | --- |
| Peak container memory (all models resident) | 1043 MiB | 1095 MiB |
| CPU peak | 953 % | 210 % |
| OOM kills / restarts | 0 | 0 |
| 8 tables × 6 text turns | 264 turns/s, p95 110 ms, 8/8 orders, 0 duplicates | 297 turns/s, p95 83 ms, 8/8, 0 duplicates |
| 4 simultaneous uploads | 1 accepted (1.2 s), 3 `speech_busy` in 2.5 ms | 1 accepted (2.4 s), 3 busy |

Speech is still **one inference at a time**; simultaneous uploads get an immediate, localized "busy, try again".
There is no queue (bounded or otherwise); not changed this round. Peak memory is lower than the earlier run
(1.3 GB); the difference was not investigated, so plan on about 1.4 GB.
