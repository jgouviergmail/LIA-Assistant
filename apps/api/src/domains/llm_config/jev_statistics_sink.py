"""Per-worker JEV statistics, aggregated in memory and flushed in sorted UPSERTs (ADR-374).

Four doors write here and nothing else does: ``count_jev_outcome`` (every consumer's
outcome: the Prometheus counter AND the durable row), ``record_judgements`` (every
answer a gate judged, by the runtime after a paid attempt),
``record_fallback_agreement`` (an answer that was not applied beside what the existing
processing then decided, through ``jev_fallback_agreement``) and ``count_jev_tally``
(a sum a usage declares of its own work).
A worker aggregates in memory under a lock; its own ``JevStatisticsFlusher``
writes the batch every ``jev_statistics_flush_interval`` seconds and once more at
shutdown, so a crash loses at most one period of counts.

A flush whose statements fail wrote nothing: its batch waits for the next flush. A flush
whose COMMIT fails has an unknown outcome: its batch is dropped rather than counted
twice. ``disabled`` reaches the metric only — a switched-off usage would otherwise write
a row per operation and per worker that says nothing. A key the tables cannot store is
refused at the door: one such row would fail every later flush of its worker.
"""

import asyncio
import random
import threading
from collections.abc import Sequence
from contextlib import AsyncExitStack, suppress
from datetime import date
from typing import Literal

import structlog

from src.core.time_utils import now_utc
from src.domains.llm_config.jev_gates import gate, judgement_bucket
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_statistics_repository import (
    JevStatisticsBatch,
    JevStatisticsRepository,
)
from src.infrastructure.observability.metrics_jev import (
    jev_decisions_total,
    jev_statistics_flush_failures_total,
    jev_statistics_rows_total,
)
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)

#: The outcome of an operation whose usage is switched off: counted, never stored.
DISABLED_OUTCOME = "disabled"
#: Column widths of the tables (jev_statistics_models.py).
_OUTCOME_MAX_LENGTH = 32


class JevStatisticsSink:
    """One worker's pending counts; every method may be called from any thread."""

    def __init__(self) -> None:
        """Start with nothing pending."""
        self._lock = threading.Lock()
        self._pending = JevStatisticsBatch()

    @property
    def pending_rows(self) -> int:
        """How many rows the next flush would write."""
        with self._lock:
            return self._pending.rows

    def add_outcome(self, usage: JevUsage, outcome: str, day: date) -> None:
        """Count one operation of ``usage`` that ended with ``outcome``."""
        with self._lock:
            self._pending.outcomes[(day, usage.value, outcome)] += 1

    def add_judgement(self, usage: JevUsage, gate_key: str, bucket: int, day: date) -> None:
        """Count one judgement of gate ``gate_key`` in ``bucket``."""
        with self._lock:
            self._pending.judgements[(day, usage.value, gate_key, bucket)] += 1

    def add_fallback(
        self, usage: JevUsage, gate_key: str, bucket: int, agreed: bool, day: date
    ) -> None:
        """Count one unapplied answer beside what the existing processing decided."""
        with self._lock:
            self._pending.fallback[(day, usage.value, gate_key, bucket, agreed)] += 1

    def add_tally(self, usage: JevUsage, tally: str, amount: int, day: date) -> None:
        """Add ``amount`` to what ``usage`` counted under ``tally``."""
        with self._lock:
            self._pending.tallies[(day, usage.value, tally)] += amount

    def take(self) -> JevStatisticsBatch:
        """Hand over everything pending; what is counted from now on waits for later."""
        with self._lock:
            batch, self._pending = self._pending, JevStatisticsBatch()
        return batch

    def give_back(self, batch: JevStatisticsBatch) -> None:
        """Put a batch nothing wrote back in line, added to what came meanwhile."""
        with self._lock:
            self._pending.merge(batch)


_SINK = JevStatisticsSink()


def count_jev_outcome(usage: JevUsage, outcome: str) -> None:
    """The one door of a consumer's outcome: the metric, and the durable daily row.

    Args:
        usage: The usage whose operation ended.
        outcome: The bounded outcome code the consumer decided (never user content).
    """
    jev_decisions_total.labels(usage=usage, outcome=outcome).inc()
    if outcome == DISABLED_OUTCOME:
        return
    if not outcome or len(outcome) > _OUTCOME_MAX_LENGTH:
        logger.warning("jev_outcome_not_stored", usage=usage.value, length=len(outcome))
        return
    _SINK.add_outcome(usage, outcome, now_utc().date())


def count_jev_tally(usage: JevUsage, tally: str, amount: int = 1) -> None:
    """Add to a sum a usage declares of its own work (``JevUsageSpec.tallies``).

    What a usage did beyond how its operations ended — facts it added, alerts its
    additions fired — counted a day at a time, so an analysis made long after the
    logs are gone still reads it. Nothing is stored under a name the registry entry
    does not declare, and a count of zero writes no row.

    Args:
        usage: The usage counting.
        tally: The declared name counted under (never user content).
        amount: How much to add; zero or less adds nothing.
    """
    if tally not in JEV_USAGES[usage].tallies:
        logger.warning("jev_tally_undeclared", usage=usage.value, length=len(tally))
        return
    if amount > 0:
        _SINK.add_tally(usage, tally, amount, now_utc().date())


