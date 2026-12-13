# Architecture

```mermaid
flowchart LR
    Browser["React / MediaRecorder"]
    Device["Table device or /device simulator (token)"]
    Consent["Consent verifier: CTC phrase scoring (hi/kn IndicConformer, en NeMo Conformer-CTC small)"]
    Auth["Staff sign-in: scrypt, hashed sessions, roles"]
    API["FastAPI / port 3000"]
    Converter["FFmpeg / normalized PCM"]
    Whisper["Resident whisper.cpp"]
    Locale["Acoustic / text / session locale evidence"]
    Conversation["Deterministic parser and local intent provider"]
    Proposal["Strict action proposal and deterministic validation"]
    DB[("SQLite / named volume")]
    Staff["Kitchen and management"]
    Voice["Matching browser voice, local Piper neural voice (en-IN), or eSpeak NG fallback"]
    Browser -->|Audio| API --> Converter --> Whisper
    Device -->|Audio / gesture| API
    Whisper -->|Transcript| API
    API -->|Review pending only| Consent -->|approve / veto / uncertain| API
    API -->|Transcript / locale / consent receipt| Browser
    Browser -->|Conversation message| API --> Locale --> Conversation --> Proposal --> DB
    API -->|Cart / reply| Browser --> Voice
    Staff <-->|Sign in / poll / change status| Auth <--> API
```

- FastAPI initializes schema at startup, seeds missing reference records and serves the built SPA at explicitly listed routes. API paths retain normal HTTP routing and validation.
- A session is scoped to a validated restaurant table and resumed with an opaque ID in browser session storage. The server stores locale, diet, budget, spice preference, recommendation order, recent dish, clarification, cart version and last order.
- The deterministic parser handles familiar requests. A resident sparse sentence-similarity model handles less direct phrasing. Unicode normalization, menu aliases and context resolve item references. Strict proposals carry bounded quantities, filters and ordered mutation steps. Mid-turn revisions change a staged step before it can reach SQLite. The database layer validates availability, price and preparation before cart operations.
- SQLite serializes writes with `BEGIN IMMEDIATE` and uses WAL for concurrent reads. A review records the cart version. Cart edits invalidate the review. Final consent checks availability and current prices, saves immutable order items and status history, then clears the cart in one transaction. The session and reviewed version form a unique key. Repeating consent returns the prior order.
- Kitchen polling fetches the board every 2.5 seconds. Terminal orders are limited to the 50 latest. Customer tracking also polls, and admin metrics use persisted records.
- The Whisper process listens only on container loopback and keeps the model warm. A provider protocol permits later speech adapters. IndicConformer runs through onnxruntime directly (frame log-probabilities; a numpy NeMo front end whose transcripts are not bit-identical to sherpa-onnx's but equally accurate: CER 0.302 vs 0.310 Hindi, 0.271 vs 0.273 Kannada on 874 synthetic clips) and loads once per locale. Intent providers suggest labels only. Consent and all order mutations are decided by deterministic rules.
- **Transcription and consent are separate.** Recognition produces the transcript. Only while a review is pending, the same audio is also scored by the consent verifier (`backend/app/consent_verifier.py`): fixed consent and non-consent phrase hypotheses scored over a CTC lattice against the model's own free decoding, plus text vetoes from every decoder. It mints the consent receipt or refuses; it never changes the transcript. See [CONFIRMATION_RELIABILITY.md](CONFIRMATION_RELIABILITY.md).
- **Staff access** goes through `backend/app/auth.py`: roles admin, kitchen and service, checked on every staff endpoint. Customers are capability-scoped by session id; devices by their own hashed tokens. See [SECURITY.md](SECURITY.md).
- **Devices** (`/api/v1/device/*`) reuse the same conversation, consent and finalization path; the server adds a confirmation gesture bound to the review id and a playback guard. See [DEVICE_MODE.md](DEVICE_MODE.md).

The demo runs one Uvicorn worker with SQLite on a local volume. Production use still needs HTTPS, deployment-level rate limits, backups and an external security review.

## Automatic turns

New sessions start in Automatic mode. Whisper chooses the decoding language; regional CTC profiles use Whisper language identification to route eligible recordings. Text script and lexical evidence plus the session locale determine the reply. Diagnostics expose the decision and interpreted plan. See [language detection](LANGUAGE_DETECTION.md) and [conversation execution](CONVERSATION_ENGINE.md).

A review issues a session-bound challenge. The transcription route issues a short-lived receipt only when the consent verifier approves. The conversation route validates the receipt alongside the current session, challenge and transcript. SQLite still owns cart version and finalization checks.
