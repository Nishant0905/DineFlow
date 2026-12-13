# Hackathon demo checklist (Round 5)

Automated tests used typed text and **synthetic** speech (Sarvam Bulbul, speaker "priya", with added background
chatter, noise, pace changes and pauses). A real microphone, a real room and a human listener are still needed for
the checks below. Allow about 25 minutes. Use the enhanced stack you will demo on, after it has been rebuilt with
this commit (docs/ROUND5_REPORT.md, "Deploying safely").

## Before the demo (10 min)

- [ ] `GET /api/v1/capabilities` → `profile: enhanced`, Sarvam `usable: true`, budget `limit_rupees: 200`, and
      `estimated_rupees` well under it.
- [ ] Laptop microphone selected in the browser; speakers at normal room volume; page served from `localhost`.
- [ ] Menu shows; kitchen page (`/kitchen`) open in a second tab, signed in.
- [ ] Mute is off; spoken-confirmation demo badge visible if you demo voice-only confirmation.

## Core flow, in English (5 min)

- [ ] "What would you suggest for breakfast?" → a recommendation, spoken in the male Bulbul voice (shubh).
- [ ] "Two idlis and a filter coffee" → cart shows **2 Idli, 1 Filter Coffee**.
- [ ] "Actually, no coffee — add a masala dosa instead" → coffee gone, masala dosa added (or a one-line question,
      answered "yes").
- [ ] "Make that three idlis" → **3** Idli (not 5).
- [ ] "How much is that?" → the cart **total**.
- [ ] "That's all, place the order" → review is read back; press **Yes, confirm** (or say it in spoken demo mode)
      → order number appears on the kitchen page.
- [ ] "Oh wait, cancel my order" within two minutes → kitchen page shows it **Cancelled**.

## One regional language you will show (5 min per language)

Pick Malayalam, Tamil or Hindi (or any you will present). Switch the language selector or just speak.

- [ ] Add two dishes → cart correct; reply **and** voice in the language (not English).
- [ ] A combined change (remove one dish, add another) → cart correct.
- [ ] "Make the idli three" in the language → **3**.
- [ ] Buttons and headings are in the language ("Your order", the confirm button). Press the confirm button →
      order placed; the placed message is in the language.
- [ ] Say "cancel my order" in the language → cancelled on the kitchen page.

## Real-world conditions (5 min)

- [ ] Someone talks nearby while you order → the order is still right, or DineFlow asks; **it never adds a dish
      nobody asked for**.
- [ ] Speak fast, then slowly with an "umm" and a pause in the middle → understood or asked again.
- [ ] Mix English into a regional sentence ("do masala dosa aur ek coffee add karo").
- [ ] Switch language mid-order (English → Malayalam → English) → cart unchanged by the switch.
- [ ] Two orders back to back at the same table: after the first is placed, the second starts with an empty cart.

## If something goes wrong on stage

- Cloud hiccup (rate limit, timeout): DineFlow says so and keeps the cart; wait 5 seconds and repeat.
- A reply comes in English for a regional language: the translation failed its fact checks; the English text is
  correct and is spoken by the English voice. Carry on.
- Anything else: use the on-screen buttons or type the request; staff can always edit from `/kitchen`.
