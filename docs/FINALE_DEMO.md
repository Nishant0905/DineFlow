# Finale demonstration, launch and rollback

For the India Runs on Voice finale, 13 December 2026. Branch `feature/finale-optimization`. Nothing here has
been deployed. The running 3050 stack is still the 11 December image (source `7b4b980`) until the owner approves
a rebuild.

## Screens

| Screen | URL (3050) | Who |
| --- | --- | --- |
| Customer, demo table 12 | `http://127.0.0.1:3050/?table=12&voice-test=1` | Presenter / mentor |
| Kitchen (orders, staff requests) | `http://127.0.0.1:3050/kitchen`, sign in `demo-kitchen` / `demo-kitchen-pass` | Second window |
| Intelligence Inspector | `http://127.0.0.1:3050/inspect`, sign in `demo-admin` / `demo-admin-pass` | Third window, for judges |

`?voice-test=1` shows the microphone diagnostics panel with **Start a fresh demo session**. That opens a new
session for the table, so the cart is empty and memory is cleared. It deletes nothing: earlier sessions,
kitchen orders, accounts and settings stay. A new private window gives a fresh session too.

Use table 12 for the demo so the demo's orders are easy to tell apart on the kitchen board. Demo accounts exist
only with `docker-compose.demo.yml`, and their passwords are public: use this on a local machine only.

## Demo sequence (about 4 minutes, voice first)

Keep the inspector visible beside the customer screen. After each step, point at the line named in the "Show"
column.

| # | Say | Expected | Show in the inspector |
| --- | --- | --- | --- |
| 1 | "What would you recommend for breakfast under 150 rupees?" | Breakfast dishes with prices, each ≤ ₹150 | Interpretation `FILTER_BUDGET`; no cart change |
| 2 | "Two masala dosas and two filter coffees." | Both added, total ₹340 | Proposed operations; committed diff |
| 3 | "Remove one coffee and add one plain dosa." | 2 masala, 1 coffee, 1 plain; ₹380 | REMOVE **relative** −1, ADD **relative** +1, one atomic commit |
| 4 | "Make the plain dosa mild." | Preparation changed | MODIFY preparation; supported option |
| 5 | "Make it one masala dosa." | Masala → 1; ₹260 | CHANGE_QUANTITY **absolute** |
| 6 | "Is the dal tadka Jain friendly?" | Recorded ingredients + "please check with the staff"; nothing added | ASK_INGREDIENTS, no offer |
| 7 | "Can you call a waiter?" | Staff request for table 12 | Staff request row `OPEN`; the kitchen shows it |
| 8 | "ಒಂದು ಮಸಾಲೆ ದೋಸೆ ಸೇರಿಸಿ" (Kannada) | Kannada reply, cart kept, masala → 2 | Language `kn-IN`, reason `native_script` |
| 9 | "Confirm my order." | Review read out **in Kannada** with the total (the conversation stays in Kannada for short English commands) | Review pending; order **not** committed |
| 10 | Tap **ಹೌದು, ದೃಢೀಕರಿಸಿ / Yes, confirm** (or, in spoken demo mode, say "Yes, confirm") | Order sent, number shown, kitchen updates | Consent `on_screen_button` or `spoken_with_server_receipt`; stop window; order committed |
| 11 | "Where is my order?" | Status in English | `CHECK_ORDER_STATUS`; committed state panel |

Verified on the isolated keyless stack (12 December, typed): every step behaved as listed and produced order
DF-0010. Spoken, with a physical microphone, it still needs the manual checks below.

Optional cloud language (enhanced only; leave a few seconds between turns because Sarvam rate-limits bursts):
"இரண்டு இட்லி ஒரு வடை கொடுங்க" (Tamil) → verified English rendering, route `sarvam_assisted`.

If the room is noisy or the microphone mishears, type the same sentence. The engine is identical, and the
inspector shows source `text`.

## Offline backup sequence (no network, no key)

Start the keyless profile (below, "Backup instance"), or keep the 3100 stack ready if it runs a recent build.
Then:

1. "Two idli and one vada." → added (local Whisper, local parser).
2. "One more idli." → relative +1.
3. "मुझे एक मसाला डोसा चाहिए" (Hindi) → Hindi reply.
4. "ಕಾಫಿ ಬೇಕು" (Kannada) → added.
5. "Confirm my order." → tap **Yes, confirm** → order on the kitchen board.

Tell the judges the processing path in the inspector reads `local` for every turn, and that Tamil, Telugu and
Malayalam say plainly that they need the cloud.

## Launch instructions (only after the owner approves)

0. Free memory first. The Docker VM has about 7.7 GiB, and each stack holds about 1 GiB. Stop any verification
   stacks you do not need (`docker compose -p <name> stop`; never `down -v` on a stack you want to keep).
1. Backups already exist: `~/dineflow-backups/3050-enhanced-20261212-finale/` (database snapshot, container
   config) and the image tag `dineflow-enhanced-dineflow:stable-3050-20261212`.
2. Rebuild 3050 from this branch. The budget cap is ₹204, which is the 207 planned for the finale minus ₹2.43
   spent on the isolated verification stack:

```sh
cd ~/WisprXscalar && git switch feature/finale-optimization
DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=204 \
DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN \
docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --build
curl -s http://127.0.0.1:3050/api/v1/capabilities | python3 -m json.tool | grep -E '"inspector"|"mode"|limit_rupees'
```

Expected: `"inspector": true`, confirmation mode `spoken_demo`, `limit_rupees: 204.0`. The volume
`dineflow-enhanced_dineflow_data` is reused, so menu edits, orders and accounts stay. Startup only adds one alias
row ("लाइम सोडा"). For the deliberate-tap default instead of spoken demo mode, leave out `SPOKEN_CONFIRMATION`.

**Backup instance (keyless, offline):**

```sh
DINEFLOW_PORT=3131 DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN \
docker compose -p dineflow-finale -f docker-compose.yml -f docker-compose.demo.yml up -d --build
```

## Rollback

To return 3050 to exactly what ran before:

```sh
cd ~/WisprXscalar && git switch --detach stable/3050-running-7b4b980
docker tag dineflow-enhanced-dineflow:stable-3050-20261212 dineflow-enhanced-dineflow:latest
DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=204 \
DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN \
docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --no-build --force-recreate
```

The database needs no rollback: this branch has no schema change. Only if the data itself must be restored
(stop the container first):

```sh
docker compose -p dineflow-enhanced stop
docker run --rm -v dineflow-enhanced_dineflow_data:/data -v ~/dineflow-backups/3050-enhanced-20261212-finale:/b alpine \
  sh -c 'cp /b/dineflow.db /data/dineflow.db && rm -f /data/dineflow.db-wal /data/dineflow.db-shm'
```

Source checkpoints: `stable/pre-finale-30598c7` (last stable source) and `stable/3050-running-7b4b980` (the source
of the running 3050 image).

## Manual checks before going on stage

- [ ] Physical microphone: steps 2, 3 and 7 spoken, not typed. Bulbul plays in English and Kannada.
- [ ] Spoken "Yes, confirm" in the actual room (demo mode). If it asks for a second "Yes, confirm", say it once
      more. The tap always works.
- [ ] Kitchen screen shows the staff request and the order. Mark the order Accepted and ask "where is my order?".
- [ ] Inspector shows turns for table 12 (sign in as `demo-admin`).
- [ ] Wi-Fi off: the offline backup sequence on the keyless instance.
- [ ] `/api/v1/capabilities` budget: spend well under the cap.
