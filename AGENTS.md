# DineFlow repository guidance

- React and TypeScript with Vite serve a same-origin FastAPI API. SQLite owns all cart, menu and order state. One public port, 3000.
- Use parameterized SQL and transaction boundaries around mutations. Store money in integer paise. Finalization must validate the current cart version and menu snapshots and be idempotent.
- Keep transcription separate from conversation. Default speech stays local, with no credentials or runtime downloads. Never retain uploaded recordings. Browser recognition requires explicit opt-in.
- Keep UI strings and intent vocabulary centralized by language. Follow existing file conventions and preserve customer accessibility.
- Run backend pytest, frontend build and browser tests, and the Compose smoke script when changing the core path. Report actual results per architecture and language. Physical microphone and played speech need a human check.
- Never publish, push or deploy without the user's explicit approval.
