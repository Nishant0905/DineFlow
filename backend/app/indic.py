"""Local, opt-in IndicConformer CTC decoding. No network or credentials."""
import io
import wave
from array import array
from importlib.util import find_spec
from pathlib import Path

INDIC_LOCALES = {"hi-IN": "hi", "kn-IN": "kn"}


class IndicConformer:
    def __init__(self, folder: str, threads: int):
        self.folder = Path(folder) if folder else None
        self.threads = threads
        self.loaded = {}
        self.disabled = set()
        self.installed = bool(self.folder and find_spec("sherpa_onnx"))

    def model(self, locale):
        if not self.installed or locale not in INDIC_LOCALES or locale in self.disabled:
            return None
        model = self.folder / INDIC_LOCALES[locale] / "model.int8.onnx"
        if model.is_file() and (self.folder / "tokens.txt").is_file():
            return model
        return None

    def capability(self):
        return [locale for locale in INDIC_LOCALES if self.model(locale)]

    def recognize(self, recording, locale, model):
        import sherpa_onnx

        if locale not in self.loaded:
            self.loaded[locale] = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=str(model), tokens=str(self.folder / "tokens.txt"), num_threads=self.threads,
            )
        recognizer = self.loaded[locale]
        with wave.open(io.BytesIO(recording)) as pcm:
            samples = array("h", pcm.readframes(pcm.getnframes()))
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, [sample / 32768 for sample in samples])
        recognizer.decode_stream(stream)
        return stream.result.text.strip()
