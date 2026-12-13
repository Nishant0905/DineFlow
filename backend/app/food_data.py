"""Demonstration nutrition and food facts for the demo restaurant's dishes (docs/DIETARY_INTELLIGENCE.md).

Every value here is a **demonstration estimate** for a fictional restaurant ("The Bengaluru Kitchen"), labelled as
such in the data itself (``quality: demo_estimate``) and in every customer reply that uses it. None of it describes a
real restaurant's recipe, and none of it may be used as the basis of a real-world food-safety assurance: a real
restaurant replaces it on the Manage screen with its own figures (restaurant_estimate or restaurant_verified).

Some facts are deliberately left unknown (Rava Dosa nutrition, Butter Naan egg content, Gobi Manchurian sauce
allergens) so the demo shows how DineFlow answers when the restaurant has not provided something: it says so, and an
unknown value never satisfies a numeric limit or an allergy filter.

Units: serving size in the stated unit; energy in kcal; protein, carbohydrates, fat, fibre and sugar in grams; sodium
in milligrams; cooking oil in millilitres absorbed or used per serving (where known).
"""

DEMO_SOURCE = "DineFlow demonstration estimate (not restaurant data)"
UPDATED = "2026-12-13"


def _n(size, unit, kcal, protein, carbs, fat, fibre, sugar, sodium, oil):
    return {"serving_size": size, "serving_unit": unit, "kcal": kcal, "protein_g": protein, "carbs_g": carbs,
            "fat_g": fat, "fibre_g": fibre, "sugar_g": sugar, "sodium_mg": sodium, "oil_ml": oil,
            "quality": "demo_estimate", "source": DEMO_SOURCE, "updated_at": UPDATED}


DEMO_NUTRITION = {
    "idli": _n(2, "pieces", 140, 4.5, 29, 0.8, 1.6, 0.4, 260, 0),
    "medu-vada": _n(1, "piece", 170, 5.5, 15, 10, 2.4, 0.6, 230, 10),
    "masala-dosa": _n(1, "plate", 380, 8, 55, 14, 4, 3, 600, 12),
    "plain-dosa": _n(1, "plate", 220, 5, 36, 6, 1.5, 0.8, 350, 6),
    # Rava Dosa: nothing recorded on purpose (the "unknown nutrition" example).
    "paneer-tikka": _n(6, "pieces", 320, 18, 10, 23, 2, 5, 650, 10),
    "gobi-manchurian": _n(1, "plate", 330, 6, 38, 17, 4, 7, 980, 18),
    "chicken-tikka": _n(6, "pieces", 280, 32, 6, 14, 1, 3, 720, 8),
    "veg-biryani": _n(1, "plate", 450, 10, 70, 14, 6, 5, 850, 10),
    "chicken-biryani": _n(1, "plate", 520, 28, 62, 17, 3, 4, 900, 12),
    "paneer-butter-masala": _n(1, "bowl", 480, 17, 16, 38, 3, 9, 780, 15),
    "dal-tadka": _n(1, "bowl", 230, 11, 30, 7, 7, 2, 600, 6),
    "butter-naan": _n(1, "piece", 260, 7, 42, 7, 1.6, 2.5, 450, 0),
    "filter-coffee": _n(150, "ml", 90, 3, 11, 3.5, 0, 8, 40, 0),
    "masala-chai": _n(150, "ml", 80, 2.5, 11, 2.5, 0, 9, 35, 0),
    "lime-soda": _n(300, "ml", 70, 0, 18, 0, 0, 17, 250, 0),
    "gulab-jamun": _n(2, "pieces", 300, 4, 45, 12, 0.5, 35, 60, 8),
    "kesari-bath": _n(1, "bowl", 330, 4, 45, 15, 1, 25, 80, 0),
}

