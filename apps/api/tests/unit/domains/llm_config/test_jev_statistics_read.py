"""The statistics read lists every usage, rows or not, in six statements (ADR-374)."""

from dataclasses import replace
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm_config import jev_statistics_read as module
from src.domains.llm_config.jev_gates import JEV_GATES, JUDGEMENT_BUCKETS, gate_defaults
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage, JevUsageSpec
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
        # A sum the usage declares reads zero where nothing was counted, never an absence.
        assert item.tallies == dict.fromkeys(JEV_USAGES[item.usage].tallies, 0)
        assert [gate.key for gate in item.gates] == [g.key for g in JEV_GATES[item.usage]]
        assert item.gates and all(gate.buckets == [0] * JUDGEMENT_BUCKETS for gate in item.gates)


def _session_reading(
    *,
    outcomes: Rows | None = None,
    tallies: Rows | None = None,
    fallback: Rows | None = None,
    spend: Rows | None = None,
) -> MagicMock:
    """A session answering the five statements in order: judgements, outcomes, the
    usages' own sums, the refused answers' agreement, spend."""
    session = MagicMock(spec=AsyncSession)
    answers = []
    for rows in ([], outcomes or [], tallies or [], fallback or [], spend or []):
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
    presence, observer = JevUsage.MEMORY_REFERENCE_PRESENCE, JevUsage.STORY_REPEAT
    session = _session_reading(
        outcomes=[
            (presence.value, "no_references", 5),
            (presence.value, "references_preserved", 2),
            (presence.value, "uncertain", 3),
            (presence.value, "timeout", 1),
            (observer.value, "observed", 4),
            (observer.value, "timeout", 1),
            # « observed » concludes an observing usage, never the presence judgement.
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


def _sharing_a_slot() -> dict[JevUsage, JevUsageSpec]:
    """A registry of three usages, two of them deciding on ONE slot.

    Declared here rather than read from the shipped registry: which usages share a slot
    there changes with the features, the rule that tells their calls apart does not.
    """
    first, second, alone = (
        JevUsage.STORY_REPEAT,
        JevUsage.MEETING_TEMPLATE,
        JevUsage.MEMORY_REFERENCE_PRESENCE,
    )
    return {
        first: replace(JEV_USAGES[first], llm_type="jev_shared_slot"),
        second: replace(JEV_USAGES[second], llm_type="jev_shared_slot"),
        alone: JEV_USAGES[alone],
    }


def test_every_shipped_usage_keeps_a_key_of_its_own_for_its_calls() -> None:
    """No usage loses its key to another — a lost key is a bill the screen shows under
    the wrong usage, or not at all."""
    owners, _shared = module._spend_owners()

    assert sorted(usage.value for usage in owners.values()) == sorted(
        usage.value for usage in JEV_USAGES
    )


def test_two_usages_on_one_slot_are_told_apart_by_the_name_of_their_calls() -> None:
    """A usage's calls are its slot's; on a slot two usages share, each call counts for
    the name it was filed under. A slot of one usage alone still names it."""
    registry = _sharing_a_slot()
    first, second, alone = registry

    with patch.object(module, "JEV_USAGES", registry):
        owners, shared = module._spend_owners()

    assert shared == ["jev_shared_slot"]
    assert owners == {
        f"jev_{first.value}": first,
        f"jev_{second.value}": second,
        registry[alone].llm_type: alone,
    }


async def test_a_call_filed_under_its_usage_name_counts_for_that_usage() -> None:
    """On a shared slot the aggregate's key is the call's name, never the slot."""
    registry = _sharing_a_slot()
    first, second, alone = registry
    session = _session_reading(
        outcomes=[],
        spend=[
            (f"jev_{first.value}", 3, 0.006, 200.0),
            (f"jev_{second.value}", 1, 0.010, 900.0),
            (registry[alone].llm_type, 2, 0.002, 150.0),
            # A name no usage carries is counted for none.
            ("jev_no_such_usage", 7, 1.0, 5.0),
        ],
    )
    with patch.object(module, "JEV_USAGES", registry):
        response = await _read(session)

    by_usage = {item.usage: item for item in response.usages}
    assert (by_usage[first].calls, by_usage[first].latency_p50_ms) == (3, 200)
    assert (by_usage[second].calls, by_usage[second].latency_p50_ms) == (1, 900)
    assert by_usage[first].cost_eur == pytest.approx(0.006)
    assert by_usage[alone].calls == 2
    assert response.calls == 6


async def test_a_usage_reads_the_sums_it_declares_and_nothing_else() -> None:
    """What a usage counted of its own work, in the order its registry entry declares:
    zero where nothing was counted, and no row under a name it does not declare — a
    retired name's old rows, or another usage's, never reach the screen."""
    selection, other = JevUsage.MEMORY_SELECTION, JevUsage.MEETING_TEMPLATE
    assert JEV_USAGES[other].tallies == ()
    session = _session_reading(
        tallies=[
            (selection.value, "safety_alerts", 1),
            (selection.value, "added_facts", 12),
            (selection.value, "a_retired_name", 40),
            (other.value, "added_facts", 9),
        ]
    )
    response = await _read(session)

    by_usage = {item.usage: item for item in response.usages}
    counted = by_usage[selection].tallies
    assert counted == {"added_facts": 12, "passing_facts_recalled": 0, "safety_alerts": 1}
    assert list(counted) == list(JEV_USAGES[selection].tallies)
    assert by_usage[other].tallies == {}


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
