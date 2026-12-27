"""The notebook a resident keeps for itself, on a real server (spec 2026-12-22, « The notebook »).

Private to the account, sealed at rest, bounded in characters by a setting read at every
write, numbered from 1 in the order it is read. A write that would exceed the bound is
refused and says the bound. Whoever writes holds the account's row while it writes, so an
account being deleted keeps no note written behind its removal.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceNotFoundError
from src.core.security.utils import decrypt_data
from src.domains.resident.models import Resident, ResidentNote
from src.domains.resident.notebook import Notebook
from src.domains.resident.notebook_router import read_notebook, read_self
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import NoteCode
from src.domains.users.models import User

pytestmark = pytest.mark.integration


async def _account(session: AsyncSession, *, declared: bool = True) -> uuid.UUID:
    user = User(
        email=f"resident_notebook_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
        full_name="An account",
    )
    session.add(user)
    await session.flush()
    if declared:
        await ResidentRepository(session).ensure(user.id, now=datetime.now(UTC))
    return user.id


async def _stored(session: AsyncSession, user_id: uuid.UUID) -> list[ResidentNote]:
    rows = await session.execute(
        select(ResidentNote).where(ResidentNote.user_id == user_id).order_by(ResidentNote.position)
    )
    return list(rows.scalars().all())


async def _with_a_note(session: AsyncSession, *, enabled: bool = True) -> User:
    """An account whose model kept one note, its switch as asked."""
    user_id = await _account(session)
    await session.execute(
        update(Resident).where(Resident.user_id == user_id).values(enabled=enabled)
    )
    assert (await Notebook(session, user_id).write("À reprendre")).ok is True
    user = await session.get(User, user_id)
    assert user is not None
    return user


class TestWhoReadsIt:
    """The page of the account's own settings: its holder, and nobody through another way."""

    async def test_the_account_a_model_lives_in_reads_its_own(
        self, async_session: AsyncSession
    ) -> None:
        user = await _with_a_note(async_session)
        await _with_a_note(async_session)  # another account's, which is never mixed in

        page = await read_notebook(current_user=user, db=async_session)

        assert [(note.number, note.text) for note in page.notes] == [(1, "À reprendre")]
        assert (page.size, page.limit) == (11, settings.resident_notebook_max_chars)
        assert (await read_self(current_user=user, db=async_session)).lived_in is True

    async def test_a_person_s_account_has_none(self, async_session: AsyncSession) -> None:
        await _with_a_note(async_session)
        person = await async_session.get(User, await _account(async_session, declared=False))
        assert person is not None

        with pytest.raises(ResourceNotFoundError):
            await read_notebook(current_user=person, db=async_session)
        assert (await read_self(current_user=person, db=async_session)).lived_in is False

    async def test_an_account_made_an_administrator_reads_none(
        self, async_session: AsyncSession
    ) -> None:
        user = await _with_a_note(async_session)
        user.is_superuser = True
        await async_session.flush()

        with pytest.raises(ResourceNotFoundError):
            await read_notebook(current_user=user, db=async_session)

    async def test_an_account_switched_off_reads_none_and_keeps_its_notes(
        self, async_session: AsyncSession
    ) -> None:
        user = await _with_a_note(async_session, enabled=False)

        with pytest.raises(ResourceNotFoundError):
            await read_notebook(current_user=user, db=async_session)

        await async_session.execute(
            update(Resident).where(Resident.user_id == user.id).values(enabled=True)
        )
        page = await read_notebook(current_user=user, db=async_session)
        assert [note.text for note in page.notes] == ["À reprendre"]


