# Native-language responses and the English voice (final voice round, 2026-12-10)

The owner tested the enhanced profile by microphone and reported two things: they preferred a male English voice
they heard after speaking Malayalam or Gujarati over Alba, and those languages were understood but sometimes
answered in English. Both had the same root, traced below. Priority languages this round: English, Hindi, Kannada,
Malayalam, Tamil, Telugu. Gujarati, Marathi, Bengali, Punjabi and Odia keep their earlier capabilities and stay
experimental; they were not tuned or spent on.

## 1. The male English voice

**Bulbul `bulbul:v3`, speaker `shubh`**, reading English text with the session's regional `language_code`.

Evidence, read without touching the owner's stack: `GET /api/v1/capabilities` on port 3050 reported
`last_playback` for `ml-IN` and `gu-IN` as `provider sarvam, model bulbul:v3, voice shubh, cache miss, no fallback`;
`en-IN` was `piper en_GB-alba-medium` (Alba). The chain that produced it:

1. A cloud-assisted reply is composed in English and translated afterwards (`main.localize`). When the translation
   was refused, or never attempted, the English text stayed, with `language: ml-IN`.
2. The browser played every reply in `result.language` (`Customer.tsx`), so it asked `/speech/synthesize` for
   `{text: <English>, language: "ml-IN"}`.
3. `ml-IN` routes to Bulbul (`CloudAssistedSynthesis`), so `bulbul:v3`/`shubh` spoke the English words.

There is no separate cached copy: the audio cache keys on provider, model, speaker, language and text, and the
browser fetch is `no-store`.

**Now:** that voice is the enhanced profile's English voice. It is the same model and speaker, sent with
`language_code=en-IN`, which matches English text (the regional code also made Bulbul read numbers the regional
way). Alba remains available (`SARVAM_ENGLISH_VOICE=alba`) and is the keyless English voice for the local profile
and the fallback whenever Bulbul is unavailable. Regional languages stay on `bulbul:v3`/`shubh`, never v4 Flash.
Details and costs: docs/SARVAM.md, "English voice".

## 2. Why Malayalam and Gujarati were answered in English

Measured, not assumed: the same pipeline was driven in-process with text and through the running app with speech.

| Cause | Where | Effect |
|---|---|---|
| A correct translation was refused because a Dravidian numeral carried a suffix. "രണ്ടെണ്ണം" (two of them) was not read as 2, so the number check decided the 2 was missing | `intelligence.same_numbers` | Many add, remove and quantity replies in ml/ta/te fell back to English |
| The translation of "Idli (2 pieces)" was required to keep the 2 from the serving note, while the glossary told the model to write just "ഇഡ്ഡലി" | `localized_faithfully` | Every review or reply naming idli fell back to English |
| A number word in the English ("within two minutes") came back as a numeral and counted as an added number | `same_numbers` | The order-placed message fell back to English |
| A stray "1 × దోశ" in an otherwise faithful translation was refused outright | `localized_faithfully` | Occasional English for compound replies |
| Order placed, stopped or cancelled (the spoken-demo countdown and Stop button) was never translated at all | `dispatch_result`, `/sessions/{id}/dispatch` | Order placement in ml/ta/te/gu was always English |
| Error messages (no speech heard, consent needs the button, voice unavailable) were never translated | `SpeechProblem` handler | Always English |
| The on-screen "Yes, confirm" button in a cloud-language session went through the hosted interpretation, which is never allowed to place an order | `respond` | **The button could not place the order**, and the customer was told, in English, to use the button. "Confirm my order" also switched the session to English |
| Speech during an order review is transcribed locally, and local speech does not support ml/ta/te | `CloudAssistedSpeech.transcribe` | A change during review ("one more coffee") was misheard, giving English or unknown replies |
| English speech after a regional language kept the regional language unless the transcript had two English cue words | `locale.resolve_locale` | "One filter coffee please" after Hindi was answered in Hindi |
| "Tell me my order" was not in the read-back vocabulary, and a hosted `NONE` reading of it answered "anything else?" | `language.WORDS`, `conversation.use_insight` | Order reviews requested in Telugu, Tamil and English were missed |

## 3. How routing works now

Internal reasoning and customer language are separate. The transaction engine still reads a verified English
rendering and canonical menu ids, and composes the reply from committed facts. Only then is the reply translated:

1. `Advisor.localize` asks Sarvam Conversations for the reply in the customer's language **plus a literal English
   back-translation of its own text**.
2. `localization_problem` accepts it only if every number and price survives, inflected numerals included (serving
   notes excepted). No number, dish or "×" is added, every dish is named, the text is in the right script, and a
   question stays a question. The back-translation must report only the *kinds* of action the verified reply
   reports (add, remove, clear, change, send/place, confirm, cancel, staff). A failure must stay a failure, and an
   offer must stay a question. "Added" can never come back as "added and sent to the kitchen".
3. A refused attempt is retried once, with the reason. Accepted translations are cached by exact text, so repeated
   transactional replies are instant and free.
4. If both attempts fail, the customer sees the verified English, `speech_language: en-IN` is returned, and the
   English voice speaks it. English words are no longer read by a regional voice with a regional language code.
5. Every message outside a conversation turn goes through the same path (`in_customer_language`): dispatch, stop
   and cancel announcements, device messages and errors. Hindi and Kannada keep their hand-written text.

The committed transaction is never touched by translation: the cart, quantities, prices and order number come from
SQLite. On-screen buttons are deliberate actions in the session's language. A hosted interpretation still can never
place or cancel an order, and consent during a review is still decided only by the local verifier (a cloud transcript
carries no consent).

