#!/usr/bin/env python3
"""Run a small reversible Whisper LoRA experiment outside the runtime image."""
import argparse
import json
import random
import resource
import time
from pathlib import Path

import soundfile
import torch
from peft import LoraConfig, get_peft_model
from transformers import WhisperForConditionalGeneration, WhisperProcessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", default="cpu", choices=("cpu", "mps"))
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    manifest = json.loads(args.manifest.read_text())
    torch.manual_seed(config["seed"])
    torch.set_num_threads(3)
    rng = random.Random(config["seed"])
    started = time.perf_counter()
    processor = WhisperProcessor.from_pretrained(config["model"], revision=args.revision)
    model = WhisperForConditionalGeneration.from_pretrained(config["model"], revision=args.revision)
    adapter = get_peft_model(model, LoraConfig(
        r=config["rank"], lora_alpha=config["rank"] * 2,
        target_modules=r"model\.decoder\.layers\.\d+\.encoder_attn\.(q_proj|v_proj)",
    )).to(args.device)
    optimizer = torch.optim.AdamW((p for p in adapter.parameters() if p.requires_grad),
                                  lr=config["learning_rate"])

    def inputs(row):
        samples, rate = soundfile.read(args.manifest.parent / row["audio"], dtype="float32")
        processor.tokenizer.set_prefix_tokens(language=row["language"], task="transcribe")
        labels = processor.tokenizer(row["text"], return_tensors="pt").input_ids[:, 1:]
        features = processor.feature_extractor(samples, sampling_rate=rate, return_tensors="pt")
        return {"input_features": features.input_features.to(args.device), "labels": labels.to(args.device)}

    if any(row.get("benchmark_only") and row["split"] != "test" for row in manifest):
        raise ValueError("Found benchmark audio outside the test split.")
    training = [row for row in manifest if row["split"] == "train"]
    validation = [row for row in manifest if row["split"] == "validation"]
    if not training or not validation:
        raise ValueError("Both training and validation must be present.")

    def validate():
        adapter.eval()
        with torch.inference_mode():
            return sum(float(adapter(**inputs(row)).loss) for row in validation) / len(validation)

    initial_loss = validate()
    updates = []
    for epoch in range(config["epochs"]):
        rng.shuffle(training)
        adapter.train()
        for row in training:
            tick = time.perf_counter()
            optimizer.zero_grad(set_to_none=True)
            loss = adapter(**inputs(row)).loss
            loss.backward()
            optimizer.step()
            updates.append({"epoch": epoch, "language": row["language"], "loss": float(loss.detach()),
                            "seconds": round(time.perf_counter() - tick, 3)})
            print(updates[-1], flush=True)
    final_loss = validate()
    args.output.mkdir(parents=True, exist_ok=False)
    adapter.save_pretrained(args.output / "adapter")
    report = {"base": config["model"], "revision": args.revision, "device": args.device,
              "seed": config["seed"], "validation_initial_loss": initial_loss,
              "validation_final_loss": final_loss, "updates": updates,
              "seconds": round(time.perf_counter() - started, 3),
              "peak_rss_native_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "updates"}))


if __name__ == "__main__":
    main()
