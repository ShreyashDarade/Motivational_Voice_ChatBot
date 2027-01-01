import asyncio
import base64
import json
from collections.abc import AsyncIterator

from websockets.exceptions import ConnectionClosed

from app.core.settings import settings
from app.companion.harness.conversation_context import instructions, with_transcript
from app.companion.prompts import companion_prompt as prompt
from app.core.errors import AppError, from_status
from app.providers import provider_transport as transport
from app.providers.provider_contract import (
    Audio, Catalog, Expiring, Interrupted, LiveEvent, LiveOptions, Model, ResumeHandle, Transcript, TurnEnd, Voice,
)

HOST = "generativelanguage.googleapis.com"
REST = f"https://{HOST}/v1beta"
LIVE = f"wss://{HOST}/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"

# Google returns no supported methods for its own recommended model, so it is named here.
# Checked against the live API on 2027-01-01.
LIVE_UNLISTED = {"gemini-live-1"}
LIVE_EXCLUDED = ("translate", "transcribe", "robotics", "duplex")
RECOMMENDED_VOICE_MODEL = "gemini-live-1"
CHAT_MODELS = (  # first match is the default
    "gemini-3.5-flash-lite", "gemini-helium", "gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen", "gemini-3.8-flash",
)
# Earliest shutdown dates from Google's deprecations page; the API doesn't return them.
RETIRES = {"gemini-2.5-flash-native-audio-preview-12-2025": "2027-03-31"}

# Gemini 2.5 and later filter nothing unless asked. Dangerous content blocks only at the highest
# level: someone saying they want to die needs an answer, not an empty reply.
SAFETY = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"},
]
# Limits are per model, so a busy first choice doesn't leave someone unchecked.
CHECK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")  # the second retires 2027-05-07
CHECK_MODEL_S = 3

VOICES = [Voice(*v) for v in (
    ("Aoede", "breezy", True), ("Sulafat", "warm", True), ("Achird", "friendly"), ("Vindemiatrix", "gentle"),
    ("Achernar", "soft"), ("Gacrux", "mature"), ("Charon", "informative"), ("Kore", "firm"), ("Puck", "upbeat"),
    ("Zephyr", "bright"), ("Algieba", "smooth"), ("Despina", "smooth"), ("Algenib", "gravelly"), ("Alnilam", "firm"),
    ("Autonoe", "bright"), ("Callirrhoe", "easy-going"), ("Enceladus", "breathy"), ("Erinome", "clear"),
    ("Fenrir", "excitable"), ("Iapetus", "clear"), ("Laomedeia", "upbeat"), ("Leda", "youthful"), ("Orus", "firm"),
    ("Pulcherrima", "forward"), ("Rasalgethi", "informative"), ("Sadachbia", "lively"),
    ("Sadaltager", "knowledgeable"), ("Schedar", "even"), ("Umbriel", "easy-going"), ("Zubenelgenubi", "casual"),
)]


class GeminiLive:
    input_rate, output_rate = 16_000, 24_000

    def __init__(self, ws, options: LiveOptions):
        self.ws, self.options = ws, options
        self.turn = 0
        self.replying = False
        self.skipping = False  # the person pressed Stop: drop the rest of this reply

    async def _send(self, message: dict) -> None:
        try:
            await self.ws.send(json.dumps(message))
        except ConnectionClosed:
            pass  # events() reports why

    async def begin(self) -> None:
        if self.options.preview:
            await self.send_text(prompt.VOICE_SAMPLE_LINE)
        elif not self.options.history and not self.options.resume:
            await self.send_text(prompt.OPENING)

    async def send_audio(self, pcm: bytes) -> None:
        data = base64.b64encode(pcm).decode()
        await self._send({"realtimeInput": {"audio": {"data": data, "mimeType": f"audio/pcm;rate={self.input_rate}"}}})

    async def send_text(self, text: str, steering: str | None = None) -> None:
        # clientContent, unlike realtimeInput.text, also interrupts a reply in progress.
        await self._send({"clientContent": {"turns": [{"role": "user", "parts": [{"text": t} for t in (text, _note(steering)) if t]}], "turnComplete": True}})

    async def redirect(self, steering: str) -> None:
        await self.send_text(_note(steering))

    async def stop_reply(self, heard_ms: int | None) -> None:
        self.skipping = self.replying  # the API has no cancel message; a finished reply needs none

    async def heard(self, heard_ms: int) -> None:
        pass  # Gemini trims its own history when interrupted

    async def events(self) -> AsyncIterator[LiveEvent]:
        try:
            async for raw in self.ws:
                message = json.loads(raw)
                if "goAway" in message:
                    yield Expiring()
                update = message.get("sessionResumptionUpdate") or {}
                if update.get("resumable") and update.get("newHandle"):
                    yield ResumeHandle(update["newHandle"])
                content = message.get("serverContent") or {}
                if "modelTurn" in content or "outputTranscription" in content:
                    self.replying = True
                if text := (content.get("inputTranscription") or {}).get("text"):
                    yield Transcript("user", self.turn * 2, text)
                if not self.skipping:
                    if text := (content.get("outputTranscription") or {}).get("text"):
                        yield Transcript("assistant", self.turn * 2 + 1, text)
                    for part in (content.get("modelTurn") or {}).get("parts", []):
                        if data := (part.get("inlineData") or {}).get("data"):
                            yield Audio(base64.b64decode(data), self.turn * 2 + 1)
                if content.get("interrupted"):
                    yield Interrupted()
                if content.get("turnComplete"):
                    usage = message.get("usageMetadata") or {}
                    self.turn += 1
                    self.replying = self.skipping = False
                    yield TurnEnd(usage.get("promptTokenCount", 0), usage.get("responseTokenCount", 0))
        except ConnectionClosed as exc:
            raise transport.closed_error("Gemini", exc) from None

    async def close(self) -> None:
        await self.ws.close()