class TestKeeping:
    async def test_a_note_is_kept_sealed_and_read_back(self, async_session: AsyncSession) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        outcome = await notebook.write("  Suivre le rappel d'arrosage  ")

        assert (outcome.ok, outcome.code) == (True, NoteCode.KEPT)
        assert await notebook.notes() == ["Suivre le rappel d'arrosage"]
        (row,) = await _stored(async_session, user_id)
        assert "arrosage" not in row.text_encrypted
        assert decrypt_data(row.text_encrypted) == "Suivre le rappel d'arrosage"

    async def test_notes_are_read_in_the_order_they_were_written(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        for text in ("a", "b", "c"):
            await notebook.write(text)

        assert await notebook.notes() == ["a", "b", "c"]

    async def test_an_outcome_says_the_notebooks_size_and_its_bound(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        await notebook.write("12345")

        outcome = await notebook.write("123")

        assert (outcome.size, outcome.limit) == (8, settings.resident_notebook_max_chars)

    async def test_every_outcome_says_how_many_notes_the_notebook_then_reads(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The number of the note just kept, and what a refused number is told."""
        monkeypatch.setattr(settings, "resident_notebook_max_chars", 10)
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        counts = [
            (await notebook.write("ab")).count,  # kept: the first
            (await notebook.write("cd")).count,  # kept: the second
            (await notebook.write("   ")).count,  # refused, no words
            (await notebook.write("x" * 20)).count,  # refused, over the bound
            (await notebook.rewrite(2, "ef")).count,  # rewritten in place
            (await notebook.rewrite(9, "gh")).count,  # refused, no such note
            (await notebook.rewrite(1, "x" * 20)).count,  # refused, over the bound
            (await notebook.rewrite(1, " ")).count,  # refused, no words
            (await notebook.drop(9)).count,  # refused, no such note
            (await notebook.drop(1)).count,  # dropped: one is left
        ]

        assert counts == [1, 2, 2, 2, 2, 2, 2, 2, 2, 1]
        assert (await Notebook(async_session, uuid.uuid4()).write("x")).count == 0

    async def test_a_blank_note_is_not_kept(self, async_session: AsyncSession) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        outcome = await notebook.write("   \n ")

        assert (outcome.ok, outcome.code) == (False, NoteCode.EMPTY)
        assert await notebook.notes() == []

    async def test_one_accounts_notebook_is_not_anothers(self, async_session: AsyncSession) -> None:
        mine, theirs = await _account(async_session), await _account(async_session)
        await Notebook(async_session, mine).write("à moi")

        assert await Notebook(async_session, theirs).notes() == []

    async def test_a_note_whose_seal_no_longer_opens_costs_the_notebook_nothing_else(
        self, async_session: AsyncSession
    ) -> None:
        # The instance's key changed since: one note can no longer be read.
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        await notebook.write("avant")
        async_session.add(
            ResidentNote(user_id=user_id, position=1, text_encrypted="not-a-sealed-text")
        )
        await async_session.flush()
        await notebook.write("après")

        # It takes no number and is held to no bound; the others are read and written.
        assert await notebook.notes() == ["avant", "après"]
        assert (await notebook.rewrite(2, "APRÈS")).ok is True
        assert await notebook.notes() == ["avant", "APRÈS"]


class TestTheBound:
    async def test_a_write_over_the_bound_is_refused_and_says_the_bound(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        limit = settings.resident_notebook_max_chars

        outcome = await notebook.write("x" * (limit + 1))

        assert (outcome.ok, outcome.code, outcome.limit) == (False, NoteCode.OVER_LIMIT, limit)
        # What it would have held, so the resident knows by how much to shorten.
        assert outcome.size == limit + 1
        assert await notebook.notes() == []

    async def test_the_bound_is_the_whole_notebooks_and_is_met_exactly(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "resident_notebook_max_chars", 10)
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        assert (await notebook.write("123456")).ok is True
        refused = await notebook.write("12345")
        accepted = await notebook.write("1234")

        assert (refused.ok, refused.code, refused.size) == (False, NoteCode.OVER_LIMIT, 11)
        assert (accepted.ok, accepted.size) == (True, 10)
        assert await notebook.notes() == ["123456", "1234"]

    async def test_the_bound_is_read_at_every_write(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        await notebook.write("123456")

        monkeypatch.setattr(settings, "resident_notebook_max_chars", 8)
        outcome = await notebook.write("123")

        assert (outcome.ok, outcome.limit) == (False, 8)

    async def test_characters_are_counted_not_bytes(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "resident_notebook_max_chars", 4)
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)

        # Three characters that weigh six bytes, then one that weighs three: the note
        # that is kept counts as characters, and so do the notes already held.
        held = await notebook.write("éàü")
        outcome = await notebook.write("日")

        assert (held.ok, held.size) == (True, 3)
        assert (outcome.ok, outcome.size) == (True, 4)


class TestRewritingAndDropping:
    async def test_a_note_is_rewritten_in_its_place(self, async_session: AsyncSession) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        for text in ("a", "b", "c"):
            await notebook.write(text)

        outcome = await notebook.rewrite(2, "B, revue")

        assert (outcome.ok, outcome.code) == (True, NoteCode.REWRITTEN)
        assert await notebook.notes() == ["a", "B, revue", "c"]

    async def test_a_rewrite_is_held_to_the_bound_of_what_the_notebook_would_hold(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "resident_notebook_max_chars", 10)
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        await notebook.write("12345")
        await notebook.write("123")

        refused = await notebook.rewrite(2, "123456")
        accepted = await notebook.rewrite(2, "12345")

        assert (refused.ok, refused.code, refused.size) == (False, NoteCode.OVER_LIMIT, 11)
        assert (accepted.ok, accepted.size) == (True, 10)
        assert await notebook.notes() == ["12345", "12345"]

    async def test_dropping_a_note_closes_the_gap(self, async_session: AsyncSession) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        for text in ("a", "b", "c"):
            await notebook.write(text)

        outcome = await notebook.drop(2)

        assert (outcome.ok, outcome.code, outcome.size) == (True, NoteCode.DROPPED, 2)
        assert await notebook.notes() == ["a", "c"]
        # The numbers follow what is read: the second note is now « c ».
        await notebook.rewrite(2, "C")
        await notebook.write("d")
        assert await notebook.notes() == ["a", "C", "d"]

    @pytest.mark.parametrize("number", [0, -1, 4])
    async def test_a_number_no_note_carries_changes_nothing(
        self, async_session: AsyncSession, number: int
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        for text in ("a", "b", "c"):
            await notebook.write(text)

        rewritten = await notebook.rewrite(number, "autre")
        dropped = await notebook.drop(number)

        assert (rewritten.ok, rewritten.code) == (False, NoteCode.NO_SUCH_NOTE)
        assert (dropped.ok, dropped.code) == (False, NoteCode.NO_SUCH_NOTE)
        assert await notebook.notes() == ["a", "b", "c"]

    async def test_a_blank_rewrite_is_refused_and_the_note_kept(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session)
        notebook = Notebook(async_session, user_id)
        await notebook.write("a")

        outcome = await notebook.rewrite(1, "  ")

        assert (outcome.ok, outcome.code) == (False, NoteCode.EMPTY)
        assert await notebook.notes() == ["a"]


class TestTheAccountsRowIsHeld:
    async def test_an_account_never_declared_keeps_no_note(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session, declared=False)
        notebook = Notebook(async_session, user_id)

        outcome = await notebook.write("orpheline")

        assert (outcome.ok, outcome.code) == (False, NoteCode.UNAVAILABLE)
        assert await _stored(async_session, user_id) == []

    async def test_an_account_never_declared_has_no_note_to_change_nor_to_drop(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _account(async_session, declared=False)
        notebook = Notebook(async_session, user_id)

        for outcome in (await notebook.rewrite(1, "orpheline"), await notebook.drop(1)):
            assert (outcome.ok, outcome.code) == (False, NoteCode.UNAVAILABLE)

    async def test_a_removal_waits_for_a_write_in_flight_and_nothing_is_written_after_it(
        self, async_engine: AsyncEngine, committed_user_ids: list[uuid.UUID]
    ) -> None:
        async with AsyncSession(async_engine, expire_on_commit=False) as setup:
            user_id = await _account(setup)
            committed_user_ids.append(user_id)
            await setup.commit()

        async with (
            AsyncSession(async_engine, expire_on_commit=False) as writer,
            AsyncSession(async_engine, expire_on_commit=False) as purger,
        ):
            # The writer holds the account's row with its note not yet committed.
            assert (await Notebook(writer, user_id).write("en cours")).ok is True

            removal = asyncio.create_task(
                purger.execute(delete(Resident).where(Resident.user_id == user_id))
            )
            await asyncio.sleep(0.3)
            assert not removal.done(), "the removal did not wait for the write in flight"

            await writer.commit()
            await asyncio.wait_for(removal, timeout=10)
            await purger.commit()

        async with AsyncSession(async_engine, expire_on_commit=False) as after:
            # The row is gone: a write that comes now is refused, and keeps nothing.
            late = await Notebook(after, user_id).write("trop tard")
            await after.commit()
            assert (late.ok, late.code) == (False, NoteCode.UNAVAILABLE)
            assert [decrypt_data(row.text_encrypted) for row in await _stored(after, user_id)] == [
                "en cours"
            ]

    async def test_two_writers_at_once_keep_both_notes(
        self, async_engine: AsyncEngine, committed_user_ids: list[uuid.UUID]
    ) -> None:
        async with AsyncSession(async_engine, expire_on_commit=False) as setup:
            user_id = await _account(setup)
            committed_user_ids.append(user_id)
            await setup.commit()

        async def keep(text: str) -> None:
            async with AsyncSession(async_engine, expire_on_commit=False) as session:
                assert (await Notebook(session, user_id).write(text)).ok is True
                await session.commit()

        await asyncio.gather(keep("un"), keep("deux"))

        async with AsyncSession(async_engine, expire_on_commit=False) as after:
            assert sorted(await Notebook(after, user_id).notes()) == ["deux", "un"]
