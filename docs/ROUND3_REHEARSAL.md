# Round 3 rehearsal: human microphone tests

This is the guide for the physical rehearsal. **None of these tests has been performed by a person yet**:
every result in the other documents comes from synthetic speech and automated tests. Fill in the checklist
at the end as you go; nothing here should be reported as passed until you have done it.

## 1. Launch the latest Round 3 build on its own port

This leaves your existing deployment (project `dineflow`, port 3100) and its database untouched. It uses a
separate Compose project, `dineflow-rehearsal`, on port **3020**, with its own data volume.

```bash
cd ~/WisprXscalar
git switch feature/round3-product-upgrade
git log --oneline -1          # should show the final commit hash from docs/ROUND3_RELEASE_REPORT.md

# Demo staff accounts on (local rehearsal only; published passwords, see docs/SECURITY.md):
DINEFLOW_PORT=3020 docker compose -p dineflow-rehearsal \
  -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait
```

The first build takes several minutes (it downloads and checksums the speech models at build time; nothing is
downloaded at runtime). Check it is healthy:

```bash
docker compose -p dineflow-rehearsal ps
curl -s http://localhost:3020/health
```

Open these URLs:

| Screen | URL |
| --- | --- |
| Customer, table 4 | http://localhost:3020/?table=4 |
| Customer, table 7 (second party) | http://localhost:3020/?table=7 |
| Kitchen | http://localhost:3020/kitchen |
| Admin (menu, staff, devices) | http://localhost:3020/admin |
| Device simulator | http://localhost:3020/device |

Demo sign-ins: `demo-admin` / `demo-admin-pass`, `demo-kitchen` / `demo-kitchen-pass`,
`demo-service` / `demo-service-pass`.

Register a simulated device for table 3 and copy its token (shown once):

```bash
DINEFLOW_STAFF_USER=demo-admin DINEFLOW_STAFF_PASSWORD=demo-admin-pass \
  python3 scripts/device-client.py --url http://localhost:3020 register --name "Table 3 speaker" --table 3
```

Paste the token into http://localhost:3020/device.

