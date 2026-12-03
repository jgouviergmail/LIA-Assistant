"""Bounded task ownership for finite Stream source batches."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence


async def map_sources[T, R](
    items: Sequence[T], read: Callable[[T], Awaitable[R]], *, concurrency: int
) -> list[R]:
    """Keep a bounded number of tasks, preserving order and joining all children on cancellation."""
    remaining = iter(enumerate(items))
    results: dict[int, R] = {}

    async def worker() -> None:
        for index, item in remaining:
            results[index] = await read(item)

    async with asyncio.TaskGroup() as group:
        for _ in range(min(len(items), max(1, concurrency))):
            group.create_task(worker())
    return [results[index] for index in range(len(items))]
