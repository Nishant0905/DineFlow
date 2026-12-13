# Real-world voice usability fixes

**Basis:** failures from the owner's microphone sessions on 3050 (release a2121b4). The evidence is the Inspector timeline, the docker logs and a database snapshot taken with the sqlite backup API; all are kept outside the repository.

**Branch:** `fix/real-world-voice`, started from 8297e5b. Local commits only; nothing has been pushed. 3050 has not been changed.

Menu management, added in the same pass, is described in docs/MENU_MANAGEMENT.md.

## What was wrong, and what changed

### 1. Conversation language

**Trace.** After "Which dish did you mean?":
- "મસાલા દોસા." was transcribed as Gujarati and answered "didn't understand" in Gujarati.
- "ಮಸಾಲ ದೋಸೆ" failed.
- "Plain ದೋಸೆ." switched the reply language.

**Change.** The session keeps an *active language*. A turn made only of the following keeps that language, whatever script the recogniser wrote it in (`multilingual.neutral_reading`):
- dish names, including a cross-script consonant-skeleton match for names;
- numbers;
- yes/no;
- Latin fillers.

The turn is interpreted as the canonical dish text, so cloud languages need no model call for it. The Inspector shows `locale reason: active_language` and "understood as".

A turn switches the active language when it is:
- a clear sentence in another language;
- an English sentence with English function words;
- an explicit request such as "Speak in Tamil", "हिंदी में बात करो" or "ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡಿ", in all 11 languages.

A native-script number or yes/no in a *different* script is not neutral (it is that language). The answer to a pending question keeps the question's language. STT, interpretation, reply and TTS all follow the same `language`.

### 2. Generic dish requests

**Trace.** "Give me one dosa." with a Rava Dosa in the cart added a Rava Dosa.

**Change.** A *new* generic request is settled only by these, and otherwise asks which variety:
- this request itself;
- what the previous turn added ("add one dosa" right after adding a dosa);
- a suggestion made in the previous turn.

*Continuations* still use the cart and the dish in focus, so they do not ask. Examples:
- "another dosa", "one more dosa", "two more dosas";
- "dosa one up";
- "एक और डोसा", "ಇನ್ನೊಂದು ದೋಸೆ";
- "same thing again".

The model-first path uses the same rule.

### 3. Clarification answers

A short answer to "which dosa?" completes the original action:
- It keeps the quantity, the preparation ("Two dosas, less spicy" → "Masala dosa" → 2 × Masala Dosa, less spicy), the language and the table.
- An unrelated change keeps the question open and re-asks it.
- Clearing the cart ends it.

### 5. Spoken confirmation

**Trace.**
- First "yes, confirm": verifier approved, one-voice score 0.713 (threshold 0.25, recheck ceiling 0.87), refused with a request to repeat.
- Second: 0.582, accepted.
- During the 5-second hold, "Stop me order." was transcribed with low confidence. It was shown as a draft and the hold ran out, so the order went through. It was then cancelled by voice.

**Change.**

Thresholds, the verifier, the second-confirmation window, cart-version checks, the stop window, session isolation and idempotency are all unchanged. Spoken-only confirmation stays a demonstration mode.

- **Recheck prompt.** It now leads with the button: "Almost done: … your order has not been placed yet. Tap “Yes, confirm” to place it, or say “Yes, confirm” once more now." The button is focused and outlined.
- **Speech during the hold.** Any recording during the hold now stops it *before* an unclear transcript is shown, as the server already does for every other turn. Stopping is the safe direction.

**Not done.** I did not find evidence that the score comes from playback echo; the client already waits 400 ms after interrupted playback and uses echo cancellation. That, and any threshold calibration, needs real room recordings.

### 6. Preparation notes

**Trace.** "1 नींबू सोडा with salt करना।" added a plain lime soda.

**Change.**
- **Options.** Eight restaurant options, kept in one catalogue (`language.PREPARATION_CODES`): less spicy, extra spicy, no onion, less sugar, no sugar, salted, sweet, extra chutney. Each has en/hi/kn wording, spoken forms and frontend labels.
- **Per dish.** Which options a dish takes is menu configuration, editable on the Manage screen.
- **Lines and quantities.** A note is stored on the cart line; different notes are separate lines, and notes survive quantity changes.
- **Changing or removing a note** ("make the coffee regular", "remove the no sugar from the coffee", "कॉफ़ी नॉर्मल कर दो") changes only that line.
- **Where notes appear:**
  - the cart, review and spoken review;
  - the order and the kitchen ticket;
  - admin and the Inspector.
