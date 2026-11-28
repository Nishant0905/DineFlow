# Prototype security boundaries

Compose publishes the app on host loopback. Kitchen and management are unauthenticated local demo surfaces. Use authenticated roles, HTTPS and a separate production review before any public exposure.

Cart actions validate real IDs, quantity ranges, preparation options and price snapshots. SQLite serializes writes with parameterized SQL. Compound mutations roll back on validation errors. Session IDs are opaque. Completed orders retain immutable line snapshots, and finalization is idempotent by reviewed version. The client includes a turn ID for duplicate suppression, and the server retains the 32 most recent identifiers per session without saving their transcripts.

A review creates a random challenge. Local transcription issues a 90-second HMAC receipt only for a sufficiently confident exact affirmative. Receipts are bound to the session, challenge and normalized transcript. Repeat delivery cannot create another order. A server restart invalidates outstanding receipts. IndicConformer and browser speech require separate explicit screen or typed consent. Server receipts document recognition evidence. Authorization still depends on the separate review state and explicit customer action.

Audio is bounded, converted under a restricted FFmpeg input configuration and stored temporarily for transcription. Local synthesis returns uncached WAV bytes. Diagnostics are explicit and can export text and cart snapshots. Browser vendor speech requires opt-in. No recordings or diagnostics are kept in source control.
