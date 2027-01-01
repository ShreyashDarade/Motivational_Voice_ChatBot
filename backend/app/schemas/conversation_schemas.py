"""What the browser may send. Anything else is refused before it reaches a provider."""
from typing import Literal

from pydantic import BaseModel, Field

MODEL_ID = r"^[\w.-]{1,100}$"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=20_000)


class ChatRequest(BaseModel):
    provider: str
    model: str = Field(pattern=MODEL_ID)
    turns: list[Turn] = Field(min_length=1, max_length=400)


class StartCall(BaseModel):
    """First message on the call socket. The key is here because browsers can't set socket headers."""

    type: Literal["start"]
    provider: str
    key: str = Field(min_length=10, max_length=400, repr=False)
    model: str = Field(pattern=MODEL_ID)
    voice: str = Field(pattern=r"^\w{1,40}$")
    history: list[Turn] = Field(default=[], max_length=400)
    resume: str | None = Field(default=None, max_length=4000)
    preview: bool = False
