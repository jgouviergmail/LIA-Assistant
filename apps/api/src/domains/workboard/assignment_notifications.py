"""What a person's act on a ticket tells the other accounts: collected inside, sent after (ADR-276).

A mutation of the board may owe somebody a notification: a ticket handed to them
(the first case, and the module's name), a ticket filed in a built-in lane and so
handed to the administration, and — on a ticket the administration holds — a
column change or a comment made by the other side (2026-12-24).

Two halves, kept apart on purpose:

- **collecting** happens INSIDE the mutation, from the row as the mutation leaves
  it: who is told and what they read is decided here, once, as an immutable
  :class:`TicketNotice`. The administrators of the instance are read at that
  moment, by the statement that needs them;
- **sending** happens AFTER the caller's commit, on a short session of its own
  (:func:`dispatch_committed_ticket_notices`, the ONE door — guarded). Sent from
  inside, a notice deadlocked production on 2026-10-21: the mutation fence holds
  the accounts' ``users`` rows, and a notice claims its act in ``agent_effects``
  on a connection of its own, which waits for the recipient's row.

Between the two the world may have moved: the door re-reads the ticket and sends
a notice only to an account that would STILL be told of it — the ticket not
handed on again, the role not taken away, the flag not switched off.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n import normalize_language
from src.domains.shared import proactive_sink
from src.domains.users.administrators import active_administrator_ids
from src.domains.users.models import User
from src.domains.workboard.constants import NOTIFICATION_TASK_TYPE, AssigneeKind
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.notifications import (
    WorkboardEvent,
    board_url,
    event_run_id,
    notification_body,
    notification_metadata,
    notification_source,
    recipients_for,
    ticket_url,
)
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class TicketNotice:
    """One notification a committed mutation owes one account.

    Attributes:
        recipient_id: Who is told.
        ticket_id: What about.
        event: What happened — it decides who must still be told at sending.
        run_id: The act's own durable row (a ticket event, or a comment): what
            the registers file the notification under.
        content: The body, in the recipient's language.
        metadata: What the chat draws the action row from, and — told to an
            administrator about another account's ticket — what their model reads.
    """

    recipient_id: UUID
    ticket_id: UUID
    event: WorkboardEvent
    run_id: str
    content: str
    metadata: dict[str, Any]


async def _administrators(db: AsyncSession, ticket: WorkboardTicket) -> Sequence[UUID]:
    """The accounts that administer the instance — read only for a ticket they hold."""
    if ticket.assignee_kind != AssigneeKind.ADMIN.value:
        return ()
    return await active_administrator_ids(db)


async def _collect(
    db: AsyncSession,
    ticket: WorkboardTicket,
    actor_id: UUID,
    event: WorkboardEvent,
    run_id: str,
    comment: str | None,
) -> list[TicketNotice]:
    """One notice per account this event is told to, the actor apart."""
    notices: list[TicketNotice] = []
    told = recipients_for(
        event, ticket, actor_user_id=actor_id, administrators=await _administrators(db, ticket)
    )
    for identity in told:
        recipient = await db.get(User, identity, populate_existing=True)
        if recipient is None:
            continue
        notices.append(
            TicketNotice(
                recipient_id=identity,
                ticket_id=ticket.id,
                event=event,
                run_id=run_id,
                content=notification_body(
                    event,
                    ticket,
                    language=normalize_language(recipient.language),
                    comment=comment,
                    reader_id=identity,
                ),
                metadata=notification_metadata(
                    event,
                    ticket,
                    board_url=board_url(),
                    ticket_url=ticket_url(ticket),
                    reader_id=identity,
                ),
            )
        )
    return notices


async def collect_assignment_notices(
    db: AsyncSession, ticket: WorkboardTicket, actor_id: UUID, event_id: UUID
) -> list[TicketNotice]:
    """The notices of a ticket handed to somebody — a person, or the administration.

    Args:
        db: The mutation's session.
        ticket: The row, as the mutation leaves it.
        actor_id: Who handed it over; never told.
        event_id: The ticket event that records the hand-over (or the creation
            that filed it in a built-in lane).

    Returns:
        One notice per new holder: the person, or every administrator.
    """
    return await _collect(
        db, ticket, actor_id, WorkboardEvent.ASSIGNED, event_run_id(event_id), None
    )


async def collect_act_notices(
    db: AsyncSession,
    ticket: WorkboardTicket,
    actor_id: UUID,
    event: WorkboardEvent,
    *,
    run_id: str,
    comment: str | None = None,
) -> list[TicketNotice]:
    """The notices of a column change or a comment on a ticket the administration holds.

    Nothing for any other ticket, and no statement is run for one: a person's
    act on a ticket shared with a connection notifies nobody.

    Args:
        db: The mutation's session.
        ticket: The row, as the mutation leaves it.
        actor_id: Who acted; never told.
        event: ``STATUS_CHANGED`` or ``COMMENTED``.
        run_id: The act's own row (``event_run_id``, ``comment_run_id``).
        comment: What was written, when the act is a comment.

    Returns:
        One notice per account of the other side that follows the ticket.
    """
    if ticket.assignee_kind != AssigneeKind.ADMIN.value:
        return []
    return await _collect(db, ticket, actor_id, event, run_id, comment)


async def dispatch_ticket_notices(db: AsyncSession, notices: list[TicketNotice]) -> bool:
    """Send what a committed mutation collected, each to an account still owed it.

    Args:
        db: A session of the door's own — never the mutation's.
        notices: What the mutation collected.

    Returns:
        True when every notice was delivered; False when one was not, or was no
        longer owed.
    """
    delivered = True
    for notice in notices:
        recipient = await db.get(User, notice.recipient_id, populate_existing=True)
        if recipient is None or not recipient.is_active or recipient.deleted_at is not None:
            delivered = False
            continue
        ticket = await db.get(WorkboardTicket, notice.ticket_id, populate_existing=True)
        # Still owed: the rule that chose the recipient is asked again on the row
        # as it stands now — handed on, taken out of its lane, unfollowed, or a
        # role taken away, and the notice is no longer theirs.
        if ticket is None or recipient.id not in recipients_for(
            notice.event, ticket, administrators=await _administrators(db, ticket)
        ):
            delivered = False
            continue
        reported = await proactive_sink.send_proactive_notification(
            db=db,
            user=recipient,
            content=notice.content,
            task_type=NOTIFICATION_TASK_TYPE,
            target_id=str(notice.ticket_id),
            metadata=notice.metadata,
            run_id=notice.run_id,
            # A hand-over is told unasked (nobody follows a ticket they do not
            # know they hold): LIA's initiative. An act is told to an account
            # whose side follows the ticket: its standing instruction, deferred.
            source=notification_source(notice.event),
            occurrence=notice.event.value,
        )
        delivered = delivered and reported
    return delivered


async def dispatch_committed_ticket_notices(notices: list[TicketNotice]) -> bool:
    """Send the notices of a mutation that has COMMITTED, on a short session of their own.

    Never inside the mutation's transaction. The mutation fence holds the
    accounts' ``users`` rows FOR UPDATE (ADR-335), and a notice claims its act in
    ``agent_effects`` on a connection of its own (ADR-263), whose foreign key
    needs a share lock on the recipient's row: sent under the fence, the request
    waited for a claim that waited for the request, and every later write of the
    account queued behind them (production, 2026-10-21).

    Args:
        notices: What the committed mutation collected.

    Returns:
        True when every notice was delivered, or none was due; False otherwise.
        The mutation is committed either way: a notice never undoes it.
    """
    if not notices:
        return True
    try:
        async with get_db_context() as db:
            return await dispatch_ticket_notices(db, notices)
    except Exception as exc:  # noqa: BLE001 — the committed mutation stands without its notice
        logger.warning(
            "workboard_ticket_notices_failed",
            count=len(notices),
            error_type=type(exc).__name__,
        )
        return False
