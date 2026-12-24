"""Event distribution to live viewers.

In memory for a single process. With Redis, several API processes can serve
viewers of a game that runs in one of them.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Protocol

import redis.asyncio as redis

log = logging.getLogger("expedition.bus")
QUEUE_SIZE = 200


class Bus(Protocol):
    async def publish(self, channel: str, payload: str) -> None: ...

    def subscribe(self, channel: str) -> contextlib.AbstractAsyncContextManager[AsyncIterator[str]]: ...

    async def close(self) -> None: ...


class MemoryBus:
    def __init__(self) -> None:
        self._listeners: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    async def publish(self, channel: str, payload: str) -> None:
        for queue in list(self._listeners[channel]):
            if queue.full():  # a stalled viewer loses old turns instead of holding up the game
                queue.get_nowait()
            queue.put_nowait(payload)

    @contextlib.asynccontextmanager
    async def subscribe(self, channel: str):
        queue: asyncio.Queue[str] = asyncio.Queue(QUEUE_SIZE)
        self._listeners[channel].add(queue)

        async def stream() -> AsyncIterator[str]:
            while True:
                yield await queue.get()

        try:
            yield stream()
        finally:
            self._listeners[channel].discard(queue)

    async def close(self) -> None:
        self._listeners.clear()


class RedisBus:
    def __init__(self, url: str) -> None:
        self._redis = redis.from_url(url, decode_responses=True, protocol=2)

    async def publish(self, channel: str, payload: str) -> None:
        try:
            await self._redis.publish(f"expedition:{channel}", payload)
        except redis.RedisError:
            log.exception("could not publish to redis")  # viewers catch up from the database

    @contextlib.asynccontextmanager
    async def subscribe(self, channel: str):
        async with self._redis.pubsub() as pubsub:
            await pubsub.subscribe(f"expedition:{channel}")

            async def stream() -> AsyncIterator[str]:
                async for message in pubsub.listen():
                    if message["type"] == "message":
                        yield message["data"]

            yield stream()

    async def close(self) -> None:
        await self._redis.aclose()


def create_bus(url: str | None) -> Bus:
    return RedisBus(url) if url else MemoryBus()
