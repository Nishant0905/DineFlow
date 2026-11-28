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
    "allergy": ("Tell me the dish name. For allergies, verify ingredients and cross-contact with the staff.", "व्यंजन का नाम बताएँ। एलर्जी के लिए सामग्री और दूसरे खाद्य पदार्थों के संपर्क की जानकारी स्टाफ से लें।", "ತಿನಿಸಿನ ಹೆಸರು ತಿಳಿಸಿ. ಅಲರ್ಜಿಗಾಗಿ ಪದಾರ್ಥಗಳು ಮತ್ತು ಇತರ ಆಹಾರದ ಸಂಪರ್ಕವನ್ನು ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ."),
    "unrecorded": ("None recorded", "दर्ज नहीं", "ದಾಖಲಾಗಿಲ್ಲ"),
    "updated": ("Order updated. Your total is {total}.", "ऑर्डर अपडेट हुआ। कुल {total} है।", "ಆರ್ಡರ್ ಬದಲಾಗಿದೆ. ಒಟ್ಟು {total}."),
    "quantity": ("Use a quantity between 1 and 20. Say remove to delete an item.", "मात्रा 1 से 20 के बीच रखें। व्यंजन हटाने के लिए “हटाओ” कहें।", "ಪ್ರಮಾಣ 1 ರಿಂದ 20 ರ ನಡುವೆ ಇರಲಿ. ತಿನಿಸು ತೆಗೆಯಲು “ತೆಗೆದುಹಾಕಿ” ಎಂದು ಹೇಳಿ."),
    "unavailable": ("That dish is currently unavailable.", "यह व्यंजन अभी उपलब्ध नहीं है।", "ಈ ತಿನಿಸು ಈಗ ಲಭ್ಯವಿಲ್ಲ."),
    "cart_unavailable": ("A cart item is unavailable. Remove it before confirming.", "ऑर्डर का एक व्यंजन उपलब्ध नहीं है। पुष्टि से पहले उसे हटाएँ।", "ಆರ್ಡರ್‌ನ ಒಂದು ತಿನಿಸು ಲಭ್ಯವಿಲ್ಲ. ದೃಢೀಕರಿಸುವ ಮೊದಲು ಅದನ್ನು ತೆಗೆದುಹಾಕಿ."),
    "prices_changed": ("Menu prices changed. I’ve updated your cart. Please review and confirm again.", "मेन्यू के दाम बदले हैं। ऑर्डर अपडेट हुआ है। देखकर फिर पुष्टि करें।", "ಮೆನು ಬೆಲೆಗಳು ಬದಲಾಗಿವೆ. ಆರ್ಡರ್ ನವೀಕರಿಸಲಾಗಿದೆ. ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ದೃಢೀಕರಿಸಿ."),
    "unsupported_instruction": ("That change isn’t supported for this dish.", "इस व्यंजन में यह बदलाव उपलब्ध नहीं है।", "ಈ ತಿನಿಸಿಗೆ ಆ ಬದಲಾವಣೆ ಲಭ್ಯವಿಲ್ಲ."),
    "missing_line": ("That dish isn’t in your current order.", "यह व्यंजन आपके मौजूदा ऑर्डर में नहीं है।", "ಆ ತಿನಿಸು ನಿಮ್ಮ ಈಗಿನ ಆರ್ಡರ್‌ನಲ್ಲಿಲ್ಲ."),
    "ambiguous_line": ("That dish has different preparations. Use the cart controls to choose the exact line.", "इस व्यंजन की तैयारी अलग-अलग है। ऑर्डर में सही पंक्ति चुनें।", "ತಿನಿಸಿನ ತಯಾರಿ ಬೇರೆಬೇರೆಯಾಗಿದೆ. ಆರ್ಡರ್‌ನಲ್ಲಿ ಸರಿಯಾದ ಸಾಲನ್ನು ಆಯ್ಕೆಮಾಡಿ."),
    "empty": ("Your order is empty. What would you like to add?", "आपका ऑर्डर खाली है। क्या जोड़ना चाहेंगे?", "ನಿಮ್ಮ ಆರ್ಡರ್ ಖಾಲಿಯಾಗಿದೆ. ಏನು ಸೇರಿಸಲಿ?"),
    "cart": ("Your order: {items}. Total {total}.", "आपका ऑर्डर: {items}। कुल {total}।", "ನಿಮ್ಮ ಆರ್ಡರ್: {items}. ಒಟ್ಟು {total}."),
    "total": ("Your total is {total}.", "कुल {total} है।", "ಒಟ್ಟು {total}."),
    "cleared": ("I cleared your order.", "ऑर्डर खाली कर दिया।", "ಆರ್ಡರ್ ಖಾಲಿ ಮಾಡಲಾಗಿದೆ."),
    "review": ("Your order: {items}. Total {total}. To place it, say “Yes, confirm”.", "आपका ऑर्डर: {items}। कुल {total}। भेजने के लिए कहें “हाँ, कन्फर्म”।", "ನಿಮ್ಮ ಆರ್ಡರ್: {items}. ಒಟ್ಟು {total}. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "review_first": ("Say “confirm my order” to review the current cart first.", "पहले ऑर्डर देखने के लिए “ऑर्डर कन्फर्म करो” कहें।", "ಮೊದಲು ಆರ್ಡರ್ ನೋಡಲು “ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ."),
    "cancelled": ("Confirmation cancelled. Your order is still in the cart.", "पुष्टि रद्द हुई। ऑर्डर कार्ट में है।", "ದೃಢೀಕರಣ ರದ್ದಾಗಿದೆ. ಆರ್ಡರ್ ಕಾರ್ಟ್‌ನಲ್ಲಿದೆ."),
    "already": ("Order {number} was already placed. Status: {status}.", "ऑर्डर {number} पहले ही भेजा गया। स्थिति: {status}।", "ಆರ್ಡರ್ {number} ಈಗಾಗಲೇ ಕಳುಹಿಸಲಾಗಿದೆ. ಸ್ಥಿತಿ: {status}."),
    "placed": ("Order {number} was sent to the kitchen. Thank you!", "ऑर्डर {number} रसोई को भेज दिया गया। धन्यवाद!", "ಆರ್ಡರ್ {number} ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸಲಾಗಿದೆ. ಧನ್ಯವಾದ!"),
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
}