def record_judgements(usage: JevUsage, scores: Sequence[tuple[str, float]]) -> None:
    """Count each judged answer of one paid attempt in its gate's bucket.

    Args:
        usage: The usage whose gates judged.
        scores: ``(gate key, score)`` per judged answer (``jev_gates.judged_scores``); a
            gate judges several answers of one call when it reads several questions.
    """
    day = now_utc().date()
    for gate_key, score in scores:
        bucket = judgement_bucket(gate(usage, gate_key), score)
        if bucket is not None:
            _SINK.add_judgement(usage, gate_key, bucket, day)


def record_fallback_agreement(usage: JevUsage, gate_key: str, score: float, agreed: bool) -> None:
    """Count an answer that was not applied beside what the existing processing decided.

    Filed in the bucket of the gate's own judgement (``judgement_bucket``), so the
    administration reads both on one scale. A gate that declares no comparison files
    nothing: nothing decides the same thing in its place.

    Args:
        usage: The usage the answer belongs to.
        gate_key: The gate that judged it.
        score: The answer's score, as the gate read it.
        agreed: Whether the existing processing decided what the answer would have applied.
    """
    declared = gate(usage, gate_key)
    if not declared.compared:
        logger.warning("jev_fallback_agreement_undeclared", usage=usage.value, gate=gate_key)
        return
    bucket = judgement_bucket(declared, score)
    if bucket is not None:
        _SINK.add_fallback(usage, gate_key, bucket, agreed, now_utc().date())


def _failed_flush(
    pending: JevStatisticsSink,
    batch: JevStatisticsBatch,
    stage: Literal["statements", "commit"],
    exc: BaseException,
) -> None:
    """Restore only unwritten counts; a lost commit reply must never cause a replay.

    Args:
        pending: The worker's sink receiving counts that were not committed.
        batch: The counts taken for this flush.
        stage: Statements before commit, or the commit with a possibly unknown outcome.
        exc: The failure whose type is recorded without its message.
    """
    if stage == "statements":
        pending.give_back(batch)
        event = "jev_statistics_flush_failed"
    else:
        event = "jev_statistics_flush_unknown"
    jev_statistics_flush_failures_total.labels(stage=stage).inc()
    logger.warning(event, rows=batch.rows, error_type=type(exc).__name__)


async def flush_jev_statistics(sink: JevStatisticsSink | None = None) -> int:
    """Write the pending counts in one short transaction.

    Args:
        sink: The counts to write; this worker's own by default.

    Returns:
        How many rows were written; 0 when nothing was pending or the write failed.
    """
    from src.infrastructure.database import get_db_context

    pending = sink or _SINK
    batch = pending.take()
    if batch.rows == 0:
        return 0
    try:
        async with AsyncExitStack() as statements:
            db = await statements.enter_async_context(get_db_context())
            written = await JevStatisticsRepository(db).upsert(batch)
            # Transfer the context's commit and close only after every statement succeeds.
            # On failure, its normal rollback/close stays owned by the statements stack.
            commit = statements.pop_all()
    except (asyncio.CancelledError, KeyboardInterrupt, SystemExit) as exc:
        _failed_flush(pending, batch, "statements", exc)
        raise
    except Exception as exc:
        _failed_flush(pending, batch, "statements", exc)
        return 0
    try:
        # This explicitly awaited exit may fail after the database accepted the commit.
        # Its batch is dropped, never counted twice — a bounded loss of one flush.
        await commit.aclose()
    except (asyncio.CancelledError, KeyboardInterrupt, SystemExit) as exc:
        _failed_flush(pending, batch, "commit", exc)
        raise
    except Exception as exc:
        _failed_flush(pending, batch, "commit", exc)
        return 0
    jev_statistics_rows_total.inc(written)
    return written


class JevStatisticsFlusher:
    """One worker's periodic writer: started by the lifespan, stopped and awaited by it."""

    def __init__(
        self,
        *,
        interval_seconds: float,
        final_timeout_seconds: float,
        sink: JevStatisticsSink | None = None,
    ) -> None:
        """Prepare the writer; nothing runs before ``start``.

        Args:
            interval_seconds: The period between two flushes.
            final_timeout_seconds: The longest the last flush at shutdown may take.
            sink: The counts to write; this worker's own by default.
        """
        self._interval = interval_seconds
        self._final_timeout = final_timeout_seconds
        self._sink = sink or _SINK
        self._stopping = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Start the periodic flush on the running loop (idempotent)."""
        if self._task is None:
            self._stopping = asyncio.Event()
            self._task = asyncio.create_task(self._run(), name="jev-statistics-flusher")

    async def _run(self) -> None:
        # Every worker starts at the same instant: a random share of the period keeps
        # their flushes apart (the scheduler's jitter rule, ADR-254's burst reasoning).
        spread = jitter_seconds_for(seconds=self._interval)
        while not self._stopping.is_set():
            delay = self._interval + random.uniform(0, spread)
            with suppress(TimeoutError):
                await asyncio.wait_for(self._stopping.wait(), timeout=delay)
            if self._stopping.is_set():
                return
            await flush_jev_statistics(self._sink)

    async def stop(self) -> int:
        """Let the current flush end, then write what is left — both within ONE bound.

        A flush hanging on the database when shutdown begins is cancelled at the bound.
        Its unwritten batch is given back; an unknown commit is never replayed.

        Returns:
            How many rows the last flush wrote.
        """
        task, self._task = self._task, None
        if task is None:
            return 0
        self._stopping.set()
        try:
            async with asyncio.timeout(self._final_timeout):
                await task
                return await flush_jev_statistics(self._sink)
        except TimeoutError:
            logger.warning("jev_statistics_final_flush_timeout", rows=self._sink.pending_rows)
            return 0
