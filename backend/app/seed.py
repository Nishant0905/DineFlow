import json
import os

from .clock import DEFAULT_MEAL_PERIODS, DEFAULT_TIMEZONE
from .food_data import DEMO_FOOD_INFO, DEMO_NUTRITION
from .multilingual import CATEGORY_NAMES, DISH_ALIASES, DISH_NAMES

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
     "Two steamed rice cakes with sambar and coconut chutney.", "rice|urad dal|coconut", "coconut", "extra_chutney"),
    ("medu-vada", ("Medu Vada", "मेदु वडा", "ಮೆದು ವಡೆ"), "vada|vadas|wada|वड़ा|वडा|ವಡೆ", "breakfast", 45, True,
     "Crisp lentil fritter with coconut chutney.", "urad dal|pepper|coconut", "coconut", "extra_chutney"),
    ("masala-dosa", ("Masala Dosa", "मसाला डोसा", "ಮಸಾಲೆ ದೋಸೆ"), "masala dosas|masala doses|masala dose|masale dose|masale dosa|मसाला डोसे|ಮಸಾಲೆ ದೋಸೆಯನ್ನು|ಮಸಾಲೆ ದೋಸೆಗೆ|मसाला दोसा|ಮಸಾಲಾ ದೋಸೆ|ಮಸಾಲೆ ದೋಸೆಯನ್ನ", "breakfast", 120, True,
     "Crisp rice crêpe with spiced potato, sambar and chutney.", "rice|urad dal|potato|onion|mustard|coconut", "mustard|coconut", "mild|extra_spicy|no_onion|extra_chutney"),
    ("plain-dosa", ("Plain Dosa", "सादा डोसा", "ಖಾಲಿ ದೋಸೆ"), "plain dosas|plain doses|plain dose|sada dosa|khali dose|ಖಾಲಿ ದೋಸೆಯನ್ನು|ಖಾಲಿ ದೋಸೆಯ|सादा दोसा|प्लेन डोसा|ಪ್ಲೇನ್ ದೋಸೆ", "breakfast", 90, True,
     "Golden rice crêpe served with sambar and chutney.", "rice|urad dal|coconut", "coconut", "mild|extra_chutney"),
    ("rava-dosa", ("Rava Dosa", "रवा डोसा", "ರವೆ ದೋಸೆ"), "rava dosas|rava doses|rava dose|rave dose|रवा दोसा|ರವಾ ದೋಸೆ|ರವೆ ದೋಸೆಯ", "breakfast", 140, True,
     "Lacy semolina crêpe with cumin and green chilli.", "semolina|rice flour|cumin|onion|chilli", "wheat", "mild|no_onion|extra_chutney"),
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
     "South Indian filter coffee with warm milk.", "coffee|milk|sugar", "milk", "less_sugar|no_sugar"),
    ("masala-chai", ("Masala Chai", "मसाला चाय", "ಮಸಾಲಾ ಚಹಾ"), "chai|tea|चाय|ಚಹಾ|ಚಹಾವನ್ನು", "beverages", 30, True,
     "Black tea simmered with milk and warming spices.", "tea|milk|ginger|cardamom|sugar", "milk", "less_sugar|no_sugar"),
    ("lime-soda", ("Fresh Lime Soda", "नींबू सोडा", "ನಿಂಬೆ ಸೋಡಾ"), "lime soda|lemon soda|lemon sodas|lime sodas|nimbu soda|नींबू सोडा|लाइम सोडा|लेमन सोडा|ನಿಂಬೆಹಣ್ಣಿನ ಸೋಡಾ", "beverages", 70, True,
     "Fresh lime and soda water.", "lime|soda water|sugar|salt", "", "no_sugar|salted|sweet"),
    ("gulab-jamun", ("Gulab Jamun", "गुलाब जामुन", "ಗುಲಾಬ್ ಜಾಮೂನ್"), "gulab jamoon|jamun|जामुन|ಜಾಮೂನ್", "desserts", 65, True,
     "Soft milk dumplings in cardamom syrup.", "milk solids|wheat flour|sugar|cardamom", "milk|wheat", ""),
    ("kesari-bath", ("Kesari Bath", "केसरी बाथ", "ಕೇಸರಿ ಬಾತ್"), "kesari bhath|kesari bhaat|केसरी भात|ಕೇಸರಿ ಬಾತಿನಲ್ಲಿ|ಕೇಸರಿ ಬಾತ್ ನಲ್ಲಿ|केसरी|ಕೇಸರಿ", "desserts", 60, True,
     "Bengaluru-style semolina pudding with ghee and cashews.", "semolina|ghee|sugar|cashews", "wheat|milk|cashews", ""),
]
LANGS = ("en-IN", "hi-IN", "kn-IN")


