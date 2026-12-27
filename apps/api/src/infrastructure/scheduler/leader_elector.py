"""
Distributed leader election for APScheduler using Redis SETNX.

Ensures exactly one APScheduler instance runs across multiple uvicorn workers.
Handles stale locks from killed workers via non-blocking background re-election.

Design:
- Single SETNX attempt at startup (non-blocking)
- If lock is stale, background asyncio.Task retries every N seconds
- When lock is acquired, scheduler.start() is called (even mid-flight)
- Lock is renewed via a scheduler job (every 30s, TTL 120s), late runs tolerated
- A lost lock pauses the scheduler and restarts the background re-election (N1)
- On shutdown, jobs stop starting first, then the lock is released for fast takeover

This class is the single source of truth for leader election logic.
Workers (main.py) only need to create an instance, register jobs, call start/shutdown.
"""

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime

import redis.asyncio as aioredis
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.base import STATE_PAUSED, STATE_RUNNING

from src.core.constants import (
    SCHEDULER_JOB_LEADER_LOCK_RENEWAL,
    SCHEDULER_LEADER_LOCK_KEY,
    SCHEDULER_LEADER_LOCK_TTL_SECONDS,
    SCHEDULER_LEADER_RE_ELECTION_INTERVAL_SECONDS,
    SCHEDULER_LEADER_RENEW_INTERVAL_SECONDS,
)
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

