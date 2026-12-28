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
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")

# Speech-to-text (Deepgram Nova-3)
MIC_SAMPLE_RATE = 16000  # browser sends PCM16 mono at this rate
DEEPGRAM_ENDPOINTING_MS = 400

# LLM (Groq)
GROQ_PRIMARY_MODEL = "openai/gpt-oss-120b"
GROQ_FALLBACK_MODEL = "openai/gpt-oss-20b"

# Text-to-speech (Sarvam Bulbul)
SARVAM_MODEL = "bulbul:v4-flash"
SARVAM_DEFAULT_SPEAKER = os.getenv("SARVAM_SPEAKER", "simran_enhi_customer")
SARVAM_DEFAULT_PACE = _f("SARVAM_PACE", 1.0)
TTS_SAMPLE_RATE = 24000  # PCM16 mono sent to the browser

# Conversation behaviour
SILENCE_TIMEOUT_S = _f("SILENCE_TIMEOUT_S", 12.0)
BARGE_IN_MIN_WORDS = int(_f("BARGE_IN_MIN_WORDS", 2))
# RMS (0..1 of full scale) the mic must average over the last ~0.8s for speech to
# count as a barge-in. Filters soft background noise that Deepgram may still transcribe.
BARGE_IN_MIN_RMS = _f("BARGE_IN_MIN_RMS", 0.015)
MAX_HISTORY_MESSAGES = 20


def missing_keys() -> list[str]:
    return [k for k, v in {
        "DEEPGRAM_API_KEY": DEEPGRAM_API_KEY,
        "GROQ_API_KEY": GROQ_API_KEY,
        "SARVAM_API_KEY": SARVAM_API_KEY,
    }.items() if not v]
