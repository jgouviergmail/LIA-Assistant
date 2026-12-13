"""The chat's Stop, honoured by a turn that runs outside the chat's own stream.

The chat's Stop writes a signal for ONE invocation (``request_cancel`` keys on the stream id).
A turn read by another reader — a channel's stream, a person's own device — watches that
signal and cancels the task that runs it, once (:class:`StopWatch`); its reader then closes
the turn as interrupted, its question and its signal forgotten (:func:`settle_stop`, ADR-384).
A cancellation that is not the watch's — a shutdown, a lost supervision — still propagates.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis

from src.core.config import settings
from src.core.conversation_execution import RunAdmission, RunEnd
from src.core.run_authority import current_run_authority
from src.domains.agents.api.hitl_pending import forget_question_of_run
from src.domains.agents.api.run_origin import answer_surface
from src.infrastructure.async_utils import cancel_and_join
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.streaming.run_stream_broker import clear_cancel, is_cancel_requested

logger = get_logger(__name__)


@dataclass(slots=True)
class StopWatch:
    """The stop signal the chat's Stop writes for ONE invocation, watched for its turn.

    The turn runs in the task that reads its stream, so the watch cancels THAT
    task when the signal appears — once, and only for the invocation it names
    (``request_cancel`` keys on the stream, so a later turn is never stopped by
    an earlier signal).

    Attributes:
        redis: The cache client the signal is written to.
        stream_id: The invocation watched.
        fired: Whether this watch cancelled the turn.
    """

    redis: Redis
    stream_id: str
    fired: bool = False

    @asynccontextmanager
    async def armed(self) -> AsyncIterator[None]:
        """Watch while the turn runs; the poller is stopped and joined on every exit."""
        turn = asyncio.current_task()
        assert turn is not None
        poller = asyncio.create_task(self._poll(turn))
        try:
            yield
        finally:
            await cancel_and_join(poller)

    async def _poll(self, turn: asyncio.Task[object]) -> None:
        while True:
            await asyncio.sleep(settings.background_runs_cancel_poll_seconds)
            try:
                requested = await is_cancel_requested(self.redis, self.stream_id)
            except Exception as exc:  # noqa: BLE001 — an unreadable signal stops nothing
                logger.warning(
                    "turn_stop_poll_failed",
                    stream_id=self.stream_id,
                    error_type=type(exc).__name__,
                )
                continue
            if requested:
                self.fired = True
                turn.cancel()
                return

    def honoured(self) -> bool:
        """Whether the cancellation being handled is this watch's, and the only one.

        Takes back this watch's cancellation request: a cancellation that is not
        a stop — a shutdown, a lost supervision — still propagates.
        """
        turn = asyncio.current_task()
        return self.fired and turn is not None and turn.uncancel() == 0


async def settle_stop(redis: Redis, admission: RunAdmission) -> None:
    """Close a stopped turn: interrupted (ADR-384), its question and its signal forgotten.

    Best-effort for the two cleanups — a cache that fails leaves the question to
    expire and the signal to its TTL; the end is declared whatever happens.

    Args:
        redis: The cache client.
        admission: The stopped invocation.
    """
    authority = current_run_authority()
    if authority is not None:
        authority.end = RunEnd.INTERRUPTED
    surface = answer_surface()
    logger.info(
        "turn_stopped",
        stream_id=admission.stream_id,
        surface=surface.value if surface is not None else "chat",
    )
    cleanups: tuple[tuple[Callable[[], Awaitable[object]], str], ...] = (
        (
            lambda: forget_question_of_run(admission, redis=redis),
            "turn_stop_question_cleanup_failed",
        ),
        (lambda: clear_cancel(redis, admission.stream_id), "turn_stop_signal_cleanup_failed"),
    )
    for cleanup, event in cleanups:
        try:
            await cleanup()
        except Exception as exc:  # noqa: BLE001 — a cleanup never re-opens the turn
            logger.warning(event, stream_id=admission.stream_id, error_type=type(exc).__name__)
