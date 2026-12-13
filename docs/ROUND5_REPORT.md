# Round 5: hackathon readiness

Priorities were reliability, then user experience, multilingual accuracy, voice quality, latency and cost. No new
features, no interface redesign and no architecture change. Every defect below came from **driving the enhanced
profile live in all eleven languages**: the committed cart and order were read back from SQLite after every turn,
and replies were checked against them. They were then fixed in general terms, with no phrase tables written to pass
the evaluation sentences, and covered by mocked regression tests (`backend/tests/test_round5.py`).

## Configuration

| Setting | Value |
|---|---|
| Sarvam monthly application cap | **₹200** (`SARVAM_MONTHLY_BUDGET_RUPEES`, default in `config.py`, `docker-compose.sarvam.yml`, `.env.example`). Usage tracking and the hard stop at the cap are unchanged. |
| Text-to-speech, every language incl. English | **Bulbul v3, speaker "shubh"**, language code = reply language (en-IN, hi-IN, … od-IN). No Bulbul v4. |
| English fallback / keyless | Alba (local), unchanged |
| Speech-to-text | Saaras v4 (enhanced), local Whisper / IndicConformer (offline) |
| Conversation / translation | sarvam-105b-conversations |

The audio cache key includes model, speaker and language. A voice change can never replay another voice's audio;
this was checked in the browser tests and in the Docker run (`X-DineFlow-TTS` headers).

## Defects found and fixed

