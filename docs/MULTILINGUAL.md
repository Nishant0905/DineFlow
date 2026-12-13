# Multilingual architecture and language status (Round 4)

DineFlow has one conversation engine for every language. A language is a registry entry plus data, not a separate
rule system.

## Registry

`backend/app/languages.py` holds one entry per language:
- code and name, plus the name in its own script
- Unicode script ranges
- whether it is native-tier (local replies, vocabulary and speech exist)
- eSpeak fallback voice
- whether Saaras and Bulbul support it
- separate offline and cloud statuses, a priority, and an evidence note

The frontend (`frontend/src/i18n.ts`, `data.ts`) and `/api/v1/capabilities` follow the registry. Adding a language
means a registry entry, dish names and number and negator words in `multilingual.py`, and optional UI strings. It
does not mean new parsing rules.

The frontend keeps no language list of its own for what a deployment offers. The language menu is built from
`language_details` (only rows with `active: true`), grouped as Validated and Experimental. Automatic detection is
always the first choice and the default. A remembered choice the deployment no longer offers falls back to
automatic detection. Customers see only "Automatic language detection" or the chosen language. Provider, model,
voice and per-language offline/enhanced status appear on the Manage page ("Languages and voices") and in the voice
diagnostics view (`?voice-test=1`). Screenshots: `docs/screenshots/languages/`. Regression tests:
`frontend/tests/languages.spec.ts`.

Administrators choose the enabled languages:
- with `DINEFLOW_LANGUAGES`, for example `en-IN,hi-IN,kn-IN,ml-IN,ta-IN,te-IN`
- or with the admin API (`PUT /api/v1/admin/restaurant`, field `languages`; English is required)

A language is **active** only if it is enabled **and** possible in the running profile. Cloud-tier languages need
an explicit Sarvam profile, never just a key. Inactive languages are reported with a reason.

## How a turn flows

Final voice round (2026-12-10): every reply to a Malayalam, Tamil or Telugu customer, including reviews, order
placement, dispatch announcements and errors, is answered in that language through a checked translation, or in
English spoken by the English voice when the check fails. See docs/NATIVE_LANGUAGE_RESPONSES.md.

1. **Speech.** Saaras `codemix` in the balanced and enhanced profiles. Language is auto-detected. English words stay
   in Latin script ("1 filter coffee remove कर दो"), and a detection outside the active languages is ignored. The
   local profile uses Whisper + IndicConformer (en/hi/kn).
2. **Language routing**, with no manual selection:
   - the script of the text
   - the acoustic detection
   - lexical cues, with the session language as context
   - in the enhanced profile, the model's identification when two languages share a script (Marathi and Hindi both
     use Devanagari)

   Switching language keeps the cart, memory, preferences and any pending review. They live in the session, not the
   language.
3. **Interpretation.**
   - Native tier (en/hi/kn): the local engine. In enhanced, the hosted model reads the turn first and the local
     engine verifies it (`NATURAL_LANGUAGE_AUDIT.md`).
   - Cloud tier (ml/ta/te and the prepared five): the hosted model returns a faithful English rendering. That
     rendering is used only if `verify_gloss` finds the same dishes, quantities, negations and preparations as the
     original words, through the multilingual lexicon. Otherwise the turn may answer or ask, never change the cart.
4. **Transactions.** The same deterministic engine for every language, with the same validation and the same
   confirmation. A rendered (translated) text can never confirm or cancel an order; that needs the button.
5. **Reply.**
   - The verified English reply is localized by the hosted model.
   - It is shown only if every number survives by value (native digits and number words count, and a singular "1"
     may be implicit), no other dish appears and the script is right.
   - Otherwise the customer sees the English reply, marked `localized: false`. It never pretends to be a translation.
   - Menu ids, prices and the database are never translated. Dish names come from stored localized names or the
     lexicon. A description is translated only inside a reply that asked about that dish.
6. **Voice.**
   - Bulbul speaks the customer's language: `bulbul:v3` with speaker `shubh` in every profile (the owner's listening
     choice), with `bulbul:v4-flash` only as an explicit option.
   - English always uses the local Piper **Alba** voice; Jenny is the alternative.
   - eSpeak is the regional fallback whenever the cloud is unavailable or over budget.

## Status per language

The statuses are reported by `/api/v1/capabilities` → `language_details`.

| Language | Offline (local profile) | With Sarvam | Evidence this round |
|---|---|---|---|
| English | **Validated** | **Validated** | All suites; unseen set A enhanced 28/30 turns after the fixes (22/30 first run) |
| Hindi | Experimental | Experimental | Unseen A: 8/9 local, 9/9 enhanced (after the fixes) |
| Kannada | Experimental | Experimental | Unseen A: 6/7 local, 7/7 enhanced (after the fixes) |
| Malayalam | **Unsupported offline** | Experimental | Unseen A enhanced 5/7 turns. Development conversation passed, with natural Malayalam replies |
| Tamil | **Unsupported offline** | Experimental | Unseen A 8/9 (6/9 first run). Direct Saaras calls transcribed 3/3 fresh clips (one near-miss in codemix: "தீ" for "டீ"). The review reply stayed English once |
| Telugu | **Unsupported offline** | Experimental | Unseen A 7/8 (6/8 first run). Direct Saaras calls transcribed 3/3 fresh clips |
| Gujarati, Marathi, Bengali, Punjabi, Odia | **Unsupported offline** | Experimental (early) | One short conversation each (13 turns): 4/5 passed, 0 unintended changes. The Punjabi "no naan" was read back. Marathi stays Marathi across turns; its review stays English |

**Speech in ml/ta/te through the app was not measured.** The product-path speech runs had en/hi/kn enabled, so
these clips were correctly rejected as outside the active languages. Text conversations and direct Saaras
transcription were measured.

"Experimental" means automated end-to-end validation only. Sentences, lexicon and replies were written by the
developer and **need native-speaker review** before a restaurant relies on them.

**Cross-language and code-mixed conversations.** In set A, 4 switching conversations moved through all six core
languages within one session (en → hi → ta, kn → te → ml, ml → en, ta → hi). The cart and memory were kept every
time. In the enhanced run after the fixes, 3 of 4 passed and the fourth was read back. Hinglish, Kannada-English and
Tamil-English turns ran through the same path.

**Localization fallback rate.** After the fixes, 10 of 69 non-English replies (14%) were shown in English because
the localization did not pass the fidelity check. Tamil and Telugu order reviews were among them.

## Listening evaluation

`voice-comparison/regional/index.html` is git-ignored and regenerated by `scripts/regional-voice-comparison.py`. It
plays the same six waiter lines per language for hi, kn, ml, ta and te with Bulbul v4-flash, Bulbul v3 (three lines
per language) and the local eSpeak fallback. The lines cover welcome and recommendation, menu discovery and food
names, addition and price, quantity change and clarification, order review, and unavailable dish with staff help.
The English page from Round 3 is `voice-comparison/index.html`. This is a human listening check: no automated score
stands in for it. **Decision (final fixes):** Bulbul v3 for every regional language; see docs/SARVAM.md, "Regional
voice".