def _note(steering: str | None) -> str:
    """A live session takes no new system text, so steering is a marked note beside the message."""
    return f"<now>\n{steering}\n</now>" if steering else ""


class Gemini:
    id, name = "gemini", "Gemini"

    async def catalog(self, key: str) -> Catalog:
        models, token = [], None
        while True:
            params = {"pageSize": 1000} | ({"pageToken": token} if token else {})
            page = await transport.get_json(self.name, f"{REST}/models", {"x-goog-api-key": key}, params)
            models += page.get("models", [])
            if not (token := page.get("nextPageToken")):
                break
        by_id = {m["name"].removeprefix("models/"): m for m in models}

        def can_talk(mid: str) -> bool:
            methods = by_id[mid].get("supportedGenerationMethods") or []
            return ("bidiGenerateContent" in methods or mid in LIVE_UNLISTED) and not any(x in mid for x in LIVE_EXCLUDED)

        def model(mid: str, best: str) -> Model:
            return Model(mid, by_id[mid].get("displayName") or mid, mid == best, RETIRES.get(mid))

        talk = sorted((m for m in by_id if can_talk(m)), key=lambda m: (m != RECOMMENDED_VOICE_MODEL, m in RETIRES, _newest(m)))
        chat = [m for m in CHAT_MODELS if m in by_id]
        return Catalog(
            [model(m, RECOMMENDED_VOICE_MODEL) for m in talk],
            [model(m, chat[0]) for m in chat],
            VOICES,
        )

    async def chat(self, key: str, model: str, system: str, turns: list[dict]) -> AsyncIterator[str | TurnEnd]:
        roles = {"user": "user", "assistant": "model"}
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": roles[t["role"]], "parts": [{"text": t["text"]}]} for t in turns],
            "safetySettings": SAFETY,
        }
        usage: dict = {}
        said, finish = False, None
        url = f"{REST}/models/{model}:streamGenerateContent?alt=sse"
        async for chunk in transport.post_sse(self.name, url, {"x-goog-api-key": key}, body):
            if "error" in chunk:
                raise from_status(self.name, chunk["error"].get("code", 500), chunk["error"].get("message", ""))
            usage = chunk.get("usageMetadata") or usage
            for candidate in chunk.get("candidates", [])[:1]:
                finish = candidate.get("finishReason") or finish
                for part in (candidate.get("content") or {}).get("parts", []):
                    if part.get("text") and not part.get("thought"):
                        said = True
                        yield part["text"]
        if not said:
            raise AppError("blocked", "Gemini wouldn't answer that message. Try putting it another way.", 422)
        if finish not in ("STOP", "MAX_TOKENS"):
            raise AppError("cut", "Gemini stopped partway through. Send your message again.", 502, True)
        yield TurnEnd(usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0))

    async def classify(self, key: str, system: str, text: str, schema: dict) -> dict:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "responseMimeType": "application/json", "responseSchema": schema,
                "thinkingConfig": {"thinkingLevel": "minimal"},
            },
        }
        for model in CHECK_MODELS:
            try:
                async with asyncio.timeout(CHECK_MODEL_S):
                    reply = await transport.post_json(self.name, f"{REST}/models/{model}:generateContent", {"x-goog-api-key": key}, body)
                break
            except (AppError, TimeoutError) as exc:
                if model == CHECK_MODELS[-1] or not getattr(exc, "retryable", True):
                    raise
        candidate = (reply.get("candidates") or [{}])[0]
        return json.loads("".join(p.get("text", "") for p in candidate["content"]["parts"]))

    async def live(self, key: str, options: LiveOptions) -> GeminiLive:
        ws = await transport.open_socket(self.name, LIVE, {"x-goog-api-key": key})
        system = prompt.VOICE_SAMPLE if options.preview else with_transcript(instructions(options.verdict), [] if options.resume else options.history)
        generation = {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": options.voice}}},
        }
        if "extended-thinking" in options.model:
            generation["thinkingConfig"] = {"thinkingLevel": "low"}  # refused without one
        setup = {
            "model": f"models/{options.model}",
            "generationConfig": generation,
            "systemInstruction": {"parts": [{"text": system}]},
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
            "contextWindowCompression": {"slidingWindow": {}},  # lifts the 15-minute limit
            "sessionResumption": {"handle": options.resume} if options.resume else {},
        }
        try:
            await ws.send(json.dumps({"setup": setup}))
            first = json.loads(await asyncio.wait_for(ws.recv(), settings.connect_timeout_s))
        except ConnectionClosed as exc:
            raise transport.closed_error(self.name, exc) from None
        except asyncio.TimeoutError:
            await ws.close()
            raise from_status(self.name, 504) from None
        if "setupComplete" not in first:
            await ws.close()
            raise from_status(self.name, 400)
        return GeminiLive(ws, options)


def _newest(model_id: str) -> tuple:
    """Sort key: higher version first, then shorter name."""
    digits = next((p for p in model_id.split("-") if p.replace(".", "").isdigit()), "0")
    return (-float(digits), len(model_id))
