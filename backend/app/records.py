"""Post-call structured record.

Fields taken from session state (never guessed by the LLM): tools_used, handed_off_to_human,
customer_verified, voice_settings, and resolution_status=ESCALATED when handed off.
The LLM (fast model, JSON mode) only supplies customer_intent, order_id, language,
customer_sentiment, call_summary and RESOLVED/UNRESOLVED; every value is validated, and
deterministic fallbacks cover rate limits or bad output.
"""
import json
import logging
import re

import httpx

from app import config
from app.text_utils import is_hindi_or_hinglish

log = logging.getLogger("aria.records")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
EXTRACTION_MODELS = (config.GROQ_FALLBACK_MODEL, config.GROQ_PRIMARY_MODEL)  # fast model first

INTENTS = ("CANCEL_ORDER", "TRACK_ORDER", "RETURN_REQUEST", "DAMAGED_ITEM", "GENERAL_INQUIRY", "OFF_TOPIC")
RESOLUTIONS = ("RESOLVED", "ESCALATED", "UNRESOLVED")
LANGUAGES = ("English", "Hindi", "Hinglish")
SENTIMENTS = ("POSITIVE", "NEUTRAL", "NEGATIVE")
ORDER_RE = re.compile(r"^ORD-\d{3}$")

_PROMPT = """You analyse a finished customer-support voice call for Aura Skincare.
Return ONLY a JSON object with exactly these keys:
- "customer_intent": one of CANCEL_ORDER, TRACK_ORDER, RETURN_REQUEST, DAMAGED_ITEM, GENERAL_INQUIRY, OFF_TOPIC (the customer's main purpose)
- "order_id": the order ID discussed, formatted like "ORD-103", or null if none
- "language": the language the CUSTOMER mainly spoke: "English", "Hindi" or "Hinglish" (Hinglish = Hindi and English mixed)
- "customer_sentiment": POSITIVE, NEUTRAL or NEGATIVE (the customer's mood by the end of the call)
- "resolved": true if the customer's request was fully handled during the call, otherwise false
- "call_summary": 1-2 sentence plain-English summary of what happened
Use only what is in the transcript and tool log. Do not invent details."""


def _transcript_text(transcript: list[dict]) -> str:
    lines = []
    for t in transcript:
        who = {"user": "Customer", "assistant": "Aria"}.get(t["role"], t["role"])
        lines.append(f"{who}: {t['text']}")
    return "\n".join(lines)


def _tool_log_text(tool_calls: list[dict]) -> str:
    out = []
    for t in tool_calls:
        r = t.get("result") or {}
        out.append(f"- {t['name']}({json.dumps(t.get('args'), ensure_ascii=False)}) -> "
                   f"{'ok' if r.get('ok') else r.get('error', 'error')}")
    return "\n".join(out) or "(none)"


async def _llm_extract(http: httpx.AsyncClient, transcript: list[dict], tool_calls: list[dict]) -> dict | None:
    messages = [
        {"role": "system", "content": _PROMPT},
        {"role": "user", "content": f"TRANSCRIPT\n{_transcript_text(transcript)}\n\nTOOL LOG\n{_tool_log_text(tool_calls)}"},
    ]
    for model in EXTRACTION_MODELS:
        body = {"model": model, "messages": messages, "temperature": 0, "max_completion_tokens": 400,
                "reasoning_effort": "low", "include_reasoning": False,
                "response_format": {"type": "json_object"}}
        try:
            r = await http.post(GROQ_URL, json=body, timeout=httpx.Timeout(12.0, connect=5.0),
                                headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"})
            if r.status_code != 200:
                log.warning("extraction with %s failed: %s %s", model, r.status_code, r.text[:160])
                continue
            content = r.json()["choices"][0]["message"].get("content") or ""
            data = json.loads(content)
            if isinstance(data, dict):
                return data
        except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError) as e:
            log.warning("extraction with %s errored: %r", model, e)
    return None


# ---------- deterministic fallbacks ----------
def _order_from_tools(tool_calls: list[dict]) -> str | None:
    for t in reversed(tool_calls):
        r = t.get("result") or {}
        oid = (r.get("order") or {}).get("order_id") or r.get("order_id")
        if oid and ORDER_RE.match(oid):
            return oid
    for t in reversed(tool_calls):  # fall back to what was asked about, even if unverified
        from app.tools import normalize_order_id
        oid = normalize_order_id((t.get("args") or {}).get("order_id"))
        if oid:
            return oid
    return None