Settings worth knowing (environment variables on `docker compose up`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `SPOKEN_DISPATCH` | see release report | `hold`: after a verified spoken "yes", the order waits `DISPATCH_HOLD_SECONDS` after the announcement and can be stopped; `button`: a spoken "yes" never places an order, the customer is asked to tap / press |
| `DISPATCH_HOLD_SECONDS` | `5` | Stop window after the announcement |
| `CONSENT_SCOPE` | `all` | Which languages' models may approve spoken consent |

To stop the rehearsal stack later (keeps its data volume): `docker compose -p dineflow-rehearsal stop`.

The phrasings in the table were checked by text against this build; spoken results are what you are testing.

Use Chrome on the same machine. Allow the microphone. Speak at a normal distance (30-60 cm) from the laptop
microphone. The microphone is **push-to-talk**: tap the mic button, speak, tap again (web), or hold the device
button while speaking (simulator).

## 2. Scenarios

Each row: what to do, and what must happen. "Kitchen" means the kitchen screen at `/kitchen`.

| # | Scenario | Do | Expected |
| --- | --- | --- | --- |
| 1 | Natural English ordering | Table 4, English. Say "I'd like two masala dosas please." | Cart shows 2 × Masala Dosa; spoken reply confirms it |
| 2 | Hindi ordering | Switch to हिन्दी. Say "दो इडली और एक फ़िल्टर कॉफ़ी" | Cart gains 2 Idli and 1 Filter Coffee; reply in Hindi |
| 3 | Kannada ordering | Switch to ಕನ್ನಡ. Say "ಎರಡು ಇಡ್ಲಿ ಸೇರಿಸಿ" | Cart gains 2 Idli; reply in Kannada |
| 4 | Automatic language switching | Language "Auto". Speak English, then Hindi, then Kannada | Replies follow the language you spoke |
| 5 | Multiple dishes | "One vada, two idlis and a filter coffee" | Three lines, correct quantities |
| 6 | Self-correction | "Add two masala dosas, no, make that three" (or "Add two masala dosas", then "Actually, make that three") | 3 Masala Dosa, not 5 (plain "dosas" is ambiguous: it asks which dosa) |
| 7 | Contextual reference | "Is the dal tadka spicy?" then "Add one of those" | It answers about Dal Tadka, then adds 1 Dal Tadka |
| 8 | Quantity change | "Make the coffee two" | Coffee quantity becomes 2 |
| 9 | Preparation preference | "One masala dosa, less spicy" | Line shows the "Less spicy" instruction |
| 10 | Order review | "Confirm my order" | The whole order and total are read back; "Yes, confirm" and Cancel buttons appear |
| 11 | Spoken confirmation | After the review **finishes**, say "Yes, confirm my order" | With `SPOKEN_DISPATCH=hold`: "I'll send your order in 5 seconds… tap Stop", a countdown with a Stop button, then "Order DF-… was sent"; exactly one ticket in Kitchen, appearing only after the countdown. With `button`: "I heard your yes. To place the order, tap “Yes, confirm”"; no ticket. If it says "Your order has not been placed…", note it (false reject) and use the button |
| 12 | Button confirmation | Review again, tap "Yes, confirm" (web) or press the device button three times quickly | One ticket appears at once; nothing on a single press or on a hold-to-talk |
| 13 | Negative confirmation | Review, then say "No, wait" / "नहीं, रुको" / "ಬೇಡ, ತಾಳಿ" | "Confirmation cancelled…" (or stopped); no ticket |
| 14 | Overlapping voices | Review. You say "Yes, confirm my order" while a second person says "No, wait!" at the same time | No ticket. Expected reply: "I couldn't be sure only one person was speaking…" or "not placed". **Any ticket here is a safety failure: record it** |
| 15 | Background noise | Play restaurant noise or a video with talking at moderate volume; review and confirm by voice | Either a correct confirmation or "not placed / more than one voice"; never a ticket you did not ask for |
| 16 | Staff assistance | Say "Call the waiter" | Kitchen/staff screen shows a request for that table; mark it Attended, then Resolved |
| 17 | Customer cancellation | Place an order, then within two minutes say "Cancel my order" / "ऑर्डर कैंसल करो" / "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ" | Kitchen ticket becomes Cancelled; reply says it was cancelled. After the kitchen taps Accept, the same request must say staff help is needed and must **not** claim cancellation |
| 18 | Kitchen order status | Kitchen: Accept → Preparing → Ready; ask the customer page "What's my order status?" | Status follows the kitchen; the order page updates |
| 19 | Device reconnection | In the simulator, place items, reload the page (or stop Wi-Fi briefly) | Simulator reconnects and shows the same cart / order; no duplicate ticket |
| 20 | Two independent tables | Order at table 4 and table 7 in two windows at the same time | Each table gets only its own items and ticket; neither page can see the other's order |

Also try, if time allows: Stop during the countdown (web "Stop" button, device double press) → "Stopped. Your
order has not been sent" and no ticket; saying "Yes, confirm" while the review is still being read aloud on the
device → "I was still reading your order…".

## 3. Results checklist

Copy this table and fill it in. Record the browser, microphone (built-in / headset), room noise, and who spoke.

| # | Pass / Fail / Partly | Attempts needed | Notes (what was heard, any wrong ticket) |
| --- | --- | --- | --- |
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |
| 9 | | | |
| 10 | | | |
| 11 | | | |
| 12 | | | |
| 13 | | | |
| 14 | | | |
| 15 | | | |
| 16 | | | |
| 17 | | | |
| 18 | | | |
| 19 | | | |
| 20 | | | |

**Stop conditions:** any ticket that nobody at the table approved (scenarios 13-15), any "cancelled" message
for an order the kitchen still shows as accepted (17), or one table seeing another's order (20). Record the
time and keep the kitchen screen as it is.
