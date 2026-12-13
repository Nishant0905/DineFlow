import re

from .seed import LANGS

MESSAGES = {
    "greet": ("Welcome! Ask for a recommendation or tell me what you’d like.", "स्वागत है! सुझाव माँगें या अपना ऑर्डर बताएँ।", "ಸ್ವಾಗತ! ಸಲಹೆ ಕೇಳಿ ಅಥವಾ ನಿಮ್ಮ ಆರ್ಡರ್ ತಿಳಿಸಿ."),
    "help": ("Try “two masala dosas”, “one less spicy” or “what’s my total?”. Say “confirm my order” when ready.", "कहें “दो मसाला डोसा”, “एक कम तीखा” या “कुल कितना है?”। तैयार होने पर कहें “ऑर्डर कन्फर्म करो”।", "“ಎರಡು ಮಸಾಲೆ ದೋಸೆ”, “ಒಂದು ಕಡಿಮೆ ಖಾರ” ಅಥವಾ “ಒಟ್ಟು ಎಷ್ಟು?” ಎಂದು ಹೇಳಿ. ಸಿದ್ಧವಾದಾಗ “ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ” ಎನ್ನಿ."),
    "unknown": ("I didn’t understand. Try a menu item, a recommendation, or ask for help.", "समझ नहीं आया। किसी व्यंजन का नाम लें, सुझाव या मदद माँगें।", "ಅರ್ಥವಾಗಲಿಲ್ಲ. ತಿನಿಸಿನ ಹೆಸರು ಹೇಳಿ, ಸಲಹೆ ಅಥವಾ ಸಹಾಯ ಕೇಳಿ."),
    "unknown_item": ("I couldn’t match that to the menu. Please say the full dish name.", "मेन्यू में यह व्यंजन नहीं मिला। कृपया पूरा नाम बताएँ।", "ಮೆನುವಿನಲ್ಲಿ ತಿನಿಸು ಸಿಗಲಿಲ್ಲ. ಪೂರ್ಣ ಹೆಸರು ಹೇಳಿ."),
    "clarify": ("Which dish did you mean? {items}.", "कौन सा व्यंजन? {items}।", "ಯಾವ ತಿನಿಸು? {items}."),
    "menu": ("Here are dishes from our menu: {items}.", "हमारे मेन्यू से: {items}।", "ನಮ್ಮ ಮೆನುವಿನಿಂದ: {items}."),
    "recommend": ("You could try {items}.", "आप {items} आज़मा सकते हैं।", "ನೀವು {items} ಪ್ರಯತ್ನಿಸಬಹುದು."),
    "no_matches": ("There are no available dishes matching that request.", "इस अनुरोध से मिलता कोई व्यंजन उपलब्ध नहीं है।", "ಈ ಕೋರಿಕೆಗೆ ಹೊಂದುವ ತಿನಿಸು ಲಭ್ಯವಿಲ್ಲ."),
    "price": ("{items}.", "{items}।", "{items}."),
    "available": ("Available", "उपलब्ध", "ಲಭ್ಯ"),
    "unavailable_label": ("Unavailable", "उपलब्ध नहीं", "ಲಭ್ಯವಿಲ್ಲ"),
    "ingredients": ("{item}. Known ingredients: {ingredients}. Recorded allergens: {allergens}. For allergies, verify with staff. Cross-contact is possible.", "{item}। ज्ञात सामग्री: {ingredients}। दर्ज एलर्जेन: {allergens}। एलर्जी के लिए स्टाफ से पुष्टि करें। दूसरे खाद्य पदार्थों से संपर्क संभव है।", "{item}. ತಿಳಿದಿರುವ ಪದಾರ್ಥಗಳು: {ingredients}. ದಾಖಲಾದ ಅಲರ್ಜನ್‌ಗಳು: {allergens}. ಅಲರ್ಜಿಗಾಗಿ ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ. ಇತರ ಆಹಾರದ ಸಂಪರ್ಕ ಸಾಧ್ಯ."),
    "dietary_staff": ("I can't confirm Jain, vegan or other dietary suitability from the menu, so please check with the staff.",
                      "मेन्यू से मैं जैन, वीगन या किसी और आहार के लिए उपयुक्तता की पुष्टि नहीं कर सकता, इसलिए कृपया स्टाफ़ से पूछें।",
                      "ಮೆನುವಿನಿಂದ ಜೈನ, ವೀಗನ್ ಅಥವಾ ಬೇರೆ ಆಹಾರ ಪದ್ಧತಿಗೆ ಸೂಕ್ತವೇ ಎಂದು ನಾನು ಖಚಿತಪಡಿಸಲಾರೆ, ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ."),
    "allergy": ("Tell me the dish name. For allergies, verify ingredients and cross-contact with the staff.", "व्यंजन का नाम बताएँ। एलर्जी के लिए सामग्री और दूसरे खाद्य पदार्थों के संपर्क की जानकारी स्टाफ से लें।", "ತಿನಿಸಿನ ಹೆಸರು ತಿಳಿಸಿ. ಅಲರ್ಜಿಗಾಗಿ ಪದಾರ್ಥಗಳು ಮತ್ತು ಇತರ ಆಹಾರದ ಸಂಪರ್ಕವನ್ನು ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ."),
    "unrecorded": ("None recorded", "दर्ज नहीं", "ದಾಖಲಾಗಿಲ್ಲ"),
    "updated": ("Sure, I've updated that. Your total is now {total}.", "ऑर्डर अपडेट हुआ। कुल {total} है।", "ಆರ್ಡರ್ ಬದಲಾಗಿದೆ. ಒಟ್ಟು {total}."),
    "quantity": ("Use a quantity between 1 and 20. Say remove to delete an item.", "मात्रा 1 से 20 के बीच रखें। व्यंजन हटाने के लिए “हटाओ” कहें।", "ಪ್ರಮಾಣ 1 ರಿಂದ 20 ರ ನಡುವೆ ಇರಲಿ. ತಿನಿಸು ತೆಗೆಯಲು “ತೆಗೆದುಹಾಕಿ” ಎಂದು ಹೇಳಿ."),
    "unavailable": ("Sorry, we don't have that today.", "यह व्यंजन अभी उपलब्ध नहीं है।", "ಈ ತಿನಿಸು ಈಗ ಲಭ್ಯವಿಲ್ಲ."),
    "unavailable_alternative": ("Sorry, we don't have that today. Would you like {alternative} instead?",
                                "यह व्यंजन अभी उपलब्ध नहीं है। क्या आप इसके बदले {alternative} लेंगे?",
                                "ಈ ತಿನಿಸು ಈಗ ಲಭ್ಯವಿಲ್ಲ. ಬದಲಿಗೆ {alternative} ಬೇಕೇ?"),
    "quantity_updated": ("Sure, I've changed the quantity of {item} to {quantity}. Your total is now {total}.",
                         "ठीक है, {item} को {quantity} कर दिया। कुल {total} है।",
                         "ಸರಿ, {item} ಅನ್ನು {quantity} ಗೆ ಬದಲಾಯಿಸಿದೆ. ಒಟ್ಟು {total}."),
    "item_removed": ("I've removed {item} from your order. Your total is now {total}.",
                     "मैंने {item} हटा दिया। कुल अब {total} है।",
                     "{item} ಅನ್ನು ತೆಗೆದುಹಾಕಿದೆ. ಒಟ್ಟು {total}."),
    "item_modified": ("Done, I've made that change to {item}. Your total is now {total}.",
                      "ठीक है, {item} में बदलाव कर दिया। कुल {total} है।",
                      "ಸರಿ, {item} ನಲ್ಲಿ ಬದಲಾವಣೆ ಮಾಡಿದೆ. ಒಟ್ಟು {total}."),
    "cart_unavailable": ("A cart item is unavailable. Remove it before confirming.", "ऑर्डर का एक व्यंजन उपलब्ध नहीं है। पुष्टि से पहले उसे हटाएँ।", "ಆರ್ಡರ್‌ನ ಒಂದು ತಿನಿಸು ಲಭ್ಯವಿಲ್ಲ. ದೃಢೀಕರಿಸುವ ಮೊದಲು ಅದನ್ನು ತೆಗೆದುಹಾಕಿ."),
    "prices_changed": ("Menu prices changed. I’ve updated your cart. Please review and confirm again.", "मेन्यू के दाम बदले हैं। ऑर्डर अपडेट हुआ है। देखकर फिर पुष्टि करें।", "ಮೆನು ಬೆಲೆಗಳು ಬದಲಾಗಿವೆ. ಆರ್ಡರ್ ನವೀಕರಿಸಲಾಗಿದೆ. ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ದೃಢೀಕರಿಸಿ."),
    "unsupported_instruction": ("That change isn’t supported for this dish.", "इस व्यंजन में यह बदलाव उपलब्ध नहीं है।", "ಈ ತಿನಿಸಿಗೆ ಆ ಬದಲಾವಣೆ ಲಭ್ಯವಿಲ್ಲ."),
    "missing_line": ("That dish isn’t in your current order.", "यह व्यंजन आपके मौजूदा ऑर्डर में नहीं है।", "ಆ ತಿನಿಸು ನಿಮ್ಮ ಈಗಿನ ಆರ್ಡರ್‌ನಲ್ಲಿಲ್ಲ."),
    # The same, naming the dish the customer asked to change, so a near namesake is never silently assumed.
    "missing_named": ("{item} isn’t in your current order.", "{item} आपके मौजूदा ऑर्डर में नहीं है।", "{item} ನಿಮ್ಮ ಈಗಿನ ಆರ್ಡರ್‌ನಲ್ಲಿಲ್ಲ."),
    "ambiguous_line": ("That dish has different preparations. Use the cart controls to choose the exact line.", "इस व्यंजन की तैयारी अलग-अलग है। ऑर्डर में सही पंक्ति चुनें।", "ತಿನಿಸಿನ ತಯಾರಿ ಬೇರೆಬೇರೆಯಾಗಿದೆ. ಆರ್ಡರ್‌ನಲ್ಲಿ ಸರಿಯಾದ ಸಾಲನ್ನು ಆಯ್ಕೆಮಾಡಿ."),
    "empty": ("Your order is empty. What would you like to add?", "आपका ऑर्डर खाली है। क्या जोड़ना चाहेंगे?", "ನಿಮ್ಮ ಆರ್ಡರ್ ಖಾಲಿಯಾಗಿದೆ. ಏನು ಸೇರಿಸಲಿ?"),
    "cart": ("Your order: {items}. Total {total}.", "आपका ऑर्डर: {items}। कुल {total}।", "ನಿಮ್ಮ ಆರ್ಡರ್: {items}. ಒಟ್ಟು {total}."),
    "total": ("That comes to {total}.", "कुल {total} है।", "ಒಟ್ಟು {total}."),
    # Said only after the deletion is committed and the cart is read back empty (conversation.clear_cart).
    "cleared": ("Sure, I've cleared your cart.", "ठीक है, आपका कार्ट खाली कर दिया है।", "ಸರಿ, ನಿಮ್ಮ ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಲಾಗಿದೆ."),
    "already_empty": ("Your cart is already empty. What would you like to order?", "आपका कार्ट पहले से खाली है। क्या मँगवाना चाहेंगे?",
                      "ನಿಮ್ಮ ಕಾರ್ಟ್ ಈಗಾಗಲೇ ಖಾಲಿಯಾಗಿದೆ. ಏನು ಆರ್ಡರ್ ಮಾಡಲು ಬಯಸುತ್ತೀರಿ?"),
    "clear_failed": ("Sorry, I couldn't clear your cart just now, so it is unchanged. Please try again.",
                     "माफ़ कीजिए, कार्ट अभी खाली नहीं हो सका; वह पहले जैसा ही है। कृपया फिर से कोशिश करें।",
                     "ಕ್ಷಮಿಸಿ, ಕಾರ್ಟ್ ಈಗ ಖಾಲಿ ಮಾಡಲಾಗಲಿಲ್ಲ; ಅದು ಹಾಗೆಯೇ ಇದೆ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."),
    "offer_clear": ("Shall I clear your whole cart? That would remove {items}.", "क्या पूरा कार्ट खाली कर दूँ? इससे {items} हट जाएँगे।",
                    "ಪೂರ್ತಿ ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಲೇ? ಇದರಿಂದ {items} ತೆಗೆದುಹಾಕಲಾಗುತ್ತದೆ."),
    "clear_kept": ("Okay, I won't clear anything. {summary}", "ठीक है, कुछ नहीं हटाया। {summary}", "ಸರಿ, ಏನೂ ತೆಗೆದುಹಾಕಿಲ್ಲ. {summary}"),
    "clear_not_orders": ("Your cart is already empty. Orders already sent to the kitchen are not affected; to cancel one, say “cancel my order”.",
                         "आपका कार्ट पहले से खाली है। किचन भेजे गए ऑर्डर पर इसका असर नहीं होता; उसे रद्द करने के लिए “ऑर्डर रद्द करो” कहें।",
                         "ನಿಮ್ಮ ಕಾರ್ಟ್ ಈಗಾಗಲೇ ಖಾಲಿಯಾಗಿದೆ. ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸಿದ ಆರ್ಡರ್‌ಗೆ ಇದರಿಂದ ಏನೂ ಆಗುವುದಿಲ್ಲ; ಅದನ್ನು ರದ್ದು ಮಾಡಲು “ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ” ಎನ್ನಿ."),
    "review": ("Here's your order: {items}. That comes to {total}. Shall I place it? Just say “Yes, confirm”.", "आपका ऑर्डर: {items}। कुल {total}। भेजने के लिए कहें “हाँ, कन्फर्म”।", "ನಿಮ್ಮ ಆರ್ಡರ್: {items}. ಒಟ್ಟು {total}. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "review_first": ("Say “confirm my order” to review the current cart first.", "पहले ऑर्डर देखने के लिए “ऑर्डर कन्फर्म करो” कहें।", "ಮೊದಲು ಆರ್ಡರ್ ನೋಡಲು “ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "cancelled": ("Confirmation cancelled. Your order is still in the cart.", "पुष्टि रद्द हुई। ऑर्डर कार्ट में है।", "ದೃಢೀಕರಣ ರದ್ದಾಗಿದೆ. ಆರ್ಡರ್ ಕಾರ್ಟ್‌ನಲ್ಲಿದೆ."),
    "already": ("Order {number} was already placed. Status: {status}.", "ऑर्डर {number} पहले ही भेजा गया। स्थिति: {status}।", "ಆರ್ಡರ್ {number} ಈಗಾಗಲೇ ಕಳುಹಿಸಲಾಗಿದೆ. ಸ್ಥಿತಿ: {status}."),
    "placed": ("Order {number} was sent to the kitchen. Thank you! If that wasn't right, say \"cancel my order\" within two minutes.",
               "ऑर्डर {number} रसोई को भेज दिया गया। धन्यवाद! अगर यह सही नहीं है, तो दो मिनट के अंदर \"ऑर्डर कैंसल करो\" कहें।",
               "ಆರ್ಡರ್ {number} ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸಲಾಗಿದೆ. ಧನ್ಯವಾದ! ಇದು ಸರಿಯಿಲ್ಲದಿದ್ದರೆ, ಎರಡು ನಿಮಿಷಗಳಲ್ಲಿ \"ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ\" ಎಂದು ಹೇಳಿ."),
    # Hindi and Kannada wording below needs native review.
    "order_cancelled": ("Order {number} is cancelled. Nothing will be prepared.",
                        "ऑर्डर {number} रद्द कर दिया गया। कुछ नहीं बनाया जाएगा।",
                        "ಆರ್ಡರ್ {number} ರದ್ದಾಗಿದೆ. ಏನನ್ನೂ ತಯಾರಿಸಲಾಗುವುದಿಲ್ಲ."),
    "order_cancel_too_late": ("Order {number} is already with the kitchen ({status}), so I can't cancel it by voice. Say \"call staff\" and someone will help.",
                              "ऑर्डर {number} रसोई में पहुँच चुका है ({status}), इसलिए मैं इसे आवाज़ से रद्द नहीं कर सकती। \"वेटर को बुलाओ\" कहें, कोई मदद करेगा।",
                              "ಆರ್ಡರ್ {number} ಈಗಾಗಲೇ ಅಡುಗೆಮನೆಯಲ್ಲಿದೆ ({status}), ಹಾಗಾಗಿ ಧ್ವನಿಯಿಂದ ರದ್ದು ಮಾಡಲು ಆಗುವುದಿಲ್ಲ. \"ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ\" ಎಂದು ಹೇಳಿ."),
    "status": ("Order {number}: {status}.", "ऑर्डर {number}: {status}।", "ಆರ್ಡರ್ {number}: {status}."),
    "no_order": ("You haven’t placed an order in this session yet.", "इस सत्र में अभी कोई ऑर्डर नहीं भेजा गया।", "ಈ ಸೆಷನ್‌ನಲ್ಲಿ ಇನ್ನೂ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ."),
    "NEW": ("New", "नया", "ಹೊಸದು"),
    "ACCEPTED": ("Accepted", "स्वीकृत", "ಸ್ವೀಕರಿಸಲಾಗಿದೆ"),
    "PREPARING": ("Preparing", "तैयार हो रहा है", "ತಯಾರಾಗುತ್ತಿದೆ"),
    "READY": ("Ready", "तैयार", "ಸಿದ್ಧ"),
    "COMPLETED": ("Completed", "पूरा हुआ", "ಪೂರ್ಣಗೊಂಡಿದೆ"),
    "CANCELLED": ("Cancelled", "रद्द", "ರದ್ದಾಗಿದೆ"),
    "mild": ("less spicy", "कम तीखा", "ಕಡಿಮೆ ಖಾರ"),
    "extra_spicy": ("extra spicy", "ज़्यादा तीखा", "ಹೆಚ್ಚು ಖಾರ"),
    "no_onion": ("no onion", "बिना प्याज़", "ಈರುಳ್ಳಿ ಬೇಡ"),
    "no_sugar": ("no sugar", "बिना चीनी", "ಸಕ್ಕರೆ ಬೇಡ"),
    "less_sugar": ("less sugar", "कम चीनी", "ಕಡಿಮೆ ಸಕ್ಕರೆ"),
    "salted": ("salted", "नमक वाला", "ಉಪ್ಪು ಹಾಕಿದ"),
    "sweet": ("sweet", "मीठा", "ಸಿಹಿ"),
    "extra_chutney": ("extra chutney", "ज़्यादा चटनी", "ಹೆಚ್ಚು ಚಟ್ನಿ"),
    "no_garlic": ("no garlic", "बिना लहसुन", "ಬೆಳ್ಳುಳ್ಳಿ ಬೇಡ"),
    "less_oil": ("less oil", "कम तेल", "ಕಡಿಮೆ ಎಣ್ಣೆ"),
    "no_butter": ("no butter", "बिना मक्खन", "ಬೆಣ್ಣೆ ಬೇಡ"),
    "no_ghee": ("no ghee", "बिना घी", "ತುಪ್ಪ ಬೇಡ"),
    "no_yogurt": ("no yogurt", "बिना दही", "ಮೊಸರು ಬೇಡ"),
    "no_dairy": ("no dairy", "बिना डेयरी", "ಹಾಲಿನ ಉತ್ಪನ್ನ ಬೇಡ"),
    "no_peanuts": ("no peanuts", "बिना मूंगफली", "ಕಡಲೆಕಾಯಿ ಬೇಡ"),
    "no_cashews": ("no cashews", "बिना काजू", "ಗೋಡಂಬಿ ಬೇಡ"),
    "no_nuts": ("no nuts", "बिना मेवे", "ಬೀಜಗಳು ಬೇಡ"),
    "no_egg": ("no egg", "बिना अंडा", "ಮೊಟ್ಟೆ ಬೇಡ"),
    "no_sesame": ("no sesame", "बिना तिल", "ಎಳ್ಳು ಬೇಡ"),
    "no_chutney": ("no chutney", "बिना चटनी", "ಚಟ್ನಿ ಬೇಡ"),
    "extra_sugar": ("extra sugar", "ज़्यादा चीनी", "ಹೆಚ್ಚು ಸಕ್ಕರೆ"),
    "less_salt": ("less salt", "कम नमक", "ಕಡಿಮೆ ಉಪ್ಪು"),
    # Dietary flags on a line (notes.py). Shown prominently on the kitchen ticket.
    "flag_allergy": ("{subject} allergy", "{subject} से एलर्जी", "{subject} ಅಲರ್ಜಿ"),
    "flag_allergy_check": ("allergy verification required ({subject})", "एलर्जी जाँच ज़रूरी ({subject})",
                           "ಅಲರ್ಜಿ ಪರಿಶೀಲನೆ ಅಗತ್ಯ ({subject})"),
    "flag_intolerance": ("{subject} intolerance", "{subject} इनटॉलरेंस", "{subject} ಅಸಹಿಷ್ಣುತೆ"),
    "flag_diet": ("{subject} diet", "{subject} आहार", "{subject} ಆಹಾರ"),
    "subject_milk": ("milk", "दूध", "ಹಾಲು"), "subject_lactose": ("lactose", "लैक्टोज़", "ಲ್ಯಾಕ್ಟೋಸ್"),
    "subject_peanuts": ("peanut", "मूंगफली", "ಕಡಲೆಕಾಯಿ"), "subject_cashews": ("cashew", "काजू", "ಗೋಡಂಬಿ"),
    "subject_tree_nuts": ("tree nut", "मेवे", "ಬೀಜ"), "subject_gluten": ("gluten", "ग्लूटेन", "ಗ್ಲುಟೆನ್"),
    "subject_egg": ("egg", "अंडा", "ಮೊಟ್ಟೆ"), "subject_sesame": ("sesame", "तिल", "ಎಳ್ಳು"),
    "subject_soy": ("soy", "सोया", "ಸೋಯಾ"), "subject_mustard": ("mustard", "सरसों", "ಸಾಸಿವೆ"),
    "subject_coconut": ("coconut", "नारियल", "ತೆಂಗಿನಕಾಯಿ"), "subject_jain": ("Jain", "जैन", "ಜೈನ"),
    "subject_vegan": ("vegan", "वीगन", "ವೀಗನ್"), "subject_onion": ("onion", "प्याज़", "ಈರುಳ್ಳಿ"),
    "subject_garlic": ("garlic", "लहसुन", "ಬೆಳ್ಳುಳ್ಳಿ"), "subject_sugar": ("sugar", "चीनी", "ಸಕ್ಕರೆ"),
    "subject_yogurt": ("yogurt", "दही", "ಮೊಸರು"), "subject_butter": ("butter", "मक्खन", "ಬೆಣ್ಣೆ"),
    "subject_ghee": ("ghee", "घी", "ತುಪ್ಪ"), "subject_meat": ("meat", "मांस", "ಮಾಂಸ"),
    "subject_vegetarian": ("vegetarian", "शाकाहारी", "ಸಸ್ಯಾಹಾರಿ"), "subject_chutney": ("chutney", "चटनी", "ಚಟ್ನಿ"),
    "subject_paneer": ("paneer", "पनीर", "ಪನೀರ್"),
    "dietary_conflict": ("That dish doesn't suit what you told me.", "यह व्यंजन आपकी बताई ज़रूरत से मेल नहीं खाता।",
                         "ಈ ತಿನಿಸು ನೀವು ಹೇಳಿದ ಅಗತ್ಯಕ್ಕೆ ಹೊಂದುವುದಿಲ್ಲ."),
    "impossible_instruction": ("That change isn't possible for this dish.", "इस व्यंजन में यह बदलाव संभव नहीं है।",
                               "ಈ ತಿನಿಸಿನಲ್ಲಿ ಆ ಬದಲಾವಣೆ ಸಾಧ್ಯವಿಲ್ಲ."),
    # Dietary intelligence replies (docs/DIETARY_INTELLIGENCE.md). Hindi and Kannada need native-speaker review.
    "d_noted_allergy": ("Noted: {subject} allergy. I'll flag it, and the kitchen will verify any dish that may contain it.",
                        "नोट किया: {subject} से एलर्जी। मैं इसे दर्ज करूँगा, और जिस व्यंजन में यह हो सकता है उसे किचन जाँचेगा।",
                        "ಗಮನಿಸಿದೆ: {subject} ಅಲರ್ಜಿ. ಇದನ್ನು ದಾಖಲಿಸುತ್ತೇನೆ; ಅದು ಇರಬಹುದಾದ ತಿನಿಸನ್ನು ಅಡುಗೆಮನೆ ಪರಿಶೀಲಿಸುತ್ತದೆ."),
    "d_noted_allergy_other": ("Noted: {subject} allergy for {who}. I'll apply it to the dishes you say are for them.",
                              "नोट किया: {who} को {subject} से एलर्जी। जो व्यंजन आप उनके लिए बताएँगे, उन पर लागू करूँगा।",
                              "ಗಮನಿಸಿದೆ: {who} ಅವರಿಗೆ {subject} ಅಲರ್ಜಿ. ಅವರಿಗಾಗಿ ಎಂದು ಹೇಳುವ ತಿನಿಸುಗಳಿಗೆ ಅನ್ವಯಿಸುತ್ತೇನೆ."),
    "d_noted_intolerance": ("Noted: {subject} intolerance. I'll ask the kitchen to leave it out where they can.",
                            "नोट किया: {subject} इनटॉलरेंस। जहाँ संभव हो, किचन से इसे हटाने को कहूँगा।",
                            "ಗಮನಿಸಿದೆ: {subject} ಅಸಹಿಷ್ಣುತೆ. ಸಾಧ್ಯವಿರುವಲ್ಲಿ ಅದನ್ನು ಬಿಡಲು ಅಡುಗೆಮನೆಗೆ ಹೇಳುತ್ತೇನೆ."),
    "d_noted_diet": ("Noted: {subject}. I'll keep to {subject} options.", "नोट किया: {subject}। मैं {subject} विकल्प ही सुझाऊँगा।",
                     "ಗಮನಿಸಿದೆ: {subject}. {subject} ಆಯ್ಕೆಗಳನ್ನೇ ಸೂಚಿಸುತ್ತೇನೆ."),
    "d_noted_exclusion": ("Noted: no {subject} in your food.", "नोट किया: आपके खाने में {subject} नहीं।",
                          "ಗಮನಿಸಿದೆ: ನಿಮ್ಮ ಊಟದಲ್ಲಿ {subject} ಬೇಡ."),
    "d_noted_dislike": ("Noted: I'll avoid {subject} for you.", "नोट किया: आपके लिए {subject} से बचूँगा।",
                        "ಗಮನಿಸಿದೆ: ನಿಮಗೆ {subject} ತಪ್ಪಿಸುತ್ತೇನೆ."),
    "d_noted_low_oil": ("Noted: less oil where the kitchen can.", "नोट किया: जहाँ हो सके कम तेल।",
                        "ಗಮನಿಸಿದೆ: ಸಾಧ್ಯವಿರುವಲ್ಲಿ ಕಡಿಮೆ ಎಣ್ಣೆ."),
    "d_noted_limit": ("Noted: {kcal} kcal for this meal.", "नोट किया: इस भोजन के लिए {kcal} kcal।",
                      "ಗಮನಿಸಿದೆ: ಈ ಊಟಕ್ಕೆ {kcal} kcal."),
    "d_noted_limit_cart": ("Noted: {kcal} kcal for this meal. Your order so far is about {cart} kcal.",
                           "नोट किया: इस भोजन के लिए {kcal} kcal। अब तक का ऑर्डर लगभग {cart} kcal है।",
                           "ಗಮನಿಸಿದೆ: ಈ ಊಟಕ್ಕೆ {kcal} kcal. ಇದುವರೆಗಿನ ಆರ್ಡರ್ ಸುಮಾರು {cart} kcal."),
    "d_retracted": ("Noted, I've removed {subject}.", "ठीक है, {subject} हटा दिया।", "ಸರಿ, {subject} ತೆಗೆದುಹಾಕಿದೆ."),
    "d_reset": ("Done, I've cleared your dietary notes.", "ठीक है, आपकी आहार संबंधी बातें हटा दीं।",
                "ಸರಿ, ನಿಮ್ಮ ಆಹಾರ ಟಿಪ್ಪಣಿಗಳನ್ನು ತೆಗೆದುಹಾಕಿದೆ."),
    "d_ask_allergen": ("Which allergen should I avoid?", "किस चीज़ से एलर्जी है, जिससे बचना है?", "ಯಾವುದರ ಅಲರ್ಜಿ, ಯಾವುದನ್ನು ತಪ್ಪಿಸಬೇಕು?"),
    "d_cart_notes": ("I've added {notes} to the {item} in your order.", "आपके ऑर्डर के {item} पर {notes} जोड़ दिया।",
                     "ನಿಮ್ಮ ಆರ್ಡರ್‌ನ {item}ಗೆ {notes} ಸೇರಿಸಿದೆ."),
    "d_cart_conflict": ("The {item} in your order has {why}, which can't be taken out.",
                        "आपके ऑर्डर के {item} में {why} है, जिसे हटाया नहीं जा सकता।",
                        "ನಿಮ್ಮ ಆರ್ಡರ್‌ನ {item}ನಲ್ಲಿ {why} ಇದೆ; ಅದನ್ನು ತೆಗೆಯಲಾಗದು."),
    "d_rec": ("I'd suggest {options}.", "मेरा सुझाव: {options}।", "ನನ್ನ ಸಲಹೆ: {options}."),
    "d_rec_one": ("I'd suggest {options}.", "मेरा सुझाव: {options}।", "ನನ್ನ ಸಲಹೆ: {options}."),
    "d_rec_note": ("{item} can be made {notes}", "{item} {notes} बन सकता है", "{item} {notes} ಮಾಡಬಹುದು"),
    "d_none": ("Nothing on the menu meets all of that.", "मेन्यू में ऐसा कोई व्यंजन नहीं जो ये सब पूरा करे।",
               "ಇವೆಲ್ಲವನ್ನೂ ಪೂರೈಸುವ ತಿನಿಸು ಮೆನುವಿನಲ್ಲಿ ಇಲ್ಲ."),
    "d_closest": ("The closest is {item}: {why}.", "सबसे नज़दीक {item} है: {why}।", "ಹತ್ತಿರದ್ದು {item}: {why}."),
    "d_demo": ("These are demonstration estimates; staff can confirm.", "ये अनुमानित डेमो आँकड़े हैं; स्टाफ पुष्टि कर सकते हैं।",
               "ಇವು ಅಂದಾಜು ಡೆಮೊ ಅಂಕಿಗಳು; ಸಿಬ್ಬಂದಿ ಖಚಿತಪಡಿಸಬಹುದು."),
    "d_demo_facts": ("This is demonstration data, so please confirm with staff.",
                     "यह डेमो जानकारी है, कृपया स्टाफ से पुष्टि करें।",
                     "ಇದು ಡೆಮೊ ಮಾಹಿತಿ, ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಖಚಿತಪಡಿಸಿ."),
    "d_estimate_facts": ("This is the restaurant's own record; staff can confirm.",
                         "यह रेस्टोरेंट का अपना रिकॉर्ड है; स्टाफ पुष्टि कर सकते हैं।",
                         "ಇದು ರೆಸ್ಟೋರೆಂಟ್‌ನ ದಾಖಲೆ; ಸಿಬ್ಬಂದಿ ಖಚಿತಪಡಿಸಬಹುದು."),
    "d_restaurant_estimate": ("These are the restaurant's estimates.", "ये रेस्टोरेंट के अनुमान हैं।", "ಇವು ರೆಸ್ಟೋರೆಂಟ್‌ನ ಅಂದಾಜುಗಳು."),
    "d_value": ("{item}: {values}", "{item}: {values}", "{item}: {values}"),
    "d_value_servings": ("{count} servings of {item}: {values}", "{item} की {count} सर्विंग: {values}",
                         "{item} {count} ಸರ್ವಿಂಗ್: {values}"),
    "d_unknown_value": ("The restaurant hasn't provided the {what} for {item}.", "रेस्टोरेंट ने {item} की {what} जानकारी नहीं दी है।",
                        "{item}ನ {what} ಮಾಹಿತಿಯನ್ನು ರೆಸ್ಟೋರೆಂಟ್ ನೀಡಿಲ್ಲ."),
    "d_cart_total": ("Your order is about {value} in total.", "आपका पूरा ऑर्डर लगभग {value} है।", "ನಿಮ್ಮ ಒಟ್ಟು ಆರ್ಡರ್ ಸುಮಾರು {value}."),
    "d_cart_partial": ("The known part of your order is about {value}. {items} has no recorded {what}, so the full total isn't available.",
                       "ऑर्डर का ज्ञात हिस्सा लगभग {value} है। {items} की {what} दर्ज नहीं है, इसलिए पूरा कुल उपलब्ध नहीं।",
                       "ಆರ್ಡರ್‌ನ ತಿಳಿದ ಭಾಗ ಸುಮಾರು {value}. {items}ನ {what} ದಾಖಲಾಗಿಲ್ಲ, ಹಾಗಾಗಿ ಪೂರ್ಣ ಒಟ್ಟು ಲಭ್ಯವಿಲ್ಲ."),
    "d_empty_order": ("Your order is empty.", "आपका ऑर्डर खाली है।", "ನಿಮ್ಮ ಆರ್ಡರ್ ಖಾಲಿ ಇದೆ."),
    "d_limit_left": ("That leaves about {left} kcal of your {limit} kcal.", "आपकी {limit} kcal में से लगभग {left} kcal बचती हैं।",
                     "ನಿಮ್ಮ {limit} kcal ನಲ್ಲಿ ಸುಮಾರು {left} kcal ಉಳಿಯುತ್ತದೆ."),
    "d_limit_over": ("That's about {over} kcal over your {limit} kcal limit.", "यह आपकी {limit} kcal सीमा से लगभग {over} kcal ज़्यादा है।",
                     "ಇದು ನಿಮ್ಮ {limit} kcal ಮಿತಿಗಿಂತ ಸುಮಾರು {over} kcal ಹೆಚ್ಚು."),
    "d_limit_over_order": ("Your order is now about {total} kcal, over your {limit} kcal limit.",
                           "आपका ऑर्डर अब लगभग {total} kcal है, आपकी {limit} kcal सीमा से ज़्यादा।",
                           "ನಿಮ್ಮ ಆರ್ಡರ್ ಈಗ ಸುಮಾರು {total} kcal, ನಿಮ್ಮ {limit} kcal ಮಿತಿಗಿಂತ ಹೆಚ್ಚು."),
    "d_limit_unknown_order": ("I can't check your {limit} kcal limit fully: {items} has no recorded calories.",
                              "आपकी {limit} kcal सीमा पूरी तरह नहीं जाँच सकता: {items} की कैलोरी दर्ज नहीं है।",
                              "ನಿಮ್ಮ {limit} kcal ಮಿತಿಯನ್ನು ಪೂರ್ತಿ ಪರಿಶೀಲಿಸಲಾಗದು: {items}ನ ಕ್ಯಾಲೊರಿ ದಾಖಲಾಗಿಲ್ಲ."),
    "d_budget_over_order": ("Your order is now {total}, over your {limit} budget.", "आपका ऑर्डर अब {total} है, आपके {limit} बजट से ज़्यादा।",
                            "ನಿಮ್ಮ ಆರ್ಡರ್ ಈಗ {total}, ನಿಮ್ಮ {limit} ಬಜೆಟ್‌ಗಿಂತ ಹೆಚ್ಚು."),
    "d_compare": ("{winner} has {direction} {what}: {values}.", "{winner} में {what} {direction} है: {values}।",
                  "{winner}ನಲ್ಲಿ {what} {direction}: {values}."),
    "d_compare_tie": ("They have about the same {what}: {values}.", "दोनों में {what} लगभग बराबर है: {values}।",
                      "ಎರಡರಲ್ಲೂ {what} ಸುಮಾರು ಸಮ: {values}."),
    "d_menu_extreme": ("{item} has the {direction} {what}: {value}.", "{item} में सबसे {direction} {what} है: {value}।",
                       "{item}ನಲ್ಲಿ ಅತ್ಯಂತ {direction} {what}: {value}."),
    "more": ("more", "ज़्यादा", "ಹೆಚ್ಚು"), "less": ("less", "कम", "ಕಡಿಮೆ"),
    "most": ("most", "ज़्यादा", "ಹೆಚ್ಚು"), "least": ("least", "कम", "ಕಡಿಮೆ"),
    "d_contains_yes": ("Yes, {item} has {subject} ({where}).", "हाँ, {item} में {subject} है ({where})।", "ಹೌದು, {item}ನಲ್ಲಿ {subject} ಇದೆ ({where})."),
    "d_contains_may": ("{item} may contain {subject} ({where}).", "{item} में {subject} हो सकता है ({where})।",
                       "{item}ನಲ್ಲಿ {subject} ಇರಬಹುದು ({where})."),
    "d_contains_no": ("{item}'s recorded recipe has no {subject}.", "{item} की दर्ज रेसिपी में {subject} नहीं है।",
                      "{item}ನ ದಾಖಲಾದ ಪಾಕವಿಧಾನದಲ್ಲಿ {subject} ಇಲ್ಲ."),
    "d_contains_unknown": ("The restaurant hasn't recorded complete ingredient information for {item}, so I can't confirm whether it has {subject}; please check with staff.",
                           "रेस्टोरेंट ने {item} की पूरी सामग्री दर्ज नहीं की है, इसलिए {subject} के बारे में पक्का नहीं कह सकता; कृपया स्टाफ से पूछें।",
                           "{item}ನ ಪೂರ್ಣ ಪದಾರ್ಥ ಮಾಹಿತಿ ದಾಖಲಾಗಿಲ್ಲ, ಹಾಗಾಗಿ {subject} ಇದೆಯೇ ಎಂದು ಖಚಿತಪಡಿಸಲಾಗದು; ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ."),
    "d_suits": ("{item} is recorded as {diet}.", "{item} {diet} के रूप में दर्ज है।", "{item} {diet} ಎಂದು ದಾಖಲಾಗಿದೆ."),
    "d_suits_with": ("{item} can be made {diet} with {notes}; that's a request to the kitchen.",
                     "{item} {notes} के साथ {diet} बन सकता है; यह किचन से अनुरोध है।",
                     "{item} ಅನ್ನು {notes} ಜೊತೆ {diet} ಆಗಿ ಮಾಡಬಹುದು; ಇದು ಅಡುಗೆಮನೆಗೆ ವಿನಂತಿ."),
    "d_suits_no": ("{item} isn't {diet}: it has {why}.", "{item} {diet} नहीं है: इसमें {why} है।",
                   "{item} {diet} ಅಲ್ಲ: ಇದರಲ್ಲಿ {why} ಇದೆ."),
    "d_suits_unknown": ("The restaurant hasn't recorded whether {item} is {diet}, so please check with staff.",
                        "रेस्टोरेंट ने दर्ज नहीं किया है कि {item} {diet} है या नहीं, कृपया स्टाफ से पूछें।",
                        "{item} {diet} ಆಗಿದೆಯೇ ಎಂದು ದಾಖಲಾಗಿಲ್ಲ, ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ."),
    "d_offer_anyway": ("Shall I add it as it is?", "क्या इसे वैसे ही जोड़ दूँ?", "ಇದ್ದಂತೆಯೇ ಸೇರಿಸಲೇ?"),
    "d_rec_allergy": ("I can't promise any dish is free of {subject}; staff and the kitchen verify it when you order.",
                      "मैं किसी व्यंजन के {subject}-मुक्त होने का वादा नहीं कर सकता; ऑर्डर पर स्टाफ और किचन जाँचेंगे।",
                      "ಯಾವುದೇ ತಿನಿಸಿನಲ್ಲಿ {subject} ಇಲ್ಲವೆಂದು ಭರವಸೆ ಕೊಡಲಾಗದು; ಆರ್ಡರ್ ಮಾಡಿದಾಗ ಸಿಬ್ಬಂದಿ ಮತ್ತು ಅಡುಗೆಮನೆ ಪರಿಶೀಲಿಸುತ್ತಾರೆ."),
    "d_verify_hint": ("With an allergy, please verify with staff; the kitchen also checks before preparing.",
                      "एलर्जी हो तो कृपया स्टाफ से पुष्टि करें; किचन बनाने से पहले भी जाँचेगा।",
                      "ಅಲರ್ಜಿ ಇದ್ದರೆ ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಖಚಿತಪಡಿಸಿ; ತಯಾರಿಸುವ ಮೊದಲು ಅಡುಗೆಮನೆಯೂ ಪರಿಶೀಲಿಸುತ್ತದೆ."),
    "d_ingredients": ("{item}: {ingredients}.", "{item}: {ingredients}।", "{item}: {ingredients}."),
    "d_allergens": ("{item}: recorded allergens {allergens}.", "{item}: दर्ज एलर्जेन {allergens}।", "{item}: ದಾಖಲಾದ ಅಲರ್ಜಿಕಾರಕಗಳು {allergens}."),
    "d_allergens_none": ("{item}: no allergens recorded.", "{item}: कोई एलर्जेन दर्ज नहीं।", "{item}: ಯಾವುದೇ ಅಲರ್ಜಿಕಾರಕ ದಾಖಲಾಗಿಲ್ಲ."),
    "d_incomplete": ("The restaurant marks this information as incomplete, so please check with staff.",
                     "रेस्टोरेंट के अनुसार यह जानकारी अधूरी है, कृपया स्टाफ से पूछें।",
                     "ಈ ಮಾಹಿತಿ ಅಪೂರ್ಣ ಎಂದು ರೆಸ್ಟೋರೆಂಟ್ ಹೇಳಿದೆ, ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ."),
    "d_method": ("{item} is {method}.", "{item} {method} है।", "{item} {method}."),
    "d_method_unknown": ("The restaurant hasn't recorded how {item} is cooked.", "रेस्टोरेंट ने दर्ज नहीं किया कि {item} कैसे बनता है।",
                         "{item} ಹೇಗೆ ಬೇಯಿಸಲಾಗುತ್ತದೆ ಎಂದು ದಾಖಲಾಗಿಲ್ಲ."),
    "d_flour": ("{item} is made with {flour}.", "{item} {flour} से बनता है।", "{item} {flour}ನಿಂದ ಮಾಡಲಾಗುತ್ತದೆ."),
    "d_flour_unknown": ("The restaurant hasn't provided the flour information for {item}.", "रेस्टोरेंट ने {item} के आटे की जानकारी नहीं दी है।",
                        "{item}ನ ಹಿಟ್ಟಿನ ಮಾಹಿತಿಯನ್ನು ರೆಸ್ಟೋರೆಂಟ್ ನೀಡಿಲ್ಲ."),
    "d_flour_wheat": ("{item} uses wheat flour; the restaurant hasn't said whether it's atta or maida.",
                      "{item} में गेहूँ का आटा है; रेस्टोरेंट ने नहीं बताया कि आटा है या मैदा।",
                      "{item}ನಲ್ಲಿ ಗೋಧಿ ಹಿಟ್ಟು ಇದೆ; ಅದು ಆಟಾ ಅಥವಾ ಮೈದಾ ಎಂದು ತಿಳಿಸಿಲ್ಲ."),
    "d_base": ("{item} is made from {base}.", "{item} {base} से बनता है।", "{item} {base}ನಿಂದ ಮಾಡಲಾಗುತ್ತದೆ."),
    "d_marinade": ("{item}'s marinade: {marinade}.", "{item} का मैरिनेड: {marinade}।", "{item}ನ ಮ್ಯಾರಿನೇಡ್: {marinade}."),
    "d_marinade_none": ("{item} has no marinade recorded.", "{item} का कोई मैरिनेड दर्ज नहीं है।", "{item}ಗೆ ಯಾವುದೇ ಮ್ಯಾರಿನೇಡ್ ದಾಖಲಾಗಿಲ್ಲ."),
    "d_can_yes": ("Yes, {item} can be made with {note}.", "हाँ, {item} {note} के साथ बन सकता है।", "ಹೌದು, {item} {note} ಆಗಿ ಮಾಡಬಹುದು."),
    "d_can_sub": ("Yes: for {note}, the kitchen makes {item} with {replacement}.", "हाँ: {note} के लिए किचन {item} में {replacement} इस्तेमाल करता है।",
                  "ಹೌದು: {note}ಗಾಗಿ ಅಡುಗೆಮನೆ {item}ಗೆ {replacement} ಬಳಸುತ್ತದೆ."),
    "d_can_ask": ("I can send {note} to the kitchen as a request for {item}; it isn't a standard option.",
                  "{item} के लिए {note} किचन को अनुरोध के रूप में भेज सकता हूँ; यह सामान्य विकल्प नहीं है।",
                  "{item}ಗೆ {note} ಅನ್ನು ಅಡುಗೆಮನೆಗೆ ವಿನಂತಿಯಾಗಿ ಕಳುಹಿಸಬಹುದು; ಇದು ಸಾಮಾನ್ಯ ಆಯ್ಕೆಯಲ್ಲ."),
    "d_can_no": ("{item} can't be made with {note}: {ingredient} is part of the dish.", "{item} {note} नहीं बन सकता: {ingredient} व्यंजन का हिस्सा है।",
                 "{item} {note} ಮಾಡಲಾಗದು: {ingredient} ತಿನಿಸಿನ ಭಾಗ."),
    "d_can_absent": ("{item} has no {subject} in its recorded recipe.", "{item} की दर्ज रेसिपी में {subject} नहीं है।",
                     "{item}ನ ದಾಖಲಾದ ಪಾಕವಿಧಾನದಲ್ಲಿ {subject} ಇಲ್ಲ."),
    "d_offer_that_way": ("Shall I add one that way?", "क्या एक ऐसे ही जोड़ दूँ?", "ಒಂದನ್ನು ಹಾಗೆಯೇ ಸೇರಿಸಲೇ?"),
    # A request recorded for the kitchen, never a claim that the dish already changed ("now has no garlic").
    "d_line_notes": ("Done: for your {item}, I've asked the kitchen for {notes}.",
                     "हो गया: आपके {item} के लिए किचन से {notes} कहा है।",
                     "ಆಯಿತು: ನಿಮ್ಮ {item}ಗೆ {notes} ಎಂದು ಅಡುಗೆಮನೆಗೆ ಹೇಳಿದ್ದೇನೆ."),
    "d_line_plain": ("Done: your {item} is back to the usual preparation.", "हो गया: आपका {item} अब सामान्य तरीके से बनेगा।",
                     "ಆಯಿತು: ನಿಮ್ಮ {item} ಈಗ ಸಾಮಾನ್ಯ ರೀತಿಯಲ್ಲಿ."),
    "d_available": ("Yes, we have {item} for {price}.", "हाँ, {item} है, {price} का।", "ಹೌದು, {item} ಇದೆ, {price}."),
    "d_available_generic": ("Yes: {items}.", "हाँ: {items}।", "ಹೌದು: {items}."),
    "d_unavailable": ("We have {item}, but it's unavailable right now.", "{item} हमारे पास है, पर अभी उपलब्ध नहीं।",
                      "{item} ನಮ್ಮಲ್ಲಿದೆ, ಆದರೆ ಈಗ ಲಭ್ಯವಿಲ್ಲ."),
    "d_unavailable_alt": ("We have {item}, but it's unavailable right now. {alt} is available.",
                          "{item} हमारे पास है, पर अभी उपलब्ध नहीं। {alt} उपलब्ध है।",
                          "{item} ನಮ್ಮಲ್ಲಿದೆ, ಆದರೆ ಈಗ ಲಭ್ಯವಿಲ್ಲ. {alt} ಲಭ್ಯವಿದೆ."),
    "d_unknown_dish": ("Sorry, we don't have {dish}.", "माफ़ कीजिए, {dish} हमारे पास नहीं है।", "ಕ್ಷಮಿಸಿ, {dish} ನಮ್ಮಲ್ಲಿ ಇಲ್ಲ."),
    "d_unknown_dish_alt": ("Sorry, we don't have {dish}. We do have {alt}, though.", "माफ़ कीजिए, {dish} नहीं है। पर {alt} है।",
                           "ಕ್ಷಮಿಸಿ, {dish} ಇಲ್ಲ. ಆದರೆ {alt} ಇದೆ."),
    "d_similar": ("We have {item} for {price}.", "हमारे पास {item} है, {price} का।", "ನಮ್ಮಲ್ಲಿ {item} ಇದೆ, {price}."),
    "d_after_notes": ("For your {item}, I've asked for {notes}.", "आपके {item} के लिए {notes} कहा है।",
                      "ನಿಮ್ಮ {item}ಗೆ {notes} ಎಂದು ಹೇಳಿದ್ದೇನೆ."),
    "d_after_usual": ("Its usual recipe has {why}.", "इसकी सामान्य रेसिपी में {why} होता है।", "ಇದರ ಸಾಮಾನ್ಯ ಪಾಕವಿಧಾನದಲ್ಲಿ {why} ಇದೆ."),
    "d_after_request": ("That's a request to the kitchen.", "यह किचन से अनुरोध है।", "ಇದು ಅಡುಗೆಮನೆಗೆ ವಿನಂತಿ."),
    "d_after_sub": ("The kitchen uses {replacement} instead of {ingredient}.", "किचन {ingredient} की जगह {replacement} इस्तेमाल करता है।",
                    "ಅಡುಗೆಮನೆ {ingredient} ಬದಲು {replacement} ಬಳಸುತ್ತದೆ."),
    "d_after_allergy": ("The {subject} allergy is flagged on the {item}: the kitchen must verify it before preparing.",
                        "{item} पर {subject} एलर्जी दर्ज है: बनाने से पहले किचन इसे जाँचेगा।",
                        "{item}ಗೆ {subject} ಅಲರ್ಜಿ ದಾಖಲಾಗಿದೆ: ತಯಾರಿಸುವ ಮೊದಲು ಅಡುಗೆಮನೆ ಪರಿಶೀಲಿಸಬೇಕು."),
    "d_after_allergy_ok": ("Your {subject} allergy is noted for the kitchen.", "आपकी {subject} एलर्जी किचन के लिए दर्ज है।",
                           "ನಿಮ್ಮ {subject} ಅಲರ್ಜಿ ಅಡುಗೆಮನೆಗಾಗಿ ದಾಖಲಾಗಿದೆ."),
    "d_after_diet_unknown": ("The restaurant hasn't recorded whether {item} is {subject}; I've noted {subject} for the kitchen.",
                             "रेस्टोरेंट ने दर्ज नहीं किया कि {item} {subject} है या नहीं; किचन के लिए {subject} नोट कर दिया।",
                             "{item} {subject} ಹೌದೋ ಎಂದು ದಾಖಲಾಗಿಲ್ಲ; ಅಡುಗೆಮನೆಗಾಗಿ {subject} ಗುರುತಿಸಿದೆ."),
    "d_conflict": ("{item} is made with {why}, which can't be left out, so it doesn't suit your {subject}.",
                   "{item} {why} से बनता है, जिसे हटाया नहीं जा सकता, इसलिए यह आपकी {subject} के अनुकूल नहीं।",
                   "{item} {why}ನಿಂದ ಮಾಡಲಾಗುತ್ತದೆ, ಅದನ್ನು ಬಿಡಲಾಗದು; ಹಾಗಾಗಿ ನಿಮ್ಮ {subject}ಗೆ ಹೊಂದುವುದಿಲ್ಲ."),
    "d_rec_usual": ("{item}'s usual recipe has {why}; the kitchen can use {replacement} instead",
                    "{item} की सामान्य रेसिपी में {why} होता है; किचन इसकी जगह {replacement} इस्तेमाल कर सकता है",
                    "{item}ನ ಸಾಮಾನ್ಯ ಪಾಕವಿಧಾನದಲ್ಲಿ {why} ಇದೆ; ಬದಲಿಗೆ ಅಡುಗೆಮನೆ {replacement} ಬಳಸಬಹುದು"),
    "d_rec_request": ("{item}'s usual recipe has {why}; I'd ask the kitchen for {notes}",
                      "{item} की सामान्य रेसिपी में {why} होता है; मैं किचन से {notes} कहूँगा",
                      "{item}ನ ಸಾಮಾನ್ಯ ಪಾಕವಿಧಾನದಲ್ಲಿ {why} ಇದೆ; ಅಡುಗೆಮನೆಗೆ {notes} ಎಂದು ಹೇಳುತ್ತೇನೆ"),
    "r_allergy": ("{subject} allergy", "{subject} एलर्जी", "{subject} ಅಲರ್ಜಿ"),
    "r_intolerance": ("{subject} intolerance", "{subject} इनटॉलरेंस", "{subject} ಅಸಹಿಷ್ಣುತೆ"),
    "r_diet": ("{subject} diet", "{subject} आहार", "{subject} ಆಹಾರ"),
    "r_exclusion": ("no-{subject} request", "बिना {subject} की ज़रूरत", "{subject} ಬೇಡ ಎಂಬ ಕೋರಿಕೆ"),
    "d_conflict_diet": ("{item} isn't {subject}.", "{item} {subject} नहीं है।", "{item} {subject} ಅಲ್ಲ."),
    "d_conflict_alt": ("{alt} would suit you instead. Shall I add that?", "इसकी जगह {alt} ठीक रहेगा। वह जोड़ दूँ?",
                       "ಬದಲಿಗೆ {alt} ಸೂಕ್ತ. ಅದನ್ನು ಸೇರಿಸಲೇ?"),
    "d_conflict_insist": ("If you still want it, say so and I'll note your {subject} for the kitchen.",
                          "फिर भी चाहिए तो बताइए, मैं किचन के लिए आपकी {subject} नोट कर दूँगा।",
                          "ಆದರೂ ಬೇಕಾದರೆ ಹೇಳಿ, ಅಡುಗೆಮನೆಗಾಗಿ ನಿಮ್ಮ {subject} ಗುರುತಿಸುತ್ತೇನೆ."),
    "d_dropped_note": ("{note} doesn't apply to {item}, so I left it off.", "{item} पर {note} लागू नहीं होता, इसलिए छोड़ दिया।",
                       "{item}ಗೆ {note} ಅನ್ವಯಿಸುವುದಿಲ್ಲ, ಹಾಗಾಗಿ ಬಿಟ್ಟಿದ್ದೇನೆ."),
    "d_review_allergy": ("The kitchen will verify your allergy before preparing {items}.", "{items} बनाने से पहले किचन आपकी एलर्जी जाँचेगा।",
                         "{items} ತಯಾರಿಸುವ ಮೊದಲು ಅಡುಗೆಮನೆ ನಿಮ್ಮ ಅಲರ್ಜಿ ಪರಿಶೀಲಿಸುತ್ತದೆ."),
    "d_which_dish": ("Which dish do you mean?", "कौन सा व्यंजन?", "ಯಾವ ತಿನಿಸು?"),
    "d_noted_short": ("Noted.", "नोट किया।", "ಗಮನಿಸಿದೆ."),
    "d_per_serving": ("per {unit}", "प्रति {unit}", "ಪ್ರತಿ {unit}"),
    # A known preparation the restaurant has not approved for that dish: kept with the line, never promised.
    "kitchen_to_confirm": ("kitchen to confirm", "किचन पुष्टि करेगा", "ಅಡುಗೆಮನೆ ಖಚಿತಪಡಿಸುತ್ತದೆ"),
}

# Restaurant preparation options (docs/REAL_WORLD_VOICE.md, "Preparation notes"). Which apply to which dish is the
# restaurant's own menu configuration (menu_items.customizations, edited on the Manage screen); DineFlow never assumes
# an option fits every dish. Order matters for reading: "less sugar" is checked before "no sugar".
PREPARATION_CODES = ("mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney")
# A cart line whose preparation is a known option the dish does not list is stored as "ask:<code>": the kitchen sees
# it marked "kitchen to confirm" and the customer is told it is not guaranteed.
ASK_PREFIX = "ask:"
# An unlisted option is only passed on for the kitchen to confirm when the restaurant's own ingredient list for the dish
# contains what the option is about ("no onion" for a biryani made with onion). DineFlow adds no ingredient knowledge
# of its own: "less spicy idli" (rice, urad dal, coconut) is refused as before.
PREPARATION_SUBJECTS = {"mild": ("chilli", "chili", "pepper", "spice", "spices", "masala"),
                        "extra_spicy": ("chilli", "chili", "pepper", "spice", "spices", "masala"),
                        "no_onion": ("onion",), "less_sugar": ("sugar",), "no_sugar": ("sugar",), "sweet": ("sugar",),
                        "salted": ("salt",), "extra_chutney": ("chutney",)}


def preparation_code(instruction):
    """("salted", True) for an approved stored preparation, ("no_onion", False) for "ask:no_onion"."""
    instruction = instruction or ""
    if instruction.startswith(ASK_PREFIX):
        return instruction[len(ASK_PREFIX):], False
    return instruction, True

WORDS = {
    "confirm": "yes confirm|yes confirm my order|yes place it|yes place my order|हाँ कन्फर्म|हां कंफर्म|हाँ पुष्टि करें|हाँ ऑर्डर कन्फर्म करो|haan confirm|han confirm|ಹೌದು ದೃಢೀಕರಿಸಿ|ಹೌದು ಕನ್ಫರ್ಮ್|haudu confirm|हाँ ऑर्डर की पुष्टि करें|हाँ मेरा ऑर्डर कन्फर्म करें|हां ऑर्डर कन्फर्म|haan order confirm karo|haan order confirm kijiye|ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ|ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ|haudu order confirm maadi|haudu drudhikarisi",
    "cancel": "no|no cancel|cancel confirmation|do not confirm|don t confirm|don't confirm|नहीं|कन्फर्म मत करो|पुष्टि रद्द|रद्द करो|ಇಲ್ಲ|ದೃಢೀಕರಣ ರದ್ದು|confirm mat karo",
    # A placed order (not a review): accepted only for the session's own order while the kitchen has not
    # started it (ordering.CUSTOMER_CANCEL_SECONDS). Hindi and Kannada entries need native review.
    "cancel_order": "cancel my order|cancel the order|cancel order|please cancel my order|i want to cancel my order|cancel my last order|मेरा ऑर्डर कैंसल करो|ऑर्डर कैंसल करो|ऑर्डर रद्द करो|मेरा ऑर्डर रद्द करो|ऑर्डर रद्द कर दो|order cancel karo|ನನ್ನ ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ|ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ|ಆರ್ಡರ್ ಕ್ಯಾನ್ಸಲ್ ಮಾಡಿ|order cancel maadi",
    "clear": "clear cart|clear my cart|remove everything|empty cart|remove all items|कार्ट खाली करो|सब हटाओ|ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಿ|ಎಲ್ಲಾ ತೆಗೆದುಹಾಕಿ",
    "status": "order status|is my order ready|order ready|where is my order|ऑर्डर तैयार|ऑर्डर की स्थिति|ಆರ್ಡರ್ ಸಿದ್ಧ|ಆರ್ಡರ್ ಸ್ಥಿತಿ|order taiyar|ऑर्डर रेडी है|order ready hai|ಆರ್ಡರ್ ಸಿದ್ಧವಾಗಿದೆಯಾ|ಆರ್ಡರ್ ರೆಡಿಯಾಗಿದೆಯಾ|order ready aayta|order siddhava",
    "review": "confirm my order|confirm order|place my order|place order|checkout|ऑर्डर कन्फर्म|ऑर्डर कंफर्म|ऑर्डर की पुष्टि|order confirm karo|order pakka karo|ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ|ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್|order confirm maadi|ऑर्डर कनफर्म|ऑर्डर पुष्टि|ऑर्डर कन्फर्म करें|order confirm karu|order confirm kijiye|ಆರ್ಡರನ್ನು ದೃಢೀಕರಿಸಿ|ಆರ್ಡರ್ ಖಚಿತಪಡಿಸಿ|order drudhikarisi",
    "total": "total|how much is my order|कुल|टोटल|कितने का हुआ|kitna hua|ಒಟ್ಟು|ಟೋಟಲ್|ottu|कितना हुआ|kitna hua|total kitna|otta eshtu|ottu eshtu",
    "cart": "cart|view order|show my order|मेरा ऑर्डर|कार्ट|ನನ್ನ ಆರ್ಡರ್|ಕಾರ್ಟ್",
    "remove": "remove|delete|take off|हटाओ|हटा दो|nikalo|hatao|ತೆಗೆದುಹಾಕಿ|ತೆಗೆದು ಹಾಕಿ|tegeduhaki|हटा दीजिए|हटा दें|हटाइए|हटाना|hata dijiye|hata do|ತೆಗೆದುಹಾಕು|ತೆಗೆದು ಹಾಕು|ತೆಗೆಯಿರಿ|tegedu haaki|tegedu haki",
    "quantity": "change quantity|set quantity|change to|increase to|decrease to|make it|कर दो|मात्रा|ಪ್ರಮಾಣ|quantity|मात्रा बदलो|quantity karo|sankhya|ಪ್ರಮಾಣವನ್ನು|ಸಂಖ್ಯೆ|quantity maadi|pramana",
    "add": "add|give|want|order|get me|i ll have|i will have|i d like|i would like|चाहिए|चाहता|दे दो|दोनों दो|दीजिए|देना|जोड़ो|chahiye|de do|dijiye|ಕೊಡಿ|ಬೇಕು|ಸೇರಿಸಿ|kodi|beku|hakki|दीजिये|दें|दे दें|देना|jodo|chahie|kodu|serisi",
    "allergy": "allergy|allergic|allergen|allergens|cross contamination|एलर्जी|ಅಲರ್ಜಿ",
    # Dietary suitability the menu does not record: answered only with recorded ingredients/allergens + staff.
    "dietary_safety": ("jain|vegan|gluten|gluten free|peanut|peanuts|nut|nuts|tree nut|tree nuts|halal|lactose|"
                       "dairy free|calorie|calories|kcal|nutrition|nutritional|keto|diabetic|"
                       "जैन|वीगन|ग्लूटेन|मूंगफली|कैलोरी|ಜೈನ|ವೀಗನ್|ಗ್ಲುಟನ್|ಕಡಲೆಕಾಯಿ|ಕ್ಯಾಲೊರಿ"),
    "ingredients": "ingredients|contains|made of|made with|is there|सामग्री|में क्या है|पड़ा है|पड़ता है|ಪದಾರ್ಥ|ಪದಾರ್ಥಗಳು|ಇದರಲ್ಲಿ|मसाले कौन|ಇರುವ ಪದಾರ್ಥ|ಪದಾರ್ಥಗಳಿವೆ|ಪದಾರ್ಥಗಳೇನು|padarthagalu",
    "price": "price|cost|how much|दाम|कीमत|कितने का|kitne ka|ಬೆಲೆ|ಎಷ್ಟು|bele",
    "availability": "available|availability|do you have|उपलब्ध|मिलता है|लभ्य|लಭ್ಯ|ಲಭ್ಯ|ಇದೆಯಾ|ideya",
    "recommend": "recommend|recommendation|suggest|something|सुझाव|बताओ|कुछ|suggest karo|ಸಲಹೆ|ಶಿಫಾರಸು|ತೋರಿಸಿ|torisi|enadaru|सुझाइए|सुझाएं|बताइए|बताएँ|sujhao|bataiye|ತೋರಿಸು|ಶಿಫಾರಸು ಮಾಡಿ|salahe",
    "browse": "menu|show me|what dishes|मेन्यू|मेनू|क्या है|ಮೆನು|ಮೆನುವಿನಲ್ಲಿ",
    "help": "help|what can i say|मदद|सहायता|ಸಹಾಯ",
    "hello": "hello|hi|hey|namaste|नमस्ते|ನಮಸ್ಕಾರ|namaskara",
    "veg": "vegetarian|veg|शाकाहारी|वेज|शाकाहार|ಸಸ್ಯಾಹಾರಿ|ವೆಜ್|veg khana|shakahari|शाकाहारी विकल्प|shakahari vikalp|sasyahari",
    "nonveg": "non veg|non vegetarian|meat dishes|मांसाहारी|नॉन वेज|ಮಾಂಸಾಹಾರಿ|ನಾನ್ ವೆಜ್|nonveg|maansahari|naanu veg beda|maamsahaari",
    "budget": "under|below|less than|up to|at most|budget|से कम|के नीचे|तक|के अंदर|se kam|tak|ಕ್ಕಿಂತ ಕಡಿಮೆ|ಒಳಗೆ|ರೂಪಾಯಿ ಒಳಗೆ|olage|से नीचे|के भीतर|rupaye se kam|ರೂಪಾಯಿಗಿಂತ ಕಡಿಮೆ|ರೂಪಾಯಿಗಿಂತ ಕಮ್ಮಿ|ಕಿಂತ ಕಡಿಮೆ|rupayi gintaa kadime|rupayi olage",
    "inclusive": "up to|at most|तक|tak|ಒಳಗೆ|olage",
    "breakfast": "breakfast|नाश्ता|उपाहार|ಬೆಳಗಿನ ಉಪಾಹಾರ|ತಿಂಡಿ",
    "starters": "starter|starters|स्टार्टर|स्टार्टर्स|ಸ್ಟಾರ್ಟರ್|ಸ್ಟಾರ್ಟರ್ಸ್",
    "mains": "main course|mains|मुख्य व्यंजन|ಮುಖ್ಯ ತಿನಿಸು",
    "beverages": "beverage|beverages|drinks|drink|something to drink|पेय|ಪಾನೀಯ|ಪಾನೀಯಗಳು",
    "desserts": "dessert|desserts|sweet dishes|मिठाई|ಸಿಹಿ ತಿಂಡಿ",
    "mild": "less spicy|mild|less spice|not spicy|no spicy|not too spicy|spicy less|less chilli|less chili|कम तीखा|कम मसाला|कम तीखी|kam teekha|kam tikha|ಕಡಿಮೆ ಖಾರ|ಖಾರ ಕಡಿಮೆ|kadime khara|khara kadime|मिर्च कम|कम मिर्च|kam mirch|mirch kam|ಖಾರ ಕಮ್ಮಿ|ಕಮ್ಮಿ ಖಾರ|kara kadime|kadime kara",
    "extra_spicy": "extra spicy|more spicy|ज़्यादा तीखा|ज्यादा तीखा|ಹೆಚ್ಚು ಖಾರ|hecchu khara",
    "no_onion": "no onion|without onion|बिना प्याज|बिना प्याज़|ಈರುಳ್ಳಿ ಬೇಡ|onion ke bina|प्याज के बिना|ಈರುಳ್ಳಿ ಇಲ್ಲದೆ|onion ಇಲ್ಲದೆ|onion illade|ಆನಿಯನ್ ಇಲ್ಲದೆ|ಆನಿಯನ್ ಬೇಡ|बिना ओनियन",
    "no_sugar": "no sugar|without sugar|बिना चीनी|ಸಕ್ಕರೆ ಬೇಡ|sugar free|sugarless|बिना शक्कर|चीनी नहीं|ಸಕ್ಕರೆ ಇಲ್ಲದೆ|ಸಕ್ಕರೆ ಹಾಕಬೇಡಿ|sugar ke bina|चीनी के बिना|शुगर के बिना|बिना शुगर|sugar ಇಲ್ಲದೆ|ಶುಗರ್ ಇಲ್ಲದೆ|sugar illade|ಶುಗರ್ ಬೇಡ|sugar ಬೇಡ",
    "less_sugar": "less sugar|little sugar|light sugar|half sugar|low sugar|sugar less please|कम चीनी|चीनी कम|कम शक्कर|शक्कर कम|kam cheeni|cheeni kam|kam chini|chini kam|kam sugar|sugar kam|ಕಡಿಮೆ ಸಕ್ಕರೆ|ಸಕ್ಕರೆ ಕಡಿಮೆ|kadime sakkare|sakkare kadime",
    "salted": "with salt|salted|salty|add salt|put salt|नमक वाला|नमक वाली|नमक डाल|नमक डालकर|नमक के साथ|with नमक|नमकीन|namak wala|namak wali|namak daal|namak ke saath|namkeen|ಉಪ್ಪು ಹಾಕಿ|ಉಪ್ಪು ಹಾಕಿದ|ಉಪ್ಪಿನ|uppu haaki|with ಉಪ್ಪು",
    "sweet": "make it sweet|sweet version|sweet one|sweet lime|sweet soda|sweetened|मीठा वाला|मीठी वाली|मीठा सोडा|मीठा बनाना|meetha wala|meethi wali|meetha soda|ಸಿಹಿ ಸೋಡಾ|ಸಿಹಿಯಾಗಿ|sihi soda",
    "extra_chutney": "extra chutney|more chutney|additional chutney|chutney extra|ज़्यादा चटनी|ज्यादा चटनी|एक्स्ट्रा चटनी|चटनी ज़्यादा|चटनी ज्यादा|extra chatni|zyada chutney|ಹೆಚ್ಚು ಚಟ್ನಿ|ಎಕ್ಸ್ಟ್ರಾ ಚಟ್ನಿ|ಚಟ್ನಿ ಹೆಚ್ಚು|hecchu chutney",
    "negated_add": "no need of|no need for|no need|no more|do not add|don t add|do not want|don t want|do not order|don t order|no order|मत देना|मत दीजिए|नहीं चाहिए|nahi chahiye|mat dijiye|ಕೊಡಬೇಡಿ|ಸೇರಿಸಬೇಡಿ|beda|ಬೇಡ|not ordering|didn t order|no need to add",
    "reference": "it|them|that one|same|इसे|उसको|वही|isko|adannu|ಅದನ್ನು|ಅದೇ",
    "first": "first|पहला|पहली|pehla|ಮೊದಲ|ಮೊದಲನೆಯದು|modala",
    "second": "second|दूसरा|दूसरी|doosra|ಎರಡನೆಯದು|eradane",
    "third": "third|तीसरा|तीसरी|teesra|ಮೂರನೆಯದು|moorane",
    "generic_dosa": "dosa|dosas|dose|डोसा|दोसा|दोस|ಡೋಸೆ|ದೋಸೆ|ದೋಸಾ|डोसे|दोसे|ದೋಸೆಯಲ್ಲಿ|ದೋಸೆಗೆ|ದೋಸೆಯ|ದೋಸೆಯನ್ನು"
                    "|ദോശ|தோசை|దోశ|దోసె",
    "generic_biryani": "biryani|biriyani|बिरयानी|बिरियानी|ಬಿರಿಯಾನಿ|ബിരിയാണി|பிரியாணி|బిర్యానీ|బిర్యాని",
    "generic_paneer": "paneer|panir|पनीर|ಪನೀರ್|പനീർ|பனீர்|పనీర్",
    "generic_chicken": "chicken|चिकन|ಚಿಕನ್|ചിക്കൻ|சிக்கன்|చికెన్",
    "generic_tikka": "tikka|टिक्का|ಟಿಕ್ಕಾ|ടിക്ക|டிக்கா|టిక్కా",
}

NUMBERS = (
    "zero|शून्य|ಸೊನ್ನೆ", "one|ek|एक|ondu|ಒಂದು", "two|do|दो|eradu|ಎರಡು",
    "three|teen|तीन|mooru|muru|ಮೂರು", "four|char|chaar|चार|naalku|ನಾಲ್ಕು",
    "five|paanch|पाँच|पांच|aidu|ಐದು", "six|che|छह|aaru|ಆರು",
    "seven|saat|सात|elu|ಏಳು", "eight|aath|आठ|entu|ಎಂಟು",
    "nine|nau|नौ|ombattu|ಒಂಬತ್ತು", "ten|das|दस|hattu|ಹತ್ತು",
)
BUDGETS = {"fifty": 50, "hundred": 100, "one hundred": 100, "one fifty": 150, "one hundred fifty": 150,
           "one hundred and fifty": 150, "two hundred": 200, "three hundred": 300, "four hundred": 400,
           "दो सौ": 200, "एक सौ": 100, "तीन सौ": 300, "डेढ़ सौ": 150, "do sau": 200,
           "ಎರಡು ನೂರು": 200, "ಇನ್ನೂರು": 200, "ನೂರು": 100, "ಮೂರು ನೂರು": 300, "eradu nooru": 200,
           "ನೂರೈವತ್ತು": 150, "ನೂರ ಐವತ್ತು": 150, "nooraivattu": 150, "dedh sau": 150,
           # Bare "hundred"/"fifty" ("सौ रुपये से कम"); a longer phrase ("दो सौ") still wins on overlap (budget()).
           "सौ": 100, "sau": 100, "पचास": 50, "pachas": 50, "ಐವತ್ತು": 50}


def message(language, key, **values):
    """Hand-written replies exist for the native languages (languages.NATIVE). Cloud-assisted languages are answered
    in English here and localized afterwards by the hosted model (intelligence.Advisor.localize), with English as the
    honest fallback."""
    if "|" in key:  # Several preparation notes on one line (notes.py): each rendered, joined in the reply language.
        prefix = "with_" if key.startswith("with_") else ""
        tokens = [t for t in key.removeprefix("with_").split("|") if t and not t.startswith("allergy_check:")]
        parts = [message(language, (prefix if n == 0 else "") + token) for n, token in enumerate(tokens)]
        return ", ".join(p for p in parts if p)
    if ":" in key and key.split(":", 1)[0].removeprefix("with_") in ("allergy", "allergy_check", "intolerance", "diet"):
        kind, subject = key.removeprefix("with_").split(":", 1)
        if kind == "allergy_check":
            return ""  # Kitchen-side state; the customer hears it once, in words (diet_turn.post_turn).
        name = message(language, f"subject_{subject}") if f"subject_{subject}" in MESSAGES else subject.replace("_", " ")
        return message(language, f"flag_{kind}", subject=name)
    if ASK_PREFIX in key:  # "ask:no_onion" / "with_ask:no_onion": the option, marked as not yet confirmed.
        code = key.replace(ASK_PREFIX, "").removeprefix("with_")
        label = message(language, f"with_{code}") if key.startswith("with_") and f"with_{code}" in MESSAGES else (
            message(language, code) if code in MESSAGES else code.replace("_", " "))
        return f'{label} ({message(language, "kitchen_to_confirm")})'
    return MESSAGES[key][LANGS.index(language) if language in LANGS else 0].format(**values)


# Additional slots and guards shared by all conversation providers.
WORDS.update({
    "popular": "bestseller|best seller|best selling|most popular|crowd favourite|crowd favorite|सबसे लोकप्रिय|ಅತಿ ಹೆಚ್ಚು ಮಾರಾಟ|ಮಾರಾಟವಾಗುವ",
    "vague_quantity": "a few|several|a bunch|a handful|how many|कुछेक|कई|ಕೆಲವು|ಹಲವು",
    "aggregate": "everything|altogether|all this|all of it|सब मिलाकर|सबका|ಎಲ್ಲ ಸೇರಿ|ಎಲ್ಲಕ್ಕೂ",
    "mention": "want to know|would like to know|interest in|thinking of|sounds nice|heard about|i ordered|we ordered|order had|had ordered|जानना|के बारे में|पिछले ऑर्डर|ಬಗ್ಗೆ ಕೇಳಬೇಕು|ಹಿಂದಿನ ಆರ್ಡರ್",
    "empty_negated": "don t clear|do not clear|don t remove|do not remove|not remove|मत हटाओ|मत हटाना|ತೆಗೆದುಹಾಕಬೇಡಿ",
    "compare": "difference|different from|compare|versus|vs|अंतर|फर्क|तुलना|ವ್ಯತ್ಯಾಸವೇನು|ವ್ಯತ್ಯಾಸ|ಹೋಲಿಸಿ",
    "cheaper": "cheaper|less expensive|सस्ता|सस्ती|कम दाम|किफायती|ಅಗ್ಗ|ಅಗ್ಗದ|ಕಡಿಮೆ ಬೆಲೆ",
    "hedge": "maybe|perhaps|might|thinking about|not sure|i don t think|शायद|सोच रहा|ಬಹುಶಃ|ಆಮೇಲೆ",
    "another": "another|one more|एक और|ek aur|ಇನ್ನೊಂದು|ಮತ್ತೊಂದು",
    "status_query": "ready|started making|started cooking|तैयार|बनना शुरू|ಸಿದ್ಧವಾಗಿದೆಯಾ|ಶುರು ಮಾಡಿದ್ದಾರಾ",
    "meal_reference": "my food|my meal|my breakfast|our food|our meal|our breakfast|मेरा खाना|मेरा नाश्ता|ನನ್ನ ಊಟ|ನನ್ನ ತಿಂಡಿ",
    "open_choice": "pick for me|choose for me|surprise me|आप ही|ನೀವೇ",
    "finish": "that s all for now|that is all for now|बस इतना ही|ಸಾಕು ಇಷ್ಟೇ",
    # Clearing the unsubmitted cart (understanding.clear_request) is read compositionally, never phrase by phrase:
    # a clearing verb with a whole-cart object, a fresh start, or refusing everything already chosen. Nothing here
    # ever reaches an order already sent to the kitchen (that is "cancel_order").
    "clear_verb": "clear|empty|wipe|reset|scrap|delete|remove|cancel|drop|discard|get rid of|take off|take out|throw out|ditch|"
                  "हटा|हटाओ|हटा दो|हटाइए|खाली|निकाल|निकालो|निकाल दो|कैंसल|रद्द|hata|hatao|hata do|khali|nikal|nikalo|"
                  "ತೆಗೆ|ತೆಗೆದುಹಾಕಿ|ತೆಗೆದು ಹಾಕಿ|ತೆಗೆಯಿರಿ|ಖಾಲಿ|ರದ್ದು|tegedu|tegeduhaki|khaali",
    # Verbs that may take "my order" as the object: "clear my order" empties the cart; "cancel my order" does not.
    "clear_only_verb": "clear|empty|wipe|reset|खाली|khali|ಖಾಲಿ|khaali",
    "whole_cart": "everything|every thing|all items|all the items|all of it|all of them|all of this|all of these|all this|"
                  "all that|the lot|whole thing|whole cart|whole order|whole basket|entire cart|entire order|entire basket|"
                  "cart|basket|tray|सब|सब कुछ|सारा|सारे|पूरा|पूरी|कार्ट|sab|sab kuch|saara|sare|poora|pura|cart ko|"
                  "ಎಲ್ಲಾ|ಎಲ್ಲ|ಎಲ್ಲವನ್ನೂ|ಎಲ್ಲವನ್ನು|ಕಾರ್ಟ್|ella|ellavannu",
    "order_object": "order|my order|the order|ऑर्डर|ಆರ್ಡರ್",
    "start_over": "start over|start again|start afresh|start from scratch|from scratch|begin again|fresh start|clean slate|"
                  "start a new order|start the order again|restart|फिर से शुरू|शुरू से|नए सिरे से|phir se shuru|shuru se|"
                  "ಮತ್ತೆ ಶುರು|ಮೊದಲಿನಿಂದ|ಹೊಸದಾಗಿ ಶುರು",
    # Refusing everything already chosen ("I don't want any of these"): asked back before anything is removed.
    "refuse_all": "any of these|any of this|any of it|any of them|all of this|all this|all of these|none of these|"
                  "none of this|none of it|none of them|ये सब|यह सब|ये सारा|इनमें से कुछ|ಇವೆಲ್ಲ|ಇದೆಲ್ಲ|ಇವು ಯಾವುದೂ",
    "clear_negator": "don t|do not|dont|never|no need to|not|mat|मत|ಬೇಡಿ|ಬೇಡ|ಮಾಡಬೇಡಿ",
})
WORDS["reference"] += "|mine|that|one more|another|उसे|उसकी जगह|ಇನ್ನೊಂದು|ಅದಕ್ಕೆ|ಅದರ ಬದಲು"
WORDS["quantity"] += "|make that|बदलकर|बदलें|ಬದಲಿಗೆ"
WORDS["desserts"] += "|मीठे में|ಸಿಹಿ ತಿಂಡಿಗಳಲ್ಲಿ|ಸಿಹಿತಿಂಡಿಗಳು"
WORDS["add"] += "|bring out|take one|रख देना|डाल दो|तಂದುಕೊಡಿ|ಇರಲಿ|ಹಾಕಿ"
WORDS["remove"] += "|forget the|forget about|drop|निकाल दीजिए|निकाल दो"
# Relative vs absolute quantity cues (intelligence.settle_quantities). The English pivot rendering covers every
# language; the native entries let Hindi and Kannada words decide without it. "More"/"fewer" change a dish's count BY
# an amount; "total" states the count it should END at. Hindi/Kannada entries need native review.
WORDS["qty_more"] = ("add|adding|more|another|one more|extra|additional|plus|also|as well|too|on top"
                     "|एक और|और एक|और चाहिए|जोड़ दो|जोड़ो|जोड़ दीजिए|ज़्यादा|ek aur|aur ek|jod do|jodo|add karo|add kar do"
                     "|ಇನ್ನೊಂದು|ಮತ್ತೊಂದು|ಇನ್ನೂ|ಸೇರಿಸಿ|innondu|mattondu|innu|serisi|add maadi"
                     # Round 5: the cloud-assisted languages' "one more" words (native review pending).
                     "|കൂടി|ഒന്നുകൂടി|இன்னொரு|இன்னும்|ఇంకో|ఇంకా|ఇంకొక|ఇంకొకటి|વધારે|બીજી|બીજો|બીજું|अजून|आणखी"
                     "|আরও|আরো|আরেকটা|আরেকটি|ਹੋਰ|ଆଉ ଗୋଟିଏ|ଆଉ ଏକ|ଆଉ ଦୁଇଟି")
WORDS["qty_fewer"] = ("remove|take out|take off|take away|drop|minus|fewer|less|knock off|get rid of|one less"
                      "|हटा|हटाओ|हटा दो|हटा दीजिए|निकाल|निकालो|कम|hata|hatao|hata do|nikal|nikalo|kam"
                      "|ತೆಗೆ|ತೆಗೆಯಿರಿ|ತೆಗೆದುಹಾಕಿ|ಕಡಿಮೆ|tegedu|tegi|kadime"
                      # Reductions ("reduce one coffee"): relative unless "to N" says the total (TO_TOTAL is read first).
                      "|reduce|decrease|lessen|cut down|ghata|घटा|घटाओ|kammi|ಕಮ್ಮಿ"
                      "|കുറയ്ക്ക്|കുറയ്ക്കുക|കുറയ്ക്കൂ|കുറയ്ക്കണം|കുറക്ക്|കുറക്കുക|കുറക്കൂ|കുറക്കണം"
                      "|குறை|குறைங்க|குறையுங்கள்|குறைக்கவும்|குறைச்சிடு|குறைச்சிடுங்க|குறைத்துவிடு"
                      "|తగ్గించు|తగ్గించండి|తగ్గించేయి|తగ్గించేయండి")
WORDS["qty_total"] = ("make it|make that|make them|make those|make the|set it|set the|change it|change that|change the"
                      "|only|just|in total|altogether|total|enough|should do|will do|is fine|that s it"
                      "|ही|सिर्फ|बस|काफी|काफ़ी|ही रखो|sirf|bas|kaafi|ಸಾಕು|ಮಾತ್ರ|saaku|maatra")
# Relative removals said as a phrasal verb ("take out two dosas", "knock off a coffee").
WORDS["remove"] += "|take out|take away|get rid of|knock off"
# Take-off verbs of Malayalam, Tamil and Telugu as whole words (imperative and polite forms), so a named removal in these
# languages is read by the deterministic parser rather than only by the semantic model (which can only read it back).
# multilingual.REMOVAL_WORDS keeps the stems used to corroborate a hosted reading. Native review pending.
WORDS["remove"] += ("|മാറ്റുക|മാറ്റൂ|മാറ്റിക്കോ|ഒഴിവാക്കുക|ഒഴിവാക്കൂ|ഒഴിവാക്ക്|കളയുക|കളയൂ|നീക്കം ചെയ്യുക"
                    "|எடுத்துவிடு|எடுத்துவிடுங்க|எடுத்துடுங்க|எடுத்துடு|நீக்கு|நீக்குங்க|நீக்கவும்"
                    "|తీసేయి|తీసేయండి|తీసివేయి|తీసివేయండి|తొలగించు|తొలగించండి")
# Reduction verbs (docs/QUANTITY_SEMANTICS.md). "Reduce one coffee", "एक डोसा कम कर दो", "ഒരു ടിക്ക കുറയ്ക്ക്" take
# that many OFF the line (relative); "reduce the coffee to one" states the total. dialogue.interpret reads a reduction
# as relative only when a count is said and no "to N" is; with no count it asks how many. Native review pending.
WORDS["reduce"] = ("reduce|decrease|lessen|cut down"
                   "|कम कर दो|कम करो|कम कीजिए|कम कर दीजिए|कम कर दें|घटा दो|घटाओ|घटा दीजिए|kam kar do|kam karo|ghata do"
                   "|ಕಡಿಮೆ ಮಾಡಿ|ಕಡಿಮೆ ಮಾಡು|ಕಮ್ಮಿ ಮಾಡಿ|kadime maadi|kammi maadi"
                   "|കുറയ്ക്ക്|കുറയ്ക്കുക|കുറയ്ക്കൂ|കുറയ്ക്കണം|കുറക്ക്|കുറക്കുക|കുറക്കൂ|കുറക്കണം|kurakku|kuraykku"
                   "|குறை|குறைங்க|குறையுங்கள்|குறைக்கவும்|குறைச்சிடு|குறைச்சிடுங்க|குறைத்துவிடு|குறைத்து விடுங்கள்"
                   "|తగ్గించు|తగ్గించండి|తగ్గించేయి|తగ్గించేయండి|tagginchandi|thagginchandi")
# Inside a self-correction, "actually no, keep it" withdraws the change just planned for that dish.
WORDS["keep_line"] = ("keep it|keep that|keep them|keep those|keep the|keep my|leave it|leave it in|leave it as it is|let it be"
                      "|रहने दो|रहने दीजिए|rehne do|ಹಾಗೇ ಇರಲಿ|ಇರಲಿ ಬಿಡಿ|ഇരിക്കട്ടെ|இருக்கட்டும்|ఉండనివ్వండి")
WORDS["ingredients"] += "|goes into|क्या डालते हैं|ಏನೇನು ಹಾಕುತ್ತೀರಿ"
WORDS["availability"] += "|मिल जाएगी|ಸಿಗುತ್ತಾ"
WORDS["budget"] += "|within|no more than|up to|अंदर|भीतर|ಒಳಗೆ"
WORDS["inclusive"] += "|within|no more than|के अंदर|के भीतर|ಅದರೊಳಗೆ"
WORDS["second"] += "|दूसरे वाला|ಎರಡನೆಯದನ್ನು|ಎರಡನೇ"
WORDS["first"] += "|पहले वाला|ಮೊದಲನೆಯದನ್ನು|ಮೊದಲನೇ"
WORDS["third"] += "|तीसरे वाला|ಮೂರನೆಯದನ್ನು|ಮೂರನೇ"
NUMBERS = tuple(
    numbers + {1: "|another|ಇನ್ನೊಂದು|ಮತ್ತೊಂದು", 2: "|couple|ಎರಡನ್ನು", 3: "|ಮೂರನ್ನು"}.get(i, "")
    for i, numbers in enumerate(NUMBERS)
)


MESSAGES.update({
    "clarify_quantity": ("How many would you like?", "कितने चाहिए?", "ಎಷ್ಟು ಬೇಕು?"),
    "compare_which": ("Which two dishes would you like to compare?", "किन दो व्यंजनों की तुलना करूँ?", "ಯಾವ ಎರಡು ತಿನಿಸುಗಳನ್ನು ಹೋಲಿಸಲಿ?"),
    "cheaper_which": ("What dish or price should I look below?", "किस व्यंजन या दाम से सस्ता चाहिए?", "ಯಾವ ತಿನಿಸಿಗಿಂತ ಅಥವಾ ಯಾವ ಬೆಲೆಗಿಂತ ಕಡಿಮೆ ಬೇಕು?"),
    "specialties": ("Try these house specialties. {items}.", "हमारे यहाँ की ये खास चीज़ें आज़माएँ। {items}।", "ನಮ್ಮ ಮನೆಯ ಈ ವಿಶೇಷ ತಿನಿಸುಗಳನ್ನು ಪ್ರಯತ್ನಿಸಿ. {items}."),
    "popular": ("These are popular in our completed orders. {items}.", "पूरे हो चुके ऑर्डरों में ये व्यंजन लोकप्रिय रहे हैं। {items}।", "ಪೂರ್ಣಗೊಂಡ ಆರ್ಡರ್‌ಗಳಲ್ಲಿ ಈ ತಿನಿಸುಗಳು ಜನಪ್ರಿಯವಾಗಿವೆ. {items}."),
    "compare_dish": ("{item}, {diet}. {description}.", "{item}, {diet}। {description}।", "{item}, {diet}. {description}."),
    "veg_label": ("vegetarian", "शाकाहारी", "ಸಸ್ಯಾಹಾರಿ"),
    "nonveg_label": ("non-vegetarian", "मांसाहारी", "ಮಾಂಸಾಹಾರಿ"),
    "uncertain_confirmation": ("I couldn't confirm that reliably by voice. Please tap Confirm, or say \"call staff\" and someone will confirm it with you.", "मैं आवाज़ से इसकी पक्की पुष्टि नहीं कर पाई। कृपया Confirm दबाएँ, या \"स्टाफ को बुलाओ\" कहें, कोई आकर आपके साथ पुष्टि करेगा।", "ಧ್ವನಿಯಿಂದ ಇದನ್ನು ಖಚಿತವಾಗಿ ದೃಢೀಕರಿಸಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು Confirm ಒತ್ತಿ, ಅಥವಾ \"ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ\" ಎಂದು ಹೇಳಿ, ಯಾರಾದರೂ ಬಂದು ನಿಮ್ಮೊಂದಿಗೆ ದೃಢೀಕರಿಸುತ್ತಾರೆ."),
    "tts_unavailable": ("Speech playback is unavailable.", "आवाज़ में जवाब अभी उपलब्ध नहीं है।", "ಧ್ವನಿ ಉತ್ತರ ಈಗ ಲಭ್ಯವಿಲ್ಲ."),
})

# Regional menu descriptions and the vocabulary for known ingredients and allergens.
DESCRIPTIONS = {
    "idli": ("सांभर और नारियल की चटनी के साथ दो नरम इडलियाँ", "ಸಾಂಬಾರ್ ಮತ್ತು ತೆಂಗಿನ ಚಟ್ನಿ ಜೊತೆ ಎರಡು ಮೃದುವಾದ ಇಡ್ಲಿಗಳು"),
    "medu-vada": ("नारियल की चटनी के साथ कुरकुरा उड़द का वडा", "ತೆಂಗಿನ ಚಟ್ನಿ ಜೊತೆ ಗರಿಗರಿಯಾದ ಉದ್ದಿನ ವಡೆ"),
    "masala-dosa": ("आलू का मसाला भरा कुरकुरा डोसा, साथ में सांभर और चटनी", "ಆಲೂಗಡ್ಡೆ ಪಲ್ಯ ತುಂಬಿದ ಗರಿಗರಿ ದೋಸೆ, ಜೊತೆ ಸಾಂಬಾರ್ ಮತ್ತು ಚಟ್ನಿ"),
    "plain-dosa": ("सांभर और चटनी के साथ सुनहरा डोसा", "ಸಾಂಬಾರ್ ಮತ್ತು ಚಟ್ನಿ ಜೊತೆ ಬಂಗಾರದ ಬಣ್ಣದ ದೋಸೆ"),
    "rava-dosa": ("जीरे और हरी मिर्च वाला पतला, कुरकुरा सूजी का डोसा", "ಜೀರಿಗೆ ಮತ್ತು ಹಸಿಮೆಣಸಿನಕಾಯಿ ಹಾಕಿದ ತೆಳುವಾದ ರವೆ ದೋಸೆ"),
    "paneer-tikka": ("तंदूरी मसाले में भुने पनीर और शिमला मिर्च", "ತಂದೂರಿ ಮಸಾಲೆಯಲ್ಲಿ ಹುರಿದ ಪನೀರ್ ಮತ್ತು ದೊಣ್ಣೆ ಮೆಣಸಿನಕಾಯಿ"),
    "gobi-manchurian": ("लहसुन वाली चटनी में कुरकुरी फूलगोभी", "ಬೆಳ್ಳುಳ್ಳಿ ಸಾಸ್‌ನಲ್ಲಿ ಗರಿಗರಿಯಾದ ಹೂಕೋಸು"),
    "chicken-tikka": ("दही और मसालों में मेरिनेट किया हुआ भुना चिकन", "ಮೊಸರು ಮತ್ತು ಮಸಾಲೆಯಲ್ಲಿ ನೆನೆಸಿದ ಸುಟ್ಟ ಕೋಳಿ ಮಾಂಸ"),
    "veg-biryani": ("सब्ज़ियों और मसालों के साथ खुशबूदार बासमती चावल", "ತರಕಾರಿ ಮತ್ತು ಮಸಾಲೆ ಹಾಕಿದ ಪರಿಮಳದ ಬಾಸ್ಮತಿ ಅಕ್ಕಿ"),
    "chicken-biryani": ("मसालेदार चिकन के साथ पकाए गए बासमती चावल", "ಮಸಾಲೆ ಹಾಕಿದ ಕೋಳಿಮಾಂಸದೊಂದಿಗೆ ಬೇಯಿಸಿದ ಬಾಸ್ಮತಿ ಅಕ್ಕಿ"),
    "paneer-butter-masala": ("टमाटर, मक्खन और काजू की ग्रेवी में पनीर", "ಟೊಮೇಟೊ, ಬೆಣ್ಣೆ ಮತ್ತು ಗೋಡಂಬಿ ಗ್ರೇವಿಯಲ್ಲಿ ಪನೀರ್"),
    "dal-tadka": ("जीरे और लहसुन के तड़के वाली पीली दाल", "ಜೀರಿಗೆ ಮತ್ತು ಬೆಳ್ಳುಳ್ಳಿ ಒಗ್ಗರಣೆ ಹಾಕಿದ ತೊಗರಿಬೇಳೆ"),
    "butter-naan": ("तंदूर में पका मुलायम नान, ऊपर से मक्खन", "ತಂದೂರಿನಲ್ಲಿ ಬೇಯಿಸಿದ ಮೃದುವಾದ ನಾನ್ ಮೇಲೆ ಬೆಣ್ಣೆ"),
    "filter-coffee": ("गरम दूध वाली दक्षिण भारतीय फ़िल्टर कॉफ़ी", "ಬಿಸಿ ಹಾಲು ಹಾಕಿದ ದಕ್ಷಿಣ ಭಾರತೀಯ ಫಿಲ್ಟರ್ ಕಾಫಿ"),
    "masala-chai": ("दूध, अदरक और मसालों के साथ उबली चाय", "ಹಾಲು, ಶುಂಠಿ ಮತ್ತು ಮಸಾಲೆ ಹಾಕಿ ಕುದಿಸಿದ ಚಹಾ"),
    "lime-soda": ("ताज़े नींबू के रस वाला सोडा", "ತಾಜಾ ನಿಂಬೆ ರಸ ಹಾಕಿದ ಸೋಡಾ"),
    "gulab-jamun": ("इलायची की चाशनी में नरम गुलाब जामुन", "ಏಲಕ್ಕಿ ಪಾಕದಲ್ಲಿ ನೆನೆಸಿದ ಮೃದುವಾದ ಗುಲಾಬ್ ಜಾಮೂನ್"),
    "kesari-bath": ("घी और काजू के साथ बेंगलुरु शैली की मीठी सूजी", "ತುಪ್ಪ ಮತ್ತು ಗೋಡಂಬಿ ಹಾಕಿದ ಬೆಂಗಳೂರಿನ ಶೈಲಿಯ ಕೇಸರಿ ಬಾತ್"),
}

TERMS = {
    "rice": ("चावल", "ಅಕ್ಕಿ"), "urad dal": ("उड़द दाल", "ಉದ್ದಿನ ಬೇಳೆ"),
    "coconut": ("नारियल", "ತೆಂಗಿನಕಾಯಿ"), "pepper": ("काली मिर्च", "ಕರಿಮೆಣಸು"),
    "potato": ("आलू", "ಆಲೂಗಡ್ಡೆ"), "onion": ("प्याज़", "ಈರುಳ್ಳಿ"),
    "mustard": ("सरसों", "ಸಾಸಿವೆ"), "semolina": ("सूजी", "ರವೆ"),
    "rice flour": ("चावल का आटा", "ಅಕ್ಕಿ ಹಿಟ್ಟು"), "cumin": ("जीरा", "ಜೀರಿಗೆ"),
    "chilli": ("मिर्च", "ಮೆಣಸಿನಕಾಯಿ"), "wheat": ("गेहूँ", "ಗೋಧಿ"),
    "wheat flour": ("गेहूँ का आटा", "ಗೋಧಿ ಹಿಟ್ಟು"), "paneer": ("पनीर", "ಪನೀರ್"),
    "yogurt": ("दही", "ಮೊಸರು"), "bell pepper": ("शिमला मिर्च", "ದೊಣ್ಣೆ ಮೆಣಸಿನಕಾಯಿ"),
    "spices": ("मसाले", "ಮಸಾಲೆಗಳು"), "milk": ("दूध", "ಹಾಲು"),
    "cauliflower": ("फूलगोभी", "ಹೂಕೋಸು"), "soy sauce": ("सोया सॉस", "ಸೋಯಾ ಸಾಸ್"),
    "garlic": ("लहसुन", "ಬೆಳ್ಳುಳ್ಳಿ"), "soy": ("सोया", "ಸೋಯಾ"),
    "chicken": ("चिकन", "ಕೋಳಿ ಮಾಂಸ"), "ginger": ("अदरक", "ಶುಂಠಿ"),
    "vegetables": ("सब्ज़ियाँ", "ತರಕಾರಿಗಳು"), "ghee": ("घी", "ತುಪ್ಪ"),
    "tomato": ("टमाटर", "ಟೊಮೇಟೊ"), "butter": ("मक्खन", "ಬೆಣ್ಣೆ"),
    "cashews": ("काजू", "ಗೋಡಂಬಿ"), "toor dal": ("अरहर दाल", "ತೊಗರಿಬೇಳೆ"),
    "coffee": ("कॉफ़ी", "ಕಾಫಿ"), "sugar": ("चीनी", "ಸಕ್ಕರೆ"),
    "tea": ("चाय", "ಚಹಾ"), "cardamom": ("इलायची", "ಏಲಕ್ಕಿ"),
    "lime": ("नींबू", "ನಿಂಬೆಹಣ್ಣು"), "soda water": ("सोडा पानी", "ಸೋಡಾ ನೀರು"),
    "salt": ("नमक", "ಉಪ್ಪು"), "milk solids": ("दूध के ठोस अंश", "ಹಾಲಿನ ಘನಾಂಶ"),
}


def descriptions(item_id, english):
    # A dish staff added on the Manage screen has only the description they wrote: it is shown as written rather than
    # replaced by "no description" (docs/MENU_MANAGEMENT.md).
    fallback = (english.rstrip("."),) * 2 if english.strip() else ("विवरण उपलब्ध नहीं है", "ವಿವರಣೆ ಲಭ್ಯವಿಲ್ಲ")
    regional = DESCRIPTIONS.get(item_id, fallback)
    return dict(zip(LANGS, (english.rstrip("."), *regional)))


def detail_terms(language, terms):
    if not terms:
        return message(language, "unrecorded")
    if language == "en-IN":
        return ", ".join(terms)
    if any(term not in TERMS for term in terms):
        fallback = {"hi-IN": "पूरी जानकारी के लिए स्टाफ से पूछें", "kn-IN": "ಪೂರ್ಣ ಮಾಹಿತಿಗಾಗಿ ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ"}
        return fallback[language]
    return ", ".join(TERMS[term][LANGS.index(language) - 1] for term in terms)


MESSAGES.update({
    "too_large": ("This recording is too large.", "रिकॉर्डिंग बहुत बड़ी है।", "ರೆಕಾರ್ಡಿಂಗ್ ತುಂಬಾ ದೊಡ್ಡದಾಗಿದೆ."),
    "no_speech": ("I couldn't hear that clearly. Please try again.", "आवाज़ साफ़ सुनाई नहीं दी। कृपया फिर से बोलें।", "ಮಾತು ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಹೇಳಿ."),
    "speech_unavailable": ("Speech recognition is unavailable. You can type your request.", "अभी आवाज़ पहचान उपलब्ध नहीं है। अपना अनुरोध लिख सकते हैं।", "ಧ್ವನಿ ಗುರುತಿಸುವಿಕೆ ಲಭ್ಯವಿಲ್ಲ. ನಿಮ್ಮ ಕೋರಿಕೆಯನ್ನು ಟೈಪ್ ಮಾಡಬಹುದು."),
    "speech_busy": ("Speech recognition is busy. Try again in a moment.", "आवाज़ पहचान अभी व्यस्त है। थोड़ी देर में फिर कोशिश करें।", "ಧ್ವನಿ ಗುರುತಿಸುವಿಕೆ ಈಗ ಕಾರ್ಯನಿರತವಾಗಿದೆ. ಸ್ವಲ್ಪ ಹೊತ್ತಿನ ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."),
    "audio_timeout": ("Audio conversion timed out.", "रिकॉर्डिंग तैयार करने में बहुत समय लगा।", "ಧ್ವನಿ ಪರಿವರ್ತನೆಗೆ ಹೆಚ್ಚು ಸಮಯ ಬೇಕಾಯಿತು."),
    "invalid_audio": ("The recording could not be read.", "रिकॉर्डिंग पढ़ी नहीं जा सकी।", "ರೆಕಾರ್ಡಿಂಗ್ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ."),
    "audio_duration": ("Try a shorter recording.", "कृपया कम समय की रिकॉर्डिंग करें।", "ದಯವಿಟ್ಟು ಚಿಕ್ಕ ರೆಕಾರ್ಡಿಂಗ್ ಮಾಡಿ."),
    "audio_format": ("That recording format is unsupported.", "यह रिकॉर्डिंग फ़ॉर्मैट उपलब्ध नहीं है।", "ಈ ರೆಕಾರ್ಡಿಂಗ್ ಸ್ವರೂಪ ಬೆಂಬಲಿತವಾಗಿಲ್ಲ."),
    "speech_timeout": ("Transcription timed out. Try a shorter recording.", "आवाज़ समझने में बहुत समय लगा। थोड़ा कम बोलकर कोशिश करें।", "ಲಿಪ್ಯಂತರಕ್ಕೆ ಹೆಚ್ಚು ಸಮಯ ಬೇಕಾಯಿತು. ಚಿಕ್ಕ ವಾಕ್ಯ ಹೇಳಿ."),
    "speech_failed": ("Speech recognition failed. Please try again.", "आवाज़ पहचानी नहीं जा सकी। कृपया फिर कोशिश करें।", "ಧ್ವನಿಯನ್ನು ಗುರುತಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."),
    "long_transcript": ("Try a shorter request.", "कृपया छोटा अनुरोध बोलें।", "ದಯವಿಟ್ಟು ಚಿಕ್ಕ ಕೋರಿಕೆ ಹೇಳಿ."),
})



def speech_text(text, language):
    units = {
        "en-IN": ("rupee", "rupees", "paise"), "hi-IN": ("रुपया", "रुपये", "पैसे"),
        "kn-IN": ("ರೂಪಾಯಿ", "ರೂಪಾಯಿ", "ಪೈಸೆ"),
        # Cloud-assisted languages (replies localized by the hosted model; needs native review).
        "ml-IN": ("രൂപ", "രൂപ", "പൈസ"), "ta-IN": ("ரூபாய்", "ரூபாய்", "பைசா"),
        "te-IN": ("రూపాయి", "రూపాయలు", "పైసలు"),
    }

    def amount(match):
        whole, part = match.groups()
        whole = int(whole.replace(",", ""))
        single, plural, paise = units.get(language, units["en-IN"])
        return f"{whole} {single if whole == 1 else plural}" + (f" {int(part)} {paise}" if part else "")

    from .spoken import speech_for  # Structured quantity fragments recorded this turn (never a blind "×" swap).
    return re.sub(r"₹([0-9](?:[0-9,]*[0-9])?)(?:\.([0-9]{2}))?", amount, speech_for(text))


WORDS["add"] += "|on the order|ऐड करो|एड करो|जोड़ दो|जोड दो|add karo|add maadi|ಆಡ್ ಮಾಡಿ|ले आओ"
WORDS["confirm"] += "|yes go ahead|yes confirm it|हाँ पक्का कर दो|हाँ ऑर्डर कर दो|ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ"
WORDS["review"] += "|review my order|ऑर्डर कर दो"
# Asking to hear the cart read back (also the English pivot of Telugu "నా ఆర్డర్ చెప్పండి" and similar requests).
# "What is my order" is left out: after an order is placed it may be a status question.
WORDS["review"] += ("|tell me my order|tell my order|read my order|read back my order|read out my order"
                    "|repeat my order|say my order|what s in my order|what is in my order")
# Natural, explicit requests to finish. They only ever read the order back; placing it needs consent to that review.
WORDS["review"] += ("|confirm the order|place the order|send the order|send my order|send it to the kitchen"
                    "|send the order to the kitchen|finalize my order|finalise my order|finalize the order"
                    "|finalise the order|complete my order|complete the order|submit my order|submit the order"
                    "|i m ready to order|we re ready to order|go ahead with the order|go ahead with my order")
WORDS["correction"] = "actually|so actually|no sorry|sorry|wait|i mean|i meant|oops|whoops|my bad|on second thought|नहीं|अच्छा|बल्कि|उसकी जगह|ನಿಜವಾಗಿ|ಬದಲಿಗೆ|ಇಲ್ಲ"
MESSAGES.update({
    "language_switched": ("Of course. What would you like?", "ज़रूर। आप क्या लेना चाहेंगे?", "ಖಂಡಿತ. ನಿಮಗೆ ಏನು ಬೇಕು?"),
    "uncertain_language": ("Please try a longer request in English, Hindi or Kannada.", "कृपया हिंदी, अंग्रेज़ी या कन्नड़ में थोड़ा विस्तार से बोलें।", "ದಯವಿಟ್ಟು ಕನ್ನಡ, ಹಿಂದಿ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಸ್ವಲ್ಪ ವಿವರವಾಗಿ ಹೇಳಿ."),
    "staged": ("I have {items} ready to add. {question}", "{items} जोड़ने के लिए तैयार हैं। {question}", "{items} ಸೇರಿಸಲು ಸಿದ್ಧವಾಗಿವೆ. {question}"),
    "items_added": ("I've added {items}. Your total is now {total}.", "{items} जोड़ दिए। कुल {total} है।", "{items} ಸೇರಿಸಿದೆ. ಒಟ್ಟು {total}."),
    "no_sales": ("I don’t have enough order history to name a bestseller. Try these house specialties. {items}.", "सबसे ज़्यादा बिकने वाला व्यंजन बताने के लिए पर्याप्त ऑर्डर नहीं हैं। आप {items} आज़मा सकते हैं।", "ಹೆಚ್ಚು ಮಾರಾಟವಾದ ತಿನಿಸನ್ನು ಹೇಳಲು ಸಾಕಷ್ಟು ಆರ್ಡರ್‌ಗಳಿಲ್ಲ. {items} ಪ್ರಯತ್ನಿಸಿ."),
})

WORDS["hold_confirmation"] = "wait|not yet|don t confirm|do not confirm|अभी नहीं|रुको|मत करो|ಇನ್ನೂ ಬೇಡ|ಸ್ವಲ್ಪ ತಾಳಿ"

WORDS["total"] += "|what s the damage|what is the damage|ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು|ಒಟ್ಟು ಎಷ್ಟಾಯಿತು|ಎಷ್ಟು ಆಯಿತು|ಎಷ್ಟಾಯಿತು"

MESSAGES.update({
    # Dish swaps ("I meant plain dosa"). Hindi and Kannada need native review.
    "replaced": ("Sure, I've changed the {old} to {new}. Your total is now {total}.",
                 "ठीक है, {old} की जगह {new} कर दिया। कुल {total} है।",
                 "ಸರಿ, {old} ಬದಲು {new} ಮಾಡಿದೆ. ಒಟ್ಟು {total}."),
    "which_replace": ("Should the {item} replace the {items}?", "{item} किसकी जगह दूँ: {items}?",
                      "{item} ಯಾವುದರ ಬದಲು ಕೊಡಲಿ: {items}?"),
    "already_that": ("You already have {item}.", "{item} पहले से ऑर्डर में है।", "{item} ಈಗಾಗಲೇ ಆರ್ಡರ್‌ನಲ್ಲಿದೆ."),
    "same_but_ask": ("Do you want me to change your {items} to {preparation}, or add {count} more {preparation}?",
                     "क्या आपके {items} को {preparation} कर दूँ, या {count} और {preparation} जोड़ दूँ?",
                     "ನಿಮ್ಮ {items} ಅನ್ನು {preparation} ಮಾಡಲಾ, ಅಥವಾ ಇನ್ನೂ {count} {preparation} ಸೇರಿಸಲಾ?"),
    "offer_remove_named": ("{item} is in your order. Shall I take it off?", "{item} आपके ऑर्डर में है। हटा दूँ?",
                           "{item} ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿದೆ. ತೆಗೆಯಲಾ?"),
})

MESSAGES.update({
    # Contextual recommendations (recommend.for_each_person / table_combination). Hindi and Kannada need native review.
    "split_spice": ("For {person}, the {other}, {other_note}. For you, the {me}, {me_note}.",
                    "आपके दोस्त के लिए {other}, {other_note}। आपके लिए {me}, {me_note}।",
                    "ನಿಮ್ಮ ಸ್ನೇಹಿತರಿಗೆ {other}, {other_note}. ನಿಮಗೆ {me}, {me_note}."),
    "spicy_note": ("it has a good kick", "यह तीखा है", "ಇದು ಖಾರವಾಗಿದೆ"),
    "mild_note": ("which isn't spicy", "यह तीखा नहीं है", "ಇದು ಖಾರ ಇಲ್ಲ"),
    "add_both": ("Shall I add both?", "दोनों जोड़ दूँ?", "ಎರಡನ್ನೂ ಸೇರಿಸಲಾ?"),
    "table_combo": ("For {party}, I'd suggest {items}. That's {total} altogether.",
                    "{party} लोगों के लिए {items} ठीक रहेगा। कुल {total}।",
                    "{party} ಜನಕ್ಕೆ {items} ಚೆನ್ನಾಗಿರುತ್ತೆ. ಒಟ್ಟು {total}."),
})

MESSAGES["staged_cancelled"] = (
    "I dropped the pending request. Your current cart is unchanged.",
    "लंबित अनुरोध हटा दिया। कार्ट पहले जैसा है।",
    "ಬಾಕಿ ಕೋರಿಕೆಯನ್ನು ಕೈಬಿಟ್ಟಿದ್ದೇನೆ. ಕಾರ್ಟ್ ಹಾಗೆಯೇ ಇದೆ.",
)

WORDS["small_talk"] = "thanks|thank you|okay|ok|give me a moment|i m still deciding|धन्यवाद|शुक्रिया|ठीक है|ಒಂದು ನಿಮಿಷ|ಧನ್ಯವಾದ|ಸರಿ"
MESSAGES["small_talk"] = (
    "Of course. Let me know when you’re ready.",
    "ज़रूर। जब तैयार हों, बताइए।",
    "ಖಂಡಿತ. ಸಿದ್ಧವಾದಾಗ ತಿಳಿಸಿ.",
)

WORDS["staff_price_change"] = "change the price|set the price|change menu prices|दाम बदलो|कीमत बदलो|ಬೆಲೆ ಬದಲಿಸಿ"


# --- Contextual dialogue vocabulary (backend/app/dialogue.py, backend/app/advice.py). ---------------
# Hindi and Kannada entries are best-effort and still need review by competent speakers before any
# claim of linguistic quality (docs/CONVERSATION_ENGINE.md, "Contextual dialogue").
WORDS.update({
    # Pronoun-style references to whatever the conversation is currently about.
    # Plural references may cover several recent dishes ("one of them" after two dishes needs a choice).
    "ref_group": "those|these|them|of those|of these|of them|both|all of them|all|दोनों|सभी|ಎರಡೂ|वे|ये|उन्हें|इन्हें|उनमें से|इनमें से|unko|unhe"
                 "|ಅವು|ಅವನ್ನು|ಅವುಗಳಲ್ಲಿ|ಇವು|ಇವನ್ನು|avu|avannu",
    # Singular references mean the single most recent dish, as a waiter would hear "make it less spicy".
    "ref_one": "it|that|that one|this one|this|the same|same one|वो|वह|यह|इसे|उसे|वही|वही वाला|wo|woh|use|isko|usko"
               "|ಅದು|ಅದನ್ನು|ಇದು|ಇದನ್ನು|ಅದೇ|adu|adannu",
    "ref_last": "the last one|last one|the last item|last item|the last thing|last thing|what i just added"
                "|the one i just added|आखिरी वाला|आख़िरी वाला|आखिरी|आख़िरी|अभी वाला|जो अभी जोड़ा|aakhri|akhri"
                "|ಕೊನೆಯದು|ಕೊನೆಯದನ್ನು|ಕೊನೆಯ|ಈಗ ಸೇರಿಸಿದ್ದು|koneyadu",
    "replace": "replace|swap|switch|substitute|exchange|instead|की जगह|के बदले|बदले में|ki jagah|ke badle"
               "|ಬದಲು|ಬದಲಾಗಿ|ಬದಲಾಯಿಸಿ|badalu|badalaagi",
    "keep_rest": "keep everything else the same|keep everything else|everything else the same|keep the rest the same"
                 "|keep the rest|leave the rest|rest is the same|rest the same|rest as it is|rest stays the same"
                 "|बाकी सब वैसा ही|बाकी सब वैसे ही|बाकी वही रखो|बाकी सब ठीक है|baaki sab waisa hi|baki sab same"
                 "|ಉಳಿದದ್ದು ಹಾಗೆಯೇ|ಉಳಿದದ್ದೆಲ್ಲ ಹಾಗೇ ಇರಲಿ|ಉಳಿದದ್ದು ಹಾಗೇ ಇರಲಿ|uliddu haageye",
    # Polite or indirect ways of ordering that do not use an imperative verb.
    "add_soft": "also|too|as well|let me have|let me get|i ll take|i will take|i ll get|can i get|could i get"
                "|can i have|could i have|may i have|throw in|bring me|get us|we ll have|we will have|we d like"
                "|we want|i need|one more|more|भी|भी चाहिए|लाओ|ले आइए|ಕೂಡ|ಸಹ|bhi|kooda|innondu",
    # Revisions of what was just said: the final intent wins, nothing in between is executed.
    "revise": "actually|no wait|wait|no no|no sorry|sorry|i mean|i meant|on second thought|scratch that|rather"
              "|or rather|correction|नहीं नहीं|अरे नहीं|रुको|मतलब|मेरा मतलब|बल्कि|ग़लती से|गलती से"
              "|nahi nahi|arey nahi|matlab|ಇಲ್ಲ ಇಲ್ಲ|ಅಲ್ಲ ಅಲ್ಲ|ಅಲ್ಲಲ್ಲ|ಕ್ಷಮಿಸಿ|ಸಾರಿ|illa illa",
    "revise_lead": "no|nope|not|नहीं|ना|ಇಲ್ಲ|ಬೇಡ|nahi|nahin|illa",
    "all_of_them": "both|both of them|all of them|all|all of those|दोनों|सभी|सब|ಎರಡೂ|ಎಲ್ಲಾ|ಎಲ್ಲವೂ|dono|sab",
    "plain_choice": "plain|regular|normal|normal spice|regular spice|usual|as usual|the normal one|the regular one|with sugar|normal sugar|regular sugar|सादा|नॉर्मल|रेगुलर|ಸಾದಾ|ಸಾಮಾನ್ಯ|saada|sada",
    "set_cue": "make that|make it|make them|make those|make the|make my|change it to|change that to|change to|set it to|set the|bump|increase"
               "|kar do|kar dijiye|kar dena|कर दो|कर दीजिए|कर दें"
               "|decrease|reduce|up to|down to|only|just|in total|altogether|बढ़ा दो|घटा दो|ही रखो|ಮಾಡಿ ಬಿಡಿ"
               "|ಹೆಚ್ಚಿಸಿ|ಕಡಿಮೆ ಮಾಡಿ",
    "modify_cue": "make|prepare|keep|with|without|less|more|बनाओ|बना दो|बनाइए|ಮಾಡಿ|ಮಾಡು",
    "spicy_plain": "spicy|hot|तीखा|तीखी|मसालेदार|ಖಾರ|ಖಾರವಾಗಿ|teekha|tikha|khara",
    "light": "light|something light|not heavy|lighter|हल्का|हल्की|हल्का सा|halka|ಹಗುರ|ಹಗುರವಾದ|ಲಘು|hagura",
    "avoid_spicy": "don t want anything spicy|do not want anything spicy|nothing spicy|not spicy|no spicy food"
                   "|not too spicy|non spicy|no spice|can t eat spicy|cannot eat spicy|avoid spicy|without spice"
                   "|तीखा नहीं|तीखा नहीं चाहिए|बिना तीखा|तीखा मत|ज़्यादा तीखा नहीं|ಖಾರ ಬೇಡ|ಖಾರ ಇಲ್ಲದ|ಖಾರ ಇಲ್ಲದೆ"
                   "|teekha nahi|khara beda",
    "pairing": "goes well with|go well with|goes with|go with|pair with|pairs with|pairs well with|to have with"
               "|along with|के साथ क्या|साथ में क्या|के साथ अच्छा|ke saath kya|ಜೊತೆ ಏನು|ಜೊತೆಗೆ ಏನು|ಜೊತೆ ಚೆನ್ನಾಗಿ|jote enu",
    "similar": "similar to|similar|something like|same as|alternative to|जैसा|जैसी|जैसे|jaisa|jaisi"
               "|ಹಾಗಿರುವ|ಅಂತಹ|ಹೋಲುವ|ತರಹದ|tara",
    # Question shape, so "we'll go with the biryani" is an order and "what goes with coffee?" is a question.
    "question": "what|which|anything|something|any|is there|do you have|क्या|कौन|कौनसा|ಏನು|ಯಾವ|ಏನಾದರೂ|kya|enu",
    "describe": "tell me more about|tell me more|tell me about|more about|describe|what is it like|what s it like"
                "|के बारे में बताओ|के बारे में बताइए|के बारे में और|ಬಗ್ಗೆ ಹೇಳಿ|ಬಗ್ಗೆ ತಿಳಿಸಿ|ಬಗ್ಗೆ ಇನ್ನಷ್ಟು",
})
MESSAGES.update({
    "done_changes": ("Done — {changes}. Your total is now {total}.", "ठीक है — {changes}। अब कुल {total} है।",
                     "ಸರಿ — {changes}. ಈಗ ಒಟ್ಟು {total}."),
    # A relative or several-dish change also states the committed result, so "added one" is never heard as "one".
    "done_changes_result": ("Done — {changes}. You now have {result}. Your total is now {total}.",
                            "ठीक है — {changes}। अब आपके ऑर्डर में {result} है। अब कुल {total} है।",
                            "ಸರಿ — {changes}. ಈಗ ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿ {result} ಇದೆ. ಈಗ ಒಟ್ಟು {total}."),
    "chg_added": ("added {items}", "{items} जोड़ दिया", "{items} ಸೇರಿಸಿದೆ"),
    "chg_removed_all": ("removed {items}", "{items} हटा दिया", "{items} ತೆಗೆದಿದೆ"),
    "chg_removed": ("removed {items}", "{items} हटा दिया", "{items} ತೆಗೆದಿದೆ"),
    "chg_set": ("the quantity of {item} is now {quantity}", "{item} अब {quantity}", "{item} ಈಗ {quantity}"),
    "chg_modified": ("made {items} {instruction}", "{items} {instruction} कर दिया", "{items} {instruction} ಮಾಡಿದೆ"),
    "and": ("and", "और", "ಮತ್ತು"),
    "no_net_change": ("Okay, your order stays as it was. Your total is {total}.",
                      "ठीक है, ऑर्डर पहले जैसा ही है। कुल {total} है।", "ಸರಿ, ಆರ್ಡರ್ ಹಾಗೆಯೇ ಇದೆ. ಒಟ್ಟು {total}."),
    "keep_rest": ("Everything else stays the same.", "बाकी सब वैसा ही है।", "ಉಳಿದದ್ದು ಹಾಗೆಯೇ ಇದೆ."),
    "kept_named": ("Okay, I'll keep {item} in your order. Nothing has changed.",
                   "ठीक है, {item} को ऑर्डर में ही रखा है। कुछ नहीं बदला।", "ಸರಿ, {item} ಆರ್ಡರ್‌ನಲ್ಲೇ ಇರುತ್ತದೆ. ಏನೂ ಬದಲಾಗಿಲ್ಲ."),
    # Final bounded pass: a reduction with no number, and "leave it" right after a change (either meaning is possible).
    "how_many_fewer": ("How many {item} should I take off? You have {count} now. I haven't changed anything yet.",
                       "कितने {item} कम करूँ? अभी {count} हैं। मैंने अभी कुछ नहीं बदला।",
                       "ಎಷ್ಟು {item} ಕಡಿಮೆ ಮಾಡಲಿ? ಈಗ {count} ಇವೆ. ನಾನು ಇನ್ನೂ ಏನೂ ಬದಲಿಸಿಲ್ಲ."),
    "restore_offer": ("I just removed {items}. Do you want it back in your order? I haven't changed anything yet.",
                      "मैंने अभी {items} हटाया था। क्या उसे वापस ऑर्डर में जोड़ दूँ? मैंने अभी कुछ नहीं बदला।",
                      "ನಾನು ಈಗಷ್ಟೇ {items} ತೆಗೆದಿದ್ದೆ. ಅದನ್ನು ಮತ್ತೆ ಆರ್ಡರ್‌ಗೆ ಸೇರಿಸಲೇ? ನಾನು ಇನ್ನೂ ಏನೂ ಬದಲಿಸಿಲ್ಲ."),
    "kept": ("Sure, I'll keep everything as it is. {summary}", "ठीक है, सब वैसा ही रहेगा। {summary}",
             "ಸರಿ, ಎಲ್ಲವೂ ಹಾಗೆಯೇ ಇರುತ್ತದೆ. {summary}"),
    "plan_unchanged": ("I haven't changed anything.", "मैंने कुछ नहीं बदला।", "ನಾನು ಏನನ್ನೂ ಬದಲಿಸಿಲ್ಲ."),
    # Real-world voice pass (docs/REAL_WORLD_VOICE.md): "keep N X" never replaces another dish.
    "keep_count_same": ("Okay, keeping {items}. Nothing else has changed. {summary}",
                        "ठीक है, {items} रखा है। और कुछ नहीं बदला। {summary}",
                        "ಸರಿ, {items} ಇರುತ್ತದೆ. ಬೇರೆ ಏನೂ ಬದಲಾಗಿಲ್ಲ. {summary}"),
    "add_or_keep": ("You have {have}. Should I add {more}, or keep it as it is? I haven't changed anything yet.",
                    "आपके पास {have} है। क्या {more} और जोड़ूँ, या ऐसे ही रखूँ? मैंने अभी कुछ नहीं बदला।",
                    "ನಿಮ್ಮ ಬಳಿ {have} ಇದೆ. {more} ಇನ್ನೂ ಸೇರಿಸಲೇ, ಅಥವಾ ಹಾಗೆಯೇ ಇಡಲೇ? ನಾನು ಇನ್ನೂ ಏನೂ ಬದಲಿಸಿಲ್ಲ."),
    # A self-corrected request whose correction could not be followed: never executed as if it had not been corrected.
    "correction_unclear": ("Sorry, I didn't follow that correction, so I haven't changed anything. Could you say the final order once more?",
                           "माफ़ कीजिए, वह बदलाव मुझे समझ नहीं आया, इसलिए मैंने कुछ नहीं बदला। क्या आप अंतिम ऑर्डर एक बार फिर बता सकते हैं?",
                           "ಕ್ಷಮಿಸಿ, ಆ ತಿದ್ದುಪಡಿ ಅರ್ಥವಾಗಲಿಲ್ಲ, ಹಾಗಾಗಿ ನಾನು ಏನನ್ನೂ ಬದಲಿಸಿಲ್ಲ. ಅಂತಿಮ ಆರ್ಡರ್ ಅನ್ನು ಇನ್ನೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?"),
    # The words named a dish with a take-off or reduce verb but were read as an addition (or the reverse): nothing
    # changes and the customer is asked again. Never "shall I add ..." for a removal. Native review pending.
    "direction_unclear": ("Sorry, I couldn't tell whether to add or remove {item}, so I haven't changed anything. Could you say it once more?",
                          "माफ़ कीजिए, समझ नहीं आया कि {item} जोड़ना है या हटाना है, इसलिए मैंने कुछ नहीं बदला। क्या आप एक बार फिर बताएँगे?",
                          "ಕ್ಷಮಿಸಿ, {item} ಸೇರಿಸಬೇಕೋ ತೆಗೆಯಬೇಕೋ ತಿಳಿಯಲಿಲ್ಲ, ಹಾಗಾಗಿ ನಾನು ಏನನ್ನೂ ಬದಲಿಸಿಲ್ಲ. ಇನ್ನೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?"),
    # "Don't place the order yet": no review is opened and nothing is sent. Native review pending.
    "not_placed_yet": ("No problem, I haven't placed anything. Take your time, and tell me when you're ready.",
                       "कोई बात नहीं, मैंने कुछ भी ऑर्डर नहीं किया है। आराम से तय कीजिए, तैयार हों तो बताइए।",
                       "ಪರವಾಗಿಲ್ಲ, ನಾನು ಏನನ್ನೂ ಆರ್ಡರ್ ಮಾಡಿಲ್ಲ. ನಿಧಾನವಾಗಿ ನಿರ್ಧರಿಸಿ, ಸಿದ್ಧವಾದಾಗ ಹೇಳಿ."),
    "plan_clarify": ("Before I make those changes, which dish did you mean? {items}.",
                     "बदलाव करने से पहले बताइए, कौन सा व्यंजन? {items}।", "ಬದಲಾವಣೆ ಮಾಡುವ ಮೊದಲು ತಿಳಿಸಿ, ಯಾವ ತಿನಿಸು? {items}."),
    "which_line": ("You have {items}. Which one did you mean?", "आपके ऑर्डर में {items} है। कौन सा?",
                   "ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿ {items} ಇದೆ. ಯಾವುದು?"),
    "which_reference": ("Which dish do you mean? {items}.", "आप किस व्यंजन की बात कर रहे हैं? {items}।",
                        "ಯಾವ ತಿನಿಸಿನ ಬಗ್ಗೆ ಹೇಳುತ್ತಿದ್ದೀರಿ? {items}."),
    "no_reference": ("Sorry, which dish do you mean? Please say its name.", "माफ़ कीजिए, कौन सा व्यंजन? कृपया नाम बताइए।",
                     "ಕ್ಷಮಿಸಿ, ಯಾವ ತಿನಿಸು? ದಯವಿಟ್ಟು ಹೆಸರು ಹೇಳಿ."),
    "plain": ("plain", "सादा", "ಸಾದಾ"),
    "with_no_onion": ("with no onion", "बिना प्याज़ के", "ಈರುಳ್ಳಿ ಇಲ್ಲದೆ"),
    "with_no_sugar": ("with no sugar", "बिना चीनी के", "ಸಕ್ಕರೆ ಇಲ್ಲದೆ"),
    "lead_specialty_one": ("I'd recommend our {item} — {description}. Our other house specialty is {others}.",
                           "मेरा सुझाव है हमारा {item} — {description}। हमारी दूसरी खास चीज़ है {others}।",
                           "ನಮ್ಮ {item} ಪ್ರಯತ್ನಿಸಿ — {description}. ನಮ್ಮ ಇನ್ನೊಂದು ವಿಶೇಷ {others}."),
    # Recommendations grounded in the live menu and restaurant-configured tags (backend/app/advice.py).
    "lead_specialty": ("I'd recommend our {item} — {description}. Our other house specialties are {others}.",
                       "मेरा सुझाव है हमारा {item} — {description}। हमारी दूसरी खास चीज़ें हैं {others}।",
                       "ನಮ್ಮ {item} ಪ್ರಯತ್ನಿಸಿ — {description}. ನಮ್ಮ ಇತರ ವಿಶೇಷಗಳು {others}."),
    "lead_only": ("I'd recommend our {item} — {description}.", "मेरा सुझाव है हमारा {item} — {description}।",
                  "ನಮ್ಮ {item} ಪ್ರಯತ್ನಿಸಿ — {description}."),
    "light_options": ("For something light, our menu marks these: {items}.", "हल्के खाने के लिए ये हैं: {items}।",
                      "ಹಗುರವಾದ ತಿನಿಸುಗಳು: {items}."),
    "not_spicy_options": ("Not spicy as standard: {items}. I'll keep that in mind for suggestions.",
                          "ये तीखे नहीं हैं: {items}। आगे के सुझावों में इसका ध्यान रखूँगा।",
                          "ಇವು ಖಾರವಿಲ್ಲ: {items}. ಮುಂದಿನ ಸಲಹೆಗಳಲ್ಲಿ ಇದನ್ನು ನೆನಪಿಡುತ್ತೇನೆ."),
    "mild_possible": ("{items} can also be made less spicy.", "{items} कम तीखा भी बन सकता है।",
                      "{items} ಕಡಿಮೆ ಖಾರವಾಗಿಯೂ ಮಾಡಬಹುದು."),
    "pairing_options": ("{items} would go nicely with a {item}.", "{item} के साथ {items} बढ़िया रहेगा।",
                        "{item} ಜೊತೆ {items} ಚೆನ್ನಾಗಿರುತ್ತೆ."),
    "no_pairing": ("I don't have a pairing suggestion for {item} on our menu.",
                   "{item} के साथ के लिए हमारे मेन्यू में कोई सुझाव दर्ज नहीं है।",
                   "{item} ಜೊತೆಗೆ ಮೆನುವಿನಲ್ಲಿ ಯಾವುದೇ ಸಲಹೆ ದಾಖಲಾಗಿಲ್ಲ."),
    "similar_options": ("Similar to {item}: {items}.", "{item} जैसा: {items}।", "{item} ತರಹದ್ದು: {items}."),
    "similar_reason": ("{item} ({price}), also made with {shared}", "{item} ({price}), इसमें भी {shared} है",
                       "{item} ({price}), ಇದರಲ್ಲೂ {shared} ಇದೆ"),
    "no_similar": ("I couldn't find anything similar to {item} that's available right now.",
                   "अभी {item} जैसा कुछ उपलब्ध नहीं है।", "ಈಗ {item} ತರಹದ್ದು ಏನೂ ಲಭ್ಯವಿಲ್ಲ."),
    "no_light": ("Our menu doesn't mark any available dish as light right now.",
                 "हमारे मेन्यू में अभी कोई हल्का व्यंजन दर्ज नहीं है।", "ಈಗ ಯಾವುದೇ ಹಗುರ ತಿನಿಸು ದಾಖಲಾಗಿಲ್ಲ."),
    "is_spicy": ("Our kitchen describes {item} as spicy.", "हमारी रसोई के अनुसार {item} तीखा होता है।",
                 "ನಮ್ಮ ಅಡುಗೆಮನೆಯ ಪ್ರಕಾರ {item} ಖಾರವಾಗಿರುತ್ತದೆ."),
    "not_spicy": ("{item} isn't marked as spicy on our menu.", "हमारे मेन्यू में {item} तीखा नहीं बताया गया है।",
                  "ನಮ್ಮ ಮೆನುವಿನಲ್ಲಿ {item} ಖಾರ ಎಂದು ಗುರುತಿಸಿಲ್ಲ."),
    "describe_dish": ("{item} ({price}), {diet}. {description}.", "{item} ({price}), {diet}। {description}।",
                      "{item} ({price}), {diet}. {description}."),
})

# Spoken staff assistance (backend/app/staff.py). Replies say what actually happens: the request appears on
# the staff screen; nothing pages or rings anyone. Hindi and Kannada need native review.
WORDS["call_staff"] = ("call staff|call the staff|call a waiter|call the waiter|call waiter|get a waiter|get me a waiter"
                       "|send a waiter|send someone|i need a waiter|i need staff|i need help from staff|talk to staff"
                       "|talk to a person|speak to a person|speak to someone|can someone come|waiter please"
                       "|could someone come|can somebody come|could somebody come|someone come over|send somebody"
                       "|स्टाफ को बुलाओ|स्टाफ को बुलाइए|वेटर को बुलाओ|वेटर को बुलाइए|वेटर बुलाओ|किसी को भेजो|किसी को बुलाओ"
                       "|staff ko bulao|waiter ko bulao|waiter bulao"
                       "|ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ|ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿ|ವೇಟರ್ ಕರೆಯಿರಿ|ವೇಟರ್‌ನ್ನು ಕರೆಯಿರಿ|ಯಾರನ್ನಾದರೂ ಕಳುಹಿಸಿ"
                       "|staff karayiri|waiter karayiri")
MESSAGES.update({
    "staff_called": ("I've asked a staff member to come to table {table}. Your cart is unchanged.",
                     "मैंने स्टाफ से टेबल {table} पर आने को कहा है। आपका कार्ट नहीं बदला है।",
                     "ಟೇಬಲ್ {table}ಗೆ ಬರಲು ಸಿಬ್ಬಂದಿಗೆ ತಿಳಿಸಿದ್ದೇನೆ. ನಿಮ್ಮ ಕಾರ್ಟ್ ಬದಲಾಗಿಲ್ಲ."),
    "staff_called_confirm": ("I've asked a staff member to come to table {table} to confirm your order with you. Nothing has been sent to the kitchen yet.",
                             "मैंने स्टाफ से टेबल {table} पर आकर आपके साथ ऑर्डर की पुष्टि करने को कहा है। अभी तक किचन को कुछ नहीं भेजा गया है।",
                             "ನಿಮ್ಮ ಆರ್ಡರ್ ದೃಢೀಕರಿಸಲು ಟೇಬಲ್ {table}ಗೆ ಬರುವಂತೆ ಸಿಬ್ಬಂದಿಗೆ ತಿಳಿಸಿದ್ದೇನೆ. ಇನ್ನೂ ಅಡುಗೆಮನೆಗೆ ಏನನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ."),
    "uncertain_confirmation_device": ("I couldn't confirm that reliably by voice, so your order has not been placed. Please say \"yes, place my order\" again, press the button three times quickly, or say \"call staff\".",
                                      "मैं आवाज़ से इसकी पक्की पुष्टि नहीं कर पाई, इसलिए आपका ऑर्डर अभी नहीं भेजा गया। कृपया फिर से \"हाँ, ऑर्डर कन्फर्म करो\" कहें, बटन तीन बार जल्दी दबाएँ, या \"स्टाफ को बुलाओ\" कहें।",
                                      "ಧ್ವನಿಯಿಂದ ಇದನ್ನು ಖಚಿತವಾಗಿ ದೃಢೀಕರಿಸಲು ಆಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ \"ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ\" ಎಂದು ಹೇಳಿ, ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ, ಅಥವಾ \"ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ\" ಎಂದು ಹೇಳಿ."),
    "staff_already": ("A staff member has already been asked to come to table {table}.",
                      "स्टाफ को टेबल {table} पर आने के लिए पहले ही कहा जा चुका है।",
                      "ಟೇಬಲ್ {table}ಗೆ ಬರಲು ಸಿಬ್ಬಂದಿಗೆ ಈಗಾಗಲೇ ತಿಳಿಸಲಾಗಿದೆ."),
})

# --- Spoken consent (backend/app/consent_verifier.py, docs/CONFIRMATION_RELIABILITY.md) -------------------
# CONSENT_HYPOTHESES are the competing phrases an awaiting-confirmation utterance is scored against
# acoustically. Only "approve" can lead to an order; every other class exists so that a near-consent utterance
# ("don't place it", "yes, but wait") has a better-scoring explanation than an approval. Anything the list does
# not cover is handled by the unconstrained-decoding comparison, not by being forced into the nearest phrase.
# Hindi and Kannada phrases are unreviewed by native speakers.
CONSENT_HYPOTHESES = {
    "en-IN": {
        "approve": ["yes confirm", "yes confirm it", "yes confirm my order", "yes confirm the order", "yes confirm order",
                    "confirm my order", "confirm the order", "yes place my order", "yes place the order", "yes place it",
                    "place my order", "place the order", "please place my order", "please place the order",
                    "yes please place the order", "yes please place my order", "yes please confirm",
                    "go ahead and place it", "go ahead and place the order", "go ahead and place my order", "yes go ahead",
                    "that's correct please place the order", "that's correct place the order",
                    "yes that's correct place the order", "yes that's right place the order"],
        "reject": ["no", "no no", "no don't place it", "don't place it", "don't place the order", "no don't confirm",
                   "don't confirm", "don't confirm my order", "do not confirm", "do not place the order", "no thanks",
                   "cancel", "cancel the order", "cancel it", "no cancel"],
        "wait": ["wait", "wait a minute", "wait a moment", "not yet", "hold on", "one moment", "one minute",
                 "yes but wait", "let me think", "maybe later", "not now"],
        "change": ["yes but change the coffee", "change the order", "add one more", "remove it", "yes add a coffee",
                   "change it"],
        "review": ["read it again", "repeat the order", "what did i order", "say that again", "can you repeat"],
        "price": ["how much", "what's the total", "can you confirm the price", "how much is it", "what is the price",
                  "yes how much is it"],
        "ambiguous": ["yes", "yes please", "okay", "sure", "yeah", "yes yes", "confirm", "order"],
        "staff": ["call staff", "call a waiter"],
    },
    "hi-IN": {
        "approve": ["हाँ कन्फर्म", "हां कंफर्म", "हाँ कन्फर्म करो", "हाँ कन्फर्म कर दो", "हाँ कन्फर्म करें",
                    "हाँ ऑर्डर कन्फर्म करो", "हाँ ऑर्डर कन्फर्म कर दो", "हाँ ऑर्डर कन्फर्म करें", "हां ऑर्डर कन्फर्म",
                    "हाँ पुष्टि करें", "हाँ पुष्टि करो", "हाँ ऑर्डर की पुष्टि करें", "हाँ ऑर्डर कर दो",
                    "हाँ ऑर्डर प्लेस करो", "हाँ ऑर्डर प्लेस कर दो", "हाँ पक्का कर दो", "हाँ मेरा ऑर्डर कन्फर्म करें",
                    "ऑर्डर कन्फर्म करो", "ऑर्डर कन्फर्म कर दो", "ऑर्डर प्लेस कर दो", "हाँ ठीक है ऑर्डर कर दो",
                    "जी हाँ कन्फर्म करें"],
        "reject": ["नहीं", "नहीं नहीं", "नहीं कन्फर्म मत करो", "कन्फर्म मत करो", "ऑर्डर मत करो", "नहीं ऑर्डर मत करो",
                   "ऑर्डर कैंसल करो", "रद्द करो", "नहीं रहने दो"],
        "wait": ["रुको", "रुकिए", "एक मिनट रुको", "अभी नहीं", "हाँ पर रुको", "हाँ लेकिन रुको", "बाद में",
                 "हाँ शायद बाद में", "सोच रहा हूँ", "थोड़ा रुको"],
        "change": ["हाँ लेकिन कॉफ़ी बदल दो", "एक कॉफ़ी और जोड़ो", "हाँ लेकिन डोसा हटा दो", "ऑर्डर बदलो"],
        "review": ["फिर से बताओ", "दोबारा पढ़ो", "मैंने क्या ऑर्डर किया"],
        "price": ["कितना हुआ", "हाँ कितना हुआ", "कुल कितना है", "कीमत क्या है"],
        "ambiguous": ["हाँ", "हां", "हाँ जी", "ठीक है", "हाँ ठीक है", "कन्फर्म", "हाँ हाँ"],
        "staff": ["वेटर को बुलाओ", "स्टाफ को बुलाओ"],
    },
    "kn-IN": {
        "approve": ["ಹೌದು ದೃಢೀಕರಿಸಿ", "ಹೌದು ಕನ್ಫರ್ಮ್", "ಹೌದು ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ",
                    "ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ", "ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ", "ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ",
                    "ಹೌದು ಆರ್ಡರ್ ಪ್ಲೇಸ್ ಮಾಡಿ", "ಸರಿ ಆರ್ಡರ್ ಮಾಡಿ", "ಹೌದು ಸರಿ ಆರ್ಡರ್ ಮಾಡಿ"],
        "reject": ["ಇಲ್ಲ", "ಇಲ್ಲ ಇಲ್ಲ", "ಬೇಡ", "ಇಲ್ಲ ದೃಢೀಕರಿಸಬೇಡಿ", "ದೃಢೀಕರಿಸಬೇಡಿ", "ಆರ್ಡರ್ ಮಾಡಬೇಡಿ",
                   "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ", "ಕನ್ಫರ್ಮ್ ಮಾಡಬೇಡಿ"],
        "wait": ["ಸ್ವಲ್ಪ ತಾಳಿ", "ಇನ್ನೂ ಬೇಡ", "ಹೌದು ಆದರೆ ಸ್ವಲ್ಪ ತಾಳಿ", "ಒಂದು ನಿಮಿಷ", "ಆಮೇಲೆ",
                 "ಹೌದು ಆಮೇಲೆ ಹೇಳುತ್ತೇನೆ", "ಯೋಚಿಸುತ್ತಿದ್ದೇನೆ"],
        "change": ["ಹೌದು ಆದರೆ ಕಾಫಿ ಬದಲಿಸಿ", "ಇನ್ನೊಂದು ಕಾಫಿ ಸೇರಿಸಿ", "ಹೌದು ಆದರೆ ದೋಸೆ ತೆಗೆದುಹಾಕಿ"],
        "review": ["ಮತ್ತೆ ಹೇಳಿ", "ಇನ್ನೊಮ್ಮೆ ಓದಿ"],
        "price": ["ಎಷ್ಟು ಆಯ್ತು", "ಹೌದು ಒಟ್ಟು ಎಷ್ಟು", "ಬೆಲೆ ಎಷ್ಟು"],
        "ambiguous": ["ಹೌದು", "ಸರಿ", "ಹೌದು ಹೌದು", "ಕನ್ಫರ್ಮ್", "ಓಕೆ"],
        "staff": ["ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ", "ವೇಟರ್ ಕರೆಯಿರಿ"],
    },
}
# Text-level consent markers: any of these in a transcript vetoes approval, whatever the acoustic score says.
# Matched as substrings of the normalized transcript for Kannada (agglutinative: "ದೃಢೀಕರಿಸಬೇಡಿ"), as whole
# words otherwise.
# Spellings IndicConformer itself produces for the loanword "confirm" (observed on the dev split). Every approve
# phrase containing the canonical spelling is also listed with each variant, so the acoustic test scores the word
# the way the model writes it. Native review should confirm these are plausible spellings, not errors.
LOANWORD_SPELLINGS = {"hi-IN": {"कन्फर्म": ["कॉनफ्र्म", "कॉन्फर्म", "कनफर्म"]},
                      "kn-IN": {"ಕನ್ಫರ್ಮ್": ["ಕಾನ್ಫಿರ್ಮ್", "ಕಾನ್ಫರ್ಮ್"]}}
for _language, _words in LOANWORD_SPELLINGS.items():
    _approve = CONSENT_HYPOTHESES[_language]["approve"]
    for _canonical, _variants in _words.items():
        _approve += [phrase.replace(_canonical, variant) for phrase in list(_approve) if _canonical in phrase
                     for variant in _variants]


CONSENT_MARKERS = {
    "reject": {"en-IN": "no|not|don t|do not|dont|never|nope|cancel|stop|nothing",
               "hi-IN": "नहीं|नही|मत|ना|रद्द|कैंसल|कैंसिल|रहने दो",
               "kn-IN": "ಇಲ್ಲ|ಬೇಡ|ರದ್ದು|ಬೇಡಿ"},
    "wait": {"en-IN": "wait|hold on|minute|moment|later|think|yet|hang on|second",
             "hi-IN": "रुको|रुकिए|रुक|बाद में|सोच|मिनट|ठहरो|अभी नहीं",
             "kn-IN": "ತಾಳಿ|ನಿಲ್ಲಿ|ಆಮೇಲೆ|ಯೋಚಿಸ|ನಿಮಿಷ|ಇನ್ನೂ"},
    # Change words, plus common dish words: "yes, coffee" is a cart request, not consent.
    "change": {"en-IN": "but|change|add|remove|instead|also|another|more|make it|without|extra|less|swap|replace|like"
                        "|coffee|tea|chai|dosa|dosas|idli|vada|biryani|paneer|chicken|lassi|juice|water|rice|naan|roti",
               "hi-IN": "लेकिन|पर|बदल|जोड़|हटा|और|निकाल|बिना|ज़्यादा|कम|कॉफ़ी|कॉफी|चाय|डोसा|इडली|बिरयानी|पनीर|चिकन|लस्सी|पानी",
               "kn-IN": "ಆದರೆ|ಬದಲ|ಸೇರಿಸ|ತೆಗೆ|ಇನ್ನೊಂದು|ಜಾಸ್ತಿ|ಕಡಿಮೆ|ಕಾಫಿ|ಟೀ|ದೋಸೆ|ಇಡ್ಲಿ|ಬಿರಿಯಾನಿ|ಪನೀರ್|ಚಿಕನ್|ನೀರು"},
    "price": {"en-IN": "how much|price|total|cost|what|why|how|can you|could you|is it|which|when",
              "hi-IN": "कितना|कितने|क्या|कीमत|दाम|कुल|क्यों|कब",
              "kn-IN": "ಎಷ್ಟು|ಏನು|ಬೆಲೆ|ಒಟ್ಟು|ಯಾಕೆ|ಯಾವಾಗ"},
    "review": {"en-IN": "repeat|again|read|what did",
               "hi-IN": "फिर से|दोबारा|दोहरा|पढ़",
               "kn-IN": "ಮತ್ತೆ|ಇನ್ನೊಮ್ಮೆ|ಪುನಃ|ಓದಿ"},
    # Words that make a non-exact utterance consent-like (worth saying "not placed yet" instead of ignoring).
    "affirm": {"en-IN": "yes|yeah|yep|okay|ok|sure|confirm|confirmed|place|go ahead|correct|right",
               "hi-IN": "हाँ|हां|जी|ठीक|कन्फर्म|कंफर्म|पुष्टि|पक्का|प्लेस",
               "kn-IN": "ಹೌದು|ಸರಿ|ಕನ್ಫರ್ಮ್|ದೃಢೀಕರಿಸ|ಓಕೆ"},
}

# Screenless device confirmation gesture (docs/DEVICE_MODE.md). Hindi and Kannada need native review.
MESSAGES.update({
    "review_device_hint": ("You can also press the button three times quickly to place it, or twice to cancel.",
                           "ऑर्डर भेजने के लिए बटन तीन बार जल्दी दबाएँ, रद्द करने के लिए दो बार।",
                           "ಆರ್ಡರ್ ಕಳುಹಿಸಲು ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ, ರದ್ದು ಮಾಡಲು ಎರಡು ಬಾರಿ."),
    "consent_during_playback": ("I was still reading your order, so I didn't take that as a confirmation. Your order has not been placed. Please answer after I finish.",
                                "मैं अभी आपका ऑर्डर पढ़ रही थी, इसलिए इसे पुष्टि नहीं माना। आपका ऑर्डर अभी नहीं भेजा गया। मेरे बोलने के बाद जवाब दें।",
                                "ನಾನು ಇನ್ನೂ ನಿಮ್ಮ ಆರ್ಡರ್ ಓದುತ್ತಿದ್ದೆ, ಆದ್ದರಿಂದ ಅದನ್ನು ದೃಢೀಕರಣ ಎಂದು ತೆಗೆದುಕೊಂಡಿಲ್ಲ. ನಿಮ್ಮ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ನಾನು ಮುಗಿಸಿದ ನಂತರ ಉತ್ತರಿಸಿ."),
    "gesture_no_review": ("There's nothing waiting for confirmation right now. Nothing was sent.",
                          "अभी पुष्टि के लिए कुछ नहीं है। कुछ नहीं भेजा गया।",
                          "ಈಗ ದೃಢೀಕರಿಸಲು ಏನೂ ಇಲ್ಲ. ಏನನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ."),
    "gesture_stale_review": ("Your order changed after I read it, so I didn't place it. Say \"confirm my order\" to hear it again.",
                             "पढ़ने के बाद आपका ऑर्डर बदल गया, इसलिए नहीं भेजा। फिर से सुनने के लिए \"ऑर्डर कन्फर्म करो\" कहें।",
                             "ನಾನು ಓದಿದ ನಂತರ ಆರ್ಡರ್ ಬದಲಾಗಿದೆ, ಆದ್ದರಿಂದ ಕಳುಹಿಸಿಲ್ಲ. ಮತ್ತೆ ಕೇಳಲು \"ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ\" ಎಂದು ಹೇಳಿ."),
    "gesture_expired": ("That confirmation window has passed, so I didn't place the order. Say \"confirm my order\" to hear it again.",
                        "पुष्टि का समय निकल गया, इसलिए ऑर्डर नहीं भेजा। फिर से सुनने के लिए \"ऑर्डर कन्फर्म करो\" कहें।",
                        "ದೃಢೀಕರಣದ ಸಮಯ ಮುಗಿದಿದೆ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ಮತ್ತೆ ಕೇಳಲು \"ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ\" ಎಂದು ಹೇಳಿ."),
    "gesture_during_playback": ("Please wait until I finish reading your order. Nothing was sent.",
                                "कृपया मेरे ऑर्डर पढ़ लेने तक रुकें। कुछ नहीं भेजा गया।",
                                "ನಾನು ಆರ್ಡರ್ ಓದಿ ಮುಗಿಸುವವರೆಗೆ ದಯವಿಟ್ಟು ಕಾಯಿರಿ. ಏನನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ."),
})

# Pre-dispatch hold after spoken consent, and overlapping voices (docs/CONFIRMATION_RELIABILITY.md). The stop
# instruction is added per channel: the web page has a Stop button; the device stops on a double press. Neither
# claims that simply saying "stop" works, because the microphone is push-to-talk. Hindi/Kannada need native review.
MESSAGES.update({
    "dispatch_pending": ("Okay. I'll send your order to the kitchen in {seconds} seconds.",
                         "ठीक है। आपका ऑर्डर {seconds} सेकंड में किचन को भेजा जाएगा।",
                         "ಸರಿ. ನಿಮ್ಮ ಆರ್ಡರ್ ಅನ್ನು {seconds} ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸುತ್ತೇನೆ."),
    "dispatch_stop_hint": ("Tap Stop if you'd like to change anything.",
                           "कुछ बदलना हो तो Stop दबाएँ।",
                           "ಏನಾದರೂ ಬದಲಾಯಿಸಬೇಕಾದರೆ Stop ಒತ್ತಿ."),
    "dispatch_stop_hint_device": ("Press the button twice if you'd like to stop it.",
                                  "रोकना हो तो बटन दो बार दबाएँ।",
                                  "ನಿಲ್ಲಿಸಬೇಕಾದರೆ ಬಟನ್ ಅನ್ನು ಎರಡು ಬಾರಿ ಒತ್ತಿ."),
    "dispatch_stopped": ("Stopped. Your order has not been sent.",
                         "रोक दिया। आपका ऑर्डर नहीं भेजा गया।",
                         "ನಿಲ್ಲಿಸಲಾಗಿದೆ. ನಿಮ್ಮ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ."),
    "interruption_unconfirmed": ("Could not register the recording. Check the order status.",
                                 "रिकॉर्डिंग दर्ज नहीं हो सकी। ऑर्डर की स्थिति देखें।",
                                 "ರೆಕಾರ್ಡಿಂಗ್ ನೋಂದಾಯಿಸಲಾಗಲಿಲ್ಲ. ಆರ್ಡರ್ ಸ್ಥಿತಿಯನ್ನು ನೋಡಿ."),
    "interruption_review": ("Your order has not been sent. Review it again before confirming.",
                            "आपका ऑर्डर नहीं भेजा गया है। पुष्टि करने से पहले उसे फिर देखें।",
                            "ನಿಮ್ಮ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ದೃಢೀಕರಿಸುವ ಮೊದಲು ಮತ್ತೊಮ್ಮೆ ಪರಿಶೀಲಿಸಿ."),
    "dispatch_too_late": ("Your order had already been sent. Say \"cancel my order\" within two minutes if it isn't right.",
                          "आपका ऑर्डर पहले ही भेजा जा चुका था। सही नहीं है तो दो मिनट के अंदर \"ऑर्डर कैंसल करो\" कहें।",
                          "ನಿಮ್ಮ ಆರ್ಡರ್ ಈಗಾಗಲೇ ಕಳುಹಿಸಲಾಗಿದೆ. ಸರಿ ಇಲ್ಲದಿದ್ದರೆ ಎರಡು ನಿಮಿಷದೊಳಗೆ \"ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿ\" ಎಂದು ಹೇಳಿ."),
    "consent_overlap": ("I couldn't be sure only one person was speaking, so I haven't placed your order. To place it, tap “Yes, confirm”.",
                        "मुझे पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर नहीं भेजा। भेजने के लिए “हाँ, कन्फर्म” दबाएँ।",
                        "ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ."),
    "consent_overlap_device": ("I couldn't be sure only one person was speaking, so I haven't placed your order. To place it, press the button three times quickly.",
                               "मुझे पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर नहीं भेजा। भेजने के लिए बटन तीन बार जल्दी दबाएँ।",
                               "ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ಕಳುಹಿಸಲು ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ."),
    # Spoken demonstration mode: the verifier approved the words but the one-voice check was unsure. One more fresh
    # spoken confirmation is allowed (docs/SPOKEN_CONFIRMATION.md); the button stays available.
    "consent_recheck": ("Almost done: I couldn't be sure only one person was speaking, so your order has not been placed yet. Tap “Yes, confirm” to place it, or say “Yes, confirm” once more now.",
                        "बस एक कदम: पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर अभी नहीं भेजा। भेजने के लिए “हाँ, कन्फर्म” दबाएँ, या अभी एक बार फिर “हाँ, कन्फर्म” कहें।",
                        "ಇನ್ನೊಂದೇ ಹೆಜ್ಜೆ: ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ, ಅಥವಾ ಈಗ ಇನ್ನೊಮ್ಮೆ “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "consent_recheck_device": ("I heard you confirm, but I couldn't be sure only one person was speaking, so your order has not been placed yet. If you're ready, say “Yes, confirm” once more now, or press the button three times quickly.",
                               "मैंने आपकी पुष्टि सुनी, पर पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर अभी नहीं भेजा। अगर आप तैयार हैं, तो अभी एक बार फिर “हाँ, कन्फर्म” कहें, या बटन तीन बार जल्दी दबाएँ।",
                               "ನಿಮ್ಮ ದೃಢೀಕರಣ ಕೇಳಿಸಿತು, ಆದರೆ ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ನೀವು ಸಿದ್ಧರಿದ್ದರೆ, ಈಗ ಇನ್ನೊಮ್ಮೆ “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ, ಅಥವಾ ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ."),
    "consent_needs_button": ("I heard your yes. To place the order, tap “Yes, confirm”.",
                             "आपकी हाँ सुन ली। ऑर्डर भेजने के लिए “हाँ, कन्फर्म” दबाएँ।",
                             "ನಿಮ್ಮ ಹೌದು ಕೇಳಿಸಿತು. ಆರ್ಡರ್ ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ."),
    "consent_needs_button_device": ("I heard your yes. To place the order, press the button three times quickly.",
                                    "आपकी हाँ सुन ली। ऑर्डर भेजने के लिए बटन तीन बार जल्दी दबाएँ।",
                                    "ನಿಮ್ಮ ಹೌದು ಕೇಳಿಸಿತು. ಆರ್ಡರ್ ಕಳುಹಿಸಲು ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ."),
    # One failed spoken confirmation leads straight to the deliberate alternatives, not to another attempt.
    "uncertain_confirmation": ("Your order has not been placed: I couldn't confirm that reliably by voice. Please tap “Yes, confirm”, or say \"call staff\" and someone will confirm it with you.",
                               "आपका ऑर्डर अभी नहीं भेजा गया: मैं आवाज़ से इसकी पक्की पुष्टि नहीं कर पाई। कृपया “हाँ, कन्फर्म” दबाएँ, या \"स्टाफ को बुलाओ\" कहें, कोई आकर आपके साथ पुष्टि करेगा।",
                               "ನಿಮ್ಮ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ: ಧ್ವನಿಯಿಂದ ಇದನ್ನು ಖಚಿತವಾಗಿ ದೃಢೀಕರಿಸಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ, ಅಥವಾ \"ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ\" ಎಂದು ಹೇಳಿ, ಯಾರಾದರೂ ಬಂದು ನಿಮ್ಮೊಂದಿಗೆ ದೃಢೀಕರಿಸುತ್ತಾರೆ."),
    "uncertain_confirmation_device": ("Your order has not been placed: I couldn't confirm that reliably by voice. To place it, press the button three times quickly, or say \"call staff\".",
                                      "आपका ऑर्डर अभी नहीं भेजा गया: मैं आवाज़ से इसकी पक्की पुष्टि नहीं कर पाई। भेजने के लिए बटन तीन बार जल्दी दबाएँ, या \"स्टाफ को बुलाओ\" कहें।",
                                      "ನಿಮ್ಮ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ: ಧ್ವನಿಯಿಂದ ಇದನ್ನು ಖಚಿತವಾಗಿ ದೃಢೀಕರಿಸಲು ಆಗಲಿಲ್ಲ. ಕಳುಹಿಸಲು ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ, ಅಥವಾ \"ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ\" ಎಂದು ಹೇಳಿ."),
})
WORDS["hold_confirmation"] += "|stop|hold on|don t send|रोको|बस करो|मत भेजो|ನಿಲ್ಲಿಸಿ|ನಿಲ್ಲಿ|ಕಳುಹಿಸಬೇಡಿ"

# The review's closing instruction depends on SPOKEN_DISPATCH. "button" (the default while spoken-only dispatch has
# not passed the overlapping-speaker safety gate) asks for the deliberate confirmation instead of a spoken "yes".
MESSAGES.update({
    "review_spoken_instruction": ("Just say “Yes, confirm”.", "भेजने के लिए कहें “हाँ, कन्फर्म”।",
                                  "ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "review_instruction_button": ("Tap “Yes, confirm” to send it, or tell me what to change.",
                                  "भेजने के लिए “हाँ, कन्फर्म” दबाएँ, या बताइए क्या बदलना है।",
                                  "ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ, ಅಥವಾ ಏನು ಬದಲಾಯಿಸಬೇಕು ಎಂದು ಹೇಳಿ."),
    "review_device_button": ("To place it, press the button three times quickly. To cancel, press it twice.",
                             "ऑर्डर भेजने के लिए बटन तीन बार जल्दी दबाएँ। रद्द करने के लिए दो बार।",
                             "ಆರ್ಡರ್ ಕಳುಹಿಸಲು ಬಟನ್ ಅನ್ನು ಮೂರು ಬಾರಿ ಬೇಗ ಒತ್ತಿ. ರದ್ದು ಮಾಡಲು ಎರಡು ಬಾರಿ ಒತ್ತಿ."),
})

# --- Round 3: contextual recommendations, menu overviews, offers (docs/RECOMMENDATIONS.md) -------------------
# Spoken replies stay to one or two short sentences; descriptions only when asked. Hindi and Kannada phrasing is
# best-effort and needs review by competent speakers. "{when}" carries its own spacing per language.
MESSAGES.update({
    "or": ("or", "या", "ಅಥವಾ"),
    "this_morning": (" this morning", "सुबह के लिए ", "ಬೆಳಗ್ಗೆಗೆ "),
    "for_lunch": (" for lunch", "दोपहर के खाने में ", "ಮಧ್ಯಾಹ್ನದ ಊಟಕ್ಕೆ "),
    "this_afternoon": (" this afternoon", "शाम के नाश्ते में ", "ಸಂಜೆ ತಿಂಡಿಗೆ "),
    "this_evening": (" this evening", "रात के खाने में ", "ರಾತ್ರಿ ಊಟಕ್ಕೆ "),
    "right_now": (" right now", "अभी ", "ಈಗ "),
    "period_breakfast": ("breakfast", "नाश्ते", "ಉಪಾಹಾರ"),
    "period_lunch": ("lunch", "दोपहर के खाने", "ಮಧ್ಯಾಹ್ನದ ಊಟ"),
    "period_snacks": ("snacks", "शाम के नाश्ते", "ಸಂಜೆ ತಿಂಡಿ"),
    "period_dinner": ("dinner", "रात के खाने", "ರಾತ್ರಿ ಊಟ"),
    "suggest_one": ("I'd recommend the {item}{when}.", "{when}मेरी सलाह है {item}।", "{when}{item} ಚೆನ್ನಾಗಿರುತ್ತೆ."),
    "suggest_pair": ("I'd go with the {item} and {companion}{when}.", "{when}{item} और {companion} अच्छा रहेगा।",
                     "{when}{item} ಮತ್ತು {companion} ಚೆನ್ನಾಗಿರುತ್ತೆ."),
    "suggest_two": ("Would you like {first} or {second}{when}?", "{when}{first} या {second} लेंगे?",
                    "{when}{first} ಅಥವಾ {second} ಬೇಕಾ?"),
    "suggest_list": ("Some good choices{when}: {items}.", "{when}अच्छे विकल्प: {items}।", "{when}ಒಳ್ಳೆಯ ಆಯ್ಕೆಗಳು: {items}."),
    "both_light": ("Both are light.", "दोनों हल्के हैं।", "ಎರಡೂ ಹಗುರ."),
    "two_prices": ("{first} is {first_price} and {second} is {second_price}.",
                   "{first} {first_price} का है और {second} {second_price} का।", "{first} {first_price}, {second} {second_price}."),
    "its_price": ("That's {price}.", "यह {price} का है।", "ಅದು {price}."),
    "its_filling": ("It's quite filling.", "यह भरपेट है।", "ಇದು ಹೊಟ್ಟೆ ತುಂಬಿಸುತ್ತೆ."),
    "would_you_like": ("Would you like that?", "क्या यह लेंगे?", "ಇದು ಬೇಕಾ?"),
    "nothing_in_budget": ("Sorry, nothing fits that budget. Our lowest-priced dish is {item} at {price}.",
                          "माफ़ कीजिए, उस बजट में कुछ नहीं है। सबसे कम दाम का व्यंजन {item} है, {price}।",
                          "ಕ್ಷಮಿಸಿ, ಆ ಬಜೆಟ್‌ನಲ್ಲಿ ಏನೂ ಇಲ್ಲ. ಕಡಿಮೆ ಬೆಲೆಯದು {item}, {price}."),
    "nothing_fits": ("Sorry, nothing on the menu fits that right now. Shall I tell you what we have?",
                     "माफ़ कीजिए, अभी ऐसा कुछ नहीं है। क्या मैं बताऊँ कि क्या उपलब्ध है?",
                     "ಕ್ಷಮಿಸಿ, ಈಗ ಅಂಥದ್ದು ಏನೂ ಇಲ್ಲ. ಏನು ಇದೆ ಅಂತ ಹೇಳಲಾ?"),
    "overview_now": ("We've got {items}{when}.", "{when}{items} है।", "{when}{items} ಇದೆ."),
    "overview_drinks": ("And {drinks} to drink.", "पीने के लिए {drinks} है।", "ಕುಡಿಯಲು {drinks} ಇದೆ."),
    "overview_now_drinks": ("We've got {items}{when}, with {drinks} to drink.",
                            "{when}{items} है, और पीने के लिए {drinks}।", "{when}{items} ಇದೆ, ಕುಡಿಯಲು {drinks}."),
    "overview_also": ("{courses} are on as well.", "{courses} भी हैं।", "{courses} ಕೂಡ ಇವೆ."),
    "overview_course": ("For {course}, we have {items}.", "{course} में हमारे पास {items} है।", "{course}ನಲ್ಲಿ {items} ಇದೆ."),
    "overview_none_for_period": ("We don't have anything marked for {period} right now.",
                                 "अभी {period} के लिए कुछ नहीं है।", "ಈಗ {period}ಕ್ಕೆ ಏನೂ ಇಲ್ಲ."),
    "course_examples": ("{course} like {items}", "{course} जैसे {items}", "{course} — {items}"),
    "overview_courses": ("We have {courses}.", "हमारे पास {courses} हैं।", "ನಮ್ಮಲ್ಲಿ {courses} ಇದೆ."),
    "what_would_you_like": ("What would you like?", "आप क्या लेंगे?", "ನಿಮಗೆ ಏನು ಬೇಕು?"),
    "offer_add": ("Shall I add {items}?", "क्या मैं {items} जोड़ दूँ?", "{items} ಸೇರಿಸಲಾ?"),
    "offer_remove": ("Shall I remove {items}?", "क्या मैं {items} हटा दूँ?", "{items} ತೆಗೆಯಲಾ?"),
    "offer_set": ("Shall I make that {items}?", "क्या मैं इसे {items} कर दूँ?", "{items} ಮಾಡಲಾ?"),
    # Mixed read-backs keep each change's own verb; the result line is DineFlow's arithmetic on the live cart.
    "offer_changes": ("Shall I {changes}?", "क्या मैं {changes}?", "{changes}?"),
    "offer_part_add": ("add {items}", "{items} जोड़ दूँ", "{items} ಸೇರಿಸಲಾ"),
    "offer_part_remove": ("remove {items}", "{items} हटा दूँ", "{items} ತೆಗೆಯಲಾ"),
    "offer_part_set": ("change {item} to {quantity}", "{item} {quantity} कर दूँ", "{item} {quantity} ಮಾಡಲಾ"),
    "offer_result": ("You'd then have {result}.", "तब आपके ऑर्डर में {result} होगा।", "ಆಗ ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿ {result} ಇರುತ್ತದೆ."),
    "offer_modify": ("Shall I make the {items} {preparation}?", "क्या {items} {preparation} कर दूँ?",
                     "{items} {preparation} ಮಾಡಲಾ?"),
    "use_screen_for_order": ("To place or cancel the order, please use the button on the screen.",
                             "ऑर्डर देने या रद्द करने के लिए कृपया स्क्रीन पर बटन दबाएँ।",
                             "ಆರ್ಡರ್ ಮಾಡಲು ಅಥವಾ ರದ್ದು ಮಾಡಲು ದಯವಿಟ್ಟು ಪರದೆಯ ಬಟನ್ ಒತ್ತಿ."),
    "cloud_language_unavailable": (
        "Sorry, I can't understand {name} right now. Please speak English, Hindi or Kannada, or ask for staff.",
        "माफ़ कीजिए, अभी मैं {name} नहीं समझ पा रहा। कृपया हिंदी, अंग्रेज़ी या कन्नड़ में बोलें, या स्टाफ़ को बुलाएँ।",
        "ಕ್ಷಮಿಸಿ, ಈಗ {name} ಅರ್ಥವಾಗುತ್ತಿಲ್ಲ. ದಯವಿಟ್ಟು ಕನ್ನಡ, ಇಂಗ್ಲಿಷ್ ಅಥವಾ ಹಿಂದಿಯಲ್ಲಿ ಮಾತನಾಡಿ, ಅಥವಾ ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ."),
    "heard_check": ("I heard “{transcript}”. Shall I go ahead?", "मैंने सुना “{transcript}”। क्या ऐसा ही करूँ?",
                    "ನಾನು ಕೇಳಿದ್ದು “{transcript}”. ಹಾಗೆಯೇ ಮಾಡಲಾ?"),
    "replace_unclear": ("Which dish should I replace, and with what?", "किस व्यंजन की जगह क्या दूँ?",
                        "ಯಾವ ತಿನಿಸಿನ ಬದಲು ಯಾವುದು ಬೇಕು?"),
    "nothing_more": ("Sure. Just let me know if you'd like anything else.", "ठीक है। कुछ और चाहिए तो बताइए।",
                     "ಸರಿ. ಇನ್ನೇನಾದರೂ ಬೇಕಿದ್ದರೆ ಹೇಳಿ."),
    "mention_generic": ("Good to hear. Just tell me if you'd like to order it.", "अच्छा लगा सुनकर। ऑर्डर करना हो तो बताइए।",
                        "ಕೇಳಿ ಖುಷಿಯಾಯಿತು. ಆರ್ಡರ್ ಮಾಡಬೇಕಿದ್ದರೆ ಹೇಳಿ."),
    "change_or_add": ("Did you want to change how the {item} is made, or add another one?",
                      "क्या आप {item} बनाने का तरीका बदलना चाहते हैं, या एक और जोड़ूँ?",
                      "{item} ಮಾಡುವ ರೀತಿಯನ್ನು ಬದಲಿಸಬೇಕಾ, ಅಥವಾ ಇನ್ನೊಂದು ಸೇರಿಸಲಾ?"),
    "offer_replace": ("Shall I change the {old} to {new}?", "क्या {old} की जगह {new} कर दूँ?",
                      "{old} ಬದಲು {new} ಮಾಡಲಾ?"),
    # "I said plain dosa, not rava dosa" when the rava dosa was already placed: a placed order is never changed here.
    "placed_swap": ("The {old} has already been sent to the kitchen, so I can't change it here; the staff can help with "
                    "that. Nothing has changed. Shall I add {new} to your cart as well?",
                    "{old} पहले ही किचन में भेजा जा चुका है, इसलिए मैं उसे यहाँ नहीं बदल सकता; स्टाफ़ इसमें मदद कर सकते हैं। "
                    "कुछ नहीं बदला। क्या मैं {new} भी कार्ट में जोड़ दूँ?",
                    "{old} ಈಗಾಗಲೇ ಅಡುಗೆಮನೆಗೆ ಹೋಗಿದೆ, ಹಾಗಾಗಿ ಅದನ್ನು ಇಲ್ಲಿ ಬದಲಿಸಲು ಆಗುವುದಿಲ್ಲ; ಸಿಬ್ಬಂದಿ ಸಹಾಯ ಮಾಡುತ್ತಾರೆ. "
                    "ಏನೂ ಬದಲಾಗಿಲ್ಲ. {new} ಅನ್ನೂ ಕಾರ್ಟ್‌ಗೆ ಸೇರಿಸಲಾ?"),
    # Two readings agreed on a change that leaves a dish the customer named untouched: nothing is committed.
    "part_unclear": ("I haven't changed anything yet: I wasn't sure what you wanted for the {items}. Could you say the "
                     "whole change once more?",
                     "मैंने अभी कुछ नहीं बदला: {items} के बारे में आप क्या चाहते हैं, यह साफ़ नहीं हुआ। क्या आप पूरा बदलाव एक बार फिर बताएँगे?",
                     "ನಾನು ಇನ್ನೂ ಏನನ್ನೂ ಬದಲಿಸಿಲ್ಲ: {items} ಬಗ್ಗೆ ನಿಮಗೆ ಏನು ಬೇಕು ಎಂದು ಸ್ಪಷ್ಟವಾಗಲಿಲ್ಲ. ಪೂರ್ತಿ ಬದಲಾವಣೆಯನ್ನು ಇನ್ನೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?"),
    "swap_already": ("Your order has {new} and no {old}, so nothing has changed.",
                     "आपके ऑर्डर में {new} है, {old} नहीं, इसलिए कुछ नहीं बदला।",
                     "ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿ {new} ಇದೆ, {old} ಇಲ್ಲ, ಹಾಗಾಗಿ ಏನೂ ಬದಲಾಗಿಲ್ಲ."),
    "mention_offer": ("Glad to hear it. Would you like to try the {item} too?", "अच्छा लगा सुनकर। क्या आप भी {item} लेंगे?",
                      "ಕೇಳಿ ಖುಷಿಯಾಯಿತು. ನಿಮಗೂ {item} ಬೇಕಾ?"),
    "mention_noted": ("Glad you like the {item}.", "खुशी है कि आपको {item} पसंद है।", "{item} ಇಷ್ಟವಾಗಿದ್ದು ಖುಷಿ."),
    "noted_without": ("Okay, no {item}.", "ठीक है, {item} नहीं।", "ಸರಿ, {item} ಬೇಡ."),
    "offer_named": ("The {item} is a good choice. Would you like one?", "{item} अच्छा विकल्प है। क्या एक लेंगे?",
                    "{item} ಒಳ್ಳೆಯ ಆಯ್ಕೆ. ಒಂದು ಬೇಕಾ?"),
    "which_of_two": ("Which would you like, {first} or {second}?", "{first} या {second}, कौन सा लेंगे?",
                     "{first} ಅಥವಾ {second}, ಯಾವುದು ಬೇಕು?"),
    "offer_declined": ("No problem, I haven't changed anything. What would you like?",
                       "ठीक है, मैंने कुछ नहीं बदला। आप क्या लेंगे?", "ಸರಿ, ನಾನು ಏನೂ ಬದಲಿಸಿಲ್ಲ. ನಿಮಗೆ ಏನು ಬೇಕು?"),
    "not_served_now": ("Sorry, {item} isn't being served right now.", "माफ़ कीजिए, {item} अभी नहीं मिल रहा।",
                       "ಕ್ಷಮಿಸಿ, {item} ಈಗ ಸಿಗುವುದಿಲ್ಲ."),
    "popular_known": ("Going by completed orders, our most ordered dish is the {item}. Would you like that?",
                      "हमारा सबसे ज़्यादा ऑर्डर किया जाने वाला व्यंजन {item} है। क्या यह लेंगे?",
                      "ಹೆಚ್ಚು ಆರ್ಡರ್ ಆಗುವ ತಿನಿಸು {item}. ಇದು ಬೇಕಾ?"),
    "popular_unknown": ("I don't have enough order history to name a bestseller, but the {item} is one of our house specialties.",
                        "अभी यह नहीं कह सकता कि सबसे लोकप्रिय क्या है, पर {item} हमारी खासियत है।",
                        "ಯಾವುದು ಹೆಚ್ಚು ಜನಪ್ರಿಯ ಅಂತ ಈಗ ಹೇಳಕ್ಕಾಗಲ್ಲ, ಆದರೆ {item} ನಮ್ಮ ವಿಶೇಷ."),
    "repeat_specific": ("Sorry, I didn't catch the dish. Could you say just the dish name?",
                        "माफ़ कीजिए, व्यंजन का नाम समझ नहीं आया। सिर्फ़ नाम बताइए?",
                        "ಕ್ಷಮಿಸಿ, ತಿನಿಸಿನ ಹೆಸರು ಕೇಳಿಸಲಿಲ್ಲ. ಹೆಸರು ಮಾತ್ರ ಹೇಳುತ್ತೀರಾ?"),
    "offer_staff_after_failures": ("Sorry, I'm having trouble understanding. You can tell me a dish name, ask what we have, or say \"call a waiter\".",
                                   "माफ़ कीजिए, मुझे समझने में दिक्कत हो रही है। किसी व्यंजन का नाम लें, पूछें कि क्या है, या कहें \"वेटर को बुलाओ\"।",
                                   "ಕ್ಷಮಿಸಿ, ನನಗೆ ಅರ್ಥ ಮಾಡಿಕೊಳ್ಳಲು ಕಷ್ಟವಾಗುತ್ತಿದೆ. ತಿನಿಸಿನ ಹೆಸರು ಹೇಳಿ, ಏನಿದೆ ಎಂದು ಕೇಳಿ, ಅಥವಾ \"ವೇಟರ್ ಕರೆಯಿರಿ\" ಎನ್ನಿ."),
})

# Preference cues. A preference is remembered for the session (and expires with it); it shapes later suggestions.
WORDS.update({
    "filling": "filling|heavy|full meal|proper meal|very hungry|starving|big meal|something heavy|भरपेट|भारी|bhari|"
               "pet bhar|ಹೊಟ್ಟೆ ತುಂಬ|ಹೊಟ್ಟೆ ತುಂಬುವ|hotte tumba",
    "likes_spicy": "something spicy|i like spicy|i want spicy|spicy one|spicy food|तीखा चाहिए|teekha chahiye|ಖಾರ ಬೇಕು|khaara beku",
    "accept_offer": "yes|yeah|yep|yes please|sure|ok|okay|ok sure|fine|that s fine|sounds good|go ahead|let s do that|"
                    "i ll have that|i ll take it|i ll take that|that one|haan|haa|ha ji|haan ji|theek hai|हाँ|हां|हाँ जी|"
                    "ठीक है|houdu|haudu|sari|ಹೌದು|ಸರಿ|ಆಯ್ತು|aaytu",
    "decline_offer": "no|no thanks|no thank you|nope|not that|not now|something else|nahi|nahin|नहीं|नहीं चाहिए|beda|"
                     "ಬೇಡ|illa|ಇಲ್ಲ",
    "more_options": "more options|other options|something else|anything else|few options|some options|other choices|"
                    "what else|aur kya|और क्या|ಬೇರೆ ಏನು|bere enu",
    "enough_food": "enough food|ordered enough|no more food|already full|enough to eat|बस खाना काफी है|ಸಾಕು ಊಟ",
    "exclusion_cue": "no|not|without|don t want|dont want|avoid|except|other than|nothing with|बिना|नहीं|bina|illade|ಇಲ್ಲದೆ|ಬೇಡ",
    "special": "special|speciality|specialty|specialities|specialties|famous|signature|chef s special|खास|स्पेशल|ವಿಶೇಷ|speshal",
    "negation": "no|not|don t|do not|dont|never|without|nothing|none|nahi|nahin|mat|नहीं|मत|ना|beda|bedi|illa|ಬೇಡ|ಇಲ್ಲ|ಬೇಡಿ",
    "prefer_cue": "prefer|i like|i love|i d like|rather have|पसंद|pasand|ಇಷ್ಟ",
    "period_breakfast": "breakfast|morning|tiffin|nashta|नाश्ता|नाश्ते|ಉಪಾಹಾರ|ತಿಂಡಿ|tindi",
    "period_lunch": "lunch|afternoon meal|दोपहर|ಮಧ್ಯಾಹ್ನ|oota",
    "period_dinner": "dinner|supper|night|रात|ರಾತ್ರಿ|raatri",
    "period_snacks": "snack|snacks|evening snack|tea time|chai time|शाम|ಸಂಜೆ",
})
PARTY_WORDS = r"(?:people|persons|person|of us|log|लोग|ಜನ|jana|members)"


# ---------------------------------------------------------------------------------------------------------------------
# Dietary intelligence vocabulary (docs/DIETARY_INTELLIGENCE.md; read by diet_reading.py). English, Hindi and Kannada
# (native script and common romanized forms); cloud-assisted languages arrive as verified English renderings.
# Hindi and Kannada entries need native-speaker review. Every entry is a phrase matched on word boundaries after
# understanding.normalize ("I'm" -> "i m", "don't" -> "don t").
# ---------------------------------------------------------------------------------------------------------------------
# The preparation options the stable release (f479c6a) represents on its own; anything else is a kitchen note.
STABLE_PREPARATIONS = ("mild", "extra_spicy", "no_onion", "less_sugar", "no_sugar", "salted", "sweet", "extra_chutney")

DIET_WORDS = {
    # Subjects of allergies, intolerances, exclusions and ingredient questions.
    "subj_milk": "milk|dairy|dairy products|milk products|doodh|दूध|डेयरी|ಹಾಲು|ಹಾಲಿನ ಉತ್ಪನ್ನ|ಡೈರಿ|haalu|milk protein",
    "subj_lactose": "lactose|लैक्टोज|लैक्टोस|ಲ್ಯಾಕ್ಟೋಸ್|ಲ್ಯಾಕ್ಟೋಸ್‌",
    "subj_yogurt": "yogurt|yoghurt|curd|curds|dahi|दही|ಮೊಸರು|mosaru",
    "subj_butter": "butter|makhan|मक्खन|बटर|ಬೆಣ್ಣೆ|benne",
    "subj_ghee": "ghee|घी|ತುಪ್ಪ|tuppa",
    "subj_peanuts": "peanut|peanuts|groundnut|groundnuts|moongphali|mungfali|मूंगफली|मूँगफली|ಕಡಲೆಕಾಯಿ|ಶೇಂಗಾ|kadlekai|shenga",
    "subj_cashews": "cashew|cashews|cashew nut|cashew nuts|kaju|काजू|ಗೋಡಂಬಿ|godambi",
    "subj_tree_nuts": "nut|nuts|tree nut|tree nuts|almond|almonds|badam|pistachio|walnut|walnuts|मेवे|बादाम|ಬಾದಾಮಿ|ಬೀಜಗಳು",
    "subj_gluten": "gluten|wheat|गेहूं|गेहूँ|ग्लूटेन|ಗೋಧಿ|ಗ್ಲುಟೆನ್|ಗ್ಲೂಟೆನ್",
    "subj_egg": "egg|eggs|anda|ande|अंडा|अंडे|ಮೊಟ್ಟೆ|motte",
    "subj_sesame": "sesame|til|gingelly|तिल|ಎಳ್ಳು|ellu",
    "subj_soy": "soy|soya|सोया|ಸೋಯಾ",
    "subj_mustard": "mustard|sarson|सरसों|ಸಾಸಿವೆ",
    "subj_coconut": "coconut|nariyal|नारियल|ತೆಂಗಿನಕಾಯಿ",
    "subj_onion": "onion|onions|pyaz|pyaaz|प्याज|ಈರುಳ್ಳಿ|eerulli",
    "subj_garlic": "garlic|lahsun|lehsun|लहसुन|ಬೆಳ್ಳುಳ್ಳಿ|bellulli",
    "subj_sugar": "sugar|cheeni|chini|चीनी|शक्कर|ಸಕ್ಕರೆ|sakkare",
    "subj_meat": "meat|non veg|non vegetarian|chicken|मांस|ಮಾಂಸ",
    "subj_paneer": "paneer|पनीर|ಪನೀರ್",
    "subj_chutney": "chutney|chatni|चटनी|ಚಟ್ನಿ",
    # Allergy and intolerance declarations ("allergic to X", "X allergy", "मुझे X से एलर्जी है").
    "allergic": "allergic|allergy|allergies|एलर्जी|ಅಲರ್ಜಿ|allergic hoon|allergic hai",
    "intolerant": "intolerant|intolerance|इनटॉलरेंट|इनटॉलरेंस|ಇನ್‌ಟಾಲರೆಂಟ್|ಇನ್ಟಾಲರೆಂಟ್|ಅಸಹಿಷ್ಣುತೆ|doesn t suit me|does not suit me|suit nahi karta|सूट नहीं करता",
    "severe": "severe|serious|very allergic|anaphylactic|गंभीर|ತೀವ್ರ",
    "self_marker": "i|i m|i am|me|my|mujhe|मुझे|मैं|मेरा|मेरी|ನನಗೆ|ನಾನು|ನನ್ನ|naanu|nanage",
    "table_marker": "we|we re|we are|all of us|everyone|everybody|our table|the whole table|hum|हम|हम सब|ನಾವು|ನಮಗೆ|ನಾವೆಲ್ಲ",
    "other_marker": "my friend|my wife|my husband|my son|my daughter|my mother|my father|my mom|my dad|my kid|my child|"
                    "my colleague|my brother|my sister|my partner|he|she|he s|she s|him|her|friend|मेरे दोस्त|मेरी दोस्त|"
                    "मेरी पत्नी|मेरे पति|मेरे बेटे|मेरी बेटी|उसे|उन्हें|ನನ್ನ ಸ್ನೇಹಿತ|ನನ್ನ ಹೆಂಡತಿ|ನನ್ನ ಗಂಡ|ಅವರಿಗೆ|ಅವನಿಗೆ|ಅವಳಿಗೆ",
    "for_other": "for my friend|for my wife|for my husband|for my son|for my daughter|for my mother|for my father|"
                 "for my mom|for my dad|for my kid|for my child|for my colleague|for my brother|for my sister|for him|for her|"
                 "मेरे दोस्त के लिए|उसके लिए|ನನ್ನ ಸ್ನೇಹಿತನಿಗೆ|ಅವರಿಗೆ",
    "for_self": "for me|for myself|mere liye|मेरे लिए|ನನಗೆ",
    # Diets.
    "vegan": "vegan|vegans|वीगन|ವೀಗನ್|plant based",
    "jain": "jain|jains|जैन|ಜೈನ|jain food|jain diet",
    "vegetarian_self": "i m vegetarian|i am vegetarian|i m a vegetarian|i am a vegetarian|i eat only veg|i only eat veg|"
                       "i don t eat meat|i do not eat meat|i don t eat non veg|i do not eat non veg|i m pure veg|"
                       "i am pure veg|मैं शाकाहारी हूं|मैं शाकाहारी हूँ|मैं वेज हूं|ನಾನು ಸಸ್ಯಾಹಾರಿ|ನಾನು ವೆಜ್",
    # Exclusions, dislikes and continuing preferences.
    "dont_eat": "i don t eat|i do not eat|i can t eat|i cannot eat|i can not eat|i avoid|i m avoiding|i am avoiding|"
                "avoiding|i don t take|i do not take|i can t have|i cannot have|i m off|i am off|keep away|no|"
                "नहीं खाता|नहीं खाती|नहीं खा सकता|नहीं खा सकती|नहीं खाते|ತಿನ್ನುವುದಿಲ್ಲ|ತಿನ್ನಲ್ಲ|ತಿನ್ನಲ್ಲ|nahi khata|nahi khati",
    "dislike": "i don t like|i do not like|i hate|not a fan of|पसंद नहीं|ಇಷ್ಟವಿಲ್ಲ|pasand nahi",
    "avoid_in_food": "avoid|keep|leave out|no|without",
    "continuing": "in my food|in my dishes|for all my|for everything|throughout|all my food|anything i order|"
                  "मेरे खाने में|ನನ್ನ ಊಟದಲ್ಲಿ",
    "oily_dislike": "oily food|oily|greasy|deep fried food|fried food|तेल वाला|तला हुआ|ಎಣ್ಣೆ ಹೆಚ್ಚು|ಕರಿದ",
    # Retractions and resets.
    "retract": "not anymore|no longer|i m not|i am not|i can eat|i can have|i can take|is fine now|is okay now|forget|"
               "cancel my|remove my|ignore my|actually i m not|actually i am not|अब नहीं|भूल जाओ|ಮರೆತುಬಿಡಿ",
    "reset_profile": "forget my dietary|forget my preferences|forget my restrictions|clear my preferences|"
                     "clear my dietary|reset my preferences|no dietary restrictions|no restrictions|no allergies|"
                     "i have no allergies|i don t have any allergies|मेरी पसंद भूल जाओ|ಯಾವುದೇ ಅಲರ್ಜಿ ಇಲ್ಲ",
    # Nutrition and constraints.
    "calories": "calorie|calories|kcal|cal|cals|कैलोरी|ಕ್ಯಾಲೊರಿ|ಕ್ಯಾಲೋರಿ|ಕ್ಯಾಲರಿ|calori",
    "protein": "protein|proteins|प्रोटीन|ಪ್ರೋಟೀನ್|ಪ್ರೊಟೀನ್",
    "fat": "fat|fats|fat content|वसा|फैट|ಕೊಬ್ಬು|ಫ್ಯಾಟ್",
    "carbs": "carb|carbs|carbohydrate|carbohydrates|कार्ब्स|कार्बोहाइड्रेट|ಕಾರ್ಬ್",
    "fibre": "fibre|fiber|फाइबर|ಫೈಬರ್",
    "sugar_content": "sugar content|how much sugar|sugar in",
    "sodium": "sodium|salt content|सोडियम|ಸೋಡಿಯಂ",
    "nutrition": "nutrition|nutritional|nutrition facts|nutritional information|nutritional value|nutrition info|"
                 "macros|पोषण|ಪೌಷ್ಟಿಕ",
    "high": "high|high in|rich in|lots of|plenty of|more|most|maximum|max|good amount of|ज्यादा|अधिक|ಹೆಚ್ಚು|jyada|zyada",
    "low": "low|low in|less|least|lower|minimum|min|light on|little|कम|ಕಡಿಮೆ|kam",
    "under": "under|below|less than|within|max|maximum|at most|up to|upto|no more than|not more than|limit of|limit is|"
             "से कम|के अंदर|तक|ಕ್ಕಿಂತ ಕಡಿಮೆ|ಒಳಗೆ",
    "at_least": "at least|atleast|minimum|min|more than|over|above|कम से कम|ಕನಿಷ್ಠ",
    "remaining": "remaining|left|to spare|बचा|बची|बाकी|ಉಳಿದಿದೆ|ಬಾಕಿ",
    "limit_continuing": "limit of|my limit|my calorie limit|calorie budget|i have a limit|i only have|i ve got|i have got|"
                        "stay under|stay below|stay within|keep it under|keep it below|keep my meal under|"
                        "keep my order under|keep the meal under|keep the order under|not go over|don t want to go over|"
                        "don t go over|"
                        "allowance|meri limit|मेरी लिमिट|ನನ್ನ ಮಿತಿ",
    "per_meal": "this meal|my meal|total|in total|altogether|for the meal|whole meal|combined|together",
    "soft": "preferably|ideally|if possible|roughly|around|about|approximately|or so|ish",
    "light_compare": "lighter|lightest|healthier|healthiest|heavier|heaviest|less heavy|हल्का|ಹಗುರ",
    "gym": "gym|workout|working out|exercise|training|bodybuilding|muscle|after the gym|जिम|ಜಿಮ್",
    "diet_generic": "on a diet|dieting|watching my weight|losing weight|lose weight|डाइट|ಡಯಟ್",
    "healthy": "healthy|healthiest|healthy option|healthy options|सेहतमंद|हेल्दी|ಆರೋಗ್ಯಕರ",
    "low_oil_phrase": "less oily|less oil|not oily|not too oily|low oil|minimal oil|little oil|no oil|without much oil|"
                      "light on oil|less greasy|not greasy|kam tel|कम तेल|कम तेल वाला|ಕಡಿಮೆ ಎಣ್ಣೆ|ಎಣ್ಣೆ ಕಡಿಮೆ",
    "low_cal_phrase": "low calorie|low calories|low cal|low kcal|light|lightest|fewest calories|least calories|"
                      "lowest calorie|lowest calories|कम कैलोरी|ಕಡಿಮೆ ಕ್ಯಾಲೊರಿ",
    "sugar_free_pref": "sugar free|sugarless|no sugar|without sugar|avoid sugar|avoiding sugar|diabetic friendly|"
                       "less sugar|low sugar",
    # Questions.
    "how_many": "how many|how much|what is the|what are the|what s the|tell me the|kitni|kitna|कितनी|कितना|ಎಷ್ಟು|eshtu",
    "compare_which": "which|which one|which dish|which is|which has|what has|कौन सा|कौन सी|कौनसा|ಯಾವುದು|ಯಾವ",
    "more_than": "more|higher|most|highest|bigger|ज्यादा|अधिक|ಹೆಚ್ಚು",
    "less_than": "less|lower|least|lowest|fewer|fewest|smaller|कम|ಕಡಿಮೆ",
    "contains_q": "contain|contains|containing|have|has|got|is there|are there|any|made with|made of|made from|"
                  "cooked in|cooked with|use|uses|used|in it|में है|है क्या|डाला|ಇದೆಯಾ|ಹಾಕಿದ್ದೀರಾ|ಬಳಸುತ್ತೀರಾ",
    "ingredients_q": "ingredient|ingredients|what is in|what s in|what goes in|what goes into|made of|what is it made|"
                     "how is it made|सामग्री|किससे बना|क्या डाला|ಪದಾರ್ಥ|ಪದಾರ್ಥಗಳು|ಏನಿದೆ|ಯಾವುದರಿಂದ ಮಾಡಿದ",
    "method_q": "fried or grilled|grilled or fried|is it fried|is it grilled|deep fried|how is it cooked|how is it prepared|"
                "how is it made|how do you make|how do you cook|how is this prepared|how is that prepared|cooking method|"
                "प्रकार से बनता|कैसे बनता|कैसे बनाते|ತಯಾರಿಸುತ್ತೀರಿ|ಹೇಗೆ ಮಾಡುತ್ತೀರಿ",
    "marinade_q": "marinade|marinated|marination|मसाला लगा|मैरिनेड|ಮ್ಯಾರಿನೇಡ್",
    "flour_q": "atta|maida|flour|आटा|मैदा|ಮೈದಾ|ಹಿಟ್ಟು|whole wheat|refined flour",
    "batter_q": "batter|घोल|ಹಿಟ್ಟು",
    "describe_q": "what is|what s|tell me about|describe|what kind of dish|क्या होता है|क्या है|ಏನು",
    "difference_q": "difference between|different from|how is .* different|फर्क|अंतर|ವ್ಯತ್ಯಾಸ",
    "can_without": "can you make|can i get|can i have|could you make|can it be made|is it possible|can you do|"
                   "can you prepare|is it available without|be made|be prepared|be cooked|be served|come without|"
                   "क्या आप बना|बना सकते|बन सकता|बन सकती|ಮಾಡಬಹುದಾ|ಮಾಡಬಹುದೇ",
    "availability_q": "do you have|do you serve|do you guys have|have you got|you have|is there any|is there|are there any|"
                      "do you make|is .* available|any chance of|आपके पास|मिलेगा|मिलेगी|मिलता है|है क्या|ಇದೆಯಾ|ಸಿಗುತ್ತಾ|ಸಿಗುತ್ತದೆಯಾ|ಇದೆಯೇ|milega|milegi|hai kya",
    "allergen_free": "allergen free|allergy free|allergy friendly|without allergens|without my allergens|no allergens|"
                     "safe for allergies|एलर्जी फ्री|ಅಲರ್ಜಿ ಇಲ್ಲದ",
    "what_can_i_eat": "what can i eat|what can i have|what should i eat|what should i have|what should i order|"
                      "what do you suggest|what would you suggest|what would you recommend|what do you recommend|"
                      "anything for me|options for me|what are my options|which dishes|which dish|what can i order|"
                      "suggest|recommend|recommendation|something|anything|options|option|क्या खा सकता|क्या खा सकती|"
                      "क्या खाऊं|सुझाव|बताओ|ಏನು ತಿನ್ನಬಹುದು|ಸಲಹೆ|ಶಿಫಾರಸು",
    "order_verb": "give me|get me|i ll have|i will have|i ll take|i will take|i want|i d like|i would like|add|order|bring|"
                  "can i get|could i get|let me have|make it|one|two|three|send|देना|दो|दीजिए|लाओ|चाहिए|ಕೊಡಿ|ಬೇಕು|ಸೇರಿಸಿ|"
                  "de do|dena|chahiye|kodi|beku",
    "this_dish": "it|this|that|this dish|that dish|this one|that one|the same|isme|इसमें|उसमें|ಇದರಲ್ಲಿ|ಅದರಲ್ಲಿ",
    "my_order": "my order|my cart|my meal|the order|my current order|current order|my food|everything|all of it|"
                "my plate|मेरे ऑर्डर|मेरा ऑर्डर|ನನ್ನ ಆರ್ಡರ್|order mein",
    "servings": "servings|serving|plates|plate|portions|portion|pieces|piece|cups|cup|glasses|glass",
    # Preparation notes beyond the restaurant's original option codes (notes.REQUEST_CODES).
    "note_no_garlic": "no garlic|without garlic|garlic free|बिना लहसुन|लहसुन के बिना|ಬೆಳ್ಳುಳ್ಳಿ ಬೇಡ|ಬೆಳ್ಳುಳ್ಳಿ ಇಲ್ಲದೆ|no lahsun|bina lahsun",
    "note_less_oil": "less oil|less oily|not oily|not too oily|low oil|minimal oil|little oil|light on oil|less greasy|"
                     "kam tel|कम तेल|ಕಡಿಮೆ ಎಣ್ಣೆ|ಎಣ್ಣೆ ಕಡಿಮೆ",
    "note_no_butter": "no butter|without butter|butter free|बिना मक्खन|बिना बटर|ಬೆಣ್ಣೆ ಬೇಡ|ಬೆಣ್ಣೆ ಇಲ್ಲದೆ|bina butter",
    "note_no_ghee": "no ghee|without ghee|बिना घी|ತುಪ್ಪ ಬೇಡ|ತುಪ್ಪ ಇಲ್ಲದೆ|bina ghee",
    "note_no_yogurt": "no yogurt|without yogurt|no yoghurt|without yoghurt|no curd|without curd|no dahi|बिना दही|"
                      "दही के बिना|ಮೊಸರು ಬೇಡ|ಮೊಸರು ಇಲ್ಲದೆ|bina dahi",
    "note_no_dairy": "no dairy|without dairy|dairy free|non dairy|no milk products|बिना डेयरी|डेयरी फ्री|ಹಾಲಿನ ಉತ್ಪನ್ನ ಬೇಡ|ಡೈರಿ ಬೇಡ",
    "note_no_peanuts": "no peanut|no peanuts|without peanut|without peanuts|peanut free|बिना मूंगफली|ಕಡಲೆಕಾಯಿ ಬೇಡ",
    "note_no_cashews": "no cashew|no cashews|without cashew|without cashews|बिना काजू|ಗೋಡಂಬಿ ಬೇಡ",
    "note_no_nuts": "no nuts|without nuts|nut free",
    "note_no_egg": "no egg|without egg|eggless|egg free|बिना अंडा|ಮೊಟ್ಟೆ ಬೇಡ",
    "note_no_chutney": "no chutney|without chutney|बिना चटनी|ಚಟ್ನಿ ಬೇಡ",
    "note_extra_sugar": "extra sugar|more sugar|sweeter|ज्यादा चीनी|ज़्यादा चीनी|ಹೆಚ್ಚು ಸಕ್ಕರೆ|zyada cheeni",
    "note_less_salt": "less salt|low salt|कम नमक|ಕಡಿಮೆ ಉಪ್ಪು",
    "note_no_sugar_added": "no added sugar|without added sugar|unsweetened",
    # Taking a note back ("regular spice is fine", "normal sugar", "no need for extra chutney").
    "note_regular": "regular|normal|usual|as usual|standard|the normal way|the regular way|is fine|are fine|is okay|"
                    "is ok|सामान्य|नॉर्मल|ನಾರ್ಮಲ್|ಸಾಮಾನ್ಯ",
    "note_cancel": "no need for|no need of|don t need|do not need|skip the|remove the|cancel the|drop the|forget the|"
                   "take off the|without the",
    "spice_word": "spice|spicy|spiciness|teekha|तीखा|ಖಾರ",
    "sugar_word": "sugar|sweet|cheeni|चीनी|ಸಕ್ಕರೆ",
    "split_servings": "one with|one without|the other|other one|another with|another without|one of them|"
                      "एक में|एक बिना|ಒಂದು",
}

# Intelligent group ordering (group.py, group_turn.py; docs/GROUP_ORDERING.md): (English, Hindi, Kannada). Cloud-assisted
# languages are answered in English and localized afterwards, like every other reply.
MESSAGES.update({
    "g_proposal": ("For {size}, I'd suggest {lines}. That comes to {total}{budget}.",
                   "{size} लोगों के लिए मेरा सुझाव: {lines}। कुल {total}{budget}।",
                   "{size} ಜನರಿಗೆ ನನ್ನ ಸಲಹೆ: {lines}. ಒಟ್ಟು {total}{budget}."),
    "g_within": (", within your {budget} budget", ", आपके {budget} के बजट के अंदर", ", ನಿಮ್ಮ {budget} ಬಜೆಟ್ ಒಳಗೆ"),
    "g_with_cart": (" ({combined} with what's already in your order)", " (आपके ऑर्डर में पहले से मौजूद चीज़ों के साथ {combined})",
                    " (ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿ ಈಗಾಗಲೇ ಇರುವುದರ ಜೊತೆ {combined})"),
    "g_estimate": ("Quantities are estimates: one main per person.", "मात्रा अनुमान है: हर व्यक्ति के लिए एक मेन डिश।",
                   "ಪ್ರಮಾಣ ಅಂದಾಜು: ಪ್ರತಿ ವ್ಯಕ್ತಿಗೆ ಒಂದು ಮುಖ್ಯ ಖಾದ್ಯ."),
    "g_estimate_bread": ("Quantities are estimates: one main per person, with two naans for each curry.",
                         "मात्रा अनुमान है: हर व्यक्ति के लिए एक मेन डिश, हर करी के साथ दो नान।",
                         "ಪ್ರಮಾಣ ಅಂದಾಜು: ಪ್ರತಿ ವ್ಯಕ್ತಿಗೆ ಒಂದು ಮುಖ್ಯ ಖಾದ್ಯ, ಪ್ರತಿ ಕರಿಗೆ ಎರಡು ನಾನ್."),
    "g_children": ("I've counted a full portion for each child.", "हर बच्चे के लिए पूरी मात्रा गिनी है।",
                   "ಪ್ರತಿ ಮಗುವಿಗೆ ಪೂರ್ಣ ಪ್ರಮಾಣ ಎಣಿಸಿದ್ದೇನೆ."),
    "g_individual": ("The {items} is for the diner with {needs}.", "{items} उनके लिए है जिन्हें {needs} है।",
                     "{items} {needs} ಇರುವವರಿಗೆ."),
    "g_allergy_kitchen": ("The kitchen will see the allergy note.", "किचन को एलर्जी का नोट दिखेगा।",
                          "ಅಡುಗೆಮನೆಗೆ ಅಲರ್ಜಿ ಟಿಪ್ಪಣಿ ಕಾಣಿಸುತ್ತದೆ."),
    "g_ask_add": ("Shall I add it to your order?", "क्या मैं इसे आपके ऑर्डर में जोड़ दूँ?", "ಇದನ್ನು ನಿಮ್ಮ ಆರ್ಡರ್‌ಗೆ ಸೇರಿಸಲೇ?"),
    "g_cheaper": ("Here's a cheaper option.", "यह एक सस्ता विकल्प है।", "ಇದು ಕಡಿಮೆ ಬೆಲೆಯ ಆಯ್ಕೆ."),
    "g_cheapest": ("That's already the lowest-priced meal I can put together for this.",
                   "इसके लिए यही सबसे कम दाम वाला खाना है जो मैं बना सकता हूँ।",
                   "ಇದಕ್ಕೆ ನಾನು ಮಾಡಬಹುದಾದ ಅತಿ ಕಡಿಮೆ ಬೆಲೆಯ ಊಟ ಇದೇ."),
    "g_over_budget": ("That would come to at least {minimum}, over your {budget} budget.",
                      "उसमें कम से कम {minimum} लगेंगे, जो आपके {budget} के बजट से ज़्यादा है।",
                      "ಅದಕ್ಕೆ ಕನಿಷ್ಠ {minimum} ಆಗುತ್ತದೆ, ನಿಮ್ಮ {budget} ಬಜೆಟ್‌ಗಿಂತ ಹೆಚ್ಚು."),
    "g_keep_previous": ("I can keep the earlier suggestion for {total}, or you could raise the budget.",
                        "मैं पिछला सुझाव {total} में रख सकता हूँ, या आप बजट बढ़ा सकते हैं।",
                        "ಹಿಂದಿನ ಸಲಹೆಯನ್ನು {total}ಗೆ ಇಡಬಹುದು, ಅಥವಾ ಬಜೆಟ್ ಹೆಚ್ಚಿಸಬಹುದು."),
    "g_raise_budget": ("Would you like to raise the budget or change something?",
                       "क्या आप बजट बढ़ाना या कुछ बदलना चाहेंगे?", "ಬಜೆಟ್ ಹೆಚ್ಚಿಸಬೇಕೇ ಅಥವಾ ಏನಾದರೂ ಬದಲಿಸಬೇಕೇ?"),
    "g_none": ("I couldn't put together a meal that meets all of that: {why}.",
               "मैं ऐसा खाना नहीं बना सका जो यह सब पूरा करे: {why}।", "ಇವೆಲ್ಲವನ್ನೂ ಪೂರೈಸುವ ಊಟ ಮಾಡಲಾಗಲಿಲ್ಲ: {why}."),
    "g_none_allergy": ("Staff can help with the allergy.", "एलर्जी के बारे में स्टाफ मदद कर सकते हैं।",
                       "ಅಲರ್ಜಿ ಬಗ್ಗೆ ಸಿಬ್ಬಂದಿ ಸಹಾಯ ಮಾಡಬಹುದು."),
    "g_declined": ("No problem. Tell me what to change, or order as usual.",
                   "कोई बात नहीं। बताइए क्या बदलना है, या सामान्य तरह से ऑर्डर कीजिए।",
                   "ಪರವಾಗಿಲ್ಲ. ಏನು ಬದಲಿಸಬೇಕು ಹೇಳಿ, ಅಥವಾ ಎಂದಿನಂತೆ ಆರ್ಡರ್ ಮಾಡಿ."),
    "g_already": ("That meal is already in your order. Your total is {total}.",
                  "वह खाना पहले ही आपके ऑर्डर में है। आपका कुल {total} है।",
                  "ಆ ಊಟ ಈಗಾಗಲೇ ನಿಮ್ಮ ಆರ್ಡರ್‌ನಲ್ಲಿದೆ. ನಿಮ್ಮ ಒಟ್ಟು {total}."),
    "g_no_option": ("I suggested only one meal. Shall I add that one?", "मैंने एक ही खाना सुझाया था। क्या वही जोड़ दूँ?",
                    "ನಾನು ಒಂದೇ ಊಟ ಸೂಚಿಸಿದ್ದೆ. ಅದನ್ನೇ ಸೇರಿಸಲೇ?"),
    "g_unavailable": ("{items} is no longer available, so I haven't added anything.",
                      "{items} अब उपलब्ध नहीं है, इसलिए मैंने कुछ नहीं जोड़ा।",
                      "{items} ಈಗ ಲಭ್ಯವಿಲ್ಲ, ಆದ್ದರಿಂದ ಏನನ್ನೂ ಸೇರಿಸಿಲ್ಲ."),
    "g_price_changed": ("The price of {items} has changed, so I haven't added anything.",
                        "{items} का दाम बदल गया है, इसलिए मैंने कुछ नहीं जोड़ा।",
                        "{items} ಬೆಲೆ ಬದಲಾಗಿದೆ, ಆದ್ದರಿಂದ ಏನನ್ನೂ ಸೇರಿಸಿಲ್ಲ."),
    "g_now_over": ("With your current order it would come to {total}, over your {budget} budget, so I haven't added it.",
                   "आपके मौजूदा ऑर्डर के साथ यह {total} होगा, जो {budget} के बजट से ज़्यादा है, इसलिए नहीं जोड़ा।",
                   "ನಿಮ್ಮ ಈಗಿನ ಆರ್ಡರ್ ಜೊತೆ ಇದು {total} ಆಗುತ್ತದೆ, {budget} ಬಜೆಟ್‌ಗಿಂತ ಹೆಚ್ಚು, ಆದ್ದರಿಂದ ಸೇರಿಸಿಲ್ಲ."),
    "g_instead": ("Instead:", "इसके बजाय:", "ಬದಲಿಗೆ:"),
    "g_total_is": ("The suggested meal comes to {total}.", "सुझाया गया खाना कुल {total} का है।",
                   "ಸೂಚಿಸಿದ ಊಟ ಒಟ್ಟು {total}."),
    "g_nutrition": ("The suggested meal has about {kcal} kcal and {protein} g of protein in total.",
                    "सुझाए गए खाने में कुल लगभग {kcal} kcal और {protein} ग्राम प्रोटीन है।",
                    "ಸೂಚಿಸಿದ ಊಟದಲ್ಲಿ ಒಟ್ಟು ಸುಮಾರು {kcal} kcal ಮತ್ತು {protein} ಗ್ರಾಂ ಪ್ರೋಟೀನ್ ಇದೆ."),
    "g_nutrition_partial": ("{items} has no recorded nutrition, so that total leaves it out.",
                            "{items} की पोषण जानकारी दर्ज नहीं है, इसलिए यह कुल उसके बिना है।",
                            "{items} ಪೋಷಕಾಂಶ ದಾಖಲಾಗಿಲ್ಲ, ಆದ್ದರಿಂದ ಈ ಒಟ್ಟು ಅದನ್ನು ಬಿಟ್ಟಿದೆ."),
    "g_nutrition_none": ("Nutrition isn't recorded for these dishes.", "इन व्यंजनों की पोषण जानकारी दर्ज नहीं है।",
                         "ಈ ತಿನಿಸುಗಳ ಪೋಷಕಾಂಶ ದಾಖಲಾಗಿಲ್ಲ."),
    "g_kcal_person": ("Each main is under {limit} kcal per serving.", "हर मेन डिश एक सर्विंग में {limit} kcal से कम है।",
                      "ಪ್ರತಿ ಮುಖ್ಯ ಖಾದ್ಯ ಒಂದು ಸರ್ವಿಂಗ್‌ಗೆ {limit} kcal ಒಳಗೆ."),
    "g_kcal_total": ("The whole meal is about {kcal} kcal, under your {limit} kcal total.",
                     "पूरा खाना लगभग {kcal} kcal है, आपकी {limit} kcal की सीमा से कम।",
                     "ಇಡೀ ಊಟ ಸುಮಾರು {kcal} kcal, ನಿಮ್ಮ {limit} kcal ಮಿತಿಯ ಒಳಗೆ."),
    "g_why_over_budget": ("nothing fits the budget", "कुछ भी बजट में नहीं आता", "ಯಾವುದೂ ಬಜೆಟ್‌ಗೆ ಹೊಂದುವುದಿಲ್ಲ"),
    "g_why_no_dish": ("no available dish suits {who}", "{who} के लिए कोई उपलब्ध व्यंजन उपयुक्त नहीं है",
                      "{who} ಅವರಿಗೆ ಸರಿಹೊಂದುವ ಲಭ್ಯ ತಿನಿಸು ಇಲ್ಲ"),
    "g_who_restricted": ("the diner with the stated restriction", "बताई गई पाबंदी वाले व्यक्ति", "ಹೇಳಿದ ನಿರ್ಬಂಧ ಇರುವವರು"),
    "g_who_vegetarian": ("the vegetarians", "शाकाहारी लोगों", "ಸಸ್ಯಾಹಾರಿಗಳು"),
    "g_who_table": ("everyone at the table", "टेबल पर सभी", "ಮೇಜಿನಲ್ಲಿರುವ ಎಲ್ಲರೂ"),
    "g_too_many": ("For a group larger than {limit}, our staff will help you plan the meal.",
                   "{limit} से ज़्यादा लोगों के लिए हमारा स्टाफ खाना तय करने में मदद करेगा।",
                   "{limit}ಕ್ಕಿಂತ ಹೆಚ್ಚು ಜನರಿಗೆ ನಮ್ಮ ಸಿಬ್ಬಂದಿ ಊಟ ಯೋಜಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತಾರೆ."),
})
