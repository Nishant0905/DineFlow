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

FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS model
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
RUN mkdir /models && curl -fSL --retry 3 'https://huggingface.co/ggerganov/whisper.cpp/resolve/fb5ed9369c26eaf08392504d8446da431e0fffb9/ggml-base.bin?download=true' -o /models/ggml-base.bin && echo '60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe  /models/ggml-base.bin' | sha256sum -c -

FROM python:3.12.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATABASE_PATH=/data/dineflow.db FRONTEND_DIST=/app/frontend WHISPER_MODEL_PATH=/models/ggml-base.bin
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* && useradd --uid 10001 --create-home dineflow && install -d -o dineflow -g dineflow /data
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=whisper /build/out/bin/whisper-server /usr/local/bin/whisper-server
COPY --from=model /models /models
COPY --from=frontend /src/dist /app/frontend
COPY backend/app /app/app
USER dineflow
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=4s --start-period=35s --retries=3 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health', timeout=3).close()"]
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","3000","--no-access-log"]
