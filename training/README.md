# Reproduce the isolated Whisper pilot

This pipeline runs separately from Compose. It generates a small, reproducible macOS synthetic corpus, validates WAV shape and checks exact transcript, PCM and synthetic voice split duplication. The Hugging Face experiment runs decoder cross-attention LoRA on pretrained multilingual Whisper Base. MPS was used for training and CPU is selectable. No training dependency is shipped to reviewers.

```sh
python3 -m venv /tmp/dineflow-train-env
/tmp/dineflow-train-env/bin/pip install -r training/requirements.txt
DINEFLOW_TRAIN_DIR=$(mktemp -d)
python3 training/scripts/prepare.py training/configs/domain-pilot.json "$DINEFLOW_TRAIN_DIR/audio"
PYTORCH_ENABLE_MPS_FALLBACK=1 /tmp/dineflow-train-env/bin/python training/scripts/pilot.py \
  training/configs/domain-pilot.json "$DINEFLOW_TRAIN_DIR/audio/manifest.json" "$DINEFLOW_TRAIN_DIR/pilot" \
  --device mps --revision e37978b90ca9030d5170a5c07aadb050351a65bb
python3 scripts/voice-eval.py --url http://localhost:3012 --split heldout \
  --fixtures "$DINEFLOW_TRAIN_DIR/heldout" --output "$DINEFLOW_TRAIN_DIR/runtime.json"
PYTORCH_ENABLE_MPS_FALLBACK=1 /tmp/dineflow-train-env/bin/python training/scripts/evaluate.py \
  scripts/eval/commands.json "$DINEFLOW_TRAIN_DIR/heldout" "$DINEFLOW_TRAIN_DIR/pilot/adapter" \
  "$DINEFLOW_TRAIN_DIR/comparison.json" --revision e37978b90ca9030d5170a5c07aadb050351a65bb
```

Use a disposable running application for the fixture-generation command. Weights, WAV files and archives stay outside Git. The [dataset card](../docs/DATASET_CARD.md) documents access and split limits. The [training report](../docs/TRAINING_REPORT.md) records the executed experiment and deployment decision.

To prepare previously acquired data, pass `--local-manifest /path/to/licensed.json` after the normal arguments. Use an array of entries with `audio` relative to the manifest, `split`, `language` (en, hi or kn), stable `speaker` ID, `raw_text`, `provenance` and `license`. Mark official evaluation audio with `benchmark_only: true` and use the test split. Import assumes terms and consent have already been verified. Preparation rejects duplicate PCM, duplicate normalized text and per-source speaker overlap. Near-duplicate audio and corpus lineage still require review.
