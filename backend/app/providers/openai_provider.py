import asyncio
import base64
import json
import re
from collections.abc import AsyncIterator

from websockets.exceptions import ConnectionClosed

from app.core.settings import settings
from app.companion.harness.conversation_context import instructions
from app.companion.prompts import companion_prompt as prompt
from app.core.errors import AppError, from_status
from app.providers import provider_transport as transport
from app.providers.provider_contract import (
    Audio, Catalog, Interrupted, LiveEvent, LiveOptions, Model, Transcript, TurnEnd, Voice,
)

REST = "https://api.openai.com/v1"
LIVE = "wss://api.openai.com/v1/realtime"

# OpenAI's model list carries no capabilities, so voice models are matched by name. gpt-live-*
# uses a different API and is refused on this one. Checked against the live API on 2027-01-01.
_TALK = re.compile(r"^gpt-realtime(-\d+(\.\d+)?)?(-mini)?$")
RECOMMENDED_VOICE_MODEL = "gpt-realtime-2.1"
CHAT_MODELS = ("gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra")
CHECK_MODEL = "gpt-6-luna"
TRANSCRIBER = "gpt-transcribe"
RETIRES = {"gpt-realtime-2": "2027-06-01", "gpt-realtime": "2027-01-20", "gpt-realtime-mini": "2027-01-20"}
VOICES = [
    Voice("marin", recommended=True), Voice("cedar", recommended=True),
    *(Voice(v) for v in ("alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse")),
]


