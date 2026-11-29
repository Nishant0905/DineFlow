# DineFlow

**Team Tempest · Round 2 working prototype**

Printed menus and QR-only ordering can make it harder for customers to order in their preferred language. DineFlow gives Indian restaurants and cafés a voice-first menu with a keyboard fallback. Customers can ask for recommendations, customize dishes and review their total. The kitchen receives confirmed orders in a live queue.

![DineFlow customer view with the microphone, menu and cart](docs/screenshots/round2/customer-desktop.jpg)

[Mobile customer view](docs/screenshots/round2/customer-mobile.jpg) · [Kitchen queue](docs/screenshots/round2/kitchen.jpg)

## Docker quick start

Install Docker Desktop or Docker Engine with the Compose plugin. Allow internet access on the first build for dependencies and pinned public Whisper Base, Hindi IndicConformer and Kannada IndicConformer weights. The regional downloads add about 376 MiB. Subsequent speech processing uses the packaged models locally. On Docker Desktop, 4 virtual CPUs and 4 GB of memory are a practical starting allocation.

```sh
git clone https://github.com/Reese-Pallath/DineFlow.git
cd DineFlow
docker compose up
```

Open [DineFlow](http://localhost:3000). The build includes local speech recognition and requires no keys or `.env`. When the local speech indicator is ready, tap the microphone and allow access. The Bengaluru Kitchen is a fictional restaurant. Table 4 is the default, and [table-specific links](http://localhost:3000/?table=6) accept numbers 1–12.

| View | Location |
| --- | --- |
| Customer | [localhost:3000](http://localhost:3000) |
| Kitchen | [localhost:3000/kitchen](http://localhost:3000/kitchen) |
| Admin | [localhost:3000/admin](http://localhost:3000/admin) |
| Diagnostics | [localhost:3000/?voice-test=1](http://localhost:3000/?voice-test=1) |
| About | [localhost:3000/about](http://localhost:3000/about) |
| API reference | [Swagger UI](http://localhost:3000/docs) · [OpenAPI JSON](http://localhost:3000/openapi.json) |

To stop safely press Ctrl+C, or run `docker compose stop` from a second terminal. `docker compose down` removes the containers and keeps the database volume. Adding `-v` deletes persisted demo data.

## Try the ordering flow

1. Tap the microphone, speak naturally, then tap again to send. Automatic is the default language setting. English, Hindi and Kannada can also be selected in the header. Low-confidence transcripts can be reviewed before sending.
2. Say “I want something vegetarian under 200 rupees.” Check the menu-grounded results and prices.
3. Say “Give me two masala dosas and one filter coffee.” The seeded cart comes to ₹290, including tax.
4. Say “Make one dosa less spicy.” The cart splits the dosa into two preparation lines.
5. Say “Confirm my order.” Review the readback, then say “Yes, confirm.” Write down the generated order number or follow the tracking link.
6. Open Kitchen using the navigation and find the order under New. Select Accept, Start preparing, then Mark ready. The customer sees status changes automatically.

| Language | Example instructions |
| --- | --- |
| Indian English | “Give me two masala dosas.” · “Is my order ready?” |
| Hindi | “दो मसाला डोसा चाहिए।” · “ऑर्डर कन्फर्म करो।” · “हाँ, कन्फर्म।” |
| Kannada | “ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಕೊಡಿ.” · “ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ.” · “ಹೌದು, ದೃಢೀಕರಿಸಿ.” |

The engine also accepts menu names mixed into Hindi or Kannada and selected transliterated phrases, such as “Teen masala dosa chahiye” and “Ondu veg biryani kodi.” Availability, prices, categories and order totals come from SQLite. Ingredient answers use the menu’s recorded data and direct customers with allergies to staff.

Staff can manage prices, translations, descriptions and availability from the management view. Its confirmed order value excludes cancellations and represents order totals, since the demo has no payments.

## Architecture

React, TypeScript, Vite, Tailwind CSS and Lucide make up the browser UI. FastAPI serves compiled assets and a same-origin API. The browser’s MediaRecorder uploads audio to FastAPI. FFmpeg converts it to 16 kHz mono PCM. A resident CPU-only whisper.cpp process detects the acoustic language. Whisper Base handles English and pinned sherpa-onnx IndicConformer models handle Hindi and Kannada. All three are available in the same session. The regional recognizers load on first use. The deterministic conversation fast path and a local similarity model propose actions, and the server validates them against the current menu, cart and session. Replies follow the conversation language, including supported switches in Automatic mode. The browser prefers an installed voice in that language, with eSpeak NG available inside Docker as a local fallback. SQLite persists sessions, carts, orders and status history in a named volume. See [architecture](docs/ARCHITECTURE.md) and [voice engine](docs/VOICE_ENGINE.md).

## Development and tests

Prerequisites are Python 3.12, Node 20.19+ or 22.12+, and npm. Docker is the simplest way to develop against real local speech.

```sh
./scripts/dev.sh                      # FastAPI on 3000, Vite on 5173
(cd backend && ../.venv/bin/python -m pytest -q)
npm --prefix frontend run build
(cd frontend && npx playwright install chromium)
npm --prefix frontend test            # Use a disposable demo database
./scripts/smoke-test.sh               # Creates an order on table 12
python3 scripts/voice-smoke.py        # macOS synthetic speech, creates test orders
```

The host development server can serve text and ordering when a local speech binary, model or FFmpeg is absent. See [testing commands and observed results](docs/TESTING.md) for disposable databases, persistence checks and manual microphone verification.

## Privacy and prototype limits

The default service processes audio locally and clears temporary files after each attempt. There is no registration, payment, analytics collection or audio retention. Optional browser speech sends audio to the browser vendor if that implementation uses a remote service. It is available in diagnostics and requires explicit customer opt-in. It uses the current locale as a fixed hint, and may depend on internet access and browser support. Availability and pricing are controlled by the browser vendor. If both local playback options are unavailable, the assistant reports it in the selected language and keeps the response visible.

Recognition varies with background noise, speech rate, accents, regional language and code-mixing. The assistant may ask for a different dish name or show an editable transcript. The container is bound to host loopback for the demonstration. Public use needs authenticated staff routes, HTTPS, appropriate data access controls, monitoring and production load tests.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Docker cannot connect | Start Docker Desktop or the Docker daemon, then run `docker compose up` again. |
| Image build could not fetch a dependency | Check access to Docker Hub, Debian, npm, PyPI, GitHub and Hugging Face. Retry the build. |
| Port 3000 is busy | Stop the other process using port 3000, then start DineFlow. |
| Local speech is unavailable | Check [health](http://localhost:3000/health), [capabilities](http://localhost:3000/api/v1/capabilities) and `docker compose logs dineflow`. |
| Browser cannot use the mic | Use localhost or HTTPS and check both browser and OS permissions. Localhost refers to the device running the browser. |
| Speech is slow or unclear | Use shorter clips near the mic, try a supported-language override for that session, or edit the transcript via Type instead. |
| Responses are silent | Check mute, allow playback and install the appropriate local device voice. Visible replies work either way. |

## Roadmap

Evaluate speech with consenting bilingual speakers in noisy environments, expand the menu vocabulary and add access controls for staff. A production pilot would also need a security and accessibility review and a tested data-retention policy.

[Three-minute demo guide](docs/DEMO_GUIDE.md) · [Dependencies and risks](docs/DEPENDENCIES_AND_RISKS.md) · [Round 2 compliance](docs/HACKATHON_COMPLIANCE.md)

## Measured performance

The Round 2 benchmark used 60 synthetic clips on an Apple M3 Pro with Linux ARM64 Docker and four Whisper threads. Automatic mode had an overall median transcription time of **2.06 s**. Each language used a continuous ordering scenario, so an early miss could affect later exact-task scores.

| Language | Median transcription | Exact tasks in Automatic mode |
| --- | ---: | ---: |
| English | 2.43 s | 8/20 |
| Hindi | 1.32 s | 11/20 |
| Kannada | 1.45 s | 1/20 |

The same customer page, microphone and cart support Automatic language turns in English, Hindi and Kannada. A synthetic English → Hindi → English → Hindi → Kannada session reached the kitchen with a later English voice confirmation. Broader Hindi and Kannada recognition remains experimental, particularly for code-mixing and short affirmative turns. Use the explicit on-screen confirmation if regional voice confirmation is rejected. The team's final physical rehearsal passed 9 of 10 steps. Code-switched and noisy speech remain unreliable. The synthetic results describe those fixtures. Restaurant accuracy, human listening quality and native x86 performance remain unmeasured.

[Release evidence](docs/RELEASE_REPORT.md) · [Language routing](docs/LANGUAGE_DETECTION.md) · [Physical rehearsal](docs/MANUAL_VOICE_TESTING.md) · [Pitch evidence](docs/PITCH_EVIDENCE.md)

Use **Start a fresh demo session** in [diagnostics](http://localhost:3000/?voice-test=1) to start with an empty cart in Automatic mode and preserve historical orders. Diagnostics can export transcripts and cart outcomes. Use them with demo speech because exported transcripts may contain anything the speaker said.

To use Whisper only with the current application, run `DINEFLOW_BUILD_TARGET=runtime docker compose up --build`. See [.env.example](.env.example) for overrides.

## Third-party credits

See the dependency, model, visual asset and dataset credits. [Third-party notices](docs/THIRD_PARTY_NOTICES.md)