def seed(db):
    db.execute("INSERT OR IGNORE INTO restaurants VALUES (1, 'The Bengaluru Kitchen', 1)")
    # Restaurant-local time (docs/RECOMMENDATIONS.md). RESTAURANT_TIMEZONE seeds a new database only; afterwards the
    # administrator's setting (PUT /api/v1/admin/restaurant) is authoritative.
    db.execute("INSERT OR IGNORE INTO restaurant_settings (restaurant_id, timezone, meal_periods) VALUES (1, ?, ?)",
               (os.getenv("RESTAURANT_TIMEZONE", DEFAULT_TIMEZONE), json.dumps(DEFAULT_MEAL_PERIODS)))
    db.executemany("INSERT OR IGNORE INTO tables VALUES (1, ?)", [(n,) for n in range(1, 13)])
    for key, names in CATEGORIES.items():
        db.execute("INSERT OR IGNORE INTO menu_categories VALUES (?, 1, ?)",
                   (key, json.dumps(dict(zip(LANGS, names)), ensure_ascii=False)))
    for key, names, aliases, category, rupees, veg, desc, ingredients, allergens, instructions in ITEMS:
        db.execute(
            """INSERT OR IGNORE INTO menu_items
            (id, restaurant_id, category, names, description, price_paise, vegetarian, available,
             ingredients, allergens, customizations, tags, meal_periods, nutrition, food_info)
            VALUES (?, 1, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)""",
            (key, category, json.dumps(dict(zip(LANGS, names)), ensure_ascii=False), desc, rupees * 100,
             veg, ingredients, allergens, instructions, TAGS.get(key, ""), MEAL_PERIODS.get(key, ""),
             json.dumps(DEMO_NUTRITION[key]) if key in DEMO_NUTRITION else "",
             json.dumps(DEMO_FOOD_INFO[key]) if key in DEMO_FOOD_INFO else ""),
        )
        # Existing databases (Docker volumes from earlier releases) gain the configured tags once,
        # without touching any staff edits to price, names or availability.
        db.execute("UPDATE menu_items SET tags=? WHERE id=? AND tags=''", (TAGS.get(key, ""), key))
        db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?, ?)",
                       [(key, a) for a in set([*names, *aliases.split("|")])])
        # Cloud-assisted languages (multilingual.py): add missing names and spoken forms, never overwriting staff edits.
        extra = DISH_NAMES.get(key, {})
        row = db.execute("SELECT names FROM menu_items WHERE id=?", (key,)).fetchone()
        if row and extra:
            current = json.loads(row[0])
            if any(code not in current for code in extra):
                db.execute("UPDATE menu_items SET names=? WHERE id=?",
                           (json.dumps({**extra, **current}, ensure_ascii=False), key))
        db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?, ?)",
                       [(key, a) for a in (*extra.values(), *DISH_ALIASES.get(key, ()))])
    for key, extra in CATEGORY_NAMES.items():
        row = db.execute("SELECT names FROM menu_categories WHERE id=?", (key,)).fetchone()
        if row and any(code not in json.loads(row[0]) for code in extra):
            db.execute("UPDATE menu_categories SET names=? WHERE id=?",
                       (json.dumps({**extra, **json.loads(row[0])}, ensure_ascii=False), key))


# The demo restaurant's own configuration, in the order staff want them suggested. The first available
# one that suits the customer's stated preferences (and is not already in their cart) leads a recommendation.
SPECIALTIES = ("paneer-tikka", "masala-dosa", "filter-coffee")

