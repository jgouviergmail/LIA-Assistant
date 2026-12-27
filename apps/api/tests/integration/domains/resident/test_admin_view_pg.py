"""What an administrator reads of the lived-in accounts, on a real server (spec 2026-12-22).

One row per declared account: its state, its next wake, the sessions of ITS day (counted
exactly, in the account's own zone), how the last one ended, what the cycle cost and its
own model's share. Nothing of the notebook, nothing of what was said.

The instants are those of a day the clocks change in Europe (2027-03-28), read in three
zones away from UTC: a day's boundary is the account's midnight, never UTC's.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RESIDENT_MIND_LLM_TYPE
from src.core.exceptions import ResourceNotFoundError
from src.core.security.utils import encrypt_data
from src.domains.chat.models import TokenUsageLog, UserStatistics
from src.domains.chat.service import StatisticsService
from src.domains.resident.admin_view import resident_admin_row, resident_admin_rows
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.vocabulary import ResidentState, SessionEnd, WakeTrigger
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User

pytestmark = pytest.mark.integration

NOW = datetime(2027, 3, 28, 10, 0, tzinfo=UTC)

_ALLOWED = UsageLimitCheckResult(
    allowed=True, status=UsageLimitStatus.OK, blocked_reason=None, exceeded_limit=None
)
_BLOCKED = UsageLimitCheckResult(
    allowed=False,
    status=UsageLimitStatus.BLOCKED_LIMIT,
    blocked_reason="Usage limit exceeded: cycle_cost",
    exceeded_limit="cycle_cost",
)


@pytest.fixture
def verdict() -> Iterator[AsyncMock]:
    """The ceilings' verdict, allowed unless a test says otherwise."""
    with patch.object(
        UsageLimitService, "check_user_allowed", AsyncMock(return_value=_ALLOWED)
    ) as asked:
        yield asked


async def _account(session: AsyncSession, *, zone: str = "Europe/Paris", **flags: object) -> User:
    values: dict[str, object] = {
        "email": f"view_{uuid.uuid4().hex[:8]}@test.local",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        "is_superuser": False,
        "full_name": "An account",
        "timezone": zone,
        "created_at": NOW - timedelta(days=40),
    }
    user = User(**{**values, **flags})
    session.add(user)
    await session.flush()
    return user


async def _resident(session: AsyncSession, user: User, **state: object) -> Resident:
    values: dict[str, object] = {"user_id": user.id, "enabled": True, "last_read_at": NOW}
    row = Resident(**{**values, **state})
    session.add(row)
    await session.flush()
    return row


def _session_at(user: User, started_at: datetime) -> ResidentSession:
    return ResidentSession(
        user_id=user.id,
        trigger=WakeTrigger.CLOCK,
        started_at=started_at,
        ended_at=started_at + timedelta(seconds=30),
        ending=SessionEnd.RESTED,
        run_id=f"run-{uuid.uuid4().hex[:8]}",
    )


