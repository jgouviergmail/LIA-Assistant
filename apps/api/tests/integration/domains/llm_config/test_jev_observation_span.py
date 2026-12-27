"""A provisional observation's span read on PostgreSQL: its first day and its total.

The JEV screen counts an observation towards « OK » from its first observed day and the
searches it observed (``jev_admin.observation_window``); both come from the daily
outcome counters, ONE outcome of ONE usage — never another usage's, never a failure's.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm_config.jev_statistics_repository import (
    JevStatisticsBatch,
    JevStatisticsRepository,
)

pytestmark = pytest.mark.integration


async def test_the_span_is_the_first_day_and_the_total_of_one_outcome(
    async_session: AsyncSession,
) -> None:
    usage, other = f"test_{uuid4().hex[:12]}", f"test_{uuid4().hex[:12]}"
    batch = JevStatisticsBatch(
        outcomes=Counter(
            {
                (date(2026, 12, 19), usage, "observed"): 40,
                (date(2026, 12, 21), usage, "observed"): 14,
                (date(2026, 12, 18), usage, "timeout"): 3,
                (date(2026, 12, 10), other, "observed"): 99,
            }
        )
    )
    repository = JevStatisticsRepository(async_session)
    await repository.upsert(batch)

    assert await repository.observation_span(usage, "observed") == (date(2026, 12, 19), 54)
    assert await repository.observation_span(f"test_{uuid4().hex[:12]}", "observed") == (None, 0)
