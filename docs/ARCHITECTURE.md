# Architecture

```mermaid
flowchart LR
    Browser["React / MediaRecorder"]
    API["FastAPI / port 3000"]
    Converter["FFmpeg / normalized PCM"]
    Whisper["Resident whisper.cpp"]
    Locale["Acoustic / text / session locale evidence"]
    Conversation["Deterministic parser and local intent provider"]
    Proposal["Strict action proposal and deterministic validation"]
    DB[("SQLite / named volume")]
    Staff["Kitchen and management"]
    Voice["Matching browser voice or local eSpeak NG"]
    Browser -->|Audio| API --> Converter --> Whisper
    Whisper -->|Transcript| API
    API -->|Transcript / locale / consent receipt| Browser
    Browser -->|Conversation message| API --> Locale --> Conversation --> Proposal --> DB
    API -->|Cart / reply| Browser --> Voice
    Staff <-->|Poll / change status| API
```

- FastAPI initializes schema at startup, seeds missing reference records and serves the built SPA at explicitly listed routes. API paths retain normal HTTP routing and validation.
- A session is scoped to a validated restaurant table and resumed with an opaque ID in browser session storage. The server stores locale, diet, budget, spice preference, recommendation order, recent dish, clarification, cart version and last order.
- The deterministic parser handles familiar requests. A resident sparse sentence-similarity model handles less direct phrasing. Unicode normalization, menu aliases and context resolve item references. Strict proposals carry bounded quantities, filters and ordered mutation steps. Mid-turn revisions change a staged step before it can reach SQLite. The database layer validates availability, price and preparation before cart operations.
- SQLite serializes writes with `BEGIN IMMEDIATE` and uses WAL for concurrent reads. A review records the cart version. Cart edits invalidate the review. Final consent checks availability and current prices, saves immutable order items and status history, then clears the cart in one transaction. The session and reviewed version form a unique key. Repeating consent returns the prior order.
- Kitchen polling fetches the board every 2.5 seconds. Terminal orders are limited to the 50 latest. Customer tracking also polls, and admin metrics use persisted records.
- The Whisper process listens only on container loopback and keeps the model warm. A provider protocol permits later speech adapters. The optional IndicConformer recognizers load once per locale and remain resident. Intent providers suggest labels only. Exact consent and all order mutations are handled by deterministic rules.

The demo runs one Uvicorn worker with SQLite on a local volume. Staff API clients can update demo orders and menu records without login. Production use needs authenticated staff and customer access, HTTPS, session expiry, deployment-level rate limits and backups.

## Automatic turns

New sessions start in Automatic mode. Whisper chooses the decoding language; regional CTC profiles use Whisper language identification to route eligible recordings. Text script and lexical evidence plus the session locale determine the reply. Diagnostics expose the decision and interpreted plan. See [language detection](LANGUAGE_DETECTION.md) and [conversation execution](CONVERSATION_ENGINE.md).

A review issues a session-bound challenge. The transcription route can issue a short-lived receipt for a high-confidence exact affirmative. The conversation route validates the receipt alongside the current session and challenge. SQLite still owns cart version and finalization checks.
