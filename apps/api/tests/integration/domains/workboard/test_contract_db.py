"""The contract « Terminé quand… » of a ticket, against a real server (lot 29b).

What only PostgreSQL can answer about a checked run:

- **the verdict lands in the fenced settle, or not at all.** A settle that lost
  its ticket — a person moved it mid-run — writes no verdict either.
- **« no verdict » is SQL NULL.** A person putting the ticket back to work clears
  it, and the column's NULL is the one an ``IS NULL`` finds.
- **an automatic pass is a ticket the sweep takes again**, and a contract met is
  one it never does: what the check decided is what the scan obeys.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings
from src.domains.users.models import User
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    RunOutcome,
    TicketEventKind,
    TicketPriority,
    TicketStatus,
)
from src.domains.workboard.contract import (
    ContractOutcome,
    ContractVerdict,
    CriterionStatus,
    CriterionVerdict,
)
from src.domains.workboard.models import (
    WorkboardComment,
    WorkboardTicket,
    WorkboardTicketEvent,
)
from src.domains.workboard.record_queries import TicketRecord, read_ticket_record
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.schemas import TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
CRITERIA = ("The venue is booked", "Paul has the guest list")


def _verdict(outcome: ContractOutcome, statuses: tuple[str, ...], **extra: Any) -> ContractVerdict:
    return ContractVerdict(
        outcome=outcome,
        criteria=tuple(
            CriterionVerdict(text, CriterionStatus(status), "")
            for text, status in zip(CRITERIA, statuses, strict=True)
        ),
        run_id="run-1",
        **extra,
    )


@pytest_asyncio.fixture
async def owner(async_session: AsyncSession) -> User:
    user = User(
        email="wb_contract_owner@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="owner",
    )
    async_session.add(user)
    await async_session.commit()
    return user


async def _claimed(session: AsyncSession, owner_id: UUID, **overrides: Any) -> WorkboardTicket:
    """A ticket of the owner's, in flight under ``run-1``."""
    values: dict[str, Any] = {
        "owner_user_id": owner_id,
        "title": "Prepare the dinner",
        "done_when": "\n".join(f"- {text}" for text in CRITERIA),
        "status": TicketStatus.IN_PROGRESS.value,
        "priority": TicketPriority.MEDIUM.value,
        "assignee_kind": AssigneeKind.LIA.value,
        "assignee_user_id": None,
        "position": 0,
        "created_by": "user",
        "status_changed_at": NOW,
        "run_attempts": 1,
        "run_count": 1,
        "run_claimed_at": NOW,
        "last_run_id": "run-1",
        "nudge_count": 0,
        "execution_mode": "react",
    }
    values.update(overrides)
    ticket = WorkboardTicket(**values)
    session.add(ticket)
    await session.commit()
    return ticket


async def _settle(
    session: AsyncSession, ticket: WorkboardTicket, verdict: ContractVerdict, *, status: str
) -> bool:
    return await WorkboardRepository(session).settle_run(
        ticket_id=ticket.id,
        run_id="run-1",
        status=status,
        outcome=RunOutcome.SUCCESS.value,
        now=NOW + timedelta(minutes=1),
        contract_verdict=verdict.to_payload(),
    )


async def _stored(session: AsyncSession, ticket_id: UUID) -> WorkboardTicket:
    ticket = await session.scalar(
        select(WorkboardTicket)
        .where(WorkboardTicket.id == ticket_id)
        .execution_options(populate_existing=True)
    )
    assert ticket is not None
    return ticket


