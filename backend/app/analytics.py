"""Manager dashboard metrics, computed live from the calls table."""
import json
import sqlite3
from collections import Counter

LANGUAGES = ("English", "Hindi", "Hinglish")
SENTIMENTS = ("POSITIVE", "NEUTRAL", "NEGATIVE")


def _pct(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def compute_analytics(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT call_id, ended_at, record_json, transcript_json FROM calls "
        "WHERE call_id IS NOT NULL ORDER BY id DESC"
    ).fetchall()
    records = [(r, json.loads(r["record_json"])) for r in rows]
    total = len(records)

    resolved = sum(rec.get("resolution_status") == "RESOLVED" for _, rec in records)
    handed_off = sum(rec.get("handed_off_to_human") is True for _, rec in records)

    # Average over every measured reply in every call (not an average of per-call averages,
    # so a long call isn't weighted the same as a one-reply call).
    latencies = [t["response_time_ms"] for r, _ in records for t in json.loads(r["transcript_json"])
                 if t.get("role") == "assistant" and isinstance(t.get("response_time_ms"), (int, float))]

    reasons = Counter(rec.get("customer_intent") or "UNKNOWN" for _, rec in records)
    languages = Counter(rec.get("language") for _, rec in records)
    sentiments = Counter(rec.get("customer_sentiment") for _, rec in records)

    follow_up = [
        {
            "call_id": rec["call_id"],
            "customer_intent": rec.get("customer_intent"),
            "order_id": rec.get("order_id"),
            "resolution_status": rec.get("resolution_status"),
            "handed_off_to_human": rec.get("handed_off_to_human") is True,
            "customer_sentiment": rec.get("customer_sentiment"),
            "call_summary": rec.get("call_summary"),
            "created_at": r["ended_at"],  # when the record was created (call end)
        }
        for r, rec in records  # already newest first
        if rec.get("handed_off_to_human") is True or rec.get("resolution_status") != "RESOLVED"
    ]

    return {
        "total_calls": total,
        "resolution_rate": _pct(resolved, total),
        "handoff_rate": _pct(handed_off, total),
        "avg_response_time_ms": round(sum(latencies) / len(latencies)) if latencies else None,
        "measured_replies": len(latencies),
        "top_reasons": [{"intent": k, "count": v}
                        for k, v in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))],
        "language_breakdown": [{"language": k, "count": languages.get(k, 0)} for k in LANGUAGES],
        "sentiment_breakdown": [{"sentiment": k, "count": sentiments.get(k, 0)} for k in SENTIMENTS],
        "follow_up_calls": follow_up,
    }