| # | Symptom (live) | Cause | Fix |
|---|---|---|---|
| 1 | Hindi "कॉफ़ी हटा दो" asked "quantity 1–20?"; "इडली तीन कर दो" set 2 | The light verb "दो" (give/do) was read as the number two | `numbers_in` skips "दो/do" after a verb stem, or when it ends the sentence after a number |
| 2 | "Oh wait, cancel my order", "मेरा ऑर्डर कैंसल कर दो" were not cancels | Only fixed phrases were recognised | `cancel_order_words`: cancel word + order word, in every registry language, not negated (also fused negation: Telugu "చేయవద్దు", Tamil "செய்யாதீர்கள்", Malayalam "-േണ്ട", Kannada "ಬೇಡಿ") |
| 3 | A cloud-language cancel answered "use the button" | Hosted renderings may never place or cancel | A cancel is allowed when **the customer's own words** say cancel + order (the model's reading alone still never cancels). The order-cancel time limit is unchanged |
| 4 | Malayalam "Idli is now 3" translated as a price | Terse English source | The source now says "changed the quantity of Idli to 3" |
| 5 | "How much is that?" gave the coffee price | ASK_PRICE without a dish | With no dish named and a non-empty cart, it is the total |
| 6 | "Is my order ready?" before ordering: "no order" | Status with no placed order | Shows the cart instead |
| 7 | One Sarvam 429 blocked every language for 30 s ("can't understand") | Fixed 30 s back-off | Honour `Retry-After` (0.2–2 s retry); block 2–10 s |
| 8 | Buttons and headings in English for cloud languages | No UI copy | Localized customer UI copy and review buttons for ml/ta/te/gu/mr/bn/pa/od; the backend accepts those labels as the same deliberate commands |
| 9 | "No coffee, add a masala dosa" only asked "take the coffee off?", and the add was lost | A refused dish short-circuited the whole turn | The refused in-cart dish joins the plan as a removal; the plan goes through the usual corroboration or read-back |
| 10 | "Make idli three" in kn/te/gu/mr/pa/bn offered "add 3 (5 total)"; Bengali **committed 5** | Relative vs absolute cue words existed only for en/hi/kn | Make/do verbs and "one more" words for every language; the customer's own words (not just the rendering) decide |
| 11 | Odia "remove the coffee and add a dosa" **added a coffee** | The model returned add+add; nothing compared it with the clause's removal word | Per-clause removal words for every language; the gloss check and corroboration refuse an add of a dish the customer's clause takes off |
| 12 | Marathi answered in Hindi | Devanagari counted as Hindi; Saaras's mr-IN was ignored when the text had a script | Speech-identified language wins when it shares the script; typed Devanagari is scored on Marathi vs Hindi marker words |
| 13 | Reviews fell back to English in ta/gu/pa/od/ml | "1 × Idli (2 pieces), 1 × Masala Dosa" was translated as "1 idli, 2 masala dosas" (rejected); long replies came back truncated or as malformed JSON | Translator input drops "×" and serving notes for every dish; 800-token limit; one retry on malformed output; curly quotes for labels |
| 14 | A localized button pressed in `auto` mode was answered in the old language, and a Telugu "Yes, confirm" was not mapped | The label's language was ignored | A button label sets its own language |
| 15 | Back-translation "take it off" not recognised as a removal | Claim regex | "take it/them off/out" counts |
| 16 | "ಕಾಫಿ ತೆಗೆದು … ದೋಸೆ ಹಾಕಿ" (remove coffee, put a dosa) **added a coffee**; "coffee नहीं चाहिए, dosa add करो" dropped the removal, though the model's plan was right | The local planner's second reading was accepted when it touched the same dishes, whichever way they moved | It must move every dish in the same direction as the plan, and touch no other; otherwise the change is read back |
| 17 | Bengali "remove coffee, add **one** dosa" committed **two** | The model's English rendering came back as "add one Masala Dosa / মসালা ধোসা", and the planner counted both | Glosses in the customer's script are stripped from renderings; a rendering still mixing scripts may only answer or ask |
| 18 | Odia "Copy ବାଦ ଦିଅନ୍ତୁ…" (misheard "coffee") **removed the idli** | An unnamed dish "in focus" could be changed without any pointing word | Only with "it/that/those" or when nothing at all is named |
| 19 | Bengali "চাই" (want) / Punjabi "ਚਾਹੀਦੀ" (needed) read as **4**, "ਚਾਹੀਦੀ" as tea; Odia "2ଟି" and "ଇଡ୍ଲି" not read | Two-letter number stems, three-letter dish prefixes, digit + counting suffix, virama spelling | Whole-number stems, vowel-sign-aware short names, digit+suffix, virama-insensitive dish matching |
| 20 | "ఆర్డర్ రద్దు చేయవద్దు" (**don't** cancel) **cancelled** the order in a test | Negation fused onto the verb was not seen | Fused negation for te/kn/ml/ta; separate ન/नका/না/ਨਾ/ନାହିଁ; tested for every language |
| 21 | A spoken cancel in a cloud language was sometimes answered "which dish?" | The words-based cancel depended on the rendering | Cancel + order words (not negated) in the customer's own words decide, whatever the rendering says |
| 22 | A repeated "Yes, confirm" after placing said "your order is empty" (enhanced) | The model's REVIEW reading of an empty cart overrode the idempotent local answer | With an empty cart the local pipeline answers ("order DF-… was already placed") |
| 23 | Marathi "हो" (yes) to "clear the cart?" was ignored | The model returned it untranslated | Bare yes/no words per language answer DineFlow's own pending question |
| 24 | A compound read-back question was translated with the removal lost ("add dosa and coffee?") and accepted | The claim check only stopped added claims | In compound replies every add and removal must survive |

Unchanged safeguards: quantities, prices, dish names, order status and question/claim kinds are still checked on
every translation. A rendering that fails is retried once, then the verified English is shown and spoken by the
English voice. Hosted readings never place an order.

## Results

All runs used the enhanced profile with a live Sarvam key, in an isolated Compose project (`dineflow-r5`, port 3111;
demo staff and spoken-confirmation demo mode, like the 3050 stack) or in-process. Carts and orders were read back
from SQLite after every turn.

**Automated suites (final code)**

| Check | Result |
|---|---|
| Backend pytest | **922 passed, 1 skipped** (818 + 1 skipped at the start of the round; 104 new tests in `test_round5.py`) |
| Frontend build | passed |
| Playwright, keyless default stack (`dineflow-r5k`, Alba) | **35 passed, 2 skipped** (the skips need a recorded `DINEFLOW_TEST_AUDIO` WAV) |
| Playwright, enhanced stack | 29 passed, 5 skipped, 3 wording-only differences expected in that configuration (natural replies; spoken-confirmation mode has no "Tap Yes, confirm" hint) |
| Compose smoke with restart (persistence, pricing, idempotent confirm, kitchen updates) | **passed** on the final enhanced image |

**Live text conversations**: 15 cases per language (recommend, add, compound "no X, add Y", "make it N", "one
more", replace, review, review + place by button, voice "place the order", cancel by voice, clear + yes, remove an
absent dish, total). Same cases before and after.

| Language | Start of round | Final |
|---|---|---|
| English | 12/15 | 14/15 |
| Hindi | 13/15 | 13/15 |
| Kannada | 12/15 | 12/15 |
| Malayalam | 10/15 | 12/15 |
| Tamil | 13/15 | 13/15 |
| Telugu | 10/15 | 13/15 |
| Gujarati | 11/15 | 13/15 |
| Marathi | 10/15 | 13/16 |
| Bengali | 11/15 | 13/15 |
| Punjabi | 10/15 | 12/15 |
| Odia | 11/15 | 12/15 |
| **Total** | **123/165** | **140/166** |

Of the final 26 misses: **16 are confirming questions** ("shall I remove the coffee and add a masala dosa?") where
the case expected a direct change; a "yes" completes them. 6 are English fallbacks (mainly the order review in
ta/gu/mr/pa), 2 other turns were answered in English (Kannada "one more idli", Malayalam add), and 1 is a correct Bengali total written in Bengali
digits. One English compound left the cart unchanged and said so; it could not be reproduced in 4 further tries.
**No reply claimed a change the database did not have.** At the start there were 13 English fallbacks and 2 wrong
commits.

**Synthetic speech end to end** (Docker; customer audio from Bulbul "priya"; clean, background chatter, noise, slow
with pauses, fast; transcribe → converse → synthesize; buttons and spoken cancel; plus a 6-turn English → Malayalam
→ Tamil → Hindi → English → Hindi switching conversation)

| | First run this round | Final |
|---|---|---|
| Steps OK | 45/74 | 49/75 |
| Reply voice = Bulbul v3 "shubh" in the reply's language | 74/74 | 75/75 |
| Marathi answered in Marathi | 0/5 | 6/6 |
| Spoken cancel reached CANCELLED in SQLite | 11/11 languages | 11/11 languages |
| Language switching kept the cart | 6/6 | 6/6 |
| Median speech-to-text / conversation latency | 511 ms / 738 ms | 363 ms / 658 ms (p90 conversation 942 ms) |

The steps in each language build on one another, so one confirming question at the start (for example "shall I
add 2 idli and 1 coffee?" in Bengali or Odia) makes the later cart checks fail. The remaining misses are those
questions, plus speech recognition errors under the synthetic conditions: "Um Idli Monaco" (Malayalam, slow with
pauses); Tamil and Odia slow speech transcribed in Malayalam or Bengali script; "coffee" heard as "copy" under
chatter. **In none of them did DineFlow change the order wrongly**: it asked, or did nothing and said so.

**Sarvam spend during this round (DineFlow's own meters, at published per-unit prices)**

| Meter | Estimate |
|---|---|
| Verification stack `dineflow-r5` (5 speech runs, 4 smoke runs, Playwright): 859 chat, 302 STT requests (881 audio-seconds), 34,339 TTS characters | ₹123.46 |
| Text harness runs (baseline + 6 full 11-language runs + 1 English run) | ₹31.21 |
| Single-turn debug reproductions (not metered; ~100 turns) | ≈ ₹3 |
| **Total** | **≈ ₹158** |

Most of it is speech: each synthetic speech run synthesizes the customer's audio and every reply (about ₹20–25 per
run). No credits or subscriptions were bought. The cap applies **per deployment** (each stack meters its own
database), so the ₹200 cap on a stack does not limit spending across several stacks.

**Docker memory** (7.75 GiB VM): before the round, seven stacks used about 5.3 GiB. I stopped my own four old
verification containers from earlier rounds (3061, 3062, 3081, 3083; `docker stop`, volumes kept). Builds and test
stacks then ran one at a time; the peak was about 2.3 GiB in use plus one build (3050 + one verification stack + 3020 + 3100), so
there was more than 5 GiB of headroom throughout. Both verification stacks are stopped now. 3050, 3100 and 3020
were not touched.

## Remaining limitations

- Marathi/Hindi separation for typed text uses marker words; a very short typed Marathi turn with no marker (e.g.
  "हो") keeps the conversation's language. Spoken Marathi is identified by Saaras.
- Cloud-language replies go through English plus translation. When a translation fails its fact checks, the reply
  is shown and spoken in English (correct, but not in the customer's language). This is now rare in testing but
  not zero.
- Model readings vary between runs. Safety does not depend on them (corroboration, gloss checks, read-backs), but
  compound requests with a refusal ("no coffee, add a dosa") now usually get one confirming question first, where a
  human waiter would just act.
- Order reviews in Tamil, Gujarati, Marathi and Punjabi still sometimes fail their fact checks and are shown in
  English. Bengali shows totals in Bengali digits.
- Speech recognition of slow, hesitant speech in Malayalam, Tamil and Odia sometimes picked the wrong script or
  words in the synthetic tests; DineFlow asked rather than acting.
- Gujarati, Marathi, Bengali, Punjabi and Odia vocabularies and UI copy have **not been reviewed by native
  speakers**.
- All speech testing was synthetic (Bulbul "priya" voice with mixed-in babble, noise, pace and pauses). A real
  microphone, room and accents still need the human checklist (`docs/HACKATHON_CHECKLIST.md`).

## Deploying safely (needs your go-ahead)

Your running stacks (3050 enhanced, 3100, 3020) were **not touched**. 3050 still runs the previous image with
`SARVAM_MONTHLY_BUDGET_RUPEES=25`. To move the demo stack to this commit:

```bash
# 1. Back up the database volume first (read-only copy; nothing is deleted):
docker run --rm -v dineflow-enhanced_dineflow_data:/data -v "$PWD":/backup alpine \
  tar czf /backup/dineflow-enhanced-backup.tgz -C /data .
# 2. Rebuild and recreate only the dineflow service, keeping the volume (no `down -v`):
SARVAM_MONTHLY_BUDGET_RUPEES=200 DINEFLOW_PROFILE=enhanced DINEFLOW_PORT=3050 SPOKEN_CONFIRMATION=spoken \
  docker compose -p dineflow-enhanced -f docker-compose.yml -f docker-compose.sarvam.yml -f docker-compose.demo.yml \
  up -d --build dineflow
# 3. Check: curl -s localhost:3050/api/v1/capabilities | grep limit_rupees   → 200.0
```

Check the volume name with `docker volume ls | grep dineflow-enhanced` before step 1. Build while the other test
stacks are stopped (the build peaks at about 1.5 GiB on top of the running containers).
