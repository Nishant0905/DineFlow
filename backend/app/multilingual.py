"""Centralised multilingual lexicon: dish names, number words, negations and preparation cues for every registry
language, in one place. Used to name dishes in localised replies, as menu aliases, and by intelligence.verify_gloss
to check that a translation kept the quantities, dishes, negations and preparations of the original words.

Malayalam, Tamil and Telugu entries were written for this round and need native-speaker review (docs/MULTILINGUAL.md).
Romanised forms are included because customers type and Saaras' codemix mode writes them.
"""
import re
import unicodedata

# Demo-menu dish names (seed.ITEMS covers English, Hindi and Kannada). Canonical ids and prices never change.
DISH_NAMES = {
    "idli": {"ml-IN": "ഇഡ്ഡലി", "ta-IN": "இட்லி", "te-IN": "ఇడ్లీ"},
    "medu-vada": {"ml-IN": "ഉഴുന്നുവട", "ta-IN": "மெது வடை", "te-IN": "మెదు వడ"},
    "masala-dosa": {"ml-IN": "മസാല ദോശ", "ta-IN": "மசாலா தோசை", "te-IN": "మసాలా దోశ"},
    "plain-dosa": {"ml-IN": "പ്ലെയിൻ ദോശ", "ta-IN": "சாதா தோசை", "te-IN": "సాదా దోశ"},
    "rava-dosa": {"ml-IN": "റവ ദോശ", "ta-IN": "ரவா தோசை", "te-IN": "రవ్వ దోశ"},
    "paneer-tikka": {"ml-IN": "പനീർ ടിക്ക", "ta-IN": "பனீர் டிக்கா", "te-IN": "పనీర్ టిక్కా"},
    "gobi-manchurian": {"ml-IN": "ഗോബി മഞ്ചൂരിയൻ", "ta-IN": "கோபி மஞ்சூரியன்", "te-IN": "గోబీ మంచూరియా"},
    "chicken-tikka": {"ml-IN": "ചിക്കൻ ടിക്ക", "ta-IN": "சிக்கன் டிக்கா", "te-IN": "చికెన్ టిక్కా"},
    "veg-biryani": {"ml-IN": "വെജ് ബിരിയാണി", "ta-IN": "வெஜ் பிரியாணி", "te-IN": "వెజ్ బిర్యానీ"},
    "chicken-biryani": {"ml-IN": "ചിക്കൻ ബിരിയാണി", "ta-IN": "சிக்கன் பிரியாணி", "te-IN": "చికెన్ బిర్యానీ"},
    "paneer-butter-masala": {"ml-IN": "പനീർ ബട്ടർ മസാല", "ta-IN": "பனீர் பட்டர் மசாலா", "te-IN": "పనీర్ బటర్ మసాలా"},
    "dal-tadka": {"ml-IN": "ദാൽ തഡ്ക", "ta-IN": "தால் தட்கா", "te-IN": "దాల్ తడ్కా"},
    "butter-naan": {"ml-IN": "ബട്ടർ നാൻ", "ta-IN": "பட்டர் நான்", "te-IN": "బటర్ నాన్"},
    "filter-coffee": {"ml-IN": "ഫിൽട്ടർ കോഫി", "ta-IN": "ஃபில்டர் காபி", "te-IN": "ఫిల్టర్ కాఫీ"},
    "masala-chai": {"ml-IN": "മസാല ചായ", "ta-IN": "மசாலா டீ", "te-IN": "మసాలా చాయ్"},
    "lime-soda": {"ml-IN": "നാരങ്ങ സോഡ", "ta-IN": "எலுமிச்சை சோடா", "te-IN": "నిమ్మ సోడా"},
    "gulab-jamun": {"ml-IN": "ഗുലാബ് ജാമുൻ", "ta-IN": "குலாப் ஜாமூன்", "te-IN": "గులాబ్ జామూన్"},
    "kesari-bath": {"ml-IN": "കേസരി", "ta-IN": "கேசரி", "te-IN": "కేసరి బాత్"},
}

# Prepared languages (Gujarati, Marathi, Bengali, Punjabi, Odia): written for Round 4, need native-speaker review.
PREPARED_NAMES = {
    "gu-IN": "ઇડલી|મેદુ વડા|મસાલા ઢોસા|સાદા ઢોસા|રવા ઢોસા|પનીર ટિક્કા|ગોબી મંચુરિયન|ચિકન ટિક્કા|વેજ બિરયાની|ચિકન બિરયાની|પનીર બટર મસાલા|દાલ તડકા|બટર નાન|ફિલ્ટર કોફી|મસાલા ચા|લીંબુ સોડા|ગુલાબ જાંબુ|કેસરી ભાત",
    "mr-IN": "इडली|मेदू वडा|मसाला डोसा|साधा डोसा|रवा डोसा|पनीर टिक्का|गोबी मंचुरियन|चिकन टिक्का|व्हेज बिर्याणी|चिकन बिर्याणी|पनीर बटर मसाला|दाल तडका|बटर नान|फिल्टर कॉफी|मसाला चहा|लिंबू सोडा|गुलाब जामुन|केसरी भात",
    "bn-IN": "ইডলি|মেদু বড়া|মসালা ধোসা|সাদা ধোসা|রাভা ধোসা|পনির টিক্কা|গোবি মাঞ্চুরিয়ান|চিকেন টিক্কা|ভেজ বিরিয়ানি|চিকেন বিরিয়ানি|পনির বাটার মসালা|ডাল তড়কা|বাটার নান|ফিল্টার কফি|মসালা চা|লেবু সোডা|গোলাপ জাম|কেশরী বাথ",
    "pa-IN": "ਇਡਲੀ|ਮੇਦੂ ਵੜਾ|ਮਸਾਲਾ ਡੋਸਾ|ਸਾਦਾ ਡੋਸਾ|ਰਵਾ ਡੋਸਾ|ਪਨੀਰ ਟਿੱਕਾ|ਗੋਭੀ ਮੰਚੂਰੀਅਨ|ਚਿਕਨ ਟਿੱਕਾ|ਵੈਜ ਬਿਰਯਾਨੀ|ਚਿਕਨ ਬਿਰਯਾਨੀ|ਪਨੀਰ ਬਟਰ ਮਸਾਲਾ|ਦਾਲ ਤੜਕਾ|ਬਟਰ ਨਾਨ|ਫਿਲਟਰ ਕੌਫੀ|ਮਸਾਲਾ ਚਾਹ|ਨਿੰਬੂ ਸੋਡਾ|ਗੁਲਾਬ ਜਾਮੁਨ|ਕੇਸਰੀ ਬਾਥ",
    "od-IN": "ଇଡଲି|ମେଦୁ ବଡ଼ା|ମସଲା ଦୋସା|ସାଦା ଦୋସା|ରଭା ଦୋସା|ପନିର ଟିକ୍କା|ଗୋବି ମଞ୍ଚୁରିଆନ|ଚିକେନ ଟିକ୍କା|ଭେଜ ବିରିୟାନି|ଚିକେନ ବିରିୟାନି|ପନିର ବଟର ମସଲା|ଡାଲି ତଡ଼କା|ବଟର ନାନ|ଫିଲ୍ଟର କଫି|ମସଲା ଚା|ଲେମ୍ବୁ ସୋଡା|ଗୁଲାବ ଜାମୁନ|କେଶରୀ ବାଥ",
}
PREPARED_ORDER = ['idli', 'medu-vada', 'masala-dosa', 'plain-dosa', 'rava-dosa', 'paneer-tikka', 'gobi-manchurian', 'chicken-tikka', 'veg-biryani', 'chicken-biryani', 'paneer-butter-masala', 'dal-tadka', 'butter-naan', 'filter-coffee', 'masala-chai', 'lime-soda', 'gulab-jamun', 'kesari-bath']
for _code, _names in PREPARED_NAMES.items():
    for _key, _name in zip(PREPARED_ORDER, _names.split("|")):
        DISH_NAMES[_key][_code] = _name
