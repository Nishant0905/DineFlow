# Security boundaries

DineFlow is a prototype. Nothing here has had an external security review, penetration test or production
deployment. Compose publishes the app on host loopback only; put HTTPS and a reviewed reverse proxy in front of
it before exposing it anywhere.

## Who can do what

| Actor | How it authenticates | Can |
| --- | --- | --- |
| Customer (browser) | The opaque session id it was given (a capability), valid `CUSTOMER_SESSION_HOURS` (12 h) | Converse, build its own cart, confirm its own review, read **only orders placed by that session** (`GET /api/v1/sessions/{sid}/orders/{oid}`) |
| Table device | Its own bearer token (only a SHA-256 is stored; shown once at registration) | The same as a customer, for the session the server assigns to its table. Revoked or reassigned devices are refused at once |
| `service` staff | Staff sign-in | Read orders and the menu, attend/resolve staff requests, reset a table device for a new party |
| `kitchen` staff | Staff sign-in | Everything `service` can, plus order status changes and item availability |
| `admin` staff | Staff sign-in, or the optional `STAFF_TOKEN` bearer for scripts | Everything, including menu edits, devices, staff accounts and the summary |

Every rule is enforced by the backend (`backend/app/auth.py` `PERMISSIONS`, checked in `require()`); the
frontend only hides buttons a role cannot use. Unauthenticated staff calls get 401, wrong-role calls 403.

## Staff accounts

- **No built-in passwords.** A fresh database has no staff accounts. At startup the server logs a one-time
  setup code (`docker compose logs dineflow`); whoever can read the server log opens `/kitchen` and creates the
  first administrator with it. The code is invalid once any administrator exists.
- **Hashing:** scrypt (Python standard library, N=2^14, r=8, p=1, 16-byte random salt). Minimum length 10.
- **Sessions:** 32-byte random token in an `HttpOnly`, `SameSite=Strict` cookie (`Secure` by default when
  `DINEFLOW_ENV=production`, or with `DINEFLOW_SECURE_COOKIES=1`). Only the token's SHA-256 is stored, with
  an absolute 12-hour expiry. Sign-out, deactivation, role change and password change revoke sessions at once.
- **CSRF:** cookie-authenticated writes must carry `X-Requested-With: dineflow`. Browsers cannot add a custom
  header cross-site without a CORS preflight, and this server grants none. Bearer-token calls are not cookies
  and are not affected.
- **Brute force:** 5 failed sign-ins for a username lock it for 60 s (in memory, per process). Failures do not
  reveal whether the username exists.
- **Lock-out safety:** an administrator cannot deactivate or demote their own account, so the acting
  administrator always remains.
- **No external identity provider** is used or needed.

## Demo accounts (local demonstrations only)

`docker compose -f docker-compose.yml -f docker-compose.demo.yml up` sets `DINEFLOW_DEMO_STAFF=1`, which creates
these accounts with **published** passwords and shows a "Demo accounts" banner on every staff screen:

| Username | Password | Role |
| --- | --- | --- |
| `demo-admin` | `demo-admin-pass` | admin |
| `demo-kitchen` | `demo-kitchen-pass` | kitchen |
| `demo-service` | `demo-service-pass` | service |

Containment, all tested in `backend/tests/test_auth.py`:

- The default `docker-compose.yml` never sets the variable. Starting without it **deactivates** every demo
  account and revokes its sessions, so a database used for a demo cannot carry known passwords into a normal
  start.
- `DINEFLOW_ENV=production` ignores `DINEFLOW_DEMO_STAFF` entirely (logged as an error) and deactivates demo
  accounts.
- Demo accounts never count as "an administrator exists": the setup code is still offered until a real
  administrator is created.

## Orders and order status

- A customer reads an order only through the session that placed it: another session, an expired session, or
  a guessed order id gets 404 (not 403, so existence is not revealed). The old public `GET /orders/{id}` now
  requires staff sign-in.
- Expired customer sessions are refused for conversation, speech and order reads; a device whose session has
  expired is given a fresh one.
- Device tokens: hashed at rest, shown once, never written to logs or diagnostics (tested by capturing logs
  during a full device turn). Revoking a device or moving it to another table invalidates its access to the
  old table's session immediately.
- Replay: device turns and gestures carry a request id; a repeated id replays the stored response and never
  applies twice. Order finalization is idempotent by reviewed cart version.

## Spoken and physical confirmation

Ordering always needs an explicit act after a spoken review (random challenge, cart version, menu snapshots).

- **Typed text** in device mode can never confirm. In the browser, typing "yes, confirm" or tapping Confirm is
  an explicit customer action and is accepted.
- **Spoken dispatch is off by default** (`SPOKEN_DISPATCH=button`): a verified spoken "yes" never places an order
  by itself. With `hold`, the order exists only as a deadline on the reviewed cart (no kitchen ticket) until it
  passes; `/sessions/{id}/dispatch[/stop]` act only on that unexpired session, and dispatch re-validates the cart
  version, so a stale or changed cart can never be sent.
- **Spoken consent** needs a server-side consent receipt: a 90-second HMAC over (session, review challenge,
  normalized transcript), minted only when the dedicated consent verifier approves
  ([CONFIRMATION_RELIABILITY.md](CONFIRMATION_RELIABILITY.md)). A client claiming "confident" is ignored.
  Any refusal, hesitation, change, question or staff request vetoes approval. Consent-like speech without a
  receipt is refused with "your order has not been placed".
- **Device gesture** (triple press, simulated): bound to the pending review id, the device, its table and
  session; valid for `CONFIRM_GESTURE_SECONDS` (90 s) after the review; refused while the review is still
  being played; replay-safe by request id; cancellable by a double press. Any cart change issues a new review
  id, so an old gesture cannot confirm a changed cart.
- **Undo:** the session that placed an order can cancel it by voice or text ("cancel my order", "ऑर्डर कैंसल करो",
  "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ") for two minutes, and only while the kitchen has not accepted it; afterwards the reply
  says it is a staff decision. No other session can cancel it. The "order placed" reply says so.
- **Own-voice protection:** spoken consent is not trusted while the device is playing the review (the window
  comes from the duration of the audio the server synthesized). Browser hands-free capture resumes only after
  playback ends.

## Inputs, audio and data

Cart actions validate real ids, quantity ranges, preparation options and price snapshots. SQLite serializes
writes (`BEGIN IMMEDIATE`) with parameterized SQL; compound mutations roll back on validation errors. Money is
integer paise.

Audio is size- and duration-bounded, converted under a restricted FFmpeg input configuration, held only for the
request and never stored. Local synthesis returns uncached WAV bytes. Browser vendor speech requires opt-in.
Diagnostics are explicit and can export text and cart snapshots. No recordings or diagnostics are kept in
source control.

## Not done

External security review; HTTPS termination; rate limiting beyond sign-in; persistent sign-in throttling
across restarts; audit log of staff actions; multi-restaurant tenancy; key rotation for the receipt HMAC
(restarting invalidates outstanding receipts).
