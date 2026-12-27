"""What the administration screen reads of JEV's durable statistics (ADR-374).

One window of whole UTC days, ending today. Volume, cost and the median latency come
from ONE aggregate over ``token_usage_logs`` grouped by slot — or, on a slot two usages
share (an observation and its application, ``jev_registry``), by the name each call was
filed under; each counter table is read by ONE ``GROUP BY``: six statements, whatever
the number of usages, and no loop issues a query.
"""

from collections import Counter
from collections.abc import Hashable, Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import case, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time_utils import now_utc
from src.domains.chat.models import TokenUsageLog
from src.domains.llm_config.jev_gates import (
    JEV_GATES,
    JUDGEMENT_BUCKETS,
    GateKind,
    JevGate,
)
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_settings import read_routing, resolve_thresholds
from src.domains.llm_config.jev_statistics_models import (
    JevFallbackAgreementDaily,
    JevJudgementDaily,
    JevOutcomeDaily,
    JevTallyDaily,
)

#: (usage, gate key) → judgements per bucket.
_Judgements = dict[tuple[str, str], list[int]]
#: (usage, gate key, agreed) → unapplied answers per bucket.
_Compared = dict[tuple[str, str, bool], list[int]]
#: usage → (billed calls, cost in euros, median latency in ms).
_Spend = dict[JevUsage, tuple[int, float, float | None]]


class JevGateAgreement(BaseModel):
    """Answers one gate did not apply, beside what the existing processing then decided."""

    agreed: list[int] = Field(
        description="Unapplied answers the existing processing confirmed, per bucket 0..100 "
        "(the judgement's own buckets)."
    )
    disagreed: list[int] = Field(
        description="Unapplied answers the existing processing decided otherwise, per bucket."
    )


class JevGateStatistics(BaseModel):
    """Every judgement of one gate over the window, by bucket."""

    key: str = Field(description="Gate key within its usage.")
    kind: GateKind = Field(description="What the score is; decides how a bucket concludes.")
    threshold: float = Field(description="The threshold the next operation decides with.")
    buckets: list[int] = Field(
        description="Judgements per bucket, index 0..100 (jev_gates.judgement_bucket): a "
        "confidence concludes from bucket threshold × 100 up, a margin up to it."
    )
    agreement: JevGateAgreement | None = Field(
        description="What the existing processing decided of the answers this gate did not "
        "apply; None for a gate nothing decides in place of (jev_gates: not compared)."
    )


class JevUsageStatistics(BaseModel):
    """One usage's window: what it cost, how it ended, how its gates judged."""

    usage: JevUsage = Field(description="Registered integration point.")
    calls: int = Field(description="Billed calls over the window.")
    cost_eur: float = Field(description="What those calls cost, in euros.")
    latency_p50_ms: int | None = Field(description="Median call latency; None without calls.")
    outcomes: dict[str, int] = Field(description="Operations per outcome code.")
    operations: int = Field(description="Operations over the window, whatever their outcome.")
    concluded: int = Field(
        description="Operations whose JEV answer was applied: the outcomes the usage "
        "declares concluded (jev_registry). The rest is a doubt or a failure."
    )
    tallies: dict[str, int] = Field(
        description="What the usage counted of its own work over the window, under each "
        "name its registry entry declares, in that order: zero where nothing was counted, "
        "an empty object for a usage that declares none."
    )
    gates: list[JevGateStatistics] = Field(description="One entry per declared gate.")


class JevStatisticsResponse(BaseModel):
    """The window read, every shipped usage listed, rows or not."""

    days: int = Field(description="Whole UTC days covered, today included.")
    since: date = Field(description="The first UTC day of the window.")
    calls: int = Field(description="Billed calls of every usage over the window.")
    cost_eur: float = Field(description="What every usage cost over the window, in euros.")
    operations: int = Field(description="Operations of every usage over the window.")
    usages: list[JevUsageStatistics] = Field(description="Every shipped usage, in order.")


def _no_count() -> list[int]:
    """One count per bucket, all at zero."""
    return [0] * JUDGEMENT_BUCKETS


