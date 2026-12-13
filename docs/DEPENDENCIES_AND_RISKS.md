# Dependencies and risks

| Dependency | Purpose and runtime cost | Setup and availability | Platforms and failure | Alternative |
| --- | --- | --- | --- | --- |
| whisper.cpp and public multilingual base | CPU inference and resident model memory. There are no per-request AI API fees. Hardware, power and hosting still cost money. | During build, download tagged source and the approximately 148 MB public model. Verify both checksums. | Native build targets Linux ARM64 and AMD64. A failed speech worker leaves the UI and text commands available. | Optional browser recognition or a future local quality-tuned model |
| FFmpeg | Convert supported browser formats to 16 kHz mono PCM. CPU and temporary storage per request. | Debian runtime package downloaded during build. | Linux ARM64 and AMD64 packages. Invalid media produces a recoverable error. | A smaller build of FFmpeg limited to the supported demuxers |
| MediaDevices and MediaRecorder | Capture browser microphone audio. Uses device microphone and browser encoding. | Modern browser, secure context and OS/browser microphone permission. | Browser support and output container vary. Denial or missing support shows text fallback. | Browser speech opt-in where supported |
| Speech Synthesis API | Read assistant replies using a locale-matched local voice. Runs on the client. | Install the regional device voice if needed. Browser voice availability can vary even with OS voices installed. | Visible text, replay and mute remain available. | Read the response or use a screen reader |
| Browser speech service | Optional speech recognition. May use vendor compute and the internet under the browser vendor’s terms. | Browser support and per-session opt-in. No application credentials. | Language coverage and score reporting vary. Errors leave local speech and text available. | Default local Whisper |
| SQLite | Relational state with transaction and disk costs. | Named Docker volume or a writable host database path. | Cross-architecture. App startup fails if the storage path is unwritable. | Back up the volume or move to a managed database for a larger pilot |
| FastAPI and Uvicorn | Serve API and SPA. CPU and memory on host/container. | Pinned Python dependencies downloaded at build time. | Python 3.12 on both target Linux architectures. Health distinguishes app readiness from speech readiness. | Any compatible ASGI server |
| React, Vite and Tailwind | Browser UI with a build-time asset pipeline. Client rendering costs. | npm dependencies and lockfile during build. No remote assets in ordering. | Modern JavaScript browsers on mobile and desktop. | Use the text input when voice is unavailable |
| Docker and Compose | Package tools and persist the database. On Mac, adds a Linux VM. | Docker Hub base images, dependency registries and first-build internet access. | Native Linux ARM64 and AMD64 images. Docker Desktop must be running on Mac. | Host Python, Node, FFmpeg and a local Whisper build |

A quiet synthetic speech sample is easier than a busy dining room. Regional accents and code-mixing change recognition quality. CPU inference takes longer with long recordings or limited threads. Browser voices and audio formats depend on the OS and browser. No formal accessibility audit, scale test or measured restaurant speech benchmark has been conducted.

The demo binds the host port to loopback. Real restaurant use needs staff authentication, transport encryption, authorization around order data, resource controls, retention policies and a process for reporting menu and allergy errors. No external provider key is used by the app. Swagger’s interactive assets use a CDN and the OpenAPI JSON remains local.

## Regional recognition alternatives evaluated

| Option | Availability, licensing and deployment | Decision |
| --- | --- | --- |
| Whisper base / small Q5_1 | Public MIT model artifacts and whisper.cpp. No API charges or credentials. CPU and memory measured locally. [Upstream weights](https://huggingface.co/ggerganov/whisper.cpp) | Base remained the default. Small is configurable for experiments. |
| AI4Bharat official IndicConformer | Official 600M checkpoint lists Hindi and Kannada and uses MIT licensing. The Hugging Face repository is gated and its official model card uses a custom loader. Separate one-language checkpoints also exist. Direct official inference and code-mix accuracy remain unverified here. [Official checkpoint](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) | Evaluated a pinned public ONNX export. |
| IndicConformer regional ONNX exports | The public export repository metadata is Apache-2.0 and attributes the upstream Hindi/Kannada checkpoints to AI4Bharat under MIT. CTC exports select a native-script vocabulary. Embedded English may be rendered phonetically or lost. About 198 MB per model and one CPU runtime. The ARM64 optional stack used about 805 MiB after both models were loaded. [Export repository](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/tree/9721eb71eea141fae0982cfcdb9dd2e3d4953c4a) | Packaged at build time in the default image. Missing assets or a load failure revert to Whisper. Final regional voice consent requires corroboration from Whisper. |
| Sarvam Saaras v4 | Hosted keyed API with Hindi and Kannada support, code-mixed and transliterated output modes, and keyterm prompting. Published pay-as-you-go speech pricing was ₹0.49 per minute on the evaluation date. No local runtime was established for this API. It would send audio to the vendor. [API documentation](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/overview) · [Pricing](https://www.sarvam.ai/api-pricing) | Researched only. No vendor calls, credentials or commercial runtime added. |

The staff dashboard remains on host loopback. Production distribution requires authentication, authorization and a data-handling review before exposing any staff endpoints.

## Release dependency versions and cost

| Dependency | Current version or source | Setup, license and cost |
|---|---|---|
| API | FastAPI 0.128.0, Uvicorn 0.40.0, Pydantic 2.12.5, HTTPX 0.28.1 | Framework and validation packages from the pinned Python requirements. FastAPI/Pydantic use MIT, Uvicorn/HTTPX use BSD-3-Clause. Keyless API after build. |
| Persistence | SQLite 3.40.1 in the Python 3.12.12 image | Public-domain SQLite. Disk, backup and host costs apply. |
| Browser UI | React 19.2.1, React Router 7.18.7, Vite 7.3.8, Tailwind 4.1.17 | MIT packages installed from the npm lockfile at build time. Browser GPU or memory pressure can affect responsiveness. |
| Audio utilities | Debian Bookworm FFmpeg 5.1.9 and eSpeak NG 1.51 | Compile/runtime licenses follow the packages shipped by Debian, including GPL components. Model-free WAV synthesis works locally. Intelligibility depends on language and playback device. |
| Regional speech | sherpa-onnx and sherpa-onnx-core 2.0.3 | Optional runtime plus mounted public ONNX weights. Cold loading adds time and retained models use RAM. No per-request service charges. |
| Natural voice (English) | sherpa-onnx 2.0.3 (shared with regional speech), piper_phonemize 1.5.9, Piper `en_US-ljspeech-medium` voice | MIT phonemizer from the k2-fsa wheel index, Apache-2.0 synthesis runtime, public-domain (LJSpeech) voice weights. Checksum-pinned, baked into the default image. No commercially-licensed small local neural voice was found for Hindi or Kannada; both stay on eSpeak NG. [Benchmark and licensing research](TTS_BENCHMARK.md) |
| Training only | PyTorch 2.7.1, Transformers 4.52.4 and PEFT 0.15.2 | Separate host environment, public checkpoint and local computation. No deployment changes. |

[Exact dependency pins](../backend/requirements.txt) · [Frontend package versions](../frontend/package.json) · [Release measurements](PERFORMANCE.md)
