"""What an account spent in its cycle, and one slot's share of it, on a real server.

The cycle's cost is the figure the usage-limits screen shows (the statistics row: models,
Google calls and images together); the slot's share is ONE aggregate over the usage
ledger since that cycle began. Both read zero once the statistics row is from a past
cycle, exactly as the screen does.

That screen shows an account a model lives in what its own model spent, beside the whole;
a person's account carries nothing there, and costs the page no reading of its ledger.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.chat.models import TokenUsageLog, UserStatistics
from src.domains.chat.service import StatisticsService
from src.domains.resident.models import Resident
from src.domains.usage_limits.schemas import (
    AdminUserUsageLimitResponse,
    UsageBlockUpdate,
    UsageLimitUpdate,
)
from src.domains.usage_limits.service import CycleSpend, UsageLimitService
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_SLOT = "resident_mind"


async def _user(session: AsyncSession, *, signed_up_days_ago: int = 40) -> User:
    user = User(
        email=f"cycle_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="An account",
        created_at=datetime.now(UTC) - timedelta(days=signed_up_days_ago),
    )
    session.add(user)
    await session.flush()
    return user


def _statistics(user: User, *, cycle_start: datetime, **costs: Decimal) -> UserStatistics:
    return UserStatistics(user_id=user.id, current_cycle_start=cycle_start, **costs)


def _call(
    user: User, *, slot: str, at: datetime, tokens: tuple[int, int, int], cost: str
) -> TokenUsageLog:
    prompt, completion, cached = tokens
    return TokenUsageLog(
        user_id=user.id,
        run_id=f"run-{uuid.uuid4().hex[:8]}",
        node_name="a node",
        model_name="a-model",
        prompt_tokens=prompt,
        completion_tokens=completion,
        cached_tokens=cached,
        cost_eur=Decimal(cost),
        llm_type=slot,
        created_at=at,
    )


async def test_the_share_is_the_ledgers_since_the_cycle_began(async_session: AsyncSession) -> None:
    user = await _user(async_session)
    cycle_start = StatisticsService.calculate_cycle_start(user.created_at)
    inside = cycle_start + timedelta(minutes=1)
    async_session.add_all(
        [
            _statistics(user, cycle_start=cycle_start, cycle_cost_eur=Decimal("0.07")),
            _call(user, slot=_SLOT, at=inside, tokens=(600, 300, 100), cost="0.03"),
            _call(user, slot=_SLOT, at=inside, tokens=(10, 5, 0), cost="0.02"),
            _call(user, slot="response", at=inside, tokens=(9_000, 0, 0), cost="0.02"),
            # Last cycle's spend of the same slot: not this cycle's.
            _call(
                user,
                slot=_SLOT,
                at=cycle_start - timedelta(minutes=1),
                tokens=(50_000, 0, 0),
                cost="9.99",
            ),
        ]
    )
    await async_session.flush()

    spend = await UsageLimitService(async_session).cycle_spend([user.id], slot=_SLOT)

    assert spend == {
        user.id: CycleSpend(
            cycle_cost=Decimal("0.07"), slot_tokens=1_015, slot_cost=Decimal("0.05")
        )
    }


async def test_the_cycle_cost_is_the_usage_screens(async_session: AsyncSession) -> None:
    user = await _user(async_session)
    cycle_start = StatisticsService.calculate_cycle_start(user.created_at)
    async_session.add(
        _statistics(
            user,
            cycle_start=cycle_start,
            cycle_cost_eur=Decimal("0.10"),
            cycle_google_api_cost_eur=Decimal("0.20"),
            cycle_image_generation_cost_eur=Decimal("0.40"),
        )
    )
    await async_session.flush()

    spend = await UsageLimitService(async_session).cycle_spend([user.id], slot=_SLOT)

    assert spend[user.id].cycle_cost == Decimal("0.70")
    assert (spend[user.id].slot_tokens, spend[user.id].slot_cost) == (0, Decimal("0"))


async def test_a_statistics_row_of_a_past_cycle_reads_zero(async_session: AsyncSession) -> None:
    user = await _user(async_session, signed_up_days_ago=100)
    current = StatisticsService.calculate_cycle_start(user.created_at)
    stale_start = current - timedelta(days=31)
    async_session.add_all(
        [
            _statistics(user, cycle_start=stale_start, cycle_cost_eur=Decimal("3.00")),
            _call(
                user,
                slot=_SLOT,
                at=stale_start + timedelta(days=1),
                tokens=(1_000, 0, 0),
                cost="1.00",
            ),
        ]
    )
    await async_session.flush()

    spend = await UsageLimitService(async_session).cycle_spend([user.id], slot=_SLOT)

    assert spend[user.id] == CycleSpend(
        cycle_cost=Decimal("0"), slot_tokens=0, slot_cost=Decimal("0")
    )


async def test_an_account_that_never_spent_reads_zero(async_session: AsyncSession) -> None:
    user = await _user(async_session)

    spend = await UsageLimitService(async_session).cycle_spend([user.id], slot=_SLOT)

    assert spend[user.id] == CycleSpend(
        cycle_cost=Decimal("0"), slot_tokens=0, slot_cost=Decimal("0")
    )


async def test_each_account_reads_its_own_and_only_those_asked(
    async_session: AsyncSession,
) -> None:
    first, second, third = [await _user(async_session) for _ in range(3)]
    for user, cost in ((first, "0.01"), (second, "0.02"), (third, "0.04")):
        cycle_start = StatisticsService.calculate_cycle_start(user.created_at)
        async_session.add_all(
            [
                _statistics(user, cycle_start=cycle_start, cycle_cost_eur=Decimal(cost)),
                _call(
                    user,
                    slot=_SLOT,
                    at=cycle_start + timedelta(minutes=1),
                    tokens=(100, 0, 0),
                    cost=cost,
                ),
            ]
        )
    await async_session.flush()

    spend = await UsageLimitService(async_session).cycle_spend([first.id, second.id], slot=_SLOT)

    assert set(spend) == {first.id, second.id}
    assert spend[first.id].slot_cost == Decimal("0.01")
    assert spend[second.id].slot_cost == Decimal("0.02")


async def test_asking_for_nobody_reads_nothing(async_session: AsyncSession) -> None:
    assert await UsageLimitService(async_session).cycle_spend([], slot=_SLOT) == {}


async def _spent(session: AsyncSession, *, lived_in: bool) -> User:
    """An account whose cycle cost 0.07 €, 0.05 € of it on its own model's slot."""
    user = await _user(session)
    cycle_start = StatisticsService.calculate_cycle_start(user.created_at)
    inside = cycle_start + timedelta(minutes=1)
    session.add_all(
        [
            _statistics(user, cycle_start=cycle_start, cycle_cost_eur=Decimal("0.07")),
            _call(user, slot=_SLOT, at=inside, tokens=(600, 300, 100), cost="0.05"),
            _call(user, slot="response", at=inside, tokens=(9_000, 0, 0), cost="0.02"),
        ]
    )
    if lived_in:
        session.add(Resident(user_id=user.id, enabled=True, last_read_at=cycle_start))
    await session.flush()
    return user