WORDS = {
    "confirm": "yes confirm|yes confirm my order|yes place it|yes place my order|हाँ कन्फर्म|हां कंफर्म|हाँ पुष्टि करें|हाँ ऑर्डर कन्फर्म करो|haan confirm|han confirm|ಹೌದು ದೃಢೀಕರಿಸಿ|ಹೌದು ಕನ್ಫರ್ಮ್|haudu confirm|हाँ ऑर्डर की पुष्टि करें|हाँ मेरा ऑर्डर कन्फर्म करें|हां ऑर्डर कन्फर्म|haan order confirm karo|haan order confirm kijiye|ಹೌದು ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ|ಹೌದು ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡಿ|haudu order confirm maadi|haudu drudhikarisi",
    "cancel": "no|no cancel|cancel confirmation|do not confirm|don t confirm|don't confirm|नहीं|कन्फर्म मत करो|पुष्टि रद्द|रद्द करो|ಇಲ್ಲ|ದೃಢೀಕರಣ ರದ್ದು|confirm mat karo",
    "clear": "clear cart|clear my cart|remove everything|empty cart|remove all items|कार्ट खाली करो|सब हटाओ|ಕಾರ್ಟ್ ಖಾಲಿ ಮಾಡಿ|ಎಲ್ಲಾ ತೆಗೆದುಹಾಕಿ",
    "status": "order status|is my order ready|order ready|where is my order|ऑर्डर तैयार|ऑर्डर की स्थिति|ಆರ್ಡರ್ ಸಿದ್ಧ|ಆರ್ಡರ್ ಸ್ಥಿತಿ|order taiyar|ऑर्डर रेडी है|order ready hai|ಆರ್ಡರ್ ಸಿದ್ಧವಾಗಿದೆಯಾ|ಆರ್ಡರ್ ರೆಡಿಯಾಗಿದೆಯಾ|order ready aayta|order siddhava",
    "review": "confirm my order|confirm order|place my order|place order|checkout|ऑर्डर कन्फर्म|ऑर्डर कंफर्म|ऑर्डर की पुष्टि|order confirm karo|order pakka karo|ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ|ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್|order confirm maadi|ऑर्डर कनफर्म|ऑर्डर पुष्टि|ऑर्डर कन्फर्म करें|order confirm karu|order confirm kijiye|ಆರ್ಡರನ್ನು ದೃಢೀಕರಿಸಿ|ಆರ್ಡರ್ ಖಚಿತಪಡಿಸಿ|order drudhikarisi",
    "total": "total|how much is my order|कुल|टोटल|कितने का हुआ|kitna hua|ಒಟ್ಟು|ಟೋಟಲ್|ottu|कितना हुआ|kitna hua|total kitna|otta eshtu|ottu eshtu",
    "cart": "cart|view order|show my order|मेरा ऑर्डर|कार्ट|ನನ್ನ ಆರ್ಡರ್|ಕಾರ್ಟ್",
    "remove": "remove|delete|take off|हटाओ|हटा दो|nikalo|hatao|ತೆಗೆದುಹಾಕಿ|ತೆಗೆದು ಹಾಕಿ|tegeduhaki|हटा दीजिए|हटा दें|हटाइए|हटाना|hata dijiye|hata do|ತೆಗೆದುಹಾಕು|ತೆಗೆದು ಹಾಕು|ತೆಗೆಯಿರಿ|tegedu haaki|tegedu haki",
    "quantity": "change quantity|set quantity|change to|increase to|decrease to|make it|कर दो|मात्रा|ಪ್ರಮಾಣ|quantity|मात्रा बदलो|quantity karo|sankhya|ಪ್ರಮಾಣವನ್ನು|ಸಂಖ್ಯೆ|quantity maadi|pramana",
    "add": "add|give|want|order|get me|i ll have|i will have|i d like|चाहिए|चाहता|दे दो|दोनों दो|दीजिए|देना|जोड़ो|chahiye|de do|dijiye|ಕೊಡಿ|ಬೇಕು|ಸೇರಿಸಿ|kodi|beku|hakki|दीजिये|दें|दे दें|देना|jodo|chahie|kodu|serisi",
    "allergy": "allergy|allergic|allergen|allergens|cross contamination|एलर्जी|ಅಲರ್ಜಿ",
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
    "beverages": "beverage|beverages|drinks|पेय|ಪಾನೀಯ|ಪಾನೀಯಗಳು",
    "desserts": "dessert|desserts|sweet dishes|मिठाई|ಸಿಹಿ ತಿಂಡಿ",
    "mild": "less spicy|mild|less spice|not spicy|कम तीखा|कम मसाला|कम तीखी|kam teekha|kam tikha|ಕಡಿಮೆ ಖಾರ|ಖಾರ ಕಡಿಮೆ|kadime khara|khara kadime|मिर्च कम|कम मिर्च|kam mirch|mirch kam|ಖಾರ ಕಮ್ಮಿ|ಕಮ್ಮಿ ಖಾರ|kara kadime|kadime kara",
    "extra_spicy": "extra spicy|more spicy|ज़्यादा तीखा|ज्यादा तीखा|ಹೆಚ್ಚು ಖಾರ|hecchu khara",
    "no_onion": "no onion|without onion|बिना प्याज|बिना प्याज़|ಈರುಳ್ಳಿ ಬೇಡ",
    "no_sugar": "no sugar|without sugar|बिना चीनी|सಕ್ಕರೆ ಬೇಡ",
    "negated_add": "do not add|don t add|do not want|don t want|do not order|don t order|no order|मत देना|मत दीजिए|नहीं चाहिए|nahi chahiye|mat dijiye|ಕೊಡಬೇಡಿ|ಸೇರಿಸಬೇಡಿ|beda|ಬೇಡ|not ordering|didn t order|no need to add",
    "reference": "it|them|that one|same|इसे|उसको|वही|isko|adannu|ಅದನ್ನು|ಅದೇ",
    "first": "first|पहला|पहली|pehla|ಮೊದಲ|ಮೊದಲನೆಯದು|modala",
    "second": "second|दूसरा|दूसरी|doosra|ಎರಡನೆಯದು|eradane",
    "third": "third|तीसरा|तीसरी|teesra|ಮೂರನೆಯದು|moorane",
    "generic_dosa": "dosa|dosas|dose|डोसा|दोसा|दोस|ಡೋಸೆ|ದೋಸೆ|ದೋಸಾ|डोसे|दोसे|ದೋಸೆಯಲ್ಲಿ|ದೋಸೆಗೆ|ದೋಸೆಯ|ದೋಸೆಯನ್ನು",
    "generic_biryani": "biryani|biriyani|बिरयानी|बिरियानी|ಬಿರಿಯಾನಿ",
    "generic_paneer": "paneer|panir|पनीर|ಪನೀರ್",
    "generic_chicken": "chicken|चिकन|ಚಿಕನ್",
    "generic_tikka": "tikka|टिक्का|ಟಿಕ್ಕಾ",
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
           "ನೂರೈವತ್ತು": 150, "ನೂರ ಐವತ್ತು": 150, "nooraivattu": 150, "dedh sau": 150}


