"""The contract every voice provider meets. The rest of the app knows nothing provider-specific."""
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Protocol

from app.companion.guardrails.input_guardrail import Verdict


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    recommended: bool = False
    retires: str | None = None  # ISO date


@dataclass(frozen=True)
class Voice:
    id: str
    style: str = ""
    recommended: bool = False


@dataclass(frozen=True)
class Catalog:
    voice_models: list[Model]
    chat_models: list[Model]
    voices: list[Voice]

    def body(self) -> dict:
        return asdict(self)


# What a live session can report. `seq` fixes where a turn belongs in the conversation, because
# the transcript of what someone said often arrives after the reply has already started.
@dataclass(frozen=True)
class Audio:
    pcm: bytes
    seq: int


@dataclass(frozen=True)
class Transcript:
    role: str  # user | assistant
    seq: int
    text: str
    final: bool = False  # True: `text` is the whole turn, not an addition


@dataclass(frozen=True)
class Interrupted:
    pass


@dataclass(frozen=True)
class TurnEnd:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ResumeHandle:
    handle: str


@dataclass(frozen=True)
class Expiring:
    """The provider will close soon; the browser should reconnect."""


LiveEvent = Audio | Transcript | Interrupted | TurnEnd | ResumeHandle | Expiring


@dataclass(frozen=True)
class LiveOptions:
    model: str
    voice: str
    history: list[dict] = field(default_factory=list)
    resume: str | None = None
    preview: bool = False
    verdict: Verdict | None = None  # steering to start with, when a call picks up an earlier talk


class LiveConnection(Protocol):
    input_rate: int
    output_rate: int

    async def begin(self) -> None: ...
    async def send_audio(self, pcm: bytes) -> None: ...
    async def send_text(self, text: str, steering: str | None = None) -> None: ...
    async def redirect(self, steering: str) -> None: ...
    async def stop_reply(self, heard_ms: int | None) -> None: ...
    async def heard(self, heard_ms: int) -> None: ...
    def events(self) -> AsyncIterator[LiveEvent]: ...
    async def close(self) -> None: ...


class Provider(Protocol):
    id: str
    name: str

    async def catalog(self, key: str) -> Catalog: ...
    def chat(self, key: str, model: str, system: str, turns: list[dict]) -> AsyncGenerator[str | TurnEnd, None]: ...
    async def classify(self, key: str, system: str, text: str, schema: dict) -> dict: ...
    async def live(self, key: str, options: LiveOptions) -> LiveConnection: ...