def _by_bucket[K: Hashable](rows: Iterable[tuple[K, int, int]]) -> dict[K, list[int]]:
    """Fold ``(key, bucket, count)`` rows into counts per bucket under each key.

    A bucket no judgement can land in is ignored rather than raised on: the tables'
    CHECK holds it within 0..100, and a read never fails a screen on one stray row.
    """
    folded: dict[K, list[int]] = {}
    for key, bucket, count in rows:
        if 0 <= bucket < JUDGEMENT_BUCKETS:
            folded.setdefault(key, _no_count())[bucket] += int(count)
    return folded


async def _judgements(db: AsyncSession, since: date) -> _Judgements:
    """Every judgement of the window, per gate and bucket."""
    rows = await db.execute(
        select(
            JevJudgementDaily.usage,
            JevJudgementDaily.gate_key,
            JevJudgementDaily.bucket,
            func.sum(JevJudgementDaily.count),
        )
        .where(JevJudgementDaily.day >= since)
        .group_by(JevJudgementDaily.usage, JevJudgementDaily.gate_key, JevJudgementDaily.bucket)
    )
    return _by_bucket(
        ((usage, gate_key), bucket, count) for usage, gate_key, bucket, count in rows.all()
    )


async def _outcomes(db: AsyncSession, since: date) -> dict[str, dict[str, int]]:
    """How the operations of the window ended, per usage and outcome code."""
    rows = await db.execute(
        select(JevOutcomeDaily.usage, JevOutcomeDaily.outcome, func.sum(JevOutcomeDaily.count))
        .where(JevOutcomeDaily.day >= since)
        .group_by(JevOutcomeDaily.usage, JevOutcomeDaily.outcome)
    )
    outcomes: dict[str, dict[str, int]] = {}
    for usage, outcome, count in rows.all():
        outcomes.setdefault(usage, {})[outcome] = int(count)
    return outcomes


async def _tallies(db: AsyncSession, since: date) -> dict[str, dict[str, int]]:
    """What each usage counted of its own work in the window, per usage and name."""
    rows = await db.execute(
        select(JevTallyDaily.usage, JevTallyDaily.tally, func.sum(JevTallyDaily.count))
        .where(JevTallyDaily.day >= since)
        .group_by(JevTallyDaily.usage, JevTallyDaily.tally)
    )
    counted: dict[str, dict[str, int]] = {}
    for usage, tally, count in rows.all():
        counted.setdefault(usage, {})[tally] = int(count)
    return counted


async def _fallback_agreement(db: AsyncSession, since: date) -> _Compared:
    """The unapplied answers of the window, by what the existing processing decided."""
    key = (
        JevFallbackAgreementDaily.usage,
        JevFallbackAgreementDaily.gate_key,
        JevFallbackAgreementDaily.bucket,
        JevFallbackAgreementDaily.agreed,
    )
    rows = await db.execute(
        select(*key, func.sum(JevFallbackAgreementDaily.count))
        .where(JevFallbackAgreementDaily.day >= since)
        .group_by(*key)
    )
    return _by_bucket(
        ((usage, gate_key, bool(agreed)), bucket, count)
        for usage, gate_key, bucket, agreed, count in rows.all()
    )


def _spend_owners() -> tuple[dict[str, JevUsage], list[str]]:
    """What names the usage a billed call counts for, and the slots two usages share.

    A usage's calls are its slot's. Where two usages decide on ONE slot — an observation
    and its application — the slot cannot tell them apart: each call then counts for the
    name the decision door filed it under (``jev_runtime``: ``jev_<usage>``).

    Returns:
        The key of a call (its slot, or its name on a shared slot) → its usage; and the
        shared slots.
    """
    held = Counter(spec.llm_type for spec in JEV_USAGES.values())
    shared = sorted(slot for slot, usages in held.items() if usages > 1)
    owners = {
        (f"jev_{usage.value}" if spec.llm_type in shared else spec.llm_type): usage
        for usage, spec in JEV_USAGES.items()
    }
    return owners, shared


