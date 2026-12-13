ARG WHISPER_MODEL_VARIANT=base

FROM --platform=$BUILDPLATFORM node:22.22.0-bookworm-slim AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM debian:bookworm-slim AS whisper
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl cmake g++ make && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl -fSL --retry 3 https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.8.3 -o whisper.tar.gz && echo '870ba21409cdf66697dc4db15ebdb13bc67037d76c7cc63756c81471d8f1731a  whisper.tar.gz' | sha256sum -c - && tar xzf whisper.tar.gz --strip-components=1 && rm whisper.tar.gz
RUN cmake -S . -B out -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DWHISPER_BUILD_TESTS=OFF && cmake --build out --target whisper-server --parallel 4

FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model-base
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
RUN mkdir /models && curl -fSL --retry 3 'https://huggingface.co/ggerganov/whisper.cpp/resolve/fb5ed9369c26eaf08392504d8446da431e0fffb9/ggml-base.bin?download=true' -o /models/ggml-base.bin && echo '60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe  /models/ggml-base.bin' | sha256sum -c -

FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model-small-q5_1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
RUN mkdir /models && curl -fsSL --retry 3 'https://huggingface.co/ggerganov/whisper.cpp/resolve/87cd18b47b941d2f65d09981dad23bb7d0481c77/ggml-small-q5_1.bin?download=true' -o /models/ggml-small-q5_1.bin && echo 'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb  /models/ggml-small-q5_1.bin' | sha256sum -c -

FROM model-${WHISPER_MODEL_VARIANT} AS model

FROM --platform=$BUILDPLATFORM python:3.12.12-slim-bookworm AS model-indic
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY scripts/fetch-indic-models.sh /fetch-indic-models.sh
RUN bash /fetch-indic-models.sh /indic-models

# English neural voice (docs/VOICE_ENGINE.md). PIPER_VOICE: alba (approved default, en_GB, CC BY 4.0), jenny
# (en_GB "Jenny (Dioco)", the alternative) or us (en_US-ljspeech, the earlier voice). One voice per image: a
# consistent voice identity, and no extra 60 MB per unused voice. voice.json carries the phonemizer accent.
FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model-piper
ARG PIPER_VOICE=alba
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl bzip2 && rm -rf /var/lib/apt/lists/*
COPY scripts/fetch-piper-model.sh /fetch-piper-model.sh
RUN bash /fetch-piper-model.sh /piper-model "$PIPER_VOICE"

# Semantic understanding (docs/SEMANTIC_UNDERSTANDING.md): multilingual-e5-small int8 ONNX (MIT), pinned revision.
FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model-meaning
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY scripts/fetch-meaning-model.sh /fetch-meaning-model.sh
RUN bash /fetch-meaning-model.sh /meaning-model

# Consent verification (docs/CONFIRMATION_RELIABILITY.md): NVIDIA NeMo stt_en_conformer_ctc_small (CC-BY-4.0),
# exported by the sherpa-onnx project. Only the int8 model and its token list are kept (~46 MB).
FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model-consent
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl bzip2 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl -fSL --retry 3 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-ctc-en-conformer-small.tar.bz2' -o en.tar.bz2 && echo '83dcb462aece5bef4e8072c267419389f0b8d1f91152d8851765f284ff664caa  en.tar.bz2' | sha256sum -c - && tar xjf en.tar.bz2 --strip-components=1 sherpa-onnx-nemo-ctc-en-conformer-small/model.int8.onnx sherpa-onnx-nemo-ctc-en-conformer-small/tokens.txt && mkdir -p /consent-models/en && mv model.int8.onnx tokens.txt /consent-models/en/

FROM python:3.12.12-slim-bookworm AS runtime-core
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATABASE_PATH=/data/dineflow.db FRONTEND_DIST=/app/frontend WHISPER_MODEL_PATH=/models/ggml-base.bin
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* && useradd --uid 10001 --create-home dineflow && install -d -o dineflow -g dineflow /data
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=whisper /build/out/bin/whisper-server /usr/local/bin/whisper-server
COPY --from=model /models /models
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng && rm -rf /var/lib/apt/lists/*
ARG WHISPER_MODEL_VARIANT
ENV WHISPER_MODEL_PATH=/models/ggml-${WHISPER_MODEL_VARIANT}.bin
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=4s --start-period=35s --retries=3 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health', timeout=3).close()"]
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","3000","--no-access-log"]

FROM runtime-core AS runtime
COPY --from=frontend /src/dist /app/frontend
COPY backend/app /app/app
USER dineflow

FROM runtime-core AS runtime-indic
RUN pip install --no-cache-dir sherpa-onnx==2.0.3 sherpa-onnx-core==2.0.3 onnxruntime==1.23.2 tokenizers==0.23.3 \
    piper_phonemize==1.5.9 -f https://k2-fsa.github.io/icefall/piper_phonemize.html
COPY --from=frontend /src/dist /app/frontend
COPY backend/app /app/app
USER dineflow

FROM runtime-indic AS default
COPY --from=model-indic /indic-models /indic-models
COPY --from=model-piper /piper-model /piper-model
COPY --from=model-consent /consent-models /consent-models
COPY --from=model-meaning /meaning-model /meaning-model
ENV INDIC_MODEL_DIR=/indic-models PIPER_MODEL_DIR=/piper-model CONSENT_MODEL_DIR=/consent-models/en \
    MEANING_MODEL_DIR=/meaning-model