def _fallback_intent(tool_calls: list[dict], handoff: dict | None) -> str:
    names = [t["name"] for t in tool_calls]
    if handoff and re.search(r"damag|broken|defect|leak", json.dumps(handoff), re.I):
        return "DAMAGED_ITEM"
    if "cancel_order" in names:
        return "CANCEL_ORDER"
    if "get_order_details" in names:
        return "TRACK_ORDER"
    return "GENERAL_INQUIRY"


def _fallback_language(transcript: list[dict]) -> str:
    user = " ".join(t["text"] for t in transcript if t["role"] == "user")
    if not user or not is_hindi_or_hinglish(user):
        return "English"
    latin_words = len(re.findall(r"[A-Za-z]{2,}", user))
    deva_words = len(re.findall(r"[ऀ-ॿ]+", user))
    return "Hindi" if deva_words and latin_words <= deva_words * 0.2 else "Hinglish"


def _fallback_summary(transcript, tool_calls, handoff, end_reason) -> str:
    users = [t for t in transcript if t["role"] == "user"]
    if not users:
        return "The caller did not speak and the call ended." if end_reason != "silence" else \
            "The caller did not respond, so Aria checked in and then ended the call."
    done = ", ".join(sorted({t["name"] for t in tool_calls})) or "no tools"
    tail = " The call was handed off to a human agent." if handoff else ""
    return f"Customer said: \"{users[0]['text'][:140]}\". Aria used {done}.{tail}"


async def build_record(http: httpx.AsyncClient, *, transcript: list[dict], tool_calls: list[dict],
                       handoff: dict | None, settings: dict, end_reason: str) -> tuple[dict, str]:
    """Returns (record without call_id, extraction source: 'llm' | 'fallback' | 'no_speech')."""
    tools_used = list(dict.fromkeys(t["name"] for t in tool_calls))
    verified = any((t.get("result") or {}).get("ok") and t["name"] in ("get_order_details", "cancel_order")
                   for t in tool_calls)
    handed_off = handoff is not None
    voice_settings = {
        "speed": settings["speed"],
        "tone": settings["tone"].capitalize(),
        "reply_length": settings["reply_length"].capitalize(),
    }

    spoke = any(t["role"] == "user" for t in transcript)
    data = await _llm_extract(http, transcript, tool_calls) if spoke else None
    source = "llm" if data else ("fallback" if spoke else "no_speech")
    data = data or {}

    intent = data.get("customer_intent") if data.get("customer_intent") in INTENTS else _fallback_intent(tool_calls, handoff)
    order_id = data.get("order_id")
    if isinstance(order_id, str):
        from app.tools import normalize_order_id
        order_id = normalize_order_id(order_id)
    if not (isinstance(order_id, str) and ORDER_RE.match(order_id)):
        order_id = _order_from_tools(tool_calls)
    language = data.get("language") if data.get("language") in LANGUAGES else _fallback_language(transcript)
    sentiment = data.get("customer_sentiment") if data.get("customer_sentiment") in SENTIMENTS else "NEUTRAL"
    summary = data.get("call_summary")
    if not (isinstance(summary, str) and summary.strip()):
        summary = _fallback_summary(transcript, tool_calls, handoff, end_reason)

    if handed_off:
        resolution = "ESCALATED"
    elif isinstance(data.get("resolved"), bool):
        resolution = "RESOLVED" if data["resolved"] else "UNRESOLVED"
    else:
        resolution = "RESOLVED" if any(t["name"] == "cancel_order" and (t.get("result") or {}).get("ok")
                                       for t in tool_calls) else "UNRESOLVED"

    record = {
        "call_id": None,  # assigned on insert
        "customer_intent": intent,
        "order_id": order_id,
        "customer_verified": verified,
        "resolution_status": resolution,
        "tools_used": tools_used,
        "handed_off_to_human": handed_off,
        "language": language,
        "customer_sentiment": sentiment,
        "voice_settings": voice_settings,
        "call_summary": summary.strip()[:600],
    }
    return record, source
