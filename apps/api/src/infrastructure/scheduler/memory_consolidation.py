"""
Scheduled task for daily memory consolidation.

Merges the duplicate memories that escaped the extraction-time dedup. Runs after
memory_cleanup so the table is pruned before consolidation.

A merge loses nothing (ADR-405, amended 2026-12-21). Nearness in meaning only finds
the candidates: two allergies or two weekends stand as near one another as two
wordings of one fact. A memory leaves only when a NEWER one says all of its words, in
their order (``restatement.restates``): neither a detail, nor a date, nor the last
thing said is ever lost. What the older one held besides its words (its pin, its
weight, its last recall) goes to the one that stays.

Incremental (ADR-405): comparing every pair of an account would cost the square of
its store. A pass reads the memories not compared yet (``consolidation_checked_at IS
NULL``: created, imported, a successor, or edited since), compares each with its exact
near-duplicates, and stamps it once every pair was examined. A pinned memory or a
directive is merged like any other: the pin protects from forgetting only.

Skip rules (no merge):
- Categories differ (preserving semantic intent over proximity).
- |emotional_weight_a - emotional_weight_b| > emotional_diff_skip
  (affect divergence indicates distinct experiences despite wording overlap).
- Neither replaces the other. Such a pair stays for good, so it uses up none of the
  account's budget: a store holding many of them would otherwise never be settled.

What stays unchecked, for the next pass: a memory with a pair the account's pair
budget (``MEMORY_CONSOLIDATION_MAX_PAIRS_PER_USER``) left unexamined, a memory one
of whose merges a concurrent change withdrew, and a memory changed since the read.

Observability:
- Metrics: background_job_duration_seconds, background_job_errors_total,
  memory_consolidation_pairs_total{outcome}
- Structured logs: per-pair decisions, one failure line per account that rolled back
"""

import time
from contextlib import suppress
from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_MEMORY_CONSOLIDATION
from src.domains.memories.consolidation_commands import merge_unchanged_candidates
from src.domains.memories.models import Memory
from src.domains.memories.restatement import restates
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.locks import SchedulerLock
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)

if TYPE_CHECKING:
    from src.domains.memories.repository import MemoryRepository

logger = structlog.get_logger(__name__)


def _replacement(mem_a: Memory, mem_b: Memory) -> tuple[Memory, Memory] | None:
    """Which of two memories replaces the other, if either does.

    Args:
        mem_a: First memory.
        mem_b: Second memory.

    Returns:
        ``(the one that stays, the one it replaces)`` when the newer says everything
        the older says; None when either holds words the other does not, or when the
        older one says more than what was said last. Filed at the same instant (an
        import), the one that says everything stays.
    """
    for kept, replaced in ((mem_a, mem_b), (mem_b, mem_a)):
        if kept.created_at >= replaced.created_at and restates(kept.content, replaced.content):
            return kept, replaced
    return None


def _should_skip(
    mem_a: Memory,
    mem_b: Memory,
    emotional_diff_skip: int,
) -> str | None:
    """Return a reason string if the pair must be skipped, else None.

    Args:
        mem_a: First memory.
        mem_b: Second memory.
        emotional_diff_skip: Absolute emotional_weight gap beyond which
            the pair is treated as distinct experiences.

    Returns:
        "categories_differ", "emotional_diff", or None.
    """
    if (mem_a.category or "") != (mem_b.category or ""):
        return "categories_differ"

    weight_a = mem_a.emotional_weight or 0
    weight_b = mem_b.emotional_weight or 0
    if abs(weight_a - weight_b) > emotional_diff_skip:
        return "emotional_diff"

    return None


def _count_pair(outcome: str) -> None:
    """Count one examined pair (best-effort — metrics never fail the job)."""
    with suppress(Exception):
        from src.infrastructure.observability.metrics_extractions import (
            memory_consolidation_pairs_total,
        )

        memory_consolidation_pairs_total.labels(outcome=outcome).inc()


