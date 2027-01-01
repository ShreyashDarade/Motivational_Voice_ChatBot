"""One typed message, from arrival to answer.

The reply and the safety check start together, and nothing is shown until the check is back, so
safety costs almost no waiting. If the check finds something, the first reply is thrown away
unseen and written again with steering.
"""
import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing

from app.companion.guardrails import input_guardrail as guard
from app.companion.guardrails.output_guardrail import leaks, offers_help
from app.companion.harness import conversation_context as context
from app.companion.prompts import guardrail_prompts
from app.companion.prompts.care_replies import care_reply
from app.core import metrics
from app.core.errors import AppError, from_status
from app.providers.provider_contract import Provider, TurnEnd

FIRST_WORDS_S = 25
FIRST_WORDS_AT_RISK_S = 8  # then the built-in answer, so nobody in danger waits on a slow provider


async def answer(source: Provider, key: str, model: str, turns: list[dict]) -> AsyncIterator[dict | TurnEnd]:
    turns = context.trim(turns)
    asked = turns[-1]["text"]
    before = next((t["text"] for t in reversed(turns[:-1]) if t["role"] == "assistant"), "")
    verdict = guard.check_patterns(asked) | guard.Verdict(at_risk=context.earlier_risk(turns))
    if verdict.at_risk:
        yield {"type": "support"}  # before anything that could be slow or fail

    draft = source.chat(key, model, context.instructions(verdict), turns)
    first = asyncio.create_task(anext(draft))
    check = asyncio.create_task(guard.check_with_model(source, key, asked, before))
    try:
        found = verdict | await check
        if found.at_risk and not verdict.at_risk:
            yield {"type": "support"}
        guard.record("chat", found)
        if found.steering != verdict.steering:
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
            await draft.aclose()
            draft = source.chat(key, model, context.instructions(found), turns)
            first = asyncio.create_task(anext(draft))
        said, helped = "", found.at_risk
        try:
            async with aclosing(draft):
                try:
                    part = await asyncio.wait_for(first, FIRST_WORDS_AT_RISK_S if found.at_risk else FIRST_WORDS_S)
                except TimeoutError:
                    raise from_status(source.name, 504) from None
                while True:
                    if isinstance(part, TurnEnd):
                        yield part
                        return
                    said += part
                    if leaks(said):
                        metrics.guardrail_actions.labels("chat", "leak").inc()
                        yield {"type": "replace", "text": guardrail_prompts.LEAK_REPLACEMENT}
                        return
                    yield {"type": "delta", "text": part}
                    if not helped and offers_help(said):
                        helped = True
                        yield {"type": "support"}
                    part = await anext(draft)
        except AppError as exc:
            if not found.at_risk:
                if found.unchecked and exc.retryable:
                    yield {"type": "support"}  # we could neither check nor answer: don't leave only an error
                raise
            metrics.guardrail_actions.labels("chat", "fallback").inc()
            yield {"type": "replace", "text": care_reply(asked, found.language)}
    finally:
        check.cancel()
        first.cancel()
        await asyncio.gather(check, first, return_exceptions=True)
        await draft.aclose()
