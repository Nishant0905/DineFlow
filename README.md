# DineFlow

**Speak. Order. Enjoy.** · Team Tempest · Final hackathon release `v2.0.0-hackathon`

**Hackathon theme** · Livelihoods and small business

DineFlow gives customers at Indian restaurants, cafés and small eateries a voice-first way to browse the menu, ask
about dishes, customise them and place an order in their own language. Restaurant staff run the kitchen, the menu and
the business from one administrator workspace.

![DineFlow customer view with the microphone, menu and cart](docs/screenshots/round2/customer-desktop.jpg)

[Mobile customer view](docs/screenshots/round2/customer-mobile.jpg) · [Kitchen queue](docs/screenshots/round2/kitchen.jpg)

## Features

| Area | What it does | Details |
| --- | --- | --- |
| Languages | 11 languages: English, Hindi, Kannada, Malayalam, Tamil, Telugu, Gujarati, Marathi, Bengali, Punjabi, Odia, plus Hinglish and other code-mixed speech. English, Hindi and Kannada run fully locally; the others need the cloud profile | [Multilingual](docs/MULTILINGUAL.md) |
| Local and cloud AI | Keyless local profile (Whisper, IndicConformer, local meaning model, Piper/eSpeak voices). Optional Sarvam AI profiles (balanced, enhanced) with a monthly budget cap | [Deployment profiles](docs/DEPLOYMENT_PROFILES.md) · [Sarvam](docs/SARVAM.md) |
| Conversational ordering | Recommendations, compound requests, self-corrections, quantities, preparation notes, cart read-back. The language model proposes; the server validates every change against the menu and cart | [Conversation engine](docs/CONVERSATION_ENGINE.md) · [Intelligence layer](docs/INTELLIGENCE_LAYER.md) |
| Dietary and nutritional intelligence | Allergies, diets and calorie/protein questions, answered from recorded menu data; allergen conflicts are flagged | [Dietary intelligence](docs/DIETARY_INTELLIGENCE.md) |
| Allergy verification | An order with an allergy conflict cannot be prepared until the kitchen verifies it | [Dietary intelligence](docs/DIETARY_INTELLIGENCE.md) |
| Group ordering | Suggests a meal for a group and budget without changing the cart; adds it on request | [Group ordering](docs/GROUP_ORDERING.md) |
| Spoken confirmation | Anyone at the table may confirm by voice. An explicit “Yes, confirm” / “Place the order” starts a five-second window in which “stop” or “cancel” (or the Stop button) cancels it; negatives, questions and unclear speech never confirm | [Spoken confirmation](docs/SPOKEN_CONFIRMATION.md) |
| Transaction safety | Integer-paise money, transactional SQLite mutations, cart-version-bound confirmation receipts, idempotent order finalisation, menu snapshots | [Transaction reliability](docs/TRANSACTION_RELIABILITY.md) |
| Unified admin workspace | One sign-in at `/admin`: overview, analytics, menu, Inspector, kitchen and orders, staff assistance, devices, API usage and budget, settings | [Admin workspace](docs/ADMIN_WORKSPACE.md) |
| Restaurant analytics | Sales, order counts, busiest hours, cancellations, language mix and AI spend, with a labelled preview mode | [Analytics](docs/ANALYTICS.md) |
| Intelligence Inspector | Per-turn view of what was heard, how it was understood, what changed and the resulting cart | [Intelligence Inspector](docs/INTELLIGENCE_INSPECTOR.md) |
| Dynamic menu management | Add and edit dishes, prices, translations, availability, nutrition and allergens | [Menu management](docs/MENU_MANAGEMENT.md) |
| Kitchen and staff | Live kitchen queue (accept, prepare, ready), staff roles (administrator, kitchen, service) with sign-in | [Security](docs/SECURITY.md) |
| Table devices | Simulated microphone-and-button table device | [Device mode](docs/DEVICE_MODE.md) |

## Docker quick start

