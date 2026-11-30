import os
from dataclasses import dataclass
from pathlib import Path


def number(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, default))))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database: Path = Path(os.getenv("DATABASE_PATH", "dineflow.db"))
    frontend: Path = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend/dist"))
    provider: str = os.getenv("STT_PROVIDER", "local")
    binary: str = os.getenv("WHISPER_BINARY", "whisper-server")
    model: Path = Path(os.getenv("WHISPER_MODEL_PATH", "models/ggml-base.bin"))
    port: int = number("WHISPER_PORT", 8178, 1024, 65535)
    indic_models: str = os.getenv("INDIC_MODEL_DIR", "")
    language_diagnostics: bool = os.getenv("WHISPER_LANGUAGE_DIAGNOSTICS", "0") == "1"
    threads: int = number("WHISPER_THREADS", 4, 1, 16)
    max_seconds: int = number("MAX_AUDIO_SECONDS", 30, 3, 60)
    max_mb: int = number("MAX_AUDIO_MB", 10, 1, 20)
    timeout: int = number("STT_TIMEOUT", 60, 10, 180)
    cors_origins: tuple[str, ...] = tuple(origin.strip().rstrip("/") for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip())
