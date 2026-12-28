import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.call import CallSession
from app.db import fetch_orders, get_conn, init_db, reset_orders

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("aria")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if missing := config.missing_keys():
        log.warning("Missing API keys in .env: %s (voice calls will fail)", ", ".join(missing))
    # One pooled client keeps TLS connections to Groq and Cartesia warm across turns.
    app.state.http = httpx.AsyncClient(limits=httpx.Limits(max_keepalive_connections=20))
    yield
    await app.state.http.aclose()


app = FastAPI(title="Aria — Aura Skincare Voice Support API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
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


@app.websocket("/ws/call")
async def ws_call(ws: WebSocket):
    await CallSession(ws, ws.app.state.http).run()
