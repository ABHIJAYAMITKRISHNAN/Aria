"""One live voice call: browser mic -> Deepgram -> Groq -> Cartesia -> browser speaker.

Browser -> server messages
  binary                       PCM16 mono, 16 kHz mic audio
  {"type":"start", <settings>}          first message; settings = voice_id, speed, language,
                                       tone, reply_length, custom_instructions (all optional)
  {"type":"update_settings", <settings>}  mid-call change, applies from Aria's next reply
  {"type":"playback_done","response_id"}  browser finished playing a response
  {"type":"end_call"}

Server -> browser messages
  binary                       4-byte little-endian response_id + PCM16 mono audio
  {"type":"ready","sample_rate"}
  {"type":"status","status": "Listening"|"Thinking"|"Speaking"}
  {"type":"transcript","role":"user","text","final"}
  {"type":"assistant_text","response_id","text"}   a sentence as it starts playing
  {"type":"assistant_done","response_id","interrupted"}
  {"type":"metrics","response_id","response_time_ms"}
  {"type":"segment_end","response_id"}  one sentence's audio is complete (browser may play it as a clip)
  {"type":"audio_end","response_id"}  no more audio for this response
  {"type":"stop_audio","response_id"} barge-in: drop queued audio now
  {"type":"settings_applied","settings","changed"}  ack for start/update_settings
  {"type":"tool_call","name","args","result"}   a tool the LLM ran (for the Tools Used feed)
  {"type":"orders_updated"}            an order changed in SQLite (UI refreshes)
  {"type":"handoff","customer_name","order_id","reason","summary"}
  {"type":"error","source","message","fatal"}
  {"type":"call_ended","reason"}
  {"type":"call_record","call"}       structured post-call record, saved to SQLite
"""
import asyncio
import contextlib
import json
import logging
import math
import re
import struct
import time
from datetime import datetime, timezone
from array import array
from collections import deque

import httpx
from fastapi import WebSocket, WebSocketDisconnect

from app import config, llm, prompts, records, stt, tts
from app.db import get_conn, insert_call
from app.tools import TOOL_SCHEMAS, ToolContext, run_tool
from app.text_utils import has_devanagari, is_hindi_or_hinglish, sentence_chunks

log = logging.getLogger("aria.call")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
LANGUAGE_MODES = {"auto", "en", "hi", "hinglish"}
TONES = {"friendly", "formal", "empathetic"}
REPLY_LENGTHS = {"short", "detailed"}
VOICE_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class EnergyMeter:
    """Tracks mic loudness so soft background noise can't trigger a barge-in."""

    def __init__(self, threshold: float):
        self.threshold = threshold
        self.frames: deque[tuple[float, float]] = deque()
        self.last_voiced_t = 0.0

    def update(self, pcm: bytes) -> bool:
        """Record one mic frame; returns True if it was voiced (above threshold)."""
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if not samples:
            return False
        rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768
        now = time.perf_counter()
        self.frames.append((now, rms))
        while self.frames and now - self.frames[0][0] > 2.0:
            self.frames.popleft()
        if rms >= self.threshold:
            self.last_voiced_t = now
            return True
        return False

    def recent_mean(self, window_s: float = 0.8) -> float:
        now = time.perf_counter()
        vals = [r for t, r in self.frames if now - t <= window_s]
        return sum(vals) / len(vals) if vals else 0.0


