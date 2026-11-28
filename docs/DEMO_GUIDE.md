# Demonstrate DineFlow in under three minutes

| Time | Show |
| --- | --- |
| 0:00–0:15 | Introduce Team Tempest and the challenge of ordering from a busy restaurant in a preferred language. Open [table 4](http://localhost:3000/?table=4) and [Kitchen](http://localhost:3000/kitchen) in separate tabs. |
| 0:15–0:40 | Grant microphone permission. Tap, say “I want something vegetarian under 200 rupees,” then tap to send. Show the transcript and real menu prices. |
| 0:40–1:10 | Say “Give me two masala dosas and one filter coffee.” Show ₹290. Say “Make one dosa less spicy.” Show the separate preparation line. |
| 1:10–1:35 | Say “Confirm my order,” let the app present the readback, then say “Yes, confirm.” Show the new order number. |
| 1:35–2:05 | Switch to Kitchen. The new order should appear automatically. Show the table and instruction. Accept, start preparing, then mark ready. |
| 2:05–2:25 | Show the customer status change, or ask “Is my order ready?” |
| 2:25–2:45 | Show the Compose command and loopback architecture. Explain that FFmpeg and the multilingual Whisper model ship in the local image and that SQLite retains the order. |

Record with a quiet mic, recent browser and clear individual utterances. Ensure local speech is ready before recording. If no locale-matched synthesis voice is available, keep the actual microphone capture and show the visible replies as you narrate the interaction. If a transcript is wrong, show the actual correction or repeat the command. End with the real kitchen card and status.

## Sprint rehearsal

Use the default English push-to-talk route for the recorded demo. The optional Hindi/Kannada path is a separate evaluation configuration. Its CTC decoder supports cart turns but routes final consent to the screen or keyboard. Kannada voice remains experimental.

Open [table 12 with microphone diagnostics](http://localhost:3000/?table=12&voice-test=1) before recording. Log a human-speaker run and inspect price, quantities, the customization and the final affirmative turn. Return to the ordinary URL for the demo so the diagnostic and experimental controls are hidden. Use a dedicated test table or disposable database when rehearsing.

For the current rehearsal, keep the header on Automatic. The tested voice-only sequence is the English workflow above. A Hindi or Kannada switch belongs in the demo only after the operator has rehearsed that live device and exact workflow. See the [manual rehearsal checklist](MANUAL_VOICE_TESTING.md).