async def _apply_merge(repo: MemoryRepository, survivor: Memory, loser: Memory) -> bool:
    """Supersede the loser with the survivor (Lot 2-B1, ADR-235).

    The loser leaves the active set pointing at the survivor — the merge
    keeps its trail instead of destroying the row.
    """
    return await merge_unchanged_candidates(repo.db, survivor, loser)


@dataclass(frozen=True, slots=True)
class _Thresholds:
    """The settings one pass reads once."""

    similarity: float
    max_pairs: int
    emotional_diff_skip: int


@dataclass(slots=True)
class _AccountOutcome:
    """What one account's pass did; its counts are added into the job's stats."""

    pairs_found: int = 0
    merges_applied: int = 0
    skipped_categories_differ: int = 0
    skipped_emotional_diff: int = 0
    skipped_distinct: int = 0
    skipped_already_consumed: int = 0
    skipped_changed: int = 0
    memories_checked: int = 0
    memories_pending: int = 0


@dataclass(slots=True)
class _AccountPass:
    """One account's pass: what it may still examine, what it examined and consumed."""

    repo: MemoryRepository
    user_id: UUID
    thresholds: _Thresholds
    budget: int
    outcome: _AccountOutcome = field(default_factory=_AccountOutcome)
    examined: set[frozenset[UUID]] = field(default_factory=set)
    consumed: set[UUID] = field(default_factory=set)


async def _examine_pair(run: _AccountPass, row: Memory, other: Memory, similarity: float) -> bool:
    """Decide one pair; False when its merge was withdrawn by a concurrent change."""
    outcome = run.outcome
    outcome.pairs_found += 1
    pair = _replacement(row, other)
    if pair is None:
        outcome.skipped_distinct += 1
        _count_pair("skipped_distinct")
        return True
    run.budget -= 1
    if other.id in run.consumed:
        outcome.skipped_already_consumed += 1
        _count_pair("stale")
        return True
    skip_reason = _should_skip(row, other, run.thresholds.emotional_diff_skip)
    if skip_reason is not None:
        if skip_reason == "categories_differ":
            outcome.skipped_categories_differ += 1
            _count_pair("skipped_category")
        else:
            outcome.skipped_emotional_diff += 1
            _count_pair("skipped_emotional")
        logger.debug(
            "memory_pair_skipped",
            user_id=str(run.user_id),
            reason=skip_reason,
            memory_a=str(row.id),
            memory_b=str(other.id),
            similarity=round(similarity, 3),
        )
        return True
    survivor, loser = pair
    if not await _apply_merge(run.repo, survivor, loser):
        outcome.skipped_changed += 1
        _count_pair("stale")
        return False
    _count_pair("merged")
    outcome.merges_applied += 1
    run.consumed.add(loser.id)
    logger.info(
        "memory_pair_consolidated",
        user_id=str(run.user_id),
        survivor_id=str(survivor.id),
        loser_id=str(loser.id),
        category=survivor.category,
        similarity=round(similarity, 3),
        survivor_importance=round(survivor.importance or 0.7, 2),
    )
    return True


async def _settle_row(run: _AccountPass, row: Memory) -> bool:
    """Examine one memory's near-duplicates; True when every pair of it was examined.

    A pair examined from its other side during this pass is not examined again. A
    memory with more near-duplicates than one pass may examine, or with a pair the
    account's budget left unexamined, stays pending.
    """
    limit = run.thresholds.max_pairs
    neighbours = await run.repo.find_near_duplicates(
        row.id, run.user_id, run.thresholds.similarity, limit + 1
    )
    complete = len(neighbours) <= limit
    for other, similarity in neighbours:
        key = frozenset((row.id, other.id))
        if key in run.examined:
            continue
        if run.budget == 0:
            return False
        run.examined.add(key)
        if not await _examine_pair(run, row, other, similarity):
            complete = False
        if row.id in run.consumed:
            break
    return complete


