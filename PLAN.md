# DineFlow release sprint

The sprint started on clean main at f5d0539. Use disposable containers and databases for evaluation. Preserve the running owner's instance and local model assets.

| Priority | Issue and hypothesis | Work and acceptance | Status |
|---|---|---|---|
| P0 | Language is selected in the browser and passed to forced ASR. Missing metadata means stored locale. | Introduce automatic mode, native-script and lexical evidence, session hysteresis, and real acoustic routing. Test live switches and short turns with a stable cart. | Baseline inspected |
| P0 | Confirmation is a separate state transition with a cart snapshot. | Preserve exact affirmative gating, stale-cart checks and idempotency. Verify cancelled and negated consent against database state. | Existing controls identified |
| P1 | Clause-wide intent sees a correction as a cart operation. Exact matches suppress fuzzy recovery elsewhere. | Resolve non-overlapping entity spans, stage uncertain items, apply corrections to the pending request and read back explicit changes. Verify both reported incidents and adjacent cases. | Both incidents reproduced |
| P1 | Regional speech is weak and latency matters. | Compare forced and automatic Base and available regional models on unchanged synthetic fixtures. Keep ARM64 and AMD64 builds bounded. | Baseline audio run started |
| P1 | Voice and kitchen need executable release evidence. | Run backend, build, Chromium, Compose restart smoke and network-isolated inference. Keep synthetic, physical microphone and human listening evidence separate. | Pending |
| P2 | Larger models and training have resource and licensing risk. | Check primary sources and existing checkpoints. Keep unverified derivatives out of the default image. Capture data and model decisions and human rehearsal gates. | Pending |

Dependencies include Docker Desktop, installed Chromium, macOS synthetic voices, cached public speech weights and upstream documentation. Release risks include short-utterance language ambiguity, regional acoustic errors, unverified human intelligibility and the unauthenticated localhost staff interface.

## Execution closeout

- P0 locale, cart and consent work completed. Verified automatic text switching and the selected English synthetic workflow. Regional acoustic acceptance remains open.
- P1 ordering fixes completed for the reported cases, explicit mixed actions and scoped corrections. The broader audio evaluation exposed persistent decoder errors and limits on long or ambiguous utterances.
- Release checks covered 97 backend tests, 12 Chromium tests, keyless Compose on ARM64 and emulated AMD64, offline codecs and synthesis, persistence and actual kitchen tickets.
- The isolated LoRA pilot ran and was rejected after an independent transcription comparison. Published human corpora were researched and gated examples were excluded. The local training pipeline remains reproducible.
- Human capture, regional pronunciation, intelligibility and live demo rehearsal remain external gates. See [the release report](docs/RELEASE_REPORT.md).
