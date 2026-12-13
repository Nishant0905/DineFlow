"""Local, opt-in Piper neural voice synthesis via sherpa-onnx. No network or credentials."""
import io
import json
import wave
from array import array
from importlib.util import find_spec
from pathlib import Path

# Default espeak-ng phonemizer language for the English voice. Overridable per deployment
# (PIPER_PHONEMIZE_LOCALE) because it must match the accent the acoustic model was actually
# trained on -- pairing a British phonemizer with an American-trained model (or vice versa)
# produces mispronunciations, not just a different accent.
DEFAULT_PIPER_LOCALE = "en-us"

# Phoneme-level corrections for words the project owner heard as unnatural, applied as exact
# IPA substring replacements on espeak-ng's own output (never on the displayed transcript).
# Keyed by phonemizer locale: espeak's own phoneme inventory and its intrusive/linking-r rules
# differ between accents, so a fix verified against one locale's phonemes cannot be assumed to
# apply to another's. This is a short, curated table for words actually reported as wrong, not
# a general substitute for choosing a better-fitting acoustic model.
PRONUNCIATION_OVERRIDES = {
    "en-us": (
        # "total": de-flap the medial consonant (ɾ -> t). The flap is standard American
        # English but this acoustic model renders it indistinctly; the fuller /t/ stays
        # intelligible. Same class of fix for "quantity" and "item", reported unclear for the
        # same reason.
        ("tˈoʊɾəl", "tˈoʊtəl"),
        ("kwˈɔntᵻɾi", "kwˈɔntᵻti"),
        ("ˈaɪɾəm", "ˈaɪtəm"),
        # "order": espeak inserts an intrusive linking /ɹ/ before a following vowel-initial
        # word ("order is" -> "orderr is"); American English does not expect this extra
        # consonant on an already-rhotic vowel, and it is the specific artifact in "Your order
        # is ready."
        ("ɔːɹdɚɹ", "ɔːɹdɚ"),
    ),
    "en-gb-x-rp": (
        # British RP's intrusive-r rule is broader than American's and fires on plain word-final
        # schwa/open vowels too, not just rhotic ones -- "dosa is"/"dosa and" otherwise gets an
        # inserted /ɹ/ that isn't in American output for the same words ("masala dosa" -> sounds
        # like "masala dosar"). Same rule affects "order" here, by a different route than en-us.
        ("dˈəʊsɐɹ", "dˈəʊsɐ"),
        ("ˈɔːdɐɹ", "ˈɔːdɐ"),
        # RP is non-rhotic and drops the written "r" entirely in "paneer"/"sambar". Indian
        # English, like the languages these dishes are named in, is rhotic -- restoring the /r/
        # keeps the dish recognizable without un-doing the accent everywhere else.
        ("pænˈiə", "pænˈiəɹ"),
        ("sˈæmbɑː", "sˈæmbɑːɹ"),
    ),
}


def _correct_pronunciation(sentence, locale):
    text = "".join(sentence)
    for find, replace in PRONUNCIATION_OVERRIDES.get(locale, ()):
        text = text.replace(find, replace)
    return list(text)


class PiperVoice:
    # The app always speaks en-IN requests with this one configured voice; speech_locale picks
    # which trained accent that voice actually is, so it must name the exact phonemizer voice
    # the model folder's acoustic model was trained against (see docs/VOICE_ENGINE.md).
    def __init__(self, folder: str, threads: int, speech_locale: str = ""):
        self.folder = Path(folder) if folder else None
        self.threads = threads
        # voice.json (written by scripts/fetch-piper-model.sh) names the voice and the accent it was trained on;
        # an explicit PIPER_PHONEMIZE_LOCALE still wins. A folder without it is the earlier American voice.
        declared = {}
        try:
            declared = json.loads((self.folder / "voice.json").read_text(encoding="utf-8")) if self.folder else {}
        except (OSError, ValueError):
            declared = {}
        self.voice = declared.get("voice") or ("us" if self.folder else None)
        # The exact acoustic model ("en_GB-alba-medium"), reported with every synthesis so playback can be verified.
        self.model_name = declared.get("model") or ({"us": "en_US-piper"}.get(self.voice) if self.folder else None)
        self.speech_locale = speech_locale or declared.get("locale") or DEFAULT_PIPER_LOCALE
        self.engine = None
        self.disabled = False
        self.installed = bool(self.folder and find_spec("sherpa_onnx") and find_spec("piper_phonemize"))

    def model(self, locale):
        if not self.installed or locale != "en-IN" or self.disabled:
            return None
        onnx = self.folder / "model.onnx"
        return onnx if onnx.is_file() and (self.folder / "tokens.txt").is_file() else None

    def capability(self):
        return ["en-IN"] if self.model("en-IN") else []

    def render(self, text, locale, model):
        import sherpa_onnx
        from piper_phonemize import phonemize_espeak

        if self.engine is None:
            config = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(model), tokens=str(self.folder / "tokens.txt")),
                    num_threads=self.threads,
                ),
            )
            config.validate()
            self.engine = sherpa_onnx.OfflineTts(config)
        sentences = phonemize_espeak(text, self.speech_locale)
        codepoints = [[ord(char) for char in _correct_pronunciation(sentence, self.speech_locale)]
                      for sentence in sentences if sentence]
        if not codepoints:
            return None
        generation = sherpa_onnx.GenerationConfig()
        generation.phoneme_codepoints = codepoints
        generation.sid = 0
        generation.speed = 1.0
        audio = self.engine.generate("", generation)
        if not audio.samples:
            return None
        samples = array("h", (max(-32768, min(32767, round(sample * 32767))) for sample in audio.samples))
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(audio.sample_rate)
            wav.writeframes(samples.tobytes())
        return buffer.getvalue()
