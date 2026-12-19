"""A routine names the discussion it runs in — proved on a real PostgreSQL.

ADR-378 amendment 2026-12-18: a routine holds its discussion by IDENTITY (a
rename or a reset keeps it) and keeps the NAME it is created, or recreated,
under. The table holds the pairing: an identity never stands without a name,
and a purged discussion leaves its name behind (``ON DELETE SET NULL`` nulls
the identity alone, which the ``CHECK`` accepts — ADR-276).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import CONVERSATION_RETIRED_TITLE
from src.core.conversation_target import ConversationKind
from src.core.exceptions import BaseAPIException
from src.core.recurrence import DailyTimes, RecurrenceSpec, TimeOfDay
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation
from src.domains.scheduled_actions.discussion_target import RoutineDiscussion
from src.domains.scheduled_actions.errors import DISCUSSION_AMBIGUOUS, DISCUSSION_UNAVAILABLE
from src.domains.scheduled_actions.models import ScheduledAction
from src.domains.scheduled_actions.schemas import ScheduledActionCreate, ScheduledActionUpdate
from src.domains.scheduled_actions.service import ScheduledActionService
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

EVERY_DAY_AT_EIGHT = RecurrenceSpec(
    freq="daily",
    times=DailyTimes(mode="at", at=(TimeOfDay(hour=8, minute=0),)),
    anchor_date=date(2026, 12, 1),
)


async def _user(session: AsyncSession) -> UUID:
    user = User(
        email=f"routine_discussion_{uuid4().hex}@example.com", hashed_password="x", is_active=True
    )
    session.add(user)
    await session.flush()
    return UUID(str(user.id))


async def _annex(session: AsyncSession, owner: UUID, title: str) -> UUID:
    identity = uuid4()
    session.add(
        Conversation(
            id=identity,
            runtime_id=identity,
            user_id=owner,
            kind=ConversationKind.SECONDARY,
            revision=0,
            title=title,
            message_count=0,
            total_tokens=0,
        )
    )
    await session.flush()
    return identity


def _routine(owner: UUID, **target: object) -> ScheduledAction:
    return ScheduledAction(
        user_id=owner,
        title="Veille du matin",
        action_prompt="Résume l'actualité",
        recurrence=EVERY_DAY_AT_EIGHT.model_dump(mode="json"),
        trigger_kind="time",
        **target,
    )


async def _target(session: AsyncSession, action_id: UUID) -> tuple[UUID | None, str | None]:
    """What the TABLE holds, read past the identity map."""
    row = (
        await session.execute(
            text(
                "SELECT target_conversation_id, target_conversation_title "
                "FROM scheduled_actions WHERE id = :id"
            ),
            {"id": action_id},
        )
    ).one()
    return row[0], row[1]


async def test_a_routine_holds_its_discussion_and_the_name_to_recreate_it(
    async_session: AsyncSession,
) -> None:
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    routine = _routine(owner, target_conversation_id=annex, target_conversation_title="Veille")
    async_session.add(routine)
    await async_session.flush()

    assert await _target(async_session, routine.id) == (annex, "Veille")


async def test_a_name_alone_is_a_discussion_still_to_create(async_session: AsyncSession) -> None:
    owner = await _user(async_session)
    routine = _routine(owner, target_conversation_title="Veille")
    async_session.add(routine)
    await async_session.flush()

    assert await _target(async_session, routine.id) == (None, "Veille")


async def test_an_identity_without_a_name_is_refused(async_session: AsyncSession) -> None:
    # Without its name a deleted discussion could never be recreated: the table refuses it.
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    async_session.add(_routine(owner, target_conversation_id=annex))
    with pytest.raises(IntegrityError, match="ck_scheduled_actions_discussion_named"):
        await async_session.flush()


async def test_a_purged_discussion_leaves_its_name_on_the_routine(
    async_session: AsyncSession,
) -> None:
    # A row purged for real (the account erasure deletes conversations BEFORE
    # routines): the foreign key nulls the identity alone, the CHECK accepts
    # what remains, and the routine reads as a discussion to create again.
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    routine = _routine(owner, target_conversation_id=annex, target_conversation_title="Veille")
    async_session.add(routine)
    await async_session.flush()

    await async_session.execute(text("DELETE FROM conversations WHERE id = :id"), {"id": annex})

    assert await _target(async_session, routine.id) == (None, "Veille")


# --- The save door: what a form or the assistant may name -------------------


async def _create(session: AsyncSession, owner: UUID, **target: object) -> ScheduledAction:
    return await ScheduledActionService(session).create(
        owner,
        ScheduledActionCreate.model_validate(
            {
                "title": "Veille",
                "action_prompt": "Résume",
                "recurrence": EVERY_DAY_AT_EIGHT,
                **target,
            }
        ),
        user_timezone="Europe/Paris",
    )


async def _retire(session: AsyncSession, annex: UUID) -> None:
    """What a deletion leaves of an annex: its row, retired, its title gone."""
    await session.execute(
        text("UPDATE conversations SET deleted_at = now(), title = 'retired' WHERE id = :id"),
        {"id": annex},
    )


async def test_an_existing_discussion_is_held_under_the_name_it_bears(
    async_session: AsyncSession,
) -> None:
    # The name is read from the discussion, never taken from the caller.
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    routine = await _create(
        async_session, owner, target_conversation_id=annex, target_conversation_title="Autre"
    )
    assert await _target(async_session, routine.id) == (annex, "Veille")


@pytest.mark.parametrize("whose", ["another_account", "deleted", "main"])
async def test_a_discussion_the_routine_cannot_run_in_is_refused(
    async_session: AsyncSession, whose: str
) -> None:
    owner = await _user(async_session)
    if whose == "another_account":
        annex = await _annex(async_session, await _user(async_session), "Veille")
    elif whose == "deleted":
        annex = await _annex(async_session, owner, "Veille")
        await _retire(async_session, annex)
    else:
        annex = uuid4()
        async_session.add(
            Conversation(
                id=annex,
                runtime_id=annex,
                user_id=owner,
                kind=ConversationKind.MAIN,
                title="Main",
                message_count=0,
                total_tokens=0,
            )
        )
        await async_session.flush()
    with pytest.raises(BaseAPIException) as refused:
        await _create(async_session, owner, target_conversation_id=annex)
    assert refused.value.detail == {"code": DISCUSSION_UNAVAILABLE}


async def test_a_name_one_discussion_bears_runs_there(async_session: AsyncSession) -> None:
    # « Nouvelle discussion » with a name a discussion already bears: no twin is made.
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    await _annex(async_session, owner, "Veille IA")
    routine = await _create(async_session, owner, target_conversation_title="Veille")
    assert await _target(async_session, routine.id) == (annex, "Veille")


async def test_a_name_no_discussion_bears_waits_for_the_first_run(
    async_session: AsyncSession,
) -> None:
    owner = await _user(async_session)
    # A deleted one does not count: its title is gone, and it is no discussion to run in.
    await _retire(async_session, await _annex(async_session, owner, "Veille"))
    await _annex(async_session, await _user(async_session), "Veille")  # another person's
    routine = await _create(async_session, owner, target_conversation_title="Veille")
    assert await _target(async_session, routine.id) == (None, "Veille")


async def test_a_name_several_discussions_bear_is_refused(async_session: AsyncSession) -> None:
    owner = await _user(async_session)
    await _annex(async_session, owner, "Veille")
    await _annex(async_session, owner, "Veille")
    with pytest.raises(BaseAPIException) as refused:
        await _create(async_session, owner, target_conversation_title="Veille")
    assert refused.value.detail == {"code": DISCUSSION_AMBIGUOUS}


async def test_an_update_replaces_the_pair_and_leaves_it_when_absent(
    async_session: AsyncSession,
) -> None:
    owner = await _user(async_session)
    annex = await _annex(async_session, owner, "Veille")
    routine = await _create(async_session, owner, target_conversation_id=annex)
    service = ScheduledActionService(async_session)

    await service.update(routine.id, owner, ScheduledActionUpdate(title="Renommée"))
    assert await _target(async_session, routine.id) == (annex, "Veille")

    # One half sent: the PAIR is replaced, the other half reads as null.
    await service.update(
        routine.id, owner, ScheduledActionUpdate(target_conversation_title="Projet X")
    )
    assert await _target(async_session, routine.id) == (None, "Projet X")

    await service.update(
        routine.id,
        owner,
        ScheduledActionUpdate(target_conversation_id=None, target_conversation_title=None),
    )
    assert await _target(async_session, routine.id) == (None, None)


# --- The display door: what every reader is shown ----------------------------


async def test_every_reader_sees_each_discussion_as_it_is_now(async_session: AsyncSession) -> None:
    owner = await _user(async_session)
    renamed = await _annex(async_session, owner, "Veille")
    deleted = await _annex(async_session, owner, "Projet")
    in_main = await _create(async_session, owner)
    to_create = await _create(async_session, owner, target_conversation_title="Lectures")
    live = await _create(async_session, owner, target_conversation_id=renamed)
    retired = await _create(async_session, owner, target_conversation_id=deleted)
    await async_session.execute(
        text("UPDATE conversations SET title = 'Veille IA' WHERE id = :id"), {"id": renamed}
    )
    await _retire(async_session, deleted)

    shown = {
        response.id: response.target_discussion
        for response in await ScheduledActionService(async_session).describe(
            owner, [in_main, to_create, live, retired]
        )
    }

    assert shown == {
        in_main.id: RoutineDiscussion(state="main", id=None, title=None),
        to_create.id: RoutineDiscussion(state="to_create", id=None, title="Lectures"),
        live.id: RoutineDiscussion(state="live", id=renamed, title="Veille IA"),
        retired.id: RoutineDiscussion(state="to_recreate", id=deleted, title="Projet"),
    }


# --- A deletion keeps the discussion's last name for its routines -------------


async def test_a_deleted_discussion_leaves_its_last_name_to_the_routines_in_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        annex = await _annex(db, owner, "Veille")
        routine = _routine(owner, target_conversation_id=annex, target_conversation_title="Veille")
        # Defence in depth: a row of ANOTHER account naming the same discussion
        # (no door writes it) is never written by this account's deletion.
        foreign = _routine(stranger, target_conversation_id=annex, target_conversation_title="X")
        db.add_all([routine, foreign])
        await db.commit()
        # Renamed after the routine named it: it is recreated under its LAST name.
        await db.execute(
            text("UPDATE conversations SET title = 'Veille IA' WHERE id = :id"), {"id": annex}
        )
        await db.commit()

        await ConversationLifecycle(db).request_delete(
            owner, annex, operation_id=uuid4(), expected_revision=0
        )

        assert await _target(db, routine.id) == (annex, "Veille IA")
        assert await _target(db, foreign.id) == (annex, "X")
        # The discussion itself forgets its title, as every deletion does.
        retired = await db.get(Conversation, annex, populate_existing=True)
        assert retired is not None and retired.title == CONVERSATION_RETIRED_TITLE
