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
# Explicit language-switch requests in every registry language (docs/REAL_WORLD_VOICE.md): "speak in Tamil",
# "Malayalam please", "हिंदी में बोलिए", "ಕನ್ನಡದಲ್ಲಿ ಹೇಳಿ", "தமிழில் பேசுங்கள்". A language name plus a speaking verb, a
# locative form of the name, or nothing else but politeness. Native-speaker review pending, like the rest of the lexicon.
LANGUAGE_NAMES = {
    "en-IN": "english angrezi अंग्रेज़ी अंग्रेजी इंग्लिश ಇಂಗ್ಲಿಷ್ ಇಂಗ್ಲೀಷ್ ഇംഗ്ലീഷ് ஆங்கில ఇంగ్లీష్ ఇంగ్లిష్ અંગ્રેજી ইংরেজি ਅੰਗਰੇਜ਼ੀ ଇଂରାଜୀ",
    "hi-IN": "hindi हिंदी हिन्दी ಹಿಂದಿ ഹിന്ദി ஹிந்தி இந்தி హిందీ હિન્દી হিন্দি ਹਿੰਦੀ ହିନ୍ଦୀ",
    "kn-IN": "kannada कन्नड़ कन्नड ಕನ್ನಡ കന്നഡ கன்னட కన్నడ",
    "ml-IN": "malayalam मलयालम ಮಲಯಾಳಂ മലയാള மலையாள మలయాళ",
    "ta-IN": "tamil तमिल ತಮಿಳು തമിഴ் தமிழ் తమిళ",
    "te-IN": "telugu तेलुगु ತೆಲುಗು തെലുങ്ക് தெலுங்கு తెలుగు",
    "gu-IN": "gujarati गुजराती ગુજરાતી",
    "mr-IN": "marathi मराठी",
    "bn-IN": "bengali bangla बंगाली বাংলা",
    "pa-IN": "punjabi पंजाबी ਪੰਜਾਬੀ",
    "od-IN": "odia oriya ओड़िया ଓଡ଼ିଆ ଓଡିଆ",
}
SWITCH_VERBS = set("""speak talk reply respond answer switch change continue use language बोलिए बोलो बोलें बात करो करें
    ಮಾತನಾಡಿ ಹೇಳಿ ಮಾತಾಡಿ സംസാരിക്കൂ സംസാരിക്കുക പറയൂ பேசுங்கள் பேசு சொல்லுங்கள் మాట్లాడండి మాట్లాడు చెప్పండి
    બોલો બોલજો बोला বলুন বলো ਬੋਲੋ କୁହନ୍ତୁ""".split())
SWITCH_FILLER = {"please", "in", "only", "now", "can", "you", "me", "to", "with", "मे", "में", "ji", "जी", "plz"}


def explicit_switch(raw):
    """The registry language the customer explicitly asks to be spoken to in, or None."""
    from .multilingual import fold
    tokens = fold(raw).split()
    if not tokens or len(tokens) > 8:
        return None
    for code, names in LANGUAGE_NAMES.items():
        for name in names.split():
            stem = name.rstrip("்്")  # "தமிழ்" -> "தமிழில்", "മലയാളം" -> "മലയാളത്തിൽ"
            hits = [i for i, t in enumerate(tokens) if t == name or (not name.isascii() and len(stem) >= 3
                                                                      and t.startswith(stem))]
            if not hits:
                continue
            locative = any(tokens[i] != name for i in hits)  # A case ending: "ಕನ್ನಡದಲ್ಲಿ", "తెలుగులో".
            rest = [t for i, t in enumerate(tokens) if i not in hits]
            if (locative or any(t in SWITCH_VERBS for t in rest) or "में" in rest
                    or all(t in SWITCH_FILLER for t in rest)):
                return code
    return None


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
    if (asked := explicit_switch(raw)) in LOCALES.values():
        return asked, "explicit_request", False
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
    english = tokens & ENGLISH_CUES
    if len(english) >= 2 and not any(native.values()):
        return "en-IN", "lexical", False
    if (english and acoustic == "en-IN" and not any(regional.values())
            and all(word.isascii() for word in tokens)):
        # Speech identified as English, Latin only, with an English function word ("one filter coffee please"
        # after Malayalam): the customer switched back. A neutral "two masala dosa" still keeps the session language.
        return "en-IN", "acoustic_decode", False
    if acoustic in LOCALES.values() and len(substantive) >= 3 and not any(regional.values()):
        return acoustic, "acoustic_decode", False
    return previous, "session_context", False
