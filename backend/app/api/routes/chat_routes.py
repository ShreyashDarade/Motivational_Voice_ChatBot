import json
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.request_guards import guard, provider_key
from app.companion.harness import chat_harness
from app.companion.prompts import companion_prompt
from app.core import metrics
from app.core.errors import AppError
from app.core.settings import settings
from app.providers import provider_registry as registry
from app.providers.provider_contract import TurnEnd
from app.schemas.conversation_schemas import ChatRequest

router = APIRouter()


@router.post("/api/chat", dependencies=[Depends(guard)])
async def chat(body: ChatRequest, request: Request, key: str = Depends(provider_key)) -> StreamingResponse:
    source = registry.provider(body.provider)
    last = body.turns[-1]
    if last.role != "user" or len(last.text) > settings.max_message_chars:
        raise AppError("bad_request", f"Keep a message under {settings.max_message_chars} characters.")
    reply = chat_harness.answer(source, key, body.model, [t.model_dump() for t in body.turns])
    first = await anext(reply)  # fail as a normal HTTP error while we still can

    async def events() -> AsyncIterator[str]:
        began, usage = time.monotonic(), TurnEnd()
        try:
            part = first
            while part is not None:
                if isinstance(part, TurnEnd):
                    usage = part
                else:
                    yield _sse(part)
                part = await anext(reply, None)
            yield _sse({"type": "done"})
        except AppError as exc:
            metrics.provider_errors.labels(source.id, exc.code).inc()
            yield _sse({"type": "error", **exc.body()})
        finally:
            await reply.aclose()
            request.app.state.usage.put(
                kind="chat", provider=source.id, prompt=companion_prompt.VERSION, seconds=round(time.monotonic() - began),
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
            )

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"
