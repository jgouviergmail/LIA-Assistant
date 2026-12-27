"""The statistics read on a real PostgreSQL: exact sums over a window of UTC days (ADR-374)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time_utils import now_utc
from src.domains.chat.models import TokenUsageLog
from src.domains.llm_config import jev_statistics_read
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_statistics_read import read_jev_statistics
from src.domains.llm_config.jev_statistics_repository import (
    JevStatisticsBatch,
    JevStatisticsRepository,
)
from src.domains.users.models import User

pytestmark = pytest.mark.integration

ENDPOINT = "/api/v1/admin/llm-config/jev/statistics"
EMAIL = JevUsage.EMAIL_CLASSIFICATION
PRESENCE = JevUsage.MEMORY_REFERENCE_PRESENCE
SELECTION = JevUsage.MEMORY_SELECTION


def _usage(response: Any, usage: JevUsage) -> Any:
    return next(item for item in response.usages if item.usage is usage)


async def test_the_window_sums_exactly_what_was_counted_in_it(async_session: AsyncSession) -> None:
    session = async_session
    before = await read_jev_statistics(session, days=7)
    today = now_utc().date()
    old = today - timedelta(days=7)  # the day just outside a 7-day window

    batch = JevStatisticsBatch()
    batch.judgements[(today, EMAIL.value, "priority", 80)] += 3
    batch.judgements[(today - timedelta(days=6), EMAIL.value, "priority", 80)] += 2
    batch.judgements[(old, EMAIL.value, "priority", 80)] += 100
    batch.outcomes[(today, EMAIL.value, "classified")] += 4
    batch.outcomes[(today, EMAIL.value, "uncertain")] += 2
    batch.outcomes[(old, EMAIL.value, "classified")] += 100
    batch.fallback[(today, PRESENCE.value, "absence", 93, True)] += 6
    batch.fallback[(today, PRESENCE.value, "absence", 93, False)] += 1
    batch.fallback[(today - timedelta(days=6), PRESENCE.value, "absence", 93, True)] += 2
    batch.fallback[(old, PRESENCE.value, "absence", 93, True)] += 100
    await JevStatisticsRepository(session).upsert(batch)

    slot = JEV_USAGES[EMAIL].llm_type
    inside = datetime.combine(today, time(12), tzinfo=UTC)
    outside = datetime.combine(old, time(12), tzinfo=UTC)
    for created_at, latency, cost in (
        (inside, 100, "0.001"),
        (inside, 300, "0.002"),
        (outside, 9, "9"),
    ):
        session.add(
            TokenUsageLog(
                user_id=uuid4(),
                run_id=f"stats-{uuid4().hex}",
                node_name="jev_email_classification",
                model_name="jev-1.14.0",
                cost_eur=Decimal(cost),
                latency_ms=latency,
                llm_type=slot,
                created_at=created_at,
            )
        )
    await session.flush()

    after = await read_jev_statistics(session, days=7)
    email, email_before = _usage(after, EMAIL), _usage(before, EMAIL)
    priority = next(gate for gate in email.gates if gate.key == "priority")
    priority_before = next(gate for gate in email_before.gates if gate.key == "priority")
    assert priority.buckets[80] - priority_before.buckets[80] == 5
    assert email.outcomes.get("classified", 0) - email_before.outcomes.get("classified", 0) == 4
    # Six operations ended inside the window; the four classified ones concluded.
    assert email.operations - email_before.operations == 6
    assert email.concluded - email_before.concluded == 4
    assert after.operations - before.operations == 6
    assert after.calls - before.calls == 2
    assert email.calls - email_before.calls == 2
    assert round(email.cost_eur - email_before.cost_eur, 6) == 0.003
    if email_before.calls == 0:
        assert email.latency_p50_ms == 200
    # A compared gate reads what the existing processing decided, inside the window only.
    absence = _usage(after, PRESENCE).gates[0].agreement
    absence_before = _usage(before, PRESENCE).gates[0].agreement
    assert absence is not None and absence_before is not None
    assert absence.agreed[93] - absence_before.agreed[93] == 8
    assert absence.disagreed[93] - absence_before.disagreed[93] == 1
    # A gate nothing decides in place of reads no agreement at all.
    assert all(gate.agreement is None for gate in email.gates)


async def test_two_usages_sharing_a_slot_each_read_their_own_calls(
    async_session: AsyncSession,
) -> None:
    """Two usages decide on one slot. Each call is filed under its usage's own name by
    the decision door: the screen never hands one's bill to the other. Measured on the
    development instance on 2026-12-22: an observation's calls, cost and latency all read
    under its application, which was switched off.

    The pair is declared here rather than read from the shipped registry: which usages
    share a slot there changes with the features, the statement that tells their calls
    apart does not."""
    session = async_session
    first, second = JevUsage.STORY_REPEAT, JevUsage.MEETING_TEMPLATE
    slot = f"jev_shared_{uuid4().hex[:12]}"
    registry = {
        **JEV_USAGES,
        first: replace(JEV_USAGES[first], llm_type=slot),
        second: replace(JEV_USAGES[second], llm_type=slot),
    }
    inside = datetime.combine(now_utc().date(), time(12), tzinfo=UTC)
    for usage, latency, cost in (
        (first, 100, "0.001"),
        (first, 200, "0.002"),
        (first, 300, "0.003"),
        (second, 900, "0.010"),
    ):
        session.add(
            TokenUsageLog(
                user_id=uuid4(),
                run_id=f"stats-{uuid4().hex}",
                node_name=f"jev_{usage.value}",
                model_name="jev-1.16.0",
                cost_eur=Decimal(cost),
                latency_ms=latency,
                llm_type=slot,
                created_at=inside,
            )
        )
    await session.flush()

    with patch.object(jev_statistics_read, "JEV_USAGES", registry):
        read = await read_jev_statistics(session, days=7)

    # The slot is this test's own: nothing else was ever filed on it.
    seen, acted = _usage(read, first), _usage(read, second)
    assert (seen.calls, round(seen.cost_eur, 6), seen.latency_p50_ms) == (3, 0.006, 200)
    assert (acted.calls, round(acted.cost_eur, 6), acted.latency_p50_ms) == (1, 0.010, 900)


async def test_a_usage_reads_what_it_counted_of_its_own_work_in_the_window(
    async_session: AsyncSession,
) -> None:
    """The sums of the window's days, the day just outside left out; a name counted on
    several days is one figure, and a name nothing counted reads zero."""
    session = async_session
    before = _usage(await read_jev_statistics(session, days=7), SELECTION).tallies
    today = now_utc().date()
    old = today - timedelta(days=7)

    batch = JevStatisticsBatch()
    batch.tallies[(today, SELECTION.value, "added_facts")] += 5
    batch.tallies[(today - timedelta(days=6), SELECTION.value, "added_facts")] += 2
    batch.tallies[(old, SELECTION.value, "added_facts")] += 100
    batch.tallies[(today, SELECTION.value, "safety_alerts")] += 1
    await JevStatisticsRepository(session).upsert(batch)

    after = _usage(await read_jev_statistics(session, days=7), SELECTION).tallies

    assert list(after) == list(JEV_USAGES[SELECTION].tallies)
    assert {name: after[name] - before[name] for name in after} == {
        "added_facts": 7,
        "passing_facts_recalled": 0,
        "safety_alerts": 1,
    }
    assert _usage(await read_jev_statistics(session, days=7), EMAIL).tallies == {}


async def test_only_an_administrator_reads_the_statistics(
    authenticated_client: tuple[AsyncClient, User],
) -> None:
    client, _ = authenticated_client
    assert (await client.get(ENDPOINT)).status_code == 403


async def test_an_anonymous_request_is_refused(async_client: AsyncClient) -> None:
    assert (await async_client.get(ENDPOINT)).status_code == 401


async def test_the_window_is_bounded(admin_client: tuple[AsyncClient, User]) -> None:
    client, _ = admin_client
    ok = await client.get(ENDPOINT, params={"days": 30})
    assert ok.status_code == 200 and ok.json()["days"] == 30
    assert len(ok.json()["usages"]) == len(JEV_USAGES)
    for days in (0, 91, "x"):
        assert (await client.get(ENDPOINT, params={"days": days})).status_code == 422
