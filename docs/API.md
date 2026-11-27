# API overview

The same-origin JSON API is under `/api/v1`. The exception is the root `/health` alias. The machine-readable schema is `/openapi.json`. The interactive `/docs` page uses FastAPI’s default Swagger CDN assets.

| Endpoint | Purpose |
| --- | --- |
| `GET /health`, `GET /api/v1/health` | Application status and separate speech readiness |
| `GET /api/v1/capabilities` | Active speech provider by locale, experimental and consent flags, fallback synthesis and audio limits |
| `GET /api/v1/restaurants` | Fictional demo restaurant |
| `GET /api/v1/restaurants/{id}/menu` | Localized categories, menu data, and aliases |
| `POST /api/v1/sessions` | Create a table-scoped customer session |
| `PATCH /api/v1/sessions/{id}/language` | Explicitly change the session locale and keep its cart |
| `POST /api/v1/speech/transcribe` | Multipart `audio` and optional `language` or `session_id`. Returns transcript and review flags |
| `POST /api/v1/speech/synthesize` | Accepts short `text` and `language`. Returns local WAV audio when available |
| `POST /api/v1/conversations/message` | Interpret current text or transcript against a session, return cart and assistant reply |
| `GET /api/v1/sessions/{id}/cart` | Read cart and last order |
| `POST /api/v1/sessions/{id}/cart/items` | Add an item by menu ID |
| `PATCH /api/v1/sessions/{id}/cart/items/{lineId}` | Set a cart line’s quantity |
| `DELETE /api/v1/sessions/{id}/cart/items/{lineId}` | Remove a specific cart line |
| `GET /api/v1/orders`, `GET /api/v1/orders/{id}` | Read kitchen queue or an individual order |
| `PATCH /api/v1/orders/{id}/status` | Apply a valid kitchen transition |
| `GET /api/v1/admin/menu`, `PATCH /api/v1/admin/menu/{itemId}` | Read or edit demo menu |
| `GET /api/v1/admin/summary` | Recent orders and actual counts and values |

API validation and processing errors include a machine-readable `code` and human-readable `detail`. Conversation replies include intent, language, transcript, assistant text, text formatted for speech, cart, recommendations, conversation state, clarification and confirmation flags, and optional order. Turns use the saved session locale unless the caller explicitly provides a new one. The transcript alone never changes the locale. UUID path parameters reject malformed IDs. Prices and totals are integer paise. Read-only status polling does not change stock or order state.

Final order creation is available through the conversation endpoint. An initial review and explicit final consent are separate requests. Kitchen and management endpoints are open on the local prototype.
