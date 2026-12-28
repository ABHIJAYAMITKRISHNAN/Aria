"""Deepgram Nova-3 live transcription over WebSocket."""
import json
from urllib.parse import urlencode

import websockets

from app import config

DEEPGRAM_URL = "wss://api.deepgram.com/v1/listen"


async def connect_deepgram():
    params = {
        "model": "nova-3",
        "language": "multi",           # English + Hindi + code-switching (Hinglish)
        "interim_results": "true",
        "endpointing": config.DEEPGRAM_ENDPOINTING_MS,
        "utterance_end_ms": 1000,      # backup end-of-utterance signal in noisy audio
        "smart_format": "true",
        "encoding": "linear16",
        "sample_rate": config.MIC_SAMPLE_RATE,
        "channels": 1,
    }
    return await websockets.connect(
        f"{DEEPGRAM_URL}?{urlencode(params)}",
        additional_headers={"Authorization": f"Token {config.DEEPGRAM_API_KEY}"},
        open_timeout=8,
        ping_interval=20,
        max_size=2**20,
    )


KEEPALIVE = json.dumps({"type": "KeepAlive"})
CLOSE_STREAM = json.dumps({"type": "CloseStream"})
# Flush buffered audio now; Deepgram replies with a final result marked from_finalize.
FINALIZE = json.dumps({"type": "Finalize"})