- **Unlisted options.** A known option the dish does not list is kept as "kitchen to confirm" only when the dish's own ingredients mention it (docs/MENU_MANAGEMENT.md). Nothing about ingredients or allergies is invented.
- **Model readings.** A model reading that drops a preparation the customer said is never committed.

### 7. No unintended replacements

**Trace.** "Actually I'd keep one masala dosa." (after "Remove two Rava dosa") replaced the Rava Dosa.

**Change.**
- "Keep N X" is its own operation and is never a swap:
  - the same count means no change;
  - a different count is read back as a question;
  - "add … keep …" asks "Should I add one, or keep it as it is?", changing nothing.
- A weak correction ("actually, masala dosa") swaps only what the previous turn added. An older same-kind dish is read back as a question.
- Clear replacements still run at once: "replace X with Y", "Y instead of X", "X की जगह Y".

### 8. Removals

"गुलाब जामुन निकाल देना, वो नहीं चाहिए अभी।" asked "shall I remove it?".

An un-negated removal verb with an agreeing "I don't want it", every named dish in the cart and no number, is now done at once. "मत निकालो" / "don't remove" still keeps the dish. A bare "नहीं चाहिए" still asks. Dispatch safeguards are unchanged.

### 4. Waiter

Not modified. Regression tests only (en/hi/kn phrases, after a language hold, with notes in the cart); all pass, and the live check passed too.

## Results (arm64, Docker on macOS)

| Check | Result |
| --- | --- |
| Backend pytest (whole suite, network-less container) | **1243 passed, 50 skipped** (a2121b4 baseline: 1128 passed, 50 skipped). New: tests/test_real_world_voice.py, tests/test_menu_management.py. |
| Frontend build (`tsc` + `vite build`) | passed |
| Playwright, isolated keyless stack `-p dineflow-rwv` :3171 | **38 passed, 3 skipped**, including the new menu.spec.ts (create dish in the UI → order with less sugar → kitchen shows the note → availability off → archive). The 3 skipped need recorded audio or the spoken mode, as before. |
| Compose smoke with restart (`scripts/smoke-test.sh --restart --project dineflow-rwv`) | passed (DF-0006: pricing, customization, idempotency, kitchen, persistence) |
| Rollback: a2121b4 image on a copy of a new-code database | crashes (`KeyError: 'less_sugar'`) for a session whose open cart holds a new note, and its kitchen screen would fail on new notes. After `scripts/preparation-notes-rollback.py down`: **all 13 checks pass**. `up` restores the order notes. |
| Forward migration on a copy of the 3050 snapshot | orders, order lines, status history, prices, names and availability unchanged; idempotent |

**Live Sarvam check.** Isolated `-p dineflow-rwv-enh` on :3172 with 3050's settings (enhanced, 11 languages, spoken demo, Inspector), cap ₹2. Text turns, carts read from SQLite.

| Case | Result |
| --- | --- |
| L01–L02 generic dosa asks, answer completes (en) | pass |
| L03 "1 नींबू सोडा with salt करना।" → salted | pass |
| L04 Hindi removal, no question | pass |
| L05 "Actually I'd keep one masala dosa." → unchanged | pass |
| L06–L07 Malayalam sentence, then "Rava Dosa" stays Malayalam | pass |
| L08 Tamil "two coffees less sugar" | pass |
| L09 Telugu, new dish without a Telugu name | read back as a question (nothing added); "yes" adds it; after the owner adds the Telugu name, added at once |
| L10 price of the new dish | pass |
| L11 Kannada extra chutney | pass |
| L12 "I need a waiter" | pass |
| L13 review | correct: in Kannada with the note. My check wrongly expected English. |
| L14 confirm → kitchen ticket with the note | pass |
| Bulbul | kn review and hi reply: `sarvam / bulbul:v3 / shubh`, no fallback. The synthesized text is the turn's `speech_text`, with the note ("ಹೆಚ್ಚು ಚಟ್ನಿ ಜೊತೆ", "नमक वाला") and the total in rupees. |

**Spend.**
- ₹0.98 in total: 24 chat calls and 2 TTS calls (168 characters), from the stack's own counter.
- ₹1.71 of the ₹2.69 allocation is left.
- Since 3050's cap of 201 was set, spend outside its counter is ₹2.74 + ₹0.98 = ₹3.72.
- If 3050 is rebuilt this month, use `SARVAM_MONTHLY_BUDGET_RUPEES=200`, which keeps the total ₹400 authorization.

