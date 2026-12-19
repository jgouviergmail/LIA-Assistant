"""Where a routine's tick runs when nobody asked for it in a discussion.

ADR-378 amendment 2026-12-18. A run asked in the chat answers in the discussion
it was asked in (``return_target.origin_target``, the person's decision of the
2026-12-18). Every other tick — its schedule's, its condition's, a call's,
« Test » in the settings — runs in the routine's OWN discussion, read here when
the tick runs or proposes, never at a check that found nothing new:

* none named: Main, by omission;
* a live side discussion: there, at its CURRENT generation (a reset keeps it);
* a name never made, or a discussion deleted since: made now under that name —
  the last one the discussion bore, recorded by its deletion
  (``infrastructure/routine_discussion_names``) — and EVERY routine of the
  account waiting for that same discussion is bound to it in the same
  transaction, under the account's conversation lock: two ticks due together
  make one discussion.

Nothing is matched by name here: a name designates a discussion only where a
person sees it (``scheduled_actions/discussion_target.choose_discussion``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID

import structlog
from sqlalchemy import ColumnElement, and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import CONVERSATION_OWNER_LOCK_SCOPE
from src.domains.conversations.catalogue_service import (
    ConversationCatalogueService,
    record_secondary_created,
)
from src.domains.conversations.publication_repository import ConversationPublicationRepository
from src.domains.conversations.return_target import ReturnTarget, selection_of
from src.domains.scheduled_actions.models import ScheduledAction
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult, StreamRequest

logger = structlog.get_logger(__name__)


async def routine_discussion(
    db: AsyncSession, action: ScheduledAction, language: str
) -> ReturnTarget | None:
    """Where this tick of the routine runs, made now if it must be: ONE short transaction.

    Args:
        db: The tick's session, holding no transaction; committed before returning,
            so nothing is held while the run that follows waits on a model.
        action: The routine. Its discussion is read again under the lock, never
            trusted from the row loaded before: another tick may have made it.
        language: The owner's language, should Main have to be created first.

    Returns:
        The side discussion at its current generation; None for Main — none named,
        or a creation the instance withdrew (the name is kept for later).
    """
    owner = action.user_id
    await hold_owner_lock(db, CONVERSATION_OWNER_LOCK_SCOPE, owner)
    held = (
        await db.execute(
            select(
                ScheduledAction.target_conversation_id, ScheduledAction.target_conversation_title
            ).where(ScheduledAction.id == action.id, ScheduledAction.user_id == owner)
        )
    ).one_or_none()
    held_id, name = held if held is not None else (None, None)
    if held_id is not None:
        revision = await ConversationPublicationRepository(db).live_annex_revision(owner, held_id)
        if revision is not None:
            await db.commit()
            return ReturnTarget(held_id, revision)
    if name is None or not settings.secondary_conversations_enabled:
        await db.commit()
        if name is not None:
            logger.info("routine_discussion_withheld", action_id=str(action.id))
        return None
    return await _make(db, action, held_id, name, language)


async def _make(
    db: AsyncSession, action: ScheduledAction, held_id: UUID | None, name: str, language: str
) -> ReturnTarget:
    """Make the discussion and bind every routine of the account waiting for it; commit."""
    owner = action.user_id
    annex, transition = await ConversationCatalogueService(db).add_secondary(
        owner,
        name,
        language=language,
        audit_metadata={"source": "routine", "routine_id": str(action.id)},
    )
    waiting: ColumnElement[bool] = (
        ScheduledAction.target_conversation_id == held_id
        if held_id is not None
        else and_(
            ScheduledAction.target_conversation_id.is_(None),
            ScheduledAction.target_conversation_title == name,
        )
    )
    bound = (
        await db.execute(
            update(ScheduledAction)
            .where(ScheduledAction.user_id == owner, waiting)
            .values(target_conversation_id=annex.id)
            .returning(ScheduledAction.id)
            .execution_options(synchronize_session=False)
        )
    ).all()
    await db.commit()
    record_secondary_created(transition)
    logger.info(
        "routine_discussion_made",
        action_id=str(action.id),
        conversation_id=str(annex.id),
        remade=held_id is not None,
        routines_bound=len(bound),
    )
    return ReturnTarget(annex.id, annex.revision)


async def run_admitted(
    stream: Callable[[StreamRequest], Awaitable[RunResult]],
    request: StreamRequest,
    target: ReturnTarget | None,
    *,
    own_discussion: bool,
    db: AsyncSession,
    action: ScheduledAction,
    language: str,
) -> tuple[RunResult, ReturnTarget | None]:
    """Run a tick's request; sent once more when its OWN discussion went before admission.

    The admission refuses a discussion deleted or reset between this module's
    reading and the run's start, before any attempt: nothing ran, so the
    routine's discussion is read — or made — again and the request sent once
    more. A run asked in a discussion keeps that discussion's rule (ADR-378).

    Args:
        stream: The engine's door (the executor's, so a test that replaces it
            replaces every attempt).
        request: The tick's request, addressed to ``target``.
        target: Where the tick was sent.
        own_discussion: Whether ``target`` is the routine's own discussion.
        db: The tick's session, holding no transaction.
        action: The routine.
        language: The owner's language, should Main have to be created.

    Returns:
        The run's result, and where it ran.
    """
    result = await stream(request)
    refused = own_discussion and result.outcome is RunOutcome.FAILED and not result.attempts
    if not refused or not await went_stale(db, action.user_id, target):
        return result, target
    target = await routine_discussion(db, action, language)
    selection = selection_of(target)
    moved = replace(
        request,
        conversation_id=selection.conversation_id,
        conversation_revision=selection.conversation_revision,
    )
    return await stream(moved), target


async def went_stale(db: AsyncSession, owner_id: UUID, target: ReturnTarget | None) -> bool:
    """Whether a side discussion a tick was sent to went, or moved generation, meanwhile.

    The admission refuses a selection that is no longer current: deleted or reset
    between this module's reading and the run's start, the routine's own
    discussion is read again and the run sent once more, never counted as failed.

    Args:
        db: The tick's session; the read is committed at once.
        owner_id: The routine's owner.
        target: Where the tick was sent; None (Main) never goes stale.

    Returns:
        True when the generation read before is no longer the live one.
    """
    if target is None or target.revision is None:
        return False
    current = await ConversationPublicationRepository(db).live_annex_revision(
        owner_id, target.conversation_id
    )
    await db.commit()
    return current != target.revision
