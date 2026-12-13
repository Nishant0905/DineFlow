# Deployment profiles, resources, privacy and cost

`DINEFLOW_PROFILE` selects a whole configuration. An explicitly set variable overrides a single choice. **A key alone
activates nothing:** without an explicit balanced or enhanced profile, DineFlow stays local even when
`SARVAM_API_KEY` is present (tested in `test_a_key_alone_turns_nothing_on`).

| | LOCAL (default) | BALANCED | ENHANCED |
|---|---|---|---|
| Speech to text | Whisper + IndicConformer (en/hi/kn) | `hybrid`: local first; Saaras `codemix` only when local is doubtful | Saaras `codemix` first; local when the cloud is unavailable |
| Understanding | Local E5 + grounded rules | Local; Sarvam Conversations only when local is unsure, or for a cloud language | Sarvam Conversations interprets every ordinary turn; DineFlow verifies it |
| Replies | Verified templates | Templates; localized by the model for ml/ta/te | Templates reworded naturally from verified facts; English reviews and confirmations keep exact wording; ml/ta/te get every reply (reviews, orders, errors included) as a checked translation (docs/NATIVE_LANGUAGE_RESPONSES.md) |
| English voice | Piper **Alba** (Jenny alternative) | Alba | Bulbul `v3` / `shubh` (`en-IN`); Alba with `SARVAM_ENGLISH_VOICE=alba` and as the fallback |
| Other voices | eSpeak NG | eSpeak NG | Bulbul `v3`, speaker `shubh` (`SARVAM_TTS_MODEL=bulbul:v4-flash` optional); eSpeak fallback |
| Languages offered | en, hi, kn | + ml, ta, te when enabled | + ml, ta, te (gu/mr/bn/pa/od if enabled) |
| Key | none | required | required |
| Order confirmation | Button, or verified local consent | Same | Same. The model never places orders |

## Launch

```bash
# Local, keyless (the standard startup; nothing leaves the server):
docker compose up -d --build

# Enhanced. SARVAM_API_KEY must be in the shell or the git-ignored .env; the overlay refuses to start without it
# or without DINEFLOW_PROFILE:
DINEFLOW_PROFILE=enhanced docker compose -f docker-compose.yml -f docker-compose.sarvam.yml up -d --build

# Balanced:
DINEFLOW_PROFILE=balanced docker compose -f docker-compose.yml -f docker-compose.sarvam.yml up -d --build
```

Optional settings, all in the overlay:
- `SARVAM_MONTHLY_BUDGET_RUPEES` (default 25)
- `DINEFLOW_LANGUAGES` (default: all eleven registry languages; administrators can narrow it on the Manage page)
- `SARVAM_TTS_MODEL`, `SARVAM_STT_MODE`, `SARVAM_NATURAL_REPLIES`
- `SARVAM_STT_PROVIDER` / `SARVAM_TTS_PROVIDER`, to override one choice

`STT_PROVIDER` in `.env` is **not** read by the overlay, so a leftover `STT_PROVIDER=hybrid` does not silently
change the enhanced profile. Use another Compose project name and `DINEFLOW_PORT` to run beside an existing
deployment.

**Verified this round.**
- Base startup (project `dineflow-r4smoke`, port 3050, no `.env`):
  - profile local, intelligence off, languages en/hi/kn, local speech, Piper and eSpeak voices
  - no `SARVAM_API_KEY` in the container
  - HTTP smoke passed, including the restart and persistence check
  - Chromium: 19/19 with the synthetic voice fixture
- Enhanced launch command (port 3060, a placeholder key, no API calls made):
  - Sarvam speech `codemix`, Bulbul `v4-flash` (since the final fixes: Bulbul `v3`), enhanced intelligence, natural replies on
  - six active languages
  - the key absent from `/capabilities`

## Resources (Docker Desktop ARM64, Apple M3 Pro)

| | Measured |
|---|---|
| Memory, local stack after smoke | 1.18 GiB. The enhanced profile keeps the same local models loaded as its fallback |
| Local text turn over HTTP | 5–6 ms median (semantic layer included) |
| Sarvam Conversations, uncached | median 401 ms, p90 508 ms (61 calls). Enhanced turns may add a second call to reword the reply |
| Saaras transcription | ≈ 0.6 s median (Round 3) |

## What leaves the system

| Data | LOCAL | BALANCED | ENHANCED |
|---|---|---|---|
| Customer recordings → Saaras | never | only when local speech is doubtful | every recording (outside pending-review consent turns, which stay local) |
| Turn context → Sarvam Conversations | never | only uncertain turns, or a cloud language | every ordinary turn |
| Reply text → Sarvam Conversations (wording or translation) | never | ml/ta/te replies | routine replies |
| Reply text → Bulbul | never | never (local voices) | non-English replies |

The **turn context** consists of:
- the customer's words
- the cart lines (ids, quantities, preparations)
- the last three exchanges, each cut to 200 characters
- the dish ids in focus and those recently suggested
- known preferences
- the menu rows for the current meal period

It never includes names, table or staff identity, session or device ids, tokens, payment data or other tables'
data.

**Retention.**
- DineFlow converts recordings in a temporary directory, deletes them after the request and never stores audio.
  Only usage counters are persisted.
- Sarvam's workspace retention is **indefinite by default**. Set it to **zero** in the Sarvam dashboard before
  serving customers.
- Sarvam's documentation does not state training use or data residency. Ask Sarvam before going live.
- Tell customers in the restaurant's notice which profile is in use.

## Cost

These are list-price estimates; Sarvam's dashboard billing is authoritative.

| Per 1,000 voice turns | BALANCED | ENHANCED |
|---|---|---|
| Saaras STT (₹0.49/min, ≈4 s per turn) | only doubtful turns (a small fraction of ≈ ₹33) | ≈ ₹33 |
| Sarvam Conversations (measured ≈ ₹0.0135 per call) | 18 of 46 turns on the hard held-out set → ≈ ₹5 | 1–2 calls per turn → ≈ ₹15–27 |
| Bulbul v3 (₹3 per 1,000 characters, ≈60-character reply) | — | ≈ ₹180 if every reply is regional (≈ ₹120 with the optional v4-flash) |

**The default ₹200 monthly cap (₹25 before Round 5) is a demonstration budget, not a restaurant budget.** The enhanced
profile would reach it after roughly 800–3,000 voice turns, depending on language mix (all-regional turns with Bulbul v3 cost
≈ ₹0.24 each; English turns ≈ ₹0.06, since English speech is always local). After that, every service falls back to
local, and the customer is told plainly when a cloud language can't be understood. Size
`SARVAM_MONTHLY_BUDGET_RUPEES` to traffic. The ceiling is persisted in SQLite, so a restart does not reset it.
