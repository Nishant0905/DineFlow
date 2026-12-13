import type { Capability, Lang, SupportStatus } from './data'

export const languages: Record<Lang, string> = {
  'en-IN': 'English', 'hi-IN': 'हिन्दी', 'kn-IN': 'ಕನ್ನಡ', 'ml-IN': 'മലയാളം', 'ta-IN': 'தமிழ்', 'te-IN': 'తెలుగు',
  'gu-IN': 'ગુજરાતી', 'mr-IN': 'मराठी', 'bn-IN': 'বাংলা', 'pa-IN': 'ਪੰਜਾਬੀ', 'od-IN': 'ଓଡ଼ିଆ',
}
// UI text exists for these; other languages show English UI text (their replies are localized by the server).
// This is about interface copy only. Which languages a customer can choose comes from the server (/capabilities):
// see offeredLanguages below. Before the server answers, the offline trio is the only honest assumption.
export const nativeLanguages: Lang[] = ['en-IN', 'hi-IN', 'kn-IN']
export const isLang = (code: unknown): code is Lang => typeof code === 'string' && Object.hasOwn(languages, code)

/** Languages a customer can use in this deployment, in registry order, each with its honest status. */
export type Offered = { code: Lang; status: SupportStatus; label: string }
export function offeredLanguages(cap: Capability | null): Offered[] | null {
  if (!cap) return null
  if (cap.language_details?.length)
    return cap.language_details
      .filter((row) => row.active && isLang(row.code))
      .map((row) => ({ code: row.code as Lang, status: row.status, label: row.native || languages[row.code as Lang] }))
  // An older server without per-language rows: its active list, English validated and the rest experimental.
  return (cap.languages ?? []).filter(isLang).map((code) => ({ code, status: code === 'en-IN' ? 'validated' : 'experimental', label: languages[code] }))
}

/** A language's status in this deployment; unknown until the server answers. */
export const languageStatus = (cap: Capability | null, code: Lang): SupportStatus | null =>
  offeredLanguages(cap)?.find((row) => row.code === code)?.status ?? null
