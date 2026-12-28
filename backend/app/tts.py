"""Cartesia Sonic TTS. Streams raw PCM16 mono at config.TTS_SAMPLE_RATE."""
import asyncio
import logging
from typing import AsyncIterator

import httpx

from app import config

log = logging.getLogger("aria.tts")
BYTES_URL = "https://api.cartesia.ai/tts/bytes"

# Natural Indian voices from Cartesia's library (all handle English, Hindi and Hinglish
# with sonic-3.6). The first one is the default.
VOICES = {
    "b3610b4c-0fd6-4912-89d1-ace6cb6054dd": "Shailika (female, customer support)",
    "92da9281-7cf3-4c61-be0f-face03a3312f": "Preeti (female, customer support)",
    "97303aad-1a66-4edf-870a-58e6ba545005": "Amrit (male, customer support)",
    "adf97b9d-905c-41de-9fe9-afb387116d06": "Vikas (male, customer support)",
}


class TTSError(Exception):
    pass


# Cartesia limits concurrent requests per account (2 on this plan; a 3rd returns 429).
_concurrency = asyncio.Semaphore(int(config.CARTESIA_MAX_CONCURRENCY))
RETRIES_ON_429 = 3


_ERRORS = {
    401: "Cartesia rejected the API key (401). Check CARTESIA_API_KEY in .env and restart the backend.",
    402: "Cartesia account is out of credits (402).",
    429: "Cartesia rate limit reached (429).",
}


async def synthesize(http: httpx.AsyncClient, text: str, language: str,
                     voice_id: str, speed: float) -> AsyncIterator[bytes]:
    """Stream PCM chunks for one sentence. /tts/bytes sends audio as it is generated
    (~60-180 ms to first byte in testing)."""
    body = {
        "model_id": config.CARTESIA_MODEL,
        "transcript": text,
        "voice": {"mode": "id", "id": voice_id},
        "language": language,  # "en" or "hi" (Hinglish: Devanagari + Latin text with "hi")
        "output_format": {"container": "raw", "encoding": "pcm_s16le",
                          "sample_rate": config.TTS_SAMPLE_RATE},
        "generation_config": {"speed": speed},
    }
    headers = {"Authorization": f"Bearer {config.CARTESIA_API_KEY}",
               "Cartesia-Version": config.CARTESIA_VERSION}
    for attempt in range(RETRIES_ON_429 + 1):
        try:
            async with _concurrency, http.stream(
                    "POST", BYTES_URL, json=body, headers=headers,
                    timeout=httpx.Timeout(15.0, connect=5.0)) as r:
                if r.status_code == 429 and attempt < RETRIES_ON_429:
                    await r.aread()
                    log.info("Cartesia 429, retrying (%d)", attempt + 1)
                    retry = True
                elif r.status_code != 200:
                    detail = (await r.aread())[:200].decode(errors="replace")
                    raise TTSError(_ERRORS.get(r.status_code, f"{r.status_code}: {detail}"))
                else:
                    retry = False
                    carry = b""
                    async for chunk in r.aiter_bytes():
                        chunk = carry + chunk
                        cut = len(chunk) - (len(chunk) % 2)  # keep whole 16-bit samples
                        carry = chunk[cut:]
                        if cut:
                            yield chunk[:cut]
        except httpx.HTTPError as e:
            raise TTSError(f"network error: {e!r}") from e
        if not retry:
            return
        await asyncio.sleep(0.15 * (attempt + 1))
