"""Usage events leave the request path through a bounded queue.

A slow or missing Redis can never delay someone's conversation: when the queue is full the
event is dropped and counted. Events hold counts only, never words, keys or addresses.
"""
import asyncio
import logging

from app.core import metrics

log = logging.getLogger(__name__)
STREAM = "usage"


class UsageQueue:
    def __init__(self, redis=None, size: int = 1000):
        self.redis = redis
        self.queue: asyncio.Queue[dict] = asyncio.Queue(size)
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    def put(self, **event) -> None:
        try:
            self.queue.put_nowait({k: v for k, v in event.items() if v is not None})
        except asyncio.QueueFull:
            metrics.usage_dropped.inc()

    async def _run(self) -> None:
        while True:
            event = await self.queue.get()
            provider = event.get("provider", "unknown")
            metrics.tokens.labels(provider, "input").inc(event.get("input_tokens", 0))
            metrics.tokens.labels(provider, "output").inc(event.get("output_tokens", 0))
            try:
                if self.redis:
                    await self.redis.xadd(STREAM, event, maxlen=100_000, approximate=True)
                else:
                    log.info("usage %s", event)
            except Exception as exc:
                metrics.usage_dropped.inc()
                log.warning("usage event not stored: %s", type(exc).__name__)
            finally:
                self.queue.task_done()

    async def stop(self) -> None:
        try:
            await asyncio.wait_for(self.queue.join(), 3)
        except asyncio.TimeoutError:
            log.warning("stopped with %d usage events unsent", self.queue.qsize())
        if self._task:
            self._task.cancel()
