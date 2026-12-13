"""Layer 2: meaning extraction. What is the customer trying to do, independent of exact wording?

A compact multilingual sentence encoder (intfloat multilingual-e5-small, int8 ONNX, MIT; ~118 MB, baked into the
image at build time, never downloaded at runtime) embeds the utterance with dish names and numbers masked, and
compares it with labelled exemplars per *intent family* (``meaning_examples.json``). This recognises paraphrases it
has never seen ("what's there for food today?" ~ "what is on the menu") instead of growing keyword lists.

Authority is deliberately limited (docs/SEMANTIC_UNDERSTANDING.md):
* Read-only families (menu, recommendation, total, status, ...) may route a turn the lexical rules could not.
* Cart families (add/remove/...) never change the cart by themselves. The deterministic grounding in
  ``understanding.propose`` still has to find the dish, quantity and reference, and ``conversation`` asks
  "Shall I add ...?" when only the semantic layer supports the edit.
* NONE (narrative, negated, off-topic, musing) is a first-class family: a confident NONE vetoes cart guesses.

When the encoder is not installed (host development without models, the Whisper-only image) the existing sparse
character-n-gram model is used and ``available`` reports False; nothing else changes.
"""
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

FAMILIES = ("MENU", "RECOMMEND", "POPULAR", "TOTAL", "CART", "STATUS", "DESCRIBE", "INGREDIENTS", "COMPARE", "PRICE",
            "AVAILABILITY", "STAFF", "PLACE_ORDER", "GREETING", "THANKS", "HELP", "ADD", "REMOVE", "CHANGE_QTY",
            "MODIFY", "NONE")
READ_ONLY = {"MENU", "RECOMMEND", "POPULAR", "TOTAL", "CART", "STATUS", "DESCRIBE", "INGREDIENTS", "COMPARE", "PRICE",
             "AVAILABILITY", "GREETING", "THANKS", "HELP"}
CART_EDITS = {"ADD", "REMOVE", "CHANGE_QTY", "MODIFY"}
# Engine intents (understanding.SEMANTIC_INTENTS and friends) for each family.
ENGINE_INTENT = {
    "MENU": "SHOW_MENU", "RECOMMEND": "RECOMMEND_FOOD", "POPULAR": "ASK_POPULAR", "TOTAL": "GET_TOTAL",
    "CART": "VIEW_CART", "STATUS": "CHECK_ORDER_STATUS", "DESCRIBE": "ASK_INGREDIENTS",
    "INGREDIENTS": "ASK_INGREDIENTS", "COMPARE": "COMPARE_DISHES", "PRICE": "ASK_PRICE",
    "AVAILABILITY": "ASK_AVAILABILITY", "STAFF": "CALL_STAFF", "PLACE_ORDER": "REQUEST_CONFIRMATION",
    "GREETING": "GREETING", "THANKS": "SMALL_TALK", "HELP": "REQUEST_HELP", "ADD": "ADD_ITEM",
    "REMOVE": "REMOVE_ITEM", "CHANGE_QTY": "CHANGE_QUANTITY", "MODIFY": "MODIFY_ITEM", "NONE": "UNKNOWN_INTENT",
}
FAMILY_OF = {intent: family for family, intent in ENGINE_INTENT.items()}
FAMILY_OF["ASK_INGREDIENTS"] = "INGREDIENTS"
# The earlier sparse model's labelled corpus (intent_examples.json) is training data for the semantic model too.
LEGACY_FAMILY = {"RECOMMEND_FOOD": "RECOMMEND", "ASK_POPULAR": "POPULAR", "ADD_ITEM": "ADD", "REMOVE_ITEM": "REMOVE",
                 "CHANGE_QUANTITY": "CHANGE_QTY", "ASK_PRICE": "PRICE", "ASK_INGREDIENTS": "INGREDIENTS",
                 "ASK_AVAILABILITY": "AVAILABILITY", "COMPARE_DISHES": "COMPARE", "GET_TOTAL": "TOTAL",
                 "VIEW_CART": "CART", "REQUEST_CONFIRMATION": "PLACE_ORDER", "CHECK_ORDER_STATUS": "STATUS",
                 "UNKNOWN_INTENT": "NONE"}