class TestTheSessionsOfTheAccountsDay:
    @pytest.mark.parametrize(
        ("zone", "starts", "expected"),
        [
            # Midnight in Paris that day is 23:00 UTC the day before (CET, the clocks
            # move at 01:00 UTC).
            (
                "Europe/Paris",
                ["2027-03-27T22:59:59", "2027-03-27T23:00:00", "2027-03-28T09:00:00"],
                2,
            ),
            # Midnight in New York is 04:00 UTC (EDT).
            ("America/New_York", ["2027-03-28T03:59:59", "2027-03-28T04:00:00"], 1),
            # In Auckland it is already 23:00 on the 28th: its day began at 11:00 UTC the 27th.
            (
                "Pacific/Auckland",
                ["2027-03-27T10:59:59", "2027-03-27T11:00:00", "2027-03-28T09:59:59"],
                2,
            ),
        ],
    )
    async def test_they_are_counted_in_the_accounts_own_zone(
        self,
        async_session: AsyncSession,
        verdict: AsyncMock,
        zone: str,
        starts: list[str],
        expected: int,
    ) -> None:
        user = await _account(async_session, zone=zone)
        await _resident(async_session, user)
        async_session.add_all(
            [
                _session_at(user, datetime.fromisoformat(start).replace(tzinfo=UTC))
                for start in starts
            ]
        )
        await async_session.flush()

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.sessions_today == expected

    async def test_another_accounts_sessions_are_not_counted(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        other = await _account(async_session)
        await _resident(async_session, user)
        await _resident(async_session, other)
        async_session.add_all(
            [
                _session_at(user, NOW - timedelta(hours=1)),
                _session_at(other, NOW - timedelta(hours=1)),
                _session_at(other, NOW - timedelta(hours=2)),
            ]
        )
        await async_session.flush()

        rows = {row.user_id: row for row in await resident_admin_rows(async_session, now=NOW)}

        assert rows[user.id].sessions_today == 1
        assert rows[other.id].sessions_today == 2


class TestTheStateOfAnAccount:
    async def test_an_account_that_may_run_and_waits_is_asleep(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(
            async_session,
            user,
            next_wake_at=NOW + timedelta(hours=2),
            wake_trigger=WakeTrigger.MAIL,
            last_ending=SessionEnd.RESTED,
            last_ended_at=NOW - timedelta(hours=1),
        )

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.state is ResidentState.ASLEEP and row.enabled is True
        assert (row.email, row.full_name) == (user.email, "An account")
        assert row.next_wake_at == NOW + timedelta(hours=2)
        assert row.wake_trigger is WakeTrigger.MAIL
        assert (row.last_ending, row.last_ended_at) == (
            SessionEnd.RESTED,
            NOW - timedelta(hours=1),
        )

    async def test_a_claimed_account_is_in_session_whatever_else_is_true(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(
            async_session,
            user,
            paused_at=NOW,
            claim_token=uuid.uuid4(),
            claimed_at=NOW,
            worker_boot_id=uuid.uuid4(),
        )

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.state is ResidentState.IN_SESSION

    async def test_a_paused_account_says_why_to_the_administrator(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(
            async_session,
            user,
            paused_at=NOW,
            pause_note_encrypted=encrypt_data("until the review"),
        )

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.state is ResidentState.PAUSED
        assert (row.paused_at, row.pause_note) == (NOW, "until the review")

    async def test_a_reason_that_can_no_longer_be_read_does_not_hide_the_pause(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        # Sealed under a key the instance no longer holds: the list is still served.
        user = await _account(async_session)
        await _resident(
            async_session, user, paused_at=NOW, pause_note_encrypted="not-a-sealed-value"
        )

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert (row.state, row.pause_note) == (ResidentState.PAUSED, None)

    @pytest.mark.parametrize("reason", ["switched off", "promoted", "deactivated"])
    async def test_an_account_that_can_no_longer_be_lived_in_is_off(
        self, async_session: AsyncSession, verdict: AsyncMock, reason: str
    ) -> None:
        flags: dict[str, Any] = {
            "promoted": {"is_superuser": True},
            "deactivated": {"is_active": False},
        }.get(reason, {})
        user = await _account(async_session, **flags)
        await _resident(async_session, user, enabled=reason != "switched off")

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.state is ResidentState.OFF
        assert row.enabled is (reason != "switched off")

    async def test_an_account_a_ceiling_refuses_is_blocked(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(async_session, user)
        verdict.return_value = _BLOCKED

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert row.state is ResidentState.BLOCKED
        verdict.assert_awaited_once_with(user.id)

    async def test_the_verdict_is_asked_only_of_an_account_that_could_run(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        off = await _account(async_session)
        paused = await _account(async_session)
        running = await _account(async_session)
        await _resident(async_session, off, enabled=False)
        await _resident(async_session, paused, paused_at=NOW)
        await _resident(
            async_session,
            running,
            claim_token=uuid.uuid4(),
            claimed_at=NOW,
            worker_boot_id=uuid.uuid4(),
        )

        await resident_admin_rows(async_session, now=NOW)

        verdict.assert_not_awaited()


class TestWhatItCost:
    async def test_the_cycles_cost_and_its_own_models_share(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(async_session, user)
        cycle_start = StatisticsService.calculate_cycle_start(user.created_at)
        async_session.add_all(
            [
                UserStatistics(
                    user_id=user.id,
                    current_cycle_start=cycle_start,
                    cycle_cost_eur=Decimal("0.07"),
                ),
                TokenUsageLog(
                    user_id=user.id,
                    run_id="run-own",
                    node_name="a node",
                    model_name="a-model",
                    prompt_tokens=900,
                    completion_tokens=100,
                    cost_eur=Decimal("0.05"),
                    llm_type=RESIDENT_MIND_LLM_TYPE,
                    created_at=cycle_start + timedelta(minutes=1),
                ),
                TokenUsageLog(
                    user_id=user.id,
                    run_id="run-lia",
                    node_name="a node",
                    model_name="a-model",
                    prompt_tokens=9_000,
                    cost_eur=Decimal("0.02"),
                    llm_type="response",
                    created_at=cycle_start + timedelta(minutes=1),
                ),
            ]
        )
        await async_session.flush()

        row = await resident_admin_row(async_session, user.id)

        assert (row.cycle_cost_eur, row.own_model_cost_eur) == (Decimal("0.07"), Decimal("0.05"))

    async def test_an_account_that_never_spent_reads_zero(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)
        await _resident(async_session, user)

        row = await resident_admin_row(async_session, user.id, now=NOW)

        assert (row.cycle_cost_eur, row.own_model_cost_eur) == (Decimal("0"), Decimal("0"))


class TestTheList:
    async def test_every_declared_account_is_listed_in_the_order_it_was_declared(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        first = await _account(async_session)
        second = await _account(async_session)
        never_declared = await _account(async_session)
        await _resident(async_session, second, enabled=False, created_at=NOW - timedelta(days=1))
        await _resident(async_session, first, created_at=NOW - timedelta(days=2))

        rows = await resident_admin_rows(async_session, now=NOW)

        mine = [row.user_id for row in rows if row.user_id in {first.id, second.id}]
        assert mine == [first.id, second.id]
        assert never_declared.id not in {row.user_id for row in rows}

    async def test_an_account_never_declared_has_no_row(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        user = await _account(async_session)

        with pytest.raises(ResourceNotFoundError):
            await resident_admin_row(async_session, user.id, now=NOW)

    async def test_one_row_is_the_account_asked_for(
        self, async_session: AsyncSession, verdict: AsyncMock
    ) -> None:
        earlier = await _account(async_session)
        asked = await _account(async_session)
        await _resident(async_session, earlier, created_at=NOW - timedelta(days=2))
        await _resident(async_session, asked, created_at=NOW - timedelta(days=1))

        row = await resident_admin_row(async_session, asked.id, now=NOW)

        assert row.user_id == asked.id
