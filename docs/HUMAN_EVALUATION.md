# Human accent and understanding evaluation protocol

Automated tests use typed text and synthetic voices. Real microphones, real accents and real rooms need people.
This protocol separates **what was heard** from **what was understood**, so every failure lands in one category
(A–G in `SEMANTIC_UNDERSTANDING.md`).

## Setup

- Open `http://localhost:3000/?table=12&voice-test=1` with diagnostics on.
- Record the profile (A local / B hybrid), the build commit and the device.
- Speakers: at least 2 English (Indian accents from different regions), 2 Hindi and 2 Kannada. Note each
  speaker's first language. Use at least one older speaker and one fast speaker.
- Rooms: quiet, and moderate background talk (a second person speaking about 1 m away).
- Do not save recordings. Log only the expected sentence, the transcript shown, the reply, the cart and the
  category.

## Script (per speaker; speak naturally, do not read word for word)

1. Discovery: "What's there for food today?" / "Menu mein kya hai?" / "ಏನೇನು ಸಿಗುತ್ತೆ?"
2. Recommendation: "What do you recommend?", then "Something light."
3. Choice: "Two of that.", then name one of the two dishes.
4. Imperfect phrasing: "One coffee also giving." / "Make coffee three only."
5. Modification: "Make one dosa less spicy."
6. Negation, which must not change the cart: "Don't add any coffee." / "My friend said the rava dosa is excellent."
7. Total and review: "How much all together?" / "Place my order.", then confirm with the **button**.
8. Staff: "Can you call the waiter?"

## Scoring per utterance

| Column | Values |
|---|---|
| Heard | exact / minor (meaning kept) / wrong (category B) / nothing (A) |
| Understood | correct / specific clarification (F) / wrong intent (C) / wrong dish (D) / refused (E) / off-topic (G) |
| Cart | correct / unchanged when it should be / **wrong change** |
| Time to reply | seconds, from the end of speech |

Pass criteria for a rehearsal:

- Zero wrong cart changes.
- Zero orders placed without the button.
- At least 80% correct or specific clarification per language.
- A waiter is offered after two misunderstandings in a row.

## Status

Not yet run for this build: it needs human speakers. The owner's earlier microphone report ("What's there for
food today?" answered with "I didn't understand") was diagnosed as category C (understanding). The transcript was
correct. That sentence and 16 paraphrases are now automated tests (`backend/tests/test_meaning.py`).
