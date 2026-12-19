"""The discussion a routine runs in: what may be named, and how it is shown.

ADR-378 amendment 2026-12-18. A routine holds its discussion by IDENTITY — a
rename or a reset keeps it — beside the NAME it is created under at its first
run, or recreated under once the discussion was deleted (a deletion erases the
discussion's own title, so the routine keeps its copy). Both empty: Main,
addressed by omission like every act LIA brings on its own.

A NAME is resolved here, where a routine is saved — the studio's form, the
assistant's confirmed card: a person is there to see what it designates. The
one live side discussion bearing exactly that name is taken (no twin is made);
none leaves a discussion to create at the first run; several are refused, since
a name is no identity. At execution nothing is resolved by name
(``infrastructure/scheduler/routine_discussion.py``): a discussion homonymous
with a name a routine waits for was never chosen by anyone.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationKind
from src.domains.conversations.models import Conversation
from src.domains.scheduled_actions.condition_schemas import routine_description
from src.domains.scheduled_actions.errors import (
    DISCUSSION_AMBIGUOUS,
    DISCUSSION_UNAVAILABLE,
    refuse_discussion,
)

#: main: Main. live: a side discussion that exists. to_create: created at the
#: next run under its name. to_recreate: deleted, recreated at the next run.
DiscussionState = Literal["main", "live", "to_create", "to_recreate"]


class RoutineDiscussion(BaseModel):
    """Where a routine runs, as a reader is shown it."""

    model_config = ConfigDict(frozen=True)

    state: DiscussionState = Field(
        json_schema_extra=routine_description("Which of four places a routine runs in"),
        description=(
            "main: Main. live: the side discussion `id`, under its current `title`. "
            "to_create: a side discussion created under `title` at the routine's next run. "
            "to_recreate: `id` was deleted; it is recreated under `title` at the next run."
        ),
    )
    id: UUID | None = Field(
        default=None,
        json_schema_extra=routine_description("The side discussion a routine holds"),
        description="The side discussion the routine holds.",
    )
    title: str | None = Field(
        default=None,
        json_schema_extra=routine_description("The name of the side discussion a routine runs in"),
        description="Its current name, or the name it is created under; none for Main.",
    )


_MAIN = RoutineDiscussion(state="main")


def discussion_of(
    target_id: UUID | None, target_title: str | None, live: Mapping[UUID, str]
) -> RoutineDiscussion:
    """How a routine's discussion reads, from its two columns and what lives.

    Args:
        target_id: The side discussion the routine holds, or None.
        target_title: The name it keeps, or None.
        live: The live side discussions read for its owner, by id → current name.

    Returns:
        Main, the live discussion under its current name, or the name a discussion
        is created (or recreated) under at the next run.
    """
    if target_id is None:
        if target_title is None:
            return _MAIN
        return RoutineDiscussion(state="to_create", title=target_title)
    if target_id in live:
        return RoutineDiscussion(state="live", id=target_id, title=live[target_id])
    return RoutineDiscussion(state="to_recreate", id=target_id, title=target_title)


def _live_side_discussions_of(owner_id: UUID) -> tuple[ColumnElement[bool], ...]:
    """The account's side discussions that exist: never Main, never a deleted one."""
    return (
        Conversation.user_id == owner_id,
        Conversation.kind == ConversationKind.SECONDARY,
        Conversation.deleted_at.is_(None),
    )


async def live_annex_titles(
    db: AsyncSession, owner_id: UUID, ids: Collection[UUID]
) -> dict[UUID, str]:
    """The current name of each of these side discussions that still lives, in ONE read.

    Args:
        db: The caller's session.
        owner_id: The account; another account's discussion never reads as live.
        ids: The discussions to look up.

    Returns:
        Id → current name, for the live ones alone.
    """
    if not ids:
        return {}
    rows = await db.execute(
        select(Conversation.id, Conversation.title).where(
            *_live_side_discussions_of(owner_id), Conversation.id.in_(ids)
        )
    )
    return {row.id: row.title for row in rows if row.title is not None}


async def choose_discussion(
    db: AsyncSession, owner_id: UUID, *, conversation_id: UUID | None, title: str | None
) -> tuple[UUID | None, str | None]:
    """The pair a routine stores for the discussion it was told to run in.

    Args:
        db: The caller's session (a short read, no lock).
        owner_id: The routine's owner.
        conversation_id: A side discussion named by identity, or None.
        title: A name, trimmed by the title grammar, when no identity is given.

    Returns:
        ``(identity, name)``: a live discussion under the name it bears, a name
        to create at the first run (no identity), or nothing for Main.

    Raises:
        BaseAPIException: ``DISCUSSION_UNAVAILABLE`` for an identity that is not one
            of the account's live side discussions; ``DISCUSSION_AMBIGUOUS`` for a
            name several of them bear.
    """
    if conversation_id is not None:
        # The name is read from the discussion, never taken from the caller.
        name = (await live_annex_titles(db, owner_id, (conversation_id,))).get(conversation_id)
        if name is None:
            refuse_discussion(DISCUSSION_UNAVAILABLE)
        return conversation_id, name
    if title is None:
        return None, None
    bearers = (
        await db.scalars(
            select(Conversation.id)
            .where(*_live_side_discussions_of(owner_id), Conversation.title == title)
            .limit(2)
        )
    ).all()
    if len(bearers) > 1:
        refuse_discussion(DISCUSSION_AMBIGUOUS)
    return (bearers[0] if bearers else None), title
