# DineFlow pitch evidence

Team Tempest built DineFlow for the livelihoods and small business theme. Customers at Indian cafés, restaurants and small eateries can use a microphone or keyboard to order in their preferred language. Staff see confirmed orders, preparation notes and status on a kitchen queue. This prototype uses a fictional menu and demo tables.

- **Working scope.** Menu-grounded recommendations and budget filters, several dishes per request, quantity correction, preparation instructions, a separate review and confirmation step, persistent tickets and customer status. Automatic input shares one cart across English, Hindi and Kannada. Regional audio reliability varies.
- **Architecture.** React and TypeScript talk to same-origin FastAPI. FFmpeg normalizes recordings. Whisper Base identifies the acoustic language and handles English. sherpa-onnx IndicConformer handles Hindi and Kannada. A small local intent model and deterministic parser propose actions. SQLite transactions validate current prices, availability, consent and cart version.
- **Speech output.** The browser prefers installed local voices by language. eSpeak NG provides local English, Hindi and Kannada WAV fallback. Audibility and naturalness need human listening.
- **Costs and availability.** No paid API, keys or hosted inference. First build uses public model and package downloads. A deployment needs a machine, storage, electricity and ongoing maintenance. Optional browser recognition depends on the browser vendor and explicit customer choice.
- **Privacy.** The default voice path runs locally and clears recording files after transcription. No account or phone number is required. Saved orders contain table, menu items, quantities and status. Diagnostic exports include transcripts and are operator initiated.
- **Measurements.** Use the [release report](RELEASE_REPORT.md) for the frozen synthetic task denominators, latency, audio switches and known failures. Separate physical speech, synthetic clips and text results when presenting.
- **Finale and pilot.** Start with a supervised single-restaurant pilot and consented bilingual evaluation. Prioritize regional consent and code-mixed recognition, staff authentication, accessibility, retention controls and noise testing. Track correct orders, required clarifications and staff recovery effort. No market, customer or revenue figures have been validated.

[Dependency and licensing attribution](DEPENDENCIES_AND_RISKS.md)