## 4. End-to-end results (real app, real speech pipeline)

Port 3091, project `dineflow-native-enhanced` (same compose files and `SPOKEN_CONFIRMATION=spoken` as the owner's
3050). Customer audio was synthesized by Bulbul with a *different* speaker (`priya`) and sent through
`/speech/transcribe` → `/conversations/message` → `/speech/synthesize`, as the browser does. One reply per language
(and every switching reply) was re-transcribed by Saaras to check the language actually spoken.

| Language | Spoken turns | Detected correctly | Replies in the language | Cart / order | Reply voice | Audio heard as |
|---|---|---|---|---|---|---|
| English | 3 + 2 buttons | 3/3 | 5/5 | add, compound change, recommendation, review, **DF-0002 placed** | bulbul:v3 / shubh / en-IN | en-IN |
| Hindi | 3 + button | 3/3 | 4/4 | add, compound swap, review, **DF-0003 placed** | bulbul:v3 / shubh / hi-IN | hi-IN |
| Kannada | 3 + button | 3/3 | 4/4 | add, compound swap, review, **DF-0004 placed** | bulbul:v3 / shubh / kn-IN | kn-IN |
| Malayalam | 3 + button | 3/3 | 3/4 (one English fallback, spoken in English) | add, compound swap + no-sugar, review, **DF-0009 placed** | bulbul:v3 / shubh / ml-IN | ml-IN |
| Tamil | 3 + button | 3/3 | **4/4** | add, make-it-three + add vada, review, **DF-0008 placed** | bulbul:v3 / shubh / ta-IN | ta-IN |
| Telugu | 3 + button | 3/3 | **4/4** | add, compound swap, review, **DF-0007 placed** | bulbul:v3 / shubh / te-IN | te-IN |
| Switching en→ml→ta→en→te | 5 | 5/5 | 5/5 | cart kept across every switch (2 idli, 2 dosa, 2 coffee, 1 vada) | follows each language | en, ml, ta, en, te |

Builds: Malayalam, Tamil, Telugu and switching are from the **final build** (the commit). English, Hindi and Kannada
are from the first build of this round; the later changes touched translation checks, a read-back phrase and dish
spellings, not their hand-written replies (they were not re-run, to save credits). Overall: 30 replies, 29 in the
customer's language, 1 English fallback, 0 regional voices reading English. Every reply was spoken by
`bulbul:v3`/`shubh` with the language code of its text, and every independently re-transcribed reply came back in
the expected language.

The one fallback (Malayalam, compound "replace one dosa with two idli, coffee without sugar"): both attempts were
refused with `missing_dish:idli`; replaying the same reply afterwards was accepted, so the model's spelling varies.
Common alternative spellings (ഇഡലി, ഇഡ്ലി, ఇడ్లి) were added as menu aliases; that change is unit-tested, not
re-verified live. The cart was committed correctly either way.

During the round, before the last fixes: Telugu's compound reply fell back (a faithful translation kept "1 ×"; the
retry invented "two dosas" and was correctly refused), Tamil's "make it three" reply was refused ("is now 3" was
not recognised as a change), and Telugu "tell me my order" was answered "anything else?". All three pass on the
final build.

Recordings and a listening page: `voice-comparison/native/index.html` (local, git-ignored).

Regression (final build): backend pytest **819 passed** (793 before this round, plus new tests); Chromium
Playwright, keyless (3092) **36/36** with the audio fixture (35 existing + 1 new); enhanced (3091) `languages.spec.ts`
**8/8** and the compound quantities test **1/1**; HTTP smoke with restart **PASS (DF-0010)**, project
`dineflow-native`. Linux ARM64 containers only.

Live spend for this round (list-price estimates): ≈ ₹23.8 on the verification stack (Bulbul ≈ ₹21 of it, 7,044
characters across the end-to-end reruns), ≈ ₹2.35 for the synthetic customer recordings, ≈ ₹1.3 for re-transcribing
replies, ≈ ₹1.3 for in-process translation probes: **≈ ₹29 in total**. No credits were purchased.

## 5. Remaining limitations

- **Native review is still needed.** Translations are checked for facts and outcome, not fluency. Seen in testing:
  Telugu rendered "Here's your order" once as "your order has arrived" (మీ ఆర్డర్ వచ్చేసింది), and a Malayalam
  compound reply said "instead" where the coffee had only been changed. The status of ml/ta/te stays
  *experimental*.
- **An English fallback still happens** when both translation attempts fail the checks. In the final runs that
  was 1 of 30 replies. It is now spoken by the English voice and reported (`localized: false`,
  `diagnostics.localization`).
- The kinds-of-action check cannot tell "shall I place it?" from "it is placed" when both use the same verb;
  the question check covers the common case (the rendering and its back-translation must keep the question).
- Interface copy (buttons, headings) exists only in English, Hindi and Kannada. Malayalam, Tamil and Telugu
  customers see English buttons, so translations keep quoted button labels verbatim ("Yes, confirm").
- Saying "cancel my order" in Malayalam, Tamil or Telugu after an order is placed is interpreted, and interpreted
  speech can never cancel; the on-screen controls do.
- Customer speech in these tests was synthetic. A physical microphone and a human listener are still needed,
  especially for Tamil and Telugu colloquial speech.
- Gujarati, Marathi, Bengali, Punjabi and Odia benefit from the same routing but were not re-tested this round.