# Extra spoken forms (menu aliases) in those languages.
DISH_ALIASES = {
    # Common alternative spellings: a translation or transcript using them still names the dish.
    "idli": ("ഇഡലി", "ഇഡ്ലി", "ఇడ్లి", "ఇడ్లీలు"),
    "filter-coffee": ("കാപ്പി", "കോഫി", "காபி", "காப்பி", "కాఫీ", "કોફી", "कॉफी", "কফি", "ਕੌਫੀ", "କଫି"),
    "masala-chai": ("ചായ", "டீ", "தேநீர்", "சாய்", "చాయ్", "టీ", "ચા", "चहा", "চা", "ਚਾਹ", "ଚା"),
    "medu-vada": ("വട", "ഉഴുന്ന് വട", "வடை", "உளுந்து வடை", "వడ", "గారె"),
    "plain-dosa": ("സാദാ ദോശ", "பிளைன் தோசை", "ప్లెయిన్ దోశ", "సాదా దోస"),
    # Telugu "దోస" (with స) is as common as the menu's "దోశ" (live dietary round, 2026-12-13: "మసాలా దోస" was asked
    # back as one of three "masala" dishes). Only the full two-word names: a bare "దోస" is not added, because it is
    # also the start of "దోసకాయ" (cucumber) and dish words match as prefixes (dishes_in).
    "masala-dosa": ("మసాలా దోస",),
    "rava-dosa": ("రవ్వ దోస",),
    "kesari-bath": ("കേസരി ബാത്ത്", "கேசரி பாத்", "కేసరి"),
    "lime-soda": ("ലൈം സോഡ", "லைம் சோடா", "లైమ్ సోడా"),
}
CATEGORY_NAMES = {
    "breakfast": {"ml-IN": "പ്രഭാതഭക്ഷണം", "ta-IN": "காலை உணவு", "te-IN": "అల్పాహారం"},
    "starters": {"ml-IN": "സ്റ്റാർട്ടറുകൾ", "ta-IN": "ஸ்டார்ட்டர்ஸ்", "te-IN": "స్టార్టర్స్"},
    "mains": {"ml-IN": "പ്രധാന വിഭവങ്ങൾ", "ta-IN": "முதன்மை உணவு", "te-IN": "ప్రధాన వంటకాలు"},
    "beverages": {"ml-IN": "പാനീയങ്ങൾ", "ta-IN": "பானங்கள்", "te-IN": "పానీయాలు"},
    "desserts": {"ml-IN": "മധുരപലഹാരങ്ങൾ", "ta-IN": "இனிப்புகள்", "te-IN": "తీపి వంటకాలు"},
}

# Number words 1-10 (and adjectival forms) beyond English, for checking that a translation kept every quantity.
NUMBER_WORDS = {
    "en-IN": "one two three four five six seven eight nine ten",
    "hi-IN": "एक दो तीन चार पाँच छह सात आठ नौ दस",
    "hi-Latn": "ek do teen char paanch chhe saat aath nau das",
    "kn-IN": "ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಹತ್ತು",
    "kn-Latn": "ondu eradu mooru naalku aidu aaru elu entu ombattu hattu",
    "ml-IN": "ഒന്ന് രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒൻപത് പത്ത്",
    "ml-Latn": "onnu randu moonnu naalu anchu aaru ezhu ettu onpathu pathu",
    "ta-IN": "ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து",
    "ta-Latn": "onnu rendu moonu naalu anju aaru ezhu ettu onbathu pathu",
    "te-IN": "ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది",
    "te-Latn": "okati rendu moodu naalugu aidu aaru edu enimidi tommidi padi",
    "gu-IN": "એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ દસ",
    "mr-IN": "एक दोन तीन चार पाच सहा सात आठ नऊ दहा",
    "bn-IN": "এক দুই তিন চার পাঁচ ছয় সাত আট নয় দশ",
    "pa-IN": "ਇੱਕ ਦੋ ਤਿੰਨ ਚਾਰ ਪੰਜ ਛੇ ਸੱਤ ਅੱਠ ਨੌਂ ਦਸ",
    "od-IN": "ଏକ ଦୁଇ ତିନି ଚାରି ପାଞ୍ଚ ଛଅ ସାତ ଆଠ ନଅ ଦଶ",
}
EXTRA_NUMBERS = {"ഒരു": 1, "രണ്ടു": 2, "ஒரு": 1, "ரெண்டு": 2, "ஒண்ணு": 1, "மூணு": 3, "நாலு": 4, "அஞ்சு": 5, "ఒక": 1, "ఒక్క": 1, "couple": 2, "pair": 2,
                 "একটা": 1, "একটি": 1, "দুটো": 2, "দুটি": 2, "তিনটে": 3, "ଗୋଟିଏ": 1, "ଦୁଇଟି": 2, "ਦੋਂ": 2, "બેઉ": 2}
NUMBERS = {**{word: index + 1 for words in NUMBER_WORDS.values() for index, word in enumerate(words.split())},
           **EXTRA_NUMBERS}
# The Latin "do" is far more often the English verb; only count it as two when Hindi is otherwise in play.
AMBIGUOUS_NUMBERS = {"do", "aaru", "ettu"}

NEGATORS = set("""no not never without don't dont don't nothing none nahi nahin mat नहीं मत ना ಬೇಡ ಇಲ್ಲ ಅಲ್ಲ beda illa
    alla ಇಲ್ಲದೆ bina बिना ഇല്ലാതെ illathe இல்லாமல் illamal లేకుండా lekunda
    નથી નહીં ના વગર नको नाही शिवाय না নয় ছাড়া ਨਹੀਂ ਨਾ ਬਿਨਾਂ ନାହିଁ ନା ବିନା
    വേണ്ട ഇല്ല അല്ല venda vendaa வேண்டாம் இல்லை அல்ல vendam illai వద్దు లేదు కాదు vaddu ledu kaadu""".split())
# Words that only appear when a preparation is asked for (spice, sugar, onion), in any registry language.
PREPARATION_CUES = set("""spicy spice spicier mild chilli chili hot sugar sugarless onion teekha tikha mirch cheeni
    chini shakkar pyaz pyaaz तीखा मिर्च चीनी शक्कर प्याज़ प्याज khara kaara ಖಾರ ಸಕ್ಕರೆ ಈರುಳ್ಳಿ sakkare eerulli
    എരിവ് പഞ്ചസാര ഉള്ളി സവാള eriv panchasara ulli காரம் சர்க்கரை சீனி வெங்காயம் kaaram sakkarai seeni vengayam
    కారం చక్కెర ఉల్లి ఉల్లిపాయ karam chakkera ulli ખાંડ તીખું ડુંગળી साखर तिखट कांदा চিনি ঝাল পেঁয়াজ ਖੰਡ ਤਿੱਖਾ
    ਮਿਰਚ ਪਿਆਜ਼ ଚିନି ରାଗ ପିଆଜ salt salted salty namak नमक नमकीन ಉಪ್ಪು chutney chatni चटनी ಚಟ್ನಿ""".split())

# Cancelling a placed order, in every registry language: a cancel word and an order word (any inflection) in the same
# turn, no dish named and no negation ("don't cancel"). Used by understanding.classify and, for cloud-assisted
# languages, to corroborate a hosted reading from the customer's own words (a model alone never cancels).
CANCEL_WORDS = tuple("""cancel cancell कैंसल कैंसिल कैन्सल रद्द ರದ್ದು ಕ್ಯಾನ್ಸಲ್ ക്യാൻസൽ ക്യാന്‍സല്‍ റദ്ദ ரத்து கேன்சல் கேன்ஸல்
    రద్దు క్యాన్సిల్ క్యాన్సల్ રદ કેન્સલ कॅन्सल বাতিল ক্যানসেল ক্যান্সেল ਰੱਦ ਕੈਂਸਲ ବାତିଲ କ୍ୟାନସଲ""".split())
ORDER_WORDS = tuple("""order orders ऑर्डर आर्डर ಆರ್ಡರ್ ഓർഡർ ஆர்டர் ఆర్డర్ ઓર્ડર অর্ডার ਆਰਡਰ ଅର୍ଡର""".split())
CANCEL_NEGATED = re.compile(r"(?:^| )(?:don'?t|don ?t|do not|not|never|mat|मत|न|ना|नको|नका|नहीं|ಬೇಡ|വേണ്ട|வேண்டாம்|వద్దు"
                            r"|ના|ન|નહીં|না|ਨਾ|ਨਹੀਂ|ନା|ନାହିଁ)(?= |$)"
                            # Negation fused onto the verb: Telugu "చేయవద్దు", Kannada "ಮಾಡಬೇಡಿ", Malayalam
                            # "ചെയ്യേണ്ട", Tamil "செய்யாதீர்கள்" / "செய்யாதே" (Round 5: "ఆర్డర్ రద్దు చేయవద్దు" cancelled).
                            r"|(?:వద్దు|ವದ್ದು|ಬೇಡ|ಬೇಡಿ|ವೇಡ|വേണ്ട|ബേണ്ട|േണ്ട|வேண்டாம்|ாதீர்கள்|ாதீங்க|ாதே)(?= |$)")


