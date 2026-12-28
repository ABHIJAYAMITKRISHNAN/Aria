"""Sarvam Bulbul TTS. Yields raw PCM16 mono at config.TTS_SAMPLE_RATE."""
import base64
import io
import logging
import wave
from typing import AsyncIterator

import httpx

from app import config

log = logging.getLogger("aria.tts")
STREAM_URL = "https://api.sarvam.ai/text-to-speech/stream"
REST_URL = "https://api.sarvam.ai/text-to-speech"


class TTSError(Exception):
    pass


def _body(text: str, language_code: str, speaker: str, pace: float, codec: str) -> dict:
    return {
        "text": text,
        "language_code": language_code,
        "model": config.SARVAM_MODEL,
        "speaker": speaker,
        "pace": pace,
        "speech_sample_rate": config.TTS_SAMPLE_RATE,
        "output_audio_codec": codec,
        "enable_preprocessing": True,  # normalise numbers, currency, mixed script
    }


def _headers() -> dict:
    return {"api-subscription-key": config.SARVAM_API_KEY}


def _strip_wav_header(buf: bytes) -> bytes:
    idx = buf.find(b"data")
    return buf[idx + 8:] if idx != -1 else buf


async def _rest_fallback(http, text, language_code, speaker, pace) -> bytes:
    r = await http.post(REST_URL, headers=_headers(), timeout=httpx.Timeout(15.0, connect=5.0),
                        json=_body(text, language_code, speaker, pace, "wav"))
    if r.status_code != 200:
        raise TTSError(f"{r.status_code}: {r.text[:300]}")
    wav = base64.b64decode(r.json()["audios"][0])
    with wave.open(io.BytesIO(wav)) as w:
        if w.getframerate() != config.TTS_SAMPLE_RATE or w.getsampwidth() != 2:
            raise TTSError(f"unexpected audio format {w.getframerate()}Hz/{w.getsampwidth() * 8}bit")
        return w.readframes(w.getnframes())


async def synthesize(http: httpx.AsyncClient, text: str, language_code: str,
                     speaker: str, pace: float) -> AsyncIterator[bytes]:
    """Stream PCM chunks for one sentence. Uses the HTTP stream endpoint for low
    first-byte latency, falling back to the REST endpoint if streaming is refused."""
    try:
        async with http.stream("POST", STREAM_URL, headers=_headers(),
                               json=_body(text, language_code, speaker, pace, "linear16"),
                               timeout=httpx.Timeout(15.0, connect=5.0)) as r:
            if r.status_code in (401, 403):
                raise TTSError("Sarvam rejected the API key (403). Replace SARVAM_API_KEY in .env and restart the backend.")
            if r.status_code == 200:
                first, carry = True, b""
                async for chunk in r.aiter_bytes():
                    if first:
                        first = False
                        if chunk.startswith(b"RIFF"):
                            chunk = _strip_wav_header(chunk)
                    chunk = carry + chunk
                    cut = len(chunk) - (len(chunk) % 2)  # keep whole 16-bit samples
                    carry = chunk[cut:]
                    if cut:
                        yield chunk[:cut]
                return
            detail = (await r.aread())[:200].decode(errors="replace")
            log.warning("Sarvam stream returned %s (%s); trying REST", r.status_code, detail)
    except httpx.HTTPError as e:
        log.warning("Sarvam stream error %r; trying REST", e)
    try:
        yield await _rest_fallback(http, text, language_code, speaker, pace)
    except httpx.HTTPError as e:
        raise TTSError(f"network error: {e!r}") from e
