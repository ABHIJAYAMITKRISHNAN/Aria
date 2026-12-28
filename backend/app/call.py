"""One live voice call: browser mic -> Deepgram -> Groq -> Cartesia -> browser speaker.

Browser -> server messages
  binary                       PCM16 mono, 16 kHz mic audio
  {"type":"start","voice_id","speed"}   first message, starts the call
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
  {"type":"audio_end","response_id"}  no more audio for this response
  {"type":"stop_audio","response_id"} barge-in: drop queued audio now
  {"type":"error","source","message","fatal"}
  {"type":"call_ended","reason"}
"""
import asyncio
import contextlib
import json
import logging
import math
import re
import struct
import time
from array import array
from collections import deque

import httpx
from fastapi import WebSocket, WebSocketDisconnect

from app import config, llm, prompts, stt, tts
from app.text_utils import has_devanagari, sentence_chunks

log = logging.getLogger("aria.call")
VOICE_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class EnergyMeter:
    """Tracks mic loudness so soft background noise can't trigger a barge-in."""

    def __init__(self, threshold: float):
        self.threshold = threshold
        self.frames: deque[tuple[float, float]] = deque()
        self.last_voiced_t = 0.0

    def update(self, pcm: bytes) -> None:
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if not samples:
            return
        rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768
        now = time.perf_counter()
        self.frames.append((now, rms))
        while self.frames and now - self.frames[0][0] > 2.0:
            self.frames.popleft()
        if rms >= self.threshold:
            self.last_voiced_t = now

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
        self.energy = EnergyMeter(config.BARGE_IN_MIN_RMS)
        self.closed = False
        self.closing = False                  # set as soon as hang-up starts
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
        ]
        await self.send({"type": "ready", "sample_rate": config.TTS_SAMPLE_RATE})
        await self.send({"type": "status", "status": "Listening"})
        self.start_response(fixed=prompts.GREETING)
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await self._close()

    async def _handshake(self) -> None:
        if missing := config.missing_keys():
            raise RuntimeError(f"Server is missing API keys: {', '.join(missing)}")
        msg = json.loads(await asyncio.wait_for(self.ws.receive_text(), timeout=10))
        if msg.get("type") != "start":
            raise RuntimeError("Expected a start message")
        if isinstance(msg.get("voice_id"), str) and VOICE_ID_RE.match(msg["voice_id"]):
            self.voice_id = msg["voice_id"]
        with contextlib.suppress(TypeError, ValueError):
            self.speed = min(config.SPEED_MAX, max(config.SPEED_MIN, float(msg.get("speed", self.speed))))
        try:
            self.dg = await stt.connect_deepgram()
        except Exception as e:
            raise RuntimeError(f"Could not connect to Deepgram speech-to-text: {e}") from e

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
        await self.send({"type": "call_ended", "reason": reason})
        await self._close()

    # ---------- inbound loops ----------
    async def _client_loop(self) -> None:
        try:
            while True:
                msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if (data := msg.get("bytes")) is not None:
                    self.energy.update(data)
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
        elif kind == "playback_done" and msg.get("response_id") == self.response_id:
            if self.response_task and not self.response_task.done():
                return  # still generating; a later audio_end will follow
            if self.end_after_response == self.response_id:
                await self._end_call("silence")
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

    async def _keepalive_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            with contextlib.suppress(Exception):
                await self.dg.send(stt.KEEPALIVE)

    # ---------- speech handling ----------
    async def _on_results(self, msg: dict) -> None:
        alt = (msg.get("channel", {}).get("alternatives") or [{}])[0]
        text = (alt.get("transcript") or "").strip()
        is_final = bool(msg.get("is_final"))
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
        if msg.get("speech_final") and self.pending_final:
            await self._finish_utterance("speech_final")

    def _is_real_speech(self, text: str, is_final: bool, confidence: float) -> bool:
        words = len(text.split())
        enough_words = words >= config.BARGE_IN_MIN_WORDS or (is_final and len(text) >= 3)
        loud_enough = self.energy.recent_mean() >= config.BARGE_IN_MIN_RMS
        return enough_words and loud_enough and confidence >= 0.5

    async def _finish_utterance(self, trigger: str = "") -> None:
        if self.response_task and not self.response_task.done():
            await self.interrupt()  # folds an unspoken earlier reply's text back in
        text = " ".join(self.pending_final).strip()
        self.pending_final = []
        if not text:
            return
        now = time.perf_counter()
        # Latency is measured from the last loud mic frame (true end of speech), which
        # includes Deepgram's endpointing wait, falling back to now if none is recent.
        voiced = self.energy.last_voiced_t
        self.speech_end_t = voiced if 0 < now - voiced < 3 else now
        self.final_t = now
        log.info("utterance ended by %s, %d ms after last loud mic frame", trigger, (now - self.speech_end_t) * 1000)
        self.lang = "hi" if has_devanagari(text) else "en"
        await self.send({"type": "transcript", "role": "user", "text": text, "final": True})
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
        if self.pending_final or self.state != "Listening":
            return
        self.silence_task = None
        if self.silence_stage == 0:
            self.silence_stage = 1
            self.start_response(fixed=prompts.SILENCE_CHECK_IN)
        else:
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

    async def _sentences(self, user_text: str | None, fixed_text: str | None):
        if fixed_text:
            yield fixed_text
            return
        messages = [{"role": "system", "content": prompts.SYSTEM_PROMPT},
                    *self.history[-config.MAX_HISTORY_MESSAGES:]]
        produced = False
        try:
            async for sentence in sentence_chunks(llm.stream_reply(self.http, messages)):
                produced = True
                yield sentence
        except (llm.LLMError, httpx.HTTPError, json.JSONDecodeError) as e:
            await self.error("groq", f"Language model failed: {e}")
            if not produced:
                yield prompts.LLM_FAILURE[self.lang]

    async def _tts_into(self, sentence: str, out: asyncio.Queue) -> None:
        language = "hi" if has_devanagari(sentence) or self.lang == "hi" else "en"
        try:
            async for pcm in tts.synthesize(self.http, sentence, language, self.voice_id, self.speed):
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

        async def produce():
            try:
                async for sentence in self._sentences(user_text, fixed_text):
                    q: asyncio.Queue = asyncio.Queue()
                    tts_tasks.append(asyncio.create_task(self._tts_into(sentence, q)))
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
                        await self.set_state("Speaking")
                    await self.send_audio(rid, chunk)
        except asyncio.CancelledError:
            interrupted = True
            raise
        finally:
            producer.cancel()
            for t in tts_tasks:
                t.cancel()
            if spoken:
                self.history.append({"role": "assistant", "content": " ".join(spoken)})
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
            await self._end_call("silence")