def cancel_order_words(text):
    """Does ``text`` ask to cancel the order itself (not a dish, not "don't cancel")?"""
    tokens = fold(text).split()
    stem = lambda word: word if word.isascii() else word[:max(2, len(word) - 1)]
    said = lambda words: any(t == w or (not w.isascii() and t.startswith(stem(w))) or (w.isascii() and t == w)
                             for t in tokens for w in words)
    return said(CANCEL_WORDS) and said(ORDER_WORDS) and not CANCEL_NEGATED.search(" ".join(tokens))


# Words that take a dish OFF the order, by language (Round 5). A model reading "କଫି ବାଦ ଦିଅନ୍ତୁ ଆଉ ... ଯୋଗ କରନ୍ତୁ" (remove
# the coffee and add ...) once proposed ADDING a coffee; the clause naming the coffee carries one of these, so that add
# is read back instead of made. Prefix matches, because the verbs inflect. English/Hindi/Kannada also use
# VOCABULARY["remove"]. Native entries need native review.
REMOVAL_WORDS = {
    "en-IN": "remove|removed|drop|cancel|exclude|excluded|skip|take off|take out|leave out|take away",
    "hi-IN": "हटा|हटाओ|हटाइए|निकाल|निकालो|कैंसल|hata|nikal",
    "kn-IN": "ತೆಗೆ|ತೆಗೆದು|ಬೇಡ|ಕ್ಯಾನ್ಸಲ್",
    "ml-IN": "മാറ്റ|ഒഴിവാക്ക|നീക്ക|വേണ്ട|കളയ",
    "ta-IN": "எடுத்து விடு|எடுத்துவிடு|எடுத்துடு|எடுத்துரு|நீக்க|நீக்கு|வேண்டாம்|கழி",
    "te-IN": "తీసే|తీసివే|తొలగి|వద్దు",
    "gu-IN": "કાઢ|હટાવ|કેન્સલ|નથી જોઈ|ના જોઈ",
    "mr-IN": "काढ|हटव|नको|रद्द",
    "bn-IN": "বাদ|সরা|সরিয়ে|চাই না|লাগবে না",
    "pa-IN": "ਹਟਾ|ਕੱਢ|ਨਹੀਂ ਚਾਹੀਦ|ਰੱਦ",
    "od-IN": "ବାଦ|ହଟା|କାଢ଼|ନାହିଁ|ଦରକାର ନାହିଁ",
}
_REMOVAL = sorted({fold_word for words in REMOVAL_WORDS.values() for fold_word in words.split("|")}, key=len,
                  reverse=True)


def removal_words(text):
    """Does ``text`` (one clause) say to take something off, in any language?"""
    padded = " " + fold(text) + " "
    return any((" " + word + " " in padded) if word.isascii() else (" " + word in padded) for word in _REMOVAL)


# Marathi and Hindi share Devanagari. Words common in one and rare in the other decide a typed turn; the speech
# provider's language decides a spoken one. Only whole words count. Needs native review.
DEVANAGARI_MARKERS = {
    "mr-IN": frozenset("""आहे आहेत आणि हवी हवा हवे हवंय पाहिजे माझी माझा माझे माझ्या मला आम्हाला तुमची तुमचा तुमच्या
        नको द्या घ्या घाला टाका काढा काढून करा मध्ये काय झाले झालं होईल किती आणखी अजून""".split()),
    "hi-IN": frozenset("""है हैं और चाहिए मुझे मेरा मेरी मेरे हमें आपका आपकी दो दीजिए दें डालो हटाओ हटा निकालो
        करो करें करिए में क्या हुआ होगा कितना कितने""".split()),
}


def devanagari_language(text):
    """"mr-IN" when a Devanagari turn reads as Marathi, "hi-IN" when it reads as Hindi, None when it is unclear."""
    words = fold(text).split()
    marathi = sum(word in DEVANAGARI_MARKERS["mr-IN"] for word in words)
    hindi = sum(word in DEVANAGARI_MARKERS["hi-IN"] for word in words)
    return "mr-IN" if marathi > hindi else "hi-IN" if hindi > marathi else None