Install Docker Desktop or Docker Engine with the Compose plugin. Allow internet access on the first build: it
downloads pinned public speech models. On Docker Desktop, 4 virtual CPUs and 4 GB of memory are a practical starting
allocation.

```sh
git clone https://github.com/Reese-Pallath/DineFlow.git
cd DineFlow
docker compose up --build
```

Open [DineFlow](http://localhost:3000). This local profile needs no keys or `.env`, and nothing leaves the machine.
The Bengaluru Kitchen is a fictional restaurant. Table 4 is the default; [table-specific links](http://localhost:3000/?table=6)
accept numbers 1–12.

| View | Location |
| --- | --- |
| Customer | [localhost:3000](http://localhost:3000) |
| Admin workspace | [localhost:3000/admin](http://localhost:3000/admin) |
| Kitchen | [localhost:3000/kitchen](http://localhost:3000/kitchen) |
| Table device simulator | [localhost:3000/device](http://localhost:3000/device) |
| Diagnostics | [localhost:3000/?voice-test=1](http://localhost:3000/?voice-test=1) |
| About | [localhost:3000/about](http://localhost:3000/about) |
| API reference | [Swagger UI](http://localhost:3000/docs) · [OpenAPI JSON](http://localhost:3000/openapi.json) |

### Staff accounts

A fresh database has no staff accounts: run `docker compose logs dineflow`, copy the one-time setup code and create
the first administrator at `/kitchen`.

For a **local demonstration only**, the demo overlay adds accounts with published passwords and enables the
Intelligence Inspector:

```sh
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build
```

| Username | Password | Role |
| --- | --- | --- |
| `demo-admin` | `demo-admin-pass` | administrator |
| `demo-kitchen` | `demo-kitchen-pass` | kitchen |
| `demo-service` | `demo-service-pass` | service |

Starting without the overlay deactivates these accounts. See [security](docs/SECURITY.md).

### Voice-only confirmation (demonstration)

By default a spoken “yes” never places an order by itself: the customer taps “Yes, confirm”. To let a spoken
confirmation place the order after the five-second stop window:

```sh
SPOKEN_CONFIRMATION=spoken docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build
```

### Cloud languages and voices (optional, Sarvam AI)

Copy `.env.example` to `.env`, set `SARVAM_API_KEY` (never commit it), then:

```sh
DINEFLOW_PROFILE=enhanced SARVAM_MONTHLY_BUDGET_RUPEES=200 \
  docker compose -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml up --build
```

The budget cap stops paid calls when the monthly meter reaches it; DineFlow then falls back to local processing. The
setup used for the hackathon demonstration combined this with `SPOKEN_CONFIRMATION=spoken`. See
[deployment profiles](docs/DEPLOYMENT_PROFILES.md).

To stop, press Ctrl+C or run `docker compose stop`. `docker compose down` keeps the database volume; adding `-v`
deletes it. Use `-p <name>` and `DINEFLOW_PORT=<port>` to run a second copy beside an existing one.

## Try the ordering flow

1. Tap the microphone, speak naturally, then tap again to send. Automatic is the default language setting; you can
   also choose a language in the header. Typing works everywhere.
2. Say “I want something vegetarian under 200 rupees.”
3. Say “Give me two masala dosas and one filter coffee.” Then “Make one dosa less spicy.”
4. Ask “Does the dosa have nuts?” or “How many calories in the idli?”, or say “I'm allergic to peanuts.”
5. Say “Suggest a meal for four people under 800 rupees.”
6. Say “Confirm my order”, listen to the read-back, then tap “Yes, confirm” (or, in voice-only mode, say it; say
   “stop” within five seconds to cancel).
7. Sign in at `/admin` and open Kitchen and orders: Accept, Start preparing, Mark ready. The customer sees each change.
   Restaurant analytics and the Intelligence Inspector show the same order.

| Language | Example |
| --- | --- |
| Indian English | “Give me two masala dosas.” |
| Hindi | “दो मसाला डोसा चाहिए।” · “हाँ, कन्फर्म।” |
| Hinglish | “Teen masala dosa chahiye.” |
| Kannada | “ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಕೊಡಿ.” |

## Architecture

React, TypeScript and Vite build the browser UI; FastAPI serves it and a same-origin API on one port (3000). SQLite,
in a named volume, owns all menu, cart, session, order and analytics state. Audio uploaded by the browser is converted
by FFmpeg and transcribed locally (whisper.cpp for English and language detection, IndicConformer for Hindi and
Kannada) or, in the cloud profiles, by Sarvam Saaras; recordings are deleted after each attempt. Transcription is kept
separate from conversation: the deterministic fast path, a local meaning model and (optionally) Sarvam's language model
propose actions, and the server validates each one against the current menu, cart and session before changing
anything. Spoken confirmation is checked by a dedicated consent verifier and bound to the reviewed cart version.
Replies use Piper (English), eSpeak NG or Sarvam Bulbul voices. See [architecture](docs/ARCHITECTURE.md),
[voice engine](docs/VOICE_ENGINE.md) and [API](docs/API.md).

## Development and tests

Prerequisites: Python 3.12, Node 20.19+ or 22.12+, npm. Docker is the simplest way to develop against real local
speech.

```sh
./scripts/dev.sh                      # FastAPI on 3000, Vite on 5173
(cd backend && ../.venv/bin/python -m pytest -q)
npm --prefix frontend run build
(cd frontend && npx playwright install chromium)
DINEFLOW_BASE_URL=http://localhost:3000 npm --prefix frontend test   # Against a disposable demo stack
python3 scripts/smoke.py --url http://localhost:3000                 # Creates and completes a test order
```

See [testing](docs/TESTING.md) for disposable databases and manual microphone checks.

## Known limitations

- This is a hackathon prototype. Public use still needs HTTPS, monitoring, load testing and an external security
  review. The container binds to host loopback by default.
- Recognition varies with background noise, speech rate, accent and code-mixing. Hindi and Kannada local recognition
  are experimental; Malayalam, Tamil, Telugu, Gujarati, Marathi, Bengali, Punjabi and Odia need the cloud profile, and
  their replies need native-speaker review.
- Voice-only confirmation accepts a clear “yes” from anyone at the table, by design; the five-second stop window is
  the safeguard. Use the default button confirmation where that is not acceptable.
- Nutrition and allergen answers come from the restaurant's recorded menu data (demo values in the seeded menu) and
  are not medical advice; customers with severe allergies should still speak to staff.
- There are no payments. Table and session management and staff-account management are not in the admin workspace
  in this release (tables open from the customer screen; staff accounts are created at first start).
- Cloud AI cost is an estimate from DineFlow's own meter; check the provider dashboard.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Docker cannot connect | Start Docker Desktop or the Docker daemon, then run `docker compose up` again. |
| Image build could not fetch a dependency | Check access to Docker Hub, Debian, npm, PyPI, GitHub and Hugging Face. Retry the build. |
| Port 3000 is busy | Set `DINEFLOW_PORT=3001` (or another free port). |
| Local speech is unavailable | Check [health](http://localhost:3000/health), [capabilities](http://localhost:3000/api/v1/capabilities) and `docker compose logs dineflow`. |
| Browser cannot use the mic | Use localhost or HTTPS and check both browser and OS permissions. |
| Cloud languages are missing | Use `DINEFLOW_PROFILE=enhanced` with the Sarvam overlay and a key; a key alone turns nothing on. |

## Further reading

[Demo guide](docs/DEMO_GUIDE.md) · [Finale demo](docs/FINALE_DEMO.md) · [Release evidence](docs/RELEASE_REPORT.md) ·
[Dependencies and risks](docs/DEPENDENCIES_AND_RISKS.md) · [Hackathon compliance](docs/HACKATHON_COMPLIANCE.md) ·
[Third-party notices](docs/THIRD_PARTY_NOTICES.md)
