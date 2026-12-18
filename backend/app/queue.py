"""Queue abstraction for the streaming ingest. `asyncio` backend is the default; `redis` (Redis Streams consumer groups:
XADD / XREADGROUP / XACK, XAUTOCLAIM to re-deliver from crashed workers) is the scale path and is intentionally NOT implemented here."""
from __future__ import annotations
import asyncio
from typing import Any, Optional, Protocol

from app.config import settings


class Queue(Protocol):
    async def put(self, item: Any) -> None: ...
    async def get(self) -> Any: ...
    async def get_with_timeout(self, timeout: Optional[float]) -> Any: ...
    async def ack(self, item: Any) -> None: ...
    def qsize(self) -> int: ...


class AsyncioQueue:
    """Bounded asyncio.Queue: `put` blocks when full, which is the backpressure that stops the decoder racing ahead of the VLM."""

    def __init__(self, maxsize: int = 0) -> None:
        self.q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)

    async def put(self, item: Any) -> None:
        await self.q.put(item)

    async def get(self) -> Any:
        return await self.q.get()

    async def get_with_timeout(self, timeout: Optional[float]) -> Any:
        """Next item, or None if `timeout` seconds pass first."""
        try:
            return await asyncio.wait_for(self.q.get(), timeout)
        except asyncio.TimeoutError:
            return None

    async def ack(self, item: Any) -> None:       # no-op in memory; a real broker would XACK here
        return None

    def qsize(self) -> int:
        return self.q.qsize()


def make_queue(name: str, maxsize: int = 0) -> Queue:
    if settings.queue_backend == "redis":
        raise NotImplementedError("QUEUE_BACKEND=redis is the documented scale path (Redis Streams); only 'asyncio' is implemented")
    return AsyncioQueue(maxsize)
