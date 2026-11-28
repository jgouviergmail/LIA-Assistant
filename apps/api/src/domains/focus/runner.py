"""Own every paid coroutine through cancellation, durable accounting and joined shutdown."""

import asyncio
from contextlib import suppress
from datetime import UTC, datetime

import structlog
from starlette.requests import Request

from src.core.constants import FOCUS_CANCEL_POLL_SECONDS
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.chat.service import TrackingContext
from src.domains.focus.attempt_reads import may_continue
from src.domains.focus.attempts import AttemptReservation, FocusAttempts
from src.domains.focus.coach import InvocationFacts, invoke_coach
from src.domains.focus.coach_register import file_coach
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)
_producers: set[asyncio.Task[None]] = set()


async def serve_coach(
    reservation: AttemptReservation, language: str, snapshot: LLMAgentConfig, request: Request
) -> None:
    """The initiating HTTP request owns the producer through disconnect and finalization."""
    entered = asyncio.Event()
    task = asyncio.create_task(
        _run_request(reservation, language, snapshot, entered), name="focus_coach"
    )
    _producers.add(task)
    task.add_done_callback(_completed)
    disconnected = asyncio.create_task(_disconnected(request), name="focus_http_disconnect")
    try:
        done, _ = await asyncio.wait((task, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if disconnected in done:
            disconnected.result()
            raise asyncio.CancelledError
        task.result()
    finally:
        if not task.done():
            task.cancel()
        disconnected.cancel()
        joining = asyncio.create_task(_join_request(task, disconnected, reservation, entered))
        await _join_finalizer(joining)


async def _run_request(
    reservation: AttemptReservation,
    language: str,
    snapshot: LLMAgentConfig,
    entered: asyncio.Event,
) -> None:
    """Mark actual entry before handing ownership to the paid producer."""
    entered.set()
    await _run(reservation, language, snapshot)


async def _disconnected(request: Request) -> None:
    """The body is already parsed; await the ASGI disconnect without a polling loop."""
    while (await request.receive())["type"] != "http.disconnect":
        continue


async def _join_request(
    task: asyncio.Task[None],
    disconnected: asyncio.Task[None],
    reservation: AttemptReservation,
    entered: asyncio.Event,
) -> None:
    """Both request-owned tasks end before their caller may disappear."""
    await asyncio.gather(task, disconnected, return_exceptions=True)
    if not entered.is_set():
        # A task cancelled before its first instruction cannot run its own finally.
        # Its joined, never-entered state is proof that no provider call left.
        async with get_db_context() as db:
            await FocusAttempts(db).close(
                reservation,
                outcome="not_sent",
                usage_state="not_sent",
                decision_available=False,
            )


def _completed(task: asyncio.Task[None]) -> None:
    _producers.discard(task)
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("focus_producer_failed", error_type=type(error).__name__)


async def _watch(reservation: AttemptReservation, producer: asyncio.Task[None]) -> None:
    """A cross-worker cancellation is observed without a lease or age-based takeover."""
    while True:
        await asyncio.sleep(FOCUS_CANCEL_POLL_SECONDS)
        try:
            async with get_db_context() as db:
                allowed = await may_continue(db, reservation.id)
        except Exception as exc:
            logger.warning("focus_watch_unavailable", error_type=type(exc).__name__)
            allowed = False
        if not allowed:
            producer.cancel()
            return


async def _finish(
    reservation: AttemptReservation,
    tracker: TrackingContext,
    facts: InvocationFacts,
    started_at: datetime,
    outcome: str,
) -> None:
    """The invocation has joined; accounting then closes before capacity is released."""
    usage_state = "unavailable" if facts.dispatched else "not_sent"
    try:
        await tracker.commit(strict=True)
        if facts.usage_known:
            usage_state = "available"
    except Exception as exc:
        # A durably accepted envelope is recovered by the native batch pump.
        usage_state = "pending" if facts.usage_known else "unavailable"
        logger.error(
            "focus_usage_pending", run_id=reservation.run_id, error_type=type(exc).__name__
        )
    available = False
    if facts.dispatched:
        try:
            available = await file_coach(
                user_id=reservation.owner,
                run_id=reservation.run_id,
                started_at=started_at,
                outcome=outcome,
            )
        except Exception as exc:
            logger.error(
                "focus_decision_unavailable",
                run_id=reservation.run_id,
                error_type=type(exc).__name__,
            )
    async with get_db_context() as db:
        await FocusAttempts(db).close(
            reservation, outcome=outcome, usage_state=usage_state, decision_available=available
        )
    TrackingContext.cleanup_run_records(reservation.run_id)


async def _join_finalizer(task: asyncio.Task[None]) -> None:
    """Repeated cancellation cannot abandon a finalizer and falsely free capacity.

    A cancellation delivered meanwhile is the caller's own: it is recorded, the finalizer is
    waited for, and the cancellation is raised once it is done — never lost.
    """
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
            logger.debug("focus_finalizer_still_owned")
    task.result()
    if cancelled:
        raise asyncio.CancelledError


async def _finish_owned(
    watcher: asyncio.Task[None],
    reservation: AttemptReservation,
    tracker: TrackingContext,
    facts: InvocationFacts,
    started_at: datetime,
    outcome: str,
) -> None:
    """Join the observer inside the shielded finalizer, even under repeated cancellation."""
    watcher.cancel()
    with suppress(asyncio.CancelledError):
        await watcher
    await _finish(reservation, tracker, facts, started_at, outcome)


async def _run(reservation: AttemptReservation, language: str, snapshot: LLMAgentConfig) -> None:
    started_at = datetime.now(UTC)
    facts = InvocationFacts()
    outcome = "not_sent"
    producer = asyncio.current_task()
    if producer is None:
        raise RuntimeError("focus_producer_missing")
    watcher = asyncio.create_task(_watch(reservation, producer), name="focus_revocation_watch")
    async with TrackingContext(
        reservation.run_id, reservation.owner, reservation.run_id, None, auto_commit=False
    ) as tracker:
        try:
            answer = await invoke_coach(
                reservation,
                tracker,
                facts,
                language,
                user_id=reservation.owner,
                config_snapshot=snapshot,
            )
            async with get_db_context() as db:
                published = await FocusAttempts(db).publish(reservation, answer)
            outcome = "answered" if published else "revoked"
        except asyncio.CancelledError:
            outcome = "cancelled"
        except Exception as exc:
            outcome = "failed" if facts.dispatched else "not_sent"
            logger.warning(
                "focus_coach_refused", run_id=reservation.run_id, error_type=type(exc).__name__
            )
        finally:
            finalizer = asyncio.create_task(
                _finish_owned(watcher, reservation, tracker, facts, started_at, outcome),
                name="focus_finalizer",
            )
            await _join_finalizer(finalizer)


async def drain_focus_producers() -> None:
    """Join cancellation and finalizers before the owning loop's database/client teardown."""
    tasks = tuple(_producers)
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
