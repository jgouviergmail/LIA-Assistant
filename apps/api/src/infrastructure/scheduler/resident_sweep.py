"""The sweep of the lived-in accounts: who is due lives a session (spec 2026-12-22, « The wake »).

On the scheduler's leader, every ``RESIDENT_SWEEP_INTERVAL_SECONDS``, while the capability
is open:

1. the sessions dead workers left are freed on the server's word, and those this worker
   holds and no longer runs on its own (``resident/repository``);
2. a resting account something arrived for has its wake brought forward — never under the
   minimal rest, never while its sessions fail: one count per resting account, no
   provider call;
3. the accounts due are read, the longest overdue first; one a ceiling blocks is skipped at
   no cost and stays due, so that it wakes at the first tick after the ceiling lifts;
4. as many as there are free places are claimed, in one short transaction, and each lives
   its session in a supervised task of its own. The tick never waits for one, and no
   database session is open while a session lives (ADR-304).

The places are this process's own count (``RESIDENT_MAX_CONCURRENT_SESSIONS``): when the
scheduler's leadership moves, the sessions the former leader still runs end beside the new
one's. A claim nobody can free (its worker died unattested) then holds its account alone,
never the instance's places.

Lives here, not in the domain: supervising tasks for a worker's life, and stopping them with
it, is the scheduler's.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_RESIDENT_SWEEP
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.resident.repository import (
    Claimed,
    ResidentRepository,
    free_dead_sessions,
    free_lost_sessions,
)
from src.domains.resident.session import run_session
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.usage_limits.service import UsageLimitService
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.locks import SchedulerLock
from src.infrastructure.locks.scheduler_lock import ttl_for_interval
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.observability.metrics_resident import (
    resident_failures_in_a_row,
    resident_sessions_skipped_total,
    resident_wake_latency_seconds,
)
from src.infrastructure.resident.assistant_gateway import get_resident_gateway

logger = structlog.get_logger(__name__)

#: The sessions this worker runs now, by the token of their claim.
_running: dict[UUID, asyncio.Task[SessionEnd]] = {}
#: Set once this worker stops: a tick still running then claims nothing more.
_stopping = False


async def run_resident_sweep() -> None:
    """One tick: free what was left behind, bring wakes forward, start who is due.

    Raises:
        Exception: A defect of the tick itself, counted, for the scheduler to log: a
            session's own failure never reaches here.
    """
    started = time.perf_counter()
    lock = SchedulerLock(
        await get_redis_cache(),
        SCHEDULER_JOB_RESIDENT_SWEEP,
        ttl_seconds=ttl_for_interval(settings.resident_sweep_interval_seconds),
    )
    try:
        async with lock as held:
            if not held.acquired:
                return
            if await is_capability_enabled(PlatformCapability.RESIDENT):
                await _tick(datetime.now(UTC))
            else:
                resident_failures_in_a_row.set(0)  # nobody may run: nobody is failing
    except Exception:
        background_job_errors_total.labels(job_name=SCHEDULER_JOB_RESIDENT_SWEEP).inc()
        raise
    finally:
        background_job_duration_seconds.labels(job_name=SCHEDULER_JOB_RESIDENT_SWEEP).observe(
            time.perf_counter() - started
        )


async def _tick(now: datetime) -> None:
    """What one tick does, once this worker holds it.

    Args:
        now: The instant of the tick.
    """
    await free_dead_sessions()
    await free_lost_sessions(frozenset(_running))
    async with get_db_context() as db:
        resident_failures_in_a_row.set(await ResidentRepository(db).most_failures_in_a_row())
    await _wake_for_what_arrived(now)
    places = settings.resident_max_concurrent_sessions - len(_running)
    if places <= 0:
        return
    allowed = await _allowed_among_due(now, places)
    if not allowed or _stopping:
        return
    async with get_db_context() as db:
        claims = await ResidentRepository(db).claim_due(now, WORKER_BOOT_ID, places, among=allowed)
    if _stopping:
        # Claimed while this worker was being stopped: nobody will run them.
        await free_lost_sessions(frozenset(_running))
        return
    for claim in claims:
        _start(claim)


async def _wake_for_what_arrived(now: datetime) -> None:
    """Bring forward the wake of each resting account something arrived for.

    One count per resting account: they are few (an administrator declares each), and
    none of these reads leaves the database. One that cannot be made is counted with the
    job's other defects and holds nobody back: neither the others, nor who is due.

    Args:
        now: The instant of the tick.
    """
    async with get_db_context() as db:
        resting = await ResidentRepository(db).resting(now)
    gateway = get_resident_gateway()
    for user_id, last_read_at in resting:
        try:
            arrived = (await gateway.arrivals(user_id, last_read_at, 0)).total
        except Exception as unread:  # noqa: BLE001 — counted and said, never the others' wake
            background_job_errors_total.labels(job_name=SCHEDULER_JOB_RESIDENT_SWEEP).inc()
            logger.warning(
                "resident_arrivals_not_read",
                user_id=str(user_id),
                error_type=type(unread).__name__,
            )
            continue
        if not arrived:
            continue
        async with get_db_context() as db:
            brought = await ResidentRepository(db).bring_wake_forward(
                user_id, now, WakeTrigger.ARRIVAL
            )
        if brought:
            logger.info("resident_wake_brought_forward", user_id=str(user_id), trigger="arrival")


async def _allowed_among_due(now: datetime, places: int) -> list[UUID]:
    """The due accounts no ceiling blocks, the longest overdue first.

    Args:
        now: The instant of the tick.
        places: How many are wanted: no verdict is asked beyond them.

    Returns:
        At most ``places`` accounts.
    """
    async with get_db_context() as db:
        due = [row.user_id for row in await ResidentRepository(db).due(now)]
    allowed: list[UUID] = []
    for user_id in due:
        if len(allowed) == places:
            break
        verdict = await UsageLimitService.check_user_allowed(user_id)
        if verdict.allowed:
            allowed.append(user_id)
            continue
        resident_sessions_skipped_total.labels(reason=verdict.status.value).inc()
        # At DEBUG: an account blocked for days is skipped at every tick, the count says it.
        logger.debug(
            "resident_session_skipped",
            user_id=str(user_id),
            reason=SessionEnd.QUOTA_BLOCKED.value,
            status=verdict.status.value,
        )
    return allowed


def _start(claim: Claimed) -> None:
    """Live a claimed session in a task this worker supervises."""
    task = safe_fire_and_forget(run_session(claim), name=f"resident_session_{claim.session_id}")
    _running[claim.claim_token] = task
    task.add_done_callback(lambda _: _running.pop(claim.claim_token, None))
    late = datetime.now(UTC) - claim.due_at
    resident_wake_latency_seconds.observe(max(0.0, late.total_seconds()))
    logger.info(
        "resident_session_started",
        user_id=str(claim.user_id),
        session_id=str(claim.session_id),
        trigger=claim.trigger.value,
    )


def running_sessions() -> list[asyncio.Task[SessionEnd]]:
    """The sessions this worker runs now.

    Returns:
        Their tasks.
    """
    return list(_running.values())


def stop_resident_sessions() -> int:
    """Stop this worker's sessions: the shutdown asks it before it drains the turns they run.

    Each cancels the turn it was in and closes its claim ``abandoned``. Nothing is waited
    for here: a session is one of the worker's background tasks, and the shutdown joins
    those before any pool closes (``async_utils.wait_all_background_tasks``).

    Returns:
        How many sessions were stopped.
    """
    global _stopping  # noqa: PLW0603 — this worker's own end, said once
    _stopping = True
    tasks = running_sessions()
    for task in tasks:
        task.cancel()
    if tasks:
        logger.info("resident_sessions_stopped", count=len(tasks))
    return len(tasks)


__all__ = ["run_resident_sweep", "running_sessions", "stop_resident_sessions"]
