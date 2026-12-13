"""Research benchmark: a constrained local LLM as DineFlow's optional Stage 3. NOT product code.

Needs its own virtualenv with llama-cpp-python, psutil and backend/requirements.txt (DineFlow itself
never depends on llama.cpp), plus a GGUF model you download yourself, e.g. the Apache-2.0
Qwen/Qwen2.5-1.5B-Instruct-GGUF qwen2.5-1.5b-instruct-q4_k_m.gguf. Results: docs/INTELLIGENCE_LAYER.md.

usage: llm-fallback-bench.py MODEL.gguf [--gpu] [--threads N]
"""
import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import psutil

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
from fastapi.testclient import TestClient  # noqa: E402
from llama_cpp import Llama, LlamaGrammar  # noqa: E402

from app.config import Settings  # noqa: E402
from app.fallback import schema  # noqa: E402
from app.main import create_app  # noqa: E402

SYSTEM = """You convert a restaurant customer's words into cart edits for DineFlow, a voice waiter.
Customers may speak English, Hindi, Kannada or a mix. Reply only with JSON.
Use kind "order_change" ONLY if the customer is clearly asking, right now, to add, remove, change the
quantity of, or change the preparation of dishes in their own order. Use kind "other" with no actions for
questions, opinions, compliments, things other people like, past events, negations such as "don't add",
maybe/later, and anything not about this order.
ops: add (new dishes), remove (quantity null = remove all of it), set (final quantity), modify (change
the preparation of dishes already in the cart). "it/that/them" refer to the dishes in focus.
Only use item ids from the menu. Preparations allowed per dish are listed; "" means plain."""


class LlamaProvider:
    def __init__(self, path, gpu, threads):
        self.model = Llama(model_path=path, n_ctx=2048, n_threads=threads, n_gpu_layers=-1 if gpu else 0,
                           verbose=False, seed=0)
        self.grammar = None
        self.calls = []

    def propose(self, utterance, language, items, lines, focus):
        if self.grammar is None:
            self.grammar = LlamaGrammar.from_json_schema(json.dumps(schema(items)), verbose=False)
        menu = "\n".join(f'{k}: {i["names"]["en-IN"]} / {i["names"]["hi-IN"]} / {i["names"]["kn-IN"]}'
                         + (f' [preparations: {", ".join(i["customizations"])}]' if i["customizations"] else "")
                         for k, i in items.items() if i["available"])
        cart = ", ".join(f'{l["quantity"]} {l["item_id"]}{" (" + l["instruction"] + ")" if l["instruction"] else ""}'
                         for l in lines) or "empty"
        user = f"Menu:\n{menu}\n\nCart: {cart}\nIn focus: {', '.join(focus) or 'none'}\nCustomer: {utterance}"
        start = time.perf_counter()
        out = self.model.create_chat_completion(
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            grammar=self.grammar, temperature=0, max_tokens=160)
        self.calls.append((time.perf_counter() - start) * 1000)
        return json.loads(out["choices"][0]["message"]["content"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model")
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--threads", type=int, default=4)
    o = p.parse_args()
    process = psutil.Process(os.getpid())
    rss0 = process.memory_info().rss
    t0 = time.perf_counter()
    provider = LlamaProvider(o.model, o.gpu, o.threads)
    load_s = time.perf_counter() - t0
    rss_loaded = process.memory_info().rss
    import importlib.util
    spec = importlib.util.spec_from_file_location("deval", str(ROOT / "scripts/dialogue-eval.py"))
    deval = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deval)
    sem = json.loads((ROOT / "scripts/eval/semantic-heldout.json").read_text())
    negatives = [(loc, u) for loc, cases in sem.items() for intent, u, *_ in cases if intent == "UNKNOWN_INTENT"]
    results = {}
    for name, cases_path in [("v1", deval.CASES), ("v2", Path(deval.CASES).with_name("dialogue-heldout-v2.json"))]:
        if not cases_path.exists():
            continue
        with TemporaryDirectory() as tmp:
            settings = replace(Settings(), database=Path(tmp) / "e.db", frontend=Path(tmp) / "d", provider="disabled")
            with TestClient(create_app(settings, fallback_provider=provider)) as client:
                rows = deval.run(client, json.loads(Path(cases_path).read_text()))
        results[name] = {"summary": deval.report(rows),
                         "stage3_accepted": sum(r["stage"] == "llm_fallback" for r in rows),
                         "rows": rows}
    with TemporaryDirectory() as tmp:
        settings = replace(Settings(), database=Path(tmp) / "n.db", frontend=Path(tmp) / "d", provider="disabled")
        with TestClient(create_app(settings, fallback_provider=provider)) as client:
            false_changes = []
            for loc, text in negatives:
                sid = client.post("/api/v1/sessions", json={"table_number": 3}).json()["session_id"]
                client.post("/api/v1/conversations/message", json={"session_id": sid, "text": "Add a masala chai", "language": loc})
                r = client.post("/api/v1/conversations/message", json={"session_id": sid, "text": text, "language": loc}).json()
                if [(l["item_id"], l["quantity"]) for l in r["cart"]["items"]] != [("masala-chai", 1)] or r["order"]:
                    false_changes.append((loc, text, [(l["item_id"], l["quantity"]) for l in r["cart"]["items"]]))
    calls = provider.calls
    report = {"model": Path(o.model).name, "gpu": o.gpu, "threads": o.threads, "load_s": round(load_s, 2),
              "rss_before_mb": rss0 // 2**20, "rss_loaded_mb": rss_loaded // 2**20,
              "rss_peak_mb": process.memory_info().rss // 2**20,
              "calls": len(calls), "median_ms": round(statistics.median(calls), 1) if calls else None,
              "p95_ms": round(sorted(calls)[int(len(calls) * .95)], 1) if calls else None,
              "negatives": len(negatives), "false_changes": false_changes,
              "eval": {k: {"summary": v["summary"], "stage3_accepted": v["stage3_accepted"]} for k, v in results.items()}}
    print(json.dumps(report, indent=1, ensure_ascii=False))
    out = Path.cwd() / f"bench-{Path(o.model).stem}-{'gpu' if o.gpu else 'cpu'}.json"
    out.write_text(json.dumps({**report, "rows": {k: v["rows"] for k, v in results.items()}}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
