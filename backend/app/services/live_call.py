"""One voice call: browser socket on one side, provider socket on the other.

Nothing about a call outlives it. If this instance goes away, the browser reconnects to any
other one and sends the conversation so far, so there is no shared session state to lose.
"""
import asyncio
import json
import logging
import time

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.companion.guardrails.input_guardrail import Verdict
from app.companion.harness import conversation_context as context
from app.companion.harness.voice_harness import VoiceHarness
from app.companion.prompts import companion_prompt
from app.core import metrics
from app.core.settings import settings
from app.core.errors import AppError
from app.providers import provider_registry as registry
from app.providers.provider_contract import (
    Audio, Expiring, Interrupted, LiveConnection, LiveOptions, ResumeHandle, Transcript, TurnEnd,
)
from app.schemas.conversation_schemas import StartCall

log = logging.getLogger(__name__)
MAX_CHUNK = 64 * 1024
BAD_START = AppError("bad_request", "The call couldn't start. Reload the page and try again.")


class LiveCall:
    def __init__(self, browser: WebSocket, visitor: str, limiter, usage):
        self.browser, self.visitor, self.limiter, self.usage = browser, visitor, limiter, usage
        self.mic: asyncio.Queue[bytes] = asyncio.Queue(50)  # about 2 s of speech
        self.provider_id = "unknown"
        self.harness: VoiceHarness | None = None
        self.tokens = [0, 0]

    async def run(self) -> None:
        began, outcome, call, conn, lease = time.monotonic(), "ended", None, None, None
        try:
            start = await self._read_start()
            source = registry.provider(start.provider)
            self.provider_id = source.id
            call = await self.limiter.acquire_call(self.visitor)
            lease = asyncio.create_task(self.limiter.keep_call(self.visitor, call))
            metrics.live_active.labels(source.id).inc()
            history = context.trim([t.model_dump() for t in start.history])
            verdict = Verdict(at_risk=context.earlier_risk(history))
            options = LiveOptions(start.model, start.voice, history, start.resume, start.preview, verdict)
            opened = time.monotonic()
            conn = await source.live(start.key, options)
            metrics.live_connect.labels(source.id).observe(time.monotonic() - opened)
            await self.browser.send_json({"type": "ready", "inputRate": conn.input_rate, "outputRate": conn.output_rate})
            if not start.preview:
                self.harness = VoiceHarness(source, start.key, conn, history, self.browser.send_json)
                await self.harness.begin()
            await conn.begin()
            await self._relay(conn)
        except WebSocketDisconnect:
            pass
        except AppError as exc:
            outcome = exc.code
            metrics.provider_errors.labels(self.provider_id, exc.code).inc()
            await self._fail(exc)
        except Exception:
            outcome = "internal"
            log.exception("live call failed")
            await self._fail(AppError("internal", "Something went wrong on our side. Try again.", 500, True))
        finally:
            if self.harness:
                await self.harness.close()
            if call:
                lease.cancel()
                metrics.live_active.labels(self.provider_id).dec()
                metrics.live_calls.labels(self.provider_id, outcome).inc()
                await self.limiter.release_call(self.visitor, call)
                self.usage.put(
                    kind="voice", provider=self.provider_id, outcome=outcome, prompt=companion_prompt.VERSION,
                    seconds=round(time.monotonic() - began), input_tokens=self.tokens[0], output_tokens=self.tokens[1],
                )
            if conn:  # last: a provider's slow goodbye mustn't keep this person's line busy
                await conn.close()

    async def _read_start(self) -> StartCall:
        try:
            raw = await asyncio.wait_for(self.browser.receive_text(), settings.start_timeout_s)
            return StartCall.model_validate_json(raw)
        except (asyncio.TimeoutError, ValidationError, KeyError):
            raise BAD_START from None

    async def _relay(self, conn: LiveConnection) -> None:
        """Run both directions until either side finishes, then stop the rest."""
        tasks = [
            asyncio.create_task(self._from_browser(conn)),
            asyncio.create_task(self._send_mic(conn)),
            asyncio.create_task(self._to_browser(conn)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, timeout=settings.max_call_s, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                await self.browser.send_json({"type": "expiring"})
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _from_browser(self, conn: LiveConnection) -> None:
        while True:
            message = await self.browser.receive()
            if message["type"] == "websocket.disconnect":
                return
            if pcm := message.get("bytes"):
                if len(pcm) > MAX_CHUNK or len(pcm) % 2:
                    raise BAD_START
                if self.mic.full():  # old speech is worthless; keep the newest
                    self.mic.get_nowait()
                    metrics.audio_dropped.labels(self.provider_id).inc()
                self.mic.put_nowait(pcm)
                continue
            try:
                event = json.loads(message.get("text") or "")
                kind = event["type"]
                if kind == "text":
                    text = str(event["text"]).strip()[: settings.max_message_chars]
                    if text and self.harness:
                        await self.harness.typed(text)
                elif kind == "stop":
                    await conn.stop_reply(int(event["heardMs"]) if event.get("heardMs") is not None else None)
                elif kind == "heard":
                    await conn.heard(int(event["ms"]))
                elif kind == "latency":
                    metrics.voice_latency.labels(self.provider_id).observe(min(max(float(event["ms"]) / 1000, 0), 30))
                elif kind == "end":
                    return
            except (ValueError, KeyError, TypeError):
                continue  # one malformed message shouldn't end a call

    async def _send_mic(self, conn: LiveConnection) -> None:
        while True:
            await conn.send_audio(await self.mic.get())

    async def _to_browser(self, conn: LiveConnection) -> None:
        last_seq = None
        async for event in conn.events():
            match event:
                case Audio(pcm, seq):
                    if self.harness and not self.harness.allows(seq):
                        continue
                    if seq != last_seq:
                        last_seq = seq
                        await self.browser.send_json({"type": "reply", "seq": seq})
                    await self.browser.send_bytes(pcm)
                case Transcript(role, seq, text, final):
                    if self.harness and not await self.harness.on_transcript(event):
                        continue
                    await self.browser.send_json({"type": "transcript", "role": role, "seq": seq, "text": text, "final": final})
                case Interrupted():
                    await self.browser.send_json({"type": "interrupted"})
                case TurnEnd(used_in, used_out):
                    if self.harness:
                        self.harness.turn_ended()
                    self.tokens[0] += used_in
                    self.tokens[1] += used_out
                    await self.browser.send_json({"type": "turn_end"})
                case ResumeHandle(handle):
                    await self.browser.send_json({"type": "resume", "handle": handle})
                case Expiring():
                    await self.browser.send_json({"type": "expiring"})
        raise AppError("provider_down", "The voice service ended the call.", 502, True)

    async def _fail(self, exc: AppError) -> None:
        try:
            await self.browser.send_json({"type": "error", **exc.body()})
            await self.browser.close(4000)
        except (RuntimeError, WebSocketDisconnect):
            pass  # the browser already left
