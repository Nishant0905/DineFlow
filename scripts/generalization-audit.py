"""Natural-language generalization audit (Round 4).

Measures, from the code itself, how much of DineFlow's understanding depends on exact phrases, keywords, regular
expressions, semantic examples (E5) and the hosted model -- and checks that evaluation sentences are not leaked into
production vocabulary, semantic reference examples or prompts. With --results, attributes every scored turn of an
evaluation run to the stage that decided it.

    .venv/bin/python scripts/generalization-audit.py [--results conv.json ...]
"""
import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import language as L  # noqa: E402
from app import multilingual as X  # noqa: E402
from app.understanding import VOCABULARY, normalize  # noqa: E402

# Phrase lists that guard transactions, consent and safety stay deterministic on purpose.
SAFETY_KEYS = {"confirm", "cancel", "cancel_order", "call_staff", "clear", "negated_add", "keep_rest", "remove",
               "not_now", "status"}


def phrase_inventory():
    safety, interpretation = Counter(), Counter()
    for key, phrases in VOCABULARY.items():
        (safety if key in SAFETY_KEYS else interpretation)[key] = len(phrases)
    return safety, interpretation


def regex_sites():
    sites = Counter()
    for path in (ROOT / "backend" / "app").glob("*.py"):
        sites[path.name] = len(re.findall(r"\bre\.(?:compile|search|match|sub|finditer|findall|fullmatch|split)\(",
                                          path.read_text(encoding="utf-8")))
    return {k: v for k, v in sites.items() if v}


def examples():
    meaning = json.loads((ROOT / "backend/app/meaning_examples.json").read_text(encoding="utf-8"))
    legacy = json.loads((ROOT / "backend/app/intent_examples.json").read_text(encoding="utf-8"))
    flat = lambda corpus: [s for v in corpus.values() for s in (v if isinstance(v, list) else
                                                                 [x for xs in v.values() for x in xs])]
    return flat(meaning), flat(legacy)


def module_constants(names=("multilingual.py", "substitution.py", "dialogue.py", "recommend.py", "meaning.py",
                            "understanding.py", "spoken.py")):
    """Count literal strings inside module-level UPPER_CASE constants (word lists / phrase lists)."""
    counts = {}
    for name in names:
        tree = ast.parse((ROOT / "backend/app" / name).read_text(encoding="utf-8"))
        total = 0
        for node in tree.body:
            targets = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets = [node.target.id]
            if not any(t.isupper() for t in targets):
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    total += max(1, len(sub.value.split())) if "\n" in sub.value else 1
        counts[name] = total
    return counts


def eval_sentences():
    found = {}
    for path in sorted((ROOT / "scripts/eval").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        texts = []

        def walk(value):
            if isinstance(value, list) and value and isinstance(value[0], str) and len(value) >= 2:
                if not re.fullmatch(r"[A-Za-z_]+", value[0]) or " " in value[0]:  # Skip labels ("ADD", "remove").
                    texts.append(value[0])
            elif isinstance(value, list):
                for v in value:
                    walk(v)
            elif isinstance(value, dict):
                for field in ("text", "utterance", "transcript"):
                    if isinstance(value.get(field), str):
                        texts.append(value[field])
                for k, v in value.items():
                    if not k.startswith("_"):
                        walk(v)
        walk(data)
        found[path.name] = texts
    return found


def leakage(sentences):
    """An evaluation sentence that also appears (normalized) as a phrase, a semantic example or inside the prompt is
    not 'unseen'."""
    from app.intelligence import SYSTEM, PHRASE_SYSTEM
    meaning, legacy = examples()
    corpus = {normalize(s) for s in meaning + legacy}
    phrases = {normalize(p) for ps in VOCABULARY.values() for p in ps}
    prompt = normalize(SYSTEM + PHRASE_SYSTEM)
    report = {}
    for name, texts in sentences.items():
        hits = [t for t in texts if normalize(t) and (normalize(t) in corpus or normalize(t) in phrases
                                                      or (len(normalize(t)) > 12 and normalize(t) in prompt))]
        report[name] = {"sentences": len(texts), "leaked": hits}
    return report


def attribute(paths):
    stages = Counter()
    for path in paths:
        for case in json.loads(Path(path).read_text(encoding="utf-8")):
            for turn in case.get("turns", []):
                if not turn.get("scored", True):
                    continue
                advisory = turn.get("advisory") or {}
                meaning = turn.get("meaning") or {}
                if advisory.get("model_first") and advisory.get("outcome"):
                    stage = "hosted model (verified)"
                elif advisory.get("outcome"):
                    stage = "hosted model advisory"
                elif turn.get("stage") == "dialogue_planner":
                    stage = "rule planner (phrases/regex)"
                elif meaning.get("family") and meaning.get("layer") == "semantic":
                    stage = "semantic E5 + grounding"
                else:
                    stage = f"grounded parser ({turn.get('stage')})"
                stages[stage] += 1
    return stages


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", nargs="*", default=[])
    opts = parser.parse_args()
    safety, interpretation = phrase_inventory()
    meaning, legacy = examples()
    out = {
        "phrase_lists": {"safety_and_transaction": sum(safety.values()),
                         "interpretation": sum(interpretation.values()),
                         "keys": {"safety": dict(safety), "interpretation": dict(interpretation)}},
        "word_list_literals_by_module": module_constants(),
        "regex_call_sites": regex_sites(),
        "semantic_reference_examples": {"meaning_examples.json": len(meaning), "intent_examples.json": len(legacy)},
        "reply_templates": {"messages": len(L.MESSAGES), "languages_written": 3},
        "multilingual_lexicon": {"dish_names": sum(len(v) for v in X.DISH_NAMES.values()),
                                 "number_words": sum(len(v.split()) for v in X.NUMBER_WORDS.values()),
                                 "negators": len(X.NEGATORS)},
        "evaluation_leakage": leakage(eval_sentences()),
    }
    if opts.results:
        out["decided_by"] = dict(attribute(opts.results))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
