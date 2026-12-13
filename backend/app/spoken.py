"""Spoken renderings of structured order information.

The screen shows a compact order line ("2 × Masala Dosa (less spicy)"); a voice must never read that "×" aloud as
"times". Every quantity fragment in a reply is therefore produced here from the structured line (count, menu item,
preparation), and the matching spoken phrase ("two masala dosas, made less spicy") is recorded for the current turn.
``speech_for`` swaps exactly those recorded fragments, longest first. There is no global replacement of "×": text this
module did not produce is left alone, and a test asserts that no reply path leaves a "×" in ``speech_text``.

Hindi and Kannada phrasing is best-effort and needs native review (docs/MULTILINGUAL.md).
"""
import contextvars
import re

_FRAGMENTS = contextvars.ContextVar("spoken_fragments", default=None)

NUMBER_WORDS = {
    "en-IN": ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
              "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"),
    "hi-IN": ("शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह", "तेरह", "चौदह",
              "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस"),
    "kn-IN": ("ಸೊನ್ನೆ", "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ಐದು", "ಆರು", "ಏಳು", "ಎಂಟು", "ಒಂಬತ್ತು", "ಹತ್ತು", "ಹನ್ನೊಂದು",
              "ಹನ್ನೆರಡು", "ಹದಿಮೂರು", "ಹದಿನಾಲ್ಕು", "ಹದಿನೈದು", "ಹದಿನಾರು", "ಹದಿನೇಳು", "ಹದಿನೆಂಟು", "ಹತ್ತೊಂಬತ್ತು", "ಇಪ್ಪತ್ತು"),
}
AND = {"en-IN": "and", "hi-IN": "और", "kn-IN": "ಮತ್ತು"}
# How a counted dish is said in English when "+s" would sound wrong. Keyed by menu id; a restaurant's own dishes
# fall back to the regular rule. "plates of" for dishes a waiter would count by the plate.
ENGLISH_COUNTED = {
    "idli": ("plate of idli", "plates of idli"),
    "paneer-tikka": ("paneer tikka", "plates of paneer tikka"),
    "chicken-tikka": ("chicken tikka", "plates of chicken tikka"),
    "gobi-manchurian": ("gobi manchurian", "plates of gobi manchurian"),
    "dal-tadka": ("dal tadka", "bowls of dal tadka"),
    "paneer-butter-masala": ("paneer butter masala", "plates of paneer butter masala"),
    "veg-biryani": ("veg biryani", "plates of veg biryani"),
    "chicken-biryani": ("chicken biryani", "plates of chicken biryani"),
    "masala-chai": ("masala chai", "cups of masala chai"),
}
# Preparations after a counted dish: "two masala dosas, made less spicy", "one filter coffee with no sugar".
PREPARATION = {
    "en-IN": {"mild": "made less spicy", "extra_spicy": "made extra spicy", "no_onion": "with no onion",
              "no_sugar": "with no sugar", "less_sugar": "with less sugar", "salted": "with salt",
              "sweet": "made sweet", "extra_chutney": "with extra chutney"},
    "hi-IN": {"mild": "कम तीखा", "extra_spicy": "ज़्यादा तीखा", "no_onion": "बिना प्याज़", "no_sugar": "बिना चीनी",
              "less_sugar": "कम चीनी वाला", "salted": "नमक वाला", "sweet": "मीठा", "extra_chutney": "ज़्यादा चटनी के साथ"},
    "kn-IN": {"mild": "ಕಡಿಮೆ ಖಾರ", "extra_spicy": "ಹೆಚ್ಚು ಖಾರ", "no_onion": "ಈರುಳ್ಳಿ ಇಲ್ಲದೆ", "no_sugar": "ಸಕ್ಕರೆ ಇಲ್ಲದೆ",
              "less_sugar": "ಕಡಿಮೆ ಸಕ್ಕರೆ", "salted": "ಉಪ್ಪು ಹಾಕಿದ", "sweet": "ಸಿಹಿ", "extra_chutney": "ಹೆಚ್ಚು ಚಟ್ನಿ ಜೊತೆ"},
}


def begin():
    """Start a fresh set of fragments for one conversation turn (called by conversation.converse)."""
    _FRAGMENTS.set({})


def _record(display, spoken):
    fragments = _FRAGMENTS.get()
    if fragments is None:
        fragments = {}
        _FRAGMENTS.set(fragments)
    fragments[display] = spoken
    return display


def number(count, language):
    words = NUMBER_WORDS.get(language)
    return words[count] if words and 0 <= count < len(words) else str(count)


def spoken_dish(item, language):
    """The dish as said in a sentence: display name without serving notes ("Idli (2 pieces)" -> "Idli")."""
    return re.sub(r"\s*\([^)]*\)", "", item["names"].get(language) or item["names"]["en-IN"]).strip()


def counted(count, item, language):
    """"two masala dosas", "one plate of idli", "दो मसाला डोसा", "ಎರಡು ಮಸಾಲೆ ದೋಸೆ"."""
    name = spoken_dish(item, language)
    if language != "en-IN":
        return f"{number(count, language)} {name}"
    if item.get("id") in ENGLISH_COUNTED:
        single, plural = ENGLISH_COUNTED[item["id"]]
        return f"{number(count, language)} {single if count == 1 else plural}"
    if count == 1 or name.endswith("s"):
        return f"{number(count, language)} {name}"
    return f"{number(count, language)} {name}s"


def preparation(instruction, language, label):
    """Spoken preparation; ``label`` is the display wording used as a fallback for other languages."""
    if (instruction or "").startswith("ask:"):  # "with no onion (kitchen to confirm)": never said as a promise.
        spoken = PREPARATION.get(language, {}).get(instruction[4:])
        return f"{spoken} ({label.rsplit('(', 1)[-1]}" if spoken and "(" in label else label
    return PREPARATION.get(language, {}).get(instruction) or label


def line(count, item, language, instruction="", label=""):
    """Display "2 × Masala Dosa (less spicy)", recording its spoken form for this turn."""
    display = f"{count} × {item['names'].get(language) or item['names']['en-IN']}" + (f" ({label})" if label else "")
    spoken = counted(count, item, language)
    if instruction:
        spoken += (" " if language == "en-IN" else ", ") + preparation(instruction, language, label)
    return _record(display, spoken)


def listing(entries, language, separator=", "):
    """Join display lines with ", " for the screen and "a, b and c" for speech, recording the whole list."""
    entries = [e for e in entries if e]
    display = separator.join(entries)
    fragments = _FRAGMENTS.get() or {}
    spoken = [fragments.get(e, e) for e in entries]
    joiner = AND.get(language, "and")
    said = spoken[0] if len(spoken) == 1 else f"{', '.join(spoken[:-1])} {joiner} {spoken[-1]}" if spoken else ""
    return _record(display, said) if len(entries) > 1 else display


def speech_for(text):
    """Replace the fragments recorded this turn with their spoken forms, longest first."""
    fragments = _FRAGMENTS.get() or {}
    for display in sorted(fragments, key=len, reverse=True):
        if display in text:
            text = text.replace(display, fragments[display])
    return text