async def _line(session: AsyncSession, user: User) -> AdminUserUsageLimitResponse:
    """The account's line of the administration's usage screen."""
    page = await UsageLimitService(session).get_admin_list(1, 20, search=user.email)
    (line,) = page.users
    return line


@asynccontextmanager
async def _statements(session: AsyncSession, asked: list[str]) -> AsyncIterator[None]:
    """Record every statement the session's own connection sends."""
    connection = (await session.connection()).sync_connection

    def sent(_: object, __: object, statement: str, *___: object) -> None:
        asked.append(statement)

    event.listen(connection, "before_cursor_execute", sent)
    try:
        yield
    finally:
        event.remove(connection, "before_cursor_execute", sent)


class TestTheUsageScreensLine:
    async def test_the_own_model_share_is_the_ledgers(self, async_session: AsyncSession) -> None:
        line = await _line(async_session, await _spent(async_session, lived_in=True))

        assert (line.own_model_cycle_tokens, line.own_model_cycle_cost) == (
            1_000,
            Decimal("0.05"),
        )
        assert line.cycle_cost == Decimal("0.07")

    async def test_a_person_s_account_carries_none(self, async_session: AsyncSession) -> None:
        line = await _line(async_session, await _spent(async_session, lived_in=False))

        assert (line.own_model_cycle_tokens, line.own_model_cycle_cost) == (None, None)
        assert line.cycle_cost == Decimal("0.07")

    async def test_an_account_switched_off_carries_none(self, async_session: AsyncSession) -> None:
        user = await _spent(async_session, lived_in=False)
        async_session.add(Resident(user_id=user.id, enabled=False, last_read_at=user.created_at))
        await async_session.flush()

        line = await _line(async_session, user)

        assert (line.own_model_cycle_tokens, line.own_model_cycle_cost) == (None, None)

    async def test_a_lived_in_account_that_never_spent_reads_zero_and_not_nothing(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        async_session.add(Resident(user_id=user.id, enabled=True, last_read_at=user.created_at))
        await async_session.flush()

        line = await _line(async_session, user)

        assert (line.own_model_cycle_tokens, line.own_model_cycle_cost) == (0, Decimal("0"))

    async def test_a_past_cycle_reads_zero_like_the_rest_of_the_line(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session, signed_up_days_ago=100)
        stale = StatisticsService.calculate_cycle_start(user.created_at) - timedelta(days=31)
        async_session.add_all(
            [
                _statistics(user, cycle_start=stale, cycle_cost_eur=Decimal("3.00")),
                _call(
                    user,
                    slot=_SLOT,
                    at=stale + timedelta(days=1),
                    tokens=(1_000, 0, 0),
                    cost="1.00",
                ),
                Resident(user_id=user.id, enabled=True, last_read_at=user.created_at),
            ]
        )
        await async_session.flush()

        line = await _line(async_session, user)

        assert (line.own_model_cycle_tokens, line.own_model_cycle_cost, line.cycle_cost) == (
            0,
            Decimal("0"),
            Decimal("0"),
        )

    async def test_an_act_on_the_limits_answers_the_same_line(
        self, async_session: AsyncSession
    ) -> None:
        user = await _spent(async_session, lived_in=True)
        service = UsageLimitService(async_session)

        limited = await service.update_limits(
            user.id, UsageLimitUpdate(token_limit_per_cycle=50_000), user.id
        )
        blocked = await service.toggle_block(
            user.id, UsageBlockUpdate(is_usage_blocked=True), user.id
        )

        for line in (limited, blocked):
            assert (line.own_model_cycle_tokens, line.own_model_cycle_cost) == (
                1_000,
                Decimal("0.05"),
            )

    async def test_the_page_asks_the_same_statements_however_many_accounts_it_lists(
        self, async_session: AsyncSession
    ) -> None:
        async def statements_of_a_page() -> list[str]:
            asked: list[str] = []
            async with _statements(async_session, asked):
                await UsageLimitService(async_session).get_admin_list(1, 100)
            return asked

        await _spent(async_session, lived_in=False)
        nobody = await statements_of_a_page()
        await _spent(async_session, lived_in=True)
        one = await statements_of_a_page()
        for _ in range(3):
            await _spent(async_session, lived_in=True)
            await _spent(async_session, lived_in=False)
        several = await statements_of_a_page()

        # The ledger is read once a model lives in an account of the page, and in one go.
        assert not [asked for asked in nobody if "token_usage_logs" in asked]
        assert len([asked for asked in one if "token_usage_logs" in asked]) == 1
        assert len(several) == len(one) == len(nobody) + 1
