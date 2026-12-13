import os
from dataclasses import dataclass, field
from pathlib import Path


def number(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, default))))
    except ValueError:
        return default


# Operating profiles (docs/DEPLOYMENT_PROFILES.md). Nothing external is used unless a profile or a provider variable
# says so explicitly: an API key on its own activates nothing.
PROFILES = {
    #             speech      voices   intelligence  Saaras mode
    "local":    ("local",    "local", "off",        "transcribe"),
    "balanced": ("hybrid",   "local", "selective",  "codemix"),
    "enhanced": ("sarvam",   "sarvam", "enhanced",  "codemix"),
}
PROFILE = os.getenv("DINEFLOW_PROFILE", "local").strip().lower()
if PROFILE not in PROFILES:
    PROFILE = "local"


def profile_default(name, index):
    """An explicit variable wins; otherwise the profile's choice."""
    return os.getenv(name) or PROFILES[PROFILE][index]


@dataclass(frozen=True)
class Settings:
    database: Path = Path(os.getenv("DATABASE_PATH", "dineflow.db"))
    frontend: Path = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend/dist"))
    # "local" (default, keyless), "hybrid" (local first; Sarvam only when local cannot produce a usable transcript)
    # or "sarvam" (Sarvam first; local fallback). Cloud modes need SARVAM_API_KEY. docs/SARVAM.md.
    profile: str = PROFILE
    provider: str = profile_default("STT_PROVIDER", 0)
    # Server-side only. Never logged, never in diagnostics or capability responses (repr=False keeps it out of reprs).
    sarvam_key: str = field(default=os.getenv("SARVAM_API_KEY", "").strip(), repr=False)
    sarvam_base_url: str = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai")
    sarvam_stt_model: str = os.getenv("SARVAM_STT_MODEL") or "saaras:v4"
    # Saaras output style: "transcribe" writes everything in the detected language's script; "codemix" keeps English
    # words in Latin script ("1 filter coffee remove कर दो"), which DineFlow's vocabulary matches. docs/SARVAM.md.
    sarvam_stt_mode: str = profile_default("SARVAM_STT_MODE", 3)
    # Sarvam Conversations as an *advisory* interpreter (intelligence.py): "off", "selective" (only when local
    # understanding is uncertain) or "enhanced" (also complex requests and cloud-assisted languages).
    intelligence: str = profile_default("INTELLIGENCE_PROVIDER", 2)
    sarvam_chat_model: str = os.getenv("SARVAM_CHAT_MODEL") or "sarvam-105b-conversations"
    # Enhanced profile: reword routine replies naturally from verified facts (intelligence.Advisor.localize).
    natural_replies: bool = (os.getenv("SARVAM_NATURAL_REPLIES") or ("1" if PROFILE == "enhanced" else "0")) == "1"
    sarvam_chat_timeout: float = float(number("SARVAM_CHAT_TIMEOUT_MS", 4000, 500, 15000)) / 1000
    # Languages offered to customers (languages.py). An administrator can change this per restaurant later.
    languages: str = os.getenv("DINEFLOW_LANGUAGES") or "en-IN,hi-IN,kn-IN"
    # Optional Sarvam Bulbul voices for Hindi and Kannada replies ("local" keeps Piper/eSpeak). English stays local.
    tts_provider: str = profile_default("TTS_PROVIDER", 1)
    # Regional voice: bulbul:v3 (speaker "shubh") in every profile, chosen by the owner's listening test (Round 4).
    # bulbul:v4-flash only when named here explicitly; there is no automatic switch to it. An empty value
    # (docker-compose.sarvam.yml passes unset overrides as "") means the default. sarvam.tts_voice validates both.
    sarvam_tts_model: str = os.getenv("SARVAM_TTS_MODEL") or "bulbul:v3"
    sarvam_tts_speaker: str = os.getenv("SARVAM_TTS_SPEAKER", "")
    # English voice when TTS_PROVIDER=sarvam: "bulbul" (default; the same Bulbul v3 speaker as the regional languages,
    # sent as en-IN) or "alba" (the local Piper voice, no cloud call for English). The keyless local profile always
    # uses the local voice; Bulbul failures fall back to it too. docs/SARVAM.md, "English voice".
    sarvam_english_voice: str = os.getenv("SARVAM_ENGLISH_VOICE", "")
    # Spend ceiling per calendar month in rupees (estimated from list prices; ₹200 by default for the
    # hackathon demonstration). When reached, the local providers are used and nothing more is sent.
    sarvam_budget_rupees: int = number("SARVAM_MONTHLY_BUDGET_RUPEES", 200, 0, 100_000)
    sarvam_timeout: int = number("SARVAM_TIMEOUT", 8, 2, 30)
    binary: str = os.getenv("WHISPER_BINARY", "whisper-server")
    model: Path = Path(os.getenv("WHISPER_MODEL_PATH", "models/ggml-base.bin"))
    port: int = number("WHISPER_PORT", 8178, 1024, 65535)
    indic_models: str = os.getenv("INDIC_MODEL_DIR", "")
    piper_model: str = os.getenv("PIPER_MODEL_DIR", "")
    # Semantic understanding (docs/SEMANTIC_UNDERSTANDING.md): folder with model.onnx + tokenizer.json of the
    # multilingual sentence encoder. Empty: the earlier sparse n-gram intent model.
    meaning_model: str = os.getenv("MEANING_MODEL_DIR", "")
    # Rehearsal only: pretend it is this restaurant-local time ("10:00") or instant (ISO-8601 with offset). Ignored
    # when DINEFLOW_ENV=production. See docs/RECOMMENDATIONS.md.
    clock_override: str = os.getenv("DINEFLOW_CLOCK_OVERRIDE", "")
    # Optional override of the accent PIPER_MODEL_DIR's acoustic model was trained on ("en-us", "en-gb-x-rp").
    # Empty: use the folder's voice.json (written by scripts/fetch-piper-model.sh), else "en-us". docs/VOICE_ENGINE.md.
    piper_locale: str = os.getenv("PIPER_PHONEMIZE_LOCALE", "")
    language_diagnostics: bool = os.getenv("WHISPER_LANGUAGE_DIAGNOSTICS", "0") == "1"
    threads: int = number("WHISPER_THREADS", 4, 1, 16)
    max_seconds: int = number("MAX_AUDIO_SECONDS", 30, 3, 60)
    max_mb: int = number("MAX_AUDIO_MB", 10, 1, 20)
    timeout: int = number("STT_TIMEOUT", 60, 10, 180)
    # Optional. When set, device-management endpoints require "Authorization: Bearer <STAFF_TOKEN>".
    # Unset keeps the keyless demo working; see docs/DEVICE_MODE.md for what is and isn't protected.
    staff_token: str = os.getenv("STAFF_TOKEN", "")
    # Dedicated consent verification (docs/CONFIRMATION_RELIABILITY.md). CONSENT_MODEL_DIR holds the small English
    # CTC model; Hindi and Kannada reuse INDIC_MODEL_DIR. "all" verifies a confirmation against every available
    # language's model (code-mixed "yes, confirm" in a Hindi session); "session" only the routed language.
    consent_models: str = os.getenv("CONSENT_MODEL_DIR", "")
    consent_scope: str = os.getenv("CONSENT_SCOPE", "all") if os.getenv("CONSENT_SCOPE", "all") in {"all", "session"} else "all"
    # Staff accounts (docs/SECURITY.md). Demo accounts with published passwords exist only when
    # DINEFLOW_DEMO_STAFF=1, and never when DINEFLOW_ENV=production.
    demo_staff: bool = os.getenv("DINEFLOW_DEMO_STAFF", "0") == "1"
    production: bool = os.getenv("DINEFLOW_ENV", "").lower() == "production"
    # Intelligence Inspector (docs/INTELLIGENCE_INSPECTOR.md): per-turn execution records for an administrator screen
    # (/inspect). Off by default; docker-compose.demo.yml turns it on. Never enabled when DINEFLOW_ENV=production.
    inspector: bool = os.getenv("DINEFLOW_INSPECTOR", "0") == "1"
    # Secure (HTTPS-only) staff cookie: on by default in production, off for plain-HTTP local use.
    secure_cookies: bool = os.getenv("DINEFLOW_SECURE_COOKIES", "1" if os.getenv("DINEFLOW_ENV", "").lower()
                                     == "production" else "0") == "1"
    # A customer session (and its orders) is reachable for this long after it was opened.
    session_hours: int = number("CUSTOMER_SESSION_HOURS", 12, 1, 168)
    # What verified spoken consent does (docs/CONFIRMATION_RELIABILITY.md). "hold": the order waits
    # DISPATCH_HOLD_SECONDS (0 = immediately) before the kitchen sees it, and can be stopped with a button;
    # "button": spoken consent never places an order by itself and the customer is asked for the deliberate
    # button confirmation. CONSENT_OVERLAP_CHECK=0 disables the one-voice check (evaluation only).
    # Default "button": spoken-only dispatch did not pass the held-out overlapping-speaker gate (1 of 338
    # unauthorized; zero required). Anything unrecognized also means "button".
    #
    # SPOKEN_CONFIRMATION=spoken (alias "demo") is the explicit, named switch for voice-only ordering in controlled
    # demonstrations; it is the same verified path as SPOKEN_DISPATCH=hold (consent verifier + one-voice check +
    # cart-version-bound receipt + stop window). It is NOT production-safe while the documented overlapping-speaker
    # gap remains (docs/SPOKEN_CONFIRMATION.md); /api/v1/capabilities reports it as such.
    spoken_dispatch: str = ("hold" if os.getenv("SPOKEN_DISPATCH", "button") == "hold"
                            or os.getenv("SPOKEN_CONFIRMATION", "button").strip().lower() in {"spoken", "demo"}
                            else "button")
    dispatch_hold_seconds: int = number("DISPATCH_HOLD_SECONDS", 5, 0, 30)
    # Owner decision 2026-12-13: no single-speaker requirement. Anyone at the table may confirm; an explicit,
    # verifier-approved "Yes, confirm" starts the stop window even when several people are talking. The word-level
    # vetoes (refusal, wait, change, question), cart-version receipt and stop window still apply.
    overlap_check: bool = os.getenv("CONSENT_OVERLAP_CHECK", "0") == "1"
    # Spoken demonstration mode only: when the verifier approved the words but the one-voice check was unsure, the
    # customer may say "Yes, confirm" once more within this many seconds, in a fresh recording bound to the same
    # review and cart version (docs/SPOKEN_CONFIRMATION.md, "Second spoken confirmation"). The button mode never
    # opens this window.
    consent_recheck_seconds: int = number("CONSENT_RECHECK_SECONDS", 30, 10, 60)
    # Device confirmation gesture: how long after the spoken review a deliberate button gesture is accepted.
    gesture_seconds: int = number("CONFIRM_GESTURE_SECONDS", 90, 15, 300)

    @property
    def confirmation_mode(self):
        """"button" (deployment default: a deliberate tap / triple press places the order) or "spoken_demo"."""
        return "spoken_demo" if self.spoken_dispatch == "hold" else "button"