# Restaurant-configured descriptors used to ground recommendations. These are menu *configuration* that
# the restaurant owns (like specialties), not facts inferred by DineFlow: "light" and "spicy" are how the
# kitchen describes the standard preparation, and "pairs:<id>" is a pairing the kitchen suggests. Nothing
# here is a sales ranking, a calorie count or a preparation time. Dishes without a tag simply never match.
TAGS = {
    "idli": "light|pairs:filter-coffee|pairs:masala-chai",
    "medu-vada": "pairs:filter-coffee|pairs:masala-chai",
    "masala-dosa": "pairs:filter-coffee",
    "plain-dosa": "light|pairs:filter-coffee",
    "rava-dosa": "spicy|pairs:filter-coffee",
    "paneer-tikka": "spicy|pairs:lime-soda",
    "gobi-manchurian": "spicy|pairs:lime-soda",
    "chicken-tikka": "spicy|pairs:lime-soda",
    "veg-biryani": "spicy",
    "chicken-biryani": "spicy",
    "paneer-butter-masala": "pairs:butter-naan",
    "dal-tadka": "light|pairs:butter-naan",
    "butter-naan": "pairs:paneer-butter-masala|pairs:dal-tadka",
    "filter-coffee": "pairs:idli|pairs:medu-vada|pairs:masala-dosa|pairs:kesari-bath|pairs:plain-dosa|pairs:rava-dosa",
    "masala-chai": "light|pairs:medu-vada",
    "lime-soda": "light",
    "gulab-jamun": "pairs:filter-coffee",
    "kesari-bath": "pairs:filter-coffee",
}

# Preparation options added in the real-world voice pass (docs/REAL_WORLD_VOICE.md): the owner's examples (lime soda
# with salt or sweet, coffee and chai with less sugar, extra chutney with South Indian breakfast). Applied to existing
# databases once (database.migrate), appended to whatever options staff already set; new databases get them above.
PREPARATION_ADDITIONS = (("lime-soda", "salted"), ("lime-soda", "sweet"), ("filter-coffee", "less_sugar"),
                         ("masala-chai", "less_sugar"), ("idli", "extra_chutney"), ("medu-vada", "extra_chutney"),
                         ("masala-dosa", "extra_chutney"), ("plain-dosa", "extra_chutney"),
                         ("rava-dosa", "extra_chutney"))

# Added in Round 3 (contextual recommendations). Applied to existing databases once (database.migrate), appended to
# whatever tags staff already set. "filling" is how the demo kitchen describes a substantial plate.
TAG_ADDITIONS = (("masala-dosa", "filling"), ("rava-dosa", "filling"), ("veg-biryani", "filling"),
                 ("chicken-biryani", "filling"), ("paneer-butter-masala", "filling"))
for _key, _tag in TAG_ADDITIONS:
    TAGS[_key] = "|".join(filter(None, [TAGS.get(_key, ""), _tag]))

# When the demo kitchen considers each dish a natural choice. A *ranking preference* for recommendations, never a
# restriction: a customer can order paneer tikka at 10 AM. Hard serving limits are the separate, optional
# ``serving_hours`` column (empty for every demo dish), editable by an administrator.
MEAL_PERIODS = {
    "idli": "breakfast|snacks", "medu-vada": "breakfast|snacks", "masala-dosa": "breakfast|snacks|dinner",
    "plain-dosa": "breakfast|snacks|dinner", "rava-dosa": "breakfast|snacks|dinner",
    "paneer-tikka": "lunch|snacks|dinner", "gobi-manchurian": "lunch|snacks|dinner",
    "chicken-tikka": "lunch|snacks|dinner", "veg-biryani": "lunch|dinner", "chicken-biryani": "lunch|dinner",
    "paneer-butter-masala": "lunch|dinner", "dal-tadka": "lunch|dinner", "butter-naan": "lunch|dinner",
    "filter-coffee": "breakfast|snacks", "masala-chai": "breakfast|snacks", "lime-soda": "lunch|snacks|dinner",
    "gulab-jamun": "lunch|dinner", "kesari-bath": "breakfast|snacks",
}
