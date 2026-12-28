import json
import os
import sqlite3
from pathlib import Path

from data.seed_orders import SEED_ORDERS

# Override with DATABASE_PATH to keep data on a persistent disk (e.g. /var/data/aura.db on Render).
DB_PATH = Path(os.getenv("DATABASE_PATH") or Path(__file__).resolve().parent.parent / "aura.db")

COLUMNS = [
    "order_id", "customer_name", "phone_last4", "items", "amount",
    "payment_method", "status", "courier", "tracking_id", "notes",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id       TEXT PRIMARY KEY,
    customer_name  TEXT NOT NULL,
    phone_last4    TEXT NOT NULL,
    items          TEXT NOT NULL,
    amount         INTEGER NOT NULL,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('Prepaid', 'COD')),
    status         TEXT NOT NULL,
    courier        TEXT,
    tracking_id    TEXT,
    notes          TEXT
);
"""

CALLS_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id         TEXT UNIQUE,
    started_at      TEXT NOT NULL,
    ended_at        TEXT NOT NULL,
    duration_s      REAL NOT NULL,
    end_reason      TEXT NOT NULL,
    record_json     TEXT NOT NULL,
    transcript_json TEXT NOT NULL,
    tool_calls_json TEXT NOT NULL,
    handoff_json    TEXT,
    avg_response_ms INTEGER,
    extraction      TEXT NOT NULL
);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def reset_orders(conn: sqlite3.Connection) -> None:
    """Wipe the orders table and restore the 6 seed orders."""
    with conn:
        conn.execute("DELETE FROM orders")
        conn.executemany(
            f"INSERT INTO orders ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
            [tuple(o[c] for c in COLUMNS) for o in SEED_ORDERS],
        )


def init_db() -> None:
    """Create the table; seed it only if empty so manual changes survive restarts."""
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        conn.executescript(CALLS_SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            reset_orders(conn)


def fetch_orders(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
    return [dict(r) for r in rows]


# ---------- call records (never touched by the demo-data reset) ----------
def insert_call(conn: sqlite3.Connection, *, started_at: str, ended_at: str, duration_s: float,
                end_reason: str, record: dict, transcript: list, tool_calls: list,
                handoff: dict | None, avg_response_ms: int | None, extraction: str) -> dict:
    """Insert a call; assigns call_id CALL-0001, CALL-0002, ... from the row id."""
    with conn:
        cur = conn.execute(
            "INSERT INTO calls (started_at, ended_at, duration_s, end_reason, record_json, transcript_json,"
            " tool_calls_json, handoff_json, avg_response_ms, extraction) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (started_at, ended_at, duration_s, end_reason, "{}", json.dumps(transcript, ensure_ascii=False),
             json.dumps(tool_calls, ensure_ascii=False), json.dumps(handoff, ensure_ascii=False) if handoff else None,
             avg_response_ms, extraction),
        )
        call_id = f"CALL-{cur.lastrowid:04d}"
        record = {"call_id": call_id, **{k: v for k, v in record.items() if k != "call_id"}}
        conn.execute("UPDATE calls SET call_id = ?, record_json = ? WHERE id = ?",
                     (call_id, json.dumps(record, ensure_ascii=False), cur.lastrowid))
    return get_call(conn, call_id)


def _call_row(row: sqlite3.Row, full: bool) -> dict:
    record = json.loads(row["record_json"])
    out = {
        "call_id": row["call_id"], "started_at": row["started_at"], "ended_at": row["ended_at"],
        "duration_s": row["duration_s"], "end_reason": row["end_reason"],
        "avg_response_ms": row["avg_response_ms"],
        "customer_intent": record.get("customer_intent"), "resolution_status": record.get("resolution_status"),
        "language": record.get("language"), "customer_sentiment": record.get("customer_sentiment"),
        "order_id": record.get("order_id"),
    }
    if full:
        out.update(record=record, transcript=json.loads(row["transcript_json"]),
                   tool_calls=json.loads(row["tool_calls_json"]),
                   handoff=json.loads(row["handoff_json"]) if row["handoff_json"] else None,
                   extraction=row["extraction"])
    return out


def list_calls(conn: sqlite3.Connection, limit: int = 200) -> list[dict]:
    rows = conn.execute("SELECT * FROM calls WHERE call_id IS NOT NULL ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_call_row(r, full=False) for r in rows]


def get_call(conn: sqlite3.Connection, call_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM calls WHERE call_id = ?", (call_id.upper(),)).fetchone()
    return _call_row(row, full=True) if row else None