def _auth(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


class OpenAILive:
    input_rate = output_rate = 24_000

    def __init__(self, ws, options: LiveOptions):
        self.ws, self.options = ws, options
        self.seqs: dict[str, int] = {}
        self.item: str | None = None  # the reply being spoken, or last spoken
        self.item_ms = 0.0
        self.responding = False
        self.reply_waiting = False

    async def _send(self, message: dict) -> None:
        try:
            await self.ws.send(json.dumps(message))
        except ConnectionClosed:
            pass  # events() reports why

    def _seq(self, item_id: str) -> int:
        return self.seqs.setdefault(item_id, len(self.seqs))

    async def _add(self, role: str, text: str) -> None:
        kind = "output_text" if role == "assistant" else "input_text"  # user and system
        item = {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}
        await self._send({"type": "conversation.item.create", "item": item})

    async def _reply(self) -> None:
        # Only one reply may run at a time, so a new one waits for the cancelled one to finish.
        if self.responding:
            self.reply_waiting = True
            await self._send({"type": "response.cancel"})
        else:
            self.responding = True
            await self._send({"type": "response.create"})

    async def begin(self) -> None:
        if self.options.preview:
            await self._add("user", prompt.VOICE_SAMPLE_LINE)
            await self._reply()
            return
        for turn in self.options.history:
            await self._add(turn["role"], turn["text"])
        if not self.options.history:
            await self._add("user", prompt.OPENING)
            await self._reply()

    async def send_audio(self, pcm: bytes) -> None:
        await self._send({"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode()})

    async def send_text(self, text: str, steering: str | None = None) -> None:
        await self._add("user", text)
        if steering:
            await self._add("system", steering)
        await self._reply()

    async def redirect(self, steering: str) -> None:
        await self._add("system", steering)
        await self._reply()

    async def stop_reply(self, heard_ms: int | None) -> None:
        if self.responding:
            await self._send({"type": "response.cancel"})
        if heard_ms is not None:
            await self.heard(heard_ms)

    async def heard(self, heard_ms: int) -> None:
        """Cut the stored reply to what was heard, so the model doesn't think it said the rest."""
        if self.item and heard_ms < self.item_ms:
            await self._send({
                "type": "conversation.item.truncate", "item_id": self.item,
                "content_index": 0, "audio_end_ms": max(0, heard_ms),
            })

    async def events(self) -> AsyncIterator[LiveEvent]:
        try:
            async for raw in self.ws:
                event = json.loads(raw)
                kind = event["type"]
                if kind == "input_audio_buffer.speech_started":
                    yield Interrupted()
                elif kind == "input_audio_buffer.committed":
                    self._seq(event["item_id"])  # hold this turn's place until its words arrive
                elif kind == "conversation.item.input_audio_transcription.completed":
                    if event.get("transcript", "").strip():
                        yield Transcript("user", self._seq(event["item_id"]), event["transcript"].strip(), True)
                elif kind == "response.created":
                    self.responding = True
                elif kind == "response.output_item.added":
                    self.item, self.item_ms = event["item"]["id"], 0.0
                    self._seq(self.item)
                elif kind == "response.output_audio.delta":
                    pcm = base64.b64decode(event["delta"])
                    self.item_ms += len(pcm) / 2 / self.output_rate * 1000
                    yield Audio(pcm, self._seq(event["item_id"]))
                elif kind == "response.output_audio_transcript.delta":
                    yield Transcript("assistant", self._seq(event["item_id"]), event["delta"])
                elif kind == "response.done":
                    self.responding = False
                    response = event["response"]
                    if response["status"] == "failed":
                        raise _failure((response.get("status_details") or {}).get("error") or {})
                    usage = response.get("usage") or {}
                    yield TurnEnd(usage.get("input_tokens", 0), usage.get("output_tokens", 0))
                    if self.reply_waiting:
                        self.reply_waiting = False
                        await self._reply()
                elif kind == "error":
                    error = event["error"]
                    # Losing a race (cancel after the reply ended, truncate past its end) is harmless.
                    if error.get("type") != "invalid_request_error":
                        raise _failure(error)
        except ConnectionClosed as exc:
            raise transport.closed_error("OpenAI", exc) from None

    async def close(self) -> None:
        await self.ws.close()


def _failure(error: dict) -> AppError:
    code = str(error.get("code") or error.get("type") or "")
    if "quota" in code or "rate_limit" in code or "billing" in code:
        return from_status("OpenAI", 429)
    if "api_key" in code:
        return from_status("OpenAI", 401)
    if "model" in code:
        return from_status("OpenAI", 404)
    return from_status("OpenAI", 503)


class OpenAI:
    id, name = "openai", "OpenAI"

    async def catalog(self, key: str) -> Catalog:
        page = await transport.get_json(self.name, f"{REST}/models", _auth(key))
        by_id = {m["id"]: m for m in page.get("data", [])}

        def model(mid: str, best: str) -> Model:
            return Model(mid, _label(mid), mid == best, (by_id[mid].get("shutdown_date") or RETIRES.get(mid) or "")[:10] or None)

        def order(mid: str) -> tuple:
            version = re.search(r"\d+(\.\d+)?", mid)
            return (mid != RECOMMENDED_VOICE_MODEL, mid in RETIRES, -float(version[0]) if version else 0, mid)

        talk = sorted((m for m in by_id if _TALK.match(m)), key=order)
        chat = [m for m in CHAT_MODELS if m in by_id]
        return Catalog(
            [model(m, RECOMMENDED_VOICE_MODEL) for m in talk],
            [model(m, chat[0]) for m in chat],
            VOICES,
        )

    async def chat(self, key: str, model: str, system: str, turns: list[dict]) -> AsyncIterator[str | TurnEnd]:
        body = {
            "model": model, "instructions": system, "store": False, "stream": True,
            "input": [{"role": t["role"], "content": t["text"]} for t in turns],
        }
        finished = False
        async for event in transport.post_sse(self.name, f"{REST}/responses", _auth(key), body):
            kind = event.get("type")
            if kind == "response.output_text.delta":
                yield event["delta"]
            elif kind in ("response.completed", "response.incomplete"):
                finished = True
                usage = event["response"].get("usage") or {}
                yield TurnEnd(usage.get("input_tokens", 0), usage.get("output_tokens", 0))
            elif kind == "response.failed":
                raise _failure(event["response"].get("error") or {})
            elif kind == "error":
                raise _failure(event.get("error") or event)
        if not finished:
            raise from_status(self.name, 503)

    async def classify(self, key: str, system: str, text: str, schema: dict) -> dict:
        strict = {"type": "json_schema", "name": "label", "strict": True, "schema": {**schema, "additionalProperties": False}}
        body = {
            "model": CHECK_MODEL, "instructions": system, "input": text, "store": False,
            "reasoning": {"effort": "none"}, "text": {"format": strict},
        }
        reply = await transport.post_json(self.name, f"{REST}/responses", _auth(key), body)
        return json.loads("".join(p.get("text", "") for item in reply["output"] for p in item.get("content") or []))

    async def live(self, key: str, options: LiveOptions) -> OpenAILive:
        ws = await transport.open_socket(self.name, f"{LIVE}?model={options.model}", _auth(key))
        pcm = {"type": "audio/pcm", "rate": OpenAILive.input_rate}
        session = {
            "type": "realtime",
            "output_modalities": ["audio"],
            "instructions": prompt.VOICE_SAMPLE if options.preview else instructions(options.verdict),
            "audio": {
                "input": {
                    "format": pcm,
                    "transcription": {"model": TRANSCRIBER},
                    "noise_reduction": {"type": "near_field"},
                    "turn_detection": {"type": "semantic_vad", "create_response": True, "interrupt_response": True},
                },
                "output": {"format": pcm, "voice": options.voice},
            },
        }
        try:
            async with asyncio.timeout(settings.connect_timeout_s):
                async for raw in ws:
                    event = json.loads(raw)
                    if event["type"] == "session.created":
                        await ws.send(json.dumps({"type": "session.update", "session": session}))
                    elif event["type"] == "session.updated":
                        return OpenAILive(ws, options)
                    elif event["type"] == "error":
                        await ws.close()
                        raise _failure(event["error"])
        except ConnectionClosed as exc:
            raise transport.closed_error(self.name, exc) from None
        except asyncio.TimeoutError:
            await ws.close()
        raise from_status(self.name, 504)


def _label(model_id: str) -> str:
    """gpt-realtime-2.1-mini -> GPT Realtime 2.1 Mini"""
    return " ".join("GPT" if p == "gpt" else p.capitalize() for p in model_id.split("-"))
