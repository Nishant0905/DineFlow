# Physical voice rehearsal

Start with `docker compose up --build` and open [table 12](http://localhost:3000/?table=12), [microphone diagnostics](http://localhost:3000/?table=12&voice-test=1), and [kitchen](http://localhost:3000/kitchen). Use a disposable session and leave Automatic selected. Grant microphone access, unmute, then tap to speak and tap again when done. Compare the text with the words you spoke. Listen for the chosen language, preparation terms, amount and item names. Log transcript and outcome through diagnostics. Keep consented human recordings outside the repository.

| Step | Speak | Expected |
|---|---|---|
| English recommendation | What’s your bestseller? | A menu suggestion. With insufficient sales evidence the reply says so. |
| English order | Give me two masala dosas and one filter coffee. | ₹290, with exactly two dosas and one coffee. |
| Preparation | Make one dosa less spicy. | Separate regular and mild dosa lines. |
| Review | Confirm my order. | Readback of ₹290 and a fresh confirmation prompt. Empty kitchen delta. |
| Cancel | Yes, wait, don’t confirm yet. | No new order. A new review is needed. |
| Consent | Review again, then say “Yes, confirm” in a separate recording. | One kitchen ticket, correct table and preparation. |
| Status | Is my order ready? | Staff advances to Accepted, Preparing and Ready. Customer tracks the actual state. |

In a fresh session, try “एक मसाल दोसा ऐड करो”, “Actually make that three”, “एक कॉफी भी जोड़ दो”, and “ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?”. Expected cart is three Masala Dosas and one Filter Coffee, ₹410; reply locales are Hindi, English, Hindi and Kannada. Try “Ek masala dosa add karo aur two filter coffee” in a fresh session. Expected is Hindi readback and ₹220. In a separate session, speak the long reported English request and check the three-coffee readback and dosa choice before the staged additions commit. Regional voice may require a repeat, manual override, visible correction or explicit screen confirmation. Record the actual result.

Repeat with a different speaker and moderate room noise. Check both open- and closed-lid peripheral microphone arrangements if relevant to the demonstration. Keep synthetic, physical microphone and listening results clearly labeled. Physical capture, human accents and intelligibility are open validation gates.
