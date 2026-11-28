"""Conversation locale evidence. Scores are lexical decisions, not probabilities."""
from .seed import ITEMS
from .understanding import QUANTITIES, normalize

LOCALES = {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}
LEXICAL = {
    "hi-IN": {"teen", "ek", "karo", "kar", "kya", "kitna", "kitne", "chahiye", "dena", "dikhao", "batao", "dijiye", "aur", "nahi", "pakka", "hai", "hua"},
    "kn-IN": {"ondu", "eradu", "mooru", "maadi", "madi", "kodi", "beku", "beda", "eshtu", "ottu", "mattu", "helri", "aayta", "haaki"},
}
SWITCH = {
    "english please": "en-IN", "please speak in english": "en-IN",
    "hindi please": "hi-IN", "please speak in hindi": "hi-IN", "हिंदी में बोलिए": "hi-IN",
    "kannada please": "kn-IN", "please speak in kannada": "kn-IN", "ಕನ್ನಡದಲ್ಲಿ ಹೇಳಿ": "kn-IN",
}
ENGLISH_CUES = {"actually", "please", "give", "make", "what", "recommend", "would", "could", "remove", "add", "want", "where", "how", "order", "confirm", "that", "total", "change", "don", "price", "can"}
NATIVE_NEUTRAL = {"हाँ", "हां", "नहीं", "दो", "एक", "दोस", "दोसा", "डोसा", "कॉफी",
                  "ಹೌದು", "ಇಲ್ಲ", "ಒಂದು", "ಎರಡು", "ದೋಸೆ", "ಕಾಫಿ"}


MENU_WORDS = {
    word for _, names, aliases, *_ in ITEMS for name in (*names, *aliases.split("|"))
    for word in normalize(name).split()
}


def resolve_locale(raw, previous, acoustic=None):
    text = normalize(raw)
    if text in SWITCH:
        return SWITCH[text], "explicit_request", False
    tokens = set(text.split())
    substantive = tokens - NATIVE_NEUTRAL - MENU_WORDS - QUANTITIES.keys()
    native = {
        locale: sum(any(low <= ord(char) <= high for char in word) for word in substantive)
        for locale, low, high in (("hi-IN", 0x900, 0x97F), ("kn-IN", 0xC80, 0xCFF))
    }
    regional = {locale: 2 * native[locale] + len(tokens & cues) for locale, cues in LEXICAL.items()}
    ranked = sorted(regional, key=regional.get, reverse=True)
    top, other = ranked
    if substantive and regional[top] >= 2 and regional[top] > regional[other]:
        return top, "native_script" if native[top] else "lexical", bool(regional[other] or tokens & ENGLISH_CUES)
    if len(tokens & ENGLISH_CUES) >= 2 and not any(native.values()):
        return "en-IN", "lexical", False
    if acoustic in LOCALES.values() and len(substantive) >= 3 and not any(regional.values()):
        return acoustic, "acoustic_decode", False
    return previous, "session_context", False
