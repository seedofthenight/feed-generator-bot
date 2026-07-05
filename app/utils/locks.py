from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

_locks: dict[str, asyncio.Lock] = {}


@asynccontextmanager
async def user_operation_lock(key: str) -> AsyncIterator[bool]:
    """Returns False when the same heavy operation is already running."""
    lock = _locks.setdefault(key, asyncio.Lock())
    if lock.locked():
        yield False
        return
    await lock.acquire()
    try:
        yield True
    finally:
        lock.release()
