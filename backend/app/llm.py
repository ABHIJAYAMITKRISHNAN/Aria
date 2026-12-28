"""Groq chat completions (OpenAI-compatible) with streaming and model fallback."""
import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import AsyncIterator

import httpx

from app import config

log = logging.getLogger("aria.llm")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Free tier is ~8,000 tokens/min per model. If both models are rate-limited and Groq says
# the window frees up soon, wait once instead of failing the turn.
MAX_RATE_LIMIT_WAIT_S = 5.0


class LLMError(Exception):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON string, as sent by the model

    def as_message_part(self) -> dict:
        return {"id": self.id, "type": "function",
                "function": {"name": self.name, "arguments": self.arguments}}


async def _stream_model(http: httpx.AsyncClient, model: str, messages: list[dict],
                        tools: list[dict] | None) -> AsyncIterator["str | list[ToolCall]"]:
    body = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": 0.5,
        "max_completion_tokens": 400,
        "reasoning_effort": "low",   # gpt-oss: keep hidden reasoning short for latency
        "include_reasoning": False,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    calls: dict[int, dict] = {}
    async with http.stream(
        "POST", GROQ_URL, json=body,
        headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        timeout=httpx.Timeout(15.0, connect=5.0),
    ) as r:
        if r.status_code != 200:
            detail = (await r.aread())[:300].decode(errors="replace")
            raise LLMError(f"{r.status_code}: {detail}")
        async for line in r.aiter_lines():
            if not line.startswith("data: "):
                continue
            data = line[6:]
            if data.strip() == "[DONE]":
                break
            payload = json.loads(data)
            if payload.get("error"):
                raise LLMError(str(payload["error"])[:300])
            choices = payload.get("choices") or []
            delta = choices[0].get("delta", {}) if choices else {}
            if content := delta.get("content"):
                yield content
            for tc in delta.get("tool_calls") or []:
                # Tool calls may arrive whole or as fragments keyed by index.
                entry = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                entry["id"] = tc.get("id") or entry["id"]
                fn = tc.get("function") or {}
                entry["name"] = entry["name"] or fn.get("name") or ""
                entry["arguments"] += fn.get("arguments") or ""
    if calls:
        yield [ToolCall(c["id"] or f"call_{i}", c["name"], c["arguments"] or "{}")
               for i, c in sorted(calls.items())]


def _retry_after(err: Exception | None) -> float | None:
    m = re.search(r"try again in (\d+(?:\.\d+)?)(ms|s)\b", str(err or ""))
    if not m:
        return None
    return float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)


def _retryable(err: LLMError) -> bool:
    code = str(err)[:3]
    return code == "429" or code.startswith("5")


async def stream_reply(http: httpx.AsyncClient, messages: list[dict],
                       tools: list[dict] | None = None) -> AsyncIterator["str | list[ToolCall]"]:
    """Stream text tokens (str) and, at the end, any tool calls (list[ToolCall]) from the
    primary model; fall back to the smaller model if it is rate-limited or unavailable
    before producing any output."""
    last_err: LLMError | None = None
    for attempt in range(2):
        for model in (config.GROQ_PRIMARY_MODEL, config.GROQ_FALLBACK_MODEL):
            produced = False
            try:
                async for tok in _stream_model(http, model, messages, tools):
                    produced = True
                    yield tok
                return
            except LLMError as e:
                if produced or not _retryable(e):
                    raise
                last_err = e
                log.warning("Groq %s failed (%s)", model, str(e)[:120])
            except httpx.HTTPError as e:
                if produced:
                    raise LLMError(f"network error: {e!r}") from e
                last_err = LLMError(f"network error: {e!r}")
                log.warning("Groq %s network error (%r)", model, e)
        wait = _retry_after(last_err)
        if attempt == 0 and wait is not None and wait <= MAX_RATE_LIMIT_WAIT_S:
            log.warning("Groq rate-limited on both models; retrying in %.1fs", wait)
            await asyncio.sleep(wait + 0.25)
            continue
        break
    raise last_err or LLMError("no model available")
