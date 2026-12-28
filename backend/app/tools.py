"""LLM tools. Every business rule is enforced here in code, never only in the prompt."""
import re
import sqlite3
from dataclasses import dataclass, field

from app.db import get_conn

MAX_FAILED_VERIFICATIONS = 3  # per order per call, blocks guessing the phone digits

# Words that count as a clear "yes" (English, Hindi, Hinglish).
_AFFIRMATIVE = re.compile(
    r"\b(yes|yeah|yep|yup|sure|confirm(ed)?|correct|right|ok(ay)?|go ahead|please do|do it|"
    r"haan|haa|ha|ji|jee|bilkul|theek|thik|kar do|kardo)\b|हाँ|हां|जी|बिल्कुल|ठीक|कर दो|कर दीजिए",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(r"\b(no|nope|don'?t|not|nahi|nahin|mat karo|mat kijiye)\b|नहीं|मत करो|मत कीजिए", re.IGNORECASE)


@dataclass
class ToolContext:
    """Per-call state the tools need: recent dialogue (for confirmation checks),
    failed verification counts, and side effects for the call session to act on."""
    last_user_text: str = ""
    last_assistant_text: str = ""
    failed: dict[str, int] = field(default_factory=dict)
    handoff: dict | None = None
    orders_changed: bool = False


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": "Look up an order's status, items, amount, payment and tracking. Requires the "
                           "order ID and the last 4 digits of the phone number on the order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "Order ID, e.g. ORD-101"},
                    "phone_last4": {"type": "string", "description": "Last 4 digits of the customer's phone"},
                },
                "required": ["order_id", "phone_last4"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": "Cancel an order. Only orders in Processing can be cancelled. Before calling, "
                           "repeat the order ID back to the customer and get a clear yes; then set "
                           "customer_confirmed=true.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "phone_last4": {"type": "string"},
                    "customer_confirmed": {"type": "boolean",
                                           "description": "True only after the customer clearly said yes to "
                                                          "cancelling this exact order ID"},
                },
                "required": ["order_id", "phone_last4", "customer_confirmed"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transfer_to_human",
            "description": "Hand the call to a human agent. Use for damaged or defective items, when the "
                           "customer asks for a human, or when policies don't cover the question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string", "description": "Customer name if known, else empty"},
                    "order_id": {"type": "string", "description": "Order ID if known, else empty"},
                    "reason": {"type": "string", "description": "Short reason, e.g. 'Damaged item'"},
                    "summary": {"type": "string", "description": "One or two sentence summary for the agent"},
                },
                "required": ["customer_name", "order_id", "reason", "summary"],
            },
        },
    },
]


# ---------- helpers ----------
# Speech-to-text may spell digits out ("one zero three", "ek do", "१०३").
_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "shunya": "0", "ek": "1", "do": "2", "teen": "3", "char": "4", "chaar": "4", "paanch": "5",
    "panch": "5", "chhe": "6", "che": "6", "saat": "7", "aath": "8", "nau": "9",
    "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पांच": "5", "पाँच": "5",
    "छह": "6", "छः": "6", "सात": "7", "आठ": "8", "नौ": "9",
}
_DIGIT_WORD_RE = re.compile(r"(?<![\w\u0900-\u097F])(" + "|".join(sorted(map(re.escape, _DIGIT_WORDS), key=len, reverse=True))
                            + r")(?![\w\u0900-\u097F])", re.IGNORECASE)
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _digits_only(raw, need: int) -> str:
    """Digits in the input. Plain digits win; spelled-out number words are only used when
    there aren't enough plain digits (so English "do" isn't read as Hindi "two")."""
    text = str(raw or "").translate(_DEVANAGARI_DIGITS)
    plain = re.sub(r"\D", "", text)
    if len(plain) >= need:
        return plain
    return re.sub(r"\D", "", _DIGIT_WORD_RE.sub(lambda m: _DIGIT_WORDS[m.group(1).lower()], text))


def normalize_order_id(raw) -> str | None:
    """'ord-101', 'ORD 101', 'order one zero one', '१०१' -> 'ORD-101'. None if not 3 digits."""
    digits = _digits_only(raw, 3)
    return f"ORD-{digits}" if len(digits) == 3 else None


def normalize_phone_last4(raw) -> str | None:
    digits = _digits_only(raw, 4)
    return digits[-4:] if len(digits) >= 4 else None


