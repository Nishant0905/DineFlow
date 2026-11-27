# Architecture

```mermaid
flowchart LR
    Browser["React / MediaRecorder"]
    API["FastAPI / port 3000"]
    Converter["FFmpeg / normalized PCM"]
    Whisper["Resident whisper.cpp"]
    Conversation["Deterministic conversation engine"]
    DB[("SQLite / named volume")]
    Staff["Kitchen and management"]
    Voice["Browser speech synthesis"]
    Browser -->|Audio| API --> Converter --> Whisper
    Whisper -->|Transcript| API
    API -->|Transcript / confidence| Browser
    Browser -->|Conversation message| API --> Conversation --> DB
    API -->|Cart / reply| Browser --> Voice
    Staff <-->|Poll / change status| API
```

- FastAPI initializes schema at startup, seeds missing reference records and serves the built SPA at explicitly listed routes. API paths retain normal HTTP routing and validation.
- A session is scoped to a validated restaurant table and resumed with an opaque ID in browser session storage. The server stores cart version, preparation lines, recommendations, clarification and last order.
- Unicode normalization, spoken aliases and a conservative similarity threshold ground requests in the menu. Filters and card recommendations use available database items. Missing or ambiguous names can trigger clarification.
- SQLite serializes writes with `BEGIN IMMEDIATE` and uses WAL for concurrent reads. A review records the cart version. Cart edits invalidate the review. Final consent checks availability and current prices, saves immutable order items and status history, then clears the cart in one transaction. The session and reviewed version form a unique key. Repeating consent returns the prior order.
- Kitchen polling fetches the board every 2.5 seconds. Terminal orders are limited to the 50 latest. Customer tracking also polls, and admin metrics use persisted records.
- The Whisper process listens only on container loopback and keeps the model warm. A provider protocol permits later speech adapters. Conversation rules own interpretation and all order mutations. New providers should supply transcripts or bounded intent suggestions without bypassing validation.

The demo runs one Uvicorn worker with SQLite on a local volume. Staff API clients can update demo orders and menu records without login. Production use needs authenticated staff and customer access, HTTPS, session expiry, deployment-level rate limits and backups.