class Encoder:
    """Mean-pooled, L2-normalised sentence embeddings from an ONNX transformer. Loaded lazily, once."""

    def __init__(self, folder, prefix="query: ", threads=1):
        self.folder = Path(folder) if folder else None
        self.prefix = prefix
        self.threads = threads
        self.session = self.tokenizer = None
        self.lock = threading.Lock()
        self.failed = False

    @property
    def installed(self):
        if not self.folder or self.failed:
            return False
        try:
            import onnxruntime  # noqa: F401
            import tokenizers  # noqa: F401
        except ImportError:
            return False
        return (self.folder / "model.onnx").is_file() and (self.folder / "tokenizer.json").is_file()

    def load(self):
        import onnxruntime
        from tokenizers import Tokenizer
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(self.folder / "model.onnx"), options,
                                                    providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(64)
        self.tokenizer.enable_padding()
        self.inputs = {i.name for i in self.session.get_inputs()}

    def encode(self, texts):
        import numpy as np
        with self.lock:
            if self.session is None:
                self.load()
            batch = self.tokenizer.encode_batch([self.prefix + t for t in texts])
            ids = np.array([b.ids for b in batch], dtype=np.int64)
            mask = np.array([b.attention_mask for b in batch], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feed)[0]
        weights = mask[..., None].astype(hidden.dtype)
        pooled = (hidden * weights).sum(1) / np.clip(weights.sum(1), 1e-9, None)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


def semantic_text(normalized, spans):
    """The utterance as the encoder sees it: dish mentions become "dish" (so "two of dish" generalises across the
    menu) but quantities stay words -- "do" is English as often as it is Hindi "two"."""
    for a, b, _ in sorted(spans, reverse=True):
        normalized = f"{normalized[:a]} dish {normalized[b:]}"
    return " ".join(normalized.split())


def exemplars():
    """meaning_examples.json (written for this layer, dish names already "dish") plus the earlier intent corpus with
    its dish names masked exactly as live utterances are."""
    from .seed import ITEMS
    from .understanding import matches, normalize
    corpus = json.loads(Path(__file__).with_name("meaning_examples.json").read_text(encoding="utf-8"))
    rows = [(family, text) for family, texts in corpus.items() for text in texts]
    menu = {key: {"id": key, "aliases": [*names, *aliases.split("|")], "available": True}
            for key, names, aliases, *_ in ITEMS}
    legacy = json.loads(Path(__file__).with_name("intent_examples.json").read_text(encoding="utf-8"))
    for label, texts in legacy.items():
        for text in texts:
            normal = normalize(text)
            hits, ambiguous = matches(normal, menu, False)
            rows.append((LEGACY_FAMILY[label], semantic_text(normal, [*hits, *((a, b, "") for a, b in ambiguous)])))
    return rows


@dataclass
class Meaning:
    family: str | None                  # best family, or None when not confident
    confidence: float                   # best family score (cosine, 0..1)
    margin: float                       # best minus second family
    scores: dict = field(default_factory=dict)
    engine: str = "unavailable"
    latency_ms: float = 0.0
    refined: str = ""

    @property
    def read_only(self):
        return self.family in READ_ONLY

    def describe(self):
        top = sorted(self.scores.items(), key=lambda kv: -kv[1])[:3]
        return {"family": self.family, "confidence": round(self.confidence, 3), "margin": round(self.margin, 3),
                "top": [[k, round(v, 3)] for k, v in top], "engine": self.engine, "latency_ms": self.latency_ms,
                **({"refined": self.refined} if self.refined else {})}


class SemanticModel:
    """Family probabilities from a small softmax classifier over sentence embeddings, trained on the exemplars when
    the model warms up (~0.5 s, deterministic). Chosen over nearest-exemplar voting by 5-fold cross-validation on the
    exemplars only (76 % vs 64 % top-1); the held-out set was never used for that choice. scripts/meaning-eval.py."""

    def __init__(self, folder="", threads=1, minimum=0.4, temperature=10.0, l2=1e-3, epochs=400):
        self.encoder = Encoder(folder, threads=threads)
        self.minimum, self.temperature, self.l2, self.epochs = minimum, temperature, l2, epochs
        self.weights = None
        self.families = sorted(FAMILIES)
        self.lock = threading.Lock()

    @property
    def available(self):
        return self.encoder.installed

    def fit(self, X, y):
        import numpy as np
        W = np.zeros((X.shape[1], len(self.families)))
        bias = np.zeros(len(self.families))
        target = np.eye(len(self.families))[y]
        for _ in range(self.epochs):
            P = self.softmax(X @ W + bias)
            G = (P - target) / len(y)
            W -= 0.5 * (self.temperature * X.T @ G + self.l2 * W)
            bias -= 0.5 * self.temperature * G.sum(0)
        return W, bias

    def softmax(self, Z):
        import numpy as np
        Z = Z * self.temperature
        Z = Z - Z.max(-1, keepdims=True)
        P = np.exp(Z)
        return P / P.sum(-1, keepdims=True)

    def warm(self):
        if not self.available:
            return False
        with self.lock:
            if self.weights is None:
                rows = exemplars()
                try:
                    X = self.encoder.encode([text for _, text in rows]).astype("float64")
                except Exception:  # A broken model must never take the conversation down: fall back to sparse.
                    self.encoder.failed = True
                    return False
                import numpy as np
                self.weights = self.fit(X, np.array([self.families.index(f) for f, _ in rows]))
        return True

    def understand(self, text):
        started = perf_counter()
        if not text or not self.warm():
            return Meaning(None, 0.0, 0.0)
        try:
            vector = self.encoder.encode([text])[0].astype("float64")
        except Exception:
            self.encoder.failed = True
            return Meaning(None, 0.0, 0.0)
        W, bias = self.weights
        probabilities = self.softmax(vector @ W + bias)
        scores = dict(zip(self.families, probabilities.tolist()))
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        (best, score), (_, rival) = ranked[0], ranked[1]
        return Meaning(best if score >= self.minimum else None, score, score - rival, scores, "multilingual-e5-small",
                       round((perf_counter() - started) * 1000, 2))


