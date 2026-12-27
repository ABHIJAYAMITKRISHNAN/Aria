import sqlite3
from pathlib import Path

from data.seed_orders import SEED_ORDERS

DB_PATH = Path(__file__).resolve().parent.parent / "aura.db"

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
        if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            reset_orders(conn)


def fetch_orders(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
    return [dict(r) for r in rows]