async def _consolidate_account(
    repo: MemoryRepository, user_id: UUID, thresholds: _Thresholds
) -> _AccountOutcome:
    """One account's pass over the memories it has not compared yet (ADR-405).

    Args:
        repo: The account's repository, on a session of its own.
        user_id: The account.
        thresholds: The pass's settings.

    Returns:
        What the pass examined, merged, stamped and left pending.
    """
    run = _AccountPass(repo, user_id, thresholds, budget=thresholds.max_pairs)
    for row in await repo.get_unchecked_for_consolidation(user_id):
        if row.id in run.consumed:
            continue
        complete = await _settle_row(run, row)
        if row.id in run.consumed:
            continue
        if complete and await repo.mark_consolidation_checked(row.id, user_id, row.updated_at):
            run.outcome.memories_checked += 1
        else:
            run.outcome.memories_pending += 1
    return run.outcome


async def consolidate_memories() -> dict[str, Any]:
    """Daily memory consolidation job, one transaction per account.

    For each user with memories, compares the memories not compared yet with their
    near-duplicates, applies the skip rules, supersedes the loser of each merged
    pair, and stamps every memory whose pairs were all examined. One account's
    failure rolls back that account alone.

    Metrics:
        - background_job_duration_seconds{job_name="memory_consolidation"}
        - background_job_errors_total{job_name="memory_consolidation"}

    Returns:
        Stats dict: pairs_found, merges_applied, the skipped counters,
        memories_checked, memories_pending, accounts_failed, users_processed.
    """
    from src.domains.memories.repository import MemoryRepository
    from src.infrastructure.database.session import get_db_context

    # Distributed lock to prevent concurrent runs across workers.
    redis = await get_redis_cache()
    if redis:
        async with SchedulerLock(redis, SCHEDULER_JOB_MEMORY_CONSOLIDATION) as lock:
            if not lock.acquired:
                return {"status": "skipped", "reason": "lock_busy"}

    if not settings.memory_consolidation_enabled:
        logger.info("memory_consolidation_skipped", reason="disabled_by_flag")
        return {"status": "skipped", "reason": "disabled"}

    start_time = time.perf_counter()
    job_name = "memory_consolidation"

    stats: dict[str, Any] = {counter.name: 0 for counter in fields(_AccountOutcome)}
    stats.update(accounts_failed=0, users_processed=0)

    try:
        thresholds = _Thresholds(
            similarity=settings.memory_consolidation_similarity_threshold,
            max_pairs=settings.memory_consolidation_max_pairs_per_user,
            emotional_diff_skip=settings.memory_consolidation_emotional_diff_skip,
        )
        logger.info(
            "memory_consolidation_started",
            similarity_threshold=thresholds.similarity,
            max_pairs_per_user=thresholds.max_pairs,
            emotional_diff_skip=thresholds.emotional_diff_skip,
        )

        async with get_db_context() as db:
            user_ids = await MemoryRepository(db).get_user_ids_with_memories()

        for user_id in user_ids:
            stats["users_processed"] += 1
            try:
                async with get_db_context() as db:
                    outcome = await _consolidate_account(MemoryRepository(db), user_id, thresholds)
            except Exception as e:
                # The account's transaction rolled back with it; the others go on.
                stats["accounts_failed"] += 1
                logger.warning(
                    "memory_consolidation_account_failed",
                    user_id=str(user_id),
                    error_type=type(e).__name__,
                )
                continue
            for counter in fields(_AccountOutcome):
                stats[counter.name] += getattr(outcome, counter.name)

        duration = time.perf_counter() - start_time
        background_job_duration_seconds.labels(job_name=job_name).observe(duration)

        logger.info(
            "memory_consolidation_completed",
            **stats,
            duration_seconds=round(duration, 3),
        )

        return stats

    except Exception as e:
        background_job_errors_total.labels(job_name=job_name).inc()

        duration = time.perf_counter() - start_time
        background_job_duration_seconds.labels(job_name=job_name).observe(duration)

        logger.exception(
            "memory_consolidation_failed",
            error_type=type(e).__name__,
            duration_seconds=round(duration, 3),
        )
        raise
