"""Local IndicConformer CTC decoding. No network or credentials.

With onnxruntime installed (the default image), decoding runs through ``ctc.CtcModel``: the same ONNX file,
the same greedy result as sherpa-onnx, but with the frame log-probabilities kept so that the consent verifier
can score them without loading the model twice. Without onnxruntime, sherpa-onnx decodes and regional spoken
consent is unavailable (no scores), which fails closed.
"""
import io
import wave
from array import array
from importlib.util import find_spec
from pathlib import Path

INDIC_LOCALES = {"hi-IN": "hi", "kn-IN": "kn"}


def scoring_available():
    """onnxruntime and numpy present (default image). Imported lazily: the slim image has neither."""
    return find_spec("onnxruntime") is not None and find_spec("numpy") is not None


class IndicConformer:
    def __init__(self, folder: str, threads: int):
        self.folder = Path(folder) if folder else None
        self.threads = threads
        self.loaded = {}
        self.scorers = {}
        self.disabled = set()
        self.installed = bool(self.folder and (find_spec("sherpa_onnx") or scoring_available()))

    def model(self, locale):
        if not self.installed or locale not in INDIC_LOCALES or locale in self.disabled:
            return None
        model = self.folder / INDIC_LOCALES[locale] / "model.int8.onnx"
        if model.is_file() and (self.folder / "tokens.txt").is_file():
            return model
        return None

    def capability(self):
        return [locale for locale in INDIC_LOCALES if self.model(locale)]

    def scorer(self, locale):
        """The CtcModel for a locale, or None when onnxruntime is unavailable."""
        model = self.model(locale)
        if model is None or not scoring_available():
            return None
        if locale not in self.scorers:
            from .ctc import CtcModel
            self.scorers[locale] = CtcModel(model, self.folder / "tokens.txt", self.threads)
        return self.scorers[locale]

    def decode(self, recording, locale, model):
        """(transcript, frame log-probabilities or None)."""
        scorer = self.scorer(locale)
        if scorer is not None:
            from .ctc import pcm_samples
            lp = scorer.logprobs(pcm_samples(recording))
            return scorer.greedy(lp)[0], lp
        return self.recognize(recording, locale, model), None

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
