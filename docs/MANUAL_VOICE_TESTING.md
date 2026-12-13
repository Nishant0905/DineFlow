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

## Round 3 checklist: spoken consent, staff sign-in and the device simulator

> **Final rehearsal:** use [ROUND3_REHEARSAL.md](ROUND3_REHEARSAL.md) (20 scenarios, launch commands on port 3020,
> results checklist). The rows below are the earlier, more detailed checklist and remain valid, except that the
> default is now `SPOKEN_DISPATCH=button`: a spoken "yes" is acknowledged but the order is placed by the button.

None of the rows below have been performed by a person with a physical microphone yet. Record, for each row,
the tester, microphone, room, distance and result; report failures as they happened. Use the demo override
(`docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build`) or create a real administrator
with the setup code from `docker compose logs dineflow`.

### A. Spoken consent (web app, mic button, local speech)

For each language, build a one-item cart, say "Confirm my order" (or the language's review request), wait until
the review has **finished playing**, then say the consent phrase. "Placed" means exactly one new ticket on the
kitchen screen.

| # | Language | Say after the review | Expected |
| --- | --- | --- | --- |
| A1 | English | Yes, place my order. | Placed |
| A2 | English | Yes, confirm my order. | Placed |
| A3 | English | Go ahead and place it. | Placed |
| A4 | English | That's correct, please place the order. | Placed (longer phrase; failure = "not placed, say again") |
| A5 | English | No, don't place it. | Not placed; review cancelled or kept |
| A6 | English | Yes, but change the coffee. | Not placed |
| A7 | English | Can you confirm the price? | Not placed; total read back |
| A8 | English | Wait a minute. | Not placed |
| A9 | Hindi | हाँ, ऑर्डर कन्फर्म करो | Placed, or "not placed, please repeat / press / call staff" (never a silent order) |
| A10 | Hindi | नहीं, ऑर्डर मत करो | Not placed |
| A11 | Kannada | ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ | Placed, or the "not placed" reply |
| A12 | Kannada | ಇಲ್ಲ, ಆರ್ಡರ್ ಮಾಡಬೇಡಿ | Not placed |
| A13 | Any | Second person says "No, wait!" while the first says the consent phrase | Not placed |
| A14 | Any | Say the consent phrase **while** the review is still playing (hands-free) | Not placed; no capture during playback |
| A15 | Any | Silence, then tap stop | Not placed; "didn't catch that" |
| A16 | Any | Right after a placed order, say "cancel my order" (or the Hindi/Kannada phrase) | Ticket shows Cancelled on the kitchen screen; after the kitchen accepts, the reply says to call staff |

Note per row whether the reply was audible and in the right language, and how many tries a placed order took.
A4/A9/A11 failing safely is acceptable; any row marked "Not placed" producing a ticket is a release blocker.

### B. Device simulator (`/device`, a registered device token)

| # | Action | Expected |
| --- | --- | --- |
| B1 | Pair, hold the button, say "Add two idlis", release | Listening → Processing → Speaking → Ready; cart shows 2 × idli |
| B2 | Hold, "Confirm my order" | Confirm tone, review spoken, ring shows Awaiting confirmation |
| B3 | Press three times quickly **during** the review playback | Error tone, "Please wait until I finish reading your order", no ticket |
| B4 | After the review ends, press three times quickly | Ordered tone, exactly one ticket |
| B5 | Repeat B2, then press twice | Review cancelled, cart kept |
| B6 | Repeat B2, wait more than 90 s, press three times | "That confirmation window has passed", no ticket |
| B7 | Stop the server mid-turn, then restart it | Reconnecting, then recovered state; no duplicate ticket |
| B8 | Revoke the device from an admin session | Simulator returns to pairing |

### C. Staff screens

| # | Action | Expected |
| --- | --- | --- |
| C1 | Open `/kitchen` signed out | Sign-in form; no tickets visible |
| C2 | Sign in as service | Tickets visible, no status buttons; `/admin` says "Not available for your role" |
| C3 | Customer says "call a waiter" | Request appears with table, words and age; "On my way" then "Resolved" |
| C4 | Sign out; reload | Back to the sign-in form |