def message(language, key, **values):
    return MESSAGES[key][LANGS.index(language)].format(**values)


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
})
WORDS["reference"] += "|mine|that|one more|another|उसे|उसकी जगह|ಇನ್ನೊಂದು|ಅದಕ್ಕೆ|ಅದರ ಬದಲು"
WORDS["quantity"] += "|make that|बदलकर|बदलें|ಬದಲಿಗೆ"
WORDS["desserts"] += "|मीठे में|ಸಿಹಿ ತಿಂಡಿಗಳಲ್ಲಿ|ಸಿಹಿತಿಂಡಿಗಳು"
WORDS["add"] += "|bring out|take one|रख देना|डाल दो|तಂದುಕೊಡಿ|ಇರಲಿ|ಹಾಕಿ"
WORDS["remove"] += "|forget the|forget about|drop|निकाल दीजिए|निकाल दो"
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
    "uncertain_confirmation": ("Please repeat or type your confirmation.", "कृपया फिर से बोलें या अपनी पुष्टि लिखें।", "ದಯವಿಟ್ಟು ಮತ್ತೆ ಹೇಳಿ ಅಥವಾ ದೃಢೀಕರಣವನ್ನು ಟೈಪ್ ಮಾಡಿ."),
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
    regional = DESCRIPTIONS.get(item_id, ("विवरण उपलब्ध नहीं है", "ವಿವರಣೆ ಲಭ್ಯವಿಲ್ಲ"))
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
    }

    def amount(match):
        whole, part = match.groups()
        whole = int(whole.replace(",", ""))
        single, plural, paise = units[language]
        return f"{whole} {single if whole == 1 else plural}" + (f" {int(part)} {paise}" if part else "")

    return re.sub(r"₹([0-9](?:[0-9,]*[0-9])?)(?:\.([0-9]{2}))?", amount, text)