const copy = {
  nav: ['Demo views', 'डेमो के पन्ने', 'ಡೆಮೊ ಪುಟಗಳು'],
  menuDescriptionUnavailable: ['Description unavailable.', 'विवरण उपलब्ध नहीं है।', 'ವಿವರಣೆ ಲಭ್ಯವಿಲ್ಲ.'],
  pageNotFound: ['Page not found', 'पन्ना नहीं मिला', 'ಪುಟ ಸಿಗಲಿಲ್ಲ'],
  orderPrivate: [
    'This order can only be tracked from the table session that placed it. Please ask a staff member.',
    'यह ऑर्डर सिर्फ़ उसी टेबल सत्र से देखा जा सकता है जिससे भेजा गया था। कृपया स्टाफ से पूछें।',
    'ಈ ಆರ್ಡರ್ ಅನ್ನು ಕಳುಹಿಸಿದ ಟೇಬಲ್ ಸೆಷನ್‌ನಿಂದ ಮಾತ್ರ ನೋಡಬಹುದು. ದಯವಿಟ್ಟು ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ.',
  ],
  // {language} is the language's own name (languages below), so the note is right for every experimental language.
  experimentalLanguage: [
    '{language} voice support is experimental. Check the transcript or type your order.',
    '{language} आवाज़ सहायता प्रायोगिक है। लिखे शब्द जाँचें या ऑर्डर टाइप करें।',
    '{language} ಧ್ವನಿ ಬೆಂಬಲ ಪ್ರಾಯೋಗಿಕವಾಗಿದೆ. ಲಿಪ್ಯಂತರ ಪರಿಶೀಲಿಸಿ ಅಥವಾ ಆರ್ಡರ್ ಟೈಪ್ ಮಾಡಿ.',
  ],
  automaticDetection: ['Automatic language detection', 'भाषा अपने आप पहचानी जाती है', 'ಭಾಷೆಯನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಗುರುತಿಸಲಾಗುತ್ತದೆ'],
  validatedLanguages: ['Validated', 'परखी हुई', 'ಪರಿಶೀಲಿತ'],
  experimentalLanguages: ['Experimental', 'प्रायोगिक', 'ಪ್ರಾಯೋಗಿಕ'],
  localProcessingHint: [
    'Your audio is being transcribed.',
    'आपकी आवाज़ लिखी जा रही है।',
    'ನಿಮ್ಮ ಮಾತನ್ನು ಬರಹಕ್ಕೆ ಪರಿವರ್ತಿಸಲಾಗುತ್ತಿದೆ.',
  ],
  // The deployment default (button): a spoken "yes" never places the order on its own.
  confirmationHint: [
    'Check the order above, then tap “Yes, confirm” to send it to the kitchen.',
    'ऊपर ऑर्डर जाँचें, फिर किचन भेजने के लिए “हाँ, कन्फर्म” दबाएँ।',
    'ಮೇಲಿನ ಆರ್ಡರ್ ಪರಿಶೀಲಿಸಿ, ನಂತರ ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ.',
  ],
  // SPOKEN_CONFIRMATION=spoken (controlled demonstrations only).
  confirmationHintSpoken: [
    'Say “Yes, confirm” to place it, or tap below. You can stop it during the short countdown.',
    'भेजने के लिए “हाँ, कन्फर्म” कहें या नीचे दबाएँ। छोटी उलटी गिनती के दौरान आप इसे रोक सकते हैं।',
    'ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ ಅಥವಾ ಕೆಳಗೆ ಒತ್ತಿ. ಸಣ್ಣ ಎಣಿಕೆಯ ಸಮಯದಲ್ಲಿ ನಿಲ್ಲಿಸಬಹುದು.',
  ],
  spokenConfirmationDemo: [
    'Voice confirmation: demonstration mode',
    'आवाज़ से पुष्टि: डेमो मोड',
    'ಧ್ವನಿ ದೃಢೀಕರಣ: ಪ್ರದರ್ಶನ ಮೋಡ್',
  ],
  handsFreeHint: [
    'Speak one request and pause to send it.',
    'एक अनुरोध बोलें और भेजने के लिए रुकें।',
    'ಒಂದು ವಿನಂತಿ ಹೇಳಿ, ಕಳುಹಿಸಲು ಸ್ವಲ್ಪ ವಿರಾಮ ನೀಡಿ.',
  ],
  endConversation: ['End conversation', 'बातचीत समाप्त करें', 'ಸಂಭಾಷಣೆ ಮುಗಿಸಿ'],

  tagline: ['Speak. Order. Enjoy.', 'बोलें। ऑर्डर करें। आनंद लें।', 'ಮಾತನಾಡಿ. ಆರ್ಡರ್ ಮಾಡಿ. ಆನಂದಿಸಿ.'],
  welcome: ['Welcome to', 'आपका स्वागत है', 'ನಿಮಗೆ ಸ್ವಾಗತ'],
  restaurant: ['The Bengaluru Kitchen', 'द बेंगलुरु किचन', 'ದಿ ಬೆಂಗಳೂರು ಕಿಚನ್'],
  demo: ['Fictional demo restaurant', 'काल्पनिक डेमो रेस्तराँ', 'ಕಾಲ್ಪನಿಕ ಡೆಮೊ ರೆಸ್ಟೋರೆಂಟ್'],
  table: ['Table', 'टेबल', 'ಟೇಬಲ್'],
  order: ['Order', 'ऑर्डर', 'ಆರ್ಡರ್'],
  kitchen: ['Kitchen', 'रसोई', 'ಅಡುಗೆಮನೆ'],
  manage: ['Manage', 'प्रबंधन', 'ನಿರ್ವಹಣೆ'],
  about: ['About', 'परिचय', 'ಪರಿಚಯ'],
  language: ['Language', 'भाषा', 'ಭಾಷೆ'],
  automatic: ['Automatic', 'अपने आप', 'ಸ್ವಯಂಚಾಲಿತ'],
  automaticVoiceHint: [
    'Speak naturally in your language. Tap the mic again to send.',
    'अपनी भाषा में सहजता से बोलें। भेजने के लिए माइक फिर दबाएँ।',
    'ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ಸಹಜವಾಗಿ ಮಾತನಾಡಿ. ಕಳುಹಿಸಲು ಮೈಕ್ ಮತ್ತೆ ಒತ್ತಿ.',
  ],
  uncertain_language: [
    'I couldn’t tell which language that was. Try a slightly longer request.',
    'भाषा पहचान नहीं पाई। थोड़ा विस्तार से बोलें।',
    'ಭಾಷೆ ಗುರುತಿಸಲಾಗಲಿಲ್ಲ. ಸ್ವಲ್ಪ ವಿವರವಾಗಿ ಹೇಳಿ.',
  ],
  assistant: ['Voice assistant', 'वॉइस असिस्टेंट', 'ಧ್ವನಿ ಸಹಾಯಕ'],
  assistantIntro: [
    'Ask about the menu, customise a dish, or place your order in your language.',
    'मेन्यू के बारे में पूछें, व्यंजन बदलें या अपनी भाषा में ऑर्डर दें।',
    'ಮೆನು ಬಗ್ಗೆ ಕೇಳಿ, ತಿನಿಸನ್ನು ಬದಲಾಯಿಸಿ ಅಥವಾ ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ಆರ್ಡರ್ ಮಾಡಿ.',
  ],
  local: ['Local speech', 'स्थानीय वाणी', 'ಸ್ಥಳೀಯ ಧ್ವನಿ'],
  browser: ['Browser speech', 'ब्राउज़र वाणी', 'ಬ್ರೌಸರ್ ಧ್ವನಿ'],
  mic: ['Start speaking', 'बोलना शुरू करें', 'ಮಾತನಾಡಲು ಪ್ರಾರಂಭಿಸಿ'],
  tap: [
    'Tap the mic to start, tap again to send.',
    'शुरू करने के लिए माइक दबाएँ, भेजने के लिए फिर दबाएँ।',
    'ಪ್ರಾರಂಭಿಸಲು ಮೈಕ್ ಒತ್ತಿ, ಕಳುಹಿಸಲು ಮತ್ತೆ ಒತ್ತಿ.',
  ],
  requesting: [
    'Waiting for microphone permission',
    'माइक की अनुमति का इंतज़ार',
    'ಮೈಕ್ ಅನುಮತಿಗಾಗಿ ಕಾಯುತ್ತಿದೆ',
  ],
  listening: ['Listening…', 'सुन रहे हैं…', 'ಆಲಿಸುತ್ತಿದೆ…'],
  processing: ['Transcribing…', 'लिख रहे हैं…', 'ಲಿಪ್ಯಂತರ ಮಾಡುತ್ತಿದೆ…'],
  uploading: ['Uploading audio', 'ऑडियो अपलोड हो रहा है', 'ಆಡಿಯೊ ಅಪ್‌ಲೋಡ್ ಆಗುತ್ತಿದೆ'],
  responding: ['Responding…', 'जवाब दे रहे हैं…', 'ಉತ್ತರಿಸುತ್ತಿದೆ…'],
  retry: ['Try again', 'फिर कोशिश करें', 'ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ'],
  cancel: ['Cancel', 'रद्द करें', 'ರದ್ದುಪಡಿಸಿ'],
  submitAudio: ['Stop recording and send', 'रिकॉर्डिंग रोकें और भेजें', 'ರೆಕಾರ್ಡಿಂಗ್ ನಿಲ್ಲಿಸಿ ಮತ್ತು ಕಳುಹಿಸಿ'],
  stop: ['Stop playback', 'आवाज़ रोकें', 'ಧ್ವನಿ ನಿಲ್ಲಿಸಿ'],
  mute: ['Mute voice', 'आवाज़ बंद करें', 'ಧ್ವನಿ ಮೌನಗೊಳಿಸಿ'],
  unmute: ['Unmute voice', 'आवाज़ चालू करें', 'ಧ್ವನಿ ಸಕ್ರಿಯಗೊಳಿಸಿ'],
  replay: ['Read aloud again', 'फिर सुनें', 'ಮತ್ತೆ ಓದಿ'],
  noVoice: [
    'No matching voice is available right now. You can read the response on screen.',
    'इस भाषा में आवाज़ अभी उपलब्ध नहीं है। जवाब स्क्रीन पर पढ़ें।',
    'ಈ ಭಾಷೆಯ ಧ್ವನಿ ಈಗ ಲಭ್ಯವಿಲ್ಲ. ಉತ್ತರವನ್ನು ಪರದೆಯ ಮೇಲೆ ಓದಿ.',
  ],
  prompts: ['Try saying', 'ऐसा कहें', 'ಹೀಗೆ ಹೇಳಿ'],
  vegetarianPrompt: ['Vegetarian under ₹200', '₹200 से कम शाकाहारी', '₹200 ಕ್ಕಿಂತ ಕಡಿಮೆ ಸಸ್ಯಾಹಾರಿ'],
  dosaPrompt: ['Two masala dosas', 'दो मसाला डोसा', 'ಎರಡು ಮಸಾಲೆ ದೋಸೆ'],
  totalPrompt: ['What’s my total?', 'कुल कितना है?', 'ಒಟ್ಟು ಎಷ್ಟು?'],
  type: ['Type instead', 'टाइप करें', 'ಟೈಪ್ ಮಾಡಿ'],
  typeHint: ['Type what you’d say…', 'अपना अनुरोध लिखें…', 'ನಿಮ್ಮ ಕೋರಿಕೆ ಬರೆಯಿರಿ…'],
  send: ['Send message', 'संदेश भेजें', 'ಸಂದೇಶ ಕಳುಹಿಸಿ'],
  transcript: ['You said', 'आपने कहा', 'ನೀವು ಹೇಳಿದ್ದು'],
  reviewTranscript: [
    'Check the transcript and send it when it’s right.',
    'लिखे हुए शब्द देखें और सही हों तो भेजें।',
    'ಲಿಪ್ಯಂತರವನ್ನು ಪರಿಶೀಲಿಸಿ, ಸರಿಯಾಗಿದ್ದರೆ ಕಳುಹಿಸಿ.',
  ],
  typeCorrection: ['Type a correction', 'सुधार लिखें', 'ತಿದ್ದುಪಡಿ ಬರೆಯಿರಿ'],
  conversation: ['Conversation', 'बातचीत', 'ಸಂಭಾಷಣೆ'],
  recommendations: ['Recommended for you', 'आपके लिए सुझाव', 'ನಿಮಗಾಗಿ ಸಲಹೆಗಳು'],
  browse: ['Explore the menu', 'मेन्यू देखें', 'ಮೆನು ನೋಡಿ'],
  menuIntro: [
    'Find a favourite or add something new to your order.',
    'पसंदीदा व्यंजन चुनें या कुछ नया जोड़ें।',
    'ಮೆಚ್ಚಿನ ತಿನಿಸು ಆಯ್ಕೆ ಮಾಡಿ ಅಥವಾ ಹೊಸದನ್ನು ಸೇರಿಸಿ.',
  ],
  all: ['All dishes', 'सभी व्यंजन', 'ಎಲ್ಲ ತಿನಿಸುಗಳು'],
  veg: ['Vegetarian', 'शाकाहारी', 'ಸಸ್ಯಾಹಾರಿ'],
  nonveg: ['Non-vegetarian', 'मांसाहारी', 'ಮಾಂಸಾಹಾರಿ'],
  unavailable: ['Unavailable', 'उपलब्ध नहीं', 'ಲಭ್ಯವಿಲ್ಲ'],
  add: ['Add', 'जोड़ें', 'ಸೇರಿಸಿ'],
  more: ['Increase quantity', 'मात्रा बढ़ाएँ', 'ಪ್ರಮಾಣ ಹೆಚ್ಚಿಸಿ'],
  less: ['Decrease quantity', 'मात्रा घटाएँ', 'ಪ್ರಮಾಣ ಕಡಿಮೆ ಮಾಡಿ'],
  remove: ['Remove', 'हटाएँ', 'ತೆಗೆದುಹಾಕಿ'],
  cart: ['Your order', 'आपका ऑर्डर', 'ನಿಮ್ಮ ಆರ್ಡರ್'],
  empty: ['Your order is empty', 'आपका ऑर्डर खाली है', 'ನಿಮ್ಮ ಆರ್ಡರ್ ಖಾಲಿಯಾಗಿದೆ'],
  emptyHint: [
    'Tell the assistant what you’d like, or add a dish from the menu.',
    'असिस्टेंट को बताएँ या मेन्यू से व्यंजन जोड़ें।',
    'ಸಹಾಯಕನಿಗೆ ಹೇಳಿ ಅಥವಾ ಮೆನುವಿನಿಂದ ತಿನಿಸು ಸೇರಿಸಿ.',
  ],
  subtotal: ['Subtotal', 'उप-योग', 'ಉಪಮೊತ್ತ'],
  total: ['Total', 'कुल', 'ಒಟ್ಟು'],
  inclusive: ['Menu prices include tax', 'मेन्यू की कीमतों में कर शामिल है', 'ಮೆನು ಬೆಲೆಗಳಲ್ಲಿ ತೆರಿಗೆ ಸೇರಿದೆ'],
  review: ['Review order', 'ऑर्डर देखें', 'ಆರ್ಡರ್ ಪರಿಶೀಲಿಸಿ'],
  pending: ['Waiting for final confirmation', 'अंतिम पुष्टि की प्रतीक्षा', 'ಅಂತಿಮ ದೃಢೀಕರಣಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದೆ'],
  confirm: ['Yes, confirm', 'हाँ, कन्फर्म', 'ಹೌದು, ದೃಢೀಕರಿಸಿ'],
  reviewCommand: ['Confirm my order', 'ऑर्डर कन्फर्म करो', 'ಆರ್ಡರ್ ದೃಢೀಕರಿಸಿ'],
  cancelCommand: ['Cancel confirmation', 'रद्द करो', 'ದೃಢೀಕರಣ ರದ್ದು'],
  placed: ['Order placed', 'ऑर्डर भेजा गया', 'ಆರ್ಡರ್ ಕಳುಹಿಸಲಾಗಿದೆ'],
  track: ['Track order', 'ऑर्डर ट्रैक करें', 'ಆರ್ಡರ್ ಸ್ಥಿತಿ ನೋಡಿ'],
  privacy: [
    'Audio is processed locally and deleted after transcription.',
    'ऑडियो स्थानीय रूप से संसाधित होता है और लिप्यंतरण के बाद मिटता है।',
    'ಆಡಿಯೊ ಸ್ಥಳೀಯವಾಗಿ ಸಂಸ್ಕರಿಸಿ ಲಿಪ್ಯಂತರದ ನಂತರ ಅಳಿಸಲಾಗುತ್ತದೆ.',
  ],
  // Balanced and enhanced profiles: speech may be transcribed by the hosted service, so "locally" would be untrue.
  privacyCloud: [
    'Audio may be transcribed by our speech service, Sarvam AI. DineFlow deletes it after transcription.',
    'आपकी आवाज़ हमारी वाणी सेवा Sarvam AI लिख सकती है। लिखने के बाद DineFlow उसे मिटा देता है।',
    'ನಿಮ್ಮ ಧ್ವನಿಯನ್ನು ನಮ್ಮ ಧ್ವನಿ ಸೇವೆ Sarvam AI ಬರಹಕ್ಕೆ ಪರಿವರ್ತಿಸಬಹುದು. ನಂತರ DineFlow ಅದನ್ನು ಅಳಿಸುತ್ತದೆ.',
  ],
  external: [
    'Use optional browser speech',
    'वैकल्पिक ब्राउज़र वाणी का उपयोग करें',
    'ಐಚ್ಛಿಕ ಬ್ರೌಸರ್ ಧ್ವನಿ ಬಳಸಿ',
  ],
  consent: [
    'Browser speech may send your audio to an external service and need internet. Enable only if you agree.',
    'ब्राउज़र वाणी आपका ऑडियो बाहरी सेवा को भेज सकती है और इंटरनेट की ज़रूरत पड़ सकती है। सहमत हों तभी चुनें।',
    'ಬ್ರೌಸರ್ ಧ್ವನಿ ನಿಮ್ಮ ಆಡಿಯೊವನ್ನು ಹೊರಗಿನ ಸೇವೆಗೆ ಕಳುಹಿಸಬಹುದು ಮತ್ತು ಇಂಟರ್ನೆಟ್ ಬೇಕಾಗಬಹುದು. ಒಪ್ಪಿದರೆ ಮಾತ್ರ ಸಕ್ರಿಯಗೊಳಿಸಿ.',
  ],
  loading: ['Loading…', 'लोड हो रहा है…', 'ಲೋಡ್ ಆಗುತ್ತಿದೆ…'],
  invalidTable: [
    'Choose a demo table from 1 to 12.',
    '1 से 12 तक कोई डेमो टेबल चुनें।',
    '1 ರಿಂದ 12 ರವರೆಗಿನ ಡೆಮೊ ಟೇಬಲ್ ಆಯ್ಕೆಮಾಡಿ.',
  ],
  defaultTable: ['Open table 4', 'टेबल 4 खोलें', 'ಟೇಬಲ್ 4 ತೆರೆಯಿರಿ'],
  network: [
    'Could not reach DineFlow. Check the connection and try again.',
    'DineFlow से संपर्क नहीं हुआ। कनेक्शन देखकर फिर कोशिश करें।',
    'DineFlow ಸಂಪರ್ಕ ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  generic: [
    'Something went wrong. Please try again.',
    'कुछ गड़बड़ हुई। फिर कोशिश करें।',
    'ಏನೋ ತಪ್ಪಾಯಿತು. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  micUnsupported: [
    'This browser cannot record here. Use a recent browser on localhost or HTTPS, or type instead.',
    'इस ब्राउज़र में यहाँ रिकॉर्ड नहीं हो सकता। localhost या HTTPS पर नया ब्राउज़र इस्तेमाल करें या टाइप करें।',
    'ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ರೆಕಾರ್ಡ್ ಮಾಡಲು ಸಾಧ್ಯವಿಲ್ಲ. localhost ಅಥವಾ HTTPS ನಲ್ಲಿ ಹೊಸ ಬ್ರೌಸರ್ ಬಳಸಿ ಅಥವಾ ಟೈಪ್ ಮಾಡಿ.',
  ],
  micPermission: [
    'Microphone access failed. Check your permission and microphone, then try again.',
    'माइक नहीं मिला। अनुमति और माइक देखकर फिर कोशिश करें।',
    'ಮೈಕ್ ಪ್ರವೇಶ ವಿಫಲ. ಅನುಮತಿ ಮತ್ತು ಮೈಕ್ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  too_large: [
    'Recording is too large. Try a shorter request.',
    'रिकॉर्डिंग बहुत बड़ी है। छोटा अनुरोध बोलें।',
    'ರೆಕಾರ್ಡಿಂಗ್ ದೊಡ್ಡದಾಗಿದೆ. ಚಿಕ್ಕ ಕೋರಿಕೆಯನ್ನು ಹೇಳಿ.',
  ],
  no_speech: [
    'No clear speech was detected. Please try again.',
    'साफ़ आवाज़ नहीं मिली। फिर कोशिश करें।',
    'ಸ್ಪಷ್ಟ ಧ್ವನಿ ಸಿಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  speech_busy: [
    'Speech is busy. Try again shortly.',
    'वाणी सेवा व्यस्त है। थोड़ी देर में फिर कोशिश करें।',
    'ಧ್ವನಿ ಸೇವೆ ಕಾರ್ಯನಿರತವಾಗಿದೆ. ಸ್ವಲ್ಪ ಹೊತ್ತಿನ ಬಳಿಕ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  speech_unavailable: [
    'Local speech is unavailable. Check service status or type your request.',
    'स्थानीय वाणी उपलब्ध नहीं है। सेवा की स्थिति देखें या टाइप करें।',
    'ಸ್ಥಳೀಯ ಧ್ವನಿ ಲಭ್ಯವಿಲ್ಲ. ಸೇವೆಯ ಸ್ಥಿತಿ ನೋಡಿ ಅಥವಾ ಟೈಪ್ ಮಾಡಿ.',
  ],
  speech_failed: [
    'Transcription failed. Please try again.',
    'लिप्यंतरण विफल हुआ। फिर कोशिश करें।',
    'ಲಿಪ್ಯಂತರ ವಿಫಲವಾಗಿದೆ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  ],
  speech_timeout: [
    'Transcription timed out. Try a shorter recording.',
    'लिप्यंतरण में समय लगा। छोटी रिकॉर्डिंग करें।',
    'ಲಿಪ್ಯಂತರಕ್ಕೆ ಹೆಚ್ಚು ಸಮಯ ಬೇಕಾಯಿತು. ಚಿಕ್ಕ ರೆಕಾರ್ಡಿಂಗ್ ಮಾಡಿ.',
  ],
  uncertain_confirmation: [
    'Your order has not been placed: I couldn\'t confirm that reliably by voice. Please tap “Yes, confirm”, or say "call staff" and someone will confirm it with you.',
    'आपका ऑर्डर अभी नहीं भेजा गया: मैं आवाज़ से इसकी पक्की पुष्टि नहीं कर पाई। कृपया “हाँ, कन्फर्म” दबाएँ, या "स्टाफ को बुलाओ" कहें, कोई आकर आपके साथ पुष्टि करेगा।',
    'ನಿಮ್ಮ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ: ಧ್ವನಿಯಿಂದ ಇದನ್ನು ಖಚಿತವಾಗಿ ದೃಢೀಕರಿಸಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ, ಅಥವಾ "ಸಿಬ್ಬಂದಿಯನ್ನು ಕರೆಯಿರಿ" ಎಂದು ಹೇಳಿ, ಯಾರಾದರೂ ಬಂದು ನಿಮ್ಮೊಂದಿಗೆ ದೃಢೀಕರಿಸುತ್ತಾರೆ.',
  ],
  consent_overlap: [
    'I couldn\'t be sure only one person was speaking, so I haven\'t placed your order. To place it, tap “Yes, confirm”.',
    'मुझे पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर नहीं भेजा। भेजने के लिए “हाँ, कन्फर्म” दबाएँ।',
    'ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ.',
  ],
  // Spoken demonstration mode only: one more fresh spoken "Yes, confirm" may place the order (server consent window).
  consent_recheck: [
    'Almost done: I couldn\'t be sure only one person was speaking, so your order has not been placed yet. Tap “Yes, confirm” to place it, or say “Yes, confirm” once more now.',
    'बस एक कदम: पक्का नहीं हुआ कि एक ही व्यक्ति बोल रहा था, इसलिए ऑर्डर अभी नहीं भेजा। भेजने के लिए “हाँ, कन्फर्म” दबाएँ, या अभी एक बार फिर “हाँ, कन्फर्म” कहें।',
    'ಇನ್ನೊಂದೇ ಹೆಜ್ಜೆ: ಒಬ್ಬರೇ ಮಾತನಾಡುತ್ತಿದ್ದರು ಎಂದು ಖಚಿತವಾಗಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಆರ್ಡರ್ ಇನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ, ಅಥವಾ ಈಗ ಇನ್ನೊಮ್ಮೆ “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಎಂದು ಹೇಳಿ.',
  ],
  consent_needs_button: [
    'I heard your yes. To place the order, tap “Yes, confirm”.',
    'आपकी हाँ सुन ली। ऑर्डर भेजने के लिए “हाँ, कन्फर्म” दबाएँ।',
    'ನಿಮ್ಮ ಹೌದು ಕೇಳಿಸಿತು. ಆರ್ಡರ್ ಕಳುಹಿಸಲು “ಹೌದು, ದೃಢೀಕರಿಸಿ” ಒತ್ತಿ.',
  ],
  sendingIn: ['Sending to the kitchen in {seconds} s', '{seconds} सेकंड में किचन को भेजा जाएगा', '{seconds} ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಅಡುಗೆಮನೆಗೆ ಕಳುಹಿಸಲಾಗುತ್ತದೆ'],
  sendingHint: [
    'Nothing has reached the kitchen yet. Tap Stop to change anything.',
    'अभी तक किचन को कुछ नहीं भेजा गया। कुछ बदलना हो तो Stop दबाएँ।',
    'ಇನ್ನೂ ಅಡುಗೆಮನೆಗೆ ಏನನ್ನೂ ಕಳುಹಿಸಿಲ್ಲ. ಏನಾದರೂ ಬದಲಾಯಿಸಬೇಕಾದರೆ Stop ಒತ್ತಿ.',
  ],
  stopSending: ['Stop', 'Stop', 'Stop'],
  interruption_unconfirmed: [
    'Could not register the recording. Check the order status.',
    'रिकॉर्डिंग दर्ज नहीं हो सकी। ऑर्डर की स्थिति देखें।',
    'ರೆಕಾರ್ಡಿಂಗ್ ನೋಂದಾಯಿಸಲಾಗಲಿಲ್ಲ. ಆರ್ಡರ್ ಸ್ಥಿತಿಯನ್ನು ನೋಡಿ.',
  ],
  interruption_review: [
    'Your order has not been sent. Review it again before confirming.',
    'आपका ऑर्डर नहीं भेजा गया है। पुष्टि करने से पहले उसे फिर देखें।',
    'ನಿಮ್ಮ ಆರ್ಡರ್ ಕಳುಹಿಸಿಲ್ಲ. ದೃಢೀಕರಿಸುವ ಮೊದಲು ಮತ್ತೊಮ್ಮೆ ಪರಿಶೀಲಿಸಿ.',
  ],
  invalid_audio: [
    'The audio could not be read. Try recording again.',
    'ऑडियो पढ़ा नहीं जा सका। फिर रिकॉर्ड करें।',
    'ಆಡಿಯೊ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ಮತ್ತೆ ರೆಕಾರ್ಡ್ ಮಾಡಿ.',
  ],
  audio_timeout: [
    'Audio conversion timed out. Try a shorter recording.',
    'ऑडियो बदलने में समय लगा। छोटी रिकॉर्डिंग करें।',
    'ಆಡಿಯೊ ಪರಿವರ್ತನೆಗೆ ಹೆಚ್ಚು ಸಮಯ ಬೇಕಾಯಿತು. ಚಿಕ್ಕ ರೆಕಾರ್ಡಿಂಗ್ ಮಾಡಿ.',
  ],
  long_transcript: ['Try a shorter request.', 'छोटा अनुरोध बोलें।', 'ಚಿಕ್ಕ ಕೋರಿಕೆಯನ್ನು ಹೇಳಿ.'],
  audio_format: [
    'This audio format is unsupported.',
    'यह ऑडियो फ़ॉर्मेट समर्थित नहीं है।',
    'ಈ ಆಡಿಯೊ ಸ್ವರೂಪಕ್ಕೆ ಬೆಂಬಲವಿಲ್ಲ.',
  ],
  audio_duration: [
    'This recording exceeded the time limit.',
    'रिकॉर्डिंग समय सीमा से अधिक हुई।',
    'ರೆಕಾರ್ಡಿಂಗ್ ಸಮಯ ಮಿತಿ ಮೀರಿದೆ.',
  ],
  mild: ['Less spicy', 'कम तीखा', 'ಕಡಿಮೆ ಖಾರ'],
  extra_spicy: ['Extra spicy', 'ज़्यादा तीखा', 'ಹೆಚ್ಚು ಖಾರ'],
  no_onion: ['No onion', 'बिना प्याज़', 'ಈರುಳ್ಳಿ ಬೇಡ'],
  no_sugar: ['No sugar', 'बिना चीनी', 'ಸಕ್ಕರೆ ಬೇಡ'],
  less_sugar: ['Less sugar', 'कम चीनी', 'ಕಡಿಮೆ ಸಕ್ಕರೆ'],
  salted: ['Salted', 'नमक वाला', 'ಉಪ್ಪು ಹಾಕಿದ'],
  sweet: ['Sweet', 'मीठा', 'ಸಿಹಿ'],
  extra_chutney: ['Extra chutney', 'ज़्यादा चटनी', 'ಹೆಚ್ಚು ಚಟ್ನಿ'],
  kitchen_to_confirm: ['kitchen to confirm', 'किचन पुष्टि करेगा', 'ಅಡುಗೆಮನೆ ಖಚಿತಪಡಿಸುತ್ತದೆ'],
  no_garlic: ['No garlic', 'बिना लहसुन', 'ಬೆಳ್ಳುಳ್ಳಿ ಬೇಡ'],
  less_oil: ['Less oil', 'कम तेल', 'ಕಡಿಮೆ ಎಣ್ಣೆ'],
  no_butter: ['No butter', 'बिना मक्खन', 'ಬೆಣ್ಣೆ ಬೇಡ'],
  no_ghee: ['No ghee', 'बिना घी', 'ತುಪ್ಪ ಬೇಡ'],
  no_yogurt: ['No yogurt', 'बिना दही', 'ಮೊಸರು ಬೇಡ'],
  no_dairy: ['No dairy', 'बिना डेयरी', 'ಹಾಲಿನ ಉತ್ಪನ್ನ ಬೇಡ'],
  no_peanuts: ['No peanuts', 'बिना मूंगफली', 'ಕಡಲೆಕಾಯಿ ಬೇಡ'],
  no_cashews: ['No cashews', 'बिना काजू', 'ಗೋಡಂಬಿ ಬೇಡ'],
  no_nuts: ['No nuts', 'बिना मेवे', 'ಬೀಜಗಳು ಬೇಡ'],
  no_egg: ['No egg', 'बिना अंडा', 'ಮೊಟ್ಟೆ ಬೇಡ'],
  no_sesame: ['No sesame', 'बिना तिल', 'ಎಳ್ಳು ಬೇಡ'],
  no_chutney: ['No chutney', 'बिना चटनी', 'ಚಟ್ನಿ ಬೇಡ'],
  extra_sugar: ['Extra sugar', 'ज़्यादा चीनी', 'ಹೆಚ್ಚು ಸಕ್ಕರೆ'],
  less_salt: ['Less salt', 'कम नमक', 'ಕಡಿಮೆ ಉಪ್ಪು'],
  flag_allergy: ['{subject} allergy', '{subject} एलर्जी', '{subject} ಅಲರ್ಜಿ'],
  flag_allergy_check: ['Allergy check: {subject}', 'एलर्जी जाँच: {subject}', 'ಅಲರ್ಜಿ ಪರಿಶೀಲನೆ: {subject}'],
  flag_intolerance: ['{subject} intolerance', '{subject} इनटॉलरेंस', '{subject} ಅಸಹಿಷ್ಣುತೆ'],
  flag_diet: ['{subject} diet', '{subject} आहार', '{subject} ಆಹಾರ'],
  subject_peanuts: ['peanut', 'मूंगफली', 'ಕಡಲೆಕಾಯಿ'],
  subject_cashews: ['cashew', 'काजू', 'ಗೋಡಂಬಿ'],
  subject_tree_nuts: ['tree nut', 'मेवा', 'ಬೀಜ'],
  subject_milk: ['milk', 'दूध', 'ಹಾಲು'],
  subject_lactose: ['lactose', 'लैक्टोज़', 'ಲ್ಯಾಕ್ಟೋಸ್'],
  subject_gluten: ['gluten', 'ग्लूटेन', 'ಗ್ಲುಟನ್'],
  subject_egg: ['egg', 'अंडा', 'ಮೊಟ್ಟೆ'],
  subject_sesame: ['sesame', 'तिल', 'ಎಳ್ಳು'],
  subject_soy: ['soy', 'सोया', 'ಸೋಯಾ'],
  subject_mustard: ['mustard', 'सरसों', 'ಸಾಸಿವೆ'],
  subject_coconut: ['coconut', 'नारियल', 'ತೆಂಗಿನಕಾಯಿ'],
  subject_jain: ['Jain', 'जैन', 'ಜೈನ'],
  subject_vegan: ['vegan', 'वीगन', 'ವೀಗನ್'],
  subject_vegetarian: ['vegetarian', 'शाकाहारी', 'ಸಸ್ಯಾಹಾರಿ'],
  NEW: ['New', 'नया', 'ಹೊಸದು'],
  ACCEPTED: ['Accepted', 'स्वीकृत', 'ಸ್ವೀಕರಿಸಲಾಗಿದೆ'],
  PREPARING: ['Preparing', 'तैयार हो रहा है', 'ತಯಾರಾಗುತ್ತಿದೆ'],
  READY: ['Ready', 'तैयार', 'ಸಿದ್ಧ'],
  COMPLETED: ['Completed', 'पूरा हुआ', 'ಪೂರ್ಣಗೊಂಡಿದೆ'],
  CANCELLED: ['Cancelled', 'रद्द', 'ರದ್ದಾಗಿದೆ'],
} as const
export type CopyKey = keyof typeof copy

/* Customer-facing copy for the cloud-assisted languages: the review buttons, the order panel, the assistant and the
   order-status page. Anything not listed falls back to English. The three button labels ("confirm", "reviewCommand",
   "cancelCommand") are sent to the server as the turn text and must match backend/app/multilingual.py SCREEN_LABELS
   exactly (backend/tests/test_screen_commands.py). Written for Round 5; native-speaker review pending. */
type Regional = Partial<Record<CopyKey, string>>
const regional: Partial<Record<Lang, Regional>> = {
  'ml-IN': {
    assistant: 'വോയ്സ് അസിസ്റ്റന്റ്', conversation: 'സംഭാഷണം', cart: 'നിങ്ങളുടെ ഓർഡർ', empty: 'നിങ്ങളുടെ ഓർഡർ ശൂന്യമാണ്',
    emptyHint: 'എന്താണ് വേണ്ടതെന്ന് അസിസ്റ്റന്റിനോട് പറയൂ, അല്ലെങ്കിൽ മെനുവിൽ നിന്ന് ചേർക്കൂ.',
    subtotal: 'ഉപമൊത്തം', total: 'ആകെ', inclusive: 'മെനു വിലകളിൽ നികുതി ഉൾപ്പെടുന്നു', review: 'ഓർഡർ പരിശോധിക്കുക',
    pending: 'അന്തിമ സ്ഥിരീകരണത്തിനായി കാത്തിരിക്കുന്നു', confirm: 'അതെ, സ്ഥിരീകരിക്കുക',
    reviewCommand: 'എന്റെ ഓർഡർ സ്ഥിരീകരിക്കുക', cancelCommand: 'സ്ഥിരീകരണം റദ്ദാക്കുക', cancel: 'റദ്ദാക്കുക',
    placed: 'ഓർഡർ അയച്ചു', track: 'ഓർഡർ നില കാണുക',
    confirmationHint: 'മുകളിലെ ഓർഡർ പരിശോധിച്ച്, അടുക്കളയിലേക്ക് അയയ്ക്കാൻ “അതെ, സ്ഥിരീകരിക്കുക” അമർത്തുക.',
    confirmationHintSpoken: 'അയയ്ക്കാൻ “അതെ, സ്ഥിരീകരിക്കുക” എന്ന് പറയുക, അല്ലെങ്കിൽ താഴെ അമർത്തുക. ചെറിയ കൗണ്ട്ഡൗണിനിടെ നിർത്താം.',
    spokenConfirmationDemo: 'ശബ്ദ സ്ഥിരീകരണം: ഡെമോ മോഡ്', sendingIn: '{seconds} സെക്കൻഡിനുള്ളിൽ അടുക്കളയിലേക്ക് അയയ്ക്കും',
    sendingHint: 'ഇതുവരെ ഒന്നും അടുക്കളയിൽ എത്തിയിട്ടില്ല. എന്തെങ്കിലും മാറ്റാൻ “നിർത്തുക” അമർത്തുക.', stopSending: 'നിർത്തുക',
    interruption_unconfirmed: 'റെക്കോർഡിംഗ് രജിസ്റ്റർ ചെയ്യാനായില്ല. ഓർഡറിന്റെ നില പരിശോധിക്കുക.',
    interruption_review: 'ഓർഡർ അയച്ചിട്ടില്ല. സ്ഥിരീകരിക്കുന്നതിന് മുമ്പ് വീണ്ടും പരിശോധിക്കുക.',
    recommendations: 'നിങ്ങൾക്കുള്ള നിർദ്ദേശങ്ങൾ', browse: 'മെനു കാണുക', all: 'എല്ലാ വിഭവങ്ങളും', veg: 'വെജിറ്റേറിയൻ',
    nonveg: 'നോൺ-വെജിറ്റേറിയൻ', add: 'ചേർക്കുക', remove: 'നീക്കുക', unavailable: 'ലഭ്യമല്ല', more: 'എണ്ണം കൂട്ടുക',
    less: 'എണ്ണം കുറയ്ക്കുക', mic: 'സംസാരിച്ചു തുടങ്ങുക', listening: 'കേൾക്കുന്നു…', processing: 'എഴുതുന്നു…',
    responding: 'മറുപടി നൽകുന്നു…', transcript: 'നിങ്ങൾ പറഞ്ഞത്', table: 'ടേബിൾ', prompts: 'ഇങ്ങനെ പറഞ്ഞുനോക്കൂ',
    type: 'ടൈപ്പ് ചെയ്യുക', typeHint: 'നിങ്ങൾക്ക് വേണ്ടത് ടൈപ്പ് ചെയ്യൂ…', send: 'സന്ദേശം അയയ്ക്കുക', retry: 'വീണ്ടും ശ്രമിക്കുക',
    NEW: 'പുതിയത്', ACCEPTED: 'സ്വീകരിച്ചു', PREPARING: 'തയ്യാറാക്കുന്നു', READY: 'തയ്യാർ', COMPLETED: 'പൂർത്തിയായി',
    CANCELLED: 'റദ്ദാക്കി', mild: 'എരിവ് കുറച്ച്', extra_spicy: 'കൂടുതൽ എരിവ്', no_onion: 'ഉള്ളി ഇല്ലാതെ',
    no_sugar: 'പഞ്ചസാര ഇല്ലാതെ', generic: 'എന്തോ പിഴവ് സംഭവിച്ചു. വീണ്ടും ശ്രമിക്കുക.',
    no_speech: 'വ്യക്തമായ സംസാരം കേട്ടില്ല. വീണ്ടും ശ്രമിക്കുക.', loading: 'ലോഡ് ചെയ്യുന്നു…',
    consent_needs_button: 'നിങ്ങളുടെ സമ്മതം കേട്ടു. ഓർഡർ അയയ്ക്കാൻ “അതെ, സ്ഥിരീകരിക്കുക” അമർത്തുക.',
    consent_recheck: 'നിങ്ങളുടെ സ്ഥിരീകരണം കേട്ടു, പക്ഷേ ഒരാൾ മാത്രമാണ് സംസാരിച്ചതെന്ന് ഉറപ്പായില്ല, അതിനാൽ ഓർഡർ ഇതുവരെ അയച്ചിട്ടില്ല. തയ്യാറാണെങ്കിൽ, ഇപ്പോൾ ഒരിക്കൽ കൂടി “അതെ, സ്ഥിരീകരിക്കുക” എന്ന് പറയുക, അല്ലെങ്കിൽ “അതെ, സ്ഥിരീകരിക്കുക” അമർത്തുക.',
    experimentalLanguage: '{language} ശബ്ദ പിന്തുണ പരീക്ഷണാടിസ്ഥാനത്തിലാണ്. എഴുതിയത് പരിശോധിക്കുക, അല്ലെങ്കിൽ ഓർഡർ ടൈപ്പ് ചെയ്യുക.',
  },
  'ta-IN': {
    assistant: 'குரல் உதவியாளர்', conversation: 'உரையாடல்', cart: 'உங்கள் ஆர்டர்', empty: 'உங்கள் ஆர்டர் காலியாக உள்ளது',
    emptyHint: 'உங்களுக்கு என்ன வேண்டும் என்று உதவியாளரிடம் சொல்லுங்கள், அல்லது மெனுவிலிருந்து சேர்க்கவும்.',
    subtotal: 'துணைத் தொகை', total: 'மொத்தம்', inclusive: 'மெனு விலைகளில் வரி அடங்கும்', review: 'ஆர்டரைச் சரிபார்க்கவும்',
    pending: 'இறுதி உறுதிப்படுத்தலுக்காகக் காத்திருக்கிறது', confirm: 'ஆம், உறுதிப்படுத்து',
    reviewCommand: 'என் ஆர்டரை உறுதிப்படுத்து', cancelCommand: 'உறுதிப்படுத்தலை ரத்து செய்', cancel: 'ரத்து செய்',
    placed: 'ஆர்டர் அனுப்பப்பட்டது', track: 'ஆர்டர் நிலையைப் பார்க்கவும்',
    confirmationHint: 'மேலே உள்ள ஆர்டரைச் சரிபார்த்து, சமையலறைக்கு அனுப்ப “ஆம், உறுதிப்படுத்து” என்பதைத் தட்டவும்.',
    confirmationHintSpoken: 'அனுப்ப “ஆம், உறுதிப்படுத்து” என்று சொல்லுங்கள், அல்லது கீழே தட்டவும். சிறிய கவுண்ட்டவுனின் போது நிறுத்தலாம்.',
    spokenConfirmationDemo: 'குரல் உறுதிப்படுத்தல்: டெமோ பயன்முறை', sendingIn: '{seconds} விநாடிகளில் சமையலறைக்கு அனுப்பப்படும்',
    sendingHint: 'இதுவரை எதுவும் சமையலறைக்குச் செல்லவில்லை. ஏதாவது மாற்ற “நிறுத்து” என்பதைத் தட்டவும்.', stopSending: 'நிறுத்து',
    interruption_unconfirmed: 'பதிவைச் சேவையகத்தில் பதிவு செய்ய முடியவில்லை. ஆர்டரின் நிலையைப் பாருங்கள்.',
    interruption_review: 'ஆர்டர் அனுப்பப்படவில்லை. உறுதிப்படுத்தும் முன் அதை மீண்டும் சரிபார்க்கவும்.',
    recommendations: 'உங்களுக்கான பரிந்துரைகள்', browse: 'மெனுவைப் பாருங்கள்', all: 'அனைத்து உணவுகளும்', veg: 'சைவம்',
    nonveg: 'அசைவம்', add: 'சேர்', remove: 'நீக்கு', unavailable: 'கிடைக்கவில்லை', more: 'அளவைக் கூட்டு', less: 'அளவைக் குறை',
    mic: 'பேசத் தொடங்குங்கள்', listening: 'கேட்கிறது…', processing: 'எழுதுகிறது…', responding: 'பதிலளிக்கிறது…',
    transcript: 'நீங்கள் சொன்னது', table: 'மேசை', prompts: 'இப்படிச் சொல்லிப் பாருங்கள்', type: 'தட்டச்சு செய்யுங்கள்',
    typeHint: 'உங்களுக்கு வேண்டியதைத் தட்டச்சு செய்யுங்கள்…', send: 'செய்தியை அனுப்பு', retry: 'மீண்டும் முயலவும்',
    NEW: 'புதியது', ACCEPTED: 'ஏற்கப்பட்டது', PREPARING: 'தயாராகிறது', READY: 'தயார்', COMPLETED: 'முடிந்தது',
    CANCELLED: 'ரத்து செய்யப்பட்டது', mild: 'குறைந்த காரம்', extra_spicy: 'அதிக காரம்', no_onion: 'வெங்காயம் இல்லாமல்',
    no_sugar: 'சர்க்கரை இல்லாமல்', generic: 'ஏதோ தவறு நடந்தது. மீண்டும் முயலவும்.',
    no_speech: 'தெளிவான பேச்சு கேட்கவில்லை. மீண்டும் முயலவும்.', loading: 'ஏற்றுகிறது…',
    consent_needs_button: 'உங்கள் சம்மதம் கேட்டது. ஆர்டரை அனுப்ப “ஆம், உறுதிப்படுத்து” என்பதைத் தட்டவும்.',
    consent_recheck: 'உங்கள் உறுதிப்படுத்தல் கேட்டது, ஆனால் ஒருவர் மட்டுமே பேசினார் என்று உறுதியாகத் தெரியவில்லை, எனவே ஆர்டர் இன்னும் அனுப்பப்படவில்லை. தயார் என்றால், இப்போது மீண்டும் ஒருமுறை “ஆம், உறுதிப்படுத்து” என்று சொல்லுங்கள், அல்லது “ஆம், உறுதிப்படுத்து” என்பதைத் தட்டவும்.',
    experimentalLanguage: '{language} குரல் ஆதரவு சோதனை நிலையில் உள்ளது. எழுத்துப்படியைச் சரிபார்க்கவும் அல்லது ஆர்டரைத் தட்டச்சு செய்யவும்.',
  },
  'te-IN': {
    assistant: 'వాయిస్ అసిస్టెంట్', conversation: 'సంభాషణ', cart: 'మీ ఆర్డర్', empty: 'మీ ఆర్డర్ ఖాళీగా ఉంది',
    emptyHint: 'మీకు ఏం కావాలో అసిస్టెంట్‌కి చెప్పండి, లేదా మెనూ నుండి జోడించండి.', subtotal: 'ఉప మొత్తం', total: 'మొత్తం',
    inclusive: 'మెనూ ధరల్లో పన్ను కలిసి ఉంది', review: 'ఆర్డర్ సరిచూడండి', pending: 'తుది నిర్ధారణ కోసం వేచి ఉంది',
    confirm: 'అవును, నిర్ధారించండి', reviewCommand: 'నా ఆర్డర్ నిర్ధారించండి', cancelCommand: 'నిర్ధారణ రద్దు చేయండి',
    cancel: 'రద్దు చేయండి', placed: 'ఆర్డర్ పంపబడింది', track: 'ఆర్డర్ స్థితి చూడండి',
    confirmationHint: 'పైన ఉన్న ఆర్డర్ సరిచూసి, వంటగదికి పంపడానికి “అవును, నిర్ధారించండి” నొక్కండి.',
    confirmationHintSpoken: 'పంపడానికి “అవును, నిర్ధారించండి” అని చెప్పండి, లేదా కింద నొక్కండి. చిన్న కౌంట్‌డౌన్ సమయంలో ఆపవచ్చు.',
    spokenConfirmationDemo: 'వాయిస్ నిర్ధారణ: డెమో మోడ్', sendingIn: '{seconds} సెకన్లలో వంటగదికి పంపబడుతుంది',
    sendingHint: 'ఇంకా వంటగదికి ఏమీ చేరలేదు. ఏదైనా మార్చాలంటే “ఆపు” నొక్కండి.', stopSending: 'ఆపు',
    interruption_unconfirmed: 'రికార్డింగ్‌ను నమోదు చేయలేకపోయాము. ఆర్డర్ స్థితిని చూడండి.',
    interruption_review: 'ఆర్డర్ పంపలేదు. నిర్ధారించే ముందు మళ్లీ పరిశీలించండి.',
    recommendations: 'మీ కోసం సూచనలు', browse: 'మెనూ చూడండి', all: 'అన్ని వంటకాలు', veg: 'శాకాహారం', nonveg: 'మాంసాహారం',
    add: 'జోడించు', remove: 'తీసివేయి', unavailable: 'అందుబాటులో లేదు', more: 'పరిమాణం పెంచు', less: 'పరిమాణం తగ్గించు',
    mic: 'మాట్లాడటం ప్రారంభించండి', listening: 'వింటోంది…', processing: 'రాస్తోంది…', responding: 'సమాధానం ఇస్తోంది…',
    transcript: 'మీరు చెప్పింది', table: 'టేబుల్', prompts: 'ఇలా చెప్పి చూడండి', type: 'టైప్ చేయండి',
    typeHint: 'మీకు కావాల్సింది టైప్ చేయండి…', send: 'సందేశం పంపండి', retry: 'మళ్లీ ప్రయత్నించండి', NEW: 'కొత్తది',
    ACCEPTED: 'స్వీకరించబడింది', PREPARING: 'తయారవుతోంది', READY: 'సిద్ధం', COMPLETED: 'పూర్తయింది', CANCELLED: 'రద్దయింది',
    mild: 'తక్కువ కారం', extra_spicy: 'ఎక్కువ కారం', no_onion: 'ఉల్లిపాయ లేకుండా', no_sugar: 'చక్కెర లేకుండా',
    generic: 'ఏదో పొరపాటు జరిగింది. మళ్లీ ప్రయత్నించండి.', no_speech: 'స్పష్టమైన మాట వినిపించలేదు. మళ్లీ ప్రయత్నించండి.',
    loading: 'లోడ్ అవుతోంది…', consent_needs_button: 'మీ అంగీకారం విన్నాను. ఆర్డర్ పంపడానికి “అవును, నిర్ధారించండి” నొక్కండి.',
    consent_recheck: 'మీ నిర్ధారణ విన్నాను, కానీ ఒక్కరే మాట్లాడుతున్నారని ఖచ్చితంగా తెలియలేదు, అందుకే ఆర్డర్ ఇంకా పంపలేదు. మీరు సిద్ధంగా ఉంటే, ఇప్పుడు మరోసారి “అవును, నిర్ధారించండి” అని చెప్పండి, లేదా “అవును, నిర్ధారించండి” నొక్కండి.',
    experimentalLanguage: '{language} వాయిస్ సపోర్ట్ ప్రయోగాత్మకం. రాసినది సరిచూడండి లేదా ఆర్డర్ టైప్ చేయండి.',
  },
  'gu-IN': {
    assistant: 'વૉઇસ સહાયક', conversation: 'વાતચીત', cart: 'તમારો ઓર્ડર', empty: 'તમારો ઓર્ડર ખાલી છે',
    emptyHint: 'તમને શું જોઈએ છે તે સહાયકને કહો, અથવા મેનુમાંથી ઉમેરો.', subtotal: 'પેટા સરવાળો', total: 'કુલ',
    inclusive: 'મેનુના ભાવમાં કર સામેલ છે', review: 'ઓર્ડર તપાસો', pending: 'અંતિમ પુષ્ટિની રાહ જોવાય છે',
    confirm: 'હા, પુષ્ટિ કરો', reviewCommand: 'મારો ઓર્ડર પુષ્ટિ કરો', cancelCommand: 'પુષ્ટિ રદ કરો', cancel: 'રદ કરો',
    placed: 'ઓર્ડર મોકલાયો', track: 'ઓર્ડરની સ્થિતિ જુઓ',
    confirmationHint: 'ઉપરનો ઓર્ડર તપાસો, પછી રસોડામાં મોકલવા “હા, પુષ્ટિ કરો” દબાવો.',
    confirmationHintSpoken: 'મોકલવા માટે “હા, પુષ્ટિ કરો” બોલો અથવા નીચે દબાવો. ટૂંકી ગણતરી દરમિયાન તમે રોકી શકો છો.',
    spokenConfirmationDemo: 'અવાજથી પુષ્ટિ: ડેમો મોડ', sendingIn: '{seconds} સેકન્ડમાં રસોડામાં મોકલાશે',
    sendingHint: 'હજી રસોડામાં કંઈ પહોંચ્યું નથી. કંઈ બદલવું હોય તો “રોકો” દબાવો.', stopSending: 'રોકો',
    interruption_unconfirmed: 'રેકોર્ડિંગ નોંધાઈ શક્યું નથી. ઓર્ડરની સ્થિતિ જુઓ.',
    interruption_review: 'ઓર્ડર મોકલાયો નથી. પુષ્ટિ કરતાં પહેલાં ફરી તપાસો.',
    recommendations: 'તમારા માટે સૂચનો', browse: 'મેનુ જુઓ', all: 'બધી વાનગીઓ', veg: 'શાકાહારી', nonveg: 'માંસાહારી',
    add: 'ઉમેરો', remove: 'કાઢો', unavailable: 'ઉપલબ્ધ નથી', more: 'જથ્થો વધારો', less: 'જથ્થો ઘટાડો',
    mic: 'બોલવાનું શરૂ કરો', listening: 'સાંભળી રહ્યું છે…', processing: 'લખી રહ્યું છે…', responding: 'જવાબ આપી રહ્યું છે…',
    transcript: 'તમે કહ્યું', table: 'ટેબલ', prompts: 'આવું કહી જુઓ', type: 'ટાઇપ કરો', typeHint: 'તમને જે જોઈએ તે ટાઇપ કરો…',
    send: 'સંદેશ મોકલો', retry: 'ફરી પ્રયાસ કરો', NEW: 'નવો', ACCEPTED: 'સ્વીકારાયો', PREPARING: 'તૈયાર થઈ રહ્યો છે',
    READY: 'તૈયાર', COMPLETED: 'પૂર્ણ', CANCELLED: 'રદ', mild: 'ઓછું તીખું', extra_spicy: 'વધુ તીખું',
    no_onion: 'ડુંગળી વગર', no_sugar: 'ખાંડ વગર', generic: 'કંઈક ખોટું થયું. ફરી પ્રયાસ કરો.',
    no_speech: 'સ્પષ્ટ અવાજ મળ્યો નહીં. ફરી પ્રયાસ કરો.', loading: 'લોડ થઈ રહ્યું છે…',
    consent_needs_button: 'તમારી હા સાંભળી. ઓર્ડર મોકલવા “હા, પુષ્ટિ કરો” દબાવો.',
    consent_recheck: 'તમારી પુષ્ટિ સાંભળી, પણ ફક્ત એક જ વ્યક્તિ બોલી રહી હતી તેની ખાતરી ન થઈ, તેથી ઓર્ડર હજી મોકલ્યો નથી. તૈયાર હો તો, હમણાં ફરી એક વાર “હા, પુષ્ટિ કરો” કહો, અથવા “હા, પુષ્ટિ કરો” દબાવો.',
    experimentalLanguage: '{language} અવાજ સહાય પ્રાયોગિક છે. લખાણ તપાસો અથવા ઓર્ડર ટાઇપ કરો.',
  },
  'mr-IN': {
    assistant: 'व्हॉइस सहाय्यक', conversation: 'संभाषण', cart: 'तुमची ऑर्डर', empty: 'तुमची ऑर्डर रिकामी आहे',
    emptyHint: 'तुम्हाला काय हवे ते सहाय्यकाला सांगा, किंवा मेनूमधून जोडा.', subtotal: 'उपबेरीज', total: 'एकूण',
    inclusive: 'मेनूच्या किमतींमध्ये कर समाविष्ट आहे', review: 'ऑर्डर तपासा', pending: 'अंतिम पुष्टीची प्रतीक्षा',
    confirm: 'हो, पुष्टी करा', reviewCommand: 'माझी ऑर्डर पुष्टी करा', cancelCommand: 'पुष्टी रद्द करा', cancel: 'रद्द करा',
    placed: 'ऑर्डर पाठवली', track: 'ऑर्डरची स्थिती पहा',
    confirmationHint: 'वरची ऑर्डर तपासा, मग स्वयंपाकघरात पाठवण्यासाठी “हो, पुष्टी करा” दाबा.',
    confirmationHintSpoken: 'पाठवण्यासाठी “हो, पुष्टी करा” म्हणा किंवा खाली दाबा. छोट्या उलटगणतीदरम्यान तुम्ही थांबवू शकता.',
    spokenConfirmationDemo: 'आवाजाने पुष्टी: डेमो मोड', sendingIn: '{seconds} सेकंदांत स्वयंपाकघरात पाठवली जाईल',
    sendingHint: 'अजून स्वयंपाकघरात काहीही पोहोचलेले नाही. काही बदलायचे असल्यास “थांबवा” दाबा.', stopSending: 'थांबवा',
    interruption_unconfirmed: 'रेकॉर्डिंगची नोंद झाली नाही. ऑर्डरची स्थिती तपासा.',
    interruption_review: 'ऑर्डर पाठवलेली नाही. पुष्टी करण्यापूर्वी ती पुन्हा तपासा.',
    recommendations: 'तुमच्यासाठी सुचवलेले', browse: 'मेनू पहा', all: 'सर्व पदार्थ', veg: 'शाकाहारी', nonveg: 'मांसाहारी',
    add: 'जोडा', remove: 'काढा', unavailable: 'उपलब्ध नाही', more: 'प्रमाण वाढवा', less: 'प्रमाण कमी करा',
    mic: 'बोलायला सुरुवात करा', listening: 'ऐकत आहे…', processing: 'लिहित आहे…', responding: 'उत्तर देत आहे…',
    transcript: 'तुम्ही म्हणालात', table: 'टेबल', prompts: 'असे म्हणून पहा', type: 'टाइप करा',
    typeHint: 'तुम्हाला काय हवे ते टाइप करा…', send: 'संदेश पाठवा', retry: 'पुन्हा प्रयत्न करा', NEW: 'नवीन',
    ACCEPTED: 'स्वीकारली', PREPARING: 'तयार होत आहे', READY: 'तयार', COMPLETED: 'पूर्ण', CANCELLED: 'रद्द',
    mild: 'कमी तिखट', extra_spicy: 'जास्त तिखट', no_onion: 'कांद्याशिवाय', no_sugar: 'साखरेशिवाय',
    generic: 'काहीतरी चुकले. पुन्हा प्रयत्न करा.', no_speech: 'स्पष्ट आवाज ऐकू आला नाही. पुन्हा प्रयत्न करा.',
    loading: 'लोड होत आहे…', consent_needs_button: 'तुमचा होकार ऐकला. ऑर्डर पाठवण्यासाठी “हो, पुष्टी करा” दाबा.',
    consent_recheck: 'तुमची पुष्टी ऐकली, पण एकच व्यक्ती बोलत होती याची खात्री झाली नाही, म्हणून ऑर्डर अजून पाठवली नाही. तयार असाल तर, आता पुन्हा एकदा “हो, पुष्टी करा” म्हणा, किंवा “हो, पुष्टी करा” दाबा.',
    experimentalLanguage: '{language} आवाज सहाय्य प्रायोगिक आहे. लिहिलेले तपासा किंवा ऑर्डर टाइप करा.',
  },
  'bn-IN': {
    assistant: 'ভয়েস সহকারী', conversation: 'কথোপকথন', cart: 'আপনার অর্ডার', empty: 'আপনার অর্ডার খালি',
    emptyHint: 'কী চান সহকারীকে বলুন, অথবা মেনু থেকে যোগ করুন।', subtotal: 'উপমোট', total: 'মোট',
    inclusive: 'মেনুর দামে কর অন্তর্ভুক্ত', review: 'অর্ডার দেখে নিন', pending: 'চূড়ান্ত নিশ্চিতকরণের অপেক্ষায়',
    confirm: 'হ্যাঁ, নিশ্চিত করুন', reviewCommand: 'আমার অর্ডার নিশ্চিত করুন', cancelCommand: 'নিশ্চিতকরণ বাতিল করুন',
    cancel: 'বাতিল করুন', placed: 'অর্ডার পাঠানো হয়েছে', track: 'অর্ডারের অবস্থা দেখুন',
    confirmationHint: 'উপরের অর্ডারটি দেখে নিন, তারপর রান্নাঘরে পাঠাতে “হ্যাঁ, নিশ্চিত করুন” চাপুন।',
    confirmationHintSpoken: 'পাঠাতে “হ্যাঁ, নিশ্চিত করুন” বলুন, অথবা নিচে চাপুন। ছোট কাউন্টডাউনের মধ্যে থামাতে পারবেন।',
    spokenConfirmationDemo: 'ভয়েস নিশ্চিতকরণ: ডেমো মোড', sendingIn: '{seconds} সেকেন্ডে রান্নাঘরে পাঠানো হবে',
    sendingHint: 'এখনও রান্নাঘরে কিছু পৌঁছায়নি। কিছু বদলাতে চাইলে “থামান” চাপুন।', stopSending: 'থামান',
    interruption_unconfirmed: 'রেকর্ডিং নথিভুক্ত করা যায়নি। অর্ডারের অবস্থা দেখুন।',
    interruption_review: 'অর্ডার পাঠানো হয়নি। নিশ্চিত করার আগে আবার দেখে নিন।',
    recommendations: 'আপনার জন্য সুপারিশ', browse: 'মেনু দেখুন', all: 'সব খাবার', veg: 'নিরামিষ', nonveg: 'আমিষ',
    add: 'যোগ করুন', remove: 'সরান', unavailable: 'পাওয়া যাচ্ছে না', more: 'পরিমাণ বাড়ান', less: 'পরিমাণ কমান',
    mic: 'বলা শুরু করুন', listening: 'শুনছি…', processing: 'লিখছি…', responding: 'উত্তর দিচ্ছি…',
    transcript: 'আপনি বলেছেন', table: 'টেবিল', prompts: 'এভাবে বলে দেখুন', type: 'টাইপ করুন',
    typeHint: 'আপনি কী চান টাইপ করুন…', send: 'বার্তা পাঠান', retry: 'আবার চেষ্টা করুন', NEW: 'নতুন', ACCEPTED: 'গৃহীত',
    PREPARING: 'তৈরি হচ্ছে', READY: 'প্রস্তুত', COMPLETED: 'সম্পন্ন', CANCELLED: 'বাতিল', mild: 'কম ঝাল',
    extra_spicy: 'বেশি ঝাল', no_onion: 'পেঁয়াজ ছাড়া', no_sugar: 'চিনি ছাড়া',
    generic: 'কিছু একটা ভুল হয়েছে। আবার চেষ্টা করুন।', no_speech: 'স্পষ্ট কথা শোনা যায়নি। আবার চেষ্টা করুন।',
    loading: 'লোড হচ্ছে…', consent_needs_button: 'আপনার হ্যাঁ শুনেছি। অর্ডার পাঠাতে “হ্যাঁ, নিশ্চিত করুন” চাপুন।',
    consent_recheck: 'আপনার নিশ্চিতকরণ শুনেছি, কিন্তু শুধু একজনই কথা বলছিলেন কিনা নিশ্চিত হতে পারিনি, তাই অর্ডার এখনও পাঠানো হয়নি। প্রস্তুত থাকলে, এখনই আরেকবার “হ্যাঁ, নিশ্চিত করুন” বলুন, অথবা “হ্যাঁ, নিশ্চিত করুন” চাপুন।',
    experimentalLanguage: '{language} ভয়েস সহায়তা পরীক্ষামূলক। লেখা যাচাই করুন অথবা অর্ডার টাইপ করুন।',
  },
  'pa-IN': {
    assistant: 'ਆਵਾਜ਼ ਸਹਾਇਕ', conversation: 'ਗੱਲਬਾਤ', cart: 'ਤੁਹਾਡਾ ਆਰਡਰ', empty: 'ਤੁਹਾਡਾ ਆਰਡਰ ਖਾਲੀ ਹੈ',
    emptyHint: 'ਤੁਹਾਨੂੰ ਕੀ ਚਾਹੀਦਾ ਹੈ ਸਹਾਇਕ ਨੂੰ ਦੱਸੋ, ਜਾਂ ਮੀਨੂ ਵਿੱਚੋਂ ਜੋੜੋ।', subtotal: 'ਉਪ-ਜੋੜ', total: 'ਕੁੱਲ',
    inclusive: 'ਮੀਨੂ ਦੀਆਂ ਕੀਮਤਾਂ ਵਿੱਚ ਟੈਕਸ ਸ਼ਾਮਲ ਹੈ', review: 'ਆਰਡਰ ਵੇਖੋ', pending: 'ਅੰਤਿਮ ਪੁਸ਼ਟੀ ਦੀ ਉਡੀਕ',
    confirm: 'ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ', reviewCommand: 'ਮੇਰਾ ਆਰਡਰ ਪੁਸ਼ਟੀ ਕਰੋ', cancelCommand: 'ਪੁਸ਼ਟੀ ਰੱਦ ਕਰੋ', cancel: 'ਰੱਦ ਕਰੋ',
    placed: 'ਆਰਡਰ ਭੇਜ ਦਿੱਤਾ ਗਿਆ', track: 'ਆਰਡਰ ਦੀ ਸਥਿਤੀ ਵੇਖੋ',
    confirmationHint: 'ਉੱਪਰ ਆਰਡਰ ਵੇਖੋ, ਫਿਰ ਰਸੋਈ ਨੂੰ ਭੇਜਣ ਲਈ “ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ” ਦਬਾਓ।',
    confirmationHintSpoken: 'ਭੇਜਣ ਲਈ “ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ” ਕਹੋ ਜਾਂ ਹੇਠਾਂ ਦਬਾਓ। ਛੋਟੀ ਗਿਣਤੀ ਦੌਰਾਨ ਤੁਸੀਂ ਰੋਕ ਸਕਦੇ ਹੋ।',
    spokenConfirmationDemo: 'ਆਵਾਜ਼ ਨਾਲ ਪੁਸ਼ਟੀ: ਡੈਮੋ ਮੋਡ', sendingIn: '{seconds} ਸਕਿੰਟਾਂ ਵਿੱਚ ਰਸੋਈ ਨੂੰ ਭੇਜਿਆ ਜਾਵੇਗਾ',
    sendingHint: 'ਅਜੇ ਰਸੋਈ ਵਿੱਚ ਕੁਝ ਨਹੀਂ ਪਹੁੰਚਿਆ। ਕੁਝ ਬਦਲਣਾ ਹੋਵੇ ਤਾਂ “ਰੋਕੋ” ਦਬਾਓ।', stopSending: 'ਰੋਕੋ',
    interruption_unconfirmed: 'ਰਿਕਾਰਡਿੰਗ ਦਰਜ ਨਹੀਂ ਹੋ ਸਕੀ। ਆਰਡਰ ਦੀ ਸਥਿਤੀ ਦੇਖੋ।',
    interruption_review: 'ਆਰਡਰ ਭੇਜਿਆ ਨਹੀਂ ਗਿਆ। ਪੁਸ਼ਟੀ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਇਸਨੂੰ ਦੁਬਾਰਾ ਦੇਖੋ।',
    recommendations: 'ਤੁਹਾਡੇ ਲਈ ਸੁਝਾਅ', browse: 'ਮੀਨੂ ਵੇਖੋ', all: 'ਸਾਰੇ ਪਕਵਾਨ', veg: 'ਸ਼ਾਕਾਹਾਰੀ', nonveg: 'ਮਾਸਾਹਾਰੀ',
    add: 'ਜੋੜੋ', remove: 'ਹਟਾਓ', unavailable: 'ਉਪਲਬਧ ਨਹੀਂ', more: 'ਮਾਤਰਾ ਵਧਾਓ', less: 'ਮਾਤਰਾ ਘਟਾਓ',
    mic: 'ਬੋਲਣਾ ਸ਼ੁਰੂ ਕਰੋ', listening: 'ਸੁਣ ਰਿਹਾ ਹੈ…', processing: 'ਲਿਖ ਰਿਹਾ ਹੈ…', responding: 'ਜਵਾਬ ਦੇ ਰਿਹਾ ਹੈ…',
    transcript: 'ਤੁਸੀਂ ਕਿਹਾ', table: 'ਟੇਬਲ', prompts: 'ਇੰਝ ਕਹਿ ਕੇ ਵੇਖੋ', type: 'ਟਾਈਪ ਕਰੋ',
    typeHint: 'ਤੁਹਾਨੂੰ ਜੋ ਚਾਹੀਦਾ ਹੈ ਟਾਈਪ ਕਰੋ…', send: 'ਸੁਨੇਹਾ ਭੇਜੋ', retry: 'ਦੁਬਾਰਾ ਕੋਸ਼ਿਸ਼ ਕਰੋ', NEW: 'ਨਵਾਂ',
    ACCEPTED: 'ਸਵੀਕਾਰ', PREPARING: 'ਤਿਆਰ ਹੋ ਰਿਹਾ ਹੈ', READY: 'ਤਿਆਰ', COMPLETED: 'ਪੂਰਾ', CANCELLED: 'ਰੱਦ',
    mild: 'ਘੱਟ ਤਿੱਖਾ', extra_spicy: 'ਵੱਧ ਤਿੱਖਾ', no_onion: 'ਪਿਆਜ਼ ਤੋਂ ਬਿਨਾਂ', no_sugar: 'ਖੰਡ ਤੋਂ ਬਿਨਾਂ',
    generic: 'ਕੁਝ ਗਲਤ ਹੋ ਗਿਆ। ਦੁਬਾਰਾ ਕੋਸ਼ਿਸ਼ ਕਰੋ।', no_speech: 'ਸਾਫ਼ ਆਵਾਜ਼ ਨਹੀਂ ਸੁਣੀ। ਦੁਬਾਰਾ ਕੋਸ਼ਿਸ਼ ਕਰੋ।',
    loading: 'ਲੋਡ ਹੋ ਰਿਹਾ ਹੈ…', consent_needs_button: 'ਤੁਹਾਡੀ ਹਾਂ ਸੁਣ ਲਈ। ਆਰਡਰ ਭੇਜਣ ਲਈ “ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ” ਦਬਾਓ।',
    consent_recheck: 'ਤੁਹਾਡੀ ਪੁਸ਼ਟੀ ਸੁਣ ਲਈ, ਪਰ ਪੱਕਾ ਨਹੀਂ ਹੋਇਆ ਕਿ ਸਿਰਫ਼ ਇੱਕ ਵਿਅਕਤੀ ਬੋਲ ਰਿਹਾ ਸੀ, ਇਸ ਲਈ ਆਰਡਰ ਅਜੇ ਨਹੀਂ ਭੇਜਿਆ। ਜੇ ਤੁਸੀਂ ਤਿਆਰ ਹੋ, ਤਾਂ ਹੁਣੇ ਇੱਕ ਵਾਰ ਫਿਰ “ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ” ਕਹੋ, ਜਾਂ “ਹਾਂ, ਪੁਸ਼ਟੀ ਕਰੋ” ਦਬਾਓ।',
    experimentalLanguage: '{language} ਆਵਾਜ਼ ਸਹਾਇਤਾ ਪ੍ਰਯੋਗਾਤਮਕ ਹੈ। ਲਿਖਤ ਜਾਂਚੋ ਜਾਂ ਆਰਡਰ ਟਾਈਪ ਕਰੋ।',
  },
  'od-IN': {
    assistant: 'ଭଏସ୍ ସହାୟକ', conversation: 'କଥାବାର୍ତ୍ତା', cart: 'ଆପଣଙ୍କ ଅର୍ଡର', empty: 'ଆପଣଙ୍କ ଅର୍ଡର ଖାଲି ଅଛି',
    emptyHint: 'ଆପଣ କଣ ଚାହାଁନ୍ତି ସହାୟକଙ୍କୁ କୁହନ୍ତୁ, କିମ୍ବା ମେନୁରୁ ଯୋଡନ୍ତୁ।', subtotal: 'ଉପମୋଟ', total: 'ମୋଟ',
    inclusive: 'ମେନୁ ଦରରେ ଟିକସ ସାମିଲ ଅଛି', review: 'ଅର୍ଡର ଯାଞ୍ଚ କରନ୍ତୁ', pending: 'ଶେଷ ନିଶ୍ଚିତକରଣ ପାଇଁ ଅପେକ୍ଷା',
    confirm: 'ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ', reviewCommand: 'ମୋ ଅର୍ଡର ନିଶ୍ଚିତ କରନ୍ତୁ', cancelCommand: 'ନିଶ୍ଚିତକରଣ ବାତିଲ କରନ୍ତୁ',
    cancel: 'ବାତିଲ କରନ୍ତୁ', placed: 'ଅର୍ଡର ପଠାଗଲା', track: 'ଅର୍ଡର ସ୍ଥିତି ଦେଖନ୍ତୁ',
    confirmationHint: 'ଉପରେ ଅର୍ଡର ଯାଞ୍ଚ କରନ୍ତୁ, ତାପରେ ରୋଷେଇ ଘରକୁ ପଠାଇବା ପାଇଁ “ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ” ଦବାନ୍ତୁ।',
    confirmationHintSpoken: 'ପଠାଇବା ପାଇଁ “ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ” କୁହନ୍ତୁ କିମ୍ବା ତଳେ ଦବାନ୍ତୁ। ଛୋଟ ଗଣନା ସମୟରେ ଆପଣ ବନ୍ଦ କରିପାରିବେ।',
    spokenConfirmationDemo: 'ସ୍ୱର ନିଶ୍ଚିତକରଣ: ଡେମୋ ମୋଡ୍', sendingIn: '{seconds} ସେକେଣ୍ଡରେ ରୋଷେଇ ଘରକୁ ପଠାଯିବ',
    sendingHint: 'ଏପର୍ଯ୍ୟନ୍ତ ରୋଷେଇ ଘରେ କିଛି ପହଞ୍ଚିନାହିଁ। କିଛି ବଦଳାଇବାକୁ ହେଲେ “ବନ୍ଦ କରନ୍ତୁ” ଦବାନ୍ତୁ।', stopSending: 'ବନ୍ଦ କରନ୍ତୁ',
    interruption_unconfirmed: 'ରେକର୍ଡିଂ ନଥିଭୁକ୍ତ ହୋଇପାରିଲା ନାହିଁ। ଅର୍ଡରର ସ୍ଥିତି ଦେଖନ୍ତୁ।',
    interruption_review: 'ଅର୍ଡର ପଠାଯାଇନାହିଁ। ନିଶ୍ଚିତ କରିବା ପୂର୍ବରୁ ପୁଣି ଯାଞ୍ଚ କରନ୍ତୁ।',
    recommendations: 'ଆପଣଙ୍କ ପାଇଁ ପରାମର୍ଶ', browse: 'ମେନୁ ଦେଖନ୍ତୁ', all: 'ସବୁ ଖାଦ୍ୟ', veg: 'ନିରାମିଷ', nonveg: 'ଆମିଷ',
    add: 'ଯୋଡନ୍ତୁ', remove: 'ହଟାନ୍ତୁ', unavailable: 'ଉପଲବ୍ଧ ନାହିଁ', more: 'ପରିମାଣ ବଢ଼ାନ୍ତୁ', less: 'ପରିମାଣ କମାନ୍ତୁ',
    mic: 'କହିବା ଆରମ୍ଭ କରନ୍ତୁ', listening: 'ଶୁଣୁଛି…', processing: 'ଲେଖୁଛି…', responding: 'ଉତ୍ତର ଦେଉଛି…',
    transcript: 'ଆପଣ କହିଲେ', table: 'ଟେବୁଲ', prompts: 'ଏମିତି କହି ଦେଖନ୍ତୁ', type: 'ଟାଇପ୍ କରନ୍ତୁ',
    typeHint: 'ଆପଣ ଯାହା ଚାହାଁନ୍ତି ଟାଇପ୍ କରନ୍ତୁ…', send: 'ବାର୍ତ୍ତା ପଠାନ୍ତୁ', retry: 'ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ', NEW: 'ନୂଆ',
    ACCEPTED: 'ଗ୍ରହଣ ହେଲା', PREPARING: 'ପ୍ରସ୍ତୁତ ହେଉଛି', READY: 'ପ୍ରସ୍ତୁତ', COMPLETED: 'ସମ୍ପୂର୍ଣ୍ଣ', CANCELLED: 'ବାତିଲ',
    mild: 'କମ୍ ରାଗ', extra_spicy: 'ଅଧିକ ରାଗ', no_onion: 'ପିଆଜ ବିନା', no_sugar: 'ଚିନି ବିନା',
    generic: 'କିଛି ଭୁଲ ହୋଇଗଲା। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।', no_speech: 'ସ୍ପଷ୍ଟ କଥା ଶୁଣାଗଲା ନାହିଁ। ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।',
    loading: 'ଲୋଡ୍ ହେଉଛି…', consent_needs_button: 'ଆପଣଙ୍କ ହଁ ଶୁଣିଲି। ଅର୍ଡର ପଠାଇବା ପାଇଁ “ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ” ଦବାନ୍ତୁ।',
    consent_recheck: 'ଆପଣଙ୍କ ନିଶ୍ଚିତକରଣ ଶୁଣିଲି, କିନ୍ତୁ କେବଳ ଜଣେ କହୁଥିଲେ ବୋଲି ନିଶ୍ଚିତ ହୋଇପାରିଲି ନାହିଁ, ତେଣୁ ଅର୍ଡର ଏପର୍ଯ୍ୟନ୍ତ ପଠାଯାଇନାହିଁ। ପ୍ରସ୍ତୁତ ଥିଲେ, ଏବେ ଆଉ ଥରେ “ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ” କୁହନ୍ତୁ, କିମ୍ବା “ହଁ, ନିଶ୍ଚିତ କରନ୍ତୁ” ଦବାନ୍ତୁ।',
    experimentalLanguage: '{language} ସ୍ୱର ସହାୟତା ପରୀକ୍ଷାମୂଳକ। ଲେଖା ଯାଞ୍ଚ କରନ୍ତୁ କିମ୍ବା ଅର୍ଡର ଟାଇପ୍ କରନ୍ତୁ।',
  },
}

export const t = (lang: Lang, key: CopyKey): string => {
  const index = nativeLanguages.indexOf(lang)
  return index >= 0 ? copy[key][index] : regional[lang]?.[key] ?? copy[key][0]
}
/** Is there interface copy for this key in this language (otherwise t() gives English)? */
export const hasLocalCopy = (lang: Lang, key: CopyKey) => nativeLanguages.includes(lang) || Boolean(regional[lang]?.[key])
export const hasCopy = (key: string): key is CopyKey => Object.hasOwn(copy, key)
/** A cart or order line's preparation note: "Less sugar", or "No onion (kitchen to confirm)" for "ask:no_onion", a
 * request the restaurant has not listed for that dish. An unknown code is shown as words, never dropped. */
export const preparationLabel = (lang: Lang, instruction: string): string =>
  instruction
    .split('|')
    .filter(Boolean)
    .map((token) => noteLabel(lang, token))
    .join(', ')
/** One note: an option, "ask:<option>", or a dietary flag ("allergy:peanuts", "intolerance:lactose", "diet:jain"). */
const noteLabel = (lang: Lang, token: string): string => {
  const flag = /^(allergy|allergy_check|intolerance|diet):(.+)$/.exec(token)
  if (flag) {
    const key = `flag_${flag[1]}`
    const subjectKey = `subject_${flag[2]}`
    const subject = hasCopy(subjectKey) ? t(lang, subjectKey) : flag[2].replace(/_/g, ' ')
    return hasCopy(key) ? t(lang, key).replace('{subject}', subject) : `${flag[1]}: ${subject}`
  }
  const asked = token.startsWith('ask:')
  const code = asked ? token.slice(4) : token
  const label = hasCopy(code) ? t(lang, code) : code.replace(/_/g, ' ')
  return asked ? `${label} (${t(lang, 'kitchen_to_confirm')})` : label
}