# Food facts beyond the dish's ingredient list. Field meanings (all optional; absent = not recorded = unknown):
#   main_ingredients, marinade, sauces, toppings, sides: lists of ingredient names
#   cooking_method: steamed | griddled | deep_fried | shallow_fried | grilled | tandoor | simmered | dum | brewed |
#                   stir_fried | baked | mixed | none
#   cooking_medium: oil | ghee | butter | none | water
#   removable: ingredients the kitchen can leave out on request
#   substitutions: {ingredient: what the kitchen uses instead}, recorded by the restaurant only
#   fixed: ingredients that cannot reasonably be removed (fundamental or already incorporated)
#   vegan, jain: true / false (absent = unknown); jain_on_request: true when removals make it Jain-compatible
#   dairy, gluten, egg: true / false; lactose: contains | trace | none
#   potential_allergens: may be present (e.g. in a side whose recipe varies); cross_contact: shared equipment risks
#   allergen_info: complete (the restaurant says its allergen list is complete) | partial | unknown
#   flour, base: free text the restaurant recorded ("maida (refined wheat flour)", "rice and urad dal batter")
CHUTNEY_NOTE = "coconut chutney"


def _f(**facts):
    return {**facts, "quality": "demo_estimate", "source": DEMO_SOURCE, "updated_at": UPDATED}


