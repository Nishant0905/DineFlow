import json

CATEGORIES = {
    "breakfast": ("Breakfast", "नाश्ता", "ಬೆಳಗಿನ ಉಪಾಹಾರ"),
    "starters": ("Starters", "स्टार्टर्स", "ಸ್ಟಾರ್ಟರ್ಸ್"),
    "mains": ("Main course", "मुख्य व्यंजन", "ಮುಖ್ಯ ತಿನಿಸು"),
    "beverages": ("Beverages", "पेय", "ಪಾನೀಯಗಳು"),
    "desserts": ("Desserts", "मिठाई", "ಸಿಹಿ ತಿಂಡಿ"),
}

# ID, translated names, additional spoken aliases, category, rupees, vegetarian,
# description, ingredients, known allergens, supported instructions.
ITEMS = [
    ("idli", ("Idli (2 pieces)", "इडली", "ಇಡ್ಲಿ"), "idli|idlis|इडली|ಇಡ್ಲಿ", "breakfast", 60, True,
     "Two steamed rice cakes with sambar and coconut chutney.", "rice|urad dal|coconut", "coconut", ""),
    ("medu-vada", ("Medu Vada", "मेदु वडा", "ಮೆದು ವಡೆ"), "vada|vadas|wada|वड़ा|वडा|ವಡೆ", "breakfast", 45, True,
     "Crisp lentil fritter with coconut chutney.", "urad dal|pepper|coconut", "coconut", ""),
    ("masala-dosa", ("Masala Dosa", "मसाला डोसा", "ಮಸಾಲೆ ದೋಸೆ"), "masala dosas|masala doses|masala dose|masale dose|masale dosa|मसाला डोसे|ಮಸಾಲೆ ದೋಸೆಯನ್ನು|ಮಸಾಲೆ ದೋಸೆಗೆ|मसाला दोसा|ಮಸಾಲಾ ದೋಸೆ|ಮಸಾಲೆ ದೋಸೆಯನ್ನ", "breakfast", 120, True,
     "Crisp rice crêpe with spiced potato, sambar and chutney.", "rice|urad dal|potato|onion|mustard|coconut", "mustard|coconut", "mild|extra_spicy|no_onion"),
    ("plain-dosa", ("Plain Dosa", "सादा डोसा", "ಖಾಲಿ ದೋಸೆ"), "plain dosas|plain doses|plain dose|sada dosa|khali dose|ಖಾಲಿ ದೋಸೆಯನ್ನು|ಖಾಲಿ ದೋಸೆಯ|सादा दोसा|प्लेन डोसा|ಪ್ಲೇನ್ ದೋಸೆ", "breakfast", 90, True,
     "Golden rice crêpe served with sambar and chutney.", "rice|urad dal|coconut", "coconut", "mild"),
    ("rava-dosa", ("Rava Dosa", "रवा डोसा", "ರವೆ ದೋಸೆ"), "rava dosas|rava doses|rava dose|rave dose|रवा दोसा|ರವಾ ದೋಸೆ|ರವೆ ದೋಸೆಯ", "breakfast", 140, True,
     "Lacy semolina crêpe with cumin and green chilli.", "semolina|rice flour|cumin|onion|chilli", "wheat", "mild|no_onion"),
    ("paneer-tikka", ("Paneer Tikka", "पनीर टिक्का", "ಪನೀರ್ ಟಿಕ್ಕಾ"), "panir tikka|पनीर टीका|पनीर टिका|ಪನೀರ್ ಟಿಕಾ|ಪನೀರ್ಟಿಕ್ಕ", "starters", 180, True,
     "Grilled paneer and peppers in a tandoori marinade.", "paneer|yogurt|bell pepper|spices", "milk", "mild|extra_spicy"),
    ("gobi-manchurian", ("Gobi Manchurian", "गोभी मंचूरियन", "ಗೋಬಿ ಮಂಚೂರಿಯನ್"), "gobi|gobhi|गोभी|ಗೋಬಿ", "starters", 150, True,
     "Crisp cauliflower tossed in a garlicky Indo-Chinese sauce.", "cauliflower|wheat flour|soy sauce|garlic", "wheat|soy", "mild|extra_spicy"),
    ("chicken-tikka", ("Chicken Tikka", "चिकन टिक्का", "ಚಿಕನ್ ಟಿಕ್ಕಾ"), "चिकन टीका|ಚಿಕನ್ ಟಿಕಾ", "starters", 240, False,
     "Charred chicken pieces marinated in yogurt and spices.", "chicken|yogurt|ginger|spices", "milk", "mild|extra_spicy"),
    ("veg-biryani", ("Veg Biryani", "वेज बिरयानी", "ವೆಜ್ ಬಿರಿಯಾನಿ"), "vegetable biryani|veg biriyani|सब्ज़ी बिरयानी|ವೆಜ್ ಬಿರಿಯಾಣಿ", "mains", 170, True,
     "Fragrant basmati rice layered with vegetables and spices.", "rice|vegetables|onion|ghee|spices", "milk", "mild|extra_spicy"),
    ("chicken-biryani", ("Chicken Biryani", "चिकन बिरयानी", "ಚಿಕನ್ ಬಿರಿಯಾನಿ"), "chicken biriyani|चिकन बिरियानी|ಚಿಕನ್ ಬಿರಿಯಾಣಿ", "mains", 230, False,
     "Basmati rice and spiced chicken cooked together.", "rice|chicken|onion|yogurt|spices", "milk", "mild|extra_spicy"),
    ("paneer-butter-masala", ("Paneer Butter Masala", "पनीर बटर मसाला", "ಪನೀರ್ ಬಟರ್ ಮಸಾಲಾ"), "butter paneer|panir butter masala|पनीर बटर मसाले|ಪನೀರ್ ಬೆಣ್ಣೆ ಮಸಾಲೆ", "mains", 210, True,
     "Paneer in a tomato, butter and cashew gravy.", "paneer|tomato|butter|cashews", "milk|cashews", "mild|extra_spicy"),
    ("dal-tadka", ("Dal Tadka", "दाल तड़का", "ದಾಲ್ ತಡ್ಕಾ"), "daal tadka|dal tadka|dal tarka|daal tarka|दाल तड़के|दाल तरका|ದಾಲ್ ತಡ್ಕಾ|ದಾಲ್ ತಡ್ಕಾದ|दाल|ದಾಲ್", "mains", 150, True,
     "Yellow lentils tempered with cumin and garlic.", "toor dal|cumin|garlic|ghee", "milk", "mild|extra_spicy"),
    ("butter-naan", ("Butter Naan", "बटर नान", "ಬಟರ್ ನಾನ್"), "naan|naans|butter nan|बटर नॉन|ಬೆಣ್ಣೆ ನಾನ್|नान|ನಾನ್", "mains", 45, True,
     "Tandoor-baked bread brushed with butter.", "wheat flour|yogurt|butter", "wheat|milk", ""),
    ("filter-coffee", ("Filter Coffee", "फ़िल्टर कॉफ़ी", "ಫಿಲ್ಟರ್ ಕಾಫಿ"), "ಫಿಲ್ಟರ್ ಕೊಫಿ|ಫಿಲ್ಟರ್ ಕಾಫೀ|फिल्टर कोफी|coffee|coffees|filter coffees|kaapi|filter kaapi|ಕಾಪಿ|ಕಾಫಿಯ|ಕಾಫಿಗೆ|ಕಾಫಿಯನ್ನು|ಕಾಫೀ|काफी|कौफी|कॉफ़ी की|फिल्टर कॉफी|कॉफी|कॉफ़ी|ಕಾಫಿ", "beverages", 50, True,
     "South Indian filter coffee with warm milk.", "coffee|milk|sugar", "milk", "no_sugar"),
    ("masala-chai", ("Masala Chai", "मसाला चाय", "ಮಸಾಲಾ ಚಹಾ"), "chai|tea|चाय|ಚಹಾ|ಚಹಾವನ್ನು", "beverages", 30, True,
     "Black tea simmered with milk and warming spices.", "tea|milk|ginger|cardamom|sugar", "milk", "no_sugar"),
    ("lime-soda", ("Fresh Lime Soda", "नींबू सोडा", "ನಿಂಬೆ ಸೋಡಾ"), "lime soda|nimbu soda|नींबू सोडा|ನಿಂಬೆಹಣ್ಣಿನ ಸೋಡಾ", "beverages", 70, True,
     "Fresh lime and soda water.", "lime|soda water|sugar|salt", "", "no_sugar"),
    ("gulab-jamun", ("Gulab Jamun", "गुलाब जामुन", "ಗುಲಾಬ್ ಜಾಮೂನ್"), "gulab jamoon|jamun|जामुन|ಜಾಮೂನ್", "desserts", 65, True,
     "Soft milk dumplings in cardamom syrup.", "milk solids|wheat flour|sugar|cardamom", "milk|wheat", ""),
    ("kesari-bath", ("Kesari Bath", "केसरी बाथ", "ಕೇಸರಿ ಬಾತ್"), "kesari bhath|kesari bhaat|केसरी भात|ಕೇಸರಿ ಬಾತಿನಲ್ಲಿ|ಕೇಸರಿ ಬಾತ್ ನಲ್ಲಿ|केसरी|ಕೇಸರಿ", "desserts", 60, True,
     "Bengaluru-style semolina pudding with ghee and cashews.", "semolina|ghee|sugar|cashews", "wheat|milk|cashews", ""),
]
LANGS = ("en-IN", "hi-IN", "kn-IN")


def seed(db):
    db.execute("INSERT OR IGNORE INTO restaurants VALUES (1, 'The Bengaluru Kitchen', 1)")
    db.executemany("INSERT OR IGNORE INTO tables VALUES (1, ?)", [(n,) for n in range(1, 13)])
    for key, names in CATEGORIES.items():
        db.execute("INSERT OR IGNORE INTO menu_categories VALUES (?, 1, ?)",
                   (key, json.dumps(dict(zip(LANGS, names)), ensure_ascii=False)))
    for key, names, aliases, category, rupees, veg, desc, ingredients, allergens, instructions in ITEMS:
        db.execute(
            "INSERT OR IGNORE INTO menu_items VALUES (?, 1, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (key, category, json.dumps(dict(zip(LANGS, names)), ensure_ascii=False), desc, rupees * 100,
             veg, ingredients, allergens, instructions),
        )
        db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?, ?)",
                       [(key, a) for a in set([*names, *aliases.split("|")])])


SPECIALTIES = ("paneer-tikka", "masala-dosa", "filter-coffee")
