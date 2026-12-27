from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import fetch_orders, get_conn, init_db, reset_orders


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Aria — Aura Skincare Voice Support API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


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