class TestTheVerdictLandsInTheFencedSettle:
    async def test_it_is_written_with_the_settle(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        verdict = _verdict(ContractOutcome.UNMET, ("met", "missing"))

        assert await _settle(async_session, ticket, verdict, status=TicketStatus.VALIDATING.value)
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert ContractVerdict.from_payload(stored.contract_verdict) == verdict

    async def test_a_settle_that_lost_the_ticket_writes_no_verdict(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id, last_run_id="another-run")
        verdict = _verdict(ContractOutcome.RETRY, ("met", "missing"), passes=1)

        assert not await _settle(async_session, ticket, verdict, status=TicketStatus.TODO.value)
        await async_session.commit()

        stored = await _stored(async_session, ticket.id)
        assert stored.contract_verdict is None
        assert stored.status == TicketStatus.IN_PROGRESS.value


class TestNoVerdictIsSqlNull:
    async def test_putting_it_back_to_work_clears_it(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        verdict = _verdict(ContractOutcome.UNMET, ("missing", "missing"))
        ticket = await _claimed(
            async_session,
            owner.id,
            status=TicketStatus.VALIDATING.value,
            run_claimed_at=None,
            contract_verdict=verdict.to_payload(),
        )

        await WorkboardService(async_session).update(
            owner, ticket.id, TicketUpdate(status=TicketStatus.TODO.value)
        )
        await async_session.commit()

        found = await async_session.scalar(
            select(func.count())
            .select_from(WorkboardTicket)
            .where(WorkboardTicket.id == ticket.id, WorkboardTicket.contract_verdict.is_(None))
        )
        assert found == 1


@pytest_asyncio.fixture
async def real_sessions(async_engine: Any, test_database_url: str) -> Any:
    """A sessionmaker whose writes really commit (two connections), and its account."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"wb_contract_lock_{uuid4().hex}@test.local"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email == marker))
        await session.commit()
    await engine.dispose()


class TestTheTermsAreReadUnderALock:
    async def test_an_edit_waits_for_the_settle_and_the_settle_reads_the_words_in_force(
        self, real_sessions: Any
    ) -> None:
        maker, marker = real_sessions
        async with maker() as session, session.begin():
            user = User(
                email=marker,
                hashed_password="x",
                is_active=True,
                is_verified=True,
                is_superuser=False,
                full_name="owner",
            )
            session.add(user)
            await session.flush()
            ticket = WorkboardTicket(
                owner_user_id=user.id,
                title="Prepare the dinner",
                done_when="- The venue is booked",
                close_when_met=True,
                status=TicketStatus.IN_PROGRESS.value,
                priority=TicketPriority.MEDIUM.value,
                assignee_kind=AssigneeKind.LIA.value,
                position=0,
                created_by="user",
                status_changed_at=NOW,
                run_claimed_at=NOW,
                last_run_id="run-1",
                execution_mode="react",
            )
            session.add(ticket)
            await session.flush()
            ticket_id = ticket.id

        async with maker() as settling, maker() as editing:
            await settling.begin()
            terms = await WorkboardRepository(settling).lock_contract_terms(ticket_id)
            assert terms == ("- The venue is booked", True)

            await editing.begin()
            with pytest.raises(DBAPIError):
                await editing.execute(
                    select(WorkboardTicket.id)
                    .where(WorkboardTicket.id == ticket_id)
                    .with_for_update(nowait=True)
                )
            await editing.rollback()
            await settling.rollback()

            await editing.begin()
            assert (
                await editing.scalar(
                    select(WorkboardTicket.id)
                    .where(WorkboardTicket.id == ticket_id)
                    .with_for_update(nowait=True)
                )
                == ticket_id
            )
            await editing.rollback()

    async def test_a_ticket_deleted_meanwhile_has_no_terms(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        assert await WorkboardRepository(async_session).lock_contract_terms(uuid4()) is None


class TestTheTicketsRecord:
    """What the check reads is what the ticket HOLDS — every run that ran it and
    what LIA filed on it — never the latest run alone: a point an earlier pass
    kept would otherwise read as missing, and send LIA back to do it twice."""

    @staticmethod
    def _started(ticket: WorkboardTicket, run_id: str, minute: int) -> WorkboardTicketEvent:
        return WorkboardTicketEvent(
            ticket_id=ticket.id,
            actor_kind=ActorKind.LIA.value,
            actor_user_id=None,
            kind=TicketEventKind.RUN_STARTED.value,
            payload={"run_id": run_id},
            created_at=NOW + timedelta(minutes=minute),
        )

    @staticmethod
    def _said(
        ticket: WorkboardTicket, body: str, minute: int, *, author: str = ActorKind.LIA.value
    ) -> WorkboardComment:
        return WorkboardComment(
            ticket_id=ticket.id,
            author_kind=author,
            author_user_id=None if author == ActorKind.LIA.value else ticket.owner_user_id,
            body=body,
            created_at=NOW + timedelta(minutes=minute),
        )

    async def test_the_runs_that_started_come_oldest_first(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        other = await _claimed(async_session, owner.id, title="Another ticket")
        async_session.add_all(
            [
                self._started(ticket, "run-b", 2),
                self._started(ticket, "run-a", 1),
                self._started(other, "run-elsewhere", 1),
                WorkboardTicketEvent(
                    ticket_id=ticket.id,
                    actor_kind=ActorKind.LIA.value,
                    actor_user_id=None,
                    kind=TicketEventKind.RUN_FINISHED.value,
                    payload={"run_id": "run-a", "outcome": "success"},
                    created_at=NOW + timedelta(minutes=1, seconds=30),
                ),
            ]
        )
        await async_session.commit()

        record = await read_ticket_record(async_session, ticket.id, max_runs=10, max_answers=4)

        assert record.run_ids == ["run-a", "run-b"]

    async def test_the_latest_runs_are_the_ones_kept(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        async_session.add_all(self._started(ticket, f"run-{n}", n) for n in range(5))
        await async_session.commit()

        record = await read_ticket_record(async_session, ticket.id, max_runs=2, max_answers=4)

        assert record.run_ids == ["run-3", "run-4"]

    async def test_only_what_lia_filed_is_an_answer(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        async_session.add_all(
            [
                self._said(ticket, "Second answer", 3),
                self._said(ticket, "First answer", 1),
                self._said(ticket, "The owner's note", 2, author=ActorKind.USER.value),
            ]
        )
        await async_session.commit()

        record = await read_ticket_record(async_session, ticket.id, max_runs=10, max_answers=4)

        assert record.answers == ["First answer", "Second answer"]
        assert record.answers_left_out == 0

    async def test_older_answers_left_out_are_counted_exactly(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        async_session.add_all(self._said(ticket, f"Answer {n}", n) for n in range(1, 6))
        await async_session.commit()

        record = await read_ticket_record(async_session, ticket.id, max_runs=10, max_answers=2)

        assert record.answers == ["Answer 4", "Answer 5"]
        assert record.answers_left_out == 3

    async def test_a_ticket_nobody_ran_holds_nothing(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)

        record = await read_ticket_record(async_session, ticket.id, max_runs=10, max_answers=4)

        assert record == TicketRecord(run_ids=[], answers=[], answers_left_out=0)


class TestTheScanObeysTheVerdict:
    async def _offered(self, session: AsyncSession) -> set[UUID]:
        stmt = WorkboardRepository(session).claimable_stmt(
            NOW + timedelta(minutes=2),
            max_runs=settings.workboard_max_runs_per_ticket,
            max_attempts=settings.workboard_run_max_attempts,
        )
        return {row.id for row in (await session.execute(stmt.limit(None))).scalars().all()}

    async def test_an_automatic_pass_is_taken_again(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        retry = _verdict(ContractOutcome.RETRY, ("met", "missing"), passes=1)
        await _settle(async_session, ticket, retry, status=TicketStatus.TODO.value)
        await async_session.commit()

        assert ticket.id in await self._offered(async_session)

    async def test_a_kept_contract_is_never_taken_again(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        ticket = await _claimed(async_session, owner.id)
        met = _verdict(ContractOutcome.MET, ("met", "met"))
        await _settle(async_session, ticket, met, status=TicketStatus.VALIDATING.value)
        await async_session.commit()

        assert ticket.id not in await self._offered(async_session)
