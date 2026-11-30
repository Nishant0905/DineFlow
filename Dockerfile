ARG WHISPER_MODEL_VARIANT=base
ARG DINEFLOW_RUNTIME_BASE=runtime-indic-bundled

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
HEALTHCHECK --interval=10s --timeout=4s --start-period=35s --retries=3 CMD ["python","-c","import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '3000') + '/health', timeout=3).close()"]
CMD ["sh","-c","exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-3000} --no-access-log"]

FROM runtime-core AS runtime
COPY --from=frontend /src/dist /app/frontend
COPY backend/app /app/app
USER dineflow

FROM runtime-core AS runtime-indic
RUN pip install --no-cache-dir sherpa-onnx==2.0.3 sherpa-onnx-core==2.0.3
COPY --from=frontend /src/dist /app/frontend
COPY backend/app /app/app
USER dineflow

FROM runtime-indic AS runtime-indic-bundled
COPY --from=model-indic /indic-models /indic-models
ENV INDIC_MODEL_DIR=/indic-models

FROM ${DINEFLOW_RUNTIME_BASE} AS default