DEMO_FOOD_INFO = {
    "idli": _f(main_ingredients=["rice", "urad dal"], base="fermented rice and urad dal batter",
               sides=["sambar", CHUTNEY_NOTE], cooking_method="steamed", cooking_medium="none",
               removable=["chutney"], fixed=["rice", "urad dal"], vegan=True, jain=True, dairy=False,
               lactose="none", gluten=False, egg=False, potential_allergens=["peanuts"],
               allergen_info="complete"),
    "medu-vada": _f(main_ingredients=["urad dal"], sides=["sambar", CHUTNEY_NOTE], cooking_method="deep_fried",
                    cooking_medium="oil", removable=["chutney"], fixed=["urad dal"], vegan=True, jain=False,
                    dairy=False, lactose="none", gluten=False, egg=False, potential_allergens=["peanuts"],
                    cross_contact=["wheat", "soy"], allergen_info="complete"),
    "masala-dosa": _f(main_ingredients=["rice", "urad dal", "potato"], base="fermented rice and urad dal batter",
                      sides=["sambar", CHUTNEY_NOTE], cooking_method="griddled", cooking_medium="oil",
                      removable=["onion", "chutney"], fixed=["rice", "urad dal", "potato"], vegan=True, jain=False,
                      dairy=False, lactose="none", gluten=False, egg=False, potential_allergens=["peanuts"],
                      allergen_info="complete"),
    "plain-dosa": _f(main_ingredients=["rice", "urad dal"], base="fermented rice and urad dal batter",
                     sides=["sambar", CHUTNEY_NOTE], cooking_method="griddled", cooking_medium="oil",
                     removable=["chutney"], fixed=["rice", "urad dal"], vegan=True, jain=True, dairy=False,
                     lactose="none", gluten=False, egg=False, potential_allergens=["peanuts"],
                     allergen_info="complete"),
    "rava-dosa": _f(main_ingredients=["semolina", "rice flour"], base="semolina and rice flour batter",
                    cooking_method="griddled", cooking_medium="oil", removable=["onion"], fixed=["semolina"],
                    vegan=True, jain=False, jain_on_request=True, dairy=False, lactose="none", gluten=True, egg=False,
                    allergen_info="complete"),
    "paneer-tikka": _f(main_ingredients=["paneer"], marinade=["yogurt", "ginger", "garlic", "spices"],
                       cooking_method="tandoor", cooking_medium="oil", removable=["garlic"],
                       fixed=["paneer", "yogurt"], vegan=False, jain=False, dairy=True, lactose="contains",
                       gluten=False, egg=False, allergen_info="complete"),
    "gobi-manchurian": _f(main_ingredients=["cauliflower"], sauces=["soy sauce", "chilli sauce"],
                          cooking_method="deep_fried", cooking_medium="oil", fixed=["wheat flour", "garlic"],
                          vegan=True, jain=False, dairy=False, lactose="none", gluten=True,
                          allergen_info="partial"),  # Bought-in sauces: the restaurant has not confirmed them.
    "chicken-tikka": _f(main_ingredients=["chicken"], marinade=["yogurt", "ginger", "garlic", "spices"],
                        cooking_method="tandoor", cooking_medium="oil", removable=["yogurt", "garlic"],
                        substitutions={"yogurt": "lemon and spice marinade"}, fixed=["chicken"], vegan=False,
                        jain=False, dairy=True, lactose="contains", gluten=False, egg=False,
                        allergen_info="complete"),
    "veg-biryani": _f(main_ingredients=["basmati rice", "vegetables"], toppings=["fried onions"],
                      cooking_method="dum", cooking_medium="ghee", removable=["fried onions"],
                      fixed=["rice", "ghee", "onion"], vegan=False, jain=False, dairy=True, lactose="trace",
                      gluten=False, egg=False, allergen_info="complete"),
    "chicken-biryani": _f(main_ingredients=["basmati rice", "chicken"], marinade=["yogurt", "spices"],
                          toppings=["fried onions", "mint"], cooking_method="dum", cooking_medium="ghee",
                          removable=["fried onions"], fixed=["rice", "chicken", "yogurt", "onion"], vegan=False,
                          jain=False, dairy=True, lactose="contains", gluten=False, egg=False,
                          allergen_info="complete"),
    "paneer-butter-masala": _f(main_ingredients=["paneer"], sauces=["tomato butter gravy with cashews"],
                               cooking_method="simmered", cooking_medium="butter",
                               fixed=["paneer", "butter", "cashews", "tomato"], vegan=False, jain=False, dairy=True,
                               lactose="contains", gluten=False, egg=False, allergen_info="complete"),
    "dal-tadka": _f(main_ingredients=["toor dal"], cooking_method="simmered", cooking_medium="ghee",
                    removable=["garlic", "ghee"], substitutions={"ghee": "oil tempering"}, fixed=["toor dal"],
                    vegan=False, jain=False, jain_on_request=True, dairy=True, lactose="trace", gluten=False,
                    egg=False, allergen_info="complete"),
    "butter-naan": _f(main_ingredients=["wheat flour"], flour="maida (refined wheat flour)", toppings=["butter"],
                      cooking_method="tandoor", cooking_medium="none", removable=["butter"],
                      substitutions={"butter": "plain naan, no butter brushing"}, fixed=["wheat flour", "yogurt"],
                      vegan=False, jain=True, dairy=True, lactose="contains", gluten=True,
                      allergen_info="partial"),  # Egg in the dough: not recorded (the "unknown" example).
    "filter-coffee": _f(main_ingredients=["coffee decoction", "milk"], cooking_method="brewed", cooking_medium="none",
                        removable=["sugar"], fixed=["milk"], vegan=False, jain=True, dairy=True, lactose="contains",
                        gluten=False, egg=False, allergen_info="complete"),
    "masala-chai": _f(main_ingredients=["tea", "milk"], cooking_method="simmered", cooking_medium="none",
                      removable=["sugar"], fixed=["milk"], vegan=False, jain=False, dairy=True, lactose="contains",
                      gluten=False, egg=False, allergen_info="complete"),
    "lime-soda": _f(main_ingredients=["lime", "soda water"], cooking_method="none", cooking_medium="none",
                    removable=["sugar", "salt"], vegan=True, jain=True, dairy=False, lactose="none", gluten=False,
                    egg=False, allergen_info="complete"),
    "gulab-jamun": _f(main_ingredients=["milk solids", "wheat flour"], sauces=["cardamom sugar syrup"],
                      cooking_method="deep_fried", cooking_medium="ghee", fixed=["milk solids", "sugar"], vegan=False,
                      jain=True, dairy=True, lactose="contains", gluten=True, egg=False, allergen_info="complete"),
    "kesari-bath": _f(main_ingredients=["semolina"], toppings=["cashews"], cooking_method="simmered",
                      cooking_medium="ghee", removable=["cashews"], fixed=["semolina", "ghee", "sugar"], vegan=False,
                      jain=True, dairy=True, lactose="trace", gluten=True, egg=False, allergen_info="complete"),
}
