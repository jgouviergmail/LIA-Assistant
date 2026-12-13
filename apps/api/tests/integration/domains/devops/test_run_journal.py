"""The runs' journal as an administrator reads it, against REAL PostgreSQL (ADR-408).

A page is facts only — no word of a task or of a report — with its exact total
from the same statement, newest first on an order that ends on the row's
identity. One run opened shows its words, decrypted. And what waits — the open
runs, the outcomes nobody was told — is counted from the rows.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.devops.journal import RunLine, count_waiting, read_run, read_runs_page
from src.domains.devops.models import DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, RunSettlement
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_DAY = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
_CONTENT = {
    "report": "Everything is healthy.",
    "commands": [{"command": "docker ps", "description": "List", "outcome": "ran"}],
    "denied": [],
    "refused_tools": [],
    "stderr_tail": "",
    "selftest": None,
}


async def _run(
    db: AsyncSession,
    *,
    at: datetime,
    closed: DevOpsRunStatus | None = DevOpsRunStatus.SUCCEEDED,
    kind: DevOpsRunKind = DevOpsRunKind.INSPECT,
    told: bool = True,
    run_id: UUID | None = None,
) -> UUID:
    """A run asked at ``at``: open, or closed in the given state."""
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    identity = run_id or uuid4()
    repository = DevOpsRunRepository(db)
    token = await repository.record(
        run_id=identity,
        user_id=user.id,
        origin=None,
        server="prod",
        kind=kind,
        task="Are all containers healthy?",
        session_id=None,
    )
    if closed is not None:
        failed = closed is not DevOpsRunStatus.SUCCEEDED
        await repository.settle(
            identity,
            token,
            RunSettlement(
                status=closed,
                error_code="timeout" if failed else None,
                result=_CONTENT,
                commands_count=1,
                duration_ms=9000,
                cli_version="2.1.287",
                model="m",
            ),
        )
        if told:
            await repository.mark_delivered(identity)
    await db.execute(
        text("UPDATE devops_runs SET created_at = :at WHERE id = :id"), {"at": at, "id": identity}
    )
    return identity


class TestAPageOfTheJournal:
    async def test_it_is_the_newest_runs_first_with_the_exact_total(
        self, async_session: AsyncSession
    ) -> None:
        oldest = await _run(async_session, at=_DAY)
        middle = await _run(async_session, at=_DAY + timedelta(hours=1))
        newest = await _run(async_session, at=_DAY + timedelta(hours=2))

        first, total = await read_runs_page(async_session, limit=2, offset=0)
        second, again = await read_runs_page(async_session, limit=2, offset=2)

        assert [line.id for line in first] == [newest, middle]
        assert [line.id for line in second] == [oldest]
        assert total == again == 3

    async def test_two_runs_of_one_instant_keep_one_order_across_pages(
        self, async_session: AsyncSession
    ) -> None:
        """The order ends on the row's identity: a page never repeats nor skips a run."""
        low, high = sorted((uuid4(), uuid4()), key=str)
        await _run(async_session, at=_DAY, run_id=low)
        await _run(async_session, at=_DAY, run_id=high)

        first, _ = await read_runs_page(async_session, limit=1, offset=0)
        second, _ = await read_runs_page(async_session, limit=1, offset=1)

        assert [first[0].id, second[0].id] == [high, low]

    async def test_a_page_past_the_end_is_empty_and_still_states_the_total(
        self, async_session: AsyncSession
    ) -> None:
        await _run(async_session, at=_DAY)

        lines, total = await read_runs_page(async_session, limit=10, offset=50)

        assert lines == [] and total == 1

    async def test_the_open_runs_alone_are_a_page_and_a_total_of_their_own(
        self, async_session: AsyncSession
    ) -> None:
        await _run(async_session, at=_DAY)
        waiting = await _run(async_session, at=_DAY + timedelta(hours=1), closed=None)

        lines, total = await read_runs_page(async_session, limit=10, offset=0, open_only=True)

        assert [line.id for line in lines] == [waiting] and total == 1

    async def test_a_line_is_facts_and_never_a_word_of_the_task_or_the_report(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _run(async_session, at=_DAY, closed=DevOpsRunStatus.FAILED, told=False)

        (line,), _ = await read_runs_page(async_session, limit=10, offset=0)

        assert line == RunLine(
            id=run_id,
            server="prod",
            kind="inspect",
            status="failed",
            error_code="timeout",
            commands_count=1,
            denied_count=0,
            duration_ms=9000,
            created_at=_DAY,
            ended_at=line.ended_at,
            followed=False,
            told=False,
        )
        assert line.ended_at is not None
        assert {"task", "report", "content"}.isdisjoint(RunLine.__slots__)

    async def test_an_open_run_says_whether_a_worker_follows_it(
        self, async_session: AsyncSession
    ) -> None:
        followed = await _run(async_session, at=_DAY, closed=None)
        released = await _run(async_session, at=_DAY + timedelta(hours=1), closed=None)
        await async_session.execute(
            text(
                "UPDATE devops_runs SET follower_boot_id = NULL, claim_token = NULL WHERE id = :id"
            ),
            {"id": released},
        )

        lines, _ = await read_runs_page(async_session, limit=10, offset=0)

        assert {line.id: line.followed for line in lines} == {followed: True, released: False}


class TestOneRunOpened:
    async def test_its_words_are_shown_decrypted(self, async_session: AsyncSession) -> None:
        run_id = await _run(async_session, at=_DAY)

        detail = await read_run(async_session, run_id)

        assert detail is not None and detail.line.id == run_id
        assert detail.task == "Are all containers healthy?"
        assert detail.content == _CONTENT
        assert (detail.cli_version, detail.model) == ("2.1.287", "m")

    async def test_a_run_with_no_verdict_yet_has_its_task_and_nothing_else(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _run(async_session, at=_DAY, closed=None)

        detail = await read_run(async_session, run_id)

        assert detail is not None and detail.content == {}
        assert detail.task == "Are all containers healthy?"

    async def test_a_run_nobody_recorded_is_none(self, async_session: AsyncSession) -> None:
        assert await read_run(async_session, uuid4()) is None


class TestWhatWaits:
    async def test_nothing_waits_on_an_empty_journal(self, async_session: AsyncSession) -> None:
        waiting = await count_waiting(async_session)

        assert (waiting.open, waiting.untold, waiting.oldest_open_seconds) == (0, 0, 0.0)

    async def test_the_open_runs_and_the_untold_outcomes_are_counted_from_the_rows(
        self, async_session: AsyncSession
    ) -> None:
        await _run(async_session, at=_DAY)
        await _run(async_session, at=_DAY, told=False)
        await _run(async_session, at=_DAY, closed=None)
        await _run(async_session, at=_DAY + timedelta(hours=1), closed=None)

        waiting = await count_waiting(async_session)

        assert (waiting.open, waiting.untold) == (2, 1)

    async def test_the_oldest_open_run_is_aged_from_the_databases_own_clock(
        self, async_session: AsyncSession
    ) -> None:
        now = (await async_session.execute(text("SELECT now()"))).scalar_one()
        await _run(async_session, at=now - timedelta(minutes=30), closed=None)
        await _run(async_session, at=now - timedelta(minutes=5), closed=None)
        await _run(async_session, at=now - timedelta(hours=9))

        waiting = await count_waiting(async_session)

        assert 1800.0 <= waiting.oldest_open_seconds < 1860.0