Both stacks were stopped afterwards and their volumes (all temporary test data, including the test dishes) removed. The user's stacks (3050, 3020, 3100) were not touched.

## Deployment (needs the owner's approval; not done)

Candidate image: `dineflow-rwv-dineflow:latest` (`7d8da8781677`, built from 4638492; docs and the browser test came after and are not in the image).

1. **Back up the database while 3050 runs** (sqlite backup API, consistent):

   ```sh
   mkdir -p ~/dineflow-backups/3050-enhanced-20261213-prerwv
   docker exec dineflow-enhanced-dineflow-1 python -c "import sqlite3; s=sqlite3.connect('/data/dineflow.db'); d=sqlite3.connect('/tmp/b.db'); s.backup(d); d.close(); print(sqlite3.connect('/tmp/b.db').execute('PRAGMA integrity_check').fetchone())"
   docker cp dineflow-enhanced-dineflow-1:/tmp/b.db ~/dineflow-backups/3050-enhanced-20261213-prerwv/dineflow.db
   docker exec dineflow-enhanced-dineflow-1 rm /tmp/b.db
   ```

2. **Recreate 3050 from the tested image**, keeping its data volume:

   ```sh
   docker tag dineflow-rwv-dineflow:latest dineflow-enhanced-dineflow:candidate-rwv
   docker tag dineflow-rwv-dineflow:latest dineflow-enhanced-dineflow:latest
   DINEFLOW_PORT=3050 DINEFLOW_PROFILE=enhanced SPOKEN_CONFIRMATION=spoken SARVAM_MONTHLY_BUDGET_RUPEES=200 \
   DINEFLOW_LANGUAGES=en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN,gu-IN,mr-IN,bn-IN,pa-IN,od-IN \
   docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
     up -d --no-build --force-recreate
   ```

**Rollback to a2121b4.**
1. Stop the service.
2. Run `python3 scripts/preparation-notes-rollback.py down <copy of the database>`.
3. Put the database back.
4. Tag `dineflow-enhanced-dineflow:candidate-a2121b4` as `:latest` and run the same compose command.

The added columns, options, staff-added and archived dishes are compatible with a2121b4: archived dishes are stored unavailable. Restoring the backup from step 1 also works, but it loses anything placed after the upgrade.

## Known limitations

- **One preparation note per line.** "Less spicy" on a line marked "no onion" replaces the note.
- **New dishes in regional languages.** Without a name in that script they are read back as a question (see L09). The owner can add the name on the Manage screen.
- **Unreviewed wording.** Hindi and Kannada wording for the new options and prompts was written by the developer and needs native review. The 8 regional recheck prompts keep their earlier wording, which also offers the button.
- **Pre-existing, not changed:**
  - "Is the masala dosa vegetarian?" is answered with a recommendation.
  - "Suggest a light drink" ignores "drink" (a plain "suggest a drink" now works).
- **Not tested here:** echo and room acoustics behind the one-voice score.
- **Text only.** The live check used typed text; the physical microphone and played speech need the checklist below.

## Physical microphone checklist (owner, after an approved deployment)

1. Rava Dosa in the cart, say "Give me one dosa." → asked which; say "Masala Dosa" → one Masala Dosa added, reply in English.
2. Say a Hindi sentence ("मुझे एक मसाला डोसा चाहिए"), then just "Rava Dosa" → the reply stays Hindi.
3. Malayalam: "എനിക്ക് ഒരു മസാല ദോശ വേണം", then "two" → the reply stays Malayalam. Then "Speak in English" → English.
4. "1 नींबू सोडा with salt करना।" → the cart shows "Lime Soda · Salted"; the spoken reply says "नमक वाला".
5. Two coffees; "make one without sugar" → two lines; "make the coffee regular" → both plain again; nothing removed.
6. "Veg biryani without onion" → "no onion (kitchen to confirm)" on screen, in speech and on the kitchen ticket.
7. Masala and Rava Dosa in the cart: "Actually I'd keep one masala dosa." → nothing changes.
8. "गुलाब जामुन निकाल देना, वो नहीं चाहिए अभी।" → removed at once.
9. Spoken "Yes, confirm". If asked again, the button is outlined: tapping it places the order, or say it once more. During the 5-second hold say "stop" → "Stopped. Your order has not been sent."
10. Admin: **+ Add New Dish** (name, category, price; less sugar option), then on a table say "one <dish> with less sugar" → kitchen ticket shows "Less sugar". Archive it → gone from the menu; past order intact.
11. "I need a waiter" → staff request (regression only).
