"""Groq chat completions (OpenAI-compatible) with streaming and model fallback."""
import json
import logging
from typing import AsyncIterator

import httpx

from app import config

log = logging.getLogger("aria.llm")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(Exception):
    pass


async def _stream_model(http: httpx.AsyncClient, model: str, messages: list[dict]) -> AsyncIterator[str]:
    body = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": 0.5,
        "max_completion_tokens": 400,
        "reasoning_effort": "low",   # gpt-oss: keep hidden reasoning short for latency
        "include_reasoning": False,
    }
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
                return
            payload = json.loads(data)
            if payload.get("error"):
                raise LLMError(str(payload["error"])[:300])
            choices = payload.get("choices") or []
            if choices and (content := choices[0].get("delta", {}).get("content")):
                yield content


def _retryable(err: LLMError) -> bool:
    code = str(err)[:3]
    return code == "429" or code.startswith("5")


async def stream_reply(http: httpx.AsyncClient, messages: list[dict]) -> AsyncIterator[str]:
    """Stream tokens from the primary model; fall back to the smaller model if it is
    rate-limited or unavailable before producing any output."""
    for model in (config.GROQ_PRIMARY_MODEL, config.GROQ_FALLBACK_MODEL):
        produced = False
        try:
            async for tok in _stream_model(http, model, messages):
                produced = True
                yield tok
            return
        except LLMError as e:
            if produced or model == config.GROQ_FALLBACK_MODEL or not _retryable(e):
                raise
            log.warning("Groq %s failed (%s); falling back to %s", model, e, config.GROQ_FALLBACK_MODEL)
        except httpx.HTTPError as e:
            if produced or model == config.GROQ_FALLBACK_MODEL:
                raise LLMError(f"network error: {e!r}") from e
            log.warning("Groq %s network error (%r); falling back", model, e)