class CallSession:
    def __init__(self, ws: WebSocket, http: httpx.AsyncClient):
        self.ws = ws
        self.http = http
        self.dg = None
        self.voice_id = config.CARTESIA_DEFAULT_VOICE_ID
        self.speed = config.CARTESIA_DEFAULT_SPEED
        self.lang = "en"                      # language of the customer's last utterance
        self.language_mode = "auto"           # or a fixed language chosen in the UI
        self.custom_instructions = ""
        self.tone = "friendly"
        self.reply_length = "short"
        self.tool_ctx = ToolContext()
        self.end_reason = "silence"
        self.history: list[dict] = []
        self.state = "Listening"
        self.pending_final: list[str] = []    # final segments of the utterance in progress
        self.speech_end_t: float | None = None
        self.final_t: float | None = None
        self.response_id = 0
        self.response_task: asyncio.Task | None = None
        self.end_after_response: int | None = None
        self.silence_task: asyncio.Task | None = None
        self.silence_stage = 0
        self.energy = EnergyMeter(config.ENDPOINT_MIN_RMS)
        # Audio-clock bookkeeping (seconds of mic audio streamed to Deepgram).
        self.interim_text = ""                # latest not-yet-final words
        self.audio_s = 0.0
        self.last_voiced_audio_s = 0.0
        self.transcribed_until = 0.0          # Deepgram has returned results up to here
        self.consumed_until = 0.0             # audio before this already belongs to a finished turn
        self.finalize_sent_t: float | None = None  # when we last asked Deepgram to flush
        self.closed = False
        self.closing = False                  # set as soon as hang-up starts
        self.ending = False                   # call is over; record being saved
        # Post-call record inputs (all from real session state).
        self.started_at: str | None = None
        self._started_perf = 0.0
        self.transcript: list[dict] = []
        self.tool_log: list[dict] = []
        self.response_times: list[int] = []
        self._record_task: asyncio.Task | None = None
        self._reported_errors: set[tuple[str, str]] = set()
        self._send_lock = asyncio.Lock()

    # ---------- sending ----------
    async def send(self, msg: dict) -> None:
        if self.closed:
            return
        async with self._send_lock:
            with contextlib.suppress(Exception):
                await self.ws.send_text(json.dumps(msg, ensure_ascii=False))

    async def send_audio(self, rid: int, pcm: bytes) -> None:
        if self.closed:
            return
        async with self._send_lock:
            with contextlib.suppress(Exception):
                await self.ws.send_bytes(struct.pack("<I", rid) + pcm)

    async def set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            await self.send({"type": "status", "status": state})

    async def error(self, source: str, message: str, fatal: bool = False) -> None:
        if (source, message) in self._reported_errors:
            return  # e.g. a bad TTS key would otherwise repeat once per sentence
        self._reported_errors.add((source, message))
        log.warning("%s error: %s", source, message)
        await self.send({"type": "error", "source": source, "message": message, "fatal": fatal})

    # ---------- lifecycle ----------
    async def run(self) -> None:
        await self.ws.accept()
        try:
            await self._handshake()
        except Exception as e:  # bad first message or provider unavailable
            await self.error("server", str(e), fatal=True)
            await self._close()
            return

        tasks = [
            asyncio.create_task(self._client_loop(), name="client"),
            asyncio.create_task(self._deepgram_loop(), name="deepgram"),
            asyncio.create_task(self._keepalive_loop(), name="keepalive"),
            asyncio.create_task(self._endpoint_loop(), name="endpoint"),
        ]
        await self.send({"type": "ready", "sample_rate": config.TTS_SAMPLE_RATE})
        await self.send({"type": "settings_applied", "settings": self.settings(), "changed": []})
        await self.send({"type": "status", "status": "Listening"})
        self.started_at, self._started_perf = _now_iso(), time.perf_counter()
        self.start_response(fixed=prompts.GREETING)
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            # Tab closed / network drop: still keep the record (no-op if already saved).
            with contextlib.suppress(Exception):
                await self._save_record("disconnected")
            await self._close()

    async def _handshake(self) -> None:
        if missing := config.missing_keys():
            raise RuntimeError(f"Server is missing API keys: {', '.join(missing)}")
        msg = json.loads(await asyncio.wait_for(self.ws.receive_text(), timeout=10))
        if msg.get("type") != "start":
            raise RuntimeError("Expected a start message")
        self._apply_settings(msg)
        try:
            self.dg = await stt.connect_deepgram()
        except Exception as e:
            raise RuntimeError(f"Could not connect to Deepgram speech-to-text: {e}") from e

    # ---------- settings ----------
    def settings(self) -> dict:
        return {"voice_id": self.voice_id, "speed": self.speed, "language": self.language_mode,
                "tone": self.tone, "reply_length": self.reply_length,
                "custom_instructions": self.custom_instructions}

    def _apply_settings(self, msg: dict) -> list[str]:
        """Validate and apply any settings present in msg; returns the names that changed.
        Everything applies from Aria's next reply (a reply in progress keeps its voice/speed)."""
        before = self.settings()
        voice = msg.get("voice_id")
        if isinstance(voice, str) and VOICE_ID_RE.match(voice) and (voice in tts.VOICES or voice == config.CARTESIA_DEFAULT_VOICE_ID):
            self.voice_id = voice
        with contextlib.suppress(TypeError, ValueError):
            if "speed" in msg:
                self.speed = round(min(config.SPEED_MAX, max(config.SPEED_MIN, float(msg["speed"]))), 2)
        if msg.get("language") in LANGUAGE_MODES:
            self.language_mode = msg["language"]
            if self.language_mode != "auto":
                self.lang = "en" if self.language_mode == "en" else "hi"
        if msg.get("tone") in TONES:
            self.tone = msg["tone"]
        if msg.get("reply_length") in REPLY_LENGTHS:
            self.reply_length = msg["reply_length"]
        if isinstance(msg.get("custom_instructions"), str):
            self.custom_instructions = msg["custom_instructions"].strip()[:2000]
        after = self.settings()
        return [k for k in after if after[k] != before[k]]

    async def _close(self) -> None:
        if self.closed or self.closing:
            return
        self.closing = True
        for t in (self.response_task, self.silence_task):
            if t and not t.done():
                t.cancel()
        if self.dg:
            with contextlib.suppress(Exception):
                await self.dg.send(stt.CLOSE_STREAM)
                await self.dg.close()
        self.closed = True
        with contextlib.suppress(Exception):
            await self.ws.close()

    async def _end_call(self, reason: str) -> None:
        if self.ending:
            return
        self.ending = True
        for t in (self.response_task, self.silence_task):
            if t and not t.done():
                t.cancel()
        await self.send({"type": "call_ended", "reason": reason})
        await self._save_record(reason)
        await self._close()

    async def _save_record(self, reason: str) -> None:
        """Build, persist and emit the structured post-call record exactly once. Runs in its
        own shielded task so tearing down the call can't cancel it halfway."""
        if not self.started_at:
            return  # call never got going (handshake failed): nothing to record
        if self._record_task is None:
            self._record_task = asyncio.create_task(self._build_and_save(reason))
        await asyncio.shield(self._record_task)

    async def _build_and_save(self, reason: str) -> None:
        try:
            record, source = await records.build_record(
                self.http, transcript=self.transcript, tool_calls=self.tool_log,
                handoff=self.tool_ctx.handoff, settings=self.settings(), end_reason=reason)
            avg = round(sum(self.response_times) / len(self.response_times)) if self.response_times else None
            with get_conn() as conn:
                saved = insert_call(
                    conn, started_at=self.started_at, ended_at=_now_iso(),
                    duration_s=round(time.perf_counter() - self._started_perf, 1), end_reason=reason,
                    record=record, transcript=self.transcript, tool_calls=self.tool_log,
                    handoff=self.tool_ctx.handoff, avg_response_ms=avg, extraction=source)
            log.info("saved %s (%s, extraction=%s)", saved["call_id"], reason, source)
            await self.send({"type": "call_record", "call": saved})
        except Exception as e:
            log.exception("could not save call record")
            await self.error("server", f"Could not save the call record: {e}")

    # ---------- inbound loops ----------
    async def _client_loop(self) -> None:
        try:
            while True:
                msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if (data := msg.get("bytes")) is not None:
                    secs = len(data) / (2 * config.MIC_SAMPLE_RATE)
                    if self.energy.update(data):
                        self.last_voiced_audio_s = self.audio_s + secs
                    self.audio_s += secs
                    with contextlib.suppress(Exception):
                        await self.dg.send(data)
                elif (text := msg.get("text")) is not None:
                    await self._handle_control(json.loads(text))
                    if self.closed:
                        return
        except (WebSocketDisconnect, RuntimeError):
            return

    async def _handle_control(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "end_call":
            await self._end_call("user")
        elif kind == "update_settings":
            changed = self._apply_settings(msg)
            if changed:
                log.info("settings updated mid-call: %s", {k: self.settings()[k] for k in changed})
            await self.send({"type": "settings_applied", "settings": self.settings(), "changed": changed})
        elif kind == "playback_done" and msg.get("response_id") == self.response_id:
            if self.response_task and not self.response_task.done():
                return  # still generating; a later audio_end will follow
            if self.end_after_response == self.response_id:
                await self._end_call(self.end_reason)
                return
            await self.set_state("Listening")
            self._arm_silence()

    async def _deepgram_loop(self) -> None:
        try:
            async for raw in self.dg:
                msg = json.loads(raw)
                if msg.get("type") == "Results":
                    await self._on_results(msg)
                elif msg.get("type") == "UtteranceEnd" and self.pending_final:
                    await self._finish_utterance("UtteranceEnd")
        except Exception as e:
            if not self.closing:
                await self.error("deepgram", f"Speech-to-text connection lost: {e}", fatal=True)
            return
        if not self.closing:
            await self.error("deepgram", "Speech-to-text connection closed", fatal=True)

    async def _endpoint_loop(self) -> None:
        """End the turn after LOCAL_ENDPOINT_MS of mic quiet, without waiting for Deepgram's
        speech_final / UtteranceEnd. After the quiet period we send Deepgram a Finalize so it
        flushes its buffer; the turn ends when that final result arrives (see _on_results), or
        here once Deepgram has transcribed past the last voiced audio, so no words are cut off."""
        quiet_s = config.LOCAL_ENDPOINT_MS / 1000
        while True:
            await asyncio.sleep(0.05)
            if self.ending or self.state != "Listening" or not (self.pending_final or self.interim_text):
                continue
            if self.response_task and not self.response_task.done():
                continue
            if time.perf_counter() - self.energy.last_voiced_t < quiet_s:
                continue
            if self.finalize_sent_t is None or self.energy.last_voiced_t > self.finalize_sent_t:
                self.finalize_sent_t = time.perf_counter()
                with contextlib.suppress(Exception):
                    await self.dg.send(stt.FINALIZE)
            if self.transcribed_until >= self.last_voiced_audio_s:
                await self._finish_utterance("local_silence", include_interim=True)

    async def _keepalive_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            with contextlib.suppress(Exception):
                await self.dg.send(stt.KEEPALIVE)

    # ---------- speech handling ----------
    async def _on_results(self, msg: dict) -> None:
        if self.ending:
            return
        alt = (msg.get("channel", {}).get("alternatives") or [{}])[0]
        text = (alt.get("transcript") or "").strip()
        is_final = bool(msg.get("is_final"))
        start = float(msg.get("start") or 0)
        self.transcribed_until = max(self.transcribed_until, start + float(msg.get("duration") or 0))
        if start < self.consumed_until - 0.01:
            # Overlaps audio already answered (e.g. Deepgram's late final after a local
            # endpoint): keep only words spoken after that turn ended.
            words = [w for w in alt.get("words") or [] if float(w.get("start", 0)) >= self.consumed_until - 0.02]
            text = " ".join(w.get("punctuated_word") or w.get("word", "") for w in words).strip()
        if is_final:
            self.interim_text = ""
        if text:
            if self.state in ("Thinking", "Speaking"):
                if not self._is_real_speech(text, is_final, alt.get("confidence", 1.0)):
                    log.info("Ignored possible noise while %s: %r (mic rms %.3f)",
                             self.state, text, self.energy.recent_mean())
                    return  # background noise or a stray word while Aria talks
                await self.interrupt()
            self.silence_stage = 0
            self._arm_silence()  # any speech restarts the 12 s silence countdown
            await self.send({"type": "transcript", "role": "user",
                             "text": " ".join([*self.pending_final, text]), "final": False})
            if is_final:
                self.pending_final.append(text)
            else:
                self.interim_text = text
        if msg.get("speech_final") and self.pending_final:
            await self._finish_utterance("speech_final")
        elif msg.get("from_finalize") and (self.pending_final or self.interim_text):
            await self._finish_utterance("finalize", include_interim=True)

    def _is_real_speech(self, text: str, is_final: bool, confidence: float) -> bool:
        words = len(text.split())
        enough_words = words >= config.BARGE_IN_MIN_WORDS or (is_final and len(text) >= 3)
        loud_enough = self.energy.recent_mean() >= config.BARGE_IN_MIN_RMS
        return enough_words and loud_enough and confidence >= 0.5

    async def _finish_utterance(self, trigger: str = "", include_interim: bool = False) -> None:
        if self.response_task and not self.response_task.done():
            await self.interrupt()  # folds an unspoken earlier reply's text back in
        parts = [*self.pending_final, self.interim_text] if include_interim else self.pending_final
        text = " ".join(p for p in parts if p).strip()
        self.pending_final = []
        self.interim_text = ""
        self.finalize_sent_t = None
        self.consumed_until = max(self.consumed_until, self.transcribed_until)
        if not text:
            return
        now = time.perf_counter()
        # Latency is measured from the last loud mic frame (true end of speech), which
        # includes Deepgram's endpointing wait, falling back to now if none is recent.
        voiced = self.energy.last_voiced_t
        self.speech_end_t = voiced if 0 < now - voiced < 3 else now
        self.final_t = now
        log.info("utterance ended by %s, %d ms after last loud mic frame", trigger, (now - self.speech_end_t) * 1000)
        if self.language_mode == "auto":
            self.lang = "hi" if is_hindi_or_hinglish(text) else "en"
        await self.send({"type": "transcript", "role": "user", "text": text, "final": True})
        self.transcript.append({"role": "user", "text": text, "ts": _now_iso()})
        self.start_response(user_text=text)

    async def interrupt(self) -> None:
        """Barge-in: stop generating and tell the browser to drop queued audio."""
        task, was_speaking = self.response_task, self.state == "Speaking"
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if was_speaking or task:
            await self.send({"type": "stop_audio", "response_id": self.response_id})
        if self.end_reason == "handoff" and self.end_after_response:
            asyncio.create_task(self._end_call("handoff"))  # transfer already arranged
            return
        self.end_after_response = None
        await self.set_state("Listening")

    # ---------- silence ----------
    def _arm_silence(self) -> None:
        self._disarm_silence()
        self.silence_task = asyncio.create_task(self._silence_timer())

    def _disarm_silence(self) -> None:
        if self.silence_task and not self.silence_task.done():
            self.silence_task.cancel()
        self.silence_task = None

    async def _silence_timer(self) -> None:
        await asyncio.sleep(config.SILENCE_TIMEOUT_S)
        if self.ending or self.pending_final or self.interim_text or self.state != "Listening":
            return
        self.silence_task = None
        if self.silence_stage == 0:
            self.silence_stage = 1
            self.start_response(fixed=prompts.SILENCE_CHECK_IN)
        else:
            self.end_reason = "silence"
            self.start_response(fixed=prompts.SILENCE_GOODBYE, end_call=True)

    # ---------- responses ----------
    def start_response(self, user_text: str | None = None, fixed: dict | None = None,
                       end_call: bool = False) -> None:
        self._disarm_silence()
        if self.response_task and not self.response_task.done():
            self.response_task.cancel()
        self.response_id += 1
        if end_call:
            self.end_after_response = self.response_id
        self.response_task = asyncio.create_task(
            self._respond(self.response_id, user_text, fixed[self.lang] if fixed else None))

    def _history_window(self) -> list[dict]:
        """Recent history, trimmed so it never starts mid tool-call exchange."""
        window = self.history[-config.MAX_HISTORY_MESSAGES:]
        while window and window[0]["role"] != "user":
            window = window[1:]
        return window

    async def _sentences(self, rid: int, user_text: str | None, fixed_text: str | None):
        if fixed_text:
            yield fixed_text
            return
        # Context for code-level checks (e.g. cancel needs Aria's repeat + the customer's yes).
        prior = [m for m in self.history[:-1] if m["role"] == "assistant" and m.get("content")]
        self.tool_ctx.last_user_text = user_text or ""
        self.tool_ctx.last_assistant_text = prior[-1]["content"] if prior else ""
        system = prompts.build_system_prompt(self.language_mode, self.custom_instructions,
                                             self.tone, self.reply_length)
        produced = False
        try:
            for _step in range(config.MAX_TOOL_STEPS):
                messages = [{"role": "system", "content": system}, *self._history_window()]
                tool_calls: list[llm.ToolCall] = []

                async def tokens():
                    async for ev in llm.stream_reply(self.http, messages, TOOL_SCHEMAS):
                        if isinstance(ev, str):
                            yield ev
                        else:
                            tool_calls.extend(ev)

                step_produced = False
                async for sentence in sentence_chunks(tokens()):
                    produced = step_produced = True
                    yield sentence
                if not tool_calls:
                    if self.end_reason == "handoff" and not step_produced:
                        yield prompts.HANDOFF_FALLBACK[self.lang]  # model went quiet after transferring
                    return
                if not produced:  # keep the line alive while tools + the next LLM call run
                    produced = True
                    yield prompts.TOOL_FILLER[self.lang]
                await self._run_tools(rid, tool_calls)
            yield prompts.LLM_FAILURE[self.lang]  # too many tool rounds
        except (llm.LLMError, httpx.HTTPError, json.JSONDecodeError) as e:
            await self.error("groq", f"Language model failed: {e}")
            if self.end_reason == "handoff":
                yield prompts.HANDOFF_FALLBACK[self.lang]
            elif not produced:
                yield prompts.LLM_FAILURE[self.lang]

    async def _run_tools(self, rid: int, calls: list["llm.ToolCall"]) -> None:
        results = []
        for call in calls:
            try:
                args = json.loads(call.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            result = run_tool(self.tool_ctx, call.name, args)
            log.info("tool %s(%s) -> %s", call.name, args, result.get("error") or "ok")
            self.tool_log.append({"name": call.name, "args": args, "result": result, "ts": _now_iso()})
            await self.send({"type": "tool_call", "response_id": rid, "name": call.name,
                             "args": args, "result": result})
            results.append((call, result))
        # Append the exchange atomically so history never holds a call without its result.
        self.history.append({"role": "assistant", "content": "",
                             "tool_calls": [c.as_message_part() for c in calls]})
        for call, result in results:
            self.history.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(result, ensure_ascii=False)})
        if self.tool_ctx.orders_changed:
            self.tool_ctx.orders_changed = False
            await self.send({"type": "orders_updated"})
        if self.tool_ctx.handoff and self.end_reason != "handoff":
            await self.send({"type": "handoff", **self.tool_ctx.handoff})
            self.end_reason = "handoff"
            self.end_after_response = rid  # hang up once the goodbye has played

    async def _tts_into(self, sentence: str, out: asyncio.Queue, voice_id: str, speed: float) -> None:
        language = "hi" if has_devanagari(sentence) or self.lang == "hi" else "en"
        try:
            async for pcm in tts.synthesize(self.http, sentence, language, voice_id, speed):
                await out.put(pcm)
        except Exception as e:  # report, keep the call alive
            await out.put(e)
        finally:
            await out.put(None)

    async def _respond(self, rid: int, user_text: str | None, fixed_text: str | None) -> None:
        await self.set_state("Thinking")
        if user_text:
            self.history.append({"role": "user", "content": user_text})
        spoken: list[str] = []
        first_audio = False
        ordered: asyncio.Queue = asyncio.Queue(maxsize=2)  # TTS lookahead of ~2 sentences
        tts_tasks: list[asyncio.Task] = []
        # Voice is fixed for this reply (changes apply to the next). Cartesia always renders at
        # 1.0: the Speed setting is applied in the browser with pitch-preserving playback, because
        # Cartesia's own speed control only changes full-sentence duration by ~3-8%.
        voice_id, speed = self.voice_id, 1.0
        reply_started_at: str | None = None
        reply_ms: int | None = None

        async def produce():
            try:
                async for sentence in self._sentences(rid, user_text, fixed_text):
                    q: asyncio.Queue = asyncio.Queue()
                    tts_tasks.append(asyncio.create_task(self._tts_into(sentence, q, voice_id, speed)))
                    await ordered.put((sentence, q))
            finally:
                await ordered.put(None)

        producer = asyncio.create_task(produce())
        first_sentence_t: float | None = None
        interrupted = False
        try:
            while (item := await ordered.get()) is not None:
                sentence, q = item
                first_sentence_t = first_sentence_t or time.perf_counter()
                reply_started_at = reply_started_at or _now_iso()
                await self.send({"type": "assistant_text", "response_id": rid, "text": sentence})
                spoken.append(sentence)
                while (chunk := await q.get()) is not None:
                    if isinstance(chunk, Exception):
                        await self.error("cartesia", f"Text-to-speech failed: {chunk}")
                        continue
                    if not first_audio:
                        first_audio = True
                        if user_text and self.speech_end_t:
                            t = time.perf_counter()
                            ms = round((t - self.speech_end_t) * 1000)
                            log.info("turn %d latency %d ms = STT endpointing %d + LLM first sentence %d + TTS first byte %d",
                                     rid, ms, (self.final_t - self.speech_end_t) * 1000,
                                     (first_sentence_t - self.final_t) * 1000, (t - first_sentence_t) * 1000)
                            await self.send({"type": "metrics", "response_id": rid, "response_time_ms": ms})
                            reply_ms = ms
                            self.response_times.append(ms)
                        await self.set_state("Speaking")
                    await self.send_audio(rid, chunk)
                await self.send({"type": "segment_end", "response_id": rid})
        except asyncio.CancelledError:
            interrupted = True
            raise
        finally:
            producer.cancel()
            for t in tts_tasks:
                t.cancel()
            if spoken:
                self.history.append({"role": "assistant", "content": " ".join(spoken)})
                self.transcript.append({"role": "assistant", "text": " ".join(spoken),
                                        "ts": reply_started_at or _now_iso(), "response_time_ms": reply_ms,
                                        "interrupted": interrupted})
            elif user_text and interrupted and self.history and self.history[-1]["content"] == user_text:
                # Cut off before saying anything: merge this text with the continuing speech.
                self.history.pop()
                self.pending_final.insert(0, user_text)
            await self.send({"type": "assistant_done", "response_id": rid, "interrupted": interrupted})
            if not interrupted:
                await self.send({"type": "audio_end", "response_id": rid})
                if self.end_after_response == rid:
                    asyncio.create_task(self._force_end_after(20))

    async def _force_end_after(self, seconds: float) -> None:
        """Hang up even if the browser never reports that the goodbye finished."""
        await asyncio.sleep(seconds)
        if not self.closed:
            await self._end_call(self.end_reason)