def fold(text):
    """Case-folded words. Punctuation and symbols become spaces by Unicode category, because a regex word class would also drop
    the vowel signs (combining marks) that Indic words are made of."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join("".join(" " if unicodedata.category(c)[0] in "PSZ" and c not in "'₹" else c
                            for c in text).split())


# Hindi "दो" is also the imperative "give" in compound verbs: "हटा दो" (remove it), "कर दो" (do it), "डाल दो" (put it
# in). After one of these verb stems it is never the number two ("कॉफ़ी हटा दो" is not "remove two coffees").
LIGHT_VERB_STEMS = frozenset("""दे कर हटा निकाल डाल रख जोड़ जोड बता भेज ला मंगा मँगा मंगवा बदल बना दिखा बढ़ा बढा घटा
    कम ज़्यादा ज्यादा de kar hata nikal nikaal daal dal rakh jod bata bhej la manga mangwa badal bana dikha badha ghata
    kam""".split())
LIGHT_VERB = frozenset({"दो", "do"})


def numbers_in(text, *, hindi=False, ones=False, inflected=False):
    """Quantities said in ``text`` (digits and number words in any registry language), sorted. 1 is excluded unless
    ``ones``; ``inflected`` also reads native number words with a suffix ("ഒന്നിൽ", in one)."""
    found = []
    tokens = fold(text).split()
    for index, token in enumerate(tokens):
        if token in LIGHT_VERB and index and (tokens[index - 1] in LIGHT_VERB_STEMS or (index == len(tokens) - 1 and found)):
            continue  # "हटा दो", "कर दो", or "दो डोसा दो" (give two dosas): a verb, not the number two.
        digits = re.match(r"(\d+)\D+$", token)
        if token.isdecimal():
            value = int(token)
        elif digits and not token[len(digits.group(1)):].isascii():
            value = int(digits.group(1))  # "2ଟି", "3টে": a digit with a native counting suffix.
        elif token in NUMBERS and (token not in AMBIGUOUS_NUMBERS or hindi):
            value = NUMBERS[token]
        elif inflected and not token.isascii():
            # A stem of at least three code points, else the whole word: Bengali "চাই" (want) and Punjabi "ਚਾਹੀਦੀ"
            # (needed) were read as four (চার, ਚਾਰ) from a two-letter stem (Round 5).
            stems = [w for w in NUMBERS if not w.isascii() and len(w) > 2
                     and token.startswith(w[:len(w) - 1] if len(w) > 3 else w)]
            if not stems:
                continue
            value = NUMBERS[max(stems, key=len)]
        else:
            continue
        if value > 1 or (ones and value == 1):
            found.append(value)
    return sorted(found)


def has_negation(text):
    tokens = fold(text).replace("n't", " not").split()
    return any(t in NEGATORS for t in tokens)


def has_preparation(text):
    tokens = fold(text).split()
    return any(any(t.startswith(cue) for cue in PREPARATION_CUES) for t in tokens)


def dishes_in(text, items):
    """Menu ids named in ``text`` in any language. Native-script names match as word prefixes, because Dravidian
    languages attach case endings to the noun (தோசையை, ദോശയും)."""
    tokens = [without_virama(t) for t in fold(text).split()]
    found = set()

    def native(t, w):
        if len(w) <= 2:
            return t == w  # Bengali "চা" (tea) must not match "চাই" (want).
        if len(w) == 3:
            # Punjabi "ਚਾਹ" (tea) inside "ਚਾਹੀਦੀ" (needed): a vowel sign after the name continues another word; a
            # case ending starts with a letter.
            return t == w or (t.startswith(w) and unicodedata.category(t[3])[0] != "M")
        return t.startswith(w[:len(w) - 1])

    from .understanding import code_mixed_aliases
    mixed = any(t.isascii() and t.isalpha() for t in tokens) and any(not t.isascii() for t in tokens)
    for key, item in items.items():
        aliases = item.get("aliases", [])
        if mixed:  # "chicken டிக்கா", "paneer బటర్ మసాలా": each word in its own script (understanding.code_mixed_aliases).
            aliases = [*aliases, *code_mixed_aliases(tuple(aliases))]
        for alias in aliases:
            words = [without_virama(w) for w in fold(alias).split()]
            if not words:
                continue
            for start in range(len(tokens) - len(words) + 1):
                window = tokens[start:start + len(words)]
                # Latin words match whole (or plural); native words as prefixes, for case endings.
                if all((t in {w, w + "s", w + "es"}) if w.isascii() else native(t, w)
                       for t, w in zip(window, words)):
                    found.add(key)
                    break
    # A longer name beats a shorter one inside it ("masala dosa" over a bare "dosa" alias).
    return found


# A bare "yes" / "no" in each cloud-assisted language. Short answers to DineFlow's own questions ("clear the whole
# cart?") were sometimes returned untranslated by the hosted model ("हो" as "हो"), so the question went unanswered
# (Round 5). The whole utterance must be one of these. Native review pending.
BARE_ANSWERS = {
    "yes": {"ml-IN": "അതെ|ശരി|ഉവ്വ്|ഓക്കെ", "ta-IN": "ஆம்|ஆமா|ஆமாம்|சரி", "te-IN": "అవును|సరే|ఓకే",
            "gu-IN": "હા|હાં|બરાબર|હા જી", "mr-IN": "हो|होय|हो ना|ठीक आहे|चालेल", "bn-IN": "হ্যাঁ|হ্যা|ঠিক আছে|আচ্ছা",
            "pa-IN": "ਹਾਂ|ਹਾਂ ਜੀ|ਠੀਕ ਹੈ", "od-IN": "ହଁ|ହଉ|ଠିକ ଅଛି|ହଁ ଠିକ"},
    "no": {"ml-IN": "വേണ്ട|ഇല്ല", "ta-IN": "இல்லை|வேண்டாம்", "te-IN": "వద్దు|లేదు", "gu-IN": "ના|નહીં|ના જી",
           "mr-IN": "नाही|नको", "bn-IN": "না|নাহ|দরকার নেই", "pa-IN": "ਨਹੀਂ|ਨਾ|ਨਹੀਂ ਜੀ", "od-IN": "ନା|ନାହିଁ|ଦରକାର ନାହିଁ"},
}


def bare_answer(text, language):
    """"yes" / "no" when the whole utterance is just that in ``language``; otherwise None."""
    said = fold(text)
    for answer, table in BARE_ANSWERS.items():
        if said in {fold(word) for word in table.get(language, "").split("|") if word}:
            return answer
    return None


def without_virama(word):
    """"ଇଡ୍ଲି" and "ଇଡଲି" are the same dish: speech recognisers and menus disagree on the vowel-killing mark."""
    return "".join(c for c in word if unicodedata.combining(c) != 9)


# Language-neutral turns (docs/REAL_WORLD_VOICE.md, "Conversation language"). A short answer made only of dish names,
# numbers and yes/no ("Masala dosa", "two", "yes") carries no reliable evidence of a language: speech recognition in
# automatic mode wrote "Masala dosa." in Gujarati and Kannada script after an English question (3050 microphone test,
# 2026-12-12) and the reply switched language. Such a turn keeps the conversation's active language. Latin fillers and
# yes/no words are code-mixing; a yes/no or number word in another script is evidence for that script's language.
NEUTRAL_FILLERS = frozenset("please pls plz ji just only the a an and also sir madam thanks thank you".split())
YES_NO = {
    "yes": frozenset(without_virama(w) for w in (*"yes yeah yep yup sure ok okay haan haa han ha houdu ಹೌದು ಹೂಂ हाँ हां हा जी".split(),
                     *(fold(w) for table in BARE_ANSWERS["yes"].values() for w in table.split("|") if " " not in w))),
    "no": frozenset(without_virama(w) for w in (*"no nope nahi nahin beda illa नहीं ना ಬೇಡ ಇಲ್ಲ".split(),
                    *(fold(w) for table in BARE_ANSWERS["no"].values() for w in table.split("|") if " " not in w))),
}
_NUMBERS_BARE = {without_virama(word): value for word, value in NUMBERS.items()}
NEUTRAL_LIMIT = 6  # Words. A longer turn is a sentence, and its own words decide its language.


def _native_word_match(t, w):
    """dishes_in's rule for a native-script name word ``w`` heard as token ``t`` (case endings allowed)."""
    if len(w) <= 2:
        return t == w
    if len(w) == 3:
        return t == w or (t.startswith(w) and unicodedata.category(t[3])[0] != "M")
    return t.startswith(w[:len(w) - 1])


def _word_match(t, w):
    return (t in {w, w + "s", w + "es"}) if w.isascii() else _native_word_match(t, w)


