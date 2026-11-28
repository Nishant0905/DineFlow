# Physical microphone and listening rehearsal

Start Docker Desktop and run `docker compose up --build`. Use current desktop Chrome or Chromium. Open [DineFlow](http://localhost:3000/), [diagnostics](http://localhost:3000/?voice-test=1) or [Kitchen](http://localhost:3000/kitchen). Use the navigation links to check the kitchen and return in the same tab. Grant localhost microphone access in the browser and at the macOS level if prompted. Leave external browser recognition off. Unmute and wait for local speech to become ready.

Start at the diagnostics URL and select **Start a fresh demo session**. The initial state is Automatic, an empty cart, and no pending review. For each row, tap the microphone, say the utterance into the physical microphone, then tap again. Compare the transcript, reply, audible language and cart to the expected behavior. All spoken rows below require a physical check.

| Step | Say | Expected detection and reply | Expected cart or kitchen |
| --- | --- | --- | --- |
| 1 | What do you recommend? | English recommendation | Empty cart |
| 2 | दो मसाला डोसा और एक फिल्टर कॉफी देना। | Hindi order readback | Two Masala Dosas, one Filter Coffee, ₹290 |
| 3 | Actually, make that three coffees. | English update | Coffee quantity three, ₹390 |
| 4 | एक डोसा कम तीखा बनाना। | Hindi update | One mild and one regular Masala Dosa, three coffees, ₹390 |
| 5 | ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು? | Kannada total | ₹390, unchanged |
| 6 | Please review my order. | English readback and confirmation request | ₹390, no new ticket |
| 7 | Yes, wait, don’t place the order. | English hold/cancellation | No new ticket |
| 8 | Please review my order. | English readback | Fresh review, no new ticket |
| 9 | Yes, confirm. | English with a real order number | Exactly one ₹390 ticket with the split instruction |
| 10 | Is my order ready? | English status | First use Kitchen to accept, prepare and mark the ticket ready. Return via Order in the same tab. |
| 11 | Suggest me your bestseller. | English recommendation | Fresh session. Uses sales if available, otherwise offers menu specialties and explains the lack of history. |
| 12 | एक मसाल दोसा ऐड करो | Hindi add or clarification | One Masala Dosa, ₹120 if resolved |
| 13 | Ek filter coffee bhi add karo. | Hindi or Hinglish reply | One Filter Coffee added, ₹170 total if resolved |
| 14 | ನನ್ನ ಆರ್ಡರ್ ಸಿದ್ಧವಾಗಿದೆಯೇ? | Kannada status | This fresh session has no confirmed order. |
| 15 | Add one dosa, one masandosa, one panitika and two filter coffees. Actually, make it three filter coffees. | English clarification | Fresh session. One extra dosa is ambiguous. Stage one Masala Dosa, one Paneer Tikka and three Filter Coffees. |
| 16 | The plain one, please. | English readback | Resolve the pending choice, ₹540. No kitchen ticket. |
| 17 | ऑर्डर कन्फर्म करो। | Hindi review | Review the current cart. No new ticket. |
| 18 | हाँ, लेकिन अभी नहीं। | Hindi cancellation or safe retry | No ticket. Check the queue before attempting a new review. |

The supplied synthetic switch sequence uses English final consent. Hindi and Kannada voice confirmation remain experimental. If recognition asks for a review, check the transcript and re-speak or edit it. Use the explicit screen confirmation only after the item, quantity, preparation and total readback agrees with the cart.

Listen for the actual words, amounts and language on the recording device. Replay, stop and mute a response. Tap to record again and verify the assistant audio never appears as customer speech. Repeat with another speaker and modest room noise. Track physical capture, intelligibility and any text or screen recovery separately from automated evidence.