# A lease is renewed and released by its OWNER (ADR-263). ``SET NX`` followed by
# an unconditional ``EXPIRE``/``DELETE`` is forbidden by the systemic rule, and
# this module broke it both ways: a demoted worker kept extending the NEW
# leader's term, and its shutdown deleted a lease it no longer held. Same shape
# as the active-run lock in ``streaming/run_stream_broker.py`` — one idea of
# what owning a lease means.
_RENEW_IF_OWNER_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('EXPIRE', KEYS[1], ARGV[2])
end
return 0
"""

_RELEASE_IF_OWNER_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


class SchedulerLeaderElector:
    """
    Distributed leader election for APScheduler using Redis SETNX.

    Ensures exactly one APScheduler instance runs across multiple uvicorn
    workers. Handles stale locks from killed workers via non-blocking
    background re-election.

    Usage:
        elector = SchedulerLeaderElector(redis, scheduler, on_elected=callback)
        # ... register jobs with scheduler.add_job() ...
        await elector.start()     # Try acquire, start background re-election if needed
        # ... app runs ...
        elector.pause_jobs()      # Shutdown's first step: no job starts any more
        # ... drain in-flight work ...
        await elector.shutdown()  # Stop scheduler, release lock

    Args:
        redis: Redis async client (None triggers single-worker fallback).
        scheduler: APScheduler AsyncIOScheduler instance.
        lock_key: Redis key for the leader lock.
        lock_ttl_seconds: Lock TTL in seconds (safety net for crashes).
        renew_interval_seconds: How often to renew the lock TTL.
        re_election_interval_seconds: How often to retry acquiring in background.
        on_elected: Optional async callback invoked once when leadership is acquired.
    """

    def __init__(
        self,
        redis: aioredis.Redis | None,
        scheduler: AsyncIOScheduler,
        *,
        lock_key: str = SCHEDULER_LEADER_LOCK_KEY,
        lock_ttl_seconds: int = SCHEDULER_LEADER_LOCK_TTL_SECONDS,
        renew_interval_seconds: int = SCHEDULER_LEADER_RENEW_INTERVAL_SECONDS,
        re_election_interval_seconds: int = SCHEDULER_LEADER_RE_ELECTION_INTERVAL_SECONDS,
        on_elected: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._redis = redis
        self._scheduler = scheduler
        self._lock_key = lock_key
        self._lock_ttl = lock_ttl_seconds
        self._renew_interval = renew_interval_seconds
        self._re_election_interval = re_election_interval_seconds
        self._on_elected = on_elected

        self._worker_id: str = f"worker-{os.getpid()}"
        self._is_leader: bool = False
        self._elected_at: float | None = None  # monotonic timestamp
        self._re_election_task: asyncio.Task[None] | None = None
        #: Set by :meth:`pause_jobs`: a dying worker never takes the jobs again.
        self._stopping: bool = False

    @property
    def is_leader(self) -> bool:
        """Whether this worker currently holds scheduler leadership."""
        return self._is_leader

    async def start(self) -> None:
        """
        Attempt to acquire scheduler leadership (non-blocking).

        1. If no Redis: become leader immediately (single-worker fallback).
        2. Try SETNX once.
        3. If acquired: start scheduler via _become_leader().
        4. If not: log stale lock details, spawn background re-election task.
        """
        # Guard against double-start (would orphan the re-election task)
        if self._is_leader or self._re_election_task is not None:
            return

        logger.info(
            "scheduler_leader_election_starting",
            worker_id=self._worker_id,
            lock_key=self._lock_key,
            lock_ttl_seconds=self._lock_ttl,
        )

        if self._redis is None:
            logger.warning(
                "scheduler_leader_no_redis_fallback",
                worker_id=self._worker_id,
            )
            await self._become_leader()
            return

        if await self._try_acquire():
            return  # _become_leader() already called

        # SETNX failed — log stale lock details for diagnostics
        await self._log_stale_lock_info()

        self._start_re_election()

    def pause_jobs(self) -> None:
        """Let no job start from now on: the shutdown's first step (point 23).

        A job started while the shutdown drains would meet the dependencies
        about to close under it. Jobs already running go on; :meth:`shutdown`
        cancels whatever still runs once the drain is over. A follower stops
        waiting for the lease too: a dying worker must not take the jobs.
        """
        self._stopping = True
        if self._re_election_task is not None and not self._re_election_task.done():
            self._re_election_task.cancel()
        if self._scheduler.state == STATE_RUNNING:
            self._scheduler.pause()
            logger.info("scheduler_paused_for_shutdown", worker_id=self._worker_id)

    async def shutdown(self) -> None:
        """
        Release leadership, stop scheduler, cancel background tasks.

        Safe to call even if start() was never called or failed (idempotent).
        The scheduler is stopped whatever this worker's role: one that lost its
        lease keeps a PAUSED scheduler (N1). The lease is released whatever the
        local flag says, through the ownership script: a re-election cancelled
        mid-``SET NX`` may hold it unknowingly, and a lease another worker holds
        is never touched.
        """
        # A dying worker never waits for the lease again, even without pause_jobs.
        self._stopping = True

        # Cancel re-election task (if running)
        if self._re_election_task is not None and not self._re_election_task.done():
            self._re_election_task.cancel()
            # Expected: task was just cancelled above
            with suppress(asyncio.CancelledError):
                await self._re_election_task
            logger.debug(
                "scheduler_leader_re_election_cancelled",
                worker_id=self._worker_id,
            )

        was_leader = self._is_leader
        uptime_seconds = (
            round(time.monotonic() - self._elected_at, 1) if self._elected_at is not None else 0.0
        )

        # Stop the scheduler, whatever this worker's role
        try:
            if self._scheduler.running:
                self._scheduler.shutdown()
                # AsyncIOScheduler stops on the loop's next turn: yield it, so the
                # jobs still running are cancelled before the caller closes
                # anything they use (point 23).
                await asyncio.sleep(0)
        except Exception as exc:
            logger.error(
                "scheduler_shutdown_failed",
                worker_id=self._worker_id,
                error_type=type(exc).__name__,
            )
            logger.debug("scheduler_shutdown_failure_details", exc_info=exc)

        # Release the lease for a fast takeover (it would expire via TTL anyway)
        if self._redis is not None:
            with suppress(Exception):
                await self._release_lock()
        self._is_leader = False

        logger.info(
            "scheduler_leader_released",
            worker_id=self._worker_id,
            was_leader=was_leader,
            uptime_seconds=uptime_seconds,
        )

    # ------------------------------------------------------------------
    # Internal methods
    # ------------------------------------------------------------------

    async def _try_acquire(self) -> bool:
        """
        Single atomic SETNX attempt.

        Returns:
            True if lock was acquired AND _become_leader() succeeded.
            False if lock is held by another worker, Redis unavailable,
            Redis error, or scheduler failed to start (lock released for retry).
        """
        if self._redis is None:
            return False
        try:
            result = await self._redis.set(
                self._lock_key,
                self._worker_id,
                nx=True,
                ex=self._lock_ttl,
            )
            if bool(result):
                await self._become_leader()
                return self._is_leader  # False if _become_leader rolled back
            return False
        except Exception as exc:
            logger.warning(
                "scheduler_leader_acquire_error",
                worker_id=self._worker_id,
                error_type=type(exc).__name__,
            )
            logger.debug("scheduler_leader_acquire_error_details", exc_info=exc)
            return False

    async def _become_leader(self) -> None:
        """
        Activate as scheduler leader.

        1. Set leader flag and timestamp.
        2. Register lock renewal job on the scheduler.
        3. Start scheduler (if not already running).
        4. Call on_elected callback (protected, non-fatal).

        On any error in steps 1-3, rolls back _is_leader, releases the
        Redis lock (so re-election can retry), and returns without calling
        the callback. A lease won while the worker shuts down is handed back
        at once: a live worker must take the jobs, not a dying one.
        """
        if self._stopping:
            if self._redis is not None:
                with suppress(Exception):
                    await self._release_lock()
            logger.info("scheduler_leader_lease_returned_at_shutdown", worker_id=self._worker_id)
            return
        self._is_leader = True
        self._elected_at = time.monotonic()

        try:
            # Add lock renewal job
            self._scheduler.add_job(
                self._renew_lock,
                trigger="interval",
                seconds=self._renew_interval,
                id=SCHEDULER_JOB_LEADER_LOCK_RENEWAL,
                name="Renew scheduler leader lock",
                replace_existing=True,
                # A late run still renews: APScheduler skips a run more than a
                # second late by default — seven renewals in thirty days of dev
                # logs, each 1 to 2.6 s late (N1).
                misfire_grace_time=self._renew_interval,
            )

            # A scheduler paused by a lost lease resumes: ``running`` is True
            # while it is paused, so it would never be started again. Its overdue
            # runs keep APScheduler's misfire rules: the other leader may have run
            # them meanwhile.
            if self._scheduler.state == STATE_PAUSED:
                self._scheduler.resume()
                logger.info("scheduler_leader_resumed", worker_id=self._worker_id)
            elif not self._scheduler.running:
                # A first run already past belongs to this start, never to a skip.
                self._rearm_overdue_runs()
                self._scheduler.start()
                jobs_count = len(self._scheduler.get_jobs())
                logger.info(
                    "scheduler_leader_started",
                    worker_id=self._worker_id,
                    jobs_count=jobs_count,
                )
        except Exception as exc:
            self._is_leader = False
            self._elected_at = None
            # Release the lock so re-election loop can retry
            if self._redis is not None:
                # Only if we still own it; otherwise the lease expires on its own.
                with suppress(Exception):
                    await self._release_lock()
            logger.error(
                "scheduler_leader_become_leader_failed",
                worker_id=self._worker_id,
                error_type=type(exc).__name__,
            )
            logger.debug("scheduler_leader_become_leader_failure_details", exc_info=exc)
            return  # Don't call on_elected if scheduler failed

        logger.info(
            "scheduler_leader_elected",
            worker_id=self._worker_id,
            method="immediate" if self._re_election_task is None else "re_election",
        )

        # Call on_elected callback (protected — must not break the scheduler)
        if self._on_elected is not None:
            try:
                await self._on_elected()
            except Exception as exc:
                logger.warning(
                    "scheduler_leader_on_elected_callback_error",
                    worker_id=self._worker_id,
                    error_type=type(exc).__name__,
                )
                logger.debug("scheduler_leader_on_elected_callback_error_details", exc_info=exc)

    def _rearm_overdue_runs(self) -> None:
        """Move every run time already past to now: a new leader runs it, never skips it.

        Every worker registers the jobs at boot, ``next_run_time=now + delay`` included,
        and starts its scheduler only when it wins the lease. A worker elected hours later
        (a takeover) found those first runs hours old, and APScheduler skipped each one
        older than its grace time — « was missed by 5:53:26 » for the push channels'
        renewal on 2026-12-26, which then waited a whole six-hour interval. A first run
        belongs to the leader's start, as it does at a boot elected at once: one run per
        job, never a backlog. Called at a FIRST start only: a scheduler resumed after a lost
        lease keeps APScheduler's misfire rules, since the other leader may have run its
        jobs meanwhile (ADR-046 amendment 2026-10-13).
        """
        now = datetime.now(UTC)
        rearmed = [
            job.id
            for job in self._scheduler.get_jobs()
            if (due := getattr(job, "next_run_time", None)) is not None and due < now
        ]
        for job_id in rearmed:
            self._scheduler.modify_job(job_id, next_run_time=now)
        if rearmed:
            logger.info(
                "scheduler_leader_overdue_runs_rearmed",
                worker_id=self._worker_id,
                jobs=rearmed,
            )

    async def _release_lock(self) -> None:
        """Release the lease, only if this worker still owns it (ADR-263).

        A stale worker's shutdown must not hand the scheduler to whoever asks
        next: it deletes nothing, and the real leader's lease expires on its own
        schedule.
        """
        if self._redis is None:
            return
        released = await self._redis.eval(_RELEASE_IF_OWNER_LUA, 1, self._lock_key, self._worker_id)
        logger.debug(
            "scheduler_leader_lock_release",
            worker_id=self._worker_id,
            released=bool(released),
        )

    async def _renew_lock(self) -> None:
        """Renew the lease, only if this worker still owns it (ADR-263).

        A worker that lost leadership stops renewing rather than extending the
        new leader's term — the failure mode an unconditional ``EXPIRE`` made
        permanent. Losing the lease steps the worker down (:meth:`_step_down`):
        its jobs pause and it waits for the lease again.
        """
        try:
            if self._redis is not None:
                renewed = await self._redis.eval(
                    _RENEW_IF_OWNER_LUA, 1, self._lock_key, self._worker_id, str(self._lock_ttl)
                )
                if not renewed:
                    logger.warning(
                        "scheduler_leader_lease_lost",
                        worker_id=self._worker_id,
                        msg="This worker no longer owns the lease; it steps down.",
                    )
                    self._step_down()
                    return
                logger.debug(
                    "scheduler_leader_lock_renewed",
                    worker_id=self._worker_id,
                    ttl_seconds=self._lock_ttl,
                )
        except Exception as exc:
            logger.warning(
                "scheduler_leader_lock_renewal_failed",
                worker_id=self._worker_id,
                error_type=type(exc).__name__,
            )
            logger.debug("scheduler_leader_lock_renewal_failure_details", exc_info=exc)
            # Redis may have expired or reassigned the lease while unreachable.
            # An unconfirmed renewal cannot authorize further job starts.
            self._step_down()

    def _step_down(self) -> None:
        """Stop acting as leader when the lease is gone or cannot be confirmed (N1).

        Another worker holds the lease and runs the jobs now: this scheduler
        is paused — a job already running finishes, nothing new starts, the
        renewal included — and this worker waits for the lease again, as at
        boot. Before, it kept every job running: two schedulers.
        """
        self._is_leader = False
        if self._scheduler.state == STATE_RUNNING:
            self._scheduler.pause()
        self._start_re_election()

    def _start_re_election(self) -> None:
        """Wait for the lease in the background, unless already waiting or stopping."""
        if self._stopping:
            return
        if self._re_election_task is not None and not self._re_election_task.done():
            return
        logger.info(
            "scheduler_leader_starting_re_election",
            worker_id=self._worker_id,
            interval_seconds=self._re_election_interval,
        )
        self._re_election_task = asyncio.create_task(
            self._re_election_loop(),
            name="scheduler-leader-re-election",
        )

    async def _re_election_loop(self) -> None:
        """
        Background task: periodically try to acquire leadership.

        Runs until leadership is acquired or the task is cancelled (shutdown).
        Catches all exceptions to prevent silent task death.
        """
        iteration = 0
        try:
            while not self._is_leader:
                await asyncio.sleep(self._re_election_interval)
                iteration += 1
                logger.debug(
                    "scheduler_leader_re_election_check",
                    worker_id=self._worker_id,
                    iteration=iteration,
                )
                if await self._try_acquire():
                    return  # _become_leader() already called
        except asyncio.CancelledError:
            logger.debug(
                "scheduler_leader_re_election_cancelled",
                worker_id=self._worker_id,
            )
        except Exception as exc:
            logger.error(
                "scheduler_leader_re_election_failed",
                worker_id=self._worker_id,
                error_type=type(exc).__name__,
            )
            logger.debug("scheduler_leader_re_election_failure_details", exc_info=exc)

    async def _log_stale_lock_info(self) -> None:
        """Log diagnostic info about the existing lock holder (best-effort).

        Reaching here simply means another worker already holds the leadership
        lock (SETNX failed) — the normal case for non-leader workers and, in dev
        with ``--reload``, for a fresh PID-based worker that sees the previous
        process's lock until it expires. This is informational, not an anomaly,
        so it is logged at ``info``. A genuinely stuck lock (TTL ``-1`` = key
        with no expiry) is escalated to ``warning``.
        """
        # Best-effort diagnostics
        with suppress(Exception):
            if self._redis is not None:
                lock_holder = await self._redis.get(self._lock_key)
                lock_ttl = await self._redis.ttl(self._lock_key)
                if isinstance(lock_ttl, int) and lock_ttl == -1:
                    logger.warning(
                        "scheduler_leader_lock_no_expiry",
                        worker_id=self._worker_id,
                        lock_holder=lock_holder,
                        lock_ttl_remaining=lock_ttl,
                    )
                else:
                    logger.info(
                        "scheduler_leader_lock_busy",
                        worker_id=self._worker_id,
                        lock_holder=lock_holder,  # str (decode_responses=True)
                        lock_ttl_remaining=lock_ttl,
                    )