# Brahmic Unicode blocks share one layout (ISCII order), so a letter's offset in its block names the same sound in
# Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada and Malayalam. A consonant skeleton with
# voicing, aspiration and dental/retroflex folded lets "મસાલા દોસા" (Gujarati), "ಮಸಾಲ ದೋಸೆ" and "masala dosa" meet.
# Fallback only (neutral_reading), for whole menu names; never used to read an instruction.
_BRAHMIC_BLOCKS = (0x900, 0x980, 0xA00, 0xA80, 0xB00, 0xB80, 0xC00, 0xC80, 0xD00)
_OFFSET_SOUND = {**{o: "k" for o in (0x15, 0x16, 0x17, 0x18, 0x58, 0x59, 0x5A)}, 0x19: "n",
                 **{o: "s" for o in (0x1A, 0x1B, 0x36, 0x37, 0x38)}, **{o: "j" for o in (0x1C, 0x1D, 0x5B)}, 0x1E: "n",
                 **{o: "t" for o in (0x1F, 0x20, 0x21, 0x22, 0x24, 0x25, 0x26, 0x27, 0x5C, 0x5D)},
                 **{o: "n" for o in (0x23, 0x28, 0x29)}, **{o: "p" for o in (0x2A, 0x2B, 0x2C, 0x2D, 0x5E)},
                 0x2E: "m", 0x2F: "y", 0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l", 0x35: "v", 0x5F: "y"}
_LATIN_SOUND = (("ch", "s"), ("sh", "s"), ("th", "t"), ("dh", "t"), ("ph", "p"), ("bh", "p"), ("kh", "k"), ("gh", "k"),
                ("jh", "j"), ("x", "ks"), ("q", "k"), ("c", "k"), ("d", "t"), ("g", "k"), ("b", "p"), ("f", "p"),
                ("w", "v"), ("z", "j"))


def skeleton(word):
    """The consonant skeleton of one word in Latin or any Brahmic script ("masala" / "मसाला" / "ಮಸಾಲೆ" -> "msl")."""
    out = []
    if word.isascii():
        text = word.lower()
        for a, b in _LATIN_SOUND:
            text = text.replace(a, b)
        out = [c for c in text if c.isalpha() and c not in "aeiouh"]
    else:
        for c in word:
            point = ord(c)
            block = next((b for b in _BRAHMIC_BLOCKS if b <= point < b + 0x80), None)
            sound = _OFFSET_SOUND.get(point - block) if block is not None else None
            if sound:
                out.append(sound)
    collapsed = [c for i, c in enumerate(out) if not i or c != out[i - 1]]  # "coffee" ~ "कॉफ़ी" ~ "ಕಾಫಿ": "kp".
    return "".join(collapsed)


def _in_script(token, language):
    from .languages import REGISTRY
    ranges = REGISTRY[language].scripts if language in REGISTRY else ()
    letters = [c for c in token if c.isalpha()]
    return bool(letters) and all(any(low <= ord(c) <= high for low, high in ranges) for c in letters)


def _skeleton_name(window, parts):
    """Every word of a menu name heard with the same consonants; at least three consonants in all, so a short name
    ("tea") never matches by sound alone."""
    sounds = [skeleton(t) for t in window]
    return (all(s and s == skeleton(w) for s, w in zip(sounds, parts)) and len("".join(sounds)) >= 3
            and not all(t.isascii() for t in window))


def neutral_reading(text, items, active):
    """A language-neutral reading of ``text`` for a conversation whose active language is ``active``, or None.

    Every word must be a menu dish word (any script, prefix-tolerant as in dishes_in), a number, yes/no, or a Latin
    filler; at most NEUTRAL_LIMIT words and at least one dish, number or yes/no. A number or yes/no word written in a
    script other than Latin or the active language's is evidence of that language, so the turn is not neutral
    ("दो मसाला डोसा" after Tamil still switches to Hindi). Returns {"canonical": English words ("2 Masala Dosa",
    "dosa", "yes"), "foreign": whether any word is in another script, "dishes": dish ids named in full}."""
    from .understanding import code_mixed_aliases
    raw = fold(text).split()
    if not raw or len(raw) > NEUTRAL_LIMIT:
        return None
    tokens = [without_virama(t) for t in raw]
    own = lambda t: t.isascii() or _in_script(t, active)  # noqa: E731
    mixed = any(t.isascii() and t.isalpha() for t in tokens) and any(not t.isascii() for t in tokens)
    names, words = [], {}
    for key, item in items.items():
        aliases = list(item.get("aliases", [])) + list(item.get("names", {}).values())
        if mixed:
            aliases += list(code_mixed_aliases(tuple(item.get("aliases", []))))
        for alias in dict.fromkeys(aliases):
            parts = [without_virama(w) for w in fold(alias).split()]
            if parts:
                names.append((parts, key))
            for part in parts:
                if len(part) >= 3 and not part.isdecimal():
                    words.setdefault(part, set()).add(key)
    names.sort(key=lambda entry: -len(entry[0]))  # A longer name beats a shorter one inside it.
    english = lambda key: items[key]["names"].get("en-IN") or key  # noqa: E731
    canonical, dishes, meaningful, foreign, index = [], [], False, False, 0
    while index < len(tokens):
        token = tokens[index]
        foreign = foreign or not own(token)
        match = next(((len(parts), key) for parts, key in names if index + len(parts) <= len(tokens)
                      and all(_word_match(t, w) for t, w in zip(tokens[index:index + len(parts)], parts))
                      and (len(parts) > 1 or len(parts[0]) >= 3)), None)
        if match:
            length, found = match
            foreign = foreign or any(not own(t) for t in tokens[index:index + length])
            canonical.append(english(found))
            dishes.append(found)
            meaningful, index = True, index + length
            continue
        if token.isdecimal() or (token in _NUMBERS_BARE and not (token.isascii() and token in AMBIGUOUS_NUMBERS)):
            if not own(token):
                return None  # "दो" in an English conversation: a Hindi word, evidence of Hindi.
            canonical.append(token if token.isdecimal() else str(_NUMBERS_BARE[token]))
            meaningful, index = True, index + 1
            continue
        answer = next((a for a, table in YES_NO.items() if token in table), None)
        if answer:
            if not own(token):
                return None
            canonical.append(answer)
            meaningful, index = True, index + 1
            continue
        if token.isascii() and token in NEUTRAL_FILLERS:
            index += 1
            continue
        match = next(((len(parts), key) for parts, key in names if index + len(parts) <= len(tokens)
                      and _skeleton_name(tokens[index:index + len(parts)], parts)), None)
        if match:  # "મસાલા દોસા": no alias in this spelling or script, the same consonants as "masala dosa".
            length, found = match
            foreign = foreign or any(not own(t) for t in tokens[index:index + length])
            canonical.append(english(found))
            dishes.append(found)
            meaningful, index = True, index + length
            continue
        owners = {key for word, keys in words.items() if _word_match(token, word) for key in keys}
        if not owners and not token.isascii() and len(skeleton(token)) >= 2:
            owners = {key for word, keys in words.items() if skeleton(word) == skeleton(token) for key in keys}
        if not owners:
            return None  # A word that is not a dish, number or yes/no: the sentence's own language decides.
        if len(owners) == 1:
            key = next(iter(owners))
            canonical.append(english(key))  # "Rava" answering "which dosa?".
            dishes.append(key)
        else:
            common = set.intersection(*({w for w in fold(english(k)).split() if len(w) >= 3} for k in owners))
            if not common:
                return None
            # The shared English word ("dosa" for ದೋಸೆ): still generic, the conversation asks which one.
            canonical.append(min(common, key=lambda w: fold(english(sorted(owners)[0])).split().index(w)))
        meaningful, index = True, index + 1
    if not meaningful:
        return None
    return {"canonical": " ".join(canonical), "foreign": foreign, "dishes": list(dict.fromkeys(dishes))}


def localized_name(item, language):
    return item["names"].get(language) or DISH_NAMES.get(item["id"], {}).get(language) or item["names"]["en-IN"]


# On-screen review buttons and spoken commands, by language. The customer page sends the button's label as the turn
# text (frontend/src/i18n.ts "confirm", "reviewCommand", "cancelCommand" -- kept identical, tests/test_screen_commands.py),
# so each label maps back to the English command the transaction engine reads. Hindi and Kannada labels are understood
# natively; these rows are the cloud-assisted languages. Replies that quote a command use the same words, so what the
# customer hears matches the button they see. Written for Round 5; native-speaker review pending (docs/MULTILINGUAL.md).
SCREEN_LABELS = {
    "Yes, confirm": {
        "ml-IN": "അതെ, സ്ഥിരീകരിക്കുക", "ta-IN": "ஆம், உறுதிப்படுத்து", "te-IN": "అవును, నిర్ధారించండి",
        "gu-IN": "હા, પુષ્ટિ કરો", "mr-IN": "हो, पुष्टी करा", "bn-IN": "হ্যাঁ, নিশ্চিত করুন", "pa-IN": "ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ",
        "od-IN": "ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ",
    },
    "Confirm my order": {
        "ml-IN": "എന്റെ ഓർഡർ സ്ഥിരീകരിക്കുക", "ta-IN": "என் ஆர்டரை உறுதிப்படுத்து", "te-IN": "నా ఆర్డర్ నిర్ధారించండి",
        "gu-IN": "મારો ઓર્ડર પુષ્ટિ કરો", "mr-IN": "माझी ऑर्डर पुष्टी करा", "bn-IN": "আমার অর্ডার নিশ্চিত করুন",
        "pa-IN": "ਮੇਰਾ ਆਰਡਰ ਪੁਸ਼ਟੀ ਕਰੋ", "od-IN": "ମୋ ଅର୍ଡର ନିଶ୍ଚିତ କରନ୍ତୁ",
    },
    "Cancel confirmation": {
        "ml-IN": "സ്ഥിരീകരണം റദ്ദാക്കുക", "ta-IN": "உறுதிப்படுத்தலை ரத்து செய்", "te-IN": "నిర్ధారణ రద్దు చేయండి",
        "gu-IN": "પુષ્ટિ રદ કરો", "mr-IN": "पुष्टी रद्द करा", "bn-IN": "নিশ্চিতকরণ বাতিল করুন", "pa-IN": "ਪੁਸ਼ਟੀ ਰੱਦ ਕਰੋ",
        "od-IN": "ନିଶ୍ଚିତକରଣ ବାତିଲ କରନ୍ତୁ",
    },
    # Spoken only (quoted in the order-placed reply); each is recognised by cancel_order_words.
    "cancel my order": {
        "ml-IN": "എന്റെ ഓർഡർ റദ്ദാക്കൂ", "ta-IN": "என் ஆர்டரை ரத்து செய்", "te-IN": "నా ఆర్డర్ రద్దు చేయండి",
        "gu-IN": "મારો ઓર્ડર રદ કરો", "mr-IN": "माझी ऑर्डर रद्द करा", "bn-IN": "আমার অর্ডার বাতিল করুন",
        "pa-IN": "ਮੇਰਾ ਆਰਡਰ ਰੱਦ ਕਰੋ", "od-IN": "ମୋ ଅର୍ଡର ବାତିଲ କରନ୍ତୁ",
    },
}
BUTTON_COMMANDS = ("Yes, confirm", "Confirm my order", "Cancel confirmation")


def screen_label(command, language):
    """The words the customer sees (and may say) for ``command`` in ``language``; English when there is no row."""
    return SCREEN_LABELS.get(command, {}).get(language, command)


def quoted_commands(text, language):
    """Replace quoted English command labels in a localized reply with the customer's own button / command words."""
    for command, labels in SCREEN_LABELS.items():
        if language in labels:
            text = re.sub(r"([“\"'‘])" + re.escape(command) + r"([”\"'’])", lambda m: m.group(1) + labels[language] + m.group(2),
                          text, flags=re.I)
    return text


# --------------------------------------------------------------------------------------------------------------------
# Dietary facts in cloud-assisted replies (docs/DIETARY_INTELLIGENCE.md, "Multilingual acknowledgements").
# A translated reply must keep every allergen and restriction it names, the allergy itself, the demonstration-estimate
# disclosure and the calorie and gram units (diet_localize.problem). The first spelling of each entry is the one the
# glossary gives the model and the templates use. Written for the dietary round (2026-12-13); like the other
# Malayalam/Tamil/Telugu and prepared-language entries they need native-speaker review.
# --------------------------------------------------------------------------------------------------------------------
DIET_LANGS = ("ml-IN", "ta-IN", "te-IN", "gu-IN", "mr-IN", "bn-IN", "pa-IN", "od-IN")


def _terms(*rows):
    return {code: tuple(row.split("|")) for code, row in zip(DIET_LANGS, rows)}


# Allergens and restrictions: material facts, so the rendering itself must name them (not only its back-translation).
DIET_TERMS = {
    "peanut": _terms("നിലക്കടല|കപ്പലണ്ടി|പീനട്ട്", "வேர்க்கடலை|நிலக்கடலை|பீனட்", "వేరుశెనగ|వేరుశనగ|పల్లీ|పల్లి|పీనట్",
                     "મગફળી|સીંગદાણ|પીનટ", "शेंगदाणे|शेंगदाण|पीनट", "চিনাবাদাম|পিনাট", "ਮੂੰਗਫਲੀ|ਪੀਨਟ", "ଚିନାବାଦାମ|ପିନଟ"),
    "cashew": _terms("കശുവണ്ടി|അണ്ടിപ്പരിപ്പ്|കാഷ്യൂ", "முந்திரி|கேஷ்யூ", "జీడిపప్పు|జీడి|కాజు", "કાજુ", "काजू",
                     "কাজু", "ਕਾਜੂ", "କାଜୁ"),
    "tree nut": _terms("നട്സ്|അണ്ടിപ്പരിപ്പ്|പരിപ്പ്", "கொட்டை|நட்ஸ்|பருப்பு", "గింజలు|గింజ|నట్స్|డ్రై ఫ్రూట్", "સૂકો મેવો|મેવા|નટ્સ",
                       "सुकामेवा|सुका मेवा|नट्स", "বাদাম|নাট", "ਸੁੱਕੇ ਮੇਵੇ|ਮੇਵੇ|ਨਟਸ", "ବାଦାମ|ନଟ୍ସ|ଶୁଖିଲା ଫଳ"),
    "milk": _terms("പാൽ|ഡയറി", "பால்|டெய்ரி", "పాలు|పాల|డెయిరీ", "દૂધ|ડેરી", "दूध|डेअरी", "দুধ|ডেয়ারি", "ਦੁੱਧ|ਡੇਅਰੀ",
                   "କ୍ଷୀର|ଦୁଧ|ଡେରି"),
    "lactose": _terms("ലാക്ടോസ്|പാൽ", "லாக்டோஸ்|பால்", "లాక్టోస్|పాల", "લેક્ટોઝ|દૂધ", "लॅक्टोज|लैक्टोज|दूध",
                      "ল্যাকটোজ|ল্যাক্টোজ|দুধ", "ਲੈਕਟੋਜ਼|ਲੈਕਟੋਜ|ਦੁੱਧ", "ଲାକ୍ଟୋଜ|କ୍ଷୀର|ଦୁଧ"),
    "gluten": _terms("ഗ്ലൂട്ടൻ|ഗ്ലൂട്ടെൻ|ഗോതമ്പ്", "குளூட்டன்|க்ளூட்டன்|குளுட்டன்|கோதுமை", "గ్లూటెన్|గోధుమ",
                     "ગ્લુટેન|ઘઉં", "ग्लुटेन|ग्लूटेन|गहू", "গ্লুটেন|গম", "ਗਲੂਟਨ|ਗਲੂਟੇਨ|ਕਣਕ", "ଗ୍ଲୁଟେନ|ଗହମ"),
    "egg": _terms("മുട്ട", "முட்டை", "గుడ్డు|గుడ్ల|ఎగ్", "ઈંડા|ઈંડ|ઇંડ", "अंडी|अंडे|अंड", "ডিম", "ਅੰਡਾ|ਅੰਡੇ|ਅੰਡ", "ଅଣ୍ଡା"),
    "sesame": _terms("എള്ള്|എള്ളെണ്ണ", "எள்", "నువ్వు|నువ్వుల", "તલ", "तीळ", "তিল", "ਤਿਲ", "ରାଶି"),
    "soy": _terms("സോയ", "சோயா", "సోయా", "સોયા", "सोया", "সয়া|সোয়া", "ਸੋਇਆ|ਸੋਯਾ", "ସୋୟା"),
    "mustard": _terms("കടുക്", "கடுகு", "ఆవాలు|ఆవ", "રાઈ", "मोहरी", "সরষে|সর্ষে", "ਸਰ੍ਹੋਂ|ਸਰੋਂ", "ସୋରିଷ"),
    "coconut": _terms("തേങ്ങ|നാളികേര", "தேங்காய்", "కొబ్బరి", "નાળિયેર|નારિયેળ", "नारळ", "নারকেল|নারিকেল", "ਨਾਰੀਅਲ",
                      "ନଡ଼ିଆ"),
    "Jain": _terms("ജൈന", "ஜெயின்|ஜைன", "జైన", "જૈન", "जैन", "জৈন", "ਜੈਨ", "ଜୈନ"),
    "vegan": _terms("വീഗൻ|വീഗന്", "வீகன்|வீகன", "వీగన్", "વીગન|વેગન", "वीगन|व्हेगन", "ভেগান", "ਵੀਗਨ", "ଭେଗାନ"),
    "vegetarian": _terms("വെജിറ്റേറിയൻ|സസ്യാഹാര|വെജ്", "சைவம்|சைவ|வெஜிடேரியன்|வெஜ்", "శాకాహారం|శాకాహార|వెజిటేరియన్|వెజ్",
                         "શાકાહારી|શાકાહાર|વેજ", "शाकाहारी|व्हेज", "নিরামিষ|ভেজ", "ਸ਼ਾਕਾਹਾਰੀ|ਵੈਜ", "ନିରାମିଷ|ଭେଜ"),
}
DIET_MARKERS = {
    "allergy": _terms("അലർജി|അലര്‍ജി", "ஒவ்வாமை|அலர்ஜி", "అలర్జీ|అలెర్జీ|అలర్జి", "એલર્જી", "ॲलर्जी|अ‍ॅलर्जी|एलर्जी|अलर्जी",
                      "অ্যালার্জি|এলার্জি|অ্যালার্জী", "ਐਲਰਜੀ|ਅਲਰਜੀ", "ଆଲର୍ଜି|ଆଲର୍ଜୀ|ଏଲର୍ଜି"),
    # "Demonstration estimate": the live Tamil rendering "வெறும் கணக்குக்காக" (just for calculation) lost it.
    "demo": _terms("ഡെമോ|ഏകദേശ|എസ്റ്റിമേറ്റ്|പ്രദർശന", "டெமோ|தோராய|மதிப்பீடு", "డెమో|అంచనా", "ડેમો|અંદાજ",
                   "डेमो|अंदाज", "ডেমো|আনুমানিক", "ਡੈਮੋ|ਅੰਦਾਜ਼|ਅਨੁਮਾਨ", "ଡେମୋ|ଆନୁମାନିକ|ଅନୁମାନ"),
    "kcal": _terms("കലോറി", "கலோரி", "కేలరీ|క్యాలరీ|కేలొరీ", "કેલરી|કૅલરી", "कॅलरी|कैलोरी|कॅलोरी", "ক্যালোরি|ক্যালরি",
                   "ਕੈਲੋਰੀ|ਕੈਲਰੀ", "କ୍ୟାଲୋରୀ|କ୍ୟାଲୋରି|କ୍ୟାଲରି"),
    "gram": _terms("ഗ്രാം", "கிராம்", "గ్రాము|గ్రా", "ગ્રામ", "ग्रॅम|ग्राम", "গ্রাম", "ਗ੍ਰਾਮ", "ଗ୍ରାମ"),
}
# What the model is told to write for the disclosure (Advisor.localize glossary).
DIET_GLOSSARY = {
    "demonstration estimates": _terms("ഡെമോ ആവശ്യത്തിനുള്ള ഏകദേശ കണക്കുകൾ", "டெமோவுக்கான தோராய மதிப்பீடுகள்",
                                      "డెమో అంచనాలు", "ડેમો માટેના અંદાજિત આંકડા", "डेमोसाठीचे अंदाजे आकडे",
                                      "ডেমোর জন্য আনুমানিক হিসাব", "ਡੈਮੋ ਲਈ ਅੰਦਾਜ਼ਨ ਅੰਕੜੇ", "ଡେମୋ ପାଇଁ ଆନୁମାନିକ ହିସାବ"),
    "demonstration data": _terms("ഡെമോ വിവരം", "டெமோ தகவல்", "డెమో సమాచారం", "ડેમો માહિતી", "डेमो माहिती",
                                 "ডেমো তথ্য", "ਡੈਮੋ ਜਾਣਕਾਰੀ", "ଡେମୋ ତଥ୍ୟ"),
    "allergy": {code: words[0] for code, words in DIET_MARKERS["allergy"].items()},
}
DIET_GLOSSARY = {phrase: {code: words if isinstance(words, str) else words[0] for code, words in table.items()}
                 for phrase, table in DIET_GLOSSARY.items()}

# Allergy acknowledgements and disclosures, hand-written per language. A reply made only of these sentences is spoken
# from them directly, with no model call (diet_localize.template): the allergen can never be dropped by a rewording.
# Placeholders as in language.MESSAGES; {subject} is replaced by the first DIET_TERMS spelling, {item}/{items} by the
# localized dish names.
DIET_TEMPLATES = {
    "ml-IN": {
        "d_noted_allergy": "ശ്രദ്ധിച്ചു: {subject} അലർജി. ഇത് രേഖപ്പെടുത്തും; {subject} അടങ്ങിയിരിക്കാൻ സാധ്യതയുള്ള ഏത് വിഭവവും അടുക്കള പരിശോധിക്കും.",
        "d_after_allergy": "{item} എന്ന വിഭവത്തിൽ {subject} അലർജി രേഖപ്പെടുത്തിയിട്ടുണ്ട്: തയ്യാറാക്കുന്നതിന് മുമ്പ് അടുക്കള ഇത് പരിശോധിക്കണം.",
        "d_after_allergy_ok": "നിങ്ങളുടെ {subject} അലർജി അടുക്കളയ്ക്കായി രേഖപ്പെടുത്തിയിട്ടുണ്ട്.",
        "d_review_allergy": "{items} തയ്യാറാക്കുന്നതിന് മുമ്പ് അടുക്കള നിങ്ങളുടെ അലർജി പരിശോധിക്കും.",
        "d_rec_allergy": "ഒരു വിഭവത്തിലും {subject} ഇല്ലെന്ന് എനിക്ക് ഉറപ്പ് നൽകാനാവില്ല; നിങ്ങൾ ഓർഡർ ചെയ്യുമ്പോൾ സ്റ്റാഫും അടുക്കളയും ഇത് പരിശോധിക്കും.",
        "d_verify_hint": "അലർജി ഉണ്ടെങ്കിൽ ദയവായി സ്റ്റാഫിനോട് ഉറപ്പാക്കുക; തയ്യാറാക്കുന്നതിന് മുമ്പ് അടുക്കളയും പരിശോധിക്കും.",
        "d_demo": "ഇവ ഡെമോ ആവശ്യത്തിനുള്ള ഏകദേശ കണക്കുകളാണ്; സ്റ്റാഫിന് ഉറപ്പാക്കാൻ കഴിയും.",
        "d_demo_facts": "ഇത് ഡെമോ വിവരമാണ്, അതിനാൽ ദയവായി സ്റ്റാഫിനോട് ഉറപ്പാക്കുക.",
    },
    "ta-IN": {
        "d_noted_allergy": "குறித்துக்கொண்டேன்: {subject} ஒவ்வாமை. இதைப் பதிவு செய்கிறேன்; {subject} இருக்கக்கூடிய எந்த உணவையும் சமையலறை சரிபார்க்கும்.",
        "d_after_allergy": "{item} உணவில் {subject} ஒவ்வாமை குறிக்கப்பட்டுள்ளது: தயாரிப்பதற்கு முன் சமையலறை இதைச் சரிபார்க்க வேண்டும்.",
        "d_after_allergy_ok": "உங்கள் {subject} ஒவ்வாமை சமையலறைக்காகப் பதிவு செய்யப்பட்டுள்ளது.",
        "d_review_allergy": "{items} தயாரிப்பதற்கு முன் சமையலறை உங்கள் ஒவ்வாமையைச் சரிபார்க்கும்.",
        "d_rec_allergy": "எந்த உணவிலும் {subject} இல்லை என்று என்னால் உறுதியளிக்க முடியாது; நீங்கள் ஆர்டர் செய்யும்போது ஊழியர்களும் சமையலறையும் இதைச் சரிபார்ப்பார்கள்.",
        "d_verify_hint": "ஒவ்வாமை இருந்தால் தயவுசெய்து ஊழியர்களிடம் உறுதிப்படுத்துங்கள்; தயாரிப்பதற்கு முன் சமையலறையும் சரிபார்க்கும்.",
        "d_demo": "இவை டெமோவுக்கான தோராய மதிப்பீடுகள்; ஊழியர்கள் உறுதிப்படுத்தலாம்.",
        "d_demo_facts": "இது டெமோ தகவல், எனவே தயவுசெய்து ஊழியர்களிடம் உறுதிப்படுத்துங்கள்.",
    },
    "te-IN": {
        "d_noted_allergy": "గమనించాను: {subject} అలర్జీ. దీన్ని నమోదు చేస్తాను; {subject} ఉండే అవకాశం ఉన్న ఏ వంటకాన్నైనా కిచెన్ సరిచూస్తుంది.",
        "d_after_allergy": "{item} పై {subject} అలర్జీ నమోదు చేశాం: తయారు చేసే ముందు కిచెన్ దీన్ని సరిచూడాలి.",
        "d_after_allergy_ok": "మీ {subject} అలర్జీని కిచెన్ కోసం నమోదు చేశాం.",
        "d_review_allergy": "{items} తయారు చేసే ముందు కిచెన్ మీ అలర్జీని సరిచూస్తుంది.",
        "d_rec_allergy": "ఏ వంటకంలోనూ {subject} లేదని నేను హామీ ఇవ్వలేను; మీరు ఆర్డర్ చేసినప్పుడు సిబ్బంది, కిచెన్ దీన్ని సరిచూస్తారు.",
        "d_verify_hint": "అలర్జీ ఉంటే దయచేసి సిబ్బందితో నిర్ధారించుకోండి; తయారు చేసే ముందు కిచెన్ కూడా సరిచూస్తుంది.",
        "d_demo": "ఇవి డెమో కోసం ఇచ్చిన అంచనాలు; సిబ్బంది నిర్ధారించగలరు.",
        "d_demo_facts": "ఇది డెమో సమాచారం, కాబట్టి దయచేసి సిబ్బందితో నిర్ధారించుకోండి.",
    },
    "gu-IN": {
        "d_noted_allergy": "નોંધ્યું: {subject} એલર્જી. હું તેને નોંધીશ, અને જેમાં {subject} હોઈ શકે તે દરેક વાનગી રસોડું તપાસશે.",
        "d_after_allergy": "{item} પર {subject} એલર્જી નોંધાયેલી છે: બનાવતાં પહેલાં રસોડાએ તેની તપાસ કરવી પડશે.",
        "d_after_allergy_ok": "તમારી {subject} એલર્જી રસોડા માટે નોંધાયેલી છે.",
        "d_review_allergy": "{items} બનાવતાં પહેલાં રસોડું તમારી એલર્જી તપાસશે.",
        "d_rec_allergy": "કોઈ પણ વાનગીમાં {subject} નથી એવી ખાતરી હું આપી શકતો નથી; તમે ઓર્ડર કરો ત્યારે સ્ટાફ અને રસોડું તેની તપાસ કરશે.",
        "d_verify_hint": "એલર્જી હોય તો કૃપા કરીને સ્ટાફ સાથે પુષ્ટિ કરો; બનાવતાં પહેલાં રસોડું પણ તપાસે છે.",
        "d_demo": "આ ડેમો માટેના અંદાજિત આંકડા છે; સ્ટાફ પુષ્ટિ કરી શકે છે.",
        "d_demo_facts": "આ ડેમો માહિતી છે, તેથી કૃપા કરીને સ્ટાફ સાથે પુષ્ટિ કરો.",
    },
    "mr-IN": {
        "d_noted_allergy": "नोंद घेतली: {subject} ॲलर्जी. मी तिची नोंद करतो; ज्या पदार्थात {subject} असू शकते तो प्रत्येक पदार्थ स्वयंपाकघर तपासेल.",
        "d_after_allergy": "{item} वर {subject} ॲलर्जीची नोंद आहे: बनवण्यापूर्वी स्वयंपाकघराने ती तपासली पाहिजे.",
        "d_after_allergy_ok": "तुमची {subject} ॲलर्जी स्वयंपाकघरासाठी नोंदवली आहे.",
        "d_review_allergy": "{items} बनवण्यापूर्वी स्वयंपाकघर तुमची ॲलर्जी तपासेल.",
        "d_rec_allergy": "कोणत्याही पदार्थात {subject} नाही याची मी खात्री देऊ शकत नाही; तुम्ही ऑर्डर करताना कर्मचारी आणि स्वयंपाकघर ते तपासतील.",
        "d_verify_hint": "ॲलर्जी असल्यास कृपया कर्मचाऱ्यांकडून खात्री करा; बनवण्यापूर्वी स्वयंपाकघरही तपासते.",
        "d_demo": "हे डेमोसाठीचे अंदाजे आकडे आहेत; कर्मचारी खात्री करू शकतात.",
        "d_demo_facts": "ही डेमो माहिती आहे, म्हणून कृपया कर्मचाऱ्यांकडून खात्री करा.",
    },
    "bn-IN": {
        "d_noted_allergy": "নোট করলাম: {subject} অ্যালার্জি। আমি এটি চিহ্নিত করব, আর যে খাবারে {subject} থাকতে পারে তা রান্নাঘর যাচাই করবে।",
        "d_after_allergy": "{item}-এ {subject} অ্যালার্জি চিহ্নিত করা হয়েছে: তৈরির আগে রান্নাঘরকে এটি যাচাই করতে হবে।",
        "d_after_allergy_ok": "আপনার {subject} অ্যালার্জি রান্নাঘরের জন্য নোট করা হয়েছে।",
        "d_review_allergy": "{items} তৈরির আগে রান্নাঘর আপনার অ্যালার্জি যাচাই করবে।",
        "d_rec_allergy": "কোনো খাবারে {subject} নেই বলে আমি নিশ্চয়তা দিতে পারি না; আপনি অর্ডার করলে কর্মীরা ও রান্নাঘর তা যাচাই করবে।",
        "d_verify_hint": "অ্যালার্জি থাকলে দয়া করে কর্মীদের সঙ্গে নিশ্চিত করুন; তৈরির আগে রান্নাঘরও যাচাই করে।",
        "d_demo": "এগুলি ডেমোর জন্য আনুমানিক হিসাব; কর্মীরা নিশ্চিত করতে পারেন।",
        "d_demo_facts": "এটি ডেমো তথ্য, তাই দয়া করে কর্মীদের সঙ্গে নিশ্চিত করুন।",
    },
    "pa-IN": {
        "d_noted_allergy": "ਨੋਟ ਕਰ ਲਿਆ: {subject} ਐਲਰਜੀ। ਮੈਂ ਇਸਨੂੰ ਦਰਜ ਕਰਾਂਗਾ, ਅਤੇ ਜਿਸ ਪਕਵਾਨ ਵਿੱਚ {subject} ਹੋ ਸਕਦੀ ਹੈ ਉਸਨੂੰ ਰਸੋਈ ਜਾਂਚੇਗੀ।",
        "d_after_allergy": "{item} ਉੱਤੇ {subject} ਐਲਰਜੀ ਦਰਜ ਹੈ: ਬਣਾਉਣ ਤੋਂ ਪਹਿਲਾਂ ਰਸੋਈ ਨੂੰ ਇਸਦੀ ਜਾਂਚ ਕਰਨੀ ਪਵੇਗੀ।",
        "d_after_allergy_ok": "ਤੁਹਾਡੀ {subject} ਐਲਰਜੀ ਰਸੋਈ ਲਈ ਦਰਜ ਹੈ।",
        "d_review_allergy": "{items} ਬਣਾਉਣ ਤੋਂ ਪਹਿਲਾਂ ਰਸੋਈ ਤੁਹਾਡੀ ਐਲਰਜੀ ਦੀ ਜਾਂਚ ਕਰੇਗੀ।",
        "d_rec_allergy": "ਮੈਂ ਯਕੀਨ ਨਹੀਂ ਦਿਵਾ ਸਕਦਾ ਕਿ ਕਿਸੇ ਪਕਵਾਨ ਵਿੱਚ {subject} ਨਹੀਂ ਹੈ; ਤੁਹਾਡੇ ਆਰਡਰ ਕਰਨ 'ਤੇ ਸਟਾਫ਼ ਅਤੇ ਰਸੋਈ ਇਸਦੀ ਜਾਂਚ ਕਰਨਗੇ।",
        "d_verify_hint": "ਐਲਰਜੀ ਹੋਵੇ ਤਾਂ ਕਿਰਪਾ ਕਰਕੇ ਸਟਾਫ਼ ਤੋਂ ਪੁਸ਼ਟੀ ਕਰੋ; ਬਣਾਉਣ ਤੋਂ ਪਹਿਲਾਂ ਰਸੋਈ ਵੀ ਜਾਂਚ ਕਰਦੀ ਹੈ।",
        "d_demo": "ਇਹ ਡੈਮੋ ਲਈ ਅੰਦਾਜ਼ਨ ਅੰਕੜੇ ਹਨ; ਸਟਾਫ਼ ਪੁਸ਼ਟੀ ਕਰ ਸਕਦਾ ਹੈ।",
        "d_demo_facts": "ਇਹ ਡੈਮੋ ਜਾਣਕਾਰੀ ਹੈ, ਇਸ ਲਈ ਕਿਰਪਾ ਕਰਕੇ ਸਟਾਫ਼ ਤੋਂ ਪੁਸ਼ਟੀ ਕਰੋ।",
    },
    "od-IN": {
        "d_noted_allergy": "ନୋଟ୍ କଲି: {subject} ଆଲର୍ଜି। ମୁଁ ଏହାକୁ ଚିହ୍ନିତ କରିବି, ଏବଂ ଯେଉଁ ଖାଦ୍ୟରେ {subject} ଥାଇପାରେ ତାହା ରୋଷେଇ ଘର ଯାଞ୍ଚ କରିବ।",
        "d_after_allergy": "{item} ରେ {subject} ଆଲର୍ଜି ଚିହ୍ନିତ ହୋଇଛି: ପ୍ରସ୍ତୁତ କରିବା ପୂର୍ବରୁ ରୋଷେଇ ଘର ଏହାକୁ ଯାଞ୍ଚ କରିବା ଆବଶ୍ୟକ।",
        "d_after_allergy_ok": "ଆପଣଙ୍କ {subject} ଆଲର୍ଜି ରୋଷେଇ ଘର ପାଇଁ ନୋଟ୍ କରାଯାଇଛି।",
        "d_review_allergy": "{items} ପ୍ରସ୍ତୁତ କରିବା ପୂର୍ବରୁ ରୋଷେଇ ଘର ଆପଣଙ୍କ ଆଲର୍ଜି ଯାଞ୍ଚ କରିବ।",
        "d_rec_allergy": "କୌଣସି ଖାଦ୍ୟରେ {subject} ନାହିଁ ବୋଲି ମୁଁ ନିଶ୍ଚିତତା ଦେଇପାରିବି ନାହିଁ; ଆପଣ ଅର୍ଡର କଲାବେଳେ କର୍ମଚାରୀ ଓ ରୋଷେଇ ଘର ଏହାକୁ ଯାଞ୍ଚ କରିବେ।",
        "d_verify_hint": "ଆଲର୍ଜି ଥିଲେ ଦୟାକରି କର୍ମଚାରୀଙ୍କ ସହ ନିଶ୍ଚିତ କରନ୍ତୁ; ପ୍ରସ୍ତୁତ କରିବା ପୂର୍ବରୁ ରୋଷେଇ ଘର ମଧ୍ୟ ଯାଞ୍ଚ କରେ।",
        "d_demo": "ଏଗୁଡ଼ିକ ଡେମୋ ପାଇଁ ଆନୁମାନିକ ହିସାବ; କର୍ମଚାରୀ ନିଶ୍ଚିତ କରିପାରିବେ।",
        "d_demo_facts": "ଏହା ଡେମୋ ତଥ୍ୟ, ତେଣୁ ଦୟାକରି କର୍ମଚାରୀଙ୍କ ସହ ନିଶ୍ଚିତ କରନ୍ତୁ।",
    },
}
