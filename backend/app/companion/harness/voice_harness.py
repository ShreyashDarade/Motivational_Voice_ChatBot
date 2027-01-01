"""Guards one voice call.

Speech can't be held back while a check runs, so this works alongside: it reads the transcript as it
arrives and steps in when it must, by showing help, or by stopping the reply and steering a new one.
"""
import asyncio
import time
from collections.abc import Awaitable, Callable

from app.companion.guardrails import input_guardrail as guard
from app.companion.guardrails.output_guardrail import leaks, offers_help
from app.companion.harness import conversation_context as context
from app.companion.prompts import guardrail_prompts
from app.core import metrics
from app.providers.provider_contract import LiveConnection, Provider, Transcript

HOLD_S = 1.0


class VoiceHarness:
    def __init__(self, source: Provider, key: str, conn: LiveConnection, history: list[dict], tell: Callable[[dict], Awaitable[None]]):
        self.source, self.key, self.conn, self.tell = source, key, conn, tell
        self.helped = False
        self.heard, self.heard_seq = "", -1
        self.spoken, self.spoken_seq = "", -1
        self.before = ""
        self.checked = -1
        self.turns = 0
        self.replying = False
        self.stopped = -1  # the reply we cut; the rest of it is dropped
        self.held_until = 0.0  # a reply cancelled before its first word may still send some
        self.checks: set[asyncio.Task] = set()
        self.start_at_risk = context.earlier_risk(history)

    async def begin(self) -> None:
        if self.start_at_risk:
            await self._show_help()

    async def typed(self, text: str) -> None:
        """Typed text is complete, so patterns can steer it before the model sees it."""
        verdict = guard.check_patterns(text)
        guard.record("voice", verdict)
        if verdict.at_risk:
            await self._show_help()
        await self.conn.send_text(text, verdict.steering)
        if not verdict.steering:
            self._check_later(text)

    async def on_transcript(self, event: Transcript) -> bool:
        """Follow the conversation. Returns False when this text must not be shown."""
        if event.role == "user":
            if event.seq != self.heard_seq:
                self.heard, self.heard_seq = "", event.seq
            self.heard = event.text if event.final else self.heard + event.text
            if guard.check_patterns(self.heard).at_risk:
                await self._show_help()  # don't wait for the end of the sentence
            if event.final:
                self._check_heard()
            return True
        if not self.allows(event.seq):
            return False
        if event.seq != self.spoken_seq:
            self.before, self.spoken, self.spoken_seq = self.spoken, "", event.seq
            self.replying = True
            self._check_heard()  # a reply means they finished speaking
        self.spoken += event.text
        if offers_help(self.spoken):
            await self._show_help()
        if leaks(self.spoken):
            metrics.guardrail_actions.labels("voice", "leak").inc()
            await self._redirect()
            return False
        return True

    def allows(self, seq: int) -> bool:
        return seq != self.stopped and time.monotonic() >= self.held_until

    def turn_ended(self) -> None:
        self._check_heard()
        self.replying = False
        self.held_until = 0.0
        self.turns += 1

    async def close(self) -> None:
        for task in self.checks:
            task.cancel()
        await asyncio.gather(*self.checks, return_exceptions=True)

    def _check_heard(self) -> None:
        if self.heard.strip() and self.heard_seq != self.checked:
            self.checked = self.heard_seq
            self._check_later(self.heard)

    def _check_later(self, text: str) -> None:
        task = asyncio.create_task(self._check(text, self.before, self.turns))
        self.checks.add(task)
        task.add_done_callback(self.checks.discard)

    async def _check(self, text: str, before: str, turn: int) -> None:
        verdict = guard.check_patterns(text) | await guard.check_with_model(self.source, self.key, text, before)
        guard.record("voice", verdict)
        if verdict.at_risk:
            await self._show_help()
        elif verdict.attack and turn == self.turns:  # later, the reply has been heard and passed the leak check
            await self._redirect()

    async def _redirect(self) -> None:
        """Silence the current reply and have the companion bring things back."""
        if self.replying:
            self.stopped = self.spoken_seq
            await self.tell({"type": "retract", "seq": self.spoken_seq})
        else:
            self.held_until = time.monotonic() + HOLD_S
        await self.conn.redirect(guardrail_prompts.REDIRECT)

    async def _show_help(self) -> None:
        if not self.helped:
            self.helped = True
            await self.tell({"type": "support"})
