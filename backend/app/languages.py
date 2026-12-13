"""The language registry: every language DineFlow knows about, what each one can do offline and with the optional
Sarvam profile, and how far it has been validated. One place, instead of "en/hi/kn" spread through the code.

Two kinds of language support exist, deliberately:

* **Native** (English, Hindi, Kannada): local speech recognition, hand-written replies (language.MESSAGES), local
  vocabulary and voices. Work with no network and no key.
* **Cloud-assisted** (Malayalam, Tamil, Telugu now; Gujarati, Marathi, Bengali, Punjabi, Odia prepared): the
  customer's words are recognised by Saaras, interpreted by Sarvam Conversations into an English intermediate
  representation that the *same* transaction engine handles, and the verified English reply is localised and spoken
  with Bulbul. There is no separate ordering logic per language. Without the Sarvam profile these languages are
  unavailable, and the API says so rather than pretending.

Status vocabulary (docs/MULTILINGUAL.md): "validated" = end-to-end automated validation *and* native-speaker review;
"experimental" = end-to-end automated validation only; "unsupported" = not available in that mode. No language is
marked validated on the strength of Sarvam being able to transcribe or synthesise it.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    name: str                 # English name
    native: str               # name in its own script
    scripts: tuple            # Unicode blocks (first, last) of its writing system
    native_tier: bool         # local replies, vocabulary and speech exist
    espeak: str = ""          # eSpeak NG voice id for the local fallback voice ("" = none)
    sarvam_stt: bool = True   # Saaras accepts this language code
    sarvam_tts: bool = True   # Bulbul accepts this language code
    offline: str = "unsupported"   # validated | experimental | unsupported
    cloud: str = "unsupported"     # validated | experimental | unsupported
    priority: int = 1         # 1: initial six; 2: prepared, enabled only by an administrator
    note: str = ""


DEVANAGARI, KANNADA, MALAYALAM, TAMIL, TELUGU = (0x900, 0x97F), (0xC80, 0xCFF), (0xD00, 0xD7F), (0xB80, 0xBFF), (0xC00, 0xC7F)
GUJARATI, BENGALI, GURMUKHI, ODIA = (0xA80, 0xAFF), (0x980, 0x9FF), (0xA00, 0xA7F), (0xB00, 0xB7F)

REGISTRY = {language.code: language for language in (
    Language("en-IN", "English", "English", (), True, "en", offline="validated", cloud="validated"),
    Language("hi-IN", "Hindi", "हिन्दी", (DEVANAGARI,), True, "hi", offline="experimental", cloud="experimental",
             note="Automated end-to-end validation; replies need native-speaker review."),
    Language("kn-IN", "Kannada", "ಕನ್ನಡ", (KANNADA,), True, "kn", offline="experimental", cloud="experimental",
             note="Automated end-to-end validation; replies need native-speaker review."),
    Language("ml-IN", "Malayalam", "മലയാളം", (MALAYALAM,), False, "ml", cloud="experimental",
             note="Cloud only: Saaras, Sarvam Conversations and Bulbul. Not available offline."),
    Language("ta-IN", "Tamil", "தமிழ்", (TAMIL,), False, "ta", cloud="experimental",
             note="Cloud only: Saaras, Sarvam Conversations and Bulbul. Not available offline."),
    Language("te-IN", "Telugu", "తెలుగు", (TELUGU,), False, "te", cloud="experimental",
             note="Cloud only: Saaras, Sarvam Conversations and Bulbul. Not available offline."),
    Language("gu-IN", "Gujarati", "ગુજરાતી", (GUJARATI,), False, "gu", cloud="experimental", priority=2,
             note="Early: one short automated conversation (2-3 turns) passed in Round 4; lexicon and replies not native-reviewed."),
    Language("mr-IN", "Marathi", "मराठी", (DEVANAGARI,), False, "mr", cloud="experimental", priority=2,
             note="Early: one short automated conversation (2-3 turns) passed in Round 4; lexicon and replies not native-reviewed. Shares Devanagari with Hindi: identified by the hosted model (enhanced profile)."),
    Language("bn-IN", "Bengali", "বাংলা", (BENGALI,), False, "bn", cloud="experimental", priority=2,
             note="Early: one short automated conversation (2-3 turns) passed in Round 4; lexicon and replies not native-reviewed."),
    Language("pa-IN", "Punjabi", "ਪੰਜਾਬੀ", (GURMUKHI,), False, "pa", cloud="experimental", priority=2,
             note="Early: one short automated conversation (2-3 turns) passed in Round 4; lexicon and replies not native-reviewed."),
    Language("od-IN", "Odia", "ଓଡ଼ିଆ", (ODIA,), False, "or", cloud="experimental", priority=2,
             note="Early: one short automated conversation (2-3 turns) passed in Round 4; lexicon and replies not native-reviewed. Sarvam's code is od-IN."),
)}
CODES = tuple(REGISTRY)
NATIVE = tuple(code for code, language in REGISTRY.items() if language.native_tier)
DEFAULT_ENABLED = NATIVE


def get(code):
    return REGISTRY.get(code)


def script_of(text):
    """The registry language whose script dominates ``text`` (None for Latin or mixed-without-majority text).
    Devanagari counts for Hindi: Marathi in Devanagari is recognised only through the speech provider's language."""
    counts = {}
    for char in text:
        point = ord(char)
        for language in REGISTRY.values():
            if language.code == "mr-IN":
                continue
            if any(low <= point <= high for low, high in language.scripts):
                counts[language.code] = counts.get(language.code, 0) + 1
    if not counts:
        return None
    best = max(counts, key=counts.get)
    letters = sum(c.isalpha() for c in text) or 1
    return best if counts[best] / letters >= 0.5 else None


def parse(value):
    """A comma-separated language list ("en-IN,hi-IN,ta-IN") -> known codes in registry order."""
    wanted = {part.strip() for part in (value or "").split(",") if part.strip()}
    return tuple(code for code in CODES if code in wanted)


def active(enabled, cloud_ready):
    """Languages a customer can actually use now: enabled by the administrator *and* possible in this profile."""
    return tuple(code for code in enabled if code in REGISTRY
                 and (REGISTRY[code].native_tier or cloud_ready))


def describe(enabled, cloud_ready):
    """What /capabilities reports for each language: availability and an honest status per mode."""
    rows = []
    for code, language in REGISTRY.items():
        usable = code in active(enabled, cloud_ready)
        rows.append({
            "code": code, "name": language.name, "native": language.native, "enabled": code in enabled,
            "active": usable, "offline": language.offline, "cloud": language.cloud,
            "tier": "native" if language.native_tier else "cloud",
            "status": (language.offline if not cloud_ready else
                       language.cloud if language.cloud != "unsupported" else "unsupported"),
            # A cloud-only language cannot work offline whatever the restaurant enables: that reason comes first.
            "reason": None if usable else ("needs the Sarvam profile (not available offline)"
                                           if not language.native_tier and not cloud_ready
                                           else "not enabled by the restaurant"),
            "note": language.note,
        })
    return rows
