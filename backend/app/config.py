"""Settings loaded from the project-root .env. Keys stay server-side only."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY", "")

# Speech-to-text (Deepgram Nova-3)
MIC_SAMPLE_RATE = 16000  # browser sends PCM16 mono at this rate
DEEPGRAM_ENDPOINTING_MS = 400

# LLM (Groq)
GROQ_PRIMARY_MODEL = "openai/gpt-oss-120b"
GROQ_FALLBACK_MODEL = "openai/gpt-oss-20b"

# Text-to-speech (Cartesia Sonic)
CARTESIA_MODEL = "sonic-3.6"
CARTESIA_VERSION = "2026-08-14"
CARTESIA_DEFAULT_VOICE_ID = os.getenv("CARTESIA_VOICE_ID", "b3610b4c-0fd6-4912-89d1-ace6cb6054dd")
CARTESIA_DEFAULT_SPEED = _f("CARTESIA_SPEED", 1.0)
SPEED_MIN, SPEED_MAX = 0.7, 1.3
CARTESIA_MAX_CONCURRENCY = _f("CARTESIA_MAX_CONCURRENCY", 2)
TTS_SAMPLE_RATE = 24000  # PCM16 mono sent to the browser

# Conversation behaviour
SILENCE_TIMEOUT_S = _f("SILENCE_TIMEOUT_S", 12.0)
BARGE_IN_MIN_WORDS = int(_f("BARGE_IN_MIN_WORDS", 2))
# RMS (0..1 of full scale) the mic must average over the last ~0.8s for speech to
# count as a barge-in. Filters soft background noise that Deepgram may still transcribe.
BARGE_IN_MIN_RMS = _f("BARGE_IN_MIN_RMS", 0.015)
# Local endpointing: end the turn ourselves after this much mic quiet, once Deepgram has
# transcribed past the end of speech. Deepgram's speech_final often doesn't fire for Hindi,
# leaving only the slower UtteranceEnd (>=1 s). Frames under ENDPOINT_MIN_RMS count as quiet.
LOCAL_ENDPOINT_MS = _f("LOCAL_ENDPOINT_MS", 500)
ENDPOINT_MIN_RMS = _f("ENDPOINT_MIN_RMS", 0.008)
MAX_HISTORY_MESSAGES = 30
MAX_TOOL_STEPS = 4


# Frontend origins allowed to call the API and open voice calls, comma-separated, e.g.
# "https://aria.vercel.app,http://localhost:5173". "*" (the default) allows any origin.
ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()] or ["*"]


def origin_allowed(origin: str | None) -> bool:
    return "*" in ALLOWED_ORIGINS or (origin or "").rstrip("/") in ALLOWED_ORIGINS


def missing_keys() -> list[str]:
    return [k for k, v in {
        "DEEPGRAM_API_KEY": DEEPGRAM_API_KEY,
        "GROQ_API_KEY": GROQ_API_KEY,
        "CARTESIA_API_KEY": CARTESIA_API_KEY,
    }.items() if not v]
