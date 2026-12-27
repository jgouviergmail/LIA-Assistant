"""The resident's three tables on a real server (spec 2026-12-22).

What only PostgreSQL can prove:

- the rows leave with the account on BOTH roads: a ``users`` row really deleted (the
  foreign key's cascade) and an account scrubbed in place (the purge's own statements,
  since no cascade fires there), and nobody else's rows go with them;
- one account is lived in once, and two notes never share a position;
- a claim is whole or absent, and nothing is attested without one;
- a session ends with its instant and its word together;
- a word off a vocabulary is refused by the server itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import encrypt_data
from src.domains.resident.models import Resident, ResidentNote, ResidentSession
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_TABLES = (Resident, ResidentSession, ResidentNote)


def _user() -> User:
    return User(
        email=f"resident_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="A lived-in account",
    )


async def _account_with_every_row(session: AsyncSession) -> User:
    """An account holding one row of each of the three tables."""
    user = _user()
    session.add(user)
    await session.flush()
    now = datetime.now(UTC)
    session.add_all(
        [
            Resident(user_id=user.id, enabled=True, last_read_at=now),
            ResidentSession(
                user_id=user.id, trigger=WakeTrigger.BIRTH, started_at=now, run_id="run-1"
            ),
            ResidentNote(user_id=user.id, position=0, text_encrypted=encrypt_data("x")),
        ]
    )
    await session.flush()
    return user


async def _rows_of(session: AsyncSession, user: User) -> list[int]:
    return [
        await session.scalar(
            select(func.count()).select_from(model).where(model.user_id == user.id)
        )
        or 0
        for model in _TABLES
    ]


async def _refused(session: AsyncSession, *rows: object) -> bool:
    """Whether the server refuses these rows; the test's transaction stays usable."""
    try:
        async with session.begin_nested():
            session.add_all(rows)
            await session.flush()
    except IntegrityError:
        return True
    return False


class TestTheRowsLeaveWithTheAccount:
    async def test_a_deleted_users_row_takes_them_by_cascade(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account_with_every_row(async_session)
        other = await _account_with_every_row(async_session)

        await async_session.execute(delete(User).where(User.id == user.id))

        assert await _rows_of(async_session, user) == [0, 0, 0]
        assert await _rows_of(async_session, other) == [1, 1, 1]

    async def test_the_purge_of_a_scrubbed_account_removes_them_explicitly(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account_with_every_row(async_session)
        other = await _account_with_every_row(async_session)
        mine = {model.__tablename__ for model in _TABLES}

        statements = [
            statement for name, statement in build_purge_statements(user.id) if name in mine
        ]
        assert len(statements) == len(_TABLES)
        for statement in statements:
            await async_session.execute(statement)

        assert await _rows_of(async_session, user) == [0, 0, 0]
        assert await _rows_of(async_session, other) == [1, 1, 1]


class TestWhatTheServerRefuses:
    async def test_one_account_is_lived_in_once(self, async_session: AsyncSession) -> None:
        user = await _account_with_every_row(async_session)
        again = Resident(user_id=user.id, enabled=False, last_read_at=datetime.now(UTC))
        assert await _refused(async_session, again)

    async def test_two_notes_never_share_a_position(self, async_session: AsyncSession) -> None:
        user = await _account_with_every_row(async_session)
        twin = ResidentNote(user_id=user.id, position=0, text_encrypted=encrypt_data("y"))
        assert await _refused(async_session, twin)

    async def test_one_account_never_has_two_open_sessions(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account_with_every_row(async_session)  # holds one open session
        second = ResidentSession(
            user_id=user.id, trigger=WakeTrigger.CLOCK, started_at=datetime.now(UTC), run_id="run-b"
        )
        assert await _refused(async_session, second)

    async def test_a_session_opens_once_the_previous_one_is_closed(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account_with_every_row(async_session)
        await async_session.execute(
            text(
                "UPDATE resident_sessions SET ended_at = now(), ending = 'rested' "
                "WHERE user_id = :user"
            ),
            {"user": user.id},
        )
        second = ResidentSession(
            user_id=user.id, trigger=WakeTrigger.CLOCK, started_at=datetime.now(UTC), run_id="run-b"
        )
        assert not await _refused(async_session, second)

    @pytest.mark.parametrize(
        "claim",
        [
            {"claim_token": uuid.uuid4()},
            {"claim_token": uuid.uuid4(), "claimed_at": datetime.now(UTC)},
            {"worker_boot_id": uuid.uuid4()},
            {"liveness_attested": True},
        ],
        ids=["token alone", "no boot", "boot alone", "attested with no claim"],
    )
    async def test_a_claim_is_whole_or_absent(
        self, async_session: AsyncSession, claim: dict[str, object]
    ) -> None:
        user = _user()
        async_session.add(user)
        await async_session.flush()
        row = Resident(user_id=user.id, enabled=True, last_read_at=datetime.now(UTC), **claim)
        assert await _refused(async_session, row)

    async def test_a_whole_claim_is_accepted(self, async_session: AsyncSession) -> None:
        user = _user()
        async_session.add(user)
        await async_session.flush()
        row = Resident(
            user_id=user.id,
            enabled=True,
            last_read_at=datetime.now(UTC),
            claim_token=uuid.uuid4(),
            claimed_at=datetime.now(UTC),
            worker_boot_id=uuid.uuid4(),
            liveness_attested=True,
        )
        assert not await _refused(async_session, row)

    @pytest.mark.parametrize(
        "ended",
        [{"ending": SessionEnd.RESTED}, {"ended_at": datetime.now(UTC)}],
        ids=["a word with no instant", "an instant with no word"],
    )
    async def test_a_session_ends_with_its_instant_and_its_word_together(
        self, async_session: AsyncSession, ended: dict[str, object]
    ) -> None:
        user = _user()
        async_session.add(user)
        await async_session.flush()
        row = ResidentSession(
            user_id=user.id,
            trigger=WakeTrigger.CLOCK,
            started_at=datetime.now(UTC),
            run_id="run-2",
            **ended,
        )
        assert await _refused(async_session, row)

    async def test_a_word_off_the_vocabulary_is_refused_by_the_server(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account_with_every_row(async_session)
        with pytest.raises(IntegrityError):
            async with async_session.begin_nested():
                # Raw SQL on purpose: the ORM would refuse the word before the server sees it.
                await async_session.execute(
                    text("UPDATE resident_sessions SET trigger = 'bogus' WHERE user_id = :user"),
                    {"user": user.id},
                )
