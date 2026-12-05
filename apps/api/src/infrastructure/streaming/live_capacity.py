"""Native SQL awake-capacity transitions, detached from Redis and provider waits."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog

from src.core.config import settings
from src.core.conversation_execution import LiveCapacityFull
from src.core.reservation_work import require_reserved_work
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.live.errors import raise_live_instance_busy
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.streaming.live_orphans import make_room_for_live

logger = structlog.get_logger(__name__)


async def _claim(*, language: str) -> None:
    """One short SQL claim; its caller joins even a cancelled commit acknowledgment."""
    try:
        async with get_db_context() as db:
            await ConversationReservationRepository(db).claim_capacity(
                require_reserved_work(), maximum=settings.live_max_concurrent_sessions
            )
    except LiveCapacityFull:
        raise_live_instance_busy(language)


async def claim_live_capacity(*, language: str) -> None:
    """Reserve a wake before its provider effect, compensating cancellation after commit."""
    task = asyncio.create_task(_claim(language=language))
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:

        async def compensate() -> None:
            try:
                await task
            except Exception as error:
                # No known claim to undo; SQL still protects an uncertain commit.
                logger.debug(
                    "live_capacity_claim_not_acknowledged", error_type=type(error).__name__
                )
                return
            await release_live_capacity_when_joined()

        await finish_owned_task(asyncio.create_task(compensate()))
        raise


@asynccontextmanager
async def waking_capacity(*, language: str) -> AsyncIterator[None]:
    """Hold capacity across setup/mint/publication, releasing a refused wake only after join.

    An awake slot a dead worker left taken is given back first; the caller holds no
    transaction (ADR-304).
    """
    await make_room_for_live()
    await claim_live_capacity(language=language)
    try:
        yield
    except BaseException:
        await release_live_capacity_when_joined()
        raise


async def release_live_capacity_when_joined() -> None:
    """Mark a stopped/refused connection; the work owner's final join actually releases it."""
    work = require_reserved_work()

    async def mark() -> None:
        async with get_db_context() as db:
            await ConversationReservationRepository(db).release_capacity_when_joined(work)

    await finish_owned_task(asyncio.create_task(mark()))
