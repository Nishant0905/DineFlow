# DineFlow

**Speak. Order. Enjoy.** · Team Tempest · Round 2 working prototype

**Hackathon theme** · Livelihoods and small business

DineFlow gives customers at Indian restaurants, cafés and small eateries a voice-first way to browse the menu, customise dishes and place an order in English, Hindi or Kannada. Restaurant staff receive confirmed orders on a kitchen dashboard.

## Docker quick start

Install Docker Desktop or Docker Engine with the Compose plugin. Allow internet access on the first build so Docker can pull dependencies and the public multilingual Whisper model. On Docker Desktop, 4 virtual CPUs and 4 GB of memory are a practical starting allocation.

```sh
git clone <repository-url>
cd <repository-directory>
docker compose up
```

Open [DineFlow](http://localhost:3000). The build includes local speech recognition and requires no keys or `.env`. When the local speech indicator is ready, tap the microphone and allow access. The Bengaluru Kitchen is a fictional restaurant. Table 4 is the default, and [table-specific links](http://localhost:3000/?table=6) accept numbers 1–12.

| View | Location |
| --- | --- |
| Customer | [localhost:3000](http://localhost:3000) |
| Kitchen | [localhost:3000/kitchen](http://localhost:3000/kitchen) |
| Management | [localhost:3000/admin](http://localhost:3000/admin) |
| About | [localhost:3000/about](http://localhost:3000/about) |
| API reference | [Swagger UI](http://localhost:3000/docs) · [OpenAPI JSON](http://localhost:3000/openapi.json) |

To stop safely press Ctrl+C, or run `docker compose stop` from a second terminal. `docker compose down` removes the containers and keeps the database volume. Adding `-v` deletes persisted demo data.

## Who it helps

Printed menus, QR codes and busy dining rooms can make ordering difficult for people who prefer regional languages, have limited literacy or find conventional interfaces difficult to use. Voice interaction with visible transcripts and a keyboard fallback gives customers more ways to order. A live kitchen queue helps small restaurants keep track of orders with limited staff.

## Try the ordering flow

1. Tap the microphone, speak naturally, then tap again to send. Automatic is the default language setting. English, Hindi and Kannada can also be selected in the header. Low-confidence transcripts can be reviewed before sending.
2. Say “I want something vegetarian under 200 rupees.” Check the menu-grounded results and prices.
3. Say “Give me two masala dosas and one filter coffee.” The seeded cart comes to ₹290, including tax.
4. Say “Make one dosa less spicy.” The cart splits the dosa into two preparation lines.
5. Say “Confirm my order.” Review the readback, then say “Yes, confirm.” Write down the generated order number or follow the tracking link.
6. In the kitchen tab, find the order under New. Select Accept, Start preparing, then Mark ready. The customer sees status changes automatically.

| Language | Example instructions |
| --- | --- |
| Indian English | “Give me two masala dosas.” · “Is my order ready?” |
| Hindi | “दो मसाला डोसा चाहिए।” · “ऑर्डर कन्फर्म करो।” · “हाँ, कन्फर्म।” |
| Kannada | “ಎರಡು ಮಸಾಲೆ ದೋಸೆ ಕೊಡಿ.” · “ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ.” · “ಹೌದು, ದೃಢೀಕರಿಸಿ.” |

The engine also accepts menu names mixed into Hindi or Kannada and selected transliterated phrases, such as “Teen masala dosa chahiye” and “Ondu veg biryani kodi.” Availability, prices, categories and order totals come from SQLite. Ingredient answers use the menu’s recorded data and direct customers with allergies to staff.

Staff can manage prices, translations, descriptions and availability from the management view. Its confirmed order value excludes cancellations and represents order totals, since the demo has no payments.

## Architecture

React, TypeScript, Vite, Tailwind CSS and Lucide make up the browser UI. FastAPI serves compiled assets and a same-origin API. The browser’s MediaRecorder uploads audio to FastAPI. FFmpeg converts it to 16 kHz mono PCM. A resident CPU-only whisper.cpp process transcribes it. The deterministic conversation fast path and a local similarity model propose actions, and the server validates them against the current menu, cart and session. Replies follow the conversation language, including supported switches in Automatic mode. The browser prefers an installed voice in that language, with eSpeak NG available inside Docker as a local fallback. SQLite persists sessions, carts, orders and status history in a named volume. See [architecture](docs/ARCHITECTURE.md) and [voice engine](docs/VOICE_ENGINE.md).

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

The default service processes audio locally and clears temporary files after each attempt. There is no registration, payment, analytics collection or audio retention. Optional browser speech can send audio to the browser vendor. The customer must choose to enable it and can switch back. If both local playback options are unavailable, the assistant reports it in the selected language and keeps the response visible.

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

## Multilingual reliability sprint

Use the default English voice route for the live demo. Hindi and Kannada recognition remain experimental. Their conversation text and regional synthesis are available in the default image. The optional local IndicConformer profile transcribes regional cart turns with fewer errors on the synthetic evaluation. Its confidence-free output requires an explicit on-screen or typed final confirmation.

```sh
./scripts/fetch-indic-models.sh
docker compose -f docker-compose.yml -f docker-compose.indic.yml up --build
```

This mounts local Hindi and Kannada weights, about 198 MB per locale, and adds a pinned CPU runtime. Initial downloads are keyless. Later startup uses only local files. The default image packages one Whisper model. You can select the slower evaluated alternative with `WHISPER_MODEL_VARIANT=small-q5_1 docker compose up --build`.

For your own microphone evaluation, open [table 12 with diagnostics](http://localhost:3000/?table=12&voice-test=1). Select the expected intent, speak a command, check the actual transcript, reported time, cart and clarification, then mark correctness and log the result. Export the transcript-only JSON if needed. This page also offers explicitly activated experimental hands-free mode. Use a separate demo table and reset its cart between tests.

[Multilingual evaluation and screenshots](docs/MULTILINGUAL_EVALUATION.md) · [Current verification](docs/TESTING.md)

[Conversational sprint results, benchmarks and manual test guide](docs/CONVERSATIONAL_EVALUATION.md)

## Release evidence

The default decoder attempts automatic recognition in English, Hindi and Kannada. Text ordering and localized replies are available in all three. Regional acoustic recognition is experimental, and the optional IndicConformer decoders require explicit screen or typed consent for the final order. See the [release report](docs/RELEASE_REPORT.md), [language detection](docs/LANGUAGE_DETECTION.md), and [physical microphone rehearsal](docs/MANUAL_VOICE_TESTING.md) for evidence and limitations.