WORDS["add"] += "|on the order|ऐड करो|एड करो|जोड़ दो|जोड दो|add karo|add maadi|ಆಡ್ ಮಾಡಿ|ले आओ"
WORDS["confirm"] += "|yes go ahead|yes confirm it|हाँ पक्का कर दो|हाँ ऑर्डर कर दो|ಹೌದು ಆರ್ಡರ್ ಮಾಡಿ"
WORDS["review"] += "|review my order|ऑर्डर कर दो"
WORDS["correction"] = "actually|so actually|no sorry|sorry|wait|i mean|on second thought|नहीं|अच्छा|बल्कि|उसकी जगह|ನಿಜವಾಗಿ|ಬದಲಿಗೆ|ಇಲ್ಲ"
MESSAGES.update({
    "language_switched": ("Of course. What would you like?", "ज़रूर। आप क्या लेना चाहेंगे?", "ಖಂಡಿತ. ನಿಮಗೆ ಏನು ಬೇಕು?"),
    "uncertain_language": ("Please try a longer request in English, Hindi or Kannada.", "कृपया हिंदी, अंग्रेज़ी या कन्नड़ में थोड़ा विस्तार से बोलें।", "ದಯವಿಟ್ಟು ಕನ್ನಡ, ಹಿಂದಿ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಸ್ವಲ್ಪ ವಿವರವಾಗಿ ಹೇಳಿ."),
    "staged": ("I have {items} ready to add. {question}", "{items} जोड़ने के लिए तैयार हैं। {question}", "{items} ಸೇರಿಸಲು ಸಿದ್ಧವಾಗಿವೆ. {question}"),
    "items_added": ("Added {items}. Your total is {total}.", "{items} जोड़ दिए। कुल {total} है।", "{items} ಸೇರಿಸಿದೆ. ಒಟ್ಟು {total}."),
    "no_sales": ("I don’t have enough order history to name a bestseller. Try these house specialties. {items}.", "सबसे ज़्यादा बिकने वाला व्यंजन बताने के लिए पर्याप्त ऑर्डर नहीं हैं। आप {items} आज़मा सकते हैं।", "ಹೆಚ್ಚು ಮಾರಾಟವಾದ ತಿನಿಸನ್ನು ಹೇಳಲು ಸಾಕಷ್ಟು ಆರ್ಡರ್‌ಗಳಿಲ್ಲ. {items} ಪ್ರಯತ್ನಿಸಿ."),
})

WORDS["hold_confirmation"] = "wait|not yet|don t confirm|do not confirm|अभी नहीं|रुको|मत करो|ಇನ್ನೂ ಬೇಡ|ಸ್ವಲ್ಪ ತಾಳಿ"

WORDS["total"] += "|what s the damage|what is the damage|ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು|ಒಟ್ಟು ಎಷ್ಟಾಯಿತು|ಎಷ್ಟು ಆಯಿತು|ಎಷ್ಟಾಯಿತು"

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
