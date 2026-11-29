# Third-party notices

This repository contains DineFlow source, documentation, screenshots of the fictional demo restaurant and synthetic evaluation data. The DineFlow project has no designated open-source license. Third-party components retain their own licenses.

## Browser and API packages

| Component | License and attribution |
| --- | --- |
| React, React DOM and Scheduler | MIT, Meta Platforms and affiliates. [React license](https://github.com/facebook/react/blob/v19.2.1/LICENSE) |
| React Router and React Router DOM | MIT, Remix Software and contributors. [React Router license](https://github.com/remix-run/react-router/blob/react-router%407.18.7/LICENSE.md) |
| Lucide icons | ISC, Lucide Contributors, with portions derived from Cole Bemis’s MIT-licensed Feather. [Lucide license](https://github.com/lucide-icons/lucide/blob/0.555.0/LICENSE) |
| Vite and Tailwind CSS | MIT. [Vite license](https://github.com/vitejs/vite/blob/v7.3.8/LICENSE) · [Tailwind CSS license](https://github.com/tailwindlabs/tailwindcss/blob/v4.1.17/LICENSE) |
| TypeScript and Playwright | Apache-2.0. [TypeScript license](https://github.com/microsoft/TypeScript/blob/v5.9.3/LICENSE.txt) · [Playwright license](https://github.com/microsoft/playwright/blob/v1.57.0/LICENSE) |
| Python API dependencies | MIT, BSD-3-Clause, Apache-2.0, MPL-2.0 and PSF-2.0. Installed distributions retain their upstream metadata and notices. [Python dependency pins](../backend/requirements.txt) |
| SQLite | Public domain. [SQLite copyright and license](https://sqlite.org/copyright.html) |

The npm lockfile records license identifiers for the build-time dependency tree. The production browser bundle includes package notices in `/assets/third-party-licenses.txt`. [npm lockfile](../frontend/package-lock.json) · [Browser notices](../frontend/public/assets/third-party-licenses.txt)

## Local speech and container components

- **Whisper Base and optional Small Q5_1 weights.** OpenAI Whisper is MIT-licensed. The build downloads and verifies the pinned GGML distributions by Georgi Gerganov. [OpenAI Whisper](https://github.com/openai/whisper#license) · [GGML weights](https://huggingface.co/ggerganov/whisper.cpp)
- **whisper.cpp v1.8.3.** MIT, Georgi Gerganov and contributors. The build fetches the exact source tag and checks its checksum. [whisper.cpp license](https://github.com/ggml-org/whisper.cpp/blob/v1.8.3/LICENSE)
- **Hindi and Kannada IndicConformer ONNX artifacts.** AI4Bharat, IIT Madras, trained the MIT-licensed checkpoints. Paris Mita Global Solutions repackaged them as quantized ONNX models and publishes the export repository under Apache-2.0. Its model card identifies the two regional models and their shared vocabulary as originating from the MIT-licensed AI4Bharat checkpoints. Only those artifacts are fetched and checksum-verified. [Pinned export credit and license](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/blob/9721eb71eea141fae0982cfcdb9dd2e3d4953c4a/README.md#credit-and-license) · [AI4Bharat project](https://github.com/AI4Bharat/IndicConformerASR)
- **sherpa-onnx and sherpa-onnx-core 2.0.3.** Apache-2.0, k2-fsa and contributors. [sherpa-onnx license](https://github.com/k2-fsa/sherpa-onnx/blob/master/LICENSE)
- **Debian FFmpeg and eSpeak NG.** Debian ships FFmpeg with GPL components and eSpeak NG under GPL-3.0-or-later. Debian’s package copyright notices record the distribution terms and component exceptions. [FFmpeg Debian sources](https://sources.debian.org/src/ffmpeg/) · [eSpeak NG Debian sources](https://sources.debian.org/src/espeak-ng/)
- **Container base images.** The Dockerfile uses official Debian, Python and Node.js images. The resulting application image builds locally from the source and upstream packages. [Debian](https://hub.docker.com/_/debian) · [Python](https://hub.docker.com/_/python) · [Node.js](https://hub.docker.com/_/node)

## Development and training tools

The optional training environment uses PyTorch and SoundFile under BSD-3-Clause, and Transformers and PEFT under Apache-2.0. The prototype image excludes the training environment and trained adapters. [PyTorch license](https://github.com/pytorch/pytorch/blob/v2.7.1/LICENSE) · [SoundFile license](https://github.com/bastibe/python-soundfile/blob/0.13.1/LICENSE) · [Transformers license](https://github.com/huggingface/transformers/blob/v4.52.4/LICENSE) · [PEFT license](https://github.com/huggingface/peft/blob/v0.15.2/LICENSE)

## Evaluation datasets

The tracked prompt sets are project-authored test commands. Synthetic macOS speech was generated locally for evaluation and is excluded from Git. CoSHE-500 by Trelis, sourced from Soket Labs CoSHE, is CC BY-NC 4.0. The evaluation streamed five examples for noncommercial testing and retained numeric evaluation results. The repository contains no CoSHE audio or transcripts. The dataset card records the sources and terms considered for other research datasets. [CoSHE-500 dataset](https://huggingface.co/datasets/Trelis/CoSHE-500) · [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) · [DineFlow dataset card](DATASET_CARD.md)

## Visual assets

The masala dosa hero is original image-generation output created for this publication. The release screenshots were captured from DineFlow with fictional menu and order data.