async def _spend(db: AsyncSession, since: date) -> _Spend:
    """Billed calls, cost and median latency of the window, per usage (``_spend_owners``)."""
    owners, shared = _spend_owners()
    owner = case(
        (TokenUsageLog.llm_type.in_(shared), TokenUsageLog.node_name),
        else_=TokenUsageLog.llm_type,
    )
    rows = await db.execute(
        select(
            owner,
            func.count(),
            func.coalesce(func.sum(TokenUsageLog.cost_eur), 0),
            func.percentile_cont(0.5).within_group(TokenUsageLog.latency_ms.asc()),
        ).where(
            TokenUsageLog.llm_type.in_(sorted({spec.llm_type for spec in JEV_USAGES.values()})),
            TokenUsageLog.created_at >= datetime.combine(since, time.min, tzinfo=UTC),
        )
        # By position: the same expression written twice would be bound twice, and
        # PostgreSQL would not read the two as one.
        .group_by(literal_column("1"))
    )
    return {
        owners[key]: (int(calls), float(cost), p50)
        for key, calls, cost, p50 in rows.all()
        if key in owners
    }


def _gate_statistics(
    usage: JevUsage,
    gate: JevGate,
    threshold: Decimal,
    judgements: _Judgements,
    compared: _Compared,
) -> JevGateStatistics:
    """One gate's window: its judgements and, when it is compared, their agreement."""
    agreement = (
        JevGateAgreement(
            agreed=compared.get((usage.value, gate.key, True), _no_count()),
            disagreed=compared.get((usage.value, gate.key, False), _no_count()),
        )
        if gate.compared
        else None
    )
    return JevGateStatistics(
        key=gate.key,
        kind=gate.kind,
        threshold=float(threshold),
        buckets=judgements.get((usage.value, gate.key), _no_count()),
        agreement=agreement,
    )


async def read_jev_statistics(db: AsyncSession, *, days: int) -> JevStatisticsResponse:
    """Read the last ``days`` UTC days of JEV's statistics.

    Args:
        db: A session; nothing is written.
        days: Whole UTC days, today included (the route bounds it).

    Returns:
        Every shipped usage with its calls, cost, median latency, outcomes, how many
        of its operations concluded, the sums it declares of its own work (a name its
        registry entry no longer declares is not read back), the bucketed judgements of
        each gate — with, for a compared gate, what the existing processing decided of
        the answers it did not apply; then the window's totals over every usage.
    """
    since = now_utc().date() - timedelta(days=days - 1)
    routing = await read_routing(db)
    # One session, so one statement at a time: a session is never shared by tasks.
    judgements = await _judgements(db, since)
    outcomes = await _outcomes(db, since)
    counted = await _tallies(db, since)
    compared = await _fallback_agreement(db, since)
    spend = await _spend(db, since)

    usages: list[JevUsageStatistics] = []
    for usage, spec in JEV_USAGES.items():
        calls, cost, p50 = spend.get(usage, (0, 0.0, None))
        resolved = resolve_thresholds(usage, routing.thresholds.get(usage.value))
        ended = outcomes.get(usage.value, {})
        summed = counted.get(usage.value, {})
        usages.append(
            JevUsageStatistics(
                usage=usage,
                calls=calls,
                cost_eur=cost,
                latency_p50_ms=round(p50) if p50 is not None else None,
                outcomes=ended,
                operations=sum(ended.values()),
                concluded=sum(
                    count for code, count in ended.items() if code in spec.concluded_outcomes
                ),
                tallies={name: summed.get(name, 0) for name in spec.tallies},
                gates=[
                    _gate_statistics(usage, gate, resolved[gate.key], judgements, compared)
                    for gate in JEV_GATES[usage]
                ],
            )
        )
    return JevStatisticsResponse(
        days=days,
        since=since,
        calls=sum(item.calls for item in usages),
        cost_eur=sum(item.cost_eur for item in usages),
        operations=sum(item.operations for item in usages),
        usages=usages,
    )
