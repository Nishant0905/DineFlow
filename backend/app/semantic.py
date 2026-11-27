"""Local intent retrieval over labelled utterances with a replaceable provider interface."""
import json
import math
from collections import Counter
from pathlib import Path
from typing import Protocol


class IntentProvider(Protocol):
    def predict(self, utterance: str) -> str | None: ...


def features(text):
    words = text.split()
    result = Counter({f"word:{word}": 2 for word in words if word not in {"dish", "amount"}})
    result.update(f"pair:{a} {b}" for a, b in zip(words, words[1:]))
    for word in words:
        if word in {"dish", "amount"}:
            continue
        padded = f"^{word}$"
        for length in (2, 3, 4):
            result.update(padded[i:i + length] for i in range(len(padded) - length + 1))
    return result


def examples(normalize):
    corpus = json.loads(Path(__file__).with_name("intent_examples.json").read_text(encoding="utf-8"))
    return [(label, normalize(utterance)) for label, phrases in corpus.items() for utterance in phrases]


class SparseIntentModel:
    def __init__(self, normalize):
        rows = [(label, features(phrase)) for label, phrase in examples(normalize)]
        counts = Counter(key for _, row in rows for key in row)
        self.idf = {key: 1 + math.log((len(rows) + 1) / (n + 1)) for key, n in counts.items()}
        self.rows = [(label, self.vector(row)) for label, row in rows]

    def vector(self, counts):
        weights = {key: math.sqrt(count) * self.idf[key] for key, count in counts.items() if key in self.idf}
        length = math.sqrt(sum(weight ** 2 for weight in weights.values())) or 1
        return {key: weight / length for key, weight in weights.items()}

    def scores(self, utterance):
        query = self.vector(features(utterance))
        scores = {}
        for label, reference in self.rows:
            similarity = sum(weight * query.get(key, 0) for key, weight in reference.items())
            scores[label] = max(similarity, scores.get(label, 0))
        return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)

    def predict(self, utterance):
        (label, score), (_, rival) = self.scores(utterance)[:2]
        minimum, margin = (.44, .09) if label in {"ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY"} else (.31, .055)
        if score >= minimum and score - rival >= margin:
            return label
        return None