def _fetch(conn: sqlite3.Connection, order_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM orders WHERE UPPER(order_id) = ?", (order_id.upper(),)).fetchone()
    return dict(row) if row else None


def _public(order: dict) -> dict:
    """Order details safe to share after verification (phone digits never echoed)."""
    return {k: v for k, v in order.items() if k != "phone_last4"}


def _verify(ctx: ToolContext, conn, order_id_raw, phone_raw) -> tuple[dict | None, dict | None]:
    """Returns (order, None) when verified, else (None, error_result)."""
    order_id = normalize_order_id(order_id_raw)
    if not order_id:
        return None, {"ok": False, "error": "invalid_order_id",
                      "message": "That doesn't look like a valid order ID. Order IDs look like ORD-101."}
    if ctx.failed.get(order_id, 0) >= MAX_FAILED_VERIFICATIONS:
        return None, {"ok": False, "error": "too_many_attempts",
                      "message": "Too many failed verification attempts for this order. Offer a transfer to a human agent."}
    phone = normalize_phone_last4(phone_raw)
    if not phone:
        return None, {"ok": False, "error": "phone_required",
                      "message": "Ask the customer for the last 4 digits of their phone number."}
    order = _fetch(conn, order_id)
    if not order:
        return None, {"ok": False, "error": "order_not_found",
                      "message": f"No order found with ID {order_id}. Ask the customer to check the ID."}
    if order["phone_last4"] != phone:
        ctx.failed[order_id] = ctx.failed.get(order_id, 0) + 1
        return None, {"ok": False, "error": "verification_failed",
                      "message": "The phone digits don't match this order. Share no order details."}
    ctx.failed.pop(order_id, None)
    return order, None


# ---------- tools ----------
def get_order_details(ctx: ToolContext, order_id=None, phone_last4=None, **_) -> dict:
    with get_conn() as conn:
        order, err = _verify(ctx, conn, order_id, phone_last4)
    return err or {"ok": True, "order": _public(order)}


def cancel_order(ctx: ToolContext, order_id=None, phone_last4=None, customer_confirmed=False, **_) -> dict:
    with get_conn() as conn:
        order, err = _verify(ctx, conn, order_id, phone_last4)
        if err:
            return err
        status = order["status"]
        if status != "Processing":
            reasons = {
                "Shipped": "It has already shipped, so it can't be cancelled. The customer may refuse the package at the door.",
                "Out for Delivery": "It is out for delivery, so it can't be cancelled. The customer may refuse the package at the door.",
                "Delivered": "It has already been delivered, so it can't be cancelled. Returns policy may apply.",
                "Cancelled": "This order is already cancelled.",
            }
            return {"ok": False, "error": "not_cancellable", "status": status,
                    "message": reasons.get(status, f"Orders in status {status} can't be cancelled.")}
        digits = order["order_id"].split("-")[-1]
        confirmed = (
            customer_confirmed is True
            and digits in ctx.last_assistant_text            # Aria repeated this order ID
            and _AFFIRMATIVE.search(ctx.last_user_text or "")  # and the customer then said yes
            and not _NEGATIVE.search(ctx.last_user_text or "")
        )
        if not confirmed:
            return {"ok": False, "error": "confirmation_required",
                    "message": f"Repeat the order ID {order['order_id']} back to the customer and ask them to "
                               "clearly confirm with yes before cancelling."}
        with conn:
            cur = conn.execute("UPDATE orders SET status = 'Cancelled' WHERE order_id = ? AND status = 'Processing'",
                               (order["order_id"],))
        if cur.rowcount != 1:  # status changed between read and write
            return {"ok": False, "error": "not_cancellable", "message": "The order can no longer be cancelled."}
        ctx.orders_changed = True
        return {"ok": True, "order_id": order["order_id"], "status": "Cancelled",
                "message": "Order cancelled. For COD orders nothing was charged; prepaid refunds follow the payment method."}


def transfer_to_human(ctx: ToolContext, customer_name="", order_id="", reason="", summary="", **_) -> dict:
    ctx.handoff = {
        "customer_name": str(customer_name or "").strip() or "Unknown",
        "order_id": normalize_order_id(order_id) or (str(order_id or "").strip() or "—"),
        "reason": str(reason or "").strip() or "Customer request",
        "summary": str(summary or "").strip(),
    }
    return {"ok": True, "message": "Transfer arranged. Tell the customer a human agent will take over, then say goodbye."}


TOOLS = {f.__name__: f for f in (get_order_details, cancel_order, transfer_to_human)}


def run_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if not fn:
        return {"ok": False, "error": "unknown_tool", "message": f"No tool named {name}."}
    if not isinstance(args, dict):
        return {"ok": False, "error": "bad_arguments", "message": "Tool arguments must be an object."}
    try:
        return fn(ctx, **args)
    except Exception as e:  # never crash the call on a tool bug
        return {"ok": False, "error": "tool_failed", "message": f"Tool error: {e}"}
