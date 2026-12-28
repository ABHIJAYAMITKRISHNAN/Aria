import io
import logging
import wave
from collections import OrderedDict
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from app import config, prompts, tts
from app.analytics import compute_analytics
from app.call import CallSession
from app.db import fetch_orders, get_call, get_conn, init_db, list_calls, reset_orders

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("aria")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if missing := config.missing_keys():
        log.warning("Missing API keys in .env: %s (voice calls will fail)", ", ".join(missing))
    log.info("Allowed origins: %s", ", ".join(config.ALLOWED_ORIGINS))
    # One pooled client keeps TLS connections to Groq and Cartesia warm across turns.
    app.state.http = httpx.AsyncClient(limits=httpx.Limits(max_keepalive_connections=20))
    yield
    await app.state.http.aclose()


app = FastAPI(title="Aria — Aura Skincare Voice Support API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "missing_keys": config.missing_keys()}


@app.get("/api/orders")
def list_orders():
    with get_conn() as conn:
        return fetch_orders(conn)


@app.post("/api/orders/reset")
def reset():
    with get_conn() as conn:
        reset_orders(conn)
        orders = fetch_orders(conn)
    return {"message": "Orders restored to original state", "count": len(orders), "orders": orders}


@app.get("/api/analytics")
def analytics():
    """Live manager-dashboard metrics over all saved calls."""
    with get_conn() as conn:
        return compute_analytics(conn)


@app.get("/api/calls")
def calls_list():
    """Past calls, newest first (summary fields only)."""
    with get_conn() as conn:
        return list_calls(conn)


@app.get("/api/calls/{call_id}")
def call_detail(call_id: str):
    with get_conn() as conn:
        call = get_call(conn, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    return call


class PreviewRequest(BaseModel):
    voice_id: str
    speed: float = 1.0
    language: str = "auto"


_preview_cache: OrderedDict[tuple, bytes] = OrderedDict()  # saves Cartesia credits on repeat clicks


def _wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(config.TTS_SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


@app.post("/api/tts/preview")
async def tts_preview(req: PreviewRequest):
    """Short sample of a voice at a given speed, as audio/wav. Only the panel's voices are allowed."""
    if req.voice_id not in tts.VOICES:
        raise HTTPException(400, "Unknown voice")
    speed = round(min(config.SPEED_MAX, max(config.SPEED_MIN, req.speed)), 2)
    lang = "hi" if req.language in ("hi", "hinglish") else "en"
    key = (req.voice_id, speed, lang)
    if key not in _preview_cache:
        try:
            pcm = b"".join([c async for c in tts.synthesize(
                app.state.http, prompts.PREVIEW_TEXT[lang], lang, req.voice_id, speed)])
        except tts.TTSError as e:
            raise HTTPException(502, f"Voice preview failed: {e}") from e
        _preview_cache[key] = _wav(pcm)
        while len(_preview_cache) > 64:
            _preview_cache.popitem(last=False)
    return Response(_preview_cache[key], media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.websocket("/ws/call")
async def ws_call(ws: WebSocket):
    # CORS doesn't apply to WebSockets, so check the origin here: otherwise any website
    # could open calls that spend this server's Deepgram / Groq / Cartesia credits.
    if not config.origin_allowed(ws.headers.get("origin")):
        log.warning("rejected WebSocket from origin %r", ws.headers.get("origin"))
        await ws.close(code=1008)
        return
    await CallSession(ws, ws.app.state.http).run()
