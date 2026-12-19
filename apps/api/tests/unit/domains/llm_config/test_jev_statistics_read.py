"""The statistics read lists every usage, rows or not, in six statements (ADR-374)."""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm_config import jev_statistics_read as module
from src.domains.llm_config.jev_gates import (
    JEV_GATES,
    JUDGEMENT_BUCKETS,
    OBSERVER_USAGES,
    gate_defaults,
)
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_settings import JevRouting

pytestmark = pytest.mark.unit

Rows = list[tuple[object, ...]]


def _empty_session() -> MagicMock:
    session = MagicMock(spec=AsyncSession)
    result = MagicMock()
    result.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    return session


async def test_a_usage_without_rows_reads_zeros_not_an_absence() -> None:
    session = _empty_session()
    routing = JevRouting(flags={}, thresholds={})
    with (
        patch.object(module, "read_routing", AsyncMock(return_value=routing)),
        patch.object(module, "now_utc", return_value=datetime(2026, 11, 8, 23, 59, tzinfo=UTC)),
    ):
        response = await module.read_jev_statistics(session, days=30)
    # Thirty whole UTC days, today included.
    assert response.since == date(2026, 10, 10)
    assert [item.usage for item in response.usages] == list(JEV_USAGES)
    assert session.execute.await_count == 5  # plus read_routing: six statements
    for item in response.usages:
        assert (item.calls, item.cost_eur, item.latency_p50_ms) == (0, 0.0, None)
        assert item.outcomes == {}
        assert [gate.key for gate in item.gates] == [g.key for g in JEV_GATES.get(item.usage, ())]
        assert all(gate.buckets == [0] * JUDGEMENT_BUCKETS for gate in item.gates)
        assert (item.agreement == []) is (item.usage in OBSERVER_USAGES)
        assert (item.agreement is None) is (item.usage not in OBSERVER_USAGES)


def _session_reading(
    *, outcomes: Rows | None = None, fallback: Rows | None = None, spend: Rows | None = None
) -> MagicMock:
    """A session answering the five statements in order: judgements, outcomes, the
    observers' agreement, the refused answers' agreement, spend."""
    session = MagicMock(spec=AsyncSession)
    answers = []
    for rows in ([], outcomes or [], [], fallback or [], spend or []):
        result = MagicMock()
        result.all.return_value = rows
        answers.append(result)
    session.execute = AsyncMock(side_effect=answers)
    return session


async def _read(session: MagicMock) -> module.JevStatisticsResponse:
    with patch.object(
        module, "read_routing", AsyncMock(return_value=JevRouting(flags={}, thresholds={}))
    ):
        return await module.read_jev_statistics(session, days=30)


async def test_the_server_sums_what_concluded_from_each_usage_own_words() -> None:
    """A figure the screen shows is exact or absent: the page adds nothing up itself."""
    presence, observer = JevUsage.MEMORY_REFERENCE_PRESENCE, JevUsage.OBSERVE_MEMORY
    session = _session_reading(
        outcomes=[
            (presence.value, "no_references", 5),
            (presence.value, "references_preserved", 2),
            (presence.value, "uncertain", 3),
            (presence.value, "timeout", 1),
            (observer.value, "observed", 4),
            (observer.value, "timeout", 1),
            # « observed » concludes an observer, never the presence judgement.
            (presence.value, "observed", 1),
        ],
        spend=[
            (JEV_USAGES[presence].llm_type, 12, 0.004, 180.0),
            (JEV_USAGES[observer].llm_type, 5, 0.001, 200.0),
        ],
    )
    response = await _read(session)

    by_usage = {item.usage: item for item in response.usages}
    assert (by_usage[presence].operations, by_usage[presence].concluded) == (12, 7)
    assert (by_usage[observer].operations, by_usage[observer].concluded) == (5, 4)
    idle = by_usage[JevUsage.MEETING_TEMPLATE]
    assert (idle.operations, idle.concluded) == (0, 0)
    assert (response.operations, response.calls) == (17, 17)
    assert response.cost_eur == pytest.approx(0.005)


async def test_a_compared_gate_reads_what_the_existing_processing_decided() -> None:
    """Agreed and not, on the judgement's own buckets; a gate nothing decides for reads none."""
    presence = JevUsage.MEMORY_REFERENCE_PRESENCE
    session = _session_reading(
        fallback=[
            (presence.value, "absence", 97, True, 6),
            (presence.value, "absence", 97, False, 1),
            (presence.value, "absence", 80, False, 2),
            # A bucket no judgement can land in is ignored, never an index error.
            (presence.value, "absence", 140, True, 9),
        ]
    )
    response = await _read(session)

    by_usage = {item.usage: item for item in response.usages}
    absence = by_usage[presence].gates[0].agreement
    assert absence is not None
    assert (absence.agreed[97], absence.disagreed[97], absence.disagreed[80]) == (6, 1, 2)
    assert (sum(absence.agreed), sum(absence.disagreed)) == (6, 3)
    assert len(absence.agreed) == len(absence.disagreed) == JUDGEMENT_BUCKETS
    # Compared with no row yet: zeros, so the screen says « nothing compared », not « never ».
    template = by_usage[JevUsage.MEETING_TEMPLATE].gates[0].agreement
    assert template is not None and sum(template.agreed) + sum(template.disagreed) == 0
    # An uncertain label shows no badge: nothing decides in its place.
    assert all(gate.agreement is None for gate in by_usage[JevUsage.EMAIL_CLASSIFICATION].gates)


async def test_each_gate_reads_the_threshold_the_next_operation_decides_with() -> None:
    routing = JevRouting(
        flags={}, thresholds={JevUsage.EMAIL_CLASSIFICATION.value: '{"priority":"0.60"}'}
    )
    with patch.object(module, "read_routing", AsyncMock(return_value=routing)):
        response = await module.read_jev_statistics(_empty_session(), days=1)
    email = next(i for i in response.usages if i.usage is JevUsage.EMAIL_CLASSIFICATION)
    # The stored value replaces its gate alone; every other one reads its declared default.
    declared = {
        key: float(value) for key, value in gate_defaults(JevUsage.EMAIL_CLASSIFICATION).items()
    }
    assert declared["priority"] != 0.6
    assert {gate.key: gate.threshold for gate in email.gates} == {**declared, "priority": 0.6}
