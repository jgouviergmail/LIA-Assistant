"""Where a routine's tick runs, made when it must be — on a real PostgreSQL.

ADR-378 amendment 2026-12-18. A tick asked in no discussion runs in its
routine's: the live one at its current generation; one named and never made,
created now; one deleted, recreated under its last name. A creation binds EVERY
routine of the account waiting for that same discussion, under the account's
lock, so two ticks due the same minute never make two of them.
"""

from __future__ import annotations

import asyncio
from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_target import ConversationKind
from src.core.recurrence import DailyTimes, RecurrenceSpec, TimeOfDay
from src.domains.conversations.models import Conversation, ConversationAuditLog
from src.domains.conversations.return_target import ReturnTarget
from src.domains.scheduled_actions.models import ScheduledAction
from src.infrastructure.scheduler.routine_discussion import routine_discussion, went_stale
from tests.helpers.committed_users import commit_owner

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

EVERY_DAY_AT_EIGHT = RecurrenceSpec(
    freq="daily",
    times=DailyTimes(mode="at", at=(TimeOfDay(hour=8, minute=0),)),
    anchor_date=date(2026, 12, 1),
).model_dump(mode="json")


@pytest.fixture(autouse=True)
def _creation_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "secondary_conversations_enabled", True)


async def _annex(db: AsyncSession, owner: UUID, title: str, *, revision: int = 0) -> UUID:
    identity = uuid4()
    db.add(
        Conversation(
            id=identity,
            runtime_id=uuid4(),
            user_id=owner,
            kind=ConversationKind.SECONDARY,
            revision=revision,
            title=title,
            message_count=0,
            total_tokens=0,
        )
    )
    await db.flush()
    return identity


def _routine(owner: UUID, **target: object) -> ScheduledAction:
    return ScheduledAction(
        user_id=owner,
        title="Veille",
        action_prompt="Résume",
        recurrence=EVERY_DAY_AT_EIGHT,
        trigger_kind="time",
        **target,
    )


async def _targets(db: AsyncSession, *routines: ScheduledAction) -> list[tuple[UUID | None, str]]:
    rows = await db.execute(
        text(
            "SELECT id, target_conversation_id, target_conversation_title "
            "FROM scheduled_actions WHERE id = ANY(:ids)"
        ),
        {"ids": [routine.id for routine in routines]},
    )
    by_id = {row[0]: (row[1], row[2]) for row in rows}
    return [by_id[routine.id] for routine in routines]


async def _annexes(db: AsyncSession, owner: UUID) -> list[Conversation]:
    return list(
        (
            await db.scalars(
                select(Conversation).where(
                    Conversation.user_id == owner,
                    Conversation.kind == ConversationKind.SECONDARY,
                    Conversation.deleted_at.is_(None),
                )
            )
        ).all()
    )


async def test_a_live_discussion_is_run_in_at_its_current_generation(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # Reset twice since the routine named it: the identity stands, the generation is today's.
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        annex = await _annex(db, owner, "Veille", revision=2)
        routine = _routine(owner, target_conversation_id=annex, target_conversation_title="Veille")
        db.add(routine)
        await db.commit()

        assert await routine_discussion(db, routine, "fr") == ReturnTarget(annex, 2)
        assert len(await _annexes(db, owner)) == 1


async def test_a_discussion_read_before_the_admission_is_stale_once_reset_or_deleted(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # What decides the one rerun of a tick whose own discussion went before its admission.
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        annex = await _annex(db, owner, "Veille")
        await db.commit()
        read = ReturnTarget(annex, 0)

        assert await went_stale(db, owner, read) is False
        assert await went_stale(db, owner, None) is False

        await db.execute(
            text("UPDATE conversations SET revision = 1 WHERE id = :id"), {"id": annex}
        )
        await db.commit()
        assert await went_stale(db, owner, read) is True
        assert await went_stale(db, owner, ReturnTarget(annex, 1)) is False

        await db.execute(
            text("UPDATE conversations SET deleted_at = now() WHERE id = :id"), {"id": annex}
        )
        await db.commit()
        assert await went_stale(db, owner, ReturnTarget(annex, 1)) is True


async def test_a_routine_naming_none_runs_in_main(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        routine = _routine(owner)
        db.add(routine)
        await db.commit()

        assert await routine_discussion(db, routine, "fr") is None
        assert await _annexes(db, owner) == []


async def test_the_first_run_makes_the_discussion_once_for_every_routine_naming_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        first = _routine(owner, target_conversation_title="Veille")
        second = _routine(owner, target_conversation_title="Veille")
        other = _routine(owner, target_conversation_title="Lectures")
        db.add_all([first, second, other])
        await db.commit()

        target = await routine_discussion(db, first, "fr")

        (made,) = await _annexes(db, owner)
        assert target == ReturnTarget(made.id, 0)
        # Titled by the person's words, never renamed by a first message.
        assert (made.title, made.title_auto) == ("Veille", False)
        assert await _targets(db, first, second, other) == [
            (made.id, "Veille"),
            (made.id, "Veille"),
            (None, "Lectures"),
        ]
        audit = await db.scalar(
            select(ConversationAuditLog.audit_metadata).where(
                ConversationAuditLog.conversation_id == made.id
            )
        )
        assert audit == {"source": "routine", "routine_id": str(first.id)}


async def test_a_deleted_discussion_is_remade_under_its_last_name_for_its_routines(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        gone = await _annex(db, owner, "Veille IA")
        first = _routine(owner, target_conversation_id=gone, target_conversation_title="Veille IA")
        second = _routine(owner, target_conversation_id=gone, target_conversation_title="Veille IA")
        db.add_all([first, second])
        await db.commit()
        # What a deletion leaves: the row retired, its title erased.
        await db.execute(
            text("UPDATE conversations SET deleted_at = now(), title = 'retired' WHERE id = :id"),
            {"id": gone},
        )
        await db.commit()

        target = await routine_discussion(db, second, "fr")

        (remade,) = await _annexes(db, owner)
        assert remade.id != gone and remade.title == "Veille IA"
        assert target == ReturnTarget(remade.id, 0)
        assert await _targets(db, first, second) == [
            (remade.id, "Veille IA"),
            (remade.id, "Veille IA"),
        ]


async def test_a_withdrawn_creation_runs_in_main_and_keeps_the_name(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # A switch removes the capability, never the record: the name waits for it.
    monkeypatch.setattr(settings, "secondary_conversations_enabled", False)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        routine = _routine(owner, target_conversation_title="Veille")
        db.add(routine)
        await db.commit()

        assert await routine_discussion(db, routine, "fr") is None
        assert await _annexes(db, owner) == []
        assert await _targets(db, routine) == [(None, "Veille")]


async def test_two_ticks_due_together_make_one_discussion(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # The scheduler runs the batch's routines concurrently, each on its own session.
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        routines = [_routine(owner, target_conversation_title="Veille") for _ in range(2)]
        db.add_all(routines)
        await db.commit()

    async def tick(routine: ScheduledAction) -> ReturnTarget | None:
        async with AsyncSession(async_engine, expire_on_commit=False) as session:
            return await routine_discussion(session, routine, "fr")

    first, second = await asyncio.gather(*(tick(routine) for routine in routines))

    async with AsyncSession(async_engine) as db:
        count = await db.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.user_id == owner, Conversation.kind == ConversationKind.SECONDARY)
        )
    assert count == 1
    assert first == second and first is not None