# Advice needs an evaluation or a request for judgement ("what's *good*", "what *should* I get", "*suggest*"). Without one,
# "anything to eat here?" / "what's cooking today?" asks what there is (MENU), however close the embeddings are.
ADVICE_WORDS = frozenset("""good nice best great tasty yummy delicious famous special speciality specialty popular
    favourite favorite suggest suggestion recommend recommendation recommended should advise advice light heavy filling
    hungry starving spicy mild cheap cheaper budget under worth try healthy sweet decide choose pick prefer
    accha achha acha badhiya बढ़िया अच्छा अच्छी अच्छे सुझाव सलाह खाऊँ खाऊं khaun khau chahiye चाहिए lena halka हल्का
    chennagide chennagi ಚೆನ್ನಾಗಿ ಚೆನ್ನಾಗಿದೆ ಶಿಫಾರಸು ಸಲಹೆ ತಿನ್ನಲಿ hagura ಹಗುರ ಒಳ್ಳೆಯದು olleyadu""".split())
PREFERENCE_KEYS = ("filling", "light", "avoid_spicy", "likes_spicy", "veg", "nonveg", "budget", "cheaper", "popular",
                   "special", "recommend", "enough_food")
ADVICE_PHRASES = ("what would you", "what do you think", "you choose", "your choice", "go with", "most people")


def refine(meaning, text):
    """A deterministic correction on top of the classifier (see ADVICE_WORDS). Changes only RECOMMEND -> MENU."""
    if meaning.family != "RECOMMEND" or not meaning.scores:
        return meaning
    from .understanding import VOCABULARY, has
    padded = f" {text} "
    if set(text.split()) & ADVICE_WORDS or any(f" {p} " in padded for p in ADVICE_PHRASES):
        return meaning
    # A stated preference ("proper full meal", "nothing spicy", "veg only", "under 200") is a request for advice too.
    if any(key in VOCABULARY and has(text, key) for key in PREFERENCE_KEYS):
        return meaning
    if meaning.scores.get("MENU", 0) < 0.02:
        return meaning
    return Meaning("MENU", meaning.scores["MENU"], meaning.margin, meaning.scores, meaning.engine, meaning.latency_ms,
                   refined="no advice cue: RECOMMEND -> MENU")


class SemanticIntentProvider:
    """understanding.IntentProvider backed by the semantic model, with the sparse model as fallback.

    ``predict`` receives the already-masked utterance (dish -> "dish", numbers -> "amount") and returns an engine
    intent. ``last`` keeps the most recent Meaning so diagnostics can say which layer decided."""

    semantic = True

    def __init__(self, model, sparse):
        self.model, self.sparse = model, sparse
        self.local = threading.local()

    @property
    def last(self):
        return getattr(self.local, "meaning", None)

    def predict(self, utterance):
        meaning = refine(self.model.understand(utterance), utterance)
        self.local.meaning = meaning
        if meaning.engine == "unavailable":
            return self.sparse.predict(utterance)
        if meaning.family is None:
            return None
        return ENGINE_INTENT[meaning.family]


_PROVIDERS = {}


def provider_for(folder, sparse, threads=1):
    """One trained model per folder per process (tests create many apps; the exemplars are encoded once)."""
    if not folder:
        return sparse
    key = str(Path(folder).resolve())
    if key not in _PROVIDERS:
        _PROVIDERS[key] = SemanticIntentProvider(SemanticModel(folder, threads), sparse)
    return _PROVIDERS[key]
